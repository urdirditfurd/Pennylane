"""Chargement DB + actions déclaration / verrouillage autour du moteur pur."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models.entities import (
    Invoice,
    InvoiceStatus,
    VatReturn,
    VatReturnStatus,
    VatSettings,
)
from app.services.invoice_service import get_vat_settings
from app.services.period_rules import (
    Period,
    immediate_previous_period,
    invoice_attribution_date,
    load_period_rules,
    parse_period_label,
    periods_for_regime,
)
from app.services.vat_math import VatLineCents
from app.services.vat_return import (
    InvoiceInput,
    VatReturnResult,
    compute_vat_return,
    load_ca3_config,
)


def _config_dir() -> Path:
    settings = get_settings()
    return settings.config_path


def _to_input(inv: Invoice) -> InvoiceInput:
    return InvoiceInput(
        id=inv.id,
        direction=inv.direction.value,  # type: ignore[arg-type]
        goods_or_services=inv.goods_or_services.value,  # type: ignore[arg-type]
        invoice_date=inv.invoice_date,
        payment_date=inv.payment_date,
        vat_lines=[
            VatLineCents(l.rate_bp, l.base_ht_cents, l.vat_cents) for l in inv.vat_lines
        ],
        deduction_coef_milli=inv.deduction_coef_milli,
        is_immobilisation=inv.is_immobilisation,
        autoliquidation=inv.autoliquidation,
        third_party_name=inv.third_party.name if inv.third_party else None,
        invoice_number=inv.invoice_number,
        document_id=inv.document_id,
        status=inv.status.value,
    )


async def _load_invoices(db: AsyncSession, org_id: uuid.UUID) -> list[Invoice]:
    result = await db.execute(
        select(Invoice)
        .where(Invoice.organization_id == org_id)
        .options(
            selectinload(Invoice.vat_lines),
            selectinload(Invoice.third_party),
            selectinload(Invoice.document),
        )
    )
    return list(result.scalars().unique().all())


async def previous_carried_credit(
    db: AsyncSession, org_id: uuid.UUID, period: Period, regime: str
) -> int:
    """Crédit reporté = crédit net de la période immédiatement précédente déclarée."""
    prev = immediate_previous_period(period, regime)
    if not prev:
        return 0
    result = await db.execute(
        select(VatReturn).where(
            VatReturn.organization_id == org_id,
            VatReturn.period_label == prev.label,
            VatReturn.status == VatReturnStatus.declared,
        )
    )
    row = result.scalar_one_or_none()
    if not row:
        return 0
    if row.net_cents < 0:
        return -row.net_cents
    return 0


async def compute_vat_return_for_org(
    db: AsyncSession,
    org_id: uuid.UUID,
    period_label: str,
) -> VatReturnResult:
    settings = await get_vat_settings(db, org_id)
    period = parse_period_label(period_label, settings.regime.value)
    invoices = await _load_invoices(db, org_id)
    rules = load_period_rules(_config_dir())

    to_review = 0
    for inv in invoices:
        if inv.status != InvoiceStatus.to_review:
            continue
        attr = invoice_attribution_date(
            inv, debit_option=settings.debit_option, rules=rules
        )
        if attr and period.contains(attr):
            to_review += 1

    carried = await previous_carried_credit(
        db, org_id, period, settings.regime.value
    )
    inputs = [_to_input(i) for i in invoices if i.status == InvoiceStatus.validated]

    return compute_vat_return(
        org_id,
        period,
        inputs,
        regime=settings.regime.value,
        debit_option=settings.debit_option,
        franchise_base=settings.franchise_base,
        carried_credit_cents=carried,
        to_review_count=to_review,
        ca3_config=load_ca3_config(period.end.year, _config_dir()),
        period_rules=rules,
    )


async def list_period_options(db: AsyncSession, org_id: uuid.UUID, year: int) -> list[dict]:
    settings = await get_vat_settings(db, org_id)
    periods = periods_for_regime(year, None, settings.regime.value)
    declared = (
        await db.execute(
            select(VatReturn).where(
                VatReturn.organization_id == org_id,
                VatReturn.status == VatReturnStatus.declared,
            )
        )
    ).scalars().all()
    declared_by_label = {r.period_label: r for r in declared}
    options: dict[str, dict] = {
        p.label: {
            "label": p.label,
            "start": p.start.isoformat(),
            "end": p.end.isoformat(),
            "declared": p.label in declared_by_label,
        }
        for p in periods
    }
    # Conserver les périodes déjà déclarées hors régime / année courante
    for label, row in declared_by_label.items():
        if label in options:
            continue
        if row.period_start.year != year and row.period_end.year != year:
            continue
        options[label] = {
            "label": label,
            "start": row.period_start.isoformat(),
            "end": row.period_end.isoformat(),
            "declared": True,
        }
    return sorted(options.values(), key=lambda o: o["start"])


async def get_or_create_draft(
    db: AsyncSession, org_id: uuid.UUID, period_label: str, result: VatReturnResult
) -> VatReturn:
    existing = (
        await db.execute(
            select(VatReturn).where(
                VatReturn.organization_id == org_id,
                VatReturn.period_label == period_label,
            )
        )
    ).scalar_one_or_none()
    if existing and existing.status == VatReturnStatus.declared:
        return existing
    if existing:
        existing.net_cents = result.net_cents
        existing.carried_credit_cents = result.carried_credit_cents
        existing.snapshot = result.to_snapshot()
        existing.regime = (
            await get_vat_settings(db, org_id)
        ).regime
        return existing
    settings = await get_vat_settings(db, org_id)
    row = VatReturn(
        organization_id=org_id,
        period_label=period_label,
        period_start=result.period_start,
        period_end=result.period_end,
        regime=settings.regime,
        status=VatReturnStatus.draft,
        carried_credit_cents=result.carried_credit_cents,
        net_cents=result.net_cents,
        snapshot=result.to_snapshot(),
    )
    db.add(row)
    await db.flush()
    return row


async def _period_has_validated_activity(
    db: AsyncSession,
    org_id: uuid.UUID,
    period: Period,
    settings: VatSettings,
) -> bool:
    rules = load_period_rules(_config_dir())
    invoices = await _load_invoices(db, org_id)
    for inv in invoices:
        if inv.status != InvoiceStatus.validated:
            continue
        attr = invoice_attribution_date(
            inv, debit_option=settings.debit_option, rules=rules
        )
        if attr and period.contains(attr):
            return True
    return False


async def mark_declared(
    db: AsyncSession,
    org_id: uuid.UUID,
    period_label: str,
    actor_id: uuid.UUID | None,
) -> VatReturn:
    from app.services.audit import write_audit

    settings = await get_vat_settings(db, org_id)
    period = parse_period_label(period_label, settings.regime.value)
    prev = immediate_previous_period(period, settings.regime.value)
    if prev:
        prev_row = (
            await db.execute(
                select(VatReturn).where(
                    VatReturn.organization_id == org_id,
                    VatReturn.period_label == prev.label,
                )
            )
        ).scalar_one_or_none()
        prev_declared = (
            prev_row is not None and prev_row.status == VatReturnStatus.declared
        )
        if not prev_declared and await _period_has_validated_activity(
            db, org_id, prev, settings
        ):
            raise ValueError(
                f"Déclarez d'abord la période précédente ({prev.label}) "
                "avant celle-ci (ordre chronologique pour le crédit reporté)."
            )

    result = await compute_vat_return_for_org(db, org_id, period_label)
    if result.to_review_count > 0:
        raise ValueError(
            f"Impossible de déclarer : {result.to_review_count} pièce(s) à vérifier "
            "ou sans date de rattachement"
        )
    row = await get_or_create_draft(db, org_id, period_label, result)
    if row.status == VatReturnStatus.declared:
        return row

    row.status = VatReturnStatus.declared
    row.declared_at = datetime.now(UTC)
    row.snapshot = result.to_snapshot()
    row.net_cents = result.net_cents
    row.carried_credit_cents = result.carried_credit_cents

    invoices = await _load_invoices(db, org_id)
    rules = load_period_rules(_config_dir())
    locked_ids: list[str] = []
    for inv in invoices:
        if inv.status != InvoiceStatus.validated:
            continue
        attr = invoice_attribution_date(
            inv, debit_option=settings.debit_option, rules=rules
        )
        if attr and result.period_start <= attr <= result.period_end:
            inv.locked = True
            inv.status = InvoiceStatus.declared
            inv.vat_return_id = row.id
            inv.regularization_needed = False
            locked_ids.append(str(inv.id))

    await write_audit(
        db,
        organization_id=org_id,
        actor_id=actor_id,
        entity="vat_return",
        entity_id=str(row.id),
        action="declare",
        after={"period": period_label, "locked_invoices": locked_ids, "net_cents": row.net_cents},
    )
    await db.flush()
    return row


async def unlock_period(
    db: AsyncSession,
    org_id: uuid.UUID,
    period_label: str,
    reason: str,
    actor_id: uuid.UUID | None,
) -> VatReturn:
    from app.services.audit import write_audit

    settings = await get_vat_settings(db, org_id)
    row = (
        await db.execute(
            select(VatReturn).where(
                VatReturn.organization_id == org_id,
                VatReturn.period_label == period_label,
            )
        )
    ).scalar_one_or_none()
    if not row or row.status != VatReturnStatus.declared:
        raise ValueError("Aucune déclaration verrouillée pour cette période")

    later = (
        await db.execute(
            select(VatReturn).where(
                VatReturn.organization_id == org_id,
                VatReturn.status == VatReturnStatus.declared,
                VatReturn.period_start > row.period_end,
            )
        )
    ).scalars().all()
    if later:
        labels = ", ".join(sorted(r.period_label for r in later))
        raise ValueError(
            f"Déverrouillez d'abord les périodes postérieures ({labels}) "
            "pour préserver le crédit reporté."
        )

    invoices = (
        await db.execute(
            select(Invoice).where(
                Invoice.organization_id == org_id,
                Invoice.vat_return_id == row.id,
            )
        )
    ).scalars().all()
    for inv in invoices:
        inv.locked = False
        if inv.status == InvoiceStatus.declared:
            inv.status = InvoiceStatus.validated
        inv.vat_return_id = None
        await refresh_regularization_flag(db, org_id, inv, settings)

    row.status = VatReturnStatus.draft
    row.declared_at = None
    await write_audit(
        db,
        organization_id=org_id,
        actor_id=actor_id,
        entity="vat_return",
        entity_id=str(row.id),
        action="unlock",
        after={"period": period_label, "reason": reason},
    )
    await db.flush()
    return row


async def refresh_regularization_flag(
    db: AsyncSession, org_id: uuid.UUID, invoice: Invoice, settings: VatSettings
) -> bool:
    """Recalcule regularization_needed (true/false) selon les périodes déclarées."""
    rules = load_period_rules(_config_dir())
    attr = invoice_attribution_date(
        invoice, debit_option=settings.debit_option, rules=rules
    )
    needed = False
    if attr and invoice.status in (InvoiceStatus.validated, InvoiceStatus.to_review):
        declared = (
            await db.execute(
                select(VatReturn).where(
                    VatReturn.organization_id == org_id,
                    VatReturn.status == VatReturnStatus.declared,
                    VatReturn.period_start <= attr,
                    VatReturn.period_end >= attr,
                )
            )
        ).scalar_one_or_none()
        needed = declared is not None
    invoice.regularization_needed = needed
    return needed


async def flag_regularization_if_needed(
    db: AsyncSession, org_id: uuid.UUID, invoice: Invoice, settings: VatSettings
) -> bool:
    """Compat : alias de refresh_regularization_flag."""
    return await refresh_regularization_flag(db, org_id, invoice, settings)

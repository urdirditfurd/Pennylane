from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.models.entities import (
    Direction,
    GoodsOrServices,
    Invoice,
    InvoiceStatus,
    InvoiceVatLine,
    Nature,
    ThirdParty,
    VatSettings,
)
from app.services.extraction.schema import ExtractionResult
from app.services.vat_math import VatLineCents, check_invoice_consistency


async def get_vat_settings(db: AsyncSession, org_id: uuid.UUID) -> VatSettings:
    result = await db.execute(
        select(VatSettings).where(VatSettings.organization_id == org_id)
    )
    settings = result.scalar_one_or_none()
    if settings:
        return settings
    app = get_settings()
    settings = VatSettings(
        organization_id=org_id,
        confidence_threshold=app.extraction_confidence_threshold,
        asset_threshold_cents=app.asset_threshold_cents,
        require_manual_validation=app.require_manual_validation,
    )
    db.add(settings)
    await db.flush()
    return settings


async def upsert_third_party(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    name: str | None,
    siren: str | None,
    siret: str | None,
    vat_intra: str | None,
) -> ThirdParty | None:
    if not name:
        return None
    q = select(ThirdParty).where(
        ThirdParty.organization_id == org_id, ThirdParty.name == name
    )
    if siren:
        q = select(ThirdParty).where(
            ThirdParty.organization_id == org_id, ThirdParty.siren == siren
        )
    existing = (await db.execute(q)).scalar_one_or_none()
    if existing:
        if siret and not existing.siret:
            existing.siret = siret
        if vat_intra and not existing.vat_intra:
            existing.vat_intra = vat_intra
        return existing
    tp = ThirdParty(
        organization_id=org_id,
        name=name,
        siren=siren,
        siret=siret,
        vat_intra=vat_intra,
    )
    db.add(tp)
    await db.flush()
    return tp


async def find_nature_by_code(
    db: AsyncSession, org_id: uuid.UUID, code: str | None
) -> Nature | None:
    if not code:
        return None
    result = await db.execute(
        select(Nature).where(Nature.organization_id == org_id, Nature.code == code)
    )
    return result.scalar_one_or_none()


async def detect_duplicate(
    db: AsyncSession,
    org_id: uuid.UUID,
    *,
    third_party_id: uuid.UUID | None,
    invoice_number: str | None,
    invoice_date: Any,
    total_ttc_cents: int,
    exclude_id: uuid.UUID | None = None,
) -> bool:
    q = select(Invoice).where(
        Invoice.organization_id == org_id,
        Invoice.status != InvoiceStatus.processing,
    )
    if exclude_id:
        q = q.where(Invoice.id != exclude_id)
    rows = (await db.execute(q)).scalars().all()
    for inv in rows:
        if (
            third_party_id
            and inv.third_party_id == third_party_id
            and invoice_number
            and inv.invoice_number
            and inv.invoice_number == invoice_number
        ):
            return True
        if (
            third_party_id
            and inv.third_party_id == third_party_id
            and inv.invoice_date == invoice_date
            and inv.total_ttc_cents == total_ttc_cents
            and total_ttc_cents > 0
        ):
            return True
    return False


def apply_extraction_to_invoice(
    invoice: Invoice,
    extracted: ExtractionResult,
    *,
    third_party: ThirdParty | None,
    nature: Nature | None,
    asset_threshold_cents: int,
    confidence_threshold: float,
    critical_fields: tuple[str, ...],
    require_manual_validation: bool,
    consistency_ok: bool,
    duplicate: bool,
) -> None:
    invoice.direction = Direction(extracted.direction)
    invoice.goods_or_services = GoodsOrServices(extracted.goods_or_services)
    invoice.third_party_id = third_party.id if third_party else None
    invoice.nature_id = nature.id if nature else None
    invoice.invoice_number = extracted.invoice_number
    invoice.invoice_date = extracted.invoice_date
    invoice.payment_date = extracted.payment_date
    invoice.payment_method = extracted.payment_method
    invoice.currency = extracted.currency
    invoice.total_ht_cents = extracted.total_ht_cents
    invoice.total_tva_cents = extracted.total_tva_cents
    invoice.total_ttc_cents = extracted.total_ttc_cents
    invoice.autoliquidation = extracted.autoliquidation
    invoice.field_confidences = extracted.field_confidences
    invoice.extraction_payload = extracted.model_dump(mode="json")
    invoice.duplicate_suspect = duplicate

    if nature:
        invoice.deduction_coef_milli = nature.default_deduction_coef_milli

    invoice.immobilisation_suggested = (
        extracted.total_ht_cents >= asset_threshold_cents
        and extracted.direction == "charge"
    )
    if nature and nature.is_asset_hint:
        invoice.immobilisation_suggested = True

    invoice.vat_lines.clear()
    for line in extracted.vat_lines:
        invoice.vat_lines.append(
            InvoiceVatLine(
                rate_bp=line.rate_bp,
                base_ht_cents=line.base_ht_cents,
                vat_cents=line.vat_cents,
            )
        )

    low = extracted.critical_below_threshold(confidence_threshold, critical_fields)
    needs_review = (
        require_manual_validation
        or bool(low)
        or not consistency_ok
        or duplicate
        or extracted.currency != "EUR"
    )
    invoice.status = InvoiceStatus.to_review if needs_review else InvoiceStatus.validated
    if invoice.status == InvoiceStatus.validated:
        invoice.validated_at = datetime.now(UTC)


def validation_errors(invoice: Invoice, debit_option: bool = False) -> list[str]:
    errors: list[str] = []
    if invoice.locked:
        errors.append("Pièce verrouillée (période déclarée)")
    if not invoice.invoice_date:
        errors.append("Date de facture obligatoire")
    if invoice.total_ttc_cents <= 0 and not invoice.vat_lines:
        errors.append("Montants manquants")
    if (
        invoice.goods_or_services == GoodsOrServices.services
        and not debit_option
        and not invoice.payment_date
    ):
        label = (
            "d'encaissement"
            if invoice.direction == Direction.produit
            else "de paiement"
        )
        errors.append(
            f"Date {label} obligatoire pour les services (TVA sur encaissements / paiements)"
        )
    lines = [
        VatLineCents(l.rate_bp, l.base_ht_cents, l.vat_cents) for l in invoice.vat_lines
    ]
    if lines:
        check = check_invoice_consistency(
            lines,
            invoice.total_ht_cents,
            invoice.total_tva_cents,
            invoice.total_ttc_cents,
        )
        if not check.ok:
            errors.extend(check.line_errors)
            if check.unknown_rates:
                errors.append(f"Taux inconnus : {check.unknown_rates}")
    return errors


async def load_invoice(db: AsyncSession, org_id: uuid.UUID, invoice_id: uuid.UUID) -> Invoice | None:
    result = await db.execute(
        select(Invoice)
        .where(Invoice.id == invoice_id, Invoice.organization_id == org_id)
        .options(
            selectinload(Invoice.vat_lines),
            selectinload(Invoice.third_party),
            selectinload(Invoice.nature),
            selectinload(Invoice.document),
        )
    )
    return result.scalar_one_or_none()

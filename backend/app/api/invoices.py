from __future__ import annotations

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.entities import (
    Direction,
    GoodsOrServices,
    Invoice,
    InvoiceStatus,
    InvoiceVatLine,
    Nature,
    User,
)
from app.schemas.api import (
    InvoiceListOut,
    InvoiceOut,
    InvoiceUpdate,
    ManualInvoiceCreate,
    MessageOut,
    VatLineOut,
)
from app.services.audit import write_audit
from app.services.invoice_service import (
    detect_duplicate,
    get_vat_settings,
    load_invoice,
    upsert_third_party,
    validation_errors,
)
from app.services.vat_math import VatLineCents, check_invoice_consistency
from app.services.vat_return_service import refresh_regularization_flag

router = APIRouter(prefix="/invoices", tags=["invoices"])


def _serialize(inv: Invoice) -> InvoiceOut:
    return InvoiceOut(
        id=inv.id,
        document_id=inv.document_id,
        direction=inv.direction.value,
        goods_or_services=inv.goods_or_services.value,
        third_party_id=inv.third_party_id,
        third_party_name=inv.third_party.name if inv.third_party else None,
        nature_id=inv.nature_id,
        nature_label=inv.nature.label if inv.nature else None,
        invoice_number=inv.invoice_number,
        invoice_date=inv.invoice_date,
        payment_date=inv.payment_date,
        payment_method=inv.payment_method,
        currency=inv.currency,
        total_ht_cents=inv.total_ht_cents,
        total_tva_cents=inv.total_tva_cents,
        total_ttc_cents=inv.total_ttc_cents,
        deduction_coef_milli=inv.deduction_coef_milli,
        autoliquidation=inv.autoliquidation,
        is_immobilisation=inv.is_immobilisation,
        immobilisation_suggested=inv.immobilisation_suggested,
        status=inv.status.value,
        locked=inv.locked,
        duplicate_suspect=inv.duplicate_suspect,
        regularization_needed=inv.regularization_needed,
        field_confidences=inv.field_confidences or {},
        vat_lines=[
            VatLineOut(
                id=l.id,
                rate_bp=l.rate_bp,
                base_ht_cents=l.base_ht_cents,
                vat_cents=l.vat_cents,
            )
            for l in inv.vat_lines
        ],
        notes=inv.notes,
        created_at=inv.created_at,
        validated_at=inv.validated_at,
        document_filename=inv.document.original_filename if inv.document else None,
    )


@router.get("", response_model=InvoiceListOut)
async def list_invoices(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
    status_filter: str | None = Query(None, alias="status"),
    direction: str | None = None,
    nature_id: uuid.UUID | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    q: str | None = None,
) -> InvoiceListOut:
    stmt = (
        select(Invoice)
        .where(Invoice.organization_id == user.organization_id)
        .options(
            selectinload(Invoice.vat_lines),
            selectinload(Invoice.third_party),
            selectinload(Invoice.nature),
            selectinload(Invoice.document),
        )
        .order_by(Invoice.invoice_date.desc().nullslast(), Invoice.created_at.desc())
    )
    if status_filter:
        stmt = stmt.where(Invoice.status == InvoiceStatus(status_filter))
    if direction:
        stmt = stmt.where(Invoice.direction == Direction(direction))
    if nature_id:
        stmt = stmt.where(Invoice.nature_id == nature_id)

    rows = (await db.execute(stmt)).scalars().unique().all()

    if date_from:
        d0 = datetime.strptime(date_from, "%Y-%m-%d").date()
        rows = [r for r in rows if r.invoice_date and r.invoice_date >= d0]
    if date_to:
        d1 = datetime.strptime(date_to, "%Y-%m-%d").date()
        rows = [r for r in rows if r.invoice_date and r.invoice_date <= d1]
    if q:
        ql = q.lower()
        rows = [
            r
            for r in rows
            if (r.invoice_number and ql in r.invoice_number.lower())
            or (r.third_party and ql in r.third_party.name.lower())
        ]

    totals = {
        "ht_cents": sum(r.total_ht_cents for r in rows),
        "tva_cents": sum(r.total_tva_cents for r in rows),
        "ttc_cents": sum(r.total_ttc_cents for r in rows),
    }
    return InvoiceListOut(
        items=[_serialize(r) for r in rows],
        totals=totals,
        count=len(rows),
    )


@router.get("/{invoice_id}", response_model=InvoiceOut)
async def get_invoice(
    invoice_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> InvoiceOut:
    inv = await load_invoice(db, user.organization_id, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Facture introuvable")
    return _serialize(inv)


@router.patch("/{invoice_id}", response_model=InvoiceOut)
async def update_invoice(
    invoice_id: uuid.UUID,
    body: InvoiceUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> InvoiceOut:
    inv = await load_invoice(db, user.organization_id, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Facture introuvable")
    if inv.locked:
        raise HTTPException(status_code=400, detail="Pièce verrouillée")

    before = _serialize(inv).model_dump(mode="json")
    data = body.model_dump(exclude_unset=True)

    if "third_party_name" in data or "siren" in data:
        tp = await upsert_third_party(
            db,
            user.organization_id,
            name=data.pop("third_party_name", None)
            or (inv.third_party.name if inv.third_party else "Tiers"),
            siren=data.pop("siren", None),
            siret=data.pop("siret", None),
            vat_intra=data.pop("vat_intra", None),
        )
        if tp:
            inv.third_party_id = tp.id

    vat_lines = data.pop("vat_lines", None)
    clearable = {
        "nature_id",
        "invoice_number",
        "invoice_date",
        "payment_date",
        "payment_method",
        "notes",
    }
    previous_nature_id = inv.nature_id
    for key, value in data.items():
        if key in {"direction", "goods_or_services"} and value is not None:
            setattr(
                inv,
                key,
                Direction(value) if key == "direction" else GoodsOrServices(value),
            )
        elif key in clearable:
            setattr(inv, key, value)
        elif hasattr(inv, key) and value is not None:
            setattr(inv, key, value)

    nature_row: Nature | None = None
    if inv.nature_id is not None:
        nature_row = (
            await db.execute(
                select(Nature).where(
                    Nature.id == inv.nature_id,
                    Nature.organization_id == user.organization_id,
                )
            )
        ).scalar_one_or_none()
        if nature_row is None:
            raise HTTPException(status_code=400, detail="Nature introuvable")

    # nature_id est souvent renvoyé à chaque save : n'appliquer le défaut
    # que si la nature a réellement changé, et seulement si le coef n'est pas
    # fourni explicitement (un 1000 utilisateur sur carburant doit être conservé).
    nature_actually_changed = (
        "nature_id" in data and inv.nature_id != previous_nature_id
    )
    if nature_actually_changed and nature_row is not None:
        if "deduction_coef_milli" not in data:
            inv.deduction_coef_milli = nature_row.default_deduction_coef_milli
    elif nature_actually_changed and inv.nature_id is None:
        if "deduction_coef_milli" not in data:
            inv.deduction_coef_milli = 1000

    if vat_lines is not None:
        inv.vat_lines.clear()
        await db.flush()
        for line in vat_lines:
            inv.vat_lines.append(
                InvoiceVatLine(
                    rate_bp=line["rate_bp"],
                    base_ht_cents=line["base_ht_cents"],
                    vat_cents=line["vat_cents"],
                )
            )
        inv.total_ht_cents = sum(l.base_ht_cents for l in inv.vat_lines)
        inv.total_tva_cents = sum(l.vat_cents for l in inv.vat_lines)
        inv.total_ttc_cents = inv.total_ht_cents + inv.total_tva_cents

    settings = await get_vat_settings(db, user.organization_id)
    asset_hint = bool(nature_row and nature_row.is_asset_hint)
    inv.immobilisation_suggested = inv.direction == Direction.charge and (
        inv.total_ht_cents >= settings.asset_threshold_cents or asset_hint
    )

    inv.duplicate_suspect = await detect_duplicate(
        db,
        user.organization_id,
        third_party_id=inv.third_party_id,
        invoice_number=inv.invoice_number,
        invoice_date=inv.invoice_date,
        total_ttc_cents=inv.total_ttc_cents,
        exclude_id=inv.id,
    )

    await refresh_regularization_flag(
        db, user.organization_id, inv, settings
    )

    await write_audit(
        db,
        organization_id=user.organization_id,
        actor_id=user.id,
        entity="invoice",
        entity_id=str(inv.id),
        action="update",
        before=before,
        after=_serialize(inv).model_dump(mode="json"),
    )
    await db.commit()
    inv = await load_invoice(db, user.organization_id, invoice_id)
    assert inv
    return _serialize(inv)


@router.post("/{invoice_id}/validate", response_model=InvoiceOut)
async def validate_invoice(
    invoice_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> InvoiceOut:
    inv = await load_invoice(db, user.organization_id, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Facture introuvable")
    settings = await get_vat_settings(db, user.organization_id)
    errors = validation_errors(inv, debit_option=settings.debit_option)
    if errors:
        raise HTTPException(status_code=400, detail={"errors": errors})

    if inv.immobilisation_suggested and not inv.is_immobilisation:
        # Autorisé : l'utilisateur peut refuser la suggestion en laissant False
        pass

    inv.status = InvoiceStatus.validated
    inv.validated_at = datetime.now(UTC)
    needs_reg = await refresh_regularization_flag(
        db, user.organization_id, inv, settings
    )
    await write_audit(
        db,
        organization_id=user.organization_id,
        actor_id=user.id,
        entity="invoice",
        entity_id=str(inv.id),
        action="validate",
        after={"regularization_needed": needs_reg},
    )
    await db.commit()
    inv = await load_invoice(db, user.organization_id, invoice_id)
    assert inv
    return _serialize(inv)


@router.post("/manual", response_model=InvoiceOut)
async def create_manual(
    body: ManualInvoiceCreate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> InvoiceOut:
    settings = await get_vat_settings(db, user.organization_id)
    lines = [
        VatLineCents(l.rate_bp, l.base_ht_cents, l.vat_cents) for l in body.vat_lines
    ]
    total_ht = sum(l.base_ht_cents for l in lines)
    total_tva = sum(l.vat_cents for l in lines)
    total_ttc = total_ht + total_tva
    check = check_invoice_consistency(lines, total_ht, total_tva, total_ttc)
    if not check.ok:
        raise HTTPException(status_code=400, detail={"errors": check.line_errors})

    tp = await upsert_third_party(
        db,
        user.organization_id,
        name=body.third_party_name,
        siren=body.siren,
        siret=body.siret,
        vat_intra=body.vat_intra,
    )
    coef = body.deduction_coef_milli
    nature: Nature | None = None
    if body.nature_id is not None:
        nature = (
            await db.execute(
                select(Nature).where(
                    Nature.id == body.nature_id,
                    Nature.organization_id == user.organization_id,
                )
            )
        ).scalar_one_or_none()
        if nature is None:
            raise HTTPException(status_code=400, detail="Nature introuvable")
        if body.deduction_coef_milli == 1000:
            coef = nature.default_deduction_coef_milli
    inv = Invoice(
        organization_id=user.organization_id,
        direction=Direction(body.direction),
        goods_or_services=GoodsOrServices(body.goods_or_services),
        third_party_id=tp.id if tp else None,
        nature_id=body.nature_id,
        invoice_number=body.invoice_number,
        invoice_date=body.invoice_date,
        payment_date=body.payment_date,
        payment_method=body.payment_method,
        currency=body.currency,
        total_ht_cents=total_ht,
        total_tva_cents=total_tva,
        total_ttc_cents=total_ttc,
        deduction_coef_milli=coef,
        autoliquidation=body.autoliquidation,
        is_immobilisation=body.is_immobilisation,
        immobilisation_suggested=body.direction == "charge"
        and (
            total_ht >= settings.asset_threshold_cents
            or bool(nature and nature.is_asset_hint)
        ),
        status=InvoiceStatus.to_review,
        vat_lines=[
            InvoiceVatLine(
                rate_bp=l.rate_bp,
                base_ht_cents=l.base_ht_cents,
                vat_cents=l.vat_cents,
            )
            for l in body.vat_lines
        ],
        notes=body.notes,
    )
    errors = validation_errors(inv, debit_option=settings.debit_option)
    # Keep as to_review even if valid — manual validation required by default
    db.add(inv)
    await db.flush()
    await write_audit(
        db,
        organization_id=user.organization_id,
        actor_id=user.id,
        entity="invoice",
        entity_id=str(inv.id),
        action="manual_create",
        after={"warnings": errors},
    )
    await db.commit()
    inv = await load_invoice(db, user.organization_id, inv.id)
    assert inv
    return _serialize(inv)

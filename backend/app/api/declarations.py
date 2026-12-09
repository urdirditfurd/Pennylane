from __future__ import annotations

import uuid
from datetime import date
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.db import get_db
from app.models.entities import Document, User, VatReturn, VatReturnStatus
from app.schemas.api import MessageOut
from app.services.exports import (
    export_csv,
    export_pdf,
    export_xlsx,
    export_zip_justificatifs,
)
from app.services.vat_return import (
    Ca3LineResult,
    LineContribution,
    VatReturnResult,
)
from app.services.vat_return_service import (
    compute_vat_return_for_org,
    get_or_create_draft,
    list_period_options,
    mark_declared,
    unlock_period,
)

router = APIRouter(prefix="/declarations", tags=["declarations"])


class UnlockRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class ContributionOut(BaseModel):
    invoice_id: str
    amount_cents: int
    third_party_name: str | None = None
    invoice_number: str | None = None
    document_id: str | None = None


class LineOut(BaseModel):
    code: str
    form_line: str
    label: str
    kind: str
    rate_bp: int | None
    amount_cents: int
    invoice_ids: list[str]
    contributions: list[ContributionOut]


class DeclarationOut(BaseModel):
    vat_return_id: str | None
    status: str
    period_label: str
    period_start: str
    period_end: str
    regime: str
    form_year: int
    carried_credit_cents: int
    collected_total_cents: int
    deductible_assets_cents: int
    deductible_other_cents: int
    net_cents: int
    to_review_count: int
    line_numbers_warning: str
    disclaimer: str
    alerts: list[str]
    lines: list[LineOut]
    invoice_ids: list[str]


def _serialize(result, status: str, vat_return_id: str | None) -> DeclarationOut:
    return DeclarationOut(
        vat_return_id=vat_return_id,
        status=status,
        period_label=result.period_label,
        period_start=result.period_start.isoformat(),
        period_end=result.period_end.isoformat(),
        regime=result.regime,
        form_year=result.form_year,
        carried_credit_cents=result.carried_credit_cents,
        collected_total_cents=result.collected_total_cents,
        deductible_assets_cents=result.deductible_assets_cents,
        deductible_other_cents=result.deductible_other_cents,
        net_cents=result.net_cents,
        to_review_count=result.to_review_count,
        line_numbers_warning=result.line_numbers_warning,
        disclaimer=result.disclaimer,
        alerts=result.alerts,
        lines=[
            LineOut(
                code=l.code,
                form_line=l.form_line,
                label=l.label,
                kind=l.kind,
                rate_bp=l.rate_bp,
                amount_cents=l.amount_cents,
                invoice_ids=l.invoice_ids,
                contributions=[
                    ContributionOut(
                        invoice_id=str(c.invoice_id),
                        amount_cents=c.amount_cents,
                        third_party_name=c.third_party_name,
                        invoice_number=c.invoice_number,
                        document_id=c.document_id,
                    )
                    for c in l.contributions
                ],
            )
            for l in result.lines
        ],
        invoice_ids=result.invoice_ids,
    )


@router.get("/periods")
async def get_periods(
    year: int,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[dict]:
    return await list_period_options(db, user.organization_id, year)


@router.get("/{period_label}", response_model=DeclarationOut)
async def get_declaration(
    period_label: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DeclarationOut:
    existing = (
        await db.execute(
            select(VatReturn).where(
                VatReturn.organization_id == user.organization_id,
                VatReturn.period_label == period_label,
            )
        )
    ).scalar_one_or_none()

    if existing and existing.status == VatReturnStatus.declared and existing.snapshot:
        # Retourne le snapshot figé
        snap = existing.snapshot
        return DeclarationOut(
            vat_return_id=str(existing.id),
            status="declared",
            period_label=snap["period_label"],
            period_start=snap["period_start"],
            period_end=snap["period_end"],
            regime=snap["regime"],
            form_year=snap["form_year"],
            carried_credit_cents=snap["carried_credit_cents"],
            collected_total_cents=snap["collected_total_cents"],
            deductible_assets_cents=snap["deductible_assets_cents"],
            deductible_other_cents=snap["deductible_other_cents"],
            net_cents=snap["net_cents"],
            to_review_count=0,
            line_numbers_warning=snap.get("line_numbers_warning", ""),
            disclaimer=snap.get("disclaimer", ""),
            alerts=snap.get("alerts", []),
            lines=[
                LineOut(
                    code=l["code"],
                    form_line=l["form_line"],
                    label=l["label"],
                    kind=l["kind"],
                    rate_bp=l.get("rate_bp"),
                    amount_cents=l["amount_cents"],
                    invoice_ids=l.get("invoice_ids", []),
                    contributions=[
                        ContributionOut(
                            invoice_id=str(c["invoice_id"]),
                            amount_cents=c["amount_cents"],
                            third_party_name=c.get("third_party_name"),
                            invoice_number=c.get("invoice_number"),
                            document_id=c.get("document_id"),
                        )
                        for c in l.get("contributions", [])
                    ],
                )
                for l in snap["lines"]
            ],
            invoice_ids=snap.get("invoice_ids", []),
        )

    result = await compute_vat_return_for_org(db, user.organization_id, period_label)
    draft = await get_or_create_draft(db, user.organization_id, period_label, result)
    await db.commit()
    return _serialize(result, draft.status.value, str(draft.id))


@router.post("/{period_label}/declare", response_model=DeclarationOut)
async def declare(
    period_label: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> DeclarationOut:
    try:
        await mark_declared(db, user.organization_id, period_label, user.id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.commit()
    return await get_declaration(period_label, db=db, user=user)


@router.post("/{period_label}/unlock", response_model=MessageOut)
async def unlock(
    period_label: str,
    body: UnlockRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MessageOut:
    try:
        await unlock_period(
            db, user.organization_id, period_label, body.reason, user.id
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.commit()
    return MessageOut(message="Période déverrouillée")


async def _result_for_export(
    db: AsyncSession, user: User, period_label: str
):
    existing = (
        await db.execute(
            select(VatReturn).where(
                VatReturn.organization_id == user.organization_id,
                VatReturn.period_label == period_label,
            )
        )
    ).scalar_one_or_none()
    if existing and existing.status == VatReturnStatus.declared and existing.snapshot:
        snap = existing.snapshot
        return VatReturnResult(
            organization_id=user.organization_id,
            period_label=snap["period_label"],
            period_start=date.fromisoformat(snap["period_start"]),
            period_end=date.fromisoformat(snap["period_end"]),
            regime=snap["regime"],
            form_year=snap["form_year"],
            franchise_base=snap.get("franchise_base", False),
            carried_credit_cents=snap["carried_credit_cents"],
            collected_by_rate={int(k): v for k, v in snap.get("collected_by_rate", {}).items()},
            deductible_assets_cents=snap["deductible_assets_cents"],
            deductible_other_cents=snap["deductible_other_cents"],
            collected_total_cents=snap["collected_total_cents"],
            net_cents=snap["net_cents"],
            lines=[
                Ca3LineResult(
                    code=l["code"],
                    form_line=l["form_line"],
                    label=l["label"],
                    kind=l["kind"],
                    rate_bp=l.get("rate_bp"),
                    amount_cents=l["amount_cents"],
                    invoice_ids=l.get("invoice_ids", []),
                    contributions=[
                        LineContribution(
                            invoice_id=uuid.UUID(str(c["invoice_id"])),
                            amount_cents=c["amount_cents"],
                            third_party_name=c.get("third_party_name"),
                            invoice_number=c.get("invoice_number"),
                            document_id=c.get("document_id"),
                        )
                        for c in l.get("contributions", [])
                    ],
                )
                for l in snap["lines"]
            ],
            invoice_ids=snap.get("invoice_ids", []),
            to_review_count=0,
            line_numbers_warning=snap.get("line_numbers_warning", ""),
            disclaimer=snap.get("disclaimer", ""),
            alerts=snap.get("alerts", []),
        )
    return await compute_vat_return_for_org(db, user.organization_id, period_label)


@router.get("/{period_label}/export/pdf")
async def export_declaration_pdf(
    period_label: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    result = await _result_for_export(db, user, period_label)
    data = export_pdf(result)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="ca3_{period_label}.pdf"'
        },
    )


@router.get("/{period_label}/export/csv")
async def export_declaration_csv(
    period_label: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    result = await _result_for_export(db, user, period_label)
    data = export_csv(result)
    return Response(
        content=data,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="ca3_{period_label}.csv"'
        },
    )


@router.get("/{period_label}/export/xlsx")
async def export_declaration_xlsx(
    period_label: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    result = await _result_for_export(db, user, period_label)
    data = export_xlsx(result)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": f'attachment; filename="ca3_{period_label}.xlsx"'
        },
    )


@router.get("/{period_label}/export/zip")
async def export_declaration_zip(
    period_label: str,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> Response:
    result = await _result_for_export(db, user, period_label)
    doc_ids = [
        uuid.UUID(c.document_id)
        for line in result.lines
        for c in line.contributions
        if c.document_id
    ]
    doc_ids = list(dict.fromkeys(doc_ids))
    paths: list[tuple[str, Path]] = []
    if doc_ids:
        rows = (
            await db.execute(
                select(Document).where(
                    Document.organization_id == user.organization_id,
                    Document.id.in_(doc_ids),
                )
            )
        ).scalars().all()
        for doc in rows:
            paths.append((doc.original_filename, Path(doc.storage_path)))
    data = export_zip_justificatifs(result, paths)
    return Response(
        content=data,
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="ca3_{period_label}_justificatifs.zip"'
        },
    )

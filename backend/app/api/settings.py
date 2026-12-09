from __future__ import annotations

import json
from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.db import get_db
from app.models.entities import Nature, User, VatRegime, VatSettings
from app.schemas.api import NatureOut, VatSettingsOut, VatSettingsUpdate
from app.services.audit import write_audit
from app.services.invoice_service import get_vat_settings

router = APIRouter(prefix="/settings", tags=["settings"])


def _declaration_priority(regime: VatRegime) -> list[str]:
    if regime == VatRegime.reel_simplifie:
        return ["CA12", "acomptes_semestriels", "CA3_optionnelle"]
    return ["CA3"]


@router.get("/vat", response_model=VatSettingsOut)
async def get_settings_vat(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> VatSettingsOut:
    s = await get_vat_settings(db, user.organization_id)
    return VatSettingsOut(
        regime=s.regime.value,
        debit_option=False,  # TVA sur encaissements pour les services — pas d'option débits
        activity_start=s.activity_start,
        franchise_base=s.franchise_base,
        confidence_threshold=s.confidence_threshold,
        asset_threshold_cents=s.asset_threshold_cents,
        require_manual_validation=s.require_manual_validation,
        gift_annual_ceiling_cents=s.gift_annual_ceiling_cents,
        declaration_priority=_declaration_priority(s.regime),
    )


@router.patch("/vat", response_model=VatSettingsOut)
async def patch_settings_vat(
    body: VatSettingsUpdate,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> VatSettingsOut:
    s = await get_vat_settings(db, user.organization_id)
    before = {
        "regime": s.regime.value,
        "confidence_threshold": s.confidence_threshold,
    }
    data = body.model_dump(exclude_unset=True)
    if "regime" in data and data["regime"]:
        s.regime = VatRegime(data.pop("regime"))
    for k, v in data.items():
        setattr(s, k, v)
    # Jamais d'option débits dans ce déploiement
    s.debit_option = False
    await write_audit(
        db,
        organization_id=user.organization_id,
        actor_id=user.id,
        entity="vat_settings",
        entity_id=str(s.id),
        action="update",
        before=before,
        after={"regime": s.regime.value},
    )
    await db.commit()
    return await get_settings_vat(db=db, user=user)


@router.get("/natures", response_model=list[NatureOut])
async def list_natures(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> list[NatureOut]:
    rows = (
        await db.execute(
            select(Nature)
            .where(Nature.organization_id == user.organization_id)
            .order_by(Nature.label)
        )
    ).scalars().all()
    return [
        NatureOut(
            id=n.id,
            code=n.code,
            label=n.label,
            default_direction=n.default_direction.value,
            default_deduction_coef_milli=n.default_deduction_coef_milli,
            goods_or_services=n.goods_or_services.value,
            is_asset_hint=n.is_asset_hint,
        )
        for n in rows
    ]


@router.get("/vat-rates")
async def vat_rates() -> dict:
    settings = get_settings()
    path = settings.config_path / "vat_rates.json"
    if not path.exists():
        # Dev fallback
        path = Path(__file__).resolve().parents[3] / "config" / "vat_rates.json"
    return json.loads(path.read_text(encoding="utf-8"))

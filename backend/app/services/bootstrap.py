from __future__ import annotations

import json
import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import hash_password
from app.models.entities import (
    Direction,
    GoodsOrServices,
    Nature,
    Organization,
    User,
    VatRegime,
    VatSettings,
)

logger = logging.getLogger(__name__)


def _config_file(name: str) -> Path:
    settings = get_settings()
    candidates = [
        settings.config_path / name,
        Path("/app/config") / name,
        Path(__file__).resolve().parents[3] / "config" / name,
    ]
    for path in candidates:
        if path.exists():
            return path
    raise FileNotFoundError(name)


_INSECURE_PASSWORDS = frozenset(
    {
        "DemoPass!12345",
        "ChangeMeStrong!123",
        "changeme",
        "password",
        "Password1!",
    }
)


async def ensure_bootstrap(db: AsyncSession) -> Organization:
    settings = get_settings()
    existing = (await db.execute(select(Organization).limit(1))).scalar_one_or_none()
    if existing:
        await _ensure_natures(db, existing.id)
        return existing

    if settings.app_env == "production":
        if settings.bootstrap_password in _INSECURE_PASSWORDS:
            raise RuntimeError(
                "BOOTSTRAP_PASSWORD trop faible / valeur d'exemple interdite "
                "en production. Définissez un mot de passe fort unique avant "
                "le premier démarrage."
            )
        if settings.app_secret_key in {
            "change-me-to-a-long-random-string",
            "dev-secret-change-me",
        }:
            raise RuntimeError(
                "APP_SECRET_KEY doit être changé avant un déploiement production."
            )

    org = Organization(name="Mon entreprise")
    db.add(org)
    await db.flush()

    user = User(
        organization_id=org.id,
        email=settings.bootstrap_email.lower(),
        password_hash=hash_password(settings.bootstrap_password),
        role="owner",
    )
    db.add(user)

    try:
        regime = VatRegime(settings.default_vat_regime)
    except ValueError:
        regime = VatRegime.reel_normal_mensuel

    db.add(
        VatSettings(
            organization_id=org.id,
            regime=regime,
            debit_option=False,
            confidence_threshold=settings.extraction_confidence_threshold,
            asset_threshold_cents=settings.asset_threshold_cents,
            require_manual_validation=settings.require_manual_validation,
        )
    )
    await _ensure_natures(db, org.id)
    await db.commit()
    logger.info("Bootstrap OK — utilisateur %s", settings.bootstrap_email)
    return org


async def _ensure_natures(db: AsyncSession, org_id) -> None:
    count = (
        await db.execute(select(Nature).where(Nature.organization_id == org_id))
    ).scalars().first()
    if count:
        return
    natures = json.loads(_config_file("natures.json").read_text(encoding="utf-8"))
    for item in natures:
        db.add(
            Nature(
                organization_id=org_id,
                code=item["code"],
                label=item["label"],
                default_direction=Direction(item["default_direction"]),
                default_deduction_coef_milli=item.get("default_deduction_coef_milli", 1000),
                goods_or_services=GoodsOrServices(item["goods_or_services"]),
                is_asset_hint=item.get("is_asset_hint", False),
                alert_review=item.get("alert_review", False),
            )
        )
    await db.flush()

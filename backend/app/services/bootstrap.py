from __future__ import annotations

import json
import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.security import hash_password, verify_password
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


INSECURE_PASSWORDS = frozenset(
    {
        "DemoPass!12345",
        "ChangeMeStrong!123",
        "changeme",
        "password",
        "Password1!",
        "REPLACE_WITH_STRONG_PASSWORD",
    }
)

INSECURE_SECRET_KEYS = frozenset(
    {
        "change-me-to-a-long-random-string",
        "dev-secret-change-me",
        "dev-secret-change-me-before-production-use",
        "REPLACE_WITH_LONG_RANDOM_STRING",
    }
)


def assert_deploy_secrets(settings: Settings) -> None:
    """Refuse secrets d'exemple hors développement local (localhost)."""
    if settings.is_local_dev:
        return
    if settings.bootstrap_password in INSECURE_PASSWORDS:
        raise RuntimeError(
            "BOOTSTRAP_PASSWORD trop faible / valeur d'exemple interdite hors "
            "développement local. Définissez un mot de passe fort unique avant "
            "le premier démarrage (APP_BASE_URL https ou APP_ENV=production)."
        )
    if len(settings.bootstrap_password) < 12:
        raise RuntimeError(
            "BOOTSTRAP_PASSWORD doit faire au moins 12 caractères hors "
            "développement local."
        )
    if settings.app_secret_key in INSECURE_SECRET_KEYS:
        raise RuntimeError(
            "APP_SECRET_KEY doit être changé avant un déploiement exposé "
            "(valeur d'exemple détectée)."
        )
    if len(settings.app_secret_key) < 24:
        raise RuntimeError(
            "APP_SECRET_KEY trop court (minimum 24 caractères) hors "
            "développement local."
        )


def owner_uses_example_password(password_hash: str) -> bool:
    return any(verify_password(bad, password_hash) for bad in INSECURE_PASSWORDS)


async def warn_if_example_owner_password(
    db: AsyncSession, settings: Settings
) -> None:
    """Avertit sans bloquer le démarrage (sinon impossible de changer le MDP via l'UI)."""
    if settings.is_local_dev:
        return
    owners = (
        await db.execute(select(User).where(User.role == "owner"))
    ).scalars().all()
    for owner in owners:
        if owner_uses_example_password(owner.password_hash):
            logger.warning(
                "Owner %s utilise encore un mot de passe d'exemple — "
                "changez-le dès la connexion (Paramètres).",
                owner.email,
            )


async def ensure_bootstrap(db: AsyncSession) -> Organization:
    settings = get_settings()
    assert_deploy_secrets(settings)

    existing = (await db.execute(select(Organization).limit(1))).scalar_one_or_none()
    if existing:
        await warn_if_example_owner_password(db, settings)
        await _ensure_natures(db, existing.id)
        return existing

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

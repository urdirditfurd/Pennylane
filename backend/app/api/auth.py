from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.db import get_db
from app.core.rate_limit import (
    check_login_rate_limit,
    clear_login_failures,
    record_login_failure,
)
from app.core.security import (
    generate_totp_secret,
    hash_password,
    hash_token,
    new_session_token,
    session_expiry,
    totp_uri,
    verify_password,
    verify_totp,
)
from app.models.entities import Session, User
from app.schemas.api import (
    ChangePasswordRequest,
    LoginRequest,
    MessageOut,
    TotpEnableRequest,
    TotpSetupResponse,
    UserOut,
)
from app.services.audit import write_audit
from app.services.bootstrap import INSECURE_PASSWORDS, owner_uses_example_password

router = APIRouter(prefix="/auth", tags=["auth"])


def _set_session_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        key=settings.session_cookie_name,
        value=token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.session_max_age_seconds,
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    settings = get_settings()
    response.delete_cookie(
        settings.session_cookie_name,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
    )


def _user_out(user: User) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        totp_enabled=user.totp_enabled,
        organization_id=user.organization_id,
        organization_name=user.organization.name if user.organization else "",
        must_change_password=owner_uses_example_password(user.password_hash),
    )


@router.post("/login", response_model=UserOut)
async def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: AsyncSession = Depends(get_db),
) -> UserOut:
    client = request.client.host if request.client else "unknown"
    rate_key = f"{client}:{body.email.lower()}"
    try:
        check_login_rate_limit(rate_key)
    except ValueError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc

    result = await db.execute(
        select(User)
        .where(User.email == body.email.lower())
        .options(selectinload(User.organization))
    )
    user = result.scalar_one_or_none()
    if not user or not verify_password(body.password, user.password_hash):
        record_login_failure(rate_key)
        raise HTTPException(status_code=401, detail="Identifiants invalides")

    if user.totp_enabled:
        if not body.totp_code or not user.totp_secret:
            record_login_failure(rate_key)
            raise HTTPException(status_code=401, detail="Code 2FA requis")
        if not verify_totp(user.totp_secret, body.totp_code):
            record_login_failure(rate_key)
            raise HTTPException(status_code=401, detail="Code 2FA invalide")

    clear_login_failures(rate_key)
    token = new_session_token()
    db.add(
        Session(
            user_id=user.id,
            token_hash=hash_token(token),
            expires_at=session_expiry(),
        )
    )
    await write_audit(
        db,
        organization_id=user.organization_id,
        actor_id=user.id,
        entity="user",
        entity_id=str(user.id),
        action="login",
    )
    await db.commit()

    _set_session_cookie(response, token)
    return _user_out(user)


@router.post("/logout", response_model=MessageOut)
async def logout(
    response: Response,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MessageOut:
    result = await db.execute(
        select(Session).where(
            Session.user_id == user.id, Session.revoked_at.is_(None)
        )
    )
    for sess in result.scalars().all():
        sess.revoked_at = datetime.now(UTC)
    await db.commit()
    _clear_session_cookie(response)
    return MessageOut(message="Déconnecté")


@router.post("/change-password", response_model=MessageOut)
async def change_password(
    body: ChangePasswordRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MessageOut:
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Mot de passe actuel incorrect")
    if body.new_password in INSECURE_PASSWORDS:
        raise HTTPException(
            status_code=400,
            detail="Choisissez un mot de passe qui n'est pas une valeur d'exemple",
        )
    if body.new_password == body.current_password:
        raise HTTPException(
            status_code=400, detail="Le nouveau mot de passe doit être différent"
        )
    if len(body.new_password.encode("utf-8")) > 72:
        raise HTTPException(
            status_code=400,
            detail="Mot de passe trop long (72 octets max, limite bcrypt)",
        )
    try:
        user.password_hash = hash_password(body.new_password)
    except ValueError as exc:
        raise HTTPException(
            status_code=400, detail="Mot de passe invalide pour le hachage"
        ) from exc
    sessions = await db.execute(
        select(Session).where(
            Session.user_id == user.id, Session.revoked_at.is_(None)
        )
    )
    for sess in sessions.scalars().all():
        sess.revoked_at = datetime.now(UTC)
    await write_audit(
        db,
        organization_id=user.organization_id,
        actor_id=user.id,
        entity="user",
        entity_id=str(user.id),
        action="password_changed",
    )
    await db.commit()
    _clear_session_cookie(response)
    return MessageOut(message="Mot de passe modifié — reconnectez-vous")


@router.get("/me", response_model=UserOut)
async def me(user: User = Depends(get_current_user)) -> UserOut:
    return _user_out(user)


@router.post("/totp/setup", response_model=TotpSetupResponse)
async def totp_setup(
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> TotpSetupResponse:
    if user.totp_enabled:
        raise HTTPException(status_code=400, detail="2FA déjà activée")
    secret = generate_totp_secret()
    user.totp_secret = secret
    await db.commit()
    return TotpSetupResponse(secret=secret, otpauth_uri=totp_uri(secret, user.email))


@router.post("/totp/enable", response_model=MessageOut)
async def totp_enable(
    body: TotpEnableRequest,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> MessageOut:
    if not user.totp_secret:
        raise HTTPException(status_code=400, detail="Lancez d'abord /totp/setup")
    if not verify_totp(user.totp_secret, body.code):
        raise HTTPException(status_code=400, detail="Code invalide")
    user.totp_enabled = True
    await write_audit(
        db,
        organization_id=user.organization_id,
        actor_id=user.id,
        entity="user",
        entity_id=str(user.id),
        action="totp_enabled",
    )
    await db.commit()
    return MessageOut(message="2FA activée")

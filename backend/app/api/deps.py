from __future__ import annotations

from datetime import UTC, datetime

from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.core.db import get_db
from app.core.security import hash_token
from app.models.entities import Session, User


async def get_current_user(
    db: AsyncSession = Depends(get_db),
    tva_session: str | None = Cookie(default=None, alias="tva_session"),
) -> User:
    if not tva_session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Non authentifié"
        )
    token_hash = hash_token(tva_session)
    result = await db.execute(
        select(Session)
        .where(Session.token_hash == token_hash, Session.revoked_at.is_(None))
        .options(selectinload(Session.user).selectinload(User.organization))
    )
    session = result.scalar_one_or_none()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Session invalide"
        )
    expires = session.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=UTC)
    if expires < datetime.now(UTC):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Session expirée"
        )
    return session.user

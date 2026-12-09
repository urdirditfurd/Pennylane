import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import bcrypt
import pyotp

from app.core.config import get_settings


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(
            password.encode("utf-8"), password_hash.encode("utf-8")
        )
    except ValueError:
        return False


def generate_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(secret: str, email: str) -> str:
    settings = get_settings()
    return pyotp.TOTP(secret).provisioning_uri(
        name=email, issuer_name=settings.app_name
    )


def verify_totp(secret: str, code: str) -> bool:
    return pyotp.TOTP(secret).verify(code, valid_window=1)


def new_session_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    settings = get_settings()
    return hmac.new(
        settings.app_secret_key.encode(),
        token.encode(),
        hashlib.sha256,
    ).hexdigest()


def session_expiry() -> datetime:
    settings = get_settings()
    return datetime.now(UTC) + timedelta(seconds=settings.session_max_age_seconds)


def sha256_file_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

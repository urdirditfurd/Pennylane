"""Garde-fous bootstrap / cookie Secure."""

from __future__ import annotations

import pytest

from app.core.config import Settings
from app.services.bootstrap import (
    INSECURE_SECRET_KEYS,
    assert_deploy_secrets,
)


def test_cookie_secure_follows_https_base_url() -> None:
    s = Settings(
        app_env="development",
        app_base_url="https://tva.example.com",
        session_cookie_secure=None,
    )
    assert s.cookie_secure is True
    assert s.is_local_dev is False


def test_cookie_secure_local_http() -> None:
    s = Settings(
        app_env="development",
        app_base_url="http://localhost:8000",
        session_cookie_secure=None,
    )
    assert s.cookie_secure is False
    assert s.is_local_dev is True


def test_cookie_secure_explicit_override() -> None:
    s = Settings(
        app_env="development",
        app_base_url="http://localhost:8000",
        session_cookie_secure=True,
    )
    assert s.cookie_secure is True


def test_assert_deploy_secrets_blocks_example_on_https() -> None:
    s = Settings(
        app_env="development",
        app_base_url="https://tva.example.com",
        bootstrap_password="DemoPass!12345",
        app_secret_key="dev-secret-change-me-before-production-use",
    )
    with pytest.raises(RuntimeError, match="BOOTSTRAP_PASSWORD"):
        assert_deploy_secrets(s)


def test_assert_deploy_secrets_blocks_example_secret_key() -> None:
    assert "dev-secret-change-me-before-production-use" in INSECURE_SECRET_KEYS
    s = Settings(
        app_env="development",
        app_base_url="https://tva.example.com",
        bootstrap_password="UnMotDePasseFort!99",
        app_secret_key="dev-secret-change-me-before-production-use",
    )
    with pytest.raises(RuntimeError, match="APP_SECRET_KEY"):
        assert_deploy_secrets(s)


def test_assert_deploy_secrets_allows_local_demo() -> None:
    s = Settings(
        app_env="development",
        app_base_url="http://localhost:8000",
        bootstrap_password="DemoPass!12345",
        app_secret_key="dev-secret-change-me",
    )
    assert_deploy_secrets(s)

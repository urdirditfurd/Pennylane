from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "TVA Facile"
    app_env: str = "development"
    app_secret_key: str = "dev-secret-change-me"
    app_base_url: str = "http://localhost:8000"
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    bootstrap_email: str = "demo@example.com"
    bootstrap_password: str = "DemoPass!12345"

    database_url: str = (
        "postgresql+asyncpg://tvafacile:tvafacile@localhost:5432/tvafacile"
    )
    redis_url: str = "redis://localhost:6379/0"

    documents_path: Path = Path("/data/documents")
    config_path: Path = Path("/app/config")

    anthropic_api_key: str = ""
    anthropic_model: str = "claude-sonnet-4-20250514"
    extraction_confidence_threshold: float = 0.85

    default_vat_regime: str = "reel_normal_mensuel"
    asset_threshold_cents: int = 50_000
    require_manual_validation: bool = True

    session_cookie_name: str = "tva_session"
    session_max_age_seconds: int = 60 * 60 * 24 * 14
    critical_fields: tuple[str, ...] = (
        "invoice_date",
        "total_ttc_cents",
        "total_tva_cents",
        "vat_lines",
    )

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def has_anthropic_key(self) -> bool:
        return bool(self.anthropic_api_key.strip())


@lru_cache
def get_settings() -> Settings:
    return Settings()

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import auth, declarations, documents, invoices, settings as settings_api
from app.core.config import get_settings
from app.core.db import Base, SessionLocal, engine
from app.core.schema_migrate import ensure_schema_patches
from app.services.bootstrap import ensure_bootstrap

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("tvafacile")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings = get_settings()
    settings.documents_path.mkdir(parents=True, exist_ok=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await ensure_schema_patches(conn)
    async with SessionLocal() as db:
        await ensure_bootstrap(db)
    logger.info("TVA Facile API prête (env=%s)", settings.app_env)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(auth.router, prefix="/api")
    app.include_router(documents.router, prefix="/api")
    app.include_router(invoices.router, prefix="/api")
    app.include_router(settings_api.router, prefix="/api")
    app.include_router(declarations.router, prefix="/api")

    @app.get("/api/health")
    async def health() -> dict:
        return {
            "status": "ok",
            "app": settings.app_name,
            "disclaimer": (
                "Outil d'aide à la préparation. Vérifier avec la notice "
                "officielle du formulaire en vigueur ou avec votre expert-comptable."
            ),
        }

    return app


app = create_app()

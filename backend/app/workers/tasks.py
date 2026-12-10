from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.core.config import get_settings
from app.core.db import SessionLocal
from app.models.entities import (
    Document,
    DocumentStatus,
    ExtractionJob,
    Invoice,
    InvoiceStatus,
    Nature,
)
from app.services.extraction.factory import get_extraction_provider, get_fallback_provider
from app.services.invoice_service import (
    apply_extraction_to_invoice,
    detect_duplicate,
    find_nature_by_code,
    get_vat_settings,
    upsert_third_party,
)
from app.services.vat_math import VatLineCents, check_invoice_consistency

logger = logging.getLogger(__name__)


async def enqueue_extraction(document_id: str, invoice_id: str, organization_id: str) -> None:
    """Essaie Redis/ARQ ; sinon traite en process (dev / sans worker)."""
    settings = get_settings()
    try:
        from arq import create_pool
        from arq.connections import RedisSettings

        redis = await create_pool(RedisSettings.from_dsn(settings.redis_url))
        await redis.enqueue_job(
            "extract_document",
            document_id,
            invoice_id,
            organization_id,
        )
        await redis.close()
        return
    except Exception as exc:  # noqa: BLE001
        logger.warning("Queue indisponible (%s) — extraction synchrone", exc)
        await extract_document({}, document_id, invoice_id, organization_id)


async def extract_document(
    ctx: dict,
    document_id: str,
    invoice_id: str,
    organization_id: str,
) -> None:
    settings = get_settings()
    async with SessionLocal() as db:
        doc = (
            await db.execute(select(Document).where(Document.id == UUID(document_id)))
        ).scalar_one_or_none()
        inv = (
            await db.execute(
                select(Invoice)
                .where(Invoice.id == UUID(invoice_id))
                .options(selectinload(Invoice.vat_lines))
            )
        ).scalar_one_or_none()
        if not doc or not inv:
            logger.error("Document/invoice introuvable pour extraction")
            return

        job = ExtractionJob(
            organization_id=UUID(organization_id),
            document_id=doc.id,
            invoice_id=inv.id,
            provider="pending",
            status="running",
        )
        db.add(job)
        await db.flush()

        path = Path(doc.storage_path)
        provider = get_extraction_provider()
        try:
            outcome = await provider.extract(path, doc.mime_type)
        except Exception as exc:  # noqa: BLE001
            logger.exception("Provider principal échoué: %s", exc)
            try:
                outcome = await get_fallback_provider().extract(path, doc.mime_type)
            except Exception as exc2:  # noqa: BLE001
                logger.exception("Repli Tesseract échoué: %s", exc2)
                doc.status = DocumentStatus.failed
                inv.status = InvoiceStatus.to_review
                job.status = "failed"
                job.error_message = str(exc2)
                job.finished_at = datetime.now(UTC)
                await db.commit()
                return

        extracted = outcome.result
        usage = outcome.usage
        job.provider = usage.provider
        job.input_bytes = usage.input_bytes
        job.input_tokens = usage.input_tokens
        job.output_tokens = usage.output_tokens
        job.estimated_cost_usd_micros = usage.estimated_cost_usd_micros
        # Ne jamais logger la clé API — uniquement le coût et le provider
        logger.info(
            "extraction done provider=%s bytes=%s cost_usd_micros=%s doc=%s",
            usage.provider,
            usage.input_bytes,
            usage.estimated_cost_usd_micros,
            document_id,
        )

        vat_settings = await get_vat_settings(db, UUID(organization_id))
        third_party = await upsert_third_party(
            db,
            UUID(organization_id),
            name=extracted.third_party_name,
            siren=extracted.siren,
            siret=extracted.siret,
            vat_intra=extracted.vat_intra,
        )
        nature = await find_nature_by_code(
            db, UUID(organization_id), extracted.nature_code
        )
        if third_party and third_party.default_nature_id and not nature:
            nature = (
                await db.execute(
                    select(Nature).where(Nature.id == third_party.default_nature_id)
                )
            ).scalar_one_or_none()

        lines = [
            VatLineCents(l.rate_bp, l.base_ht_cents, l.vat_cents)
            for l in extracted.vat_lines
        ]
        consistency = check_invoice_consistency(
            lines,
            extracted.total_ht_cents,
            extracted.total_tva_cents,
            extracted.total_ttc_cents,
        )
        duplicate = await detect_duplicate(
            db,
            UUID(organization_id),
            third_party_id=third_party.id if third_party else None,
            invoice_number=extracted.invoice_number,
            invoice_date=extracted.invoice_date,
            total_ttc_cents=extracted.total_ttc_cents,
            exclude_id=inv.id,
        )

        apply_extraction_to_invoice(
            inv,
            extracted,
            third_party=third_party,
            nature=nature,
            asset_threshold_cents=vat_settings.asset_threshold_cents,
            confidence_threshold=vat_settings.confidence_threshold,
            critical_fields=settings.critical_fields,
            require_manual_validation=vat_settings.require_manual_validation,
            consistency_ok=consistency.ok,
            duplicate=duplicate,
        )
        # MVP : toujours à vérifier si require_manual_validation
        if vat_settings.require_manual_validation:
            inv.status = InvoiceStatus.to_review

        doc.status = DocumentStatus.ready
        job.status = "done"
        job.finished_at = datetime.now(UTC)
        await db.commit()


class WorkerSettings:
    functions = [extract_document]
    redis_settings = None

    @classmethod
    def configure(cls) -> None:
        from arq.connections import RedisSettings

        cls.redis_settings = RedisSettings.from_dsn(get_settings().redis_url)

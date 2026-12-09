from __future__ import annotations

import uuid
from pathlib import Path

import aiofiles
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.db import get_db
from app.core.security import sha256_file_bytes
from app.models.entities import (
    Direction,
    Document,
    DocumentSource,
    DocumentStatus,
    GoodsOrServices,
    Invoice,
    InvoiceStatus,
    User,
)
from app.schemas.api import DocumentOut, UploadResponse
from app.services.audit import write_audit
from app.workers.tasks import enqueue_extraction

router = APIRouter(prefix="/documents", tags=["documents"])

ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".heic", ".pdf", ".webp"}
ALLOWED_MIME = {
    "image/jpeg",
    "image/png",
    "image/heic",
    "image/heif",
    "image/webp",
    "application/pdf",
}


def _doc_out(doc: Document, invoice_id: uuid.UUID | None = None) -> DocumentOut:
    return DocumentOut(
        id=doc.id,
        original_filename=doc.original_filename,
        mime_type=doc.mime_type,
        sha256=doc.sha256,
        status=doc.status.value,
        source=doc.source.value,
        imported_at=doc.imported_at,
        invoice_id=invoice_id,
    )


@router.post("/upload", response_model=UploadResponse)
async def upload_documents(
    files: list[UploadFile] = File(...),
    source: str = "upload",
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
) -> UploadResponse:
    if not files:
        raise HTTPException(status_code=400, detail="Aucun fichier")
    settings = get_settings()
    settings.documents_path.mkdir(parents=True, exist_ok=True)

    src = DocumentSource.photo if source == "photo" else DocumentSource.upload
    outs: list[DocumentOut] = []
    pending_jobs: list[tuple[str, str, str]] = []

    for upload in files:
        filename = upload.filename or "fichier"
        ext = Path(filename).suffix.lower()
        if ext not in ALLOWED_EXT:
            raise HTTPException(
                status_code=400,
                detail=f"Format non supporté : {ext}. Autorisés : {sorted(ALLOWED_EXT)}",
            )
        data = await upload.read()
        if not data:
            raise HTTPException(status_code=400, detail=f"Fichier vide : {filename}")

        digest = sha256_file_bytes(data)
        mime = upload.content_type or "application/octet-stream"
        doc_id = uuid.uuid4()
        storage_name = f"{doc_id}{ext}"
        storage_path = settings.documents_path / str(user.organization_id) / storage_name
        storage_path.parent.mkdir(parents=True, exist_ok=True)

        async with aiofiles.open(storage_path, "wb") as f:
            await f.write(data)

        doc = Document(
            id=doc_id,
            organization_id=user.organization_id,
            storage_path=str(storage_path),
            original_filename=filename,
            mime_type=mime,
            sha256=digest,
            size_bytes=len(data),
            source=src,
            status=DocumentStatus.processing,
        )
        db.add(doc)

        invoice = Invoice(
            organization_id=user.organization_id,
            document_id=doc.id,
            direction=Direction.charge,
            goods_or_services=GoodsOrServices.goods,
            status=InvoiceStatus.processing,
        )
        db.add(invoice)
        await db.flush()

        await write_audit(
            db,
            organization_id=user.organization_id,
            actor_id=user.id,
            entity="document",
            entity_id=str(doc.id),
            action="upload",
            after={"filename": filename, "sha256": digest},
        )
        outs.append(_doc_out(doc, invoice.id))
        pending_jobs.append(
            (str(doc.id), str(invoice.id), str(user.organization_id))
        )

    # Commit avant d'enfiler : le worker ouvre une autre session
    await db.commit()
    for document_id, invoice_id, organization_id in pending_jobs:
        await enqueue_extraction(document_id, invoice_id, organization_id)
    return UploadResponse(
        documents=outs,
        message=f"{len(outs)} fichier(s) importé(s) — extraction en cours",
    )


@router.get("/{document_id}/file")
async def get_document_file(
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    user: User = Depends(get_current_user),
):
    from fastapi.responses import FileResponse

    result = await db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == user.organization_id,
        )
    )
    doc = result.scalar_one_or_none()
    if not doc:
        raise HTTPException(status_code=404, detail="Document introuvable")
    path = Path(doc.storage_path)
    if not path.exists():
        raise HTTPException(status_code=404, detail="Fichier manquant sur le disque")
    # inline : permet l'aperçu PDF/image dans le navigateur (pas de téléchargement forcé)
    return FileResponse(
        path,
        media_type=doc.mime_type,
        filename=doc.original_filename,
        content_disposition_type="inline",
    )

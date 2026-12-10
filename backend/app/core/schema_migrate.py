"""Ajoute les colonnes / tables manquantes après create_all (Postgres)."""

from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

logger = logging.getLogger(__name__)

# (table, column, DDL fragment after ADD COLUMN)
_INVOICE_COLUMNS: tuple[tuple[str, str], ...] = (
    ("vat_return_id", "UUID REFERENCES vat_returns(id)"),
    ("regularization_needed", "BOOLEAN NOT NULL DEFAULT false"),
)


async def ensure_schema_patches(conn: AsyncConnection) -> None:
    """Idempotent : ADD COLUMN IF NOT EXISTS pour les évolutions post-MVP."""
    for column, ddl in _INVOICE_COLUMNS:
        await conn.execute(
            text(
                f"ALTER TABLE invoices ADD COLUMN IF NOT EXISTS {column} {ddl}"
            )
        )
        logger.info("schema: invoices.%s OK", column)

    await conn.execute(
        text(
            "CREATE INDEX IF NOT EXISTS ix_invoices_vat_return_id "
            "ON invoices (vat_return_id)"
        )
    )

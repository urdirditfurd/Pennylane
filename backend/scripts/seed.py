#!/usr/bin/env python3
"""Seed : 10 factures fictives multi-taux (dont restaurant 10 % + 20 %)."""

from __future__ import annotations

import asyncio
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select

from app.core.db import SessionLocal, engine, Base
from app.models.entities import (
    Direction,
    Document,
    DocumentSource,
    DocumentStatus,
    GoodsOrServices,
    Invoice,
    InvoiceStatus,
    InvoiceVatLine,
    Nature,
    ThirdParty,
)
from app.services.bootstrap import ensure_bootstrap


SEED_INVOICES = [
    {
        "key": "restaurant",
        "third_party": "Le Bistrot du Port",
        "siren": "123456789",
        "number": "T-88421",
        "date": date(2026, 1, 15),
        "direction": "charge",
        "gos": "services",
        "nature": "repas",
        "lines": [(1000, 2800, 280), (2000, 1200, 240)],
    },
    {
        "key": "saas",
        "third_party": "CloudTools SAS",
        "siren": "111222333",
        "number": "CT-2026-019",
        "date": date(2026, 1, 2),
        "direction": "charge",
        "gos": "services",
        "nature": "saas",
        "lines": [(2000, 4900, 980)],
    },
    {
        "key": "telecom",
        "third_party": "Orange Pro",
        "siren": "380129866",
        "number": "FC-778812",
        "date": date(2026, 1, 5),
        "direction": "charge",
        "gos": "services",
        "nature": "telecom",
        "lines": [(2000, 3333, 667)],
    },
    {
        "key": "carburant",
        "third_party": "Station Total",
        "siren": "542065479",
        "number": "TK-99102",
        "date": date(2026, 1, 8),
        "direction": "charge",
        "gos": "goods",
        "nature": "carburant",
        "coef": 800,
        "lines": [(2000, 5500, 1100)],
    },
    {
        "key": "fournitures",
        "third_party": "Bureau Plus",
        "siren": "401234567",
        "number": "BP-4401",
        "date": date(2026, 1, 10),
        "direction": "charge",
        "gos": "goods",
        "nature": "fournitures",
        "lines": [(2000, 2500, 500)],
    },
    {
        "key": "immo",
        "third_party": "InfoMatériel",
        "siren": "509876543",
        "number": "IM-2026-7",
        "date": date(2026, 1, 12),
        "direction": "charge",
        "gos": "goods",
        "nature": "immobilisation",
        "is_immo": True,
        "lines": [(2000, 120000, 24000)],
    },
    {
        "key": "honoraires",
        "third_party": "Cabinet Durand",
        "siren": "320123456",
        "number": "H-2601",
        "date": date(2026, 1, 20),
        "direction": "charge",
        "gos": "services",
        "nature": "honoraires",
        "lines": [(2000, 150000, 30000)],
    },
    {
        "key": "alimentation",
        "third_party": "Carrefour Market",
        "siren": "451321335",
        "number": "TK-supermarket",
        "date": date(2026, 1, 18),
        "direction": "charge",
        "gos": "goods",
        "nature": "alimentation",
        "lines": [(550, 1800, 99), (2000, 420, 84)],
    },
    {
        "key": "vente_service",
        "third_party": "Client Alpha SARL",
        "siren": "800123456",
        "number": "FAC-2026-001",
        "date": date(2026, 1, 22),
        "payment_date": date(2026, 1, 28),
        "direction": "produit",
        "gos": "services",
        "nature": "ventes_prestations",
        "lines": [(2000, 200000, 40000)],
    },
    {
        "key": "vente_biens",
        "third_party": "Client Beta",
        "siren": "800654321",
        "number": "FAC-2026-002",
        "date": date(2026, 1, 25),
        "direction": "produit",
        "gos": "goods",
        "nature": "ventes_marchandises",
        "lines": [(2000, 80000, 16000), (1000, 5000, 500)],
    },
]


async def main() -> None:
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with SessionLocal() as db:
        org = await ensure_bootstrap(db)
        natures = {
            n.code: n
            for n in (
                await db.execute(select(Nature).where(Nature.organization_id == org.id))
            ).scalars().all()
        }

        existing = (
            await db.execute(
                select(Invoice).where(Invoice.organization_id == org.id).limit(1)
            )
        ).scalar_one_or_none()
        if existing:
            print("Seed déjà présent — abandon")
            return

        for item in SEED_INVOICES:
            tp = ThirdParty(
                organization_id=org.id,
                name=item["third_party"],
                siren=item.get("siren"),
            )
            db.add(tp)
            await db.flush()

            # Document factice (pas de fichier binaire requis pour le seed liste)
            doc = Document(
                organization_id=org.id,
                storage_path=f"seed/{item['key']}.txt",
                original_filename=f"seed_{item['key']}.pdf",
                mime_type="application/pdf",
                sha256="0" * 64,
                size_bytes=0,
                source=DocumentSource.seed,
                status=DocumentStatus.ready,
            )
            db.add(doc)
            await db.flush()

            lines = item["lines"]
            ht = sum(x[1] for x in lines)
            tva = sum(x[2] for x in lines)
            nature = natures.get(item["nature"])
            inv = Invoice(
                organization_id=org.id,
                document_id=doc.id,
                direction=Direction(item["direction"]),
                goods_or_services=GoodsOrServices(item["gos"]),
                third_party_id=tp.id,
                nature_id=nature.id if nature else None,
                invoice_number=item["number"],
                invoice_date=item["date"],
                payment_date=item.get("payment_date"),
                currency="EUR",
                total_ht_cents=ht,
                total_tva_cents=tva,
                total_ttc_cents=ht + tva,
                deduction_coef_milli=item.get("coef", 1000),
                is_immobilisation=item.get("is_immo", False),
                immobilisation_suggested=ht >= 50_000 and item["direction"] == "charge",
                status=InvoiceStatus.to_review,
                vat_lines=[
                    InvoiceVatLine(rate_bp=r, base_ht_cents=b, vat_cents=v)
                    for r, b, v in lines
                ],
            )
            db.add(inv)

        await db.commit()
        print(f"Seed OK — {len(SEED_INVOICES)} factures pour org {org.id}")


if __name__ == "__main__":
    asyncio.run(main())

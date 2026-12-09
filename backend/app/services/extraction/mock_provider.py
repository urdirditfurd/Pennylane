from __future__ import annotations

from datetime import date
from pathlib import Path

from app.services.extraction.provider import ExtractionOutcome, ExtractionProvider, ExtractionUsage
from app.services.extraction.schema import ExtractedVatLine, ExtractionResult

# Jeux prédéfinis indexés par motif de nom de fichier (seed / démo sans clé API)
SEED_FIXTURES: dict[str, ExtractionResult] = {
    "restaurant": ExtractionResult(
        third_party_name="Le Bistrot du Port",
        siren="123456789",
        vat_intra="FR12123456789",
        invoice_number="T-88421",
        invoice_date=date(2026, 1, 15),
        payment_method="CB",
        currency="EUR",
        direction="charge",
        goods_or_services="services",
        nature_code="repas",
        vat_lines=[
            ExtractedVatLine(rate_bp=1000, base_ht_cents=2800, vat_cents=280, confidence=0.92),
            ExtractedVatLine(rate_bp=2000, base_ht_cents=1200, vat_cents=240, confidence=0.91),
        ],
        total_ht_cents=4000,
        total_tva_cents=520,
        total_ttc_cents=4520,
        field_confidences={
            "invoice_date": 0.95,
            "total_ttc_cents": 0.94,
            "total_tva_cents": 0.93,
            "vat_lines": 0.91,
            "third_party_name": 0.9,
        },
        provider="mock",
    ),
    "default": ExtractionResult(
        third_party_name="Fournisseur Démo SAS",
        siren="987654321",
        invoice_number="F-1000",
        invoice_date=date(2026, 2, 1),
        currency="EUR",
        direction="charge",
        goods_or_services="goods",
        nature_code="fournitures",
        vat_lines=[
            ExtractedVatLine(rate_bp=2000, base_ht_cents=10000, vat_cents=2000, confidence=0.88),
        ],
        total_ht_cents=10000,
        total_tva_cents=2000,
        total_ttc_cents=12000,
        field_confidences={
            "invoice_date": 0.88,
            "total_ttc_cents": 0.9,
            "total_tva_cents": 0.88,
            "vat_lines": 0.88,
        },
        provider="mock",
    ),
}


class MockSeedExtractionProvider(ExtractionProvider):
    """Provider de démo sans clé API — pour seed et tests locaux."""

    name = "mock"

    async def extract(self, file_path: Path, mime_type: str) -> ExtractionOutcome:
        key = "default"
        name = file_path.name.lower()
        for motif in SEED_FIXTURES:
            if motif != "default" and motif in name:
                key = motif
                break
        result = SEED_FIXTURES[key].model_copy(deep=True)
        result.provider = self.name
        usage = ExtractionUsage(
            provider=self.name,
            input_bytes=file_path.stat().st_size if file_path.exists() else 0,
            estimated_cost_usd_micros=0,
        )
        return ExtractionOutcome(result=result, usage=usage)

from __future__ import annotations

import re
import shutil
import subprocess
from datetime import date
from pathlib import Path

from app.services.extraction.provider import ExtractionOutcome, ExtractionProvider, ExtractionUsage
from app.services.extraction.schema import ExtractedVatLine, ExtractionResult


class TesseractExtractionProvider(ExtractionProvider):
    """Repli hors ligne — extraction heuristique limitée."""

    name = "tesseract"

    async def extract(self, file_path: Path, mime_type: str) -> ExtractionOutcome:
        if not shutil.which("tesseract"):
            raise RuntimeError("tesseract non installé")

        txt_path = file_path.with_suffix("")
        subprocess.run(
            ["tesseract", str(file_path), str(txt_path), "-l", "fra+eng"],
            check=True,
            capture_output=True,
        )
        text = Path(str(txt_path) + ".txt").read_text(encoding="utf-8", errors="ignore")

        amounts: list[int] = []
        for m in re.findall(r"(\d+[.,]\d{2})\s*€?", text):
            # Conversion en centimes sans float (évite 10.10 → 1009)
            normalized = m.replace(",", ".")
            euros, cents = normalized.split(".")
            amounts.append(int(euros) * 100 + int(cents))
        ttc = max(amounts) if amounts else 0
        # Hypothèse basique 20 %
        ht = (ttc * 10000) // 12000 if ttc else 0
        vat = ttc - ht

        date_match = re.search(r"(\d{2})[/-](\d{2})[/-](\d{4})", text)
        inv_date = None
        if date_match:
            d, m, y = date_match.groups()
            inv_date = date(int(y), int(m), int(d))

        result = ExtractionResult(
            third_party_name=None,
            invoice_date=inv_date,
            currency="EUR",
            direction="charge",
            goods_or_services="goods",
            vat_lines=[
                ExtractedVatLine(
                    rate_bp=2000, base_ht_cents=ht, vat_cents=vat, confidence=0.4
                )
            ]
            if ttc
            else [],
            total_ht_cents=ht,
            total_tva_cents=vat,
            total_ttc_cents=ttc,
            field_confidences={
                "invoice_date": 0.4 if inv_date else 0.1,
                "total_ttc_cents": 0.4 if ttc else 0.1,
                "total_tva_cents": 0.3,
                "vat_lines": 0.3,
            },
            provider=self.name,
            raw_notes="Repli Tesseract — vérification manuelle obligatoire",
        )
        usage = ExtractionUsage(
            provider=self.name,
            input_bytes=file_path.stat().st_size,
            estimated_cost_usd_micros=0,
        )
        return ExtractionOutcome(result=result, usage=usage)

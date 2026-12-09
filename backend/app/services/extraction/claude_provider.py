from __future__ import annotations

import base64
import json
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.services.extraction.image_prep import prepare_image_for_vision
from app.services.extraction.provider import ExtractionOutcome, ExtractionProvider, ExtractionUsage
from app.services.extraction.schema import ExtractionResult

SYSTEM_PROMPT = """Tu extrais les données d'une facture ou ticket français pour la TVA.
Réponds UNIQUEMENT avec un JSON valide selon le schéma demandé.
Montants en centimes entiers (12,34 € = 1234).
Taux en points de base (20 % = 2000, 10 % = 1000, 5,5 % = 550, 2,1 % = 210).
Une facture peut avoir plusieurs taux : une entrée par taux dans vat_lines.
field_confidences : score 0..1 pour invoice_date, total_ttc_cents, total_tva_cents, vat_lines, third_party_name, invoice_number.
"""

SCHEMA_HINT = {
    "third_party_name": "string|null",
    "siren": "string|null",
    "siret": "string|null",
    "vat_intra": "string|null",
    "invoice_number": "string|null",
    "invoice_date": "YYYY-MM-DD|null",
    "payment_date": "YYYY-MM-DD|null",
    "payment_method": "string|null",
    "currency": "EUR",
    "direction": "charge|produit",
    "goods_or_services": "goods|services",
    "nature_code": "string|null",
    "vat_lines": [
        {
            "rate_bp": 2000,
            "base_ht_cents": 0,
            "vat_cents": 0,
            "confidence": 0.9,
        }
    ],
    "total_ht_cents": 0,
    "total_tva_cents": 0,
    "total_ttc_cents": 0,
    "autoliquidation": False,
    "field_confidences": {
        "invoice_date": 0.9,
        "total_ttc_cents": 0.9,
        "total_tva_cents": 0.9,
        "vat_lines": 0.9,
    },
}


# Coûts approximatifs USD / MTok (Sonnet) — journalisation indicative
INPUT_USD_PER_MTOK = 3.0
OUTPUT_USD_PER_MTOK = 15.0


class ClaudeExtractionProvider(ExtractionProvider):
    name = "claude"

    async def extract(self, file_path: Path, mime_type: str) -> ExtractionOutcome:
        settings = get_settings()
        if not settings.has_anthropic_key:
            raise RuntimeError("ANTHROPIC_API_KEY manquante")

        prepared, input_bytes = prepare_image_for_vision(file_path)
        media_type = "image/jpeg" if prepared.suffix.lower() in {".jpg", ".jpeg"} else mime_type
        if prepared.suffix.lower() == ".pdf" or mime_type == "application/pdf":
            # Pour PDF : on envoie en document base64 (API Messages)
            b64 = base64.standard_b64encode(prepared.read_bytes()).decode()
            content_block: dict = {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": b64,
                },
            }
            input_bytes = prepared.stat().st_size
        else:
            b64 = base64.standard_b64encode(prepared.read_bytes()).decode()
            content_block = {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": media_type if media_type.startswith("image/") else "image/jpeg",
                    "data": b64,
                },
            }

        payload = {
            "model": settings.anthropic_model,
            "max_tokens": 2048,
            "system": SYSTEM_PROMPT,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        content_block,
                        {
                            "type": "text",
                            "text": (
                                "Extrais la facture. Schéma attendu : "
                                + json.dumps(SCHEMA_HINT, ensure_ascii=False)
                            ),
                        },
                    ],
                }
            ],
        }

        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": settings.anthropic_api_key,
                    "anthropic-version": "2023-06-01",
                    "content-type": "application/json",
                },
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()

        text = ""
        for block in data.get("content", []):
            if block.get("type") == "text":
                text += block.get("text", "")
        text = text.strip()
        if text.startswith("```"):
            text = text.strip("`")
            if text.startswith("json"):
                text = text[4:].strip()

        parsed = json.loads(text)
        result = ExtractionResult.model_validate(parsed)
        result.provider = self.name

        usage_raw = data.get("usage", {})
        in_tok = usage_raw.get("input_tokens")
        out_tok = usage_raw.get("output_tokens")
        cost_micros = None
        if in_tok is not None and out_tok is not None:
            cost_usd = (in_tok / 1_000_000) * INPUT_USD_PER_MTOK + (
                out_tok / 1_000_000
            ) * OUTPUT_USD_PER_MTOK
            cost_micros = int(cost_usd * 1_000_000)

        usage = ExtractionUsage(
            provider=self.name,
            input_bytes=input_bytes,
            input_tokens=in_tok,
            output_tokens=out_tok,
            estimated_cost_usd_micros=cost_micros,
        )
        return ExtractionOutcome(result=result, usage=usage)

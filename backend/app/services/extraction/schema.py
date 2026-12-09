from __future__ import annotations

from datetime import date
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator


class ExtractedVatLine(BaseModel):
    rate_bp: int = Field(..., description="Taux en points de base, ex. 2000 = 20%")
    base_ht_cents: int
    vat_cents: int
    confidence: float = Field(ge=0.0, le=1.0, default=0.5)


class ExtractionResult(BaseModel):
    """JSON strict renvoyé par tout ExtractionProvider."""

    third_party_name: Optional[str] = None
    siren: Optional[str] = None
    siret: Optional[str] = None
    vat_intra: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    payment_date: Optional[date] = None
    payment_method: Optional[str] = None
    currency: str = "EUR"
    direction: Literal["charge", "produit"] = "charge"
    goods_or_services: Literal["goods", "services"] = "goods"
    nature_code: Optional[str] = None
    vat_lines: list[ExtractedVatLine] = Field(default_factory=list)
    total_ht_cents: int = 0
    total_tva_cents: int = 0
    total_ttc_cents: int = 0
    autoliquidation: bool = False
    field_confidences: dict[str, float] = Field(default_factory=dict)
    provider: str = "unknown"
    raw_notes: Optional[str] = None

    @field_validator("currency")
    @classmethod
    def upper_currency(cls, v: str) -> str:
        return v.upper()

    def critical_below_threshold(self, threshold: float, critical: tuple[str, ...]) -> list[str]:
        low: list[str] = []
        for field in critical:
            conf = self.field_confidences.get(field)
            if conf is None and field == "vat_lines":
                if self.vat_lines:
                    conf = min(line.confidence for line in self.vat_lines)
                else:
                    conf = 0.0
            if conf is None:
                conf = 0.0
            if conf < threshold:
                low.append(field)
        return low

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

from app.services.extraction.schema import ExtractionResult


@dataclass
class ExtractionUsage:
    provider: str
    input_bytes: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    estimated_cost_usd_micros: int | None = None


@dataclass
class ExtractionOutcome:
    result: ExtractionResult
    usage: ExtractionUsage


class ExtractionProvider(ABC):
    """Abstraction minimale : extract(file) -> JSON validé."""

    name: str

    @abstractmethod
    async def extract(self, file_path: Path, mime_type: str) -> ExtractionOutcome:
        raise NotImplementedError

from __future__ import annotations

import logging

from app.core.config import get_settings
from app.services.extraction.claude_provider import ClaudeExtractionProvider
from app.services.extraction.mock_provider import MockSeedExtractionProvider
from app.services.extraction.provider import ExtractionProvider
from app.services.extraction.tesseract_provider import TesseractExtractionProvider

logger = logging.getLogger(__name__)


def get_extraction_provider() -> ExtractionProvider:
    settings = get_settings()
    if settings.has_anthropic_key:
        return ClaudeExtractionProvider()
    logger.warning(
        "ANTHROPIC_API_KEY absente — utilisation du provider mock (données de démo)"
    )
    return MockSeedExtractionProvider()


def get_fallback_provider() -> ExtractionProvider:
    return TesseractExtractionProvider()

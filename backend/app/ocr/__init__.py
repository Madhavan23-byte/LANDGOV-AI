"""
LandGov AI — Optical Character Recognition (OCR) Engine Subsystem.

Provides:
- BaseOCREngine interface and adapters (TesseractEngine, SimulatedOCREngine)
- Token-level bounding box normalization and confidence scoring
- IndicTransliterationService for auxiliary ISO 15919 Romanization
- OCRService for page and document-level text extraction orchestration
"""

from app.ocr.engine import (
    BaseOCREngine,
    OCRPageResult,
    OCRToken,
    SimulatedOCREngine,
    TesseractEngine,
)
from app.ocr.service import OCRService
from app.ocr.transliteration import IndicTransliterationService

__all__ = [
    "BaseOCREngine",
    "TesseractEngine",
    "SimulatedOCREngine",
    "OCRToken",
    "OCRPageResult",
    "IndicTransliterationService",
    "OCRService",
]

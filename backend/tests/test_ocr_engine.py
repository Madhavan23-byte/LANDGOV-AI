"""
LandGov AI — OCR Engine & Indic Transliteration Unit Tests.

Validates:
- IndicTransliterationService for Tamil and Devanagari (ISO 15919)
- Pure ASCII pass-through behavior
- OCREngine adapter interface and telemetry
- Token-level bounding box and confidence extraction
- Detection of empty, blank, and unreadable scans
- Tesseract availability detection and graceful unavailable error raising
"""

import numpy as np
import pytest

from app.core.exceptions import OCREngineUnavailableError
from app.ocr.engine import (
    OCRPageResult,
    OCRToken,
    SimulatedOCREngine,
    TesseractEngine,
)
from app.ocr.transliteration import IndicTransliterationService


def _create_synthetic_text_image() -> np.ndarray:
    """Create a synthetic image with high variance so it simulates real text/content."""
    img = np.full((400, 600, 3), 255, dtype=np.uint8)
    img[100:150, 50:350, :] = 0
    img[200:250, 50:400, :] = 50
    return img


def test_indic_transliteration_tamil():
    """Verify ISO 15919 transliteration for Tamil script land record terms."""
    service = IndicTransliterationService()

    sample = "பட்டா எண் 142/5 காஞ்சிபுரம்"
    transliterated = service.transliterate(sample)

    assert transliterated is not None
    assert "paṭṭā" in transliterated
    assert "eṇ" in transliterated
    assert "kāñcipuram" in transliterated


def test_indic_transliteration_hindi():
    """Verify ISO 15919 transliteration for Devanagari (Hindi) script."""
    service = IndicTransliterationService()

    sample = "खसरा संख्या १२४"
    transliterated = service.transliterate(sample)

    assert transliterated is not None
    assert "khasarā" in transliterated
    assert "saṃkhyā" in transliterated


def test_indic_transliteration_ascii_returns_none():
    """Verify that pure ASCII strings return None (no Indic characters present)."""
    service = IndicTransliterationService()
    assert service.transliterate("GOVERNMENT OF TAMIL NADU - 142/5") is None


def test_simulated_ocr_engine_english():
    """Verify simulated engine extracts English tokens, bounding boxes, and confidence."""
    engine = SimulatedOCREngine()
    dummy_img = _create_synthetic_text_image()

    result = engine.extract_page_text(dummy_img, lang="eng")

    assert isinstance(result, OCRPageResult)
    assert len(result.tokens) > 0
    assert result.average_confidence > 75.0
    assert "GOVERNMENT" in result.raw_text
    assert result.is_empty_or_unreadable is False

    # Verify token bounding boxes
    first_token = result.tokens[0]
    assert isinstance(first_token, OCRToken)
    assert len(first_token.bbox) == 4
    assert first_token.confidence > 0.0


def test_simulated_ocr_engine_tamil_and_transliteration():
    """Verify Tamil script extraction and automatic transliteration population."""
    engine = SimulatedOCREngine()
    dummy_img = _create_synthetic_text_image()

    result = engine.extract_page_text(dummy_img, lang="tam")

    assert "தமிழ்நாடு" in result.raw_text
    assert result.transliterated_text is not None
    assert "tamiḻnāṭu" in result.transliterated_text.lower()


def test_simulated_ocr_engine_empty_blank_page():
    """Verify that a solid blank page is recognized as empty/unreadable."""
    engine = SimulatedOCREngine()
    blank_img = np.full((400, 600, 3), 255, dtype=np.uint8)  # Solid white

    result = engine.extract_page_text(blank_img, lang="eng")

    assert result.is_empty_or_unreadable is True
    assert result.raw_text == ""
    assert len(result.tokens) == 0
    assert result.average_confidence == 0.0


def test_tesseract_engine_availability_check():
    """Verify TesseractEngine checks host binary and reports status safely."""
    engine = TesseractEngine(tesseract_cmd="nonexistent_binary_path_12345")
    assert engine.is_available() is False

    dummy_img = np.full((100, 100), 200, dtype=np.uint8)
    with pytest.raises(OCREngineUnavailableError) as exc_info:
        engine.extract_page_text(dummy_img)

    assert "not installed" in exc_info.value.message.lower()


def test_ocr_token_and_result_to_dict():
    """Verify dictionary serialization for OCRToken and OCRPageResult."""
    token = OCRToken(
        token="Patta",
        bbox=[10, 20, 30, 40],
        confidence=95.5,
        line_num=1,
        block_num=1,
        par_num=1,
        word_num=1,
    )
    t_dict = token.to_dict()
    assert t_dict["token"] == "Patta"
    assert t_dict["bbox"] == [10, 20, 30, 40]

    page_res = OCRPageResult(
        raw_text="Patta 142",
        tokens=[token],
        average_confidence=95.5,
        engine_name="TESSERACT",
        engine_version="5.3.4",
        language="eng",
        transliterated_text=None,
        is_empty_or_unreadable=False,
    )
    res_dict = page_res.to_dict()
    assert res_dict["engine_name"] == "TESSERACT"
    assert len(res_dict["tokens"]) == 1

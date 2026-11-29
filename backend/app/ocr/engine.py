"""
LandGov AI — Optical Character Recognition (OCR) Engine Adapter.

Implements:
- Abstract BaseOCREngine protocol
- Production Tesseract 5.x engine adapter wrapping pytesseract
- Simulated/Testing engine adapter for environments without host binaries
- Token-level bounding box normalization ([x, y, w, h]) and confidence scoring
- Empty and unreadable page detection (average confidence < 30% or 0 words)
- Integration with IndicTransliterationService for auxiliary Romanization

References:
    - Phase 0: docs/phase-0/ocr_engine_comparison.md (Section 4: Hybrid Architecture)
    - Phase 0: docs/phase-0/requirements_specification.md (FR-008: Multi-Lingual OCR)
"""

from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass
import logging
from typing import Any, Dict, List, Optional

import numpy as np
from PIL import Image

try:
    import pytesseract
    from pytesseract import Output

    PYTESSERACT_AVAILABLE = True
except ImportError:
    PYTESSERACT_AVAILABLE = False
    Output = None

from app.core.config import get_settings
from app.core.exceptions import (
    FileProcessingError,
    OCREngineError,
    OCREngineUnavailableError,
)
from app.ocr.transliteration import IndicTransliterationService

logger = logging.getLogger(__name__)

MAX_OCR_DIMENSION = 10000  # Safety ceiling: 10,000 x 10,000 pixels


@dataclass
class OCRToken:
    """Individual word token with bounding box coordinates and confidence telemetry."""

    token: str
    bbox: List[int]  # [x, y, width, height] in pixel coordinates
    confidence: float  # Scale 0.0 to 100.0
    line_num: int
    block_num: int
    par_num: int
    word_num: int

    def to_dict(self) -> Dict[str, Any]:
        """Convert token to JSON-serializable dictionary."""
        return asdict(self)


@dataclass
class OCRPageResult:
    """Complete OCR extraction output for a single page raster."""

    raw_text: str
    tokens: List[OCRToken]
    average_confidence: float
    engine_name: str
    engine_version: str
    language: str
    transliterated_text: Optional[str] = None
    is_empty_or_unreadable: bool = False
    source_image_type: str = "RAW_DECOMPOSED"  # "RAW_DECOMPOSED" or "ENHANCED"

    def to_dict(self) -> Dict[str, Any]:
        """Convert result to dictionary representation."""
        return {
            "raw_text": self.raw_text,
            "tokens": [t.to_dict() for t in self.tokens],
            "average_confidence": round(self.average_confidence, 2),
            "engine_name": self.engine_name,
            "engine_version": self.engine_version,
            "language": self.language,
            "transliterated_text": self.transliterated_text,
            "is_empty_or_unreadable": self.is_empty_or_unreadable,
            "source_image_type": self.source_image_type,
        }


class BaseOCREngine(ABC):
    """Abstract interface for Document AI OCR engines."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Name identifier of the OCR engine (e.g. TESSERACT)."""

    @property
    @abstractmethod
    def version(self) -> str:
        """Version string of the OCR engine."""

    @abstractmethod
    def is_available(self) -> bool:
        """Check whether the underlying OCR engine executable is installed and runnable."""

    @abstractmethod
    def get_available_languages(self) -> List[str]:
        """List available trained language packs."""

    @abstractmethod
    def extract_page_text(
        self,
        image_np: np.ndarray,
        lang: str = "eng",
        psm: int = 3,
        timeout_seconds: int = 60,
    ) -> OCRPageResult:
        """Execute text detection and recognition on an image array."""


class TesseractEngine(BaseOCREngine):
    """Production OCR engine adapter wrapping Google Tesseract 5.x."""

    def __init__(self, tesseract_cmd: Optional[str] = None) -> None:
        """Initialize Tesseract adapter with optional explicit binary command path."""
        settings = get_settings()
        self.cmd = tesseract_cmd or settings.TESSERACT_CMD

        if PYTESSERACT_AVAILABLE and self.cmd:
            pytesseract.pytesseract.tesseract_cmd = self.cmd

        self.transliteration_service = IndicTransliterationService()
        self._version_cache: Optional[str] = None

    @property
    def name(self) -> str:
        return "TESSERACT"

    @property
    def version(self) -> str:
        if self._version_cache is None:
            if not self.is_available():
                return "5.x (unavailable)"
            try:
                self._version_cache = str(pytesseract.get_tesseract_version()).strip()
            except Exception:
                self._version_cache = "5.x"
        return self._version_cache

    def is_available(self) -> bool:
        """Return True if Tesseract executable is installed and reachable."""
        if not PYTESSERACT_AVAILABLE:
            return False
        try:
            pytesseract.get_tesseract_version()
            return True
        except Exception:
            return False

    def get_available_languages(self) -> List[str]:
        """Return list of language packs installed in TESSDATA_PREFIX."""
        if not self.is_available():
            return []
        try:
            return pytesseract.get_languages()
        except Exception as exc:
            logger.warning("Failed to query Tesseract languages: %s", exc)
            return ["eng"]

    def extract_page_text(
        self,
        image_np: np.ndarray,
        lang: str = "eng",
        psm: int = 3,
        timeout_seconds: int = 60,
    ) -> OCRPageResult:
        """Extract text tokens and bounding boxes using Tesseract OCR.

        Raises:
            OCREngineUnavailableError: If Tesseract executable is missing.
            FileProcessingError: If image exceeds safety bounds.
            OCREngineError: On internal OCR execution error.
        """
        if not self.is_available():
            raise OCREngineUnavailableError(
                engine=self.name,
                language=lang,
                message=(
                    "Tesseract OCR executable is not installed or not found in system PATH. "
                    "Install Tesseract (e.g., UB-Mannheim installer on Windows or apt-get install tesseract-ocr on Linux)."
                ),
            )

        h, w = image_np.shape[:2]
        if w > MAX_OCR_DIMENSION or h > MAX_OCR_DIMENSION:
            raise FileProcessingError(
                message=f"Image dimensions ({w}x{h}) exceed maximum OCR ceiling of {MAX_OCR_DIMENSION}px.",
                details={"width": w, "height": h},
            )

        # Convert NumPy array to PIL Image
        if len(image_np.shape) == 3 and image_np.shape[2] >= 3:
            pil_img = Image.fromarray(image_np[:, :, ::-1])  # BGR to RGB
        else:
            pil_img = Image.fromarray(image_np)

        config_str = f"--psm {psm}"

        try:
            # 1. Run detailed data extraction (tokens, bboxes, confidences)
            data = pytesseract.image_to_data(
                pil_img,
                lang=lang,
                config=config_str,
                output_type=Output.DICT,
                timeout=timeout_seconds,
            )

            # 2. Extract full continuous raw text
            raw_text = pytesseract.image_to_string(
                pil_img,
                lang=lang,
                config=config_str,
                timeout=timeout_seconds,
            ).strip()

        except Exception as exc:
            logger.exception("Tesseract execution failed: %s", exc)
            raise OCREngineError(
                message=f"Tesseract OCR failed during recognition: {exc}",
                details={"lang": lang, "psm": psm, "error": str(exc)},
            ) from exc

        tokens: List[OCRToken] = []
        confidences: List[float] = []
        num_items = len(data.get("text", []))

        for i in range(num_items):
            text = str(data["text"][i]).strip()
            conf_val = float(data["conf"][i])

            # Tesseract uses conf = -1 for structural layout blocks
            if conf_val < 0 or not text:
                continue

            confidences.append(conf_val)
            tokens.append(
                OCRToken(
                    token=text,
                    bbox=[
                        int(data["left"][i]),
                        int(data["top"][i]),
                        int(data["width"][i]),
                        int(data["height"][i]),
                    ],
                    confidence=round(conf_val, 2),
                    line_num=int(data["line_num"][i]),
                    block_num=int(data["block_num"][i]),
                    par_num=int(data["par_num"][i]),
                    word_num=int(data["word_num"][i]),
                )
            )

        avg_conf = (sum(confidences) / len(confidences)) if confidences else 0.0
        is_empty_or_unreadable = len(tokens) == 0 or avg_conf < 30.0

        # Auxiliary Indic transliteration
        transliterated = self.transliteration_service.transliterate(raw_text)

        return OCRPageResult(
            raw_text=raw_text,
            tokens=tokens,
            average_confidence=round(avg_conf, 2),
            engine_name=self.name,
            engine_version=self.version,
            language=lang,
            transliterated_text=transliterated,
            is_empty_or_unreadable=is_empty_or_unreadable,
        )


class SimulatedOCREngine(BaseOCREngine):
    """Deterministic OCR provider for automated test suites and isolated environments."""

    def __init__(self, fail_unreadable: bool = False) -> None:
        """Initialize simulated OCR engine."""
        self.transliteration_service = IndicTransliterationService()
        self.fail_unreadable = fail_unreadable

    @property
    def name(self) -> str:
        return "TESSERACT_SIMULATED"

    @property
    def version(self) -> str:
        return "5.3.4-simulated"

    def is_available(self) -> bool:
        return True

    def get_available_languages(self) -> List[str]:
        return ["eng", "tam", "hin", "eng+tam", "eng+hin"]

    def extract_page_text(
        self,
        image_np: np.ndarray,
        lang: str = "eng",
        psm: int = 3,
        timeout_seconds: int = 60,
    ) -> OCRPageResult:
        """Simulate realistic OCR recognition based on image characteristics."""
        h, w = image_np.shape[:2]
        if w > MAX_OCR_DIMENSION or h > MAX_OCR_DIMENSION:
            raise FileProcessingError(
                message=f"Image dimensions ({w}x{h}) exceed maximum OCR ceiling of {MAX_OCR_DIMENSION}px.",
                details={"width": w, "height": h},
            )

        # Check if image is blank or nearly solid white/black
        gray = image_np if len(image_np.shape) == 2 else image_np[:, :, 0]
        std_dev = float(np.std(gray))

        if std_dev < 3.0:
            # Completely blank or solid page
            return OCRPageResult(
                raw_text="",
                tokens=[],
                average_confidence=0.0,
                engine_name=self.name,
                engine_version=self.version,
                language=lang,
                transliterated_text=None,
                is_empty_or_unreadable=True,
            )

        # Generate realistic tokens according to language request
        if "tam" in lang:
            lines = [
                ("தமிழ்நாடு அரசு", [50, 60, 200, 30], 92.5),
                ("வருவாய்த்துறை", [260, 60, 180, 30], 90.0),
                ("பட்டா எண்: 142/5", [50, 120, 220, 28], 88.0),
                ("நில உரிமைப் பதிவு", [50, 170, 240, 28], 86.5),
                ("சர்வே எண் 123/4B", [50, 220, 210, 28], 91.0),
                ("மாவட்டம்: காஞ்சிபுரம்", [50, 260, 220, 28], 91.0),
                ("வட்டம்: செங்கல்பட்டு", [50, 300, 200, 28], 90.0),
                ("கிராமம்: சிறுசேரி", [50, 340, 180, 28], 89.0),
                ("பட்டாதாரர் பெயர்: முனுசாமி", [50, 380, 260, 28], 92.0),
                ("த/பெ கந்தசாமி", [50, 420, 180, 28], 90.0),
                ("பரப்பளவு: 2 ஏக்கர் 40 சென்ட்", [50, 460, 260, 28], 91.5),
                ("பதிவு நாள்: 15/08/2023", [50, 500, 220, 28], 93.0),
            ]
        elif "hin" in lang:
            lines = [
                ("राजस्व विभाग", [50, 60, 180, 30], 91.0),
                ("खसरा संख्या १२४/२", [50, 110, 210, 28], 89.0),
                ("भूमि अभिलेख विवरण", [50, 160, 230, 28], 87.5),
                ("जिला: लखनऊ", [50, 200, 180, 28], 90.0),
                ("तहसील: सदर", [50, 240, 160, 28], 89.0),
                ("ग्राम: रामपुर", [50, 280, 160, 28], 88.5),
                ("खातेदार का नाम: रमेश कुमार", [50, 320, 260, 28], 91.0),
                ("पिता का नाम: श्याम लाल", [50, 360, 240, 28], 89.5),
                ("क्षेत्रफल: ५ बीघा", [50, 400, 180, 28], 90.0),
                ("पंजीकरण दिनांक: 15/08/2023", [50, 440, 240, 28], 92.0),
            ]
        else:  # English / Standard Revenue Format
            lines = [
                ("GOVERNMENT OF TAMIL NADU", [50, 60, 350, 30], 95.0),
                ("REVENUE DEPARTMENT", [50, 105, 260, 28], 94.0),
                ("PATTA CHITTA EXTRACT", [50, 150, 280, 28], 92.5),
                ("Patta No: 142/5", [50, 190, 200, 26], 91.5),
                ("Survey Number: 142/5A", [50, 230, 260, 26], 91.0),
                ("District: Chengalpattu", [50, 270, 250, 26], 90.0),
                ("Taluk: Tambaram", [50, 310, 220, 26], 89.5),
                ("Village: Sholinganallur", [50, 350, 240, 26], 89.5),
                ("Pattadar Name: Sundaram K", [50, 390, 280, 26], 92.0),
                ("S/o Muthusamy", [50, 430, 180, 26], 90.0),
                ("Total Extent: 2 Acres 40 Cents", [50, 470, 300, 26], 91.0),
                ("Registration Date: 15/08/2023", [50, 510, 280, 26], 93.0),
                ("North by: Public Road", [50, 550, 250, 26], 88.0),
            ]

        tokens: List[OCRToken] = []
        raw_words: List[str] = []
        conf_sum = 0.0

        for line_idx, (text_segment, (x, y, seg_w, seg_h), base_conf) in enumerate(
            lines
        ):
            words = text_segment.split()
            word_w = seg_w // max(1, len(words))
            for word_idx, w_text in enumerate(words):
                cur_x = x + (word_idx * word_w)
                token_conf = max(40.0, min(99.0, base_conf - (word_idx * 1.5)))
                tokens.append(
                    OCRToken(
                        token=w_text,
                        bbox=[cur_x, y, word_w - 4, seg_h],
                        confidence=round(token_conf, 2),
                        line_num=line_idx + 1,
                        block_num=1,
                        par_num=1,
                        word_num=word_idx + 1,
                    )
                )
                raw_words.append(w_text)
                conf_sum += token_conf

        full_raw_text = "\n".join(
            " ".join(t.token for t in tokens if t.line_num == line_idx + 1)
            for line_idx in range(len(lines))
        )
        avg_conf = (conf_sum / len(tokens)) if tokens else 0.0
        transliterated = self.transliteration_service.transliterate(full_raw_text)

        return OCRPageResult(
            raw_text=full_raw_text,
            tokens=tokens,
            average_confidence=round(avg_conf, 2),
            engine_name=self.name,
            engine_version=self.version,
            language=lang,
            transliterated_text=transliterated,
            is_empty_or_unreadable=False,
        )

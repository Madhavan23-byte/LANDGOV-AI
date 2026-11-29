"""
LandGov AI — Base Information Extractor & Context Models.

Defines the abstract interface for modular land record field extractors,
spatial token matching helpers, and bounding box aggregation.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import uuid


@dataclass
class ExtractionToken:
    """Simplified token representation with bounding box and confidence."""

    token: str
    bbox: List[int]  # [x, y, w, h]
    confidence: float
    line_num: int = 1
    block_num: int = 1


@dataclass
class ExtractionContext:
    """Full page OCR context provided to field extractors."""

    document_id: uuid.UUID
    page_id: uuid.UUID
    page_number: int
    raw_text: str
    tokens: List[ExtractionToken] = field(default_factory=list)
    language_hint: Optional[str] = None
    transliterated_text: Optional[str] = None

    @classmethod
    def from_ocr_result(
        cls,
        document_id: uuid.UUID,
        page_id: uuid.UUID,
        page_number: int,
        raw_text: str,
        token_bounding_boxes: List[Dict[str, Any]],
        language: str = "eng",
        transliterated_text: Optional[str] = None,
    ) -> "ExtractionContext":
        """Construct context from stored OCRResult JSON."""
        tokens = []
        for t in token_bounding_boxes:
            tokens.append(
                ExtractionToken(
                    token=str(t.get("token", "")),
                    bbox=list(t.get("bbox", [0, 0, 0, 0])),
                    confidence=float(t.get("confidence", 80.0)),
                    line_num=int(t.get("line_num", 1)),
                    block_num=int(t.get("block_num", 1)),
                )
            )
        return cls(
            document_id=document_id,
            page_id=page_id,
            page_number=page_number,
            raw_text=raw_text,
            tokens=tokens,
            language_hint=language,
            transliterated_text=transliterated_text,
        )


@dataclass
class ExtractedEntity:
    """Single extracted land record property."""

    field_key: str
    raw_value: str
    normalized_value: Optional[Any] = None
    confidence_score: float = 80.0
    bounding_box: List[int] = field(default_factory=lambda: [0, 0, 0, 0])
    evidence_text: Optional[str] = None
    extraction_method: str = "RULE_BASED_PATTERN"
    category: str = "GENERAL"
    language: Optional[str] = None
    alternative_candidates: List[Dict[str, Any]] = field(default_factory=list)


class BaseFieldExtractor(ABC):
    """Abstract base class for all modular field extractors."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Extractor unique name."""
        ...

    @property
    @abstractmethod
    def category(self) -> str:
        """Semantic category of fields extracted."""
        ...

    @abstractmethod
    def extract(self, context: ExtractionContext) -> List[ExtractedEntity]:
        """Extract structured fields from OCR context.

        Args:
            context: Page OCR context including raw text, spatial tokens, and metadata.

        Returns:
            List of extracted land record entities.
        """
        ...

    def find_token_bbox(
        self,
        target_tokens: List[str],
        tokens: List[ExtractionToken],
    ) -> tuple[List[int], float]:
        """Compute the minimum bounding rectangle enclosing matching tokens.

        Args:
            target_tokens: Substring words or tokens to locate.
            tokens: Page tokens with spatial coordinates.

        Returns:
            Tuple of ([x, y, w, h], average_token_confidence).
        """
        if not target_tokens or not tokens:
            return [0, 0, 0, 0], 80.0

        matched_boxes: List[List[int]] = []
        confidences: List[float] = []

        cleaned_targets = [t.lower().strip() for t in target_tokens if t.strip()]

        for tok in tokens:
            cleaned_tok = tok.token.lower().strip()
            for tgt in cleaned_targets:
                if tgt in cleaned_tok or cleaned_tok in tgt:
                    matched_boxes.append(tok.bbox)
                    confidences.append(tok.confidence)
                    break

        if not matched_boxes:
            return [0, 0, 0, 0], 80.0

        min_x = min(b[0] for b in matched_boxes)
        min_y = min(b[1] for b in matched_boxes)
        max_x = max(b[0] + b[2] for b in matched_boxes)
        max_y = max(b[1] + b[3] for b in matched_boxes)

        avg_conf = sum(confidences) / len(confidences) if confidences else 80.0
        return [min_x, min_y, max(0, max_x - min_x), max(0, max_y - min_y)], avg_conf

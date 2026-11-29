"""
LandGov AI — Land Boundary Details Extractor.

Extracts:
- BOUNDARY_NORTH
- BOUNDARY_SOUTH
- BOUNDARY_EAST
- BOUNDARY_WEST

Supports English, Tamil, and Hindi land schedule boundary descriptions.
"""

import re
from typing import List

from app.extraction.base import BaseFieldExtractor, ExtractedEntity, ExtractionContext


class BoundaryDetailsExtractor(BaseFieldExtractor):
    """Extracts four-boundary spatial descriptions from revenue documents."""

    @property
    def name(self) -> str:
        return "BoundaryDetailsExtractor"

    @property
    def category(self) -> str:
        return "BOUNDARY_DESCRIPTION"

    # Direction patterns: (regex, field_key)
    BOUNDARY_PATTERNS = [
        # North
        (
            re.compile(
                r"(?:north\s*(?:by|boundary)?|வடக்கு|வடபால்|उत्तर)\s*[:\-–]?\s*([^\n\r,;]{3,60})",
                re.IGNORECASE,
            ),
            "BOUNDARY_NORTH",
        ),
        # South
        (
            re.compile(
                r"(?:south\s*(?:by|boundary)?|தெற்கு|தென்பால்|दक्षिण)\s*[:\-–]?\s*([^\n\r,;]{3,60})",
                re.IGNORECASE,
            ),
            "BOUNDARY_SOUTH",
        ),
        # East
        (
            re.compile(
                r"(?:east\s*(?:by|boundary)?|கிழக்கு|கீழ்பால்|पूर्व)\s*[:\-–]?\s*([^\n\r,;]{3,60})",
                re.IGNORECASE,
            ),
            "BOUNDARY_EAST",
        ),
        # West
        (
            re.compile(
                r"(?:west\s*(?:by|boundary)?|மேற்கு|மேல்பால்|पश्चिम)\s*[:\-–]?\s*([^\n\r,;]{3,60})",
                re.IGNORECASE,
            ),
            "BOUNDARY_WEST",
        ),
    ]

    def _clean_text(self, text: str) -> str:
        cleaned = re.sub(r"[\s\:\-\–\,\;\.]+$", "", text).strip()
        return re.sub(r"^[\s\:\-\–\,\;\.]+", "", cleaned).strip()

    def extract(self, context: ExtractionContext) -> List[ExtractedEntity]:
        entities: List[ExtractedEntity] = []
        text = context.raw_text

        for pattern, field_key in self.BOUNDARY_PATTERNS:
            match = pattern.search(text)
            if match:
                raw_val = self._clean_text(match.group(1))
                if len(raw_val) >= 3 and not re.match(
                    r"^(survey|patta|district|taluk|village)$",
                    raw_val,
                    re.IGNORECASE,
                ):
                    evidence = match.group(0).strip()
                    tokens_to_match = re.split(r"[\s:\-]+", evidence)
                    bbox, token_conf = self.find_token_bbox(
                        tokens_to_match, context.tokens
                    )
                    conf = round(0.4 * 85.0 + 0.6 * token_conf, 1)

                    entities.append(
                        ExtractedEntity(
                            field_key=field_key,
                            raw_value=raw_val,
                            normalized_value=raw_val,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="RULE_BASED_PATTERN",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )

        return entities

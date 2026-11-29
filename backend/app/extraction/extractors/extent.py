"""
LandGov AI — Land Extent & Measurement Unit Extractor.

Extracts:
- LAND_EXTENT (numeric value)
- MEASUREMENT_UNIT (canonical standardized unit)
- EXTENT_RAW (unmodified string snippet)

Supports metric (Hectares, Ares, Sq.M) and traditional Indian units (Acres, Cents, Grounds, Bigha, Guntha).
"""

import re
from typing import List

from app.extraction.base import BaseFieldExtractor, ExtractedEntity, ExtractionContext


class LandExtentExtractor(BaseFieldExtractor):
    """Extracts land area measurements, normalizes values, and standardizes units."""

    @property
    def name(self) -> str:
        return "LandExtentExtractor"

    @property
    def category(self) -> str:
        return "LAND_MEASUREMENT"

    # Composite Acre & Cent: e.g. "2 Acres 40 Cents" or "1 ஏக்கர் 25 சென்ட்"
    ACRE_CENT_PATTERN = re.compile(
        r"(?:extent|area|பரப்பளவு|விஸ்தீரணம்)?\s*[:\-–]?\s*([0-9]{1,4})\s*(?:acres?|ஏக்கர்)\s*(?:and|மற்றும்)?\s*([0-9]{1,3})\s*(?:cents?|சென்ட்)",
        re.IGNORECASE,
    )

    # Standard Dot Notation Hectares-Ares-SqM: e.g. "0.45.0 Hectare" or "1.20.5 ஹெக்"
    DOT_NOTATION_PATTERN = re.compile(
        r"(?:extent|area|பரப்பளவு|क्षेत्रफल)?\s*[:\-–]?\s*([0-9]{1,4}\.[0-9]{1,3}\.[0-9]{1,3})\s*(?:hectares?|ha\.?|ஹெக்டேர்|ஹெக்|हेक्टेयर)?",
        re.IGNORECASE,
    )

    # Standard Decimal / Integer with Unit
    STANDARD_EXTENT_PATTERNS = [
        # Metric
        (
            re.compile(
                r"([0-9]{1,6}(?:\.[0-9]{1,4})?)\s*(?:hectares?|ha\.?|ஹெக்டேர்|ஹெக்|हेक्टेयर)",
                re.IGNORECASE,
            ),
            "HECTARES",
        ),
        (
            re.compile(r"([0-9]{1,6}(?:\.[0-9]{1,4})?)\s*(?:ares?|ஏர்ஸ்)", re.IGNORECASE),
            "ARES",
        ),
        (
            re.compile(
                r"([0-9]{1,6}(?:\.[0-9]{1,4})?)\s*(?:sq\.?\s*m(?:eters?)?|ச\.?\s*மீ|वर्ग\s*मीटर)",
                re.IGNORECASE,
            ),
            "SQUARE_METERS",
        ),
        # Imperial / Indian Traditional
        (
            re.compile(
                r"([0-9]{1,6}(?:\.[0-9]{1,4})?)\s*(?:acres?|ac\.?|ஏக்கர்|एकड़)",
                re.IGNORECASE,
            ),
            "ACRES",
        ),
        (
            re.compile(
                r"([0-9]{1,6}(?:\.[0-9]{1,4})?)\s*(?:cents?|சென்ட்)",
                re.IGNORECASE,
            ),
            "CENTS",
        ),
        (
            re.compile(
                r"([0-9]{1,6}(?:\.[0-9]{1,4})?)\s*(?:grounds?|கிரவுண்ட்)",
                re.IGNORECASE,
            ),
            "GROUNDS",
        ),
        (
            re.compile(
                r"([0-9]{1,6}(?:\.[0-9]{1,4})?)\s*(?:gunthas?|குந்தா|गुंठा)",
                re.IGNORECASE,
            ),
            "GUNTHA",
        ),
        (
            re.compile(
                r"([0-9]{1,6}(?:\.[0-9]{1,4})?)\s*(?:bighas?|பீகா|बीघा)",
                re.IGNORECASE,
            ),
            "BIGHA",
        ),
        (
            re.compile(
                r"([0-9]{1,6}(?:\.[0-9]{1,4})?)\s*(?:biswas?|பிஸ்வா|बिस्वा)",
                re.IGNORECASE,
            ),
            "BISWA",
        ),
        (
            re.compile(
                r"([0-9]{1,6}(?:\.[0-9]{1,4})?)\s*(?:sq\.?\s*ft\.?|square\s*feet|ச\.?\s*அடி|वर्ग\s*फीट)",
                re.IGNORECASE,
            ),
            "SQUARE_FEET",
        ),
    ]

    def _convert_devanagari_numerals(self, text: str) -> str:
        mapping = {
            "०": "0",
            "१": "1",
            "२": "2",
            "३": "3",
            "४": "4",
            "५": "5",
            "६": "6",
            "७": "7",
            "८": "8",
            "९": "9",
        }
        return "".join(mapping.get(c, c) for c in text)

    def extract(self, context: ExtractionContext) -> List[ExtractedEntity]:
        entities: List[ExtractedEntity] = []
        text = context.raw_text

        # 1. Composite Acre & Cent check
        acre_cent_match = self.ACRE_CENT_PATTERN.search(text)
        if acre_cent_match:
            acres = int(acre_cent_match.group(1))
            cents = int(acre_cent_match.group(2))
            total_acres = round(acres + (cents / 100.0), 4)
            raw_val = acre_cent_match.group(0).strip()

            tokens_to_match = re.split(r"[\s:\-]+", raw_val)
            bbox, token_conf = self.find_token_bbox(tokens_to_match, context.tokens)
            conf = round(0.4 * 94.0 + 0.6 * token_conf, 1)

            entities.append(
                ExtractedEntity(
                    field_key="EXTENT_RAW",
                    raw_value=raw_val,
                    normalized_value=raw_val,
                    confidence_score=conf,
                    bounding_box=bbox,
                    evidence_text=raw_val,
                    extraction_method="COMPOSITE_ACRE_CENT",
                    category=self.category,
                    language=context.language_hint,
                )
            )
            entities.append(
                ExtractedEntity(
                    field_key="LAND_EXTENT",
                    raw_value=f"{total_acres}",
                    normalized_value=total_acres,
                    confidence_score=conf,
                    bounding_box=bbox,
                    evidence_text=raw_val,
                    extraction_method="COMPOSITE_ACRE_CENT",
                    category=self.category,
                    language=context.language_hint,
                )
            )
            entities.append(
                ExtractedEntity(
                    field_key="MEASUREMENT_UNIT",
                    raw_value="Acres",
                    normalized_value="ACRES",
                    confidence_score=conf,
                    bounding_box=bbox,
                    evidence_text=raw_val,
                    extraction_method="COMPOSITE_ACRE_CENT",
                    category=self.category,
                    language=context.language_hint,
                )
            )
            return entities

        # 2. Revenue Dot Notation: e.g. "0.45.0"
        dot_match = self.DOT_NOTATION_PATTERN.search(text)
        if dot_match:
            raw_dot = dot_match.group(1).strip()
            parts = raw_dot.split(".")
            if len(parts) == 3:
                try:
                    hectares = int(parts[0])
                    ares = int(parts[1])
                    sq_m = int(parts[2])
                    total_hectares = round(
                        hectares + (ares / 100.0) + (sq_m / 10000.0), 4
                    )
                    evidence = dot_match.group(0).strip()
                    tokens_to_match = re.split(r"[\s:\-]+", evidence)
                    bbox, token_conf = self.find_token_bbox(
                        tokens_to_match, context.tokens
                    )
                    conf = round(0.4 * 92.0 + 0.6 * token_conf, 1)

                    entities.append(
                        ExtractedEntity(
                            field_key="EXTENT_RAW",
                            raw_value=evidence,
                            normalized_value=raw_dot,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="DOT_NOTATION_HECTARES",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    entities.append(
                        ExtractedEntity(
                            field_key="LAND_EXTENT",
                            raw_value=str(total_hectares),
                            normalized_value=total_hectares,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="DOT_NOTATION_HECTARES",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    entities.append(
                        ExtractedEntity(
                            field_key="MEASUREMENT_UNIT",
                            raw_value="Hectares",
                            normalized_value="HECTARES",
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="DOT_NOTATION_HECTARES",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    return entities
                except ValueError:
                    pass

        # 3. Standard patterns with recognized units
        for pattern, canonical_unit in self.STANDARD_EXTENT_PATTERNS:
            match = pattern.search(text)
            if match:
                raw_num = self._convert_devanagari_numerals(match.group(1).strip())
                try:
                    extent_val = float(raw_num)
                    evidence = match.group(0).strip()
                    tokens_to_match = re.split(r"[\s:\-]+", evidence)
                    bbox, token_conf = self.find_token_bbox(
                        tokens_to_match, context.tokens
                    )
                    conf = round(0.4 * 90.0 + 0.6 * token_conf, 1)

                    entities.append(
                        ExtractedEntity(
                            field_key="EXTENT_RAW",
                            raw_value=evidence,
                            normalized_value=f"{extent_val} {canonical_unit}",
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="UNIT_PATTERN_MATCH",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    entities.append(
                        ExtractedEntity(
                            field_key="LAND_EXTENT",
                            raw_value=raw_num,
                            normalized_value=extent_val,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="UNIT_PATTERN_MATCH",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    entities.append(
                        ExtractedEntity(
                            field_key="MEASUREMENT_UNIT",
                            raw_value=canonical_unit,
                            normalized_value=canonical_unit,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="UNIT_PATTERN_MATCH",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    break
                except ValueError:
                    continue

        return entities

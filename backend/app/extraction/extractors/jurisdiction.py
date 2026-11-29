"""
LandGov AI — Administrative Jurisdiction Extractor.

Extracts:
- STATE
- DISTRICT
- TALUK (Tehsil)
- VILLAGE (Revenue Village)

Supports English, Tamil, and Hindi land records while preserving original Unicode text.
"""

import re
from typing import List

from app.extraction.base import BaseFieldExtractor, ExtractedEntity, ExtractionContext


class AdministrativeJurisdictionExtractor(BaseFieldExtractor):
    """Extracts administrative divisions: State, District, Taluk, and Revenue Village."""

    @property
    def name(self) -> str:
        return "AdministrativeJurisdictionExtractor"

    @property
    def category(self) -> str:
        return "ADMINISTRATIVE_JURISDICTION"

    # State patterns
    STATE_PATTERNS = [
        (
            re.compile(
                r"(?:state\s*[:\-–]?\s*|government\s*of\s*)(tamil\s*nadu|karnataka|andhra\s*pradesh|telangana|kerala|uttar\s*pradesh|maharashtra)",
                re.IGNORECASE,
            ),
            "Tamil Nadu",
        ),
        (
            re.compile(r"(தமிழ்நாடு\s*அரசு|மாநிலம்\s*[:\-–]?\s*தமிழ்நாடு)", re.IGNORECASE),
            "தமிழ்நாடு",
        ),
        (
            re.compile(
                r"(उत्तर\s*प्रदेश\s*सरकार|राज्य\s*[:\-–]?\s*उत्तर\s*प्रदेश)",
                re.IGNORECASE,
            ),
            "उत्तर प्रदेश",
        ),
    ]

    # District patterns
    DISTRICT_PATTERNS = [
        re.compile(
            r"(?:district|dist\.?)\s*[:\-–]?\s*([A-Za-z \t]{3,35})(?=\s*[,;\n\r]|taluk|village|$)",
            re.IGNORECASE,
        ),
        re.compile(
            r"([A-Za-z \t]{3,35})\s+district",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:மாவட்டம்|மாவ)\s*[:\-–]?\s*([\u0B80-\u0BFF \t]{3,40})(?=\s*[,;\n\r]|வட்டம்|கிராமம்|$)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:जिला|जनपद)\s*[:\-–]?\s*([\u0900-\u097F \t]{3,40})(?=\s*[,;\n\r]|तहसील|ग्राम|$)",
            re.IGNORECASE,
        ),
    ]

    # Taluk / Tehsil patterns
    TALUK_PATTERNS = [
        re.compile(
            r"(?:taluk|taluka|tehsil)\s*[:\-–]?\s*([A-Za-z \t]{3,35})(?=\s*[,;\n\r]|district|village|$)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:(?<!மா)வட்டம்|தாலுகா)\s*[:\-–]?\s*([\u0B80-\u0BFF \t]{3,40})(?=\s*[,;\n\r]|மாவட்டம்|கிராமம்|$)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:तहसील|तालुका)\s*[:\-–]?\s*([\u0900-\u097F \t]{3,40})(?=\s*[,;\n\r]|जिला|ग्राम|$)",
            re.IGNORECASE,
        ),
    ]

    # Revenue Village patterns
    VILLAGE_PATTERNS = [
        re.compile(
            r"(?:revenue\s*village|village)\s*[:\-–]?\s*([A-Za-z \t]{3,35})(?=\s*[,;\n\r]|taluk|district|$)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:கிராமம்|வருவாய்\s*கிராமம்)\s*[:\-–]?\s*([\u0B80-\u0BFF \t]{3,40})(?=\s*[,;\n\r]|வட்டம்|மாவட்டம்|$)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:ग्राम|गाँव|राजस्व\s*ग्राम)\s*[:\-–]?\s*([\u0900-\u097F \t]{3,40})(?=\s*[,;\n\r]|तहसील|जिला|$)",
            re.IGNORECASE,
        ),
    ]

    def _clean_entity_text(self, text: str) -> str:
        """Strip punctuation and trailing boundary delimiters."""
        cleaned = re.sub(r"[\s\:\-\–\,\;\.]+$", "", text).strip()
        return re.sub(r"^[\s\:\-\–\,\;\.]+", "", cleaned).strip()

    def extract(self, context: ExtractionContext) -> List[ExtractedEntity]:
        entities: List[ExtractedEntity] = []
        text = context.raw_text

        # 1. State extraction
        for pattern, default_norm in self.STATE_PATTERNS:
            match = pattern.search(text)
            if match:
                raw_val = match.group(0).strip()
                tokens_to_match = re.split(r"[\s:\-]+", raw_val)
                bbox, token_conf = self.find_token_bbox(tokens_to_match, context.tokens)
                conf = round(0.4 * 96.0 + 0.6 * token_conf, 1)

                entities.append(
                    ExtractedEntity(
                        field_key="STATE",
                        raw_value=raw_val,
                        normalized_value=default_norm,
                        confidence_score=conf,
                        bounding_box=bbox,
                        evidence_text=raw_val,
                        extraction_method="RULE_BASED_PATTERN",
                        category=self.category,
                        language=context.language_hint,
                    )
                )
                break

        # 2. District extraction
        for pattern in self.DISTRICT_PATTERNS:
            match = pattern.search(text)
            if match:
                raw_val = self._clean_entity_text(match.group(1))
                if len(raw_val) >= 3 and not re.match(
                    r"^(taluk|village|state|survey)$", raw_val, re.IGNORECASE
                ):
                    evidence = match.group(0).strip()
                    tokens_to_match = re.split(r"[\s:\-]+", evidence)
                    bbox, token_conf = self.find_token_bbox(
                        tokens_to_match, context.tokens
                    )
                    conf = round(0.4 * 90.0 + 0.6 * token_conf, 1)

                    entities.append(
                        ExtractedEntity(
                            field_key="DISTRICT",
                            raw_value=raw_val,
                            normalized_value=raw_val.title()
                            if raw_val.isascii()
                            else raw_val,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="RULE_BASED_PATTERN",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    break

        # 3. Taluk extraction
        for pattern in self.TALUK_PATTERNS:
            match = pattern.search(text)
            if match:
                raw_val = self._clean_entity_text(match.group(1))
                if len(raw_val) >= 3:
                    evidence = match.group(0).strip()
                    tokens_to_match = re.split(r"[\s:\-]+", evidence)
                    bbox, token_conf = self.find_token_bbox(
                        tokens_to_match, context.tokens
                    )
                    conf = round(0.4 * 90.0 + 0.6 * token_conf, 1)

                    entities.append(
                        ExtractedEntity(
                            field_key="TALUK",
                            raw_value=raw_val,
                            normalized_value=raw_val.title()
                            if raw_val.isascii()
                            else raw_val,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="RULE_BASED_PATTERN",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    break

        # 4. Village extraction
        for pattern in self.VILLAGE_PATTERNS:
            match = pattern.search(text)
            if match:
                raw_val = self._clean_entity_text(match.group(1))
                if len(raw_val) >= 3:
                    evidence = match.group(0).strip()
                    tokens_to_match = re.split(r"[\s:\-]+", evidence)
                    bbox, token_conf = self.find_token_bbox(
                        tokens_to_match, context.tokens
                    )
                    conf = round(0.4 * 90.0 + 0.6 * token_conf, 1)

                    entities.append(
                        ExtractedEntity(
                            field_key="VILLAGE",
                            raw_value=raw_val,
                            normalized_value=raw_val.title()
                            if raw_val.isascii()
                            else raw_val,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="RULE_BASED_PATTERN",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    break

        return entities

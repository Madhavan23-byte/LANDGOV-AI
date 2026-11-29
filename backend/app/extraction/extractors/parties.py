"""
LandGov AI — Landholder & Party Details Extractor.

Extracts:
- PATTADAR_NAME / OWNER_NAME
- FATHER_HUSBAND_NAME
- RELATIONSHIP_TYPE (S/O, W/O, D/O, etc.)

Preserves original Unicode script for personal names.
"""

import re
from typing import List

from app.extraction.base import BaseFieldExtractor, ExtractedEntity, ExtractionContext


class PartyDetailsExtractor(BaseFieldExtractor):
    """Extracts landowner, pattadar, and familial relationship names."""

    @property
    def name(self) -> str:
        return "PartyDetailsExtractor"

    @property
    def category(self) -> str:
        return "PARTY_DETAILS"

    # Owner / Pattadar patterns
    OWNER_PATTERNS = [
        re.compile(
            r"(?:pattadar\s*(?:name)?|owner\s*(?:name)?|landholder\s*(?:name)?)\s*[:\-–]?\s*([A-Za-z \t\.]{3,50})(?=\s*[,;\n\r]|s/o|w/o|d/o|$)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:பட்டாதாரர்\s*பெயர்|உரிமையாளர்\s*பெயர்|நிலவுரிமையாளர்)\s*[:\-–]?\s*([\u0B80-\u0BFF \t\.]{3,50})(?=\s*[,;\n\r]|த/பெ|க/பெ|$)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:खातेदार\s*(?:का\s*नाम)?|भूमिस्वामी\s*(?:का\s*नाम)?)\s*[:\-–]?\s*([\u0900-\u097F \t\.]{3,50})(?=\s*[,;\n\r]|पिता|पति|$)",
            re.IGNORECASE,
        ),
    ]

    # Father / Husband relationship patterns
    RELATION_PATTERNS = [
        # English: S/o John Doe or W/o Robert or Father's Name: Ram
        (
            re.compile(
                r"(?:s/o|son\s*of)\s*[:\-–]?\s*([A-Za-z \t\.]{3,50})(?=\s*[,;\n\r]|$)",
                re.IGNORECASE,
            ),
            "FATHER",
            "SON_OF",
        ),
        (
            re.compile(
                r"(?:w/o|wife\s*of)\s*[:\-–]?\s*([A-Za-z \t\.]{3,50})(?=\s*[,;\n\r]|$)",
                re.IGNORECASE,
            ),
            "HUSBAND",
            "WIFE_OF",
        ),
        (
            re.compile(
                r"(?:d/o|daughter\s*of)\s*[:\-–]?\s*([A-Za-z \t\.]{3,50})(?=\s*[,;\n\r]|$)",
                re.IGNORECASE,
            ),
            "FATHER",
            "DAUGHTER_OF",
        ),
        (
            re.compile(
                r"(?:father(?:'?s)?\s*name)\s*[:\-–]?\s*([A-Za-z \t\.]{3,50})(?=\s*[,;\n\r]|$)",
                re.IGNORECASE,
            ),
            "FATHER",
            "FATHER",
        ),
        # Tamil: த/பெ கந்தசாமி or க/பெ நடராஜன்
        (
            re.compile(
                r"(?:த/பெ|தந்தை\s*பெயர்)\s*[:\-–]?\s*([\u0B80-\u0BFF \t\.]{3,50})(?=\s*[,;\n\r]|$)",
                re.IGNORECASE,
            ),
            "FATHER",
            "த/பெ",
        ),
        (
            re.compile(
                r"(?:க/பெ|கணவர்\s*பெயர்)\s*[:\-–]?\s*([\u0B80-\u0BFF \t\.]{3,50})(?=\s*[,;\n\r]|$)",
                re.IGNORECASE,
            ),
            "HUSBAND",
            "க/பெ",
        ),
        # Hindi: पिता का नाम: श्याम or पति का नाम: राम
        (
            re.compile(
                r"(?:पिता\s*का\s*नाम|आत्मज)\s*[:\-–]?\s*([\u0900-\u097F \t\.]{3,50})(?=\s*[,;\n\r]|$)",
                re.IGNORECASE,
            ),
            "FATHER",
            "पिता",
        ),
        (
            re.compile(
                r"(?:पति\s*का\s*नाम)\s*[:\-–]?\s*([\u0900-\u097F \t\.]{3,50})(?=\s*[,;\n\r]|$)",
                re.IGNORECASE,
            ),
            "HUSBAND",
            "पति",
        ),
    ]

    def _clean_name(self, text: str) -> str:
        """Clean extra punctuation and whitespace."""
        cleaned = re.sub(r"[\s\:\-\–\,\;\.]+$", "", text).strip()
        return re.sub(r"^[\s\:\-\–\,\;\.]+", "", cleaned).strip()

    def extract(self, context: ExtractionContext) -> List[ExtractedEntity]:
        entities: List[ExtractedEntity] = []
        text = context.raw_text

        # 1. Owner / Pattadar Name
        for pattern in self.OWNER_PATTERNS:
            match = pattern.search(text)
            if match:
                raw_name = self._clean_name(match.group(1))
                if len(raw_name) >= 3 and not re.match(
                    r"^(survey|patta|district|taluk|village)$",
                    raw_name,
                    re.IGNORECASE,
                ):
                    evidence = match.group(0).strip()
                    tokens_to_match = re.split(r"[\s:\-]+", evidence)
                    bbox, token_conf = self.find_token_bbox(
                        tokens_to_match, context.tokens
                    )
                    conf = round(0.4 * 88.0 + 0.6 * token_conf, 1)

                    entities.append(
                        ExtractedEntity(
                            field_key="PATTADAR_NAME",
                            raw_value=raw_name,
                            normalized_value=raw_name.title()
                            if raw_name.isascii()
                            else raw_name,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="RULE_BASED_PATTERN",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    break

        # 2. Relation Name & Relationship Type
        for pattern, rel_target, rel_code in self.RELATION_PATTERNS:
            match = pattern.search(text)
            if match:
                raw_rel_name = self._clean_name(match.group(1))
                if len(raw_rel_name) >= 3:
                    evidence = match.group(0).strip()
                    tokens_to_match = re.split(r"[\s:\-]+", evidence)
                    bbox, token_conf = self.find_token_bbox(
                        tokens_to_match, context.tokens
                    )
                    conf = round(0.4 * 88.0 + 0.6 * token_conf, 1)

                    # Relationship target entity (Father/Husband Name)
                    entities.append(
                        ExtractedEntity(
                            field_key="FATHER_HUSBAND_NAME",
                            raw_value=raw_rel_name,
                            normalized_value=raw_rel_name.title()
                            if raw_rel_name.isascii()
                            else raw_rel_name,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="RULE_BASED_PATTERN",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )

                    # Relationship type indicator
                    entities.append(
                        ExtractedEntity(
                            field_key="RELATIONSHIP_TYPE",
                            raw_value=rel_code,
                            normalized_value=rel_target,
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

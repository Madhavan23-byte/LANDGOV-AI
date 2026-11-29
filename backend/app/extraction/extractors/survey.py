"""
LandGov AI — Survey & Parcel Identifier Extractor.

Extracts:
- SURVEY_NUMBER
- SUBDIVISION
- SURVEY_SUBDIVISION
- PATTA_NUMBER
- ULPIN (Unique Land Parcel Identification Number)

Supports English, Tamil, and Hindi land record formats.
"""

import re
from typing import List

from app.extraction.base import BaseFieldExtractor, ExtractedEntity, ExtractionContext


class SurveyIdentifierExtractor(BaseFieldExtractor):
    """Extracts revenue survey numbers, subdivisions, patta numbers, and parcel identifiers."""

    @property
    def name(self) -> str:
        return "SurveyIdentifierExtractor"

    @property
    def category(self) -> str:
        return "PARCEL_IDENTIFIER"

    # Regex patterns for composite survey and subdivision: e.g. "142/5", "198/4A", "123/4B"
    SURVEY_SUBDIV_PATTERNS = [
        # English: Survey No. 142/5 or S.No 198/4A or Survey: 123/4B
        re.compile(
            r"(?:survey\s*(?:no\.?|number)?|s\.?no\.?|sy\.?\s*no\.?)\s*[:\-–]?\s*([0-9]{1,5}\s*/\s*[0-9]{1,4}[A-Za-z]{0,4})",
            re.IGNORECASE,
        ),
        # Tamil: சர்வே எண்: 142/5 or புல எண் 198/4A
        re.compile(
            r"(?:சர்வே\s*எண்|புல\s*எண்|நில\s*அளவை\s*எண்)\s*[:\-–]?\s*([0-9]{1,5}\s*/\s*[0-9]{1,4}[A-Za-z]{0,4})",
            re.IGNORECASE,
        ),
        # Hindi: खसरा संख्या 124/2 or सर्वे नं 123/4
        re.compile(
            r"(?:खसरा\s*(?:संख्या|नं\.?)|सर्वे\s*(?:संख्या|नं\.?))\s*[:\-–]?\s*([0-9]{1,5}\s*/\s*[0-9]{1,4}[A-Za-z]{0,4})",
            re.IGNORECASE,
        ),
        # Devanagari numerals: खसरा संख्या १२४/२
        re.compile(
            r"(?:खसरा\s*(?:संख्या|नं\.?)|सर्वे\s*(?:संख्या|नं\.?))\s*[:\-–]?\s*([०-९]{1,5}\s*/\s*[०-९]{1,4})",
            re.IGNORECASE,
        ),
    ]

    # Standalone survey number patterns
    SURVEY_ONLY_PATTERNS = [
        re.compile(
            r"(?:survey\s*(?:no\.?|number)?|s\.?no\.?|sy\.?\s*no\.?)\s*[:\-–]?\s*([0-9]{1,5})(?![0-9/])",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:சர்வே\s*எண்|புல\s*எண்)\s*[:\-–]?\s*([0-9]{1,5})(?![0-9/])",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:खसरा\s*(?:संख्या|नं\.?)|सर्वे\s*(?:संख्या|नं\.?))\s*[:\-–]?\s*([0-9]{1,5})(?![0-9/])",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:खसरा\s*(?:संख्या|नं\.?)|सर्वे\s*(?:संख्या|नं\.?))\s*[:\-–]?\s*([०-९]{1,5})(?![०-९/])",
            re.IGNORECASE,
        ),
    ]

    # Standalone subdivision patterns: e.g. "Subdivision: 4A", "உட்பிரிவு: 2B"
    SUBDIVISION_ONLY_PATTERNS = [
        re.compile(
            r"(?:sub[\s\-]?division\s*(?:no\.?)?|sub[\s\-]?div\.?)\s*[:\-–]?\s*([0-9]{1,4}[A-Za-z]{0,4})",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:உட்பிரிவு\s*(?:எண்)?|பிரிவு)\s*[:\-–]?\s*([0-9]{1,4}[A-Za-z]{0,4})",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:उप[\s\-]?विभाजन|हिस्सा\s*नं\.?)\s*[:\-–]?\s*([0-9]{1,4}[A-Za-z]{0,4})",
            re.IGNORECASE,
        ),
    ]

    # Patta number patterns: e.g. "Patta No: 142/5", "பட்டா எண்: 142/5", "खतौनी संख्या: 45"
    PATTA_PATTERNS = [
        re.compile(
            r"(?:patta\s*(?:no\.?|number)?)\s*[:\-–]?\s*([0-9]{1,6}(?:\s*/\s*[0-9]{1,4}[A-Za-z]{0,4})?)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:பட்டா\s*எண்|பட்டா\s*வகை)\s*[:\-–]?\s*([0-9]{1,6}(?:\s*/\s*[0-9]{1,4}[A-Za-z]{0,4})?)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:खतौनी\s*(?:संख्या|नं\.?))\s*[:\-–]?\s*([0-9]{1,6}(?:\s*/\s*[0-9]{1,4}[A-Za-z]{0,4})?)",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:खतौनी\s*(?:संख्या|नं\.?))\s*[:\-–]?\s*([०-९]{1,6})",
            re.IGNORECASE,
        ),
    ]

    # ULPIN 14-character alphanumeric identifier
    ULPIN_PATTERN = re.compile(
        r"(?:ulpin|unique\s*land\s*parcel\s*id(?:entifier)?)\s*[:\-–]?\s*([A-Za-z0-9]{14})",
        re.IGNORECASE,
    )

    def _convert_devanagari_numerals(self, text: str) -> str:
        """Convert Devanagari numerals (०-९) to ASCII digits (0-9)."""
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
        found_survey_subdiv = False

        # 1. Composite Survey / Subdivision matching
        for pattern in self.SURVEY_SUBDIV_PATTERNS:
            for match in pattern.finditer(text):
                raw_match = match.group(1).replace(" ", "")
                normalized_val = self._convert_devanagari_numerals(raw_match)
                evidence = match.group(0).strip()

                # Calculate spatial bounding box
                tokens_to_match = [
                    t for t in re.split(r"[\s/:\-]+", evidence) if len(t) > 0
                ]
                bbox, token_conf = self.find_token_bbox(tokens_to_match, context.tokens)
                conf = round(0.4 * 95.0 + 0.6 * token_conf, 1)

                # Composite entity
                entities.append(
                    ExtractedEntity(
                        field_key="SURVEY_SUBDIVISION",
                        raw_value=raw_match,
                        normalized_value=normalized_val,
                        confidence_score=conf,
                        bounding_box=bbox,
                        evidence_text=evidence,
                        extraction_method="RULE_BASED_PATTERN",
                        category=self.category,
                        language=context.language_hint,
                    )
                )

                # Split into survey number and subdivision
                if "/" in normalized_val:
                    parts = normalized_val.split("/", 1)
                    s_no, sub_div = parts[0].strip(), parts[1].strip()

                    entities.append(
                        ExtractedEntity(
                            field_key="SURVEY_NUMBER",
                            raw_value=s_no,
                            normalized_value=s_no,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="COMPOSITE_SPLIT",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    entities.append(
                        ExtractedEntity(
                            field_key="SUBDIVISION",
                            raw_value=sub_div,
                            normalized_value=sub_div,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="COMPOSITE_SPLIT",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    found_survey_subdiv = True
                break
            if found_survey_subdiv:
                break

        # 2. Standalone Survey Number (if not already captured from composite)
        if not found_survey_subdiv:
            for pattern in self.SURVEY_ONLY_PATTERNS:
                match = pattern.search(text)
                if match:
                    raw_val = match.group(1).strip()
                    norm_val = self._convert_devanagari_numerals(raw_val)
                    evidence = match.group(0).strip()
                    tokens_to_match = re.split(r"[\s:\-]+", evidence)
                    bbox, token_conf = self.find_token_bbox(
                        tokens_to_match, context.tokens
                    )
                    conf = round(0.4 * 90.0 + 0.6 * token_conf, 1)

                    entities.append(
                        ExtractedEntity(
                            field_key="SURVEY_NUMBER",
                            raw_value=raw_val,
                            normalized_value=norm_val,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="RULE_BASED_PATTERN",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    break

        # 3. Standalone Subdivision (if not captured from composite)
        if not found_survey_subdiv:
            for pattern in self.SUBDIVISION_ONLY_PATTERNS:
                match = pattern.search(text)
                if match:
                    raw_val = match.group(1).strip()
                    norm_val = self._convert_devanagari_numerals(raw_val)
                    evidence = match.group(0).strip()
                    tokens_to_match = re.split(r"[\s:\-]+", evidence)
                    bbox, token_conf = self.find_token_bbox(
                        tokens_to_match, context.tokens
                    )
                    conf = round(0.4 * 88.0 + 0.6 * token_conf, 1)

                    entities.append(
                        ExtractedEntity(
                            field_key="SUBDIVISION",
                            raw_value=raw_val,
                            normalized_value=norm_val,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="RULE_BASED_PATTERN",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    break

        # 4. Patta Number
        for pattern in self.PATTA_PATTERNS:
            match = pattern.search(text)
            if match:
                raw_val = match.group(1).replace(" ", "")
                norm_val = self._convert_devanagari_numerals(raw_val)
                evidence = match.group(0).strip()
                tokens_to_match = re.split(r"[\s/:\-]+", evidence)
                bbox, token_conf = self.find_token_bbox(tokens_to_match, context.tokens)
                conf = round(0.4 * 92.0 + 0.6 * token_conf, 1)

                entities.append(
                    ExtractedEntity(
                        field_key="PATTA_NUMBER",
                        raw_value=raw_val,
                        normalized_value=norm_val,
                        confidence_score=conf,
                        bounding_box=bbox,
                        evidence_text=evidence,
                        extraction_method="RULE_BASED_PATTERN",
                        category=self.category,
                        language=context.language_hint,
                    )
                )
                break

        # 5. ULPIN 14-digit identifier
        ulpin_match = self.ULPIN_PATTERN.search(text)
        if ulpin_match:
            raw_ulpin = ulpin_match.group(1).strip().upper()
            evidence = ulpin_match.group(0).strip()
            bbox, token_conf = self.find_token_bbox([raw_ulpin], context.tokens)
            conf = round(0.3 * 98.0 + 0.7 * token_conf, 1)

            entities.append(
                ExtractedEntity(
                    field_key="ULPIN",
                    raw_value=raw_ulpin,
                    normalized_value=raw_ulpin,
                    confidence_score=conf,
                    bounding_box=bbox,
                    evidence_text=evidence,
                    extraction_method="RULE_BASED_PATTERN",
                    category=self.category,
                    language=context.language_hint,
                )
            )

        return entities

"""
LandGov AI — Document Date Extractor.

Extracts:
- DOCUMENT_DATE / REGISTRATION_DATE
- ISSUE_DATE

Normalizes dates to ISO 8601 (YYYY-MM-DD) and validates range boundaries.
"""

from datetime import datetime
import re
from typing import List, Optional

from app.extraction.base import BaseFieldExtractor, ExtractedEntity, ExtractionContext


class DocumentDateExtractor(BaseFieldExtractor):
    """Extracts registration dates, issue dates, and normalizes to ISO 8601."""

    @property
    def name(self) -> str:
        return "DocumentDateExtractor"

    @property
    def category(self) -> str:
        return "DOCUMENT_METADATA"

    # Registration date patterns
    REG_DATE_PATTERNS = [
        re.compile(
            r"(?:registration\s*date|registered\s*on|reg\.?\s*date)\s*[:\-–]?\s*([0-9]{1,4}[/\-\.][0-9]{1,2}[/\-\.][0-9]{1,4})",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:பதிவு\s*நாள்|பதிவு\s*தேதி)\s*[:\-–]?\s*([0-9]{1,4}[/\-\.][0-9]{1,2}[/\-\.][0-9]{1,4})",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:पंजीकरण\s*दिनांक|पंजीयन\s*तारीख)\s*[:\-–]?\s*([0-9]{1,4}[/\-\.][0-9]{1,2}[/\-\.][0-9]{1,4})",
            re.IGNORECASE,
        ),
    ]

    # Issue date patterns
    ISSUE_DATE_PATTERNS = [
        re.compile(
            r"(?:issue\s*date|issued\s*on|date\s*of\s*issue)\s*[:\-–]?\s*([0-9]{1,4}[/\-\.][0-9]{1,2}[/\-\.][0-9]{1,4})",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:வழங்கப்பட்ட\s*தேதி|நாள்)\s*[:\-–]?\s*([0-9]{1,4}[/\-\.][0-9]{1,2}[/\-\.][0-9]{1,4})",
            re.IGNORECASE,
        ),
        re.compile(
            r"(?:जारी\s*दिनांक|दिनांक)\s*[:\-–]?\s*([0-9]{1,4}[/\-\.][0-9]{1,2}[/\-\.][0-9]{1,4})",
            re.IGNORECASE,
        ),
    ]

    # Standalone date pattern
    STANDALONE_DATE_PATTERN = re.compile(
        r"(?:date|தேதி|दिनांक)\s*[:\-–]?\s*([0-9]{1,4}[/\-\.][0-9]{1,2}[/\-\.][0-9]{1,4})",
        re.IGNORECASE,
    )

    def _parse_and_normalize_date(self, raw_date_str: str) -> Optional[str]:
        """Convert various date representations to standard ISO 8601 (YYYY-MM-DD)."""
        clean_date = re.sub(r"[^\d/\-\.]", "", raw_date_str).strip()
        parts = re.split(r"[/\-\.]", clean_date)
        if len(parts) != 3:
            return None

        p0, p1, p2 = parts[0], parts[1], parts[2]

        try:
            # Check YYYY-MM-DD format
            if len(p0) == 4:
                year, month, day = int(p0), int(p1), int(p2)
            # Check DD-MM-YYYY format
            elif len(p2) == 4:
                day, month, year = int(p0), int(p1), int(p2)
            # 2-digit year (e.g. 24 -> 2024, 98 -> 1998)
            elif len(p2) == 2:
                day, month = int(p0), int(p1)
                yr = int(p2)
                year = 2000 + yr if yr < 50 else 1900 + yr
            else:
                return None

            # Validate date constraints
            if not (1 <= month <= 12 and 1 <= day <= 31 and 1850 <= year <= 2030):
                return None

            dt = datetime(year, month, day)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            return None

    def extract(self, context: ExtractionContext) -> List[ExtractedEntity]:
        entities: List[ExtractedEntity] = []
        text = context.raw_text

        # 1. Registration Date
        for pattern in self.REG_DATE_PATTERNS:
            match = pattern.search(text)
            if match:
                raw_val = match.group(1).strip()
                norm_date = self._parse_and_normalize_date(raw_val)
                if norm_date:
                    evidence = match.group(0).strip()
                    tokens_to_match = re.split(r"[\s:\-]+", evidence)
                    bbox, token_conf = self.find_token_bbox(
                        tokens_to_match, context.tokens
                    )
                    conf = round(0.4 * 94.0 + 0.6 * token_conf, 1)

                    entities.append(
                        ExtractedEntity(
                            field_key="REGISTRATION_DATE",
                            raw_value=raw_val,
                            normalized_value=norm_date,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="RULE_BASED_PATTERN",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    break

        # 2. Issue Date
        for pattern in self.ISSUE_DATE_PATTERNS:
            match = pattern.search(text)
            if match:
                raw_val = match.group(1).strip()
                norm_date = self._parse_and_normalize_date(raw_val)
                if norm_date:
                    evidence = match.group(0).strip()
                    tokens_to_match = re.split(r"[\s:\-]+", evidence)
                    bbox, token_conf = self.find_token_bbox(
                        tokens_to_match, context.tokens
                    )
                    conf = round(0.4 * 92.0 + 0.6 * token_conf, 1)

                    entities.append(
                        ExtractedEntity(
                            field_key="ISSUE_DATE",
                            raw_value=raw_val,
                            normalized_value=norm_date,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="RULE_BASED_PATTERN",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )
                    break

        # 3. Standalone Date (fallback if no registration or issue date matched)
        if not entities:
            match = self.STANDALONE_DATE_PATTERN.search(text)
            if match:
                raw_val = match.group(1).strip()
                norm_date = self._parse_and_normalize_date(raw_val)
                if norm_date:
                    evidence = match.group(0).strip()
                    tokens_to_match = re.split(r"[\s:\-]+", evidence)
                    bbox, token_conf = self.find_token_bbox(
                        tokens_to_match, context.tokens
                    )
                    conf = round(0.4 * 85.0 + 0.6 * token_conf, 1)

                    entities.append(
                        ExtractedEntity(
                            field_key="DOCUMENT_DATE",
                            raw_value=raw_val,
                            normalized_value=norm_date,
                            confidence_score=conf,
                            bounding_box=bbox,
                            evidence_text=evidence,
                            extraction_method="RULE_BASED_PATTERN",
                            category=self.category,
                            language=context.language_hint,
                        )
                    )

        return entities

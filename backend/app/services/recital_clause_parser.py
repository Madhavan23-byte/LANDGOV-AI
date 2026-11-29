"""
LandGov AI — Module 2 Recital Clause Parser.

Parses recital sections of legal instruments to extract references to prior
title documents. Such references form the documentary chain of title:

    "Vendor purchased vide registered Sale Deed bearing Doc No. 450/1980
     on the file of Sub-Registrar, Egmore."

Extracted references are evidence pointers only — they do NOT constitute
verified title facts. Each reference carries:
  - prior_doc_number : as stated in the instrument
  - prior_doc_type   : inferred instrument type (optional)
  - prior_sro        : Sub-Registrar office name (optional)
  - prior_year       : year of prior instrument (optional)
  - prior_date       : full date if stated (optional, free text)
  - raw_clause       : verbatim matched text (source provenance)
  - confidence       : extraction confidence (0.0 – 1.0)

References:
    - Module 2 Phase 0: docs/module-2-phase-0/requirements_specification.md (Section 3.3)
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md
"""

import re
from dataclasses import dataclass
from typing import List, Optional, Tuple


# ---------------------------------------------------------------------------
# Data Class
# ---------------------------------------------------------------------------


@dataclass
class RecitalReference:
    """A single prior-title reference extracted from a recital clause."""

    prior_doc_number: str              # Document number as stated (e.g. "450/1980", "892 of 1965")
    prior_doc_type: Optional[str]      # "Sale Deed", "Gift Deed", etc.
    prior_sro: Optional[str]           # Sub-Registrar Office name
    prior_year: Optional[str]          # Year portion (e.g. "1980")
    prior_date: Optional[str]          # Full date if parseable (free text)
    raw_clause: str                    # Verbatim matched text from instrument
    confidence: float                  # 0.0 – 1.0


# ---------------------------------------------------------------------------
# Instrument type hints present in recital text
# ---------------------------------------------------------------------------

_DOC_TYPE_PATTERNS: List[Tuple[str, str]] = [
    (r"\bsale\s+deed\b", "Sale Deed"),
    (r"\bgift\s+deed\b", "Gift Deed"),
    (r"\bpartition\s+deed\b", "Partition Deed"),
    (r"\bsettlement\s+deed\b", "Settlement Deed"),
    (r"\brelease\s+deed\b", "Release Deed"),
    (r"\bmortgage\s+deed\b", "Mortgage Deed"),
    (r"\blease\s+deed\b", "Lease Deed"),
    (r"\bwill\b", "Will"),
    (r"\bconveyance\s+deed\b", "Conveyance Deed"),
    (r"\bdecree\b", "Court Decree"),
    (r"\bpatta\b", "Patta Passbook"),
]

# ---------------------------------------------------------------------------
# Document number + SRO extraction patterns
# ---------------------------------------------------------------------------

# Matches patterns like:
#   "Doc No. 450/1980", "Doc No.892/1965", "Document No. 1234 of 2001",
#   "bearing Document No.892 of 1965", "vide Doc No.450/1980",
#   "No.1234/95", "No. 234/1990"
_DOC_NUMBER_PATTERNS = [
    # "Doc No. 450/1980" or "Document Number 450/1980" or "Doc. No. 450 of 1980"
    re.compile(
        r"(?:document\s+no\.?|doc\.?\s*no\.?|reg\.?\s*no\.?|registered\s+no\.?)\s*"
        r"(\d[\d/\-]*)(?:\s+of\s+(\d{4}))?",
        re.IGNORECASE,
    ),
    # "No. 450/1980" standalone (cadastral survey numbers excluded in parse_recitals)
    re.compile(
        r"(?<!\w)no\.\s*(\d[\d/\-]*)(?:\s+of\s+(\d{4}))?",
        re.IGNORECASE,
    ),
]

# SRO mention: "Sub-Registrar, Egmore" / "SRO Poonamallee" / "on the file of Sub-Registrar, Poonamallee"
_SRO_PATTERN = re.compile(
    r"(?:on\s+the\s+file\s+of\s+(?:the\s+)?(?:sub[-\s]?registrar(?:'?s?)?[\s,]+(?:of\s+)?|s\.?r\.?o\.?\s+)?|"
    r"sub[-\s]?registrar(?:'?s?)?[\s,]+(?:of\s+)?|"
    r"s\.?r\.?o\.?\s+(?:of\s+)?)"
    r"([A-Za-z][A-Za-z\s\-]{2,50}?)(?=\s*[,.\n]|$)",
    re.IGNORECASE,
)

# Year: 4-digit year in 1800–2050 range
_YEAR_PATTERN = re.compile(r"\b(1[89]\d{2}|20[0-4]\d|2050)\b")

# Full date: "15.04.1980" or "15/04/1980" or "15-04-1980"
_DATE_PATTERN = re.compile(
    r"\b(\d{1,2}[.\-/]\d{1,2}[.\-/]\d{4})\b"
)

# Anchor phrases that indicate a recital reference
_ANCHOR_PATTERNS = [
    re.compile(
        r"(?:vide\s+(?:registered\s+)?|as\s+per\s+(?:registered\s+)?|"
        r"under\s+(?:registered\s+)?|purchased\s+(?:under|vide|as\s+per)\s+(?:registered\s+)?|"
        r"originally\s+(?:purchased|acquired|belonged\s+to\s+\w+)\s+(?:under|vide|as\s+per)?\s*(?:registered\s+)?)"
        r"(?:sale\s+deed|gift\s+deed|partition\s+deed|settlement\s+deed|release\s+deed|"
        r"mortgage\s+deed|lease\s+deed|will|conveyance\s+deed|deed\s+of\s+\w+|document)?"
        r"[^.]{0,120}(?:doc\.?\s*no\.?|document\s+no\.?|no\.)\s*[\d][\d/\-]*",
        re.IGNORECASE,
    ),
]


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------


class RecitalClauseParser:
    """
    Extracts prior title document references from recital / schedule-A text.

    Extracted references are evidence pointers; they represent the state of
    the document as written and must not be treated as verified facts.
    """

    def parse_recitals(self, recital_text: str) -> List[RecitalReference]:
        """
        Parse all prior-document references from a recital text block.

        Args:
            recital_text: Free-text recital content from a legal instrument.

        Returns:
            List of RecitalReference objects, one per distinct prior document found.
            Returns empty list if no references are detected.
        """
        if not recital_text or not recital_text.strip():
            return []

        references: List[RecitalReference] = []
        seen_doc_numbers: set = set()

        # Iterate over all document number pattern matches in the text
        for pattern in _DOC_NUMBER_PATTERNS:
            for match in pattern.finditer(recital_text):
                # Exclude cadastral / parcel numbers preceding the match (e.g. "Survey No. 142/1", "Plot No. 5")
                prefix_context = recital_text[max(0, match.start() - 30) : match.start()]
                if re.search(r"\b(?:survey|sy\.?|plot|khasra|gat|door|flat|hissa|patta)\s*$", prefix_context, re.IGNORECASE):
                    continue

                doc_num_raw = match.group(1).strip().rstrip("/")
                of_year = match.group(2) if len(match.groups()) >= 2 else None

                # Canonicalise: "892 of 1965" → "892/1965"
                if of_year and "/" not in doc_num_raw and "-" not in doc_num_raw:
                    doc_number = f"{doc_num_raw}/{of_year}"
                else:
                    doc_number = doc_num_raw

                key = doc_number.lower()
                if key in seen_doc_numbers:
                    continue
                seen_doc_numbers.add(key)

                # Context window around the match
                start = max(0, match.start() - 150)
                end = min(len(recital_text), match.end() + 150)
                clause = recital_text[start:end].strip()

                doc_type = self._detect_doc_type(clause)
                sro = self._detect_sro(clause)
                year = of_year or self._detect_year(clause, doc_number)
                date_str = self._detect_date(clause)
                confidence = self._compute_confidence(doc_number, doc_type, sro, year)

                references.append(
                    RecitalReference(
                        prior_doc_number=doc_number,
                        prior_doc_type=doc_type,
                        prior_sro=sro,
                        prior_year=year,
                        prior_date=date_str,
                        raw_clause=clause[:500],
                        confidence=confidence,
                    )
                )

        return references

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _detect_doc_type(self, text: str) -> Optional[str]:
        for pattern_str, label in _DOC_TYPE_PATTERNS:
            if re.search(pattern_str, text, re.IGNORECASE):
                return label
        return None

    def _detect_sro(self, text: str) -> Optional[str]:
        m = _SRO_PATTERN.search(text)
        if m:
            val = m.group(1).strip().rstrip(",. ")
            # If "Sub-Registrar" leaked into captured value, strip it
            val = re.sub(
                r"^(?:the\s+)?sub[-\s]?registrar(?:'?s?)?[\s,]+(?:of\s+)?",
                "",
                val,
                flags=re.IGNORECASE,
            ).strip()
            if val and len(val) >= 2:
                return val
        return None

    def _detect_year(self, text: str, doc_number: str) -> Optional[str]:
        # Year embedded in doc_number (e.g. "450/1980")
        slash_parts = doc_number.split("/")
        for part in slash_parts:
            if _YEAR_PATTERN.fullmatch(part.strip()):
                return part.strip()
        # Year from surrounding text
        years = _YEAR_PATTERN.findall(text)
        if years:
            return years[0]
        return None

    def _detect_date(self, text: str) -> Optional[str]:
        m = _DATE_PATTERN.search(text)
        return m.group(1) if m else None

    @staticmethod
    def _compute_confidence(
        doc_number: str,
        doc_type: Optional[str],
        sro: Optional[str],
        year: Optional[str],
    ) -> float:
        """Heuristic confidence score based on the amount of information extracted."""
        score = 0.5  # base: found a document number
        if doc_type:
            score += 0.2
        if sro:
            score += 0.15
        if year:
            score += 0.15
        return min(round(score, 2), 1.0)

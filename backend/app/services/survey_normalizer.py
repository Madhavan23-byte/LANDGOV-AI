"""
LandGov AI — Survey and Subdivision Identifier Normalizer.

Standardizes cadastral survey and subdivision identifiers across diverse
Indian state formats (Tamil Nadu, UP/Northern Khasra, Maharashtra Gat, Karnataka)
while preserving the original raw inputs for evidentiary integrity.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.1)
    - Module 2 Phase 0: docs/module-2-phase-0/development_roadmap.md (Phase 2)
"""

import re
from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class NormalizedSurveyResult:
    """Normalized survey and subdivision representation."""

    raw_survey_number: str
    normalized_survey_number: str
    raw_subdivision_number: Optional[str]
    normalized_subdivision_number: Optional[str]
    composite_parcel_id: Optional[str] = None
    regional_format_detected: str = "GENERIC"


class SurveyIdentifierNormalizer:
    """Normalizes cadastral survey numbers, subdivision codes, and composite parcel IDs."""

    # Common survey prefixes to strip from raw inputs
    _SURVEY_PREFIX_PATTERN = re.compile(
        r"^(?:(?:field\s+survey\s+no\.?|field\s+survey\s+number|f\.?\s*s\.?\s*no\.?|fsno|f\.s|s\.?\s*no\.?|sno|sy\.?\s*no\.?|sy\s+no|survey\s+no\.?|survey\s+number|re-survey\s+no\.?|resurvey\s+no\.?|r\.?\s*s\.?\s*no\.?|rsno|khasra\s+no\.?|khasra|kh\.?\s*no\.?|kh\s+no|gat\s+no\.?|gat|gut\s+no\.?|paimash\s+no\.?|paimash|town\s+survey\s+no\.?|t\.?\s*s\.?\s*no\.?|tsno|t\.s)\.?\s*[:\-\.]?\s*)",
        re.IGNORECASE,
    )

    # Sub-division prefixes within string
    _SUBDIV_PREFIX_PATTERN = re.compile(
        r"(?:(?:sub-division|subdivision|sub\s+div|subdiv|hissa\s+no\.?|hissa|pot\s+hissa\.?|poti)\.?\s*[:\-\.]?\s*)",
        re.IGNORECASE,
    )

    @classmethod
    def strip_leading_zeros(cls, token: str) -> str:
        """Strip leading zeros from an alphanumeric or numeric token.

        Examples:
            - '0142' -> '142'
            - '007' -> '7'
            - '0' -> '0'
            - '01A' -> '1A'
            - '002B3' -> '2B3'
            - 'A' -> 'A'
        """
        token = token.strip()
        if not token:
            return token

        # If purely digits:
        if token.isdigit():
            return str(int(token))

        # If starts with digits followed by letters/tokens (e.g. 01A, 002B)
        match = re.match(r"^0+([1-9]\d*[A-Za-z0-9_/\-\.]*)$", token)
        if match:
            return match.group(1)

        # If string is all zeros followed by letters, e.g. '0A' -> '0A' or 'A'?
        # Keep '0' + letter as is, or strip if 00A -> 0A?
        match_zero_prefix = re.match(r"^0+([A-Za-z].*)$", token)
        if match_zero_prefix:
            return match_zero_prefix.group(1)

        return token

    @classmethod
    def clean_token(cls, token: str) -> str:
        """Remove redundant punctuation, collapse spaces, and uppercase."""
        token = token.strip().upper()
        # Collapse multiple spaces
        token = re.sub(r"\s+", " ", token)
        # Collapse repeated separators like '//' or '--'
        token = re.sub(r"/+", "/", token)
        token = re.sub(r"-+", "-", token)
        token = re.sub(r"\.+", ".", token)
        return token.strip()

    @classmethod
    def detect_regional_format(
        cls,
        raw_survey: str,
        state_code: Optional[str] = None,
    ) -> str:
        """Identify regional land record conventions from terminology or state code."""
        text = raw_survey.upper()
        if state_code:
            sc = state_code.upper().strip()
            if sc in ("IN-TN", "TN"):
                return "TAMIL_NADU"
            if sc in ("IN-UP", "UP"):
                return "NORTH_KHASRA"
            if sc in ("IN-MH", "MH"):
                return "MAHARASHTRA_GAT"
            if sc in ("IN-KA", "KA"):
                return "KARNATAKA"

        if "KHASRA" in text or " KH." in text or " MIN" in text:
            return "NORTH_KHASRA"
        if "GAT" in text or "GUT" in text:
            return "MAHARASHTRA_GAT"
        if "HISSA" in text or "POTI" in text:
            return "KARNATAKA"
        if re.search(r"\b(?:F\.?S\.?NO|S\.?NO|UDR)\b", text):
            return "TAMIL_NADU"

        return "GENERIC"

    @classmethod
    def split_survey_and_subdivision(
        cls,
        raw_survey: str,
        explicit_subdivision: Optional[str] = None,
    ) -> Tuple[str, Optional[str]]:
        """Split a survey input string if it contains composite subdivision markers."""
        cleaned = cls._SURVEY_PREFIX_PATTERN.sub("", raw_survey.strip())
        cleaned = cls.clean_token(cleaned)

        if not cleaned:
            raise ValueError("Survey number cannot be empty or purely prefix labels.")

        # If an explicit subdivision was already provided, only treat raw_survey as survey base
        if explicit_subdivision and explicit_subdivision.strip():
            # Check if raw_survey also contained a subdivision part, e.g. 142/1A with explicit 1A
            # If so, remove the slash part from the survey
            if "/" in cleaned:
                parts = cleaned.split("/", 1)
                return parts[0].strip(), explicit_subdivision.strip()
            return cleaned, explicit_subdivision.strip()

        # Check for hissa / subdivision prefix pattern inside the string
        # e.g., "142 Hissa 1A" or "Gat 214 / Hissa 3"
        hissa_match = cls._SUBDIV_PREFIX_PATTERN.search(cleaned)
        if hissa_match:
            base = cleaned[: hissa_match.start()].strip()
            subdiv = cleaned[hissa_match.end() :].strip()
            base = re.sub(r"[\s/\-]+$", "", base).strip()
            return base, subdiv if subdiv else None

        # Check for standard slash delimiter (e.g. 142/1A, 45/2, 105/1/A)
        if "/" in cleaned:
            parts = cleaned.split("/", 1)
            base = parts[0].strip()
            subdiv = parts[1].strip()
            return base, subdiv if subdiv else None

        # Check for dash delimiter when separating survey from alphanumeric subdivision
        # e.g. "142-1A" or "142-1-B" -> survey 142, subdiv 1A or 1-B
        dash_match = re.match(r"^(\d+)\s*-\s*([0-9A-Za-z]+(?:\s*-\s*[0-9A-Za-z]+)*)$", cleaned)
        if dash_match:
            return dash_match.group(1).strip(), dash_match.group(2).strip()

        return cleaned, None

    @classmethod
    def normalize_survey_number(cls, raw_survey: str) -> str:
        """Normalize a base survey or khasra number string.

        Strips prefixes, removes leading zeros from numeric components,
        collapses whitespace and normalizes punctuation.
        """
        if not raw_survey or not raw_survey.strip():
            raise ValueError("Survey number cannot be empty.")

        cleaned = cls._SURVEY_PREFIX_PATTERN.sub("", raw_survey.strip())
        cleaned = cls.clean_token(cleaned)

        if not cleaned:
            raise ValueError(f"Survey number '{raw_survey}' contains only prefix labels.")

        # If it contains subparts separated by slashes or hyphens (when normalizing purely the survey component)
        # normalize each numeric part by stripping leading zeros
        def _strip_part(part: str) -> str:
            subparts = re.split(r"([/\-\s\.]+)", part)
            result = []
            for sp in subparts:
                if sp and sp.isdigit():
                    result.append(str(int(sp)))
                elif sp:
                    result.append(cls.strip_leading_zeros(sp))
            return "".join(result)

        normalized = _strip_part(cleaned)
        # Final cleanup of any duplicate separators or whitespace
        normalized = cls.clean_token(normalized)
        return normalized

    @classmethod
    def normalize_subdivision(cls, raw_subdivision: Optional[str]) -> Optional[str]:
        """Normalize a subdivision, hissa, or sub-parcel code.

        Examples:
            - '01A' -> '1A'
            - '1-a' -> '1A' (or '1-A')
            - ' / 02 ' -> '2'
            - '2 min' -> '2 MIN'
            - None / '' -> None
        """
        if not raw_subdivision or not raw_subdivision.strip():
            return None

        cleaned = cls._SUBDIV_PREFIX_PATTERN.sub("", raw_subdivision.strip())
        cleaned = cls.clean_token(cleaned)
        cleaned = re.sub(r"^[\s/\-]+", "", cleaned)  # strip leading slashes/dashes
        cleaned = re.sub(r"[\s/\-]+$", "", cleaned)  # strip trailing slashes/dashes

        if not cleaned:
            return None

        # Handle '1 - A' or '1 / A' or '1-B' -> collapse spaces around hyphens/slashes
        cleaned = re.sub(r"\s*([/\-])\s*", r"\1", cleaned)

        # Normalize parts by stripping leading zeros
        parts = re.split(r"([/\-])", cleaned)
        normalized_parts = []
        for p in parts:
            if p in ("/", "-"):
                normalized_parts.append(p)
            elif p.isdigit():
                normalized_parts.append(str(int(p)))
            else:
                # e.g., '01A' -> '1A', '02 MIN' -> '2 MIN'
                tokens = p.split()
                norm_tokens = []
                for t in tokens:
                    norm_tokens.append(cls.strip_leading_zeros(t))
                normalized_parts.append(" ".join(norm_tokens))

        result = "".join(normalized_parts)
        # For standard Tamil Nadu / South patterns like 1-A, prefer 1A if it's digit-letter
        result = re.sub(r"^(\d+)-([A-Z])$", r"\1\2", result)
        return result

    @classmethod
    def generate_normalized_parcel_id(
        cls,
        state_code: str,
        district_name: str,
        taluk_name: str,
        village_code: str,
        survey_number: str,
        subdivision_number: Optional[str] = None,
    ) -> str:
        """Construct the canonical normalized parcel identifier string.

        Format:
            STATE:DISTRICT:TALUK:VILLAGE_CODE:SURVEY:SUBDIV
        Example:
            IN-TN:TIRUVALLUR:POONAMALLEE:629123:142:1A
            IN-TN:TIRUVALLUR:POONAMALLEE:629123:142:0 (when un-subdivided)
        """
        sc = cls.clean_token(state_code).replace(" ", "")
        dist = cls.clean_token(district_name)
        taluk = cls.clean_token(taluk_name)
        vill = cls.clean_token(village_code).replace(" ", "")
        survey = cls.normalize_survey_number(survey_number)
        subdiv = cls.normalize_subdivision(subdivision_number)

        subdiv_token = subdiv if subdiv else "0"

        # Replace any inner colon with dash to protect delimiter integrity
        sc = sc.replace(":", "-")
        dist = dist.replace(":", "-")
        taluk = taluk.replace(":", "-")
        vill = vill.replace(":", "-")
        survey = survey.replace(":", "-")
        subdiv_token = subdiv_token.replace(":", "-")

        return f"{sc}:{dist}:{taluk}:{vill}:{survey}:{subdiv_token}"

    @classmethod
    def normalize(
        cls,
        raw_survey_number: str,
        raw_subdivision_number: Optional[str] = None,
        state_code: Optional[str] = None,
        district_name: Optional[str] = None,
        taluk_name: Optional[str] = None,
        village_code: Optional[str] = None,
    ) -> NormalizedSurveyResult:
        """Full normalization lifecycle for survey, subdivision, and composite ID."""
        if not raw_survey_number or not raw_survey_number.strip():
            raise ValueError("raw_survey_number cannot be empty.")

        # 1. Detect regional format
        regional_format = cls.detect_regional_format(raw_survey_number, state_code=state_code)

        # 2. Split survey and subdivision if composite in input string
        extracted_survey, extracted_subdiv = cls.split_survey_and_subdivision(
            raw_survey_number,
            explicit_subdivision=raw_subdivision_number,
        )

        # 3. Normalize individual parts
        norm_survey = cls.normalize_survey_number(extracted_survey)
        norm_subdiv = cls.normalize_subdivision(extracted_subdiv)

        # 4. Generate composite parcel ID if location fields are provided
        composite_id = None
        if state_code and district_name and taluk_name and village_code:
            composite_id = cls.generate_normalized_parcel_id(
                state_code=state_code,
                district_name=district_name,
                taluk_name=taluk_name,
                village_code=village_code,
                survey_number=norm_survey,
                subdivision_number=norm_subdiv,
            )

        return NormalizedSurveyResult(
            raw_survey_number=raw_survey_number,
            normalized_survey_number=norm_survey,
            raw_subdivision_number=raw_subdivision_number or extracted_subdiv,
            normalized_subdivision_number=norm_subdiv,
            composite_parcel_id=composite_id,
            regional_format_detected=regional_format,
        )

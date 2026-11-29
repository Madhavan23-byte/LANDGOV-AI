"""
LandGov AI — Module 2 PII Masking Service.

Detects and masks personally identifiable information (PAN, Aadhaar) found in
legal instrument party records. Raw PII is never persisted; only masked values
are stored.

Masking rules:
    - PAN   : Keep last 4 characters, replace preceding 6 with 'X'.
              E.g. "ABCDE1234F" → "XXXXX1234F"
    - Aadhaar: Keep last 4 digits, group-mask rest as "XXXX-XXXX-".
              E.g. "1234 5678 9012" → "XXXX-XXXX-9012"

References:
    - Module 2 Phase 0: docs/module-2-phase-0/security_and_risk_assessment.md
    - Information Technology (Reasonable Security Practices) Rules, 2011
    - Aadhaar (Targeted Delivery) Act, 2016 — Section 29 prohibition on bare display
"""

import re
from typing import Optional, Tuple

# ---------------------------------------------------------------------------
# PAN Patterns
# ---------------------------------------------------------------------------

# Standard PAN: exactly 10 chars — 5 alpha + 4 digit + 1 alpha (case-insensitive)
_PAN_PATTERN = re.compile(r"\b([A-Z]{5})(\d{4})([A-Z])\b", re.IGNORECASE)

# ---------------------------------------------------------------------------
# Aadhaar Patterns
# ---------------------------------------------------------------------------

# Aadhaar: 12 digits, optionally space- or hyphen-separated in groups of 4
_AADHAAR_PATTERN = re.compile(
    r"\b(\d{4})[\s\-]?(\d{4})[\s\-]?(\d{4})\b"
)

# ---------------------------------------------------------------------------
# Service
# ---------------------------------------------------------------------------


class PiiMaskingService:
    """
    Detects and irreversibly masks PAN and Aadhaar values before persistence.

    Design constraints:
    - Raw PAN/Aadhaar values must NEVER be stored in any database column.
    - Only masked representations are returned for storage.
    - Detection from raw text returns masked value only; raw value is discarded
      after masking and must not be passed to any downstream system.
    """

    # ------------------------------------------------------------------
    # Individual masking methods
    # ------------------------------------------------------------------

    def mask_pan(self, pan: str) -> str:
        """
        Mask a PAN card number.

        Args:
            pan: Raw PAN string (e.g. "ABCDE1234F").

        Returns:
            Masked PAN (e.g. "XXXXX1234F").

        Raises:
            ValueError: If the input is not a valid 10-character PAN.
        """
        clean = pan.strip().upper()
        if not _PAN_PATTERN.fullmatch(clean):
            raise ValueError(
                f"Invalid PAN format: '{pan}'. Expected format: 5 alpha + 4 digits + 1 alpha."
            )
        return "X" * 5 + clean[5:9] + clean[9]

    def mask_aadhaar(self, aadhaar: str) -> str:
        """
        Mask an Aadhaar number.

        Args:
            aadhaar: Raw Aadhaar string with optional spaces/hyphens
                     (e.g. "1234 5678 9012" or "123456789012").

        Returns:
            Masked Aadhaar in format "XXXX-XXXX-NNNN".

        Raises:
            ValueError: If the input does not resolve to 12 digits.
        """
        digits = re.sub(r"[\s\-]", "", aadhaar.strip())
        if not digits.isdigit() or len(digits) != 12:
            raise ValueError(
                f"Invalid Aadhaar format: '{aadhaar}'. Expected 12 digits (spaces/hyphens allowed)."
            )
        return f"XXXX-XXXX-{digits[8:]}"

    # ------------------------------------------------------------------
    # Detection + masking from raw text
    # ------------------------------------------------------------------

    def detect_and_mask_pan(self, raw_text: str) -> Optional[str]:
        """
        Detect the first PAN in raw_text and return its masked value.

        Returns:
            Masked PAN string, or None if no PAN detected.
        """
        match = _PAN_PATTERN.search(raw_text.upper())
        if not match:
            return None
        raw_pan = match.group(0).upper()
        return "X" * 5 + raw_pan[5:9] + raw_pan[9]

    def detect_and_mask_aadhaar(self, raw_text: str) -> Optional[str]:
        """
        Detect the first Aadhaar-like sequence in raw_text and return its masked value.

        Returns:
            Masked Aadhaar string in "XXXX-XXXX-NNNN" format, or None.
        """
        match = _AADHAAR_PATTERN.search(raw_text)
        if not match:
            return None
        digits = match.group(1) + match.group(2) + match.group(3)
        return f"XXXX-XXXX-{digits[8:]}"

    def detect_and_mask_id_proof(
        self,
        raw_text: str,
    ) -> Tuple[Optional[str], Optional[str]]:
        """
        Auto-detect PAN or Aadhaar in raw_text and return (id_proof_type, id_proof_masked).

        PAN is checked first. If none found, Aadhaar is checked.

        Args:
            raw_text: Raw text potentially containing PAN or Aadhaar.

        Returns:
            (id_proof_type, id_proof_masked) tuple, or (None, None) if not detected.
            id_proof_type is "PAN" or "AADHAAR_MASKED".
        """
        masked_pan = self.detect_and_mask_pan(raw_text)
        if masked_pan:
            return ("PAN", masked_pan)

        masked_aadhaar = self.detect_and_mask_aadhaar(raw_text)
        if masked_aadhaar:
            return ("AADHAAR_MASKED", masked_aadhaar)

        return (None, None)

    def mask_id_proof_value(self, id_proof_type: str, id_proof_value: str) -> str:
        """
        Mask a known id_proof_value based on the declared id_proof_type.

        Args:
            id_proof_type: "PAN", "AADHAAR_MASKED", "VOTER_ID", "PASSPORT", etc.
            id_proof_value: Raw identity proof value to mask.

        Returns:
            Masked value. For unrecognised types, returns a generic mask.
        """
        t = id_proof_type.strip().upper()
        if t == "PAN":
            return self.mask_pan(id_proof_value)
        if t in ("AADHAAR", "AADHAAR_MASKED"):
            return self.mask_aadhaar(id_proof_value)
        # For other types (VOTER_ID, PASSPORT): mask all but last 4 characters
        clean = id_proof_value.strip()
        if len(clean) <= 4:
            return "X" * len(clean)
        return "X" * (len(clean) - 4) + clean[-4:]

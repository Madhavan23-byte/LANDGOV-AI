"""
LandGov AI — Module 2 Area Extent Converter.

Converts stated property extents between Indian land measurement units and
SI square metres for standardised database storage.

Supported units:
    ACRES_CENTS   : Acres + fractional cents (1 Acre = 100 Cents = 4046.8564 m²)
    GUNTHAS       : Gunthas (1 Acre = 40 Gunthas → 1 Guntha = 101.1714 m²)
    BIGHAS        : Bighas (UP standard: 1 Bigha = 2529.29 m²)
    HECTARES_ARES : Hectares / Ares (1 Hectare = 10 000 m², 1 Are = 100 m²)
    SQ_FT         : Square feet (1 sq ft = 0.09290304 m²)
    SQ_METERS     : Square metres (identity conversion)

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.5)
    - National Council for Applied Economic Research land measurement standards
"""

import re
from decimal import ROUND_HALF_UP, Decimal
from typing import Tuple


# ---------------------------------------------------------------------------
# Conversion Factors (all → sq metres)
# ---------------------------------------------------------------------------

CONVERSION_FACTORS: dict = {
    "ACRES_CENTS":   Decimal("4046.8564"),   # per Acre  (1 Acre = 4046.8564 m²)
    "CENTS":         Decimal("40.4686"),     # per Cent  (1/100 Acre)
    "GUNTHAS":       Decimal("101.1714"),    # per Guntha (1 Acre = 40 Gunthas)
    "BIGHAS":        Decimal("2529.29"),     # per Bigha (UP standard)
    "HECTARES_ARES": Decimal("10000.0"),     # per Hectare
    "ARES":          Decimal("100.0"),       # per Are   (1/100 Hectare)
    "SQ_FT":         Decimal("0.09290304"),  # per sq ft
    "SQ_METERS":     Decimal("1.0"),         # identity
}

# Human-readable aliases → canonical unit key
_UNIT_ALIASES: dict = {
    "acre":          "ACRES_CENTS",
    "acres":         "ACRES_CENTS",
    "ac":            "ACRES_CENTS",
    "cent":          "CENTS",
    "cents":         "CENTS",
    "guntha":        "GUNTHAS",
    "gunthas":       "GUNTHAS",
    "gunthe":        "GUNTHAS",
    "bigha":         "BIGHAS",
    "bighas":        "BIGHAS",
    "hectare":       "HECTARES_ARES",
    "hectares":      "HECTARES_ARES",
    "ha":            "HECTARES_ARES",
    "are":           "ARES",
    "ares":          "ARES",
    "sq ft":         "SQ_FT",
    "sq. ft":        "SQ_FT",
    "sq. ft.":       "SQ_FT",
    "sqft":          "SQ_FT",
    "square feet":   "SQ_FT",
    "square foot":   "SQ_FT",
    "sq m":          "SQ_METERS",
    "sq. m":         "SQ_METERS",
    "sq. m.":        "SQ_METERS",
    "sqm":           "SQ_METERS",
    "square meter":  "SQ_METERS",
    "square metre":  "SQ_METERS",
    "square meters": "SQ_METERS",
    "square metres": "SQ_METERS",
    "m2":            "SQ_METERS",
    "m²":            "SQ_METERS",
}

# Pattern: "1 acre 20 cents"  or "0.50 acres" or "2.5 hectares"
_COMPOSITE_PATTERN = re.compile(
    r"(?P<major>\d+(?:\.\d+)?)\s*(?P<major_unit>[a-z²\.]+(?:\s+[a-z]+)?)"
    r"(?:\s+(?P<minor>\d+(?:\.\d+)?)\s*(?P<minor_unit>[a-z²\.]+(?:\s+[a-z]+)?))?",
    re.IGNORECASE,
)


class AreaExtentConverter:
    """
    Converts stated area extents in Indian land measurement units to sq metres.

    Usage:
        converter = AreaExtentConverter()
        sq_m = converter.convert_to_sq_meters(Decimal("1"), "ACRES_CENTS")
        # → Decimal("4046.8564")

        extent, unit = converter.parse_extent_string("1 acre 20 cents")
        sq_m = converter.convert_to_sq_meters(extent, unit)
    """

    def convert_to_sq_meters(
        self, extent: Decimal, unit: str
    ) -> Decimal:
        """
        Convert an extent value in the given unit to square metres.

        Args:
            extent: Area quantity (must be positive).
            unit:   Unit key from CONVERSION_FACTORS or an alias.

        Returns:
            Area in square metres, rounded to 4 decimal places.

        Raises:
            ValueError: If unit is unrecognised or extent is non-positive.
        """
        if extent <= 0:
            raise ValueError(f"Area extent must be positive, got {extent}.")

        canonical_unit = self._resolve_unit(unit)
        factor = CONVERSION_FACTORS.get(canonical_unit)
        if factor is None:
            raise ValueError(
                f"Unrecognised area unit: '{unit}'. "
                f"Valid units: {sorted(CONVERSION_FACTORS.keys())}"
            )
        result = extent * factor
        return result.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)

    def parse_extent_string(self, raw: str) -> Tuple[Decimal, str]:
        """
        Parse a free-text extent string into (extent, canonical_unit).

        Supports:
            "1 acre 20 cents"   → (Decimal("1.20"), "ACRES_CENTS")
            "0.5 acres"         → (Decimal("0.5"),  "ACRES_CENTS")
            "4046.86 sq m"      → (Decimal("4046.86"), "SQ_METERS")
            "2 Gunthas"         → (Decimal("2"), "GUNTHAS")
            "1 hectare 50 ares" → composite not directly supported; returns hectares only

        Args:
            raw: Human-readable area string from document.

        Returns:
            (Decimal extent, canonical_unit_string) tuple.

        Raises:
            ValueError: If the string cannot be parsed.
        """
        clean = raw.strip().lower()
        m = _COMPOSITE_PATTERN.search(clean)
        if not m:
            raise ValueError(f"Cannot parse area string: '{raw}'")

        major_val = Decimal(m.group("major"))
        major_unit_str = (m.group("major_unit") or "").strip()
        major_unit = self._resolve_unit(major_unit_str)

        minor_val_str = m.group("minor")
        minor_unit_str = (m.group("minor_unit") or "").strip()

        if minor_val_str and minor_unit_str:
            minor_val = Decimal(minor_val_str)
            try:
                minor_unit = self._resolve_unit(minor_unit_str)
            except ValueError:
                minor_unit = None

            # Combine ACRES_CENTS composite: "1 acre 20 cents" → 1.20 acres
            if major_unit == "ACRES_CENTS" and minor_unit == "CENTS":
                # cents as fractional acres: 20 cents = 0.20 acres
                total = major_val + (minor_val / Decimal("100"))
                return (total, "ACRES_CENTS")

        return (major_val, major_unit)

    # ------------------------------------------------------------------
    # Internal
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_unit(unit_str: str) -> str:
        """Resolve a human-readable unit string to a canonical key."""
        clean = unit_str.strip().lower().rstrip(".")
        # Direct alias lookup
        if clean in _UNIT_ALIASES:
            return _UNIT_ALIASES[clean]
        # Try the original uppercase as a direct key
        upper = unit_str.strip().upper()
        if upper in CONVERSION_FACTORS:
            return upper
        # Fallback: strip trailing 's'
        singular = clean.rstrip("s")
        if singular in _UNIT_ALIASES:
            return _UNIT_ALIASES[singular]
        raise ValueError(
            f"Unrecognised area unit: '{unit_str}'. "
            f"Supported aliases: {sorted(_UNIT_ALIASES.keys())}"
        )

    def supported_units(self) -> list:
        """Return a sorted list of all canonical unit keys."""
        return sorted(CONVERSION_FACTORS.keys())

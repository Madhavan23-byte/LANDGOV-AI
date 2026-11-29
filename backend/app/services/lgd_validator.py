"""
LandGov AI — Local Government Directory (LGD) Geo-Hierarchy Validator.

Validates State -> District -> Taluk/Tehsil -> Village cadastral administrative
hierarchies against authoritative versioned Local Government Directory reference data.
Handles missing, unlisted, or provisional administrative codes safely without
halting cadastral registration.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Section 3.1)
    - Module 2 Phase 0: docs/module-2-phase-0/development_roadmap.md (Phase 2)
"""

import json
import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class LGDValidationResult:
    """Outcome of LGD administrative geo-hierarchy validation."""

    is_valid: bool
    status: str  # VALIDATED, PROVISIONAL_UNVALIDATED_LGD, HIERARCHY_MISMATCH, INVALID_STATE
    matched_state: Optional[str] = None
    matched_district: Optional[str] = None
    matched_taluk: Optional[str] = None
    matched_village_code: Optional[str] = None
    matched_village_name: Optional[str] = None
    district_lgd_code: Optional[str] = None
    taluk_lgd_code: Optional[str] = None
    village_lgd_code: Optional[str] = None
    warnings: List[str] = field(default_factory=list)


class LGDGeoHierarchyValidator:
    """Validates hierarchical cadastral administrative units against versioned LGD data."""

    _REFERENCE_DATA_PATH = Path(__file__).resolve().parent.parent / "data" / "lgd_reference_sample.json"

    def __init__(self, data_path: Optional[Path] = None) -> None:
        self.data_path = data_path or self._REFERENCE_DATA_PATH
        self._reference_data: Dict[str, Any] = self._load_reference_data()

    def _load_reference_data(self) -> Dict[str, Any]:
        """Load versioned LGD reference dataset with error handling."""
        if self.data_path.exists():
            try:
                with open(self.data_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception as exc:
                logger.warning("Failed to load LGD reference data from %s: %s", self.data_path, exc)
        return {"version": "0.0.0-fallback", "states": {}}

    @staticmethod
    def _normalize_name(name: Optional[str]) -> str:
        """Uppercase and collapse whitespace."""
        if not name:
            return ""
        return re.sub(r"\s+", " ", name.strip().upper())

    def validate_hierarchy(
        self,
        state_code: str,
        district_name: str,
        taluk_name: str,
        village_code: str,
        village_name: Optional[str] = None,
    ) -> LGDValidationResult:
        """Validate administrative hierarchy against LGD reference records.

        Args:
            state_code: ISO/LGD state code, e.g. 'IN-TN'.
            district_name: Revenue district name, e.g. 'Tiruvallur'.
            taluk_name: Taluk / Mandal / Tehsil name, e.g. 'Poonamallee'.
            village_code: Census / LGD village code, e.g. '629123'.
            village_name: Optional village name for cross-verification.

        Returns:
            LGDValidationResult with validation status and warnings.
        """
        norm_state = self._normalize_name(state_code)
        norm_district = self._normalize_name(district_name)
        norm_taluk = self._normalize_name(taluk_name)
        norm_vill_code = self._normalize_name(village_code)
        norm_vill_name = self._normalize_name(village_name)

        warnings: List[str] = []

        # Validate basic state code format: IN-[A-Z]{2}
        if not re.match(r"^IN-[A-Z]{2}$", norm_state):
            # Check if user provided 'TN' instead of 'IN-TN'
            if re.match(r"^[A-Z]{2}$", norm_state):
                norm_state = f"IN-{norm_state}"
                warnings.append(f"State code normalized from short format to '{norm_state}'.")
            else:
                return LGDValidationResult(
                    is_valid=False,
                    status="INVALID_STATE",
                    warnings=[f"State code '{state_code}' does not conform to ISO/LGD format 'IN-XX'."],
                )

        states_data = self._reference_data.get("states", {})
        state_entry = states_data.get(norm_state)

        # Case 1: State not in reference dataset (provisional validation)
        if not state_entry:
            warnings.append(
                f"State code '{norm_state}' is not indexed in LGD reference table v{self._reference_data.get('version', 'unknown')}. "
                "Admitting record with provisional unvalidated status."
            )
            return LGDValidationResult(
                is_valid=True,
                status="PROVISIONAL_UNVALIDATED_LGD",
                matched_state=norm_state,
                matched_district=norm_district,
                matched_taluk=norm_taluk,
                matched_village_code=norm_vill_code,
                matched_village_name=norm_vill_name,
                warnings=warnings,
            )

        # Check if district belongs to another state (detect hierarchy mismatch)
        for other_state_code, other_state_obj in states_data.items():
            if other_state_code != norm_state:
                if norm_district in other_state_obj.get("districts", {}):
                    return LGDValidationResult(
                        is_valid=False,
                        status="HIERARCHY_MISMATCH",
                        warnings=[
                            f"District '{district_name}' belongs to state '{other_state_code}', "
                            f"not '{norm_state}'."
                        ],
                    )

        districts_data = state_entry.get("districts", {})
        district_entry = districts_data.get(norm_district)

        # Case 2: District not found in state reference data
        if not district_entry:
            warnings.append(
                f"District '{district_name}' is not in reference table for state '{norm_state}'. "
                "Marked as provisional."
            )
            return LGDValidationResult(
                is_valid=True,
                status="PROVISIONAL_UNVALIDATED_LGD",
                matched_state=norm_state,
                matched_district=norm_district,
                matched_taluk=norm_taluk,
                matched_village_code=norm_vill_code,
                matched_village_name=norm_vill_name,
                warnings=warnings,
            )

        district_lgd = district_entry.get("lgd_code")
        taluks_data = district_entry.get("taluks", {})
        taluk_entry = taluks_data.get(norm_taluk)

        # Case 3: Taluk not found in district
        if not taluk_entry:
            # Check if taluk exists in another district of the same state
            for other_dist_name, other_dist_obj in districts_data.items():
                if other_dist_name != norm_district and norm_taluk in other_dist_obj.get("taluks", {}):
                    return LGDValidationResult(
                        is_valid=False,
                        status="HIERARCHY_MISMATCH",
                        warnings=[
                            f"Taluk '{taluk_name}' belongs to district '{other_dist_name}', "
                            f"not '{norm_district}' in state '{norm_state}'."
                        ],
                    )

            warnings.append(
                f"Taluk '{taluk_name}' is not indexed under district '{norm_district}'. Marked as provisional."
            )
            return LGDValidationResult(
                is_valid=True,
                status="PROVISIONAL_UNVALIDATED_LGD",
                matched_state=norm_state,
                matched_district=norm_district,
                matched_taluk=norm_taluk,
                matched_village_code=norm_vill_code,
                matched_village_name=norm_vill_name,
                district_lgd_code=district_lgd,
                warnings=warnings,
            )

        taluk_lgd = taluk_entry.get("lgd_code")
        villages_data = taluk_entry.get("villages", {})
        village_entry = villages_data.get(norm_vill_code)

        # Case 4: Village code not found in taluk
        if not village_entry:
            warnings.append(
                f"Village code '{norm_vill_code}' not present in LGD reference table for taluk '{norm_taluk}'. "
                "Registered with provisional hierarchy status."
            )
            return LGDValidationResult(
                is_valid=True,
                status="PROVISIONAL_UNVALIDATED_LGD",
                matched_state=norm_state,
                matched_district=norm_district,
                matched_taluk=norm_taluk,
                matched_village_code=norm_vill_code,
                matched_village_name=norm_vill_name,
                district_lgd_code=district_lgd,
                taluk_lgd_code=taluk_lgd,
                warnings=warnings,
            )

        # Case 5: Fully Validated Match!
        official_village_name = village_entry.get("village_name", "")
        if norm_vill_name and self._normalize_name(official_village_name) != norm_vill_name:
            warnings.append(
                f"Provided village name '{village_name}' differs from official LGD record '{official_village_name}'."
            )

        return LGDValidationResult(
            is_valid=True,
            status="VALIDATED",
            matched_state=norm_state,
            matched_district=district_entry.get("district_name", norm_district),
            matched_taluk=taluk_entry.get("taluk_name", norm_taluk),
            matched_village_code=norm_vill_code,
            matched_village_name=official_village_name or norm_vill_name,
            district_lgd_code=district_lgd,
            taluk_lgd_code=taluk_lgd,
            village_lgd_code=village_entry.get("lgd_code"),
            warnings=warnings,
        )

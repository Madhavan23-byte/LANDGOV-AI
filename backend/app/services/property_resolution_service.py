"""
LandGov AI — Property Resolution & Registration Service.

Orchestrates cadastral parcel registration, identifier normalization,
LGD geo-hierarchy validation, and multi-candidate resolution across
historical aliases and subdivisions with strict ambiguity guardrails.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Section 3.1)
    - Module 2 Phase 0: docs/module-2-phase-0/development_roadmap.md (Phase 2)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.1)
"""

import logging
import uuid
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple

from app.models.module2.property import Property
from app.repositories.property_repo import PropertyRepository
from app.services.lgd_validator import LGDGeoHierarchyValidator, LGDValidationResult
from app.services.survey_normalizer import SurveyIdentifierNormalizer

logger = logging.getLogger(__name__)


@dataclass
class CandidateMatch:
    """Evaluated property match candidate with confidence and explanation."""

    property_id: uuid.UUID
    normalized_parcel_id: str
    match_type: str  # EXACT_MATCH, ALIAS_MATCH, PARENT_PARCEL_MATCH, SIBLING_SUBDIVISION_MATCH
    confidence_score: float
    explanation: str
    property_entity: Property


@dataclass
class PropertyResolutionOutcome:
    """Comprehensive result of property resolution."""

    resolved: bool
    primary_match: Optional[CandidateMatch] = None
    candidates: List[CandidateMatch] = field(default_factory=list)
    ambiguity_detected: bool = False
    resolution_notes: str = ""
    normalized_query: Dict[str, Any] = field(default_factory=dict)


class PropertyResolutionService:
    """Coordinates property registration, normalization, and disambiguated resolution."""

    def __init__(
        self,
        repository: PropertyRepository,
        lgd_validator: Optional[LGDGeoHierarchyValidator] = None,
        survey_normalizer: Optional[SurveyIdentifierNormalizer] = None,
    ) -> None:
        self.repo = repository
        self.lgd_validator = lgd_validator or LGDGeoHierarchyValidator()
        self.survey_normalizer = survey_normalizer or SurveyIdentifierNormalizer()

    async def register_property(
        self,
        state_code: str,
        district_name: str,
        taluk_name: str,
        village_code: str,
        village_name: str,
        survey_number: str,
        subdivision_number: Optional[str] = None,
        total_extent_sq_meters: Optional[Decimal] = None,
        current_land_use: str = "AGRICULTURAL",
        parent_property_id: Optional[uuid.UUID] = None,
    ) -> Tuple[Property, bool, LGDValidationResult]:
        """Register a land parcel with LGD validation and survey normalization.

        Returns:
            Tuple of (Property, is_newly_created: bool, LGDValidationResult).

        Raises:
            ValueError: If LGD hierarchy check encounters a critical mismatch or invalid state.
        """
        # 1. Validate LGD Administrative Geo-Hierarchy
        lgd_result = self.lgd_validator.validate_hierarchy(
            state_code=state_code,
            district_name=district_name,
            taluk_name=taluk_name,
            village_code=village_code,
            village_name=village_name,
        )

        if not lgd_result.is_valid:
            error_msg = "; ".join(lgd_result.warnings) or f"LGD validation failed with status {lgd_result.status}."
            raise ValueError(f"Geographic hierarchy validation error: {error_msg}")

        # 2. Normalize Survey and Subdivision Identifiers
        survey_norm = self.survey_normalizer.normalize(
            raw_survey_number=survey_number,
            raw_subdivision_number=subdivision_number,
            state_code=state_code,
            district_name=district_name,
            taluk_name=taluk_name,
            village_code=village_code,
        )

        normalized_parcel_id = survey_norm.composite_parcel_id
        if not normalized_parcel_id:
            raise ValueError("Failed to construct composite normalized parcel ID.")

        # 3. Idempotent Lookup: Check if parcel already exists
        existing = await self.repo.get_by_normalized_id(normalized_parcel_id)
        if existing:
            logger.info("Parcel %s already registered (idempotent lookup).", normalized_parcel_id)
            return existing, False, lgd_result

        # 4. Construct and Persist New Property Entity
        new_property = Property(
            state_code=state_code.strip().upper(),
            district_name=lgd_result.matched_district or district_name.strip(),
            taluk_name=lgd_result.matched_taluk or taluk_name.strip(),
            village_code=village_code.strip(),
            village_name=lgd_result.matched_village_name or village_name.strip(),
            survey_number=survey_norm.normalized_survey_number,
            subdivision_number=survey_norm.normalized_subdivision_number,
            normalized_parcel_id=normalized_parcel_id,
            total_extent_sq_meters=total_extent_sq_meters,
            current_land_use=current_land_use.strip().upper() if current_land_use else "AGRICULTURAL",
            parent_property_id=parent_property_id,
        )

        persisted = await self.repo.create_property(new_property)
        is_new = persisted.id == new_property.id
        return persisted, is_new, lgd_result

    async def resolve_property(
        self,
        state_code: str,
        district_name: str,
        taluk_name: str,
        village_code: str,
        survey_number: str,
        subdivision_number: Optional[str] = None,
        alias_value: Optional[str] = None,
        alias_type: Optional[str] = None,
    ) -> PropertyResolutionOutcome:
        """Resolve incoming parcel references against registered properties and aliases.

        Confidence scoring matrix:
        - 1.00: EXACT_MATCH on composite normalized parcel ID.
        - 0.95: ALIAS_MATCH on registered historical / resurvey identifier.
        - 0.75: PARENT_PARCEL_MATCH on un-subdivided parent parcel.
        - 0.60: SIBLING_SUBDIVISION_MATCH on sibling subdivisions under same survey number.

        Enforces ambiguity detection to prevent silent false merges.
        """
        # Normalize search parameters
        survey_norm = self.survey_normalizer.normalize(
            raw_survey_number=survey_number,
            raw_subdivision_number=subdivision_number,
            state_code=state_code,
            district_name=district_name,
            taluk_name=taluk_name,
            village_code=village_code,
        )

        norm_query = {
            "state_code": state_code.strip().upper(),
            "district_name": district_name.strip().upper(),
            "taluk_name": taluk_name.strip().upper(),
            "village_code": village_code.strip(),
            "normalized_survey": survey_norm.normalized_survey_number,
            "normalized_subdivision": survey_norm.normalized_subdivision_number,
            "composite_parcel_id": survey_norm.composite_parcel_id,
            "alias_value": alias_value.strip().upper() if alias_value else None,
            "alias_type": alias_type.strip().upper() if alias_type else None,
        }

        candidates_map: Dict[uuid.UUID, CandidateMatch] = {}

        # --- Strategy 1: Exact Normalized Parcel ID Match (Confidence 1.0) ---
        if survey_norm.composite_parcel_id:
            exact_prop = await self.repo.get_by_normalized_id(survey_norm.composite_parcel_id)
            if exact_prop:
                candidates_map[exact_prop.id] = CandidateMatch(
                    property_id=exact_prop.id,
                    normalized_parcel_id=exact_prop.normalized_parcel_id,
                    match_type="EXACT_MATCH",
                    confidence_score=1.0,
                    explanation=(
                        f"Exact cadastral match on normalized parcel ID: {exact_prop.normalized_parcel_id}"
                    ),
                    property_entity=exact_prop,
                )

        # --- Strategy 2: Historical / Resurvey Alias Match (Confidence 0.95) ---
        lookup_alias = alias_value or survey_number
        alias_matches = await self.repo.find_by_alias(
            identifier_value=lookup_alias,
            identifier_type=alias_type,
        )
        for ap in alias_matches:
            # Check village/district alignment to avoid cross-jurisdiction collisions
            same_village = (
                ap.village_code == village_code.strip()
                and ap.district_name.upper() == district_name.strip().upper()
            )
            if same_village and ap.id not in candidates_map:
                candidates_map[ap.id] = CandidateMatch(
                    property_id=ap.id,
                    normalized_parcel_id=ap.normalized_parcel_id,
                    match_type="ALIAS_MATCH",
                    confidence_score=0.95,
                    explanation=(
                        f"Matched via historical/resurvey alias '{lookup_alias}' "
                        f"(Type: {alias_type or 'ANY'}) in village {village_code}."
                    ),
                    property_entity=ap,
                )

        # --- Strategy 3: Parent Parcel Match (Confidence 0.75) ---
        # If user searched for subdivision e.g. 142/1A, see if base un-subdivided 142 exists
        if survey_norm.normalized_subdivision_number:
            parents = await self.repo.find_by_location_and_survey(
                state_code=state_code,
                district_name=district_name,
                taluk_name=taluk_name,
                village_code=village_code,
                survey_number=survey_norm.normalized_survey_number,
                subdivision_number=None,
            )
            for p in parents:
                if p.id not in candidates_map:
                    candidates_map[p.id] = CandidateMatch(
                        property_id=p.id,
                        normalized_parcel_id=p.normalized_parcel_id,
                        match_type="PARENT_PARCEL_MATCH",
                        confidence_score=0.75,
                        explanation=(
                            f"Matched parent un-subdivided parcel for survey {survey_norm.normalized_survey_number}. "
                            "Subdivision was requested but parent parcel found."
                        ),
                        property_entity=p,
                    )

        # --- Strategy 4: Sibling Subdivisions (Confidence 0.60) ---
        # If no exact match and un-subdivided search, check if subdivisions exist
        if not candidates_map:
            siblings = await self.repo.find_by_location_and_survey(
                state_code=state_code,
                district_name=district_name,
                taluk_name=taluk_name,
                village_code=village_code,
                survey_number=survey_norm.normalized_survey_number,
            )
            for s in siblings:
                if s.id not in candidates_map:
                    candidates_map[s.id] = CandidateMatch(
                        property_id=s.id,
                        normalized_parcel_id=s.normalized_parcel_id,
                        match_type="SIBLING_SUBDIVISION_MATCH",
                        confidence_score=0.60,
                        explanation=(
                            f"Found sibling parcel under survey {survey_norm.normalized_survey_number} "
                            f"with subdivision '{s.subdivision_number}'."
                        ),
                        property_entity=s,
                    )

        # --- Collate, Sort, and Disambiguate ---
        all_candidates = sorted(
            candidates_map.values(),
            key=lambda c: c.confidence_score,
            reverse=True,
        )

        if not all_candidates:
            return PropertyResolutionOutcome(
                resolved=False,
                primary_match=None,
                candidates=[],
                ambiguity_detected=False,
                resolution_notes="No matching registered property or alias found for the given criteria.",
                normalized_query=norm_query,
            )

        # Ambiguity check: Multiple candidates with conflicting or close scores
        ambiguity_detected = False
        notes = "Successfully resolved property candidate."

        if len(all_candidates) > 1:
            top_score = all_candidates[0].confidence_score
            second_score = all_candidates[1].confidence_score

            # If top two candidates are tied or both below 0.80, flag ambiguity
            if abs(top_score - second_score) < 0.05 or top_score < 0.80:
                ambiguity_detected = True
                notes = (
                    f"Ambiguity detected: {len(all_candidates)} candidates found with competing confidence "
                    f"(Top score: {top_score:.2f}, Second: {second_score:.2f}). "
                    "Automated silent merge prevented; manual officer review required."
                )

        primary = all_candidates[0] if (not ambiguity_detected or all_candidates[0].confidence_score >= 0.95) else None

        return PropertyResolutionOutcome(
            resolved=primary is not None,
            primary_match=primary,
            candidates=all_candidates,
            ambiguity_detected=ambiguity_detected,
            resolution_notes=notes,
            normalized_query=norm_query,
        )

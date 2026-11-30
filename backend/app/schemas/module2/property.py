"""
LandGov AI — Module 2 Property Pydantic Schemas.

Defines request/response schemas for:
- Property parcel registration and normalization
- Property listing and detail inspection
- Historical / resurvey alias management
- Disambiguated candidate resolution

References:
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.1)
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Sections 4.1, 4.2)
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class PropertyCreateRequest(BaseModel):
    """Payload to register a new cadastral land parcel."""

    state_code: str = Field(..., description="ISO/LGD state code, e.g. IN-TN, IN-UP", min_length=2, max_length=10)
    district_name: str = Field(..., description="Revenue district name", min_length=1, max_length=100)
    taluk_name: str = Field(..., description="Taluk / Tehsil / Mandal name", min_length=1, max_length=100)
    village_code: str = Field(..., description="Revenue village census or LGD code", min_length=1, max_length=50)
    village_name: str = Field(..., description="Revenue village name", min_length=1, max_length=100)
    survey_number: str = Field(..., description="Cadastral survey / Khasra / Gat number", min_length=1, max_length=50)
    subdivision_number: Optional[str] = Field(None, description="Subdivision / Hissa / Poti number", max_length=50)
    total_extent_sq_meters: Optional[Decimal] = Field(None, description="Total extent in square meters", gt=0)
    current_land_use: str = Field(
        "AGRICULTURAL",
        description="AGRICULTURAL, RESIDENTIAL, COMMERCIAL, INDUSTRIAL",
        max_length=50,
    )
    parent_property_id: Optional[uuid.UUID] = Field(None, description="Parent parcel UUID for subdivisions")


class PropertyIdentifierCreateRequest(BaseModel):
    """Payload to add a historical or resurvey alias to an existing parcel."""

    identifier_type: str = Field(
        ...,
        description="OLD_SURVEY_NO, RESURVEY_NO, TOWN_SURVEY_NO, KHASRA_NO, PAIMASH_NO",
        min_length=1,
        max_length=50,
    )
    identifier_value: str = Field(..., description="Historical / alias identifier string", min_length=1, max_length=100)
    effective_from_year: Optional[int] = Field(None, description="Effective from year (e.g. 1950)", ge=1800, le=2100)
    effective_to_year: Optional[int] = Field(None, description="Effective to year (e.g. 1985)", ge=1800, le=2100)
    source_document_id: Optional[uuid.UUID] = Field(None, description="Evidentiary Module 1 document UUID")
    notes: Optional[str] = Field(None, max_length=2000, description="Contextual notes on resurvey or renumbering")


class PropertyIdentifierResponse(BaseModel):
    """Response schema for a property identifier alias."""

    id: uuid.UUID
    property_id: uuid.UUID
    identifier_type: str
    identifier_value: str
    effective_from_year: Optional[int] = None
    effective_to_year: Optional[int] = None
    source_document_id: Optional[uuid.UUID] = None
    notes: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PropertyResponse(BaseModel):
    """Full detail response schema for a registered cadastral parcel."""

    id: uuid.UUID
    normalized_parcel_id: str
    state_code: str
    district_name: str
    taluk_name: str
    village_code: str
    village_name: str
    survey_number: str
    subdivision_number: Optional[str] = None
    total_extent_sq_meters: Optional[Decimal] = None
    current_land_use: str
    parent_property_id: Optional[uuid.UUID] = None
    created_at: datetime
    updated_at: datetime
    identifiers: List[PropertyIdentifierResponse] = []

    model_config = ConfigDict(from_attributes=True)


class PropertyListResponse(BaseModel):
    """Paginated list of properties."""

    items: List[PropertyResponse]
    total: int
    skip: int
    limit: int


class PropertyResolveRequest(BaseModel):
    """Search request to resolve an incoming parcel reference against registered parcels."""

    state_code: str = Field(..., min_length=2, max_length=10)
    district_name: str = Field(..., min_length=1, max_length=100)
    taluk_name: str = Field(..., min_length=1, max_length=100)
    village_code: str = Field(..., min_length=1, max_length=50)
    survey_number: str = Field(..., min_length=1, max_length=50)
    subdivision_number: Optional[str] = Field(None, max_length=50)
    alias_value: Optional[str] = Field(None, max_length=100)
    alias_type: Optional[str] = Field(None, max_length=50)


class CandidateMatchResponse(BaseModel):
    """Candidate match item returned during resolution."""

    property_id: uuid.UUID
    normalized_parcel_id: str
    match_type: str
    confidence_score: float
    explanation: str
    property: Optional[PropertyResponse] = None


class PropertyResolveResponse(BaseModel):
    """Disambiguated resolution response."""

    resolved: bool
    primary_match: Optional[CandidateMatchResponse] = None
    candidates: List[CandidateMatchResponse] = []
    ambiguity_detected: bool = False
    resolution_notes: str
    normalized_query: Dict[str, Any] = Field(default_factory=dict)

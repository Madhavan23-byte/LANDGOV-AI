"""
LandGov AI — Module 2 Instrument Pydantic Schemas.

Request and response schemas for:
- Legal instrument ingestion (POST /api/v1/instruments/link)
- Instrument detail and listing (GET /api/v1/instruments/*)
- InstrumentParty and PropertySchedule sub-resources

Design constraints:
  - PII (PAN, Aadhaar) accepted as raw in request; masked before persistence and
    never returned raw in any response.
  - Canonical party matching status is always returned to surface human-review needs.
  - Multi-property instruments supported via additional_property_ids.
  - All share_fraction values must be > 0 and ≤ 1.0.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.2)
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Sections 4.3–4.6)
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ---------------------------------------------------------------------------
# Party Schemas
# ---------------------------------------------------------------------------


class PartyCreateRequest(BaseModel):
    """Details of a named party in the instrument."""

    party_role: str = Field(
        ...,
        description=(
            "VENDOR, VENDEE, MORTGAGOR, MORTGAGEE, DONOR, DONEE, SETTLOR, SETTLEE, "
            "RELEASOR, RELEASEE, LESSOR, LESSEE, TESTATOR, BENEFICIARY, CLAIMANT, "
            "PATTADAR, DECREE_HOLDER, JUDGMENT_DEBTOR, GPA_HOLDER"
        ),
        min_length=1,
        max_length=50,
    )
    party_order: int = Field(
        1,
        description="Ordering position of this party within the instrument (1-indexed).",
        ge=1,
    )
    full_name: str = Field(
        ...,
        description="Full name exactly as stated in the document (verbatim).",
        min_length=1,
        max_length=255,
    )
    alias_names: List[str] = Field(
        default_factory=list,
        description="Alternative spellings or prior names stated in the document.",
    )
    relation_type: Optional[str] = Field(
        None,
        description="Parentage or relation prefix: S/O (Son of), D/O, W/O, C/O.",
        max_length=20,
    )
    relative_name: Optional[str] = Field(
        None,
        description="Name of the father / husband / guardian as stated.",
        max_length=255,
    )
    address: Optional[str] = Field(None, description="Address as stated in the document.")
    id_proof_type: Optional[str] = Field(
        None,
        description="Type of identity proof: PAN, AADHAAR_MASKED, VOTER_ID, PASSPORT.",
        max_length=50,
    )
    id_proof_value: Optional[str] = Field(
        None,
        description=(
            "Raw identity proof value — will be masked before storage. "
            "PAN and Aadhaar values MUST be provided here and are NEVER stored raw."
        ),
        max_length=50,
    )
    is_minor: bool = Field(
        False,
        description="True if the party is a minor; guardian_name is then required.",
    )
    guardian_name: Optional[str] = Field(
        None,
        description="Guardian / natural parent name required when is_minor=True.",
        max_length=255,
    )
    share_fraction: Decimal = Field(
        Decimal("1.0000"),
        description="Fractional share (0 < share_fraction ≤ 1.0). E.g. 0.5000 for half-share.",
        gt=Decimal("0"),
        le=Decimal("1.0"),
    )

    @model_validator(mode="after")
    def _validate_minor_guardian(self) -> "PartyCreateRequest":
        if self.is_minor and not self.guardian_name:
            raise ValueError(
                "guardian_name is required when is_minor=True."
            )
        return self

    @field_validator("party_role")
    @classmethod
    def _validate_party_role(cls, v: str) -> str:
        return v.strip().upper()


class PartyResponse(BaseModel):
    """Response schema for an instrument party record."""

    id: uuid.UUID
    legal_instrument_id: uuid.UUID
    canonical_party_id: Optional[uuid.UUID] = None
    canonical_match_status: str
    canonical_match_basis: Optional[str] = None
    canonical_confidence_score: Optional[Decimal] = None
    party_role: str
    party_order: int
    full_name: str
    alias_names: List[str] = []
    relation_type: Optional[str] = None
    relative_name: Optional[str] = None
    address: Optional[str] = None
    id_proof_type: Optional[str] = None
    id_proof_masked: Optional[str] = None   # Masked value only — never raw
    is_minor: bool
    guardian_name: Optional[str] = None
    share_fraction: Decimal
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Schedule Schemas
# ---------------------------------------------------------------------------


class ScheduleCreateRequest(BaseModel):
    """Property schedule description from the instrument body."""

    schedule_designation: str = Field(
        "A",
        description="Schedule label: A, B, C, ITEM_1, ITEM_2, etc.",
        min_length=1,
        max_length=20,
    )
    extent_stated: Decimal = Field(
        ...,
        description="Area extent as stated in the instrument.",
        gt=Decimal("0"),
    )
    unit_of_measure: str = Field(
        ...,
        description="Unit of area: ACRES_CENTS, SQ_FT, HECTARES_ARES, GUNTHAS, BIGHAS, SQ_METERS.",
        min_length=1,
        max_length=50,
    )
    extent_sq_meters: Optional[Decimal] = Field(
        None,
        description=(
            "Pre-computed area in sq metres. If not provided, the service will convert "
            "extent_stated from unit_of_measure automatically."
        ),
        gt=Decimal("0"),
    )
    north_boundary: str = Field(..., description="Northern boundary description.", min_length=1)
    south_boundary: str = Field(..., description="Southern boundary description.", min_length=1)
    east_boundary: str = Field(..., description="Eastern boundary description.", min_length=1)
    west_boundary: str = Field(..., description="Western boundary description.", min_length=1)
    linear_measurements: Dict[str, Any] = Field(
        default_factory=dict,
        description="Supplementary linear measurements (key-value pairs).",
    )

    @field_validator("unit_of_measure")
    @classmethod
    def _validate_unit(cls, v: str) -> str:
        return v.strip().upper()


class ScheduleResponse(BaseModel):
    """Response schema for a property schedule."""

    id: uuid.UUID
    legal_instrument_id: uuid.UUID
    property_id: Optional[uuid.UUID] = None
    schedule_designation: str
    extent_stated: Decimal
    unit_of_measure: str
    extent_sq_meters: Decimal
    north_boundary: str
    south_boundary: str
    east_boundary: str
    west_boundary: str
    linear_measurements: Dict[str, Any] = {}
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Instrument Schemas
# ---------------------------------------------------------------------------


class InstrumentLinkRequest(BaseModel):
    """
    Payload to link a Module 1 verified document as a legal instrument.

    The request creates LegalInstrument, InstrumentParty, PropertySchedule and
    a candidate RecordedTransaction. No legal title is certified.
    """

    property_id: uuid.UUID = Field(
        ...,
        description="Primary property UUID (must exist in properties table).",
    )
    document_id: uuid.UUID = Field(
        ...,
        description="Module 1 document UUID (must exist in documents table).",
    )
    instrument_type: str = Field(
        ...,
        description=(
            "SALE_DEED, GIFT_DEED, PARTITION_DEED, SETTLEMENT_DEED, RELEASE_DEED, "
            "MORTGAGE_DEED, RECONVEYANCE_DEED, LEASE_DEED, WILL, COURT_DECREE, "
            "PATTA_PASSBOOK, ENCUMBRANCE_CERTIFICATE, POWER_OF_ATTORNEY, AGREEMENT_TO_SELL"
        ),
        min_length=1,
        max_length=50,
    )
    registration_status: str = Field(
        "REGISTERED",
        description="REGISTERED, UNREGISTERED_CONTRACT, STATUTORY_EXEMPT_SEC17_2.",
        max_length=40,
    )
    document_number: str = Field(
        ...,
        description="Registration document number as stated in the instrument.",
        min_length=1,
        max_length=100,
    )
    book_number: str = Field(
        "1",
        description="Registration book number.",
        max_length=20,
    )
    sro_name: str = Field(
        ...,
        description="Sub-Registrar Office name where the instrument was registered.",
        min_length=1,
        max_length=100,
    )
    sro_code: Optional[str] = Field(
        None,
        description="SRO reference code if known.",
        max_length=50,
    )
    execution_date: date = Field(
        ...,
        description="Date of execution (signing) of the instrument.",
    )
    registration_date: Optional[date] = Field(
        None,
        description="Date of registration (must be ≥ execution_date).",
    )
    consideration_amount: Optional[Decimal] = Field(
        None,
        description="Stated consideration / sale price in INR.",
        ge=Decimal("0"),
    )
    market_value: Optional[Decimal] = Field(
        None,
        description="Guideline / circle rate market value in INR.",
        ge=Decimal("0"),
    )
    stamp_duty_paid: Optional[Decimal] = Field(
        None,
        description="Stamp duty paid in INR.",
        ge=Decimal("0"),
    )
    recitals_summary: Optional[str] = Field(
        None,
        max_length=50000,
        description=(
            "Verbatim or summarised recital text from the instrument body, used to "
            "extract prior title references. Preserved as-is."
        ),
    )
    parties: List[PartyCreateRequest] = Field(
        ...,
        description="Executing and receiving parties (at least one required).",
        min_length=1,
        max_length=200,
    )
    schedule: Optional[ScheduleCreateRequest] = Field(
        None,
        description="Primary property schedule (physical description and boundaries).",
    )
    additional_property_ids: List[uuid.UUID] = Field(
        default_factory=list,
        max_length=200,
        description=(
            "Additional property UUIDs for multi-parcel instruments (e.g. a mortgage "
            "covering three survey numbers). These are linked via the junction table."
        ),
    )

    @model_validator(mode="after")
    def _validate_dates(self) -> "InstrumentLinkRequest":
        if (
            self.registration_date is not None
            and self.registration_date < self.execution_date
        ):
            raise ValueError(
                "registration_date must be on or after execution_date."
            )
        return self

    @field_validator("instrument_type")
    @classmethod
    def _normalise_type(cls, v: str) -> str:
        return v.strip().upper()

    @field_validator("registration_status")
    @classmethod
    def _normalise_status(cls, v: str) -> str:
        return v.strip().upper()


class InstrumentResponse(BaseModel):
    """Full detail response for a legal instrument."""

    id: uuid.UUID
    property_id: Optional[uuid.UUID] = None
    document_id: uuid.UUID
    instrument_type: str
    registration_status: str
    document_number: str
    book_number: str
    sro_name: str
    sro_code: Optional[str] = None
    execution_date: date
    registration_date: Optional[date] = None
    consideration_amount: Optional[Decimal] = None
    market_value: Optional[Decimal] = None
    stamp_duty_paid: Optional[Decimal] = None
    recitals_summary: Optional[str] = None
    is_verified: bool
    created_at: datetime
    updated_at: datetime
    parties: List[PartyResponse] = []
    schedules: List[ScheduleResponse] = []

    model_config = ConfigDict(from_attributes=True)


class InstrumentListResponse(BaseModel):
    """Paginated list of legal instruments for a property."""

    items: List[InstrumentResponse]
    total: int
    skip: int
    limit: int


class RecitalReferenceSchema(BaseModel):
    """Serialisable form of a parsed recital prior-title reference."""

    prior_doc_number: str
    prior_doc_type: Optional[str] = None
    prior_sro: Optional[str] = None
    prior_year: Optional[str] = None
    prior_date: Optional[str] = None
    raw_clause: str
    confidence: float


class InstrumentIngestionResponse(BaseModel):
    """
    Response after ingesting a legal instrument.

    Reports the created (or existing) instrument, the synthesised transaction
    candidate, parsed recital references and any warnings.
    """

    instrument: InstrumentResponse
    synthesized_transaction_id: Optional[uuid.UUID] = Field(
        None,
        description=(
            "UUID of the candidate RecordedTransaction created from this instrument. "
            "None if no transaction was synthesised (e.g. ENCUMBRANCE_CERTIFICATE)."
        ),
    )
    recital_references: List[RecitalReferenceSchema] = Field(
        default_factory=list,
        description="Prior title document references extracted from recitals_summary.",
    )
    warnings: List[str] = Field(
        default_factory=list,
        description="Non-fatal warnings generated during ingestion (e.g. ambiguous party role).",
    )
    is_new: bool = Field(
        ...,
        description=(
            "True if the instrument was newly created; False if the unique key "
            "(document_number, sro_name, execution_date) already existed."
        ),
    )

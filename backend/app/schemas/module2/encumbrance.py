"""
LandGov AI — Module 2 Encumbrance and Liability Pydantic Schemas.

Request and response schemas for:
- Ingesting and linking Encumbrance Certificates (Form 15 & Form 16)
- Correlating active charges with discharge/reconveyance transactions
- Tracking parcel-specific releases on multi-property mortgages
- Financial liability calculation and explainable discrepancy findings
- Reviewer adjudication with audit justification

References:
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.4)
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.8, 4.13)
"""

import uuid
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ECEntryIngestRequest(BaseModel):
    """A single transaction row reported in an Encumbrance Certificate (Form 15)."""

    entry_date: date = Field(..., description="Date of entry or registered execution as reported in EC")
    charge_nature: str = Field(
        ...,
        description=(
            "Nature of charge: MORTGAGE_SIMPLE, MODTD, LEASEHOLD_BURDEN, "
            "LIS_PENDENS, COURT_ATTACHMENT, STATUTORY_CHARGE, or OTHER"
        ),
    )
    claimant_name: str = Field(..., description="Mortgagee, lender bank, or decree holder name")
    encumbered_amount: Optional[float] = Field(None, ge=0.0, description="Principal loan or debt amount secured")
    originating_doc_ref: Optional[str] = Field(
        None, description="Document number or SRO reference cited in EC (e.g. Doc No 890/2010)"
    )
    additional_property_ids: List[uuid.UUID] = Field(
        default_factory=list,
        description="Additional property parcel UUIDs encumbered under the same mortgage",
    )
    allocated_amount: Optional[float] = Field(
        None, ge=0.0, description="Parcel-specific debt allocation if specified in deed"
    )

    @field_validator("charge_nature")
    @classmethod
    def validate_charge_nature(cls, v: str) -> str:
        allowed = {
            "MORTGAGE_SIMPLE",
            "MODTD",
            "LEASEHOLD_BURDEN",
            "LIS_PENDENS",
            "COURT_ATTACHMENT",
            "STATUTORY_CHARGE",
            "MORTGAGE_EQUITABLE",
            "MORTGAGE_USUFRUCTUARY",
            "MORTGAGE_CONDITIONAL_SALE",
            "CHARGE_OTHER",
        }
        val = v.strip().upper()
        if val not in allowed and not val.startswith("MORTGAGE_"):
            return "STATUTORY_CHARGE"
        return val


class ECLinkRequest(BaseModel):
    """Payload to ingest an Encumbrance Certificate and link entries to property."""

    property_id: uuid.UUID = Field(..., description="Target property parcel UUID")
    ec_source_document_id: uuid.UUID = Field(
        ..., description="Module 1 Document UUID containing the certified EC scan"
    )
    ec_type: str = Field(
        default="FORM_15",
        description="Encumbrance certificate format: FORM_15 (Statement of Encumbrances) or FORM_16 (Nil EC)",
    )
    search_period_start: date = Field(..., description="Start date of SRO search period")
    search_period_end: date = Field(..., description="End date of SRO search period")
    sro_name: Optional[str] = Field(None, max_length=150, description="Jurisdictional Sub-Registrar Office name")
    entries: List[ECEntryIngestRequest] = Field(
        default_factory=list,
        max_length=500,
        description="List of encumbrance entries extracted from Form 15 (must be empty for Form 16)",
    )

    @field_validator("ec_type")
    @classmethod
    def validate_ec_type(cls, v: str) -> str:
        val = v.strip().upper()
        if val not in ("FORM_15", "FORM_16"):
            raise ValueError("ec_type must be either 'FORM_15' or 'FORM_16'")
        return val


class CorrelateDischargeRequest(BaseModel):
    """Payload to correlate an active mortgage charge with a discharge instrument."""

    discharge_transaction_id: uuid.UUID = Field(
        ..., description="RecordedTransaction UUID representing registered discharge/reconveyance"
    )
    discharge_date: Optional[date] = Field(
        None, description="Effective discharge date (defaults to transaction date)"
    )
    released_amount: Optional[float] = Field(
        None, ge=0.0, description="Amount of debt released (for partial financial redemption)"
    )
    release_property_id: Optional[uuid.UUID] = Field(
        None,
        description="Property UUID released (for partial parcel release on multi-property mortgage)",
    )
    is_full_discharge: bool = Field(
        default=True,
        description="Whether this transaction extinguishes the entire debt across all parcels",
    )
    notes: Optional[str] = Field(
        None, max_length=2000, description="Reviewer notes or document registration citation"
    )


class EncumbranceAdjudicateRequest(BaseModel):
    """Adjudication request by an authorized officer."""

    decision: str = Field(
        ...,
        description="Target status: ACTIVE, DISCHARGED, PARTIALLY_DISCHARGED, DISPUTED, UNMATCHED, WAIVED, AMBIGUOUS",
    )
    reviewer_notes: str = Field(..., min_length=5, max_length=2000, description="Mandatory audit justification")
    remaining_amount_override: Optional[float] = Field(
        None, ge=0.0, description="Verified remaining balance override based on bank statement"
    )

    @field_validator("decision")
    @classmethod
    def validate_decision(cls, v: str) -> str:
        val = v.strip().upper()
        allowed = {"ACTIVE", "DISCHARGED", "PARTIALLY_DISCHARGED", "DISPUTED", "UNMATCHED", "WAIVED", "AMBIGUOUS"}
        if val not in allowed:
            raise ValueError(f"Decision must be one of {allowed}")
        return val

    @field_validator("reviewer_notes")
    @classmethod
    def validate_reviewer_notes(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Reviewer notes cannot be blank or whitespace.")
        return v.strip()


class EncumbrancePropertyResponse(BaseModel):
    """Parcel allocation status for multi-property mortgage."""

    id: uuid.UUID
    property_id: uuid.UUID
    parcel_charge_status: str
    allocated_amount: Optional[float] = None
    release_transaction_id: Optional[uuid.UUID] = None
    release_date: Optional[date] = None

    model_config = ConfigDict(from_attributes=True)


class EncumbranceRecordResponse(BaseModel):
    """Domain response for an EncumbranceRecord entity."""

    id: uuid.UUID
    property_id: Optional[uuid.UUID] = None
    ec_source_document_id: uuid.UUID
    ec_type: str
    search_period_start: date
    search_period_end: date
    originating_transaction_id: Optional[uuid.UUID] = None
    charge_nature: str
    charge_status: str
    claimant_name: str
    encumbered_amount: Optional[float] = None
    released_amount: Optional[float] = None
    remaining_amount: Optional[float] = None
    discharge_transaction_id: Optional[uuid.UUID] = None
    discharge_date: Optional[date] = None
    notes: Optional[str] = None
    created_at: datetime
    encumbrance_properties: List[EncumbrancePropertyResponse] = Field(default_factory=list)

    model_config = ConfigDict(from_attributes=True)


class EncumbranceDiscrepancyFinding(BaseModel):
    """Explainable discrepancy or reconciliation finding."""

    category: str = Field(
        ...,
        description=(
            "REGISTERED_MORTGAGE_MISSING_FROM_EC, UNMATCHED_EC_MORTGAGE, MISSING_DISCHARGE_RELEASE, "
            "CHRONOLOGICAL_DISCHARGE_CONFLICT, DUPLICATE_EC_ENTRY, AMOUNT_INCONSISTENCY, "
            "CRITICAL_NIL_EC_CONTRADICTION, MORTGAGE_OUTSIDE_EC_SEARCH_PERIOD"
        ),
    )
    severity: str = Field(..., description="CRITICAL, HIGH, MEDIUM, LOW, INFO")
    title: str
    description: str
    evidence_context: Dict[str, Any] = Field(default_factory=dict)
    recommendation: str


class FinancialLiabilitySummary(BaseModel):
    """Structured liability assessment separating recorded debt from unverified balances."""

    total_encumbered_principal: float = 0.0
    total_released_principal: float = 0.0
    estimated_remaining_principal: float = 0.0
    balance_status: str = Field(
        default="BALANCE_UNVERIFIED",
        description="BALANCE_UNVERIFIED or BALANCE_VERIFIED based on bank confirmation",
    )
    balance_determination_notes: str = Field(
        default=(
            "Registered instruments record only the original principal sum secured. "
            "Intermediate loan repayments, default penalties, and compounding interest "
            "are not recorded with the Sub-Registrar. Outstanding liability is reported as "
            "BALANCE_UNVERIFIED in the absence of a certified bank ledger statement."
        )
    )
    statutory_disclaimer: str = Field(
        default=(
            "This encumbrance summary is derived strictly from examined SRO deed and EC records. "
            "It does not constitute financial or legal certification of loan closure or clear title."
        )
    )


class PropertyEncumbranceAnalysisResponse(BaseModel):
    """Complete encumbrance matching and liability analysis for a property parcel."""

    property_id: uuid.UUID
    search_period_start: Optional[date] = None
    search_period_end: Optional[date] = None
    active_charges_count: int = 0
    discharged_charges_count: int = 0
    unmatched_charges_count: int = 0
    disputed_charges_count: int = 0
    charges: List[EncumbranceRecordResponse] = Field(default_factory=list)
    discrepancies: List[EncumbranceDiscrepancyFinding] = Field(default_factory=list)
    financial_liability_summary: FinancialLiabilitySummary
    disclaimer: str = Field(
        default=(
            "IMPORTANT NOTICE: Encumbrance Certificates reflect only registered transactions entered in "
            "SRO Index II records. Oral mortgages, equitable mortgages by deposit of title deeds without "
            "registration (where exempt), pending court litigation outside Section 52 TP Act registration, "
            "statutory tax liens, and agrarian dues may not appear on an EC. Physical inspection and bank "
            "inquiries are mandatory."
        )
    )


class ECLinkResponse(BaseModel):
    """Response after ingesting and linking an Encumbrance Certificate."""

    property_id: uuid.UUID
    ec_source_document_id: uuid.UUID
    ec_type: str
    records_created: int
    auto_correlated_discharges: int
    unmatched_entries_count: int
    discrepancies_detected: int
    charges: List[EncumbranceRecordResponse] = Field(default_factory=list)
    discrepancies: List[EncumbranceDiscrepancyFinding] = Field(default_factory=list)
    message: str


class CorrelateDischargeResponse(BaseModel):
    """Response after correlating an active charge with a discharge instrument."""

    charge: EncumbranceRecordResponse
    message: str

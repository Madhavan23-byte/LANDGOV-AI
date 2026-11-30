"""
LandGov AI — Module 2 Multi-Record Reconciliation Pydantic Schemas.

Request and response schemas for:
- Triggering multi-record cross-verification between deeds, revenue registers, and surveys
- Categorizing discrepancy findings by severity and legal implication
- Reviewer adjudication, explanations, and waiver audit trails
- Evidence coverage and scope limitations reporting

References:
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.5)
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.14)
"""

import uuid
from datetime import date, datetime
from typing import List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class ReconciliationRecordResponse(BaseModel):
    """Domain response for an individual ReconciliationRecord discrepancy."""

    id: uuid.UUID
    property_id: uuid.UUID
    reconciliation_type: str
    discrepancy_category: str
    severity: str
    status: str
    legal_instrument_id: Optional[uuid.UUID] = None
    revenue_document_id: Optional[uuid.UUID] = None
    registered_value: Optional[str] = None
    revenue_value: Optional[str] = None
    variance_percentage: Optional[float] = None
    legal_implication: str
    explanation: Optional[str] = None
    resolved_by_user_id: Optional[uuid.UUID] = None
    resolved_at: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ReconciliationCrossVerifyRequest(BaseModel):
    """Payload to trigger multi-record cross-verification for a property parcel."""

    extent_variance_threshold: float = Field(
        default=5.0,
        ge=0.0,
        le=50.0,
        description="Configurable institutional heuristic threshold percentage above which extent variance flags an investigation finding (default 5.0%)",
    )
    extent_high_threshold: float = Field(
        default=10.0,
        ge=0.0,
        le=50.0,
        description="Configurable institutional heuristic threshold percentage for HIGH severity extent variance (default 10.0%)",
    )
    extent_critical_threshold: float = Field(
        default=20.0,
        ge=0.0,
        le=50.0,
        description="Configurable institutional heuristic threshold percentage for CRITICAL severity extent variance (default 20.0%)",
    )
    search_window_years: int = Field(
        default=30,
        ge=1,
        le=100,
        description="Title search examination window in years under institutional search practice (default 30)",
    )
    check_patta_mutation: bool = Field(
        default=True,
        description="Cross-verify latest registered deed ownership against revenue Patta/Khatauni",
    )
    check_extent: bool = Field(
        default=True,
        description="Cross-verify deed schedule extents against cadastral survey and revenue extents",
    )
    check_boundaries: bool = Field(
        default=True,
        description="Detect boundary drift across successive conveyancing schedules",
    )
    check_identifiers: bool = Field(
        default=True,
        description="Reconcile survey and subdivision numbers against cadastral alias records",
    )
    check_encumbrances: bool = Field(
        default=True,
        description="Reconcile active encumbrances against subsequent transfers",
    )


class ReconciliationDiscrepancySummary(BaseModel):
    """Summary counts of discrepancies by severity, resolution status, and nature."""

    total: int = 0
    critical: int = 0
    high: int = 0
    medium: int = 0
    low: int = 0
    unresolved: int = 0
    resolved: int = 0
    waived: int = 0
    missing_evidence_count: int = 0
    contradictory_discrepancy_count: int = 0


class EvidenceCoverageSummary(BaseModel):
    """Analysis of examined versus missing documentary evidence."""

    total_instruments_examined: int = 0
    total_revenue_documents_examined: int = 0
    total_encumbrance_records_examined: int = 0
    search_window_years: int = 30
    search_window_basis: str = "CONFIGURABLE_INSTITUTIONAL_SEARCH_PRACTICE"
    search_start_date: Optional[date] = None
    search_end_date: Optional[date] = None
    missing_document_types: List[str] = Field(default_factory=list)
    coverage_notes: str


class PropertyReconciliationResponse(BaseModel):
    """Comprehensive cross-verification analysis response for a property parcel."""

    property_id: uuid.UUID
    total_discrepancies: int
    unresolved_count: int
    resolved_count: int
    waived_count: int
    discrepancies: List[ReconciliationRecordResponse]
    discrepancy_summary: ReconciliationDiscrepancySummary
    coverage_summary: EvidenceCoverageSummary
    statutory_disclaimers: str


class ReconciliationResolveRequest(BaseModel):
    """Payload to adjudicate, explain, or waive a discrepancy finding."""

    status: str = Field(
        ...,
        description="Target status: RESOLVED, EXPLAINED, or WAIVED",
    )
    explanation: str = Field(
        ...,
        min_length=5,
        max_length=2000,
        description="Mandatory written audit justification by the reviewing officer",
    )

    @field_validator("status")
    @classmethod
    def validate_status(cls, v: str) -> str:
        clean = v.strip().upper()
        allowed = {"RESOLVED", "EXPLAINED", "WAIVED"}
        if clean not in allowed:
            raise ValueError(f"Status must be one of {allowed}")
        return clean

    @field_validator("explanation")
    @classmethod
    def validate_explanation(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Explanation cannot be blank or whitespace.")
        return v.strip()


class ReconciliationResolveResponse(BaseModel):
    """Response returned upon adjudicating or waiving a discrepancy."""

    record: ReconciliationRecordResponse
    message: str

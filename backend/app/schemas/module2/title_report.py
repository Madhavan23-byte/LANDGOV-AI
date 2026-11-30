"""
LandGov AI — Module 2 TitleExaminationReport Pydantic Schemas.

Defines request, response, and presentation models for evidence-based title examination
reports, rule-based defect evaluations, and supervisory approval workflows.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/system_architecture.md (Section 3.6)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.6)
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.15)
"""

import uuid
from datetime import date, datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class TitleReportGenerateRequest(BaseModel):
    """Payload to trigger evidence-based title examination report generation."""

    property_id: uuid.UUID = Field(
        ...,
        description="Cadastral land parcel UUID to examine",
    )
    search_period_years: int = Field(
        default=30,
        ge=1,
        le=100,
        description="Title search examination window in years under institutional search practice (default: 30)",
    )
    include_disputed: bool = Field(
        default=True,
        description="Whether to include alternative/disputed lineage branches in evaluation",
    )
    extent_variance_threshold: float = Field(
        default=5.0,
        ge=0.0,
        le=50.0,
        description="Configurable institutional heuristic threshold percentage for extent variance",
    )


class TitleReportApproveRequest(BaseModel):
    """Payload for supervisory review and sign-off on a Title Examination Report."""

    notes: str = Field(
        ...,
        min_length=5,
        max_length=2000,
        description="Supervisory legal review notes and sign-off rationale",
    )


class RedFlagItem(BaseModel):
    """Specific title defect, discrepancy, or risk finding."""

    severity: str = Field(..., description="Defect severity: CRITICAL, HIGH, MEDIUM, LOW")
    code: str = Field(..., description="Standardized defect rule code")
    description: str = Field(..., description="Descriptive summary of detected defect")
    legal_implication: Optional[str] = None
    source_reference: Optional[str] = None


class PresumptiveOwnerItem(BaseModel):
    """Candidate/presumptive ownership interest derived from examined records."""

    name: str = Field(..., description="Name of candidate interest holder")
    share: float = Field(default=1.0, ge=0.0, le=1.0, description="Stated or inferred ownership share")
    root_deed: Optional[str] = Field(None, description="Root instrument of acquisition")
    acquisition_date: Optional[str] = Field(None, description="Date of acquisition transaction")
    is_disputed: bool = Field(default=False, description="Whether this interest is subject to rival claims or disputes")
    statutory_disclaimer: str = Field(
        default=(
            "Candidate interest derived solely from examined records; "
            "does not constitute a legal certification or judicial guarantee of title."
        ),
        description="Notice that candidate interest is an analytical finding, not certification",
    )


class ExaminedRecordsCoverage(BaseModel):
    """Coverage metadata detailing examined records, date spans, and missing gaps."""

    total_documents_examined: int = Field(default=0, ge=0)
    date_range: str = Field(default="N/A", description="Calendar date span of examined records")
    examined_record_types: List[str] = Field(default_factory=list)
    unexamined_gaps: List[str] = Field(default_factory=list)
    missing_document_types: List[str] = Field(default_factory=list)
    search_window_basis: str = Field(
        default="CONFIGURABLE_INSTITUTIONAL_SEARCH_PRACTICE",
        description="Methodological basis for search period duration",
    )
    total_instruments_count: int = 0
    total_revenue_documents_count: int = 0
    total_encumbrance_records_count: int = 0


class TitleExaminationReportResponse(BaseModel):
    """Structured Title Examination Report entity response."""

    id: uuid.UUID
    property_id: uuid.UUID
    report_reference_no: str = Field(..., description="Unique audit reference: TSR-YYYY-MM-XXXXX")
    search_period_years: int
    search_start_date: date
    search_end_date: date
    analytical_classification: str = Field(
        ...,
        description="Mandatory evidence-based analytical classification (never conclusive guarantee)",
    )
    title_integrity_index: int = Field(
        ...,
        ge=0,
        le=100,
        description="Heuristic index from 0 (critical defects) to 100 (no material issues in examined records)",
    )
    score_methodology_notice: str = Field(
        default=(
            "The Title Integrity Index is an institutional rule-based analytical heuristic (scale 0-100) "
            "intended solely for internal documentary triage. It does NOT represent a legal probability "
            "of defect, an actuarial/statistical risk measure, or a judicial certificate of title."
        ),
        description="Explicit heuristic classification of the Title Integrity Index",
    )
    examined_records_coverage: Dict[str, Any] = Field(
        ...,
        description="Metadata on counts, dates, record categories, and missing document types",
    )
    examination_limitations: str = Field(
        ...,
        description="Explicit scope boundaries, unexamined areas, and physical inspection caveats",
    )
    red_flags: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="List of specific documentary defects, discrepancies, and encumbrance burdens",
    )
    current_presumptive_owners: List[Dict[str, Any]] = Field(
        default_factory=list,
        description="Candidate current titleholders derived from lineage analysis",
    )
    active_encumbrances_summary: Dict[str, Any] = Field(
        default_factory=dict,
        description="Summary of active mortgages, partial releases, and outstanding secured amounts",
    )
    reconciliation_summary: Dict[str, Any] = Field(
        default_factory=dict,
        description="Summary of deed vs. revenue register discrepancies and area variances",
    )
    statutory_disclaimers: str = Field(
        ...,
        description="Mandatory statutory limitations and non-guarantee legal notices",
    )
    prepared_by_user_id: uuid.UUID
    approved_by_user_id: Optional[uuid.UUID] = None
    approved_at: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TitleReportListResponse(BaseModel):
    """Paginated collection of Title Examination Reports for a property parcel."""

    items: List[TitleExaminationReportResponse] = Field(default_factory=list)
    total: int = 0


class TitleReportExportResponse(BaseModel):
    """Export container for structured text, markdown, or summary report presentation."""

    report_reference_no: str
    property_id: uuid.UUID
    export_format: str  # "MARKDOWN", "TEXT", "JSON"
    content: str
    generated_at: datetime

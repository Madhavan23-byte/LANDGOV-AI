"""
LandGov AI — Human Verification and Review Schemas.

Pydantic v2 schemas for:
- Field-level review decisions (APPROVE, CORRECT, REJECT, FLAGGED, UNREADABLE)
- Document review submissions and formal sign-offs (Phase 0 Section 4.2)
- Inline field verification patches (Phase 0 Section 4.3)
- Document review queue and status tracking
- Authoritative verified field representations
- Review history and immutable version snapshots

References:
    - Phase 0: docs/phase-0/api_specification.md (Sections 4.1, 4.2, 4.3)
    - Phase 0: docs/phase-0/database_design.md (Sections 3.9, 3.10, 3.11)
    - Phase 0: docs/phase-0/requirements_specification.md (FR-012, FR-013, NFR-003)
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
import uuid

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Enums
# ---------------------------------------------------------------------------


class FieldReviewDecision(str, Enum):
    """Supported field-level human review actions."""

    APPROVE = "APPROVE"
    CORRECT = "CORRECT"
    REJECT = "REJECT"
    FLAG_FOR_CLARIFICATION = "FLAG_FOR_CLARIFICATION"
    MARK_AS_UNREADABLE = "MARK_AS_UNREADABLE"


class DocumentReviewDecision(str, Enum):
    """Supported document-level verification outcomes."""

    ACCEPTED = "ACCEPTED"
    MODIFIED_AND_ACCEPTED = "MODIFIED_AND_ACCEPTED"
    REJECTED = "REJECTED"
    REJECTED_UNREADABLE = "REJECTED_UNREADABLE"
    PARTIALLY_REVIEWED = "PARTIALLY_REVIEWED"
    NEEDS_CLARIFICATION = "NEEDS_CLARIFICATION"


class FieldReviewStatus(str, Enum):
    """Lifecycle status of an individual extracted field."""

    PENDING = "PENDING"
    APPROVED = "APPROVED"
    CORRECTED = "CORRECTED"
    REJECTED = "REJECTED"
    FLAGGED = "FLAGGED"
    UNREADABLE = "UNREADABLE"


# ---------------------------------------------------------------------------
# Supporting Nested Models
# ---------------------------------------------------------------------------


class ReviewerInfo(BaseModel):
    """Reviewer user identity attribution."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    full_name: str
    role: str
    department: Optional[str] = None


class AlternativeCandidateSchema(BaseModel):
    """Conflicting or alternate extraction candidate preserved for reviewer comparison."""

    raw_value: str = Field(..., description="Alternate candidate extracted string")
    normalized_value: Optional[Any] = Field(
        None, description="Normalized representation"
    )
    confidence_score: float = Field(
        ..., ge=0.0, le=100.0, description="Confidence score"
    )
    bounding_box: List[int] = Field(
        default_factory=lambda: [0, 0, 0, 0], description="[x, y, w, h]"
    )
    extraction_method: Optional[str] = Field(
        None, description="Pattern/rule that extracted candidate"
    )
    evidence_text: Optional[str] = Field(None, description="Contextual snippet")


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------


class FieldCorrectionItem(BaseModel):
    """Single field decision item inside a batch document review submission."""

    extracted_field_id: uuid.UUID = Field(..., description="Target ExtractedField UUID")
    decision: Optional[str] = Field(
        "CORRECT",
        description="Field decision: APPROVE, CORRECT, REJECT, FLAG_FOR_CLARIFICATION, MARK_AS_UNREADABLE",
    )
    corrected_value: Optional[str] = Field(
        None,
        description="Mandatory corrected value if decision is CORRECT or MODIFIED",
    )
    reason: Optional[str] = Field(
        None,
        description="Justification / remarks for correction or rejection",
    )


class SingleFieldReviewRequest(BaseModel):
    """Request payload for reviewing an individual field."""

    decision: str = Field(
        ...,
        description="Decision: APPROVE, CORRECT, REJECT, FLAG_FOR_CLARIFICATION, MARK_AS_UNREADABLE",
    )
    corrected_value: Optional[str] = Field(
        None,
        description="Human-supplied replacement value (required for CORRECT)",
    )
    reason: Optional[str] = Field(
        None,
        description="Reviewer explanation or justification",
    )


class FieldVerificationPatchRequest(BaseModel):
    """Fine-grained inline correction matching Phase 0 Section 4.3."""

    verified_value: str = Field(
        ...,
        description="Corrected or confirmed authoritative land record value",
    )
    reason: Optional[str] = Field(
        None,
        description="Contextual reason for the verification or correction",
    )
    decision: Optional[str] = Field(
        None,
        description="Optional explicit decision (defaults to CORRECT if value modified)",
    )


class DocumentReviewRequest(BaseModel):
    """Batch document sign-off and review submission matching Phase 0 Section 4.2."""

    decision: str = Field(
        ...,
        description="Overall document sign-off decision (e.g. ACCEPTED, MODIFIED_AND_ACCEPTED, REJECTED)",
    )
    remarks: Optional[str] = Field(
        None,
        description="Reviewer overall sign-off commentary and observations",
    )
    field_corrections: Optional[List[FieldCorrectionItem]] = Field(
        None,
        description="List of field corrections/approvals (Phase 0 Sec 4.2 schema)",
    )
    field_reviews: Optional[List[FieldCorrectionItem]] = Field(
        None,
        description="Alias for field_corrections supporting explicit field reviews",
    )
    expected_version: Optional[int] = Field(
        None,
        description="Optimistic concurrency control: expected document version prior to review",
    )


# ---------------------------------------------------------------------------
# Response Schemas
# ---------------------------------------------------------------------------


class DocumentReviewResponse(BaseModel):
    """Response returned upon formal review submission matching Phase 0 Section 4.2."""

    model_config = ConfigDict(from_attributes=True)

    review_id: uuid.UUID = Field(..., description="ReviewRecord unique UUID")
    document_id: uuid.UUID = Field(..., description="Target document UUID")
    reviewer_user_id: uuid.UUID = Field(..., description="Reviewing official UUID")
    decision: str = Field(..., description="Formal sign-off decision")
    reviewed_at: datetime = Field(..., description="Timestamp of review submission")
    reviewer_remarks: Optional[str] = Field(None, description="Recorded remarks")
    document_status: str = Field(
        ..., description="Resulting document processing_status"
    )
    verified_fields_count: int = Field(
        0, description="Total verified fields resulting from this review"
    )


class VerifiedFieldResponse(BaseModel):
    """Authoritative land record field confirmed or corrected by human reviewer."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID = Field(..., description="VerifiedField unique UUID")
    document_id: uuid.UUID = Field(..., description="Parent document UUID")
    extracted_field_id: Optional[uuid.UUID] = Field(
        None, description="Original source ExtractedField UUID (if machine extracted)"
    )
    review_record_id: uuid.UUID = Field(..., description="Associated ReviewRecord UUID")
    field_key: str = Field(
        ..., description="Domain field key (e.g. SURVEY_NUMBER, PATTADAR_NAME)"
    )
    verified_value: str = Field(..., description="Authoritative verified text")
    previous_value: Optional[str] = Field(
        None, description="Original machine extraction or previous value"
    )
    is_altered_by_human: bool = Field(
        False, description="True if value was corrected/altered by human"
    )
    verified_at: datetime = Field(..., description="Timestamp of human verification")


class VerifiedFieldsListResponse(BaseModel):
    """Collection of authoritative verified fields for downstream consumption."""

    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID
    total_verified_fields: int
    verified_fields: List[VerifiedFieldResponse]


class FieldReviewDetail(BaseModel):
    """Complete field representation for reviewer UI / queue inspection."""

    model_config = ConfigDict(from_attributes=True)

    extracted_field_id: uuid.UUID
    field_key: str
    page_number: int
    page_id: uuid.UUID
    raw_value: str
    normalized_value: Optional[Any] = None
    confidence_score: float
    bounding_box: List[int]
    evidence_text: Optional[str] = None
    extraction_method: str
    extractor_version: str
    alternative_candidates: List[AlternativeCandidateSchema] = Field(
        default_factory=list
    )
    review_status: str = "PENDING"
    is_verified: bool = False
    verified_value: Optional[str] = None
    previous_value: Optional[str] = None
    is_altered_by_human: bool = False
    review_record_id: Optional[uuid.UUID] = None
    reviewed_at: Optional[datetime] = None
    reviewer: Optional[ReviewerInfo] = None
    review_remarks: Optional[str] = None


class DocumentReviewStatusResponse(BaseModel):
    """Document-level completion tracking and review queue inspection."""

    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID
    file_number: Optional[str] = None
    original_filename: str
    document_type: str
    processing_status: str
    total_pages: int
    total_fields: int
    reviewed_fields_count: int
    pending_fields_count: int
    approved_fields_count: int
    corrected_fields_count: int
    rejected_fields_count: int
    flagged_fields_count: int
    unreadable_fields_count: int
    latest_version_number: int
    fields: List[FieldReviewDetail]


class ReviewQueueItem(BaseModel):
    """Summary of a document pending human verification in the review queue."""

    model_config = ConfigDict(from_attributes=True)

    document_id: uuid.UUID
    file_number: Optional[str] = None
    original_filename: str
    document_type: str
    processing_status: str
    total_pages: int
    total_fields: int
    average_confidence: float
    created_at: datetime
    priority: str = "MEDIUM"


class ReviewQueueResponse(BaseModel):
    """Paginated list of documents awaiting human verification."""

    total_pending_documents: int
    items: List[ReviewQueueItem]


class DocumentVersionResponse(BaseModel):
    """Immutable state snapshot capturing document verified state over time."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    version_number: int
    change_summary: str
    state_snapshot: Dict[str, Any]
    created_by_user_id: uuid.UUID
    created_at: datetime


class ReviewHistoryItemResponse(BaseModel):
    """Formal human review event with reviewer attribution and verified field results."""

    model_config = ConfigDict(from_attributes=True)

    review_id: uuid.UUID
    document_id: uuid.UUID
    reviewer_user_id: uuid.UUID
    reviewer_name: Optional[str] = None
    reviewer_role: Optional[str] = None
    decision: str
    reviewer_remarks: Optional[str] = None
    reviewed_at: datetime
    verified_fields: List[VerifiedFieldResponse] = Field(default_factory=list)

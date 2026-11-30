"""
LandGov AI — Module 2 Lineage Pydantic Schemas.

Request and response schemas for:
- Lineage relationship candidate synthesis (POST /api/v1/lineage/{property_id}/synthesize)
- Multi-relational lineage graph inspection (GET /api/v1/lineage/{property_id})
- Reviewer relationship adjudication (POST /api/v1/lineage/{property_id}/adjudicate-relationship)
- Title gap findings and evidentiary disclaimers

References:
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.3)
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class LineageSynthesizeResponse(BaseModel):
    """Response after synthesizing candidate lineage relationships."""

    property_id: uuid.UUID
    search_window_years: int
    relationships_synthesized: int
    status: str = Field(..., description="COMPLETED, PARTIAL, NO_DATA")
    branches: List[str] = Field(default_factory=lambda: ["MAIN"])
    cycles_detected: bool = False
    undocumented_gaps: List[Dict[str, Any]] = Field(default_factory=list)
    disclaimer: str = Field(
        default="Antigravity LandGov AI is a document review and decision-support tool. It does not certify legal title."
    )


class LineagePartyNodeResponse(BaseModel):
    """Named party participating in the lineage graph."""

    id: uuid.UUID
    full_name: str
    party_role: str
    canonical_party_id: Optional[uuid.UUID] = None
    alias_names: List[str] = Field(default_factory=list)
    id_proof_masked: Optional[str] = None
    share_fraction: Optional[float] = None

    model_config = ConfigDict(from_attributes=True)


class LineageRelationshipResponse(BaseModel):
    """Evidence-linked relationship edge between parties and transactions."""

    id: uuid.UUID
    source_party_id: uuid.UUID
    target_party_id: uuid.UUID
    transaction_id: uuid.UUID
    relationship_type: str = Field(
        ...,
        description=(
            "TITLE_TRANSFER, CO_OWNERSHIP_SHARE, INTESTATE_DEVOLUTION, "
            "TESTAMENTARY_DEVISE, MORTGAGE_CHARGE, MORTGAGE_RELEASE, COMPETING_CLAIM"
        ),
    )
    hypothesis_status: str = Field(
        ...,
        description="PROPOSED, ACCEPTED, REJECTED, DISPUTED, ALTERNATIVE",
    )
    interpretation_branch_id: str = "MAIN"
    confidence_score: float = Field(..., ge=0.0, le=1.0)
    is_gap_bridge: bool = False
    reviewed_by_user_id: Optional[uuid.UUID] = None
    reviewed_at: Optional[datetime] = None
    reviewer_notes: Optional[str] = None
    transaction_date: Optional[str] = None
    document_number: Optional[str] = None
    instrument_type: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class PresumptiveOwnerResponse(BaseModel):
    """Candidate/presumptive title interest holder derived from lineage analysis (not legal title)."""

    party_id: Optional[uuid.UUID] = None
    party_name: str
    share: float = Field(..., ge=0.0, le=1.0)
    basis_transaction: str
    branch_id: str = "MAIN"
    confidence: float = 1.0
    is_disputed: bool = False
    evidence_status: str = "PROPOSED"
    statutory_disclaimer: str = (
        "Candidate interest derived solely from examined records; "
        "does not constitute a legal certification or judicial guarantee of title."
    )


# Alias for candidate semantics
CandidateInterestResponse = PresumptiveOwnerResponse


class LineageGraphResponse(BaseModel):
    """Full multi-relational lineage graph for a property parcel."""

    property_id: uuid.UUID
    search_window_years: int
    parties: List[LineagePartyNodeResponse]
    relationships: List[LineageRelationshipResponse]
    presumptive_current_owners: List[PresumptiveOwnerResponse] = Field(default_factory=list)
    branches: List[str] = Field(default_factory=lambda: ["MAIN"])
    has_cycles: bool = False
    disclaimer: str = (
        "IMPORTANT STATUTORY NOTICE: Antigravity LandGov AI is a document review and decision-support tool. "
        "Candidate ownership interests and lineage relationships are analytical findings based solely on examined "
        "documentary records. Under the Registration Act, 1908 and established Indian jurisprudence, India maintains "
        "a presumptive deed-registration system rather than a guaranteed Torrens title system. This output does not "
        "constitute a legal certification, judicial declaration, guarantee of ownership, or title insurance."
    )
    evidence_coverage_notes: str = (
        "Analysis reflects only digitized instruments and recorded transactions provided for examination. "
        "Physical title deed custody, revenue mutation actuals, unrecorded equitable mortgages, and local court lis pendens "
        "must be independently verified by an enrolled advocate."
    )


class RelationshipAdjudicateRequest(BaseModel):
    """Request payload to adjudicate a proposed lineage relationship edge."""

    relationship_id: uuid.UUID
    decision: str = Field(
        ...,
        description="ACCEPTED, REJECTED, DISPUTED, PROPOSED, ALTERNATIVE",
    )
    interpretation_branch_id: Optional[str] = Field(
        None,
        description="Optional branch override, e.g. MAIN, BRANCH_A, BRANCH_B",
    )
    reviewer_notes: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        description="Mandatory written justification by the reviewing officer.",
    )

    @field_validator("decision")
    @classmethod
    def _validate_decision(cls, v: str) -> str:
        clean = v.strip().upper()
        allowed = {"ACCEPTED", "REJECTED", "DISPUTED", "PROPOSED", "ALTERNATIVE"}
        if clean not in allowed:
            raise ValueError(f"Decision must be one of {sorted(allowed)}, got '{v}'")
        return clean

    @field_validator("reviewer_notes")
    @classmethod
    def _validate_notes(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("Reviewer notes cannot be blank.")
        return v.strip()


class RelationshipAdjudicateResponse(BaseModel):
    """Response after adjudicating a lineage relationship."""

    relationship: LineageRelationshipResponse
    message: str = "Relationship successfully adjudicated."

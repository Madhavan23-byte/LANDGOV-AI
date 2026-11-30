"""
LandGov AI — Module 2 Schemas Package.
"""

from app.schemas.module2.encumbrance import (
    CorrelateDischargeRequest,
    CorrelateDischargeResponse,
    ECEntryIngestRequest,
    ECLinkRequest,
    ECLinkResponse,
    EncumbranceAdjudicateRequest,
    EncumbranceDiscrepancyFinding,
    EncumbrancePropertyResponse,
    EncumbranceRecordResponse,
    FinancialLiabilitySummary,
    PropertyEncumbranceAnalysisResponse,
)
from app.schemas.module2.instrument import (
    InstrumentIngestionResponse,
    InstrumentLinkRequest,
    InstrumentListResponse,
    InstrumentResponse,
    PartyCreateRequest,
    PartyResponse,
    RecitalReferenceSchema,
    ScheduleCreateRequest,
    ScheduleResponse,
)
from app.schemas.module2.lineage import (
    CandidateInterestResponse,
    LineageGraphResponse,
    LineagePartyNodeResponse,
    LineageRelationshipResponse,
    LineageSynthesizeResponse,
    PresumptiveOwnerResponse,
    RelationshipAdjudicateRequest,
    RelationshipAdjudicateResponse,
)
from app.schemas.module2.property import (
    CandidateMatchResponse,
    PropertyCreateRequest,
    PropertyIdentifierCreateRequest,
    PropertyIdentifierResponse,
    PropertyListResponse,
    PropertyResolveRequest,
    PropertyResolveResponse,
    PropertyResponse,
)

from app.schemas.module2.reconciliation import (
    EvidenceCoverageSummary,
    PropertyReconciliationResponse,
    ReconciliationCrossVerifyRequest,
    ReconciliationDiscrepancySummary,
    ReconciliationRecordResponse,
    ReconciliationResolveRequest,
    ReconciliationResolveResponse,
)
from app.schemas.module2.title_report import (
    ExaminedRecordsCoverage,
    PresumptiveOwnerItem,
    RedFlagItem,
    TitleExaminationReportResponse,
    TitleReportApproveRequest,
    TitleReportExportResponse,
    TitleReportGenerateRequest,
    TitleReportListResponse,
)

__all__ = [
    # Property schemas
    "PropertyCreateRequest",
    "PropertyResponse",
    "PropertyListResponse",
    "PropertyIdentifierCreateRequest",
    "PropertyIdentifierResponse",
    "PropertyResolveRequest",
    "CandidateMatchResponse",
    "PropertyResolveResponse",
    # Instrument schemas
    "InstrumentLinkRequest",
    "InstrumentResponse",
    "InstrumentListResponse",
    "InstrumentIngestionResponse",
    "PartyCreateRequest",
    "PartyResponse",
    "ScheduleCreateRequest",
    "ScheduleResponse",
    "RecitalReferenceSchema",
    # Lineage schemas
    "LineageSynthesizeResponse",
    "LineagePartyNodeResponse",
    "LineageRelationshipResponse",
    "PresumptiveOwnerResponse",
    "CandidateInterestResponse",
    "LineageGraphResponse",
    "RelationshipAdjudicateRequest",
    "RelationshipAdjudicateResponse",
    # Encumbrance schemas
    "ECEntryIngestRequest",
    "ECLinkRequest",
    "CorrelateDischargeRequest",
    "EncumbranceAdjudicateRequest",
    "EncumbrancePropertyResponse",
    "EncumbranceRecordResponse",
    "EncumbranceDiscrepancyFinding",
    "FinancialLiabilitySummary",
    "PropertyEncumbranceAnalysisResponse",
    "ECLinkResponse",
    "CorrelateDischargeResponse",
    # Reconciliation schemas
    "ReconciliationRecordResponse",
    "ReconciliationCrossVerifyRequest",
    "ReconciliationDiscrepancySummary",
    "EvidenceCoverageSummary",
    "PropertyReconciliationResponse",
    "ReconciliationResolveRequest",
    "ReconciliationResolveResponse",
    # Title Report schemas
    "TitleReportGenerateRequest",
    "TitleReportApproveRequest",
    "RedFlagItem",
    "PresumptiveOwnerItem",
    "ExaminedRecordsCoverage",
    "TitleExaminationReportResponse",
    "TitleReportListResponse",
    "TitleReportExportResponse",
]

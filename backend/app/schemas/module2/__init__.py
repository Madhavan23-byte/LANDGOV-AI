"""
LandGov AI — Module 2 Schemas Package.
"""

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
]

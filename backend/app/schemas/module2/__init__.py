"""
LandGov AI — Module 2 Schemas Package.
"""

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
    "PropertyCreateRequest",
    "PropertyResponse",
    "PropertyListResponse",
    "PropertyIdentifierCreateRequest",
    "PropertyIdentifierResponse",
    "PropertyResolveRequest",
    "CandidateMatchResponse",
    "PropertyResolveResponse",
]

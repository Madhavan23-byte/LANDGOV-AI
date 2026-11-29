"""
LandGov AI — Domain ORM Models Package.

Exports all 12 core database entities for SQLAlchemy and Alembic auto-discovery:
1. User
2. DocumentSource
3. Document
4. DocumentFile
5. DocumentPage
6. ProcessingJob
7. OCRResult
8. ExtractedField
9. VerifiedField
10. ReviewRecord
11. DocumentVersion
12. AuditLog

References:
    - Phase 0: docs/phase-0/database_design.md
"""

from app.models.audit import AuditLog
from app.models.document import Document, DocumentFile, DocumentSource
from app.models.field import ExtractedField, VerifiedField
from app.models.job import ProcessingJob
from app.models.module2 import (
    CanonicalParty,
    CanonicalPartyMerge,
    EncumbranceProperty,
    EncumbranceRecord,
    InstrumentParty,
    InstrumentProperty,
    LegalInstrument,
    LineageRelationship,
    Property,
    PropertyIdentifier,
    PropertyLineageTransition,
    PropertySchedule,
    ReconciliationRecord,
    RecordedTransaction,
    TitleExaminationReport,
)
from app.models.ocr import OCRResult
from app.models.page import DocumentPage
from app.models.review import DocumentVersion, ReviewRecord
from app.models.tag import DocumentTag
from app.models.user import User

__all__ = [
    "User",
    "DocumentSource",
    "Document",
    "DocumentFile",
    "DocumentPage",
    "ProcessingJob",
    "OCRResult",
    "ExtractedField",
    "VerifiedField",
    "ReviewRecord",
    "DocumentVersion",
    "DocumentTag",
    "AuditLog",
    # Module 2 Entities
    "Property",
    "PropertyIdentifier",
    "PropertyLineageTransition",
    "CanonicalParty",
    "CanonicalPartyMerge",
    "LegalInstrument",
    "InstrumentProperty",
    "InstrumentParty",
    "PropertySchedule",
    "RecordedTransaction",
    "LineageRelationship",
    "EncumbranceRecord",
    "EncumbranceProperty",
    "ReconciliationRecord",
    "TitleExaminationReport",
]

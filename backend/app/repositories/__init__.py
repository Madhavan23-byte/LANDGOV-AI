"""
LandGov AI — Repository Package.

Exports data access repositories for all domain models.
"""

from app.repositories.audit_repo import AuditLogRepository
from app.repositories.base import BaseRepository
from app.repositories.document_repo import (
    DocumentFileRepository,
    DocumentPageRepository,
    DocumentRepository,
    DocumentVersionRepository,
    ProcessingJobRepository,
)
from app.repositories.field_repo import (
    ExtractedFieldRepository,
    OCRResultRepository,
    ReviewRecordRepository,
    VerifiedFieldRepository,
)
from app.repositories.encumbrance_repo import EncumbranceRepository
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.lineage_repo import LineageRepository
from app.repositories.property_repo import PropertyRepository
from app.repositories.reconciliation_repo import ReconciliationRepository
from app.repositories.title_report_repo import TitleReportRepository
from app.repositories.user_repo import DocumentSourceRepository, UserRepository

__all__ = [
    "BaseRepository",
    "UserRepository",
    "DocumentSourceRepository",
    "DocumentRepository",
    "DocumentPageRepository",
    "DocumentFileRepository",
    "ProcessingJobRepository",
    "DocumentVersionRepository",
    "ExtractedFieldRepository",
    "VerifiedFieldRepository",
    "ReviewRecordRepository",
    "OCRResultRepository",
    "AuditLogRepository",
    "PropertyRepository",
    "InstrumentRepository",
    "LineageRepository",
    "EncumbranceRepository",
    "ReconciliationRepository",
    "TitleReportRepository",
]

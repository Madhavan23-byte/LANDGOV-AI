"""
LandGov AI — Document Repository.

Provides data access and query operations for:
- Document
- DocumentFile
- DocumentPage
- ProcessingJob
- DocumentVersion

References:
    - Phase 0: docs/phase-0/database_design.md
    - Phase 0: docs/phase-0/api_specification.md
"""

import uuid
from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.document import Document, DocumentFile
from app.models.job import ProcessingJob
from app.models.page import DocumentPage
from app.models.review import DocumentVersion
from app.repositories.base import BaseRepository


class DocumentRepository(BaseRepository[Document]):
    """Data access repository for master Document entities."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(Document, session)

    async def get_by_sha256(self, sha256_hash: str) -> Optional[Document]:
        """Fetch document by cryptographic SHA-256 hash."""
        stmt = select(Document).where(Document.sha256_hash == sha256_hash)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_by_file_number(self, file_number: str) -> Optional[Document]:
        """Fetch document by government file number."""
        stmt = select(Document).where(Document.file_number == file_number)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_with_pages(self, document_id: uuid.UUID) -> Optional[Document]:
        """Fetch document with eagerly loaded pages ordered by page_number."""
        stmt = (
            select(Document)
            .where(Document.id == document_id)
            .options(selectinload(Document.pages))
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_with_files(self, document_id: uuid.UUID) -> Optional[Document]:
        """Fetch document with eagerly loaded file tier artifacts."""
        stmt = (
            select(Document)
            .where(Document.id == document_id)
            .options(selectinload(Document.files))
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def filter_documents(
        self,
        document_type: Optional[str] = None,
        processing_status: Optional[str] = None,
        sha256_hash: Optional[str] = None,
        skip: int = 0,
        limit: int = 20,
    ) -> List[Document]:
        """Query documents with optional type, status, and hash filters."""
        stmt = select(Document)
        if document_type:
            stmt = stmt.where(Document.document_type == document_type)
        if processing_status:
            stmt = stmt.where(Document.processing_status == processing_status)
        if sha256_hash:
            stmt = stmt.where(Document.sha256_hash == sha256_hash)
        stmt = stmt.order_by(Document.created_at.desc()).offset(skip).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def count_documents(
        self,
        document_type: Optional[str] = None,
        processing_status: Optional[str] = None,
        sha256_hash: Optional[str] = None,
    ) -> int:
        """Count total documents matching filter criteria."""
        stmt = select(func.count(Document.id))
        if document_type:
            stmt = stmt.where(Document.document_type == document_type)
        if processing_status:
            stmt = stmt.where(Document.processing_status == processing_status)
        if sha256_hash:
            stmt = stmt.where(Document.sha256_hash == sha256_hash)
        result = await self.session.execute(stmt)
        return result.scalar_one()

    async def get_review_queue(
        self,
        status: Optional[str] = None,
        document_type: Optional[str] = None,
        skip: int = 0,
        limit: int = 20,
    ) -> List[Document]:
        """Fetch documents awaiting review or in partial review."""
        stmt = select(Document)
        if status:
            stmt = stmt.where(Document.processing_status == status)
        else:
            stmt = stmt.where(
                Document.processing_status.in_(["PENDING_REVIEW", "PARTIALLY_REVIEWED"])
            )
        if document_type:
            stmt = stmt.where(Document.document_type == document_type)
        stmt = stmt.order_by(Document.created_at.desc()).offset(skip).limit(limit)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def count_review_queue(
        self,
        status: Optional[str] = None,
        document_type: Optional[str] = None,
    ) -> int:
        """Count total documents in the review queue."""
        stmt = select(func.count(Document.id))
        if status:
            stmt = stmt.where(Document.processing_status == status)
        else:
            stmt = stmt.where(
                Document.processing_status.in_(["PENDING_REVIEW", "PARTIALLY_REVIEWED"])
            )
        if document_type:
            stmt = stmt.where(Document.document_type == document_type)
        result = await self.session.execute(stmt)
        return result.scalar_one()

    async def get_for_update(self, document_id: uuid.UUID) -> Optional[Document]:
        """Fetch document with pessimistic row lock to safely handle concurrent reviews."""
        stmt = select(Document).where(Document.id == document_id).with_for_update()
        result = await self.session.execute(stmt)
        return result.scalars().first()


class DocumentPageRepository(BaseRepository[DocumentPage]):
    """Data access repository for decomposed DocumentPage entities."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(DocumentPage, session)

    async def get_by_doc_and_number(
        self, document_id: uuid.UUID, page_number: int
    ) -> Optional[DocumentPage]:
        """Fetch page by document UUID and 1-indexed page number."""
        stmt = select(DocumentPage).where(
            DocumentPage.document_id == document_id,
            DocumentPage.page_number == page_number,
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_pages_for_document(
        self, document_id: uuid.UUID
    ) -> List[DocumentPage]:
        """Fetch all pages for a document ordered by page_number."""
        stmt = (
            select(DocumentPage)
            .where(DocumentPage.document_id == document_id)
            .order_by(DocumentPage.page_number.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())


class DocumentFileRepository(BaseRepository[DocumentFile]):
    """Data access repository for DocumentFile storage artifacts."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(DocumentFile, session)

    async def get_files_for_document(
        self, document_id: uuid.UUID, file_category: Optional[str] = None
    ) -> List[DocumentFile]:
        """Fetch file artifacts for a document, optionally filtered by category."""
        stmt = select(DocumentFile).where(DocumentFile.document_id == document_id)
        if file_category:
            stmt = stmt.where(DocumentFile.file_category == file_category)
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_original_file(self, document_id: uuid.UUID) -> Optional[DocumentFile]:
        """Fetch the original archive DocumentFile record for a document."""
        stmt = select(DocumentFile).where(
            DocumentFile.document_id == document_id,
            DocumentFile.file_category == "ORIGINAL_ARCHIVE",
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()


class ProcessingJobRepository(BaseRepository[ProcessingJob]):
    """Data access repository for asynchronous ProcessingJob entities."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ProcessingJob, session)

    async def get_jobs_for_document(
        self, document_id: uuid.UUID
    ) -> List[ProcessingJob]:
        """Fetch processing jobs for a document ordered by start time."""
        stmt = (
            select(ProcessingJob)
            .where(ProcessingJob.document_id == document_id)
            .order_by(ProcessingJob.started_at.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())


class DocumentVersionRepository(BaseRepository[DocumentVersion]):
    """Data access repository for immutable DocumentVersion snapshots."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(DocumentVersion, session)

    async def get_latest_version(
        self, document_id: uuid.UUID
    ) -> Optional[DocumentVersion]:
        """Fetch the highest version number record for a document."""
        stmt = (
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document_id)
            .order_by(DocumentVersion.version_number.desc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_versions(self, document_id: uuid.UUID) -> List[DocumentVersion]:
        """Fetch all immutable version snapshots for a document ordered by version descending."""
        stmt = (
            select(DocumentVersion)
            .where(DocumentVersion.document_id == document_id)
            .order_by(DocumentVersion.version_number.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_version_number(
        self, document_id: uuid.UUID, version_number: int
    ) -> Optional[DocumentVersion]:
        """Fetch specific version snapshot by document ID and version integer."""
        stmt = select(DocumentVersion).where(
            DocumentVersion.document_id == document_id,
            DocumentVersion.version_number == version_number,
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

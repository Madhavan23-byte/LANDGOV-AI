"""
LandGov AI — Field, Review, and OCR Repositories.

Data access operations for:
- ExtractedField (machine extractions)
- VerifiedField (human-verified records)
- ReviewRecord (reviewer audit sign-off)
- OCRResult (raw page text and tokens)

References:
    - Phase 0: docs/phase-0/database_design.md
"""

import uuid
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.field import ExtractedField, VerifiedField
from app.models.ocr import OCRResult
from app.models.page import DocumentPage
from app.models.review import ReviewRecord
from app.repositories.base import BaseRepository


class ExtractedFieldRepository(BaseRepository[ExtractedField]):
    """Data access repository for machine-extracted fields."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ExtractedField, session)

    async def get_by_document(self, document_id: uuid.UUID) -> List[ExtractedField]:
        """Fetch all extracted fields for a document."""
        stmt = (
            select(ExtractedField)
            .where(ExtractedField.document_id == document_id)
            .order_by(ExtractedField.extracted_at.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_key(
        self, document_id: uuid.UUID, field_key: str
    ) -> List[ExtractedField]:
        """Fetch extracted fields for a document matching a specific field key."""
        stmt = select(ExtractedField).where(
            ExtractedField.document_id == document_id,
            ExtractedField.field_key == field_key,
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_page(self, page_id: uuid.UUID) -> List[ExtractedField]:
        """Fetch all extracted fields for a specific page."""
        stmt = (
            select(ExtractedField)
            .where(ExtractedField.page_id == page_id)
            .order_by(ExtractedField.extracted_at.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def delete_by_page(self, page_id: uuid.UUID) -> None:
        """Delete existing extracted fields for a page to support clean re-extraction."""
        existing = await self.get_by_page(page_id)
        for field in existing:
            await self.session.delete(field)
        await self.session.flush()

    async def delete_by_document(self, document_id: uuid.UUID) -> None:
        """Delete all existing extracted fields for a document."""
        existing = await self.get_by_document(document_id)
        for field in existing:
            await self.session.delete(field)
        await self.session.flush()


class VerifiedFieldRepository(BaseRepository[VerifiedField]):
    """Data access repository for human-verified fields."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(VerifiedField, session)

    async def get_by_document(self, document_id: uuid.UUID) -> List[VerifiedField]:
        """Fetch all verified fields for a document."""
        stmt = (
            select(VerifiedField)
            .where(VerifiedField.document_id == document_id)
            .order_by(VerifiedField.verified_at.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_key(
        self, document_id: uuid.UUID, field_key: str
    ) -> Optional[VerifiedField]:
        """Fetch verified field by document and key."""
        stmt = select(VerifiedField).where(
            VerifiedField.document_id == document_id,
            VerifiedField.field_key == field_key,
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()


class ReviewRecordRepository(BaseRepository[ReviewRecord]):
    """Data access repository for ReviewRecord entities."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ReviewRecord, session)

    async def get_by_document(self, document_id: uuid.UUID) -> List[ReviewRecord]:
        """Fetch all review records for a document."""
        stmt = (
            select(ReviewRecord)
            .where(ReviewRecord.document_id == document_id)
            .order_by(ReviewRecord.reviewed_at.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())


class OCRResultRepository(BaseRepository[OCRResult]):
    """Data access repository for OCRResult entities."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(OCRResult, session)

    async def get_by_page(self, page_id: uuid.UUID) -> Optional[OCRResult]:
        """Fetch OCR result for a decomposed page."""
        stmt = (
            select(OCRResult)
            .where(OCRResult.page_id == page_id)
            .order_by(OCRResult.processed_at.desc())
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_results_for_document(self, document_id: uuid.UUID) -> List[OCRResult]:
        """Fetch all OCR results across pages for a document."""
        stmt = (
            select(OCRResult)
            .join(DocumentPage, OCRResult.page_id == DocumentPage.id)
            .where(DocumentPage.document_id == document_id)
            .order_by(DocumentPage.page_number.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def delete_by_page(self, page_id: uuid.UUID) -> None:
        """Delete existing OCR result for a page to support clean re-processing."""
        existing = await self.get_by_page(page_id)
        if existing:
            await self.session.delete(existing)
            await self.session.flush()

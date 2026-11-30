"""
LandGov AI — Module 2 ReconciliationRepository.

Data access repository for multi-record cross-verification findings:
- ReconciliationRecord persistence and state querying
- Revenue document retrieval linked to cadastral parcels
- Discrepancy resolution and audit history tracking
"""

import uuid
from typing import List, Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.document import Document
from app.models.field import VerifiedField
from app.models.module2.instrument import InstrumentProperty, LegalInstrument
from app.models.module2.property import Property, PropertyIdentifier
from app.models.module2.reconciliation import ReconciliationRecord
from app.repositories.base import BaseRepository


class ReconciliationRepository(BaseRepository[ReconciliationRecord]):
    """Data access repository for ReconciliationRecord entities."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(ReconciliationRecord, session)

    async def create_record(self, record: ReconciliationRecord) -> ReconciliationRecord:
        """Persist a new ReconciliationRecord."""
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_by_id(
        self, record_id: uuid.UUID, for_update: bool = False
    ) -> Optional[ReconciliationRecord]:
        """Fetch a single ReconciliationRecord by primary key, optionally with row lock."""
        stmt = (
            select(ReconciliationRecord)
            .where(ReconciliationRecord.id == record_id)
            .options(
                selectinload(ReconciliationRecord.property),
                selectinload(ReconciliationRecord.legal_instrument).selectinload(
                    LegalInstrument.parties
                ),
                selectinload(ReconciliationRecord.legal_instrument).selectinload(
                    LegalInstrument.schedules
                ),
                selectinload(ReconciliationRecord.revenue_document),
                selectinload(ReconciliationRecord.resolved_by),
            )
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_by_property(
        self, property_id: uuid.UUID, status: Optional[str] = None
    ) -> List[ReconciliationRecord]:
        """Fetch all ReconciliationRecord entities for a property, optionally filtered by status."""
        stmt = (
            select(ReconciliationRecord)
            .where(ReconciliationRecord.property_id == property_id)
            .options(
                selectinload(ReconciliationRecord.property),
                selectinload(ReconciliationRecord.legal_instrument).selectinload(
                    LegalInstrument.parties
                ),
                selectinload(ReconciliationRecord.legal_instrument).selectinload(
                    LegalInstrument.schedules
                ),
                selectinload(ReconciliationRecord.revenue_document),
                selectinload(ReconciliationRecord.resolved_by),
            )
            .order_by(ReconciliationRecord.created_at.asc())
        )
        if status:
            stmt = stmt.where(ReconciliationRecord.status == status.strip().upper())
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_existing_unresolved(
        self,
        property_id: uuid.UUID,
        recon_type: str,
        category: str,
        legal_instrument_id: Optional[uuid.UUID] = None,
    ) -> Optional[ReconciliationRecord]:
        """Find an existing UNRESOLVED record with matching type and category to ensure idempotency."""
        stmt = (
            select(ReconciliationRecord)
            .where(
                ReconciliationRecord.property_id == property_id,
                ReconciliationRecord.reconciliation_type == recon_type,
                ReconciliationRecord.discrepancy_category == category,
                ReconciliationRecord.status == "UNRESOLVED",
            )
        )
        if legal_instrument_id:
            stmt = stmt.where(ReconciliationRecord.legal_instrument_id == legal_instrument_id)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def update_record(self, record: ReconciliationRecord) -> ReconciliationRecord:
        """Flush changes to a ReconciliationRecord."""
        await self.session.flush()
        return record

    async def get_revenue_documents_for_property(
        self, property_id: uuid.UUID
    ) -> List[Document]:
        """
        Fetch administrative revenue documents associated with property:
        PATTA_CHITTA, SETTLEMENT_REGISTER, FMB_SKETCH, ACQUISITION_GAZETTE_SEC11.
        Matches by source_document_id on PropertyIdentifier or verified survey number.
        """
        prop_stmt = select(Property).where(Property.id == property_id)
        prop_res = await self.session.execute(prop_stmt)
        prop = prop_res.scalars().first()
        if not prop:
            return []

        doc_ids_subquery = select(PropertyIdentifier.source_document_id).where(
            PropertyIdentifier.property_id == property_id,
            PropertyIdentifier.source_document_id.is_not(None),
        )

        verified_survey_subquery = select(VerifiedField.document_id).where(
            VerifiedField.field_key.in_(["SURVEY_NUMBER", "survey_number", "SURVEY_NO", "survey_no"]),
            VerifiedField.verified_value == prop.survey_number,
        )

        stmt = (
            select(Document)
            .where(
                Document.document_type.in_(
                    (
                        "PATTA_CHITTA",
                        "SETTLEMENT_REGISTER",
                        "FMB_SKETCH",
                        "ACQUISITION_GAZETTE_SEC11",
                        "REVENUE_MUTATION_ORDER",
                    )
                ),
                or_(
                    Document.id.in_(doc_ids_subquery),
                    Document.id.in_(verified_survey_subquery),
                ),
            )
            .options(selectinload(Document.verified_fields))
            .order_by(Document.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_instruments_for_property(
        self, property_id: uuid.UUID
    ) -> List[LegalInstrument]:
        """Fetch all legal instruments conveying, mortgaging, or affecting the property parcel."""
        stmt = (
            select(LegalInstrument)
            .where(
                or_(
                    LegalInstrument.property_id == property_id,
                    LegalInstrument.id.in_(
                        select(InstrumentProperty.legal_instrument_id).where(
                            InstrumentProperty.property_id == property_id
                        )
                    ),
                )
            )
            .options(
                selectinload(LegalInstrument.parties),
                selectinload(LegalInstrument.schedules),
                selectinload(LegalInstrument.document),
                selectinload(LegalInstrument.instrument_properties),
            )
            .order_by(LegalInstrument.execution_date.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_verified_fields_for_document(
        self, document_id: uuid.UUID
    ) -> List[VerifiedField]:
        """Fetch human-verified fields for a specific document."""
        stmt = (
            select(VerifiedField)
            .where(VerifiedField.document_id == document_id)
            .order_by(VerifiedField.verified_at.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

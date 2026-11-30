"""
LandGov AI — Module 2 Encumbrance Repository.

Provides data access operations for:
- EncumbranceRecord ORM entities
- EncumbranceProperty junction entities for multi-property tracking
- Correlating originating mortgages with release transactions
- Querying encumbrances by property parcel and SRO search periods

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.8, 4.13)
"""

import uuid
from typing import List, Optional

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.module2.encumbrance import EncumbranceProperty, EncumbranceRecord
from app.models.module2.instrument import InstrumentProperty, LegalInstrument
from app.models.module2.transaction import RecordedTransaction
from app.repositories.base import BaseRepository


class EncumbranceRepository(BaseRepository[EncumbranceRecord]):
    """Data access repository for EncumbranceRecord and EncumbranceProperty entities."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(EncumbranceRecord, session)

    async def create_encumbrance(self, record: EncumbranceRecord) -> EncumbranceRecord:
        """Persist a new EncumbranceRecord and flush to obtain generated fields."""
        self.session.add(record)
        await self.session.flush()
        return record

    async def get_encumbrance_by_id(
        self, encumbrance_id: uuid.UUID, for_update: bool = False
    ) -> Optional[EncumbranceRecord]:
        """Fetch a single EncumbranceRecord with properties and transactions loaded, optionally with row-level lock."""
        stmt = (
            select(EncumbranceRecord)
            .where(EncumbranceRecord.id == encumbrance_id)
            .options(
                selectinload(EncumbranceRecord.encumbrance_properties).selectinload(
                    EncumbranceProperty.property
                ),
                selectinload(EncumbranceRecord.originating_transaction).selectinload(
                    RecordedTransaction.legal_instrument
                ),
                selectinload(EncumbranceRecord.discharge_transaction).selectinload(
                    RecordedTransaction.legal_instrument
                ),
                selectinload(EncumbranceRecord.property),
            )
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_encumbrances_by_property(
        self, property_id: uuid.UUID
    ) -> List[EncumbranceRecord]:
        """
        Fetch all EncumbranceRecord entities affecting a property.
        Includes direct records (property_id == property_id) and multi-property records
        linked through the encumbrance_properties junction table.
        """
        stmt = (
            select(EncumbranceRecord)
            .where(
                or_(
                    EncumbranceRecord.property_id == property_id,
                    EncumbranceRecord.id.in_(
                        select(EncumbranceProperty.encumbrance_record_id).where(
                            EncumbranceProperty.property_id == property_id
                        )
                    ),
                )
            )
            .options(
                selectinload(EncumbranceRecord.encumbrance_properties).selectinload(
                    EncumbranceProperty.property
                ),
                selectinload(EncumbranceRecord.originating_transaction).selectinload(
                    RecordedTransaction.legal_instrument
                ),
                selectinload(EncumbranceRecord.discharge_transaction).selectinload(
                    RecordedTransaction.legal_instrument
                ),
                selectinload(EncumbranceRecord.property),
            )
            .order_by(EncumbranceRecord.search_period_start.asc(), EncumbranceRecord.created_at.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def update_encumbrance(self, record: EncumbranceRecord) -> EncumbranceRecord:
        """Flush changes to an existing EncumbranceRecord."""
        await self.session.flush()
        return record

    async def update_encumbrance_property(
        self, ep: EncumbranceProperty
    ) -> EncumbranceProperty:
        """Flush changes to an EncumbranceProperty junction row."""
        await self.session.flush()
        return ep

    async def create_encumbrance_property(
        self, ep: EncumbranceProperty
    ) -> EncumbranceProperty:
        """Persist a multi-property junction allocation record."""
        self.session.add(ep)
        await self.session.flush()
        return ep

    async def get_encumbrance_properties_by_enc_id(
        self, encumbrance_id: uuid.UUID
    ) -> List[EncumbranceProperty]:
        """Fetch all parcel allocation rows for a given encumbrance record."""
        stmt = (
            select(EncumbranceProperty)
            .where(EncumbranceProperty.encumbrance_record_id == encumbrance_id)
            .options(selectinload(EncumbranceProperty.property))
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_encumbrance_property_link(
        self, encumbrance_id: uuid.UUID, property_id: uuid.UUID
    ) -> Optional[EncumbranceProperty]:
        """Fetch a specific junction link between an encumbrance and property."""
        stmt = (
            select(EncumbranceProperty)
            .where(
                EncumbranceProperty.encumbrance_record_id == encumbrance_id,
                EncumbranceProperty.property_id == property_id,
            )
            .options(selectinload(EncumbranceProperty.property))
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_transactions_by_property(
        self, property_id: uuid.UUID
    ) -> List[RecordedTransaction]:
        """
        Fetch all RecordedTransaction records affecting the property.
        Includes direct transactions and multi-property instruments linked
        via instrument_properties.
        """
        stmt = (
            select(RecordedTransaction)
            .where(
                or_(
                    RecordedTransaction.property_id == property_id,
                    RecordedTransaction.legal_instrument_id.in_(
                        select(InstrumentProperty.legal_instrument_id).where(
                            InstrumentProperty.property_id == property_id
                        )
                    ),
                )
            )
            .options(
                selectinload(RecordedTransaction.legal_instrument).selectinload(
                    LegalInstrument.parties
                ),
                selectinload(RecordedTransaction.legal_instrument).selectinload(
                    LegalInstrument.schedules
                ),
            )
            .order_by(RecordedTransaction.transaction_date.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

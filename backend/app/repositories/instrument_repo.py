"""
LandGov AI — Module 2 Instrument Repository.

Provides data access operations for:
- LegalInstrument (registered legal documents affecting property)
- InstrumentParty (executing and receiving parties with masked PII)
- PropertySchedule (physical schedule descriptions and boundaries)
- InstrumentProperty (many-to-many property associations for multi-parcel deeds)
- RecordedTransaction (substantive legal acts synthesised from instruments)

All query methods eagerly load dependent relationships to prevent MissingGreenlet
errors during Pydantic serialisation.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Sections 4.3–4.6)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.2)
"""

import uuid
from typing import List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.module2.instrument import (
    InstrumentParty,
    InstrumentProperty,
    LegalInstrument,
    PropertySchedule,
)
from app.models.module2.transaction import RecordedTransaction
from app.repositories.base import BaseRepository


class InstrumentRepository(BaseRepository[LegalInstrument]):
    """Data access repository for legal instruments and their dependent entities."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(LegalInstrument, session)

    # ------------------------------------------------------------------
    # LegalInstrument Queries
    # ------------------------------------------------------------------

    async def get_by_id(self, entity_id: uuid.UUID) -> Optional[LegalInstrument]:
        """
        Fetch a single LegalInstrument by UUID with all relationships loaded.

        Eagerly loads: parties, schedules, instrument_properties, recorded_transactions.
        """
        stmt = (
            select(LegalInstrument)
            .where(LegalInstrument.id == entity_id)
            .options(
                selectinload(LegalInstrument.parties),
                selectinload(LegalInstrument.schedules),
                selectinload(LegalInstrument.instrument_properties),
                selectinload(LegalInstrument.recorded_transactions),
            )
            .execution_options(populate_existing=True)
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_by_document_id(
        self, document_id: uuid.UUID
    ) -> Optional[LegalInstrument]:
        """Fetch the instrument linked to a Module 1 document UUID, if any."""
        stmt = (
            select(LegalInstrument)
            .where(LegalInstrument.document_id == document_id)
            .options(
                selectinload(LegalInstrument.parties),
                selectinload(LegalInstrument.schedules),
                selectinload(LegalInstrument.instrument_properties),
                selectinload(LegalInstrument.recorded_transactions),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def find_by_unique_key(
        self,
        document_number: str,
        sro_name: str,
        execution_date,
    ) -> Optional[LegalInstrument]:
        """
        Find an instrument by its natural unique key (document_number, sro_name, execution_date).

        Used for idempotent ingestion — returns existing instrument on duplicate.
        """
        stmt = (
            select(LegalInstrument)
            .where(
                func.lower(LegalInstrument.document_number) == document_number.strip().lower(),
                func.lower(LegalInstrument.sro_name) == sro_name.strip().lower(),
                LegalInstrument.execution_date == execution_date,
            )
            .options(
                selectinload(LegalInstrument.parties),
                selectinload(LegalInstrument.schedules),
                selectinload(LegalInstrument.instrument_properties),
                selectinload(LegalInstrument.recorded_transactions),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def find_by_property(
        self,
        property_id: uuid.UUID,
        skip: int = 0,
        limit: int = 20,
    ) -> Tuple[List[LegalInstrument], int]:
        """
        Fetch paginated instruments associated with a property (via either
        the primary property_id FK or the instrument_properties junction table).

        Returns:
            (items, total_count) tuple.
        """
        # Instruments directly linked via property_id
        from sqlalchemy import or_

        # Count: include both direct and junction table links
        count_stmt = (
            select(func.count(LegalInstrument.id.distinct()))
            .outerjoin(
                InstrumentProperty,
                InstrumentProperty.legal_instrument_id == LegalInstrument.id,
            )
            .where(
                or_(
                    LegalInstrument.property_id == property_id,
                    InstrumentProperty.property_id == property_id,
                )
            )
        )
        count_result = await self.session.execute(count_stmt)
        total = count_result.scalar() or 0

        # Items
        stmt = (
            select(LegalInstrument)
            .outerjoin(
                InstrumentProperty,
                InstrumentProperty.legal_instrument_id == LegalInstrument.id,
            )
            .where(
                or_(
                    LegalInstrument.property_id == property_id,
                    InstrumentProperty.property_id == property_id,
                )
            )
            .options(
                selectinload(LegalInstrument.parties),
                selectinload(LegalInstrument.schedules),
                selectinload(LegalInstrument.instrument_properties),
                selectinload(LegalInstrument.recorded_transactions),
            )
            .distinct()
            .order_by(
                LegalInstrument.execution_date.desc(),
                LegalInstrument.created_at.desc(),
                LegalInstrument.id.desc(),
            )
            .offset(skip)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        items = list(result.scalars().all())
        return items, total

    async def create_instrument(
        self, instrument: LegalInstrument
    ) -> LegalInstrument:
        """
        Persist a LegalInstrument.

        On IntegrityError (duplicate document_number/sro_name/execution_date),
        returns the existing instrument instead of raising.
        """
        try:
            async with self.session.begin_nested():
                self.session.add(instrument)
                await self.session.flush()
            # Reload with all relationships
            loaded = await self.get_by_id(instrument.id)
            return loaded or instrument
        except IntegrityError:
            existing = await self.find_by_unique_key(
                instrument.document_number,
                instrument.sro_name,
                instrument.execution_date,
            )
            if existing:
                return existing
            raise

    # ------------------------------------------------------------------
    # InstrumentParty
    # ------------------------------------------------------------------

    async def create_party(self, party: InstrumentParty) -> InstrumentParty:
        """Persist an InstrumentParty record."""
        self.session.add(party)
        await self.session.flush()
        return party

    async def get_parties(
        self, instrument_id: uuid.UUID
    ) -> List[InstrumentParty]:
        """Fetch all parties for a given instrument, ordered by party_order."""
        stmt = (
            select(InstrumentParty)
            .where(InstrumentParty.legal_instrument_id == instrument_id)
            .order_by(InstrumentParty.party_order)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    # ------------------------------------------------------------------
    # PropertySchedule
    # ------------------------------------------------------------------

    async def create_schedule(self, schedule: PropertySchedule) -> PropertySchedule:
        """Persist a PropertySchedule record."""
        self.session.add(schedule)
        await self.session.flush()
        return schedule

    async def get_schedules(
        self, instrument_id: uuid.UUID
    ) -> List[PropertySchedule]:
        """Fetch all property schedules for a given instrument."""
        stmt = (
            select(PropertySchedule)
            .where(PropertySchedule.legal_instrument_id == instrument_id)
            .order_by(PropertySchedule.schedule_designation)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    # ------------------------------------------------------------------
    # InstrumentProperty (junction table)
    # ------------------------------------------------------------------

    async def create_instrument_property(
        self, ip: InstrumentProperty
    ) -> InstrumentProperty:
        """Persist an InstrumentProperty junction record."""
        try:
            async with self.session.begin_nested():
                self.session.add(ip)
                await self.session.flush()
            return ip
        except IntegrityError:
            # Already linked — idempotent
            stmt = select(InstrumentProperty).where(
                InstrumentProperty.legal_instrument_id == ip.legal_instrument_id,
                InstrumentProperty.property_id == ip.property_id,
            )
            result = await self.session.execute(stmt)
            existing = result.scalars().first()
            if existing:
                return existing
            raise

    # ------------------------------------------------------------------
    # RecordedTransaction
    # ------------------------------------------------------------------

    async def create_transaction(
        self, tx: RecordedTransaction
    ) -> RecordedTransaction:
        """Persist a RecordedTransaction candidate record."""
        self.session.add(tx)
        await self.session.flush()
        return tx

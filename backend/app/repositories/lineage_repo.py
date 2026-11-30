"""
LandGov AI — Module 2 Lineage Repository.

Provides data access operations for:
- LineageRelationship ORM entities
- Querying transactions associated with properties (including multi-parcel junction links)
- Querying parties across relevant legal instruments
- Edge creation and status adjudication updates

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.7)
"""

import uuid
from typing import List, Optional

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.module2.instrument import InstrumentParty, InstrumentProperty, LegalInstrument
from app.models.module2.lineage import LineageRelationship
from app.models.module2.transaction import RecordedTransaction
from app.repositories.base import BaseRepository


class LineageRepository(BaseRepository[LineageRelationship]):
    """Data access repository for LineageRelationship graph edges and transactional context."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(LineageRelationship, session)

    async def get_relationship_by_id(
        self, relationship_id: uuid.UUID
    ) -> Optional[LineageRelationship]:
        """Fetch a single relationship by UUID with source and target parties loaded."""
        stmt = (
            select(LineageRelationship)
            .where(LineageRelationship.id == relationship_id)
            .options(
                selectinload(LineageRelationship.source_party),
                selectinload(LineageRelationship.target_party),
                selectinload(LineageRelationship.transaction),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_relationships_by_property(
        self,
        property_id: uuid.UUID,
        branch_id: Optional[str] = None,
        include_rejected: bool = True,
    ) -> List[LineageRelationship]:
        """Fetch all lineage relationships for a property parcel."""
        stmt = select(LineageRelationship).where(LineageRelationship.property_id == property_id)

        if not include_rejected:
            stmt = stmt.where(LineageRelationship.hypothesis_status != "REJECTED")

        if branch_id and branch_id.upper() != "ALL":
            stmt = stmt.where(LineageRelationship.interpretation_branch_id == branch_id.strip())

        stmt = stmt.options(
            selectinload(LineageRelationship.source_party),
            selectinload(LineageRelationship.target_party),
            selectinload(LineageRelationship.transaction),
        ).order_by(LineageRelationship.created_at.asc())

        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_transactions_by_property(
        self, property_id: uuid.UUID
    ) -> List[RecordedTransaction]:
        """
        Fetch all RecordedTransaction records affecting the property.
        Includes transactions linked directly via property_id or via
        legal instruments linked through the instrument_properties junction table.
        Uses subquery filtering to avoid JSON column equality errors under PostgreSQL DISTINCT.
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

    async def get_parties_by_instrument_ids(
        self, instrument_ids: List[uuid.UUID]
    ) -> List[InstrumentParty]:
        """Fetch all InstrumentParty records for a list of legal instrument UUIDs."""
        if not instrument_ids:
            return []
        stmt = (
            select(InstrumentParty)
            .where(InstrumentParty.legal_instrument_id.in_(instrument_ids))
            .order_by(InstrumentParty.party_order.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def find_edge(
        self,
        property_id: uuid.UUID,
        source_party_id: uuid.UUID,
        target_party_id: uuid.UUID,
        transaction_id: uuid.UUID,
        relationship_type: str,
        interpretation_branch_id: str,
    ) -> Optional[LineageRelationship]:
        """Find an existing relationship edge by its composite unique key."""
        stmt = select(LineageRelationship).where(
            LineageRelationship.property_id == property_id,
            LineageRelationship.source_party_id == source_party_id,
            LineageRelationship.target_party_id == target_party_id,
            LineageRelationship.transaction_id == transaction_id,
            LineageRelationship.relationship_type == relationship_type,
            LineageRelationship.interpretation_branch_id == interpretation_branch_id,
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def create_relationship(
        self, relationship: LineageRelationship
    ) -> LineageRelationship:
        """
        Persist a new LineageRelationship edge.
        If a duplicate edge exists (violating uq_lineage_rel_edge), returns the existing edge.
        """
        try:
            async with self.session.begin_nested():
                self.session.add(relationship)
                await self.session.flush()
            return relationship
        except IntegrityError:
            existing = await self.find_edge(
                property_id=relationship.property_id,
                source_party_id=relationship.source_party_id,
                target_party_id=relationship.target_party_id,
                transaction_id=relationship.transaction_id,
                relationship_type=relationship.relationship_type,
                interpretation_branch_id=relationship.interpretation_branch_id,
            )
            if existing:
                return existing
            raise

    async def update_relationship(
        self, relationship: LineageRelationship
    ) -> LineageRelationship:
        """Flush changes to an existing relationship."""
        self.session.add(relationship)
        await self.session.flush()
        return relationship

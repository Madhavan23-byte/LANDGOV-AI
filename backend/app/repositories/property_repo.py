"""
LandGov AI — Module 2 Property and PropertyIdentifier Repository.

Provides data access and transactional operations for:
- Property (cadastral parcel master entity)
- PropertyIdentifier (historical, resurvey, town survey, Khasra aliases)
- Cadastral subdivision parent-child relationships

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Sections 4.1, 4.2)
    - Module 2 Phase 0: docs/module-2-phase-0/api_specification.md (Section 3.1)
"""

import uuid
from typing import Any, List, Optional, Tuple

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.module2.property import Property, PropertyIdentifier
from app.repositories.base import BaseRepository


_UNSET = object()


class PropertyRepository(BaseRepository[Property]):
    """Data access repository for cadastral land parcels and historical identifiers."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(Property, session)

    async def get_by_id(
        self, entity_id: uuid.UUID, for_update: bool = False
    ) -> Optional[Property]:
        """Fetch a single property parcel by UUID with identifiers eagerly loaded, optionally row-locked."""
        stmt = (
            select(Property)
            .where(Property.id == entity_id)
            .options(
                selectinload(Property.identifiers),
                selectinload(Property.subdivisions),
            )
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_by_normalized_id(self, normalized_parcel_id: str) -> Optional[Property]:
        """Fetch a property by its unique composite normalized parcel identifier."""
        stmt = (
            select(Property)
            .where(func.upper(Property.normalized_parcel_id) == normalized_parcel_id.strip().upper())
            .options(
                selectinload(Property.identifiers),
                selectinload(Property.subdivisions),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def find_by_location_and_survey(
        self,
        state_code: str,
        district_name: str,
        taluk_name: str,
        village_code: str,
        survey_number: str,
        subdivision_number: Any = _UNSET,
    ) -> List[Property]:
        """Query properties matching location and survey numbering criteria."""
        stmt = select(Property).where(
            func.upper(Property.state_code) == state_code.strip().upper(),
            func.upper(Property.district_name) == district_name.strip().upper(),
            func.upper(Property.taluk_name) == taluk_name.strip().upper(),
            Property.village_code == village_code.strip(),
            Property.survey_number == survey_number.strip(),
        )

        if subdivision_number is not _UNSET:
            if subdivision_number is None or not str(subdivision_number).strip():
                stmt = stmt.where(Property.subdivision_number.is_(None))
            else:
                norm_subdiv = str(subdivision_number).strip().upper()
                stmt = stmt.where(func.upper(Property.subdivision_number) == norm_subdiv)

        stmt = stmt.options(
            selectinload(Property.identifiers),
            selectinload(Property.subdivisions),
        ).order_by(Property.created_at.desc())

        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def find_by_alias(
        self,
        identifier_value: str,
        identifier_type: Optional[str] = None,
    ) -> List[Property]:
        """Search properties linked to a historical or resurvey identifier alias."""
        stmt = (
            select(Property)
            .join(PropertyIdentifier, Property.id == PropertyIdentifier.property_id)
            .where(func.upper(PropertyIdentifier.identifier_value) == identifier_value.strip().upper())
        )

        if identifier_type:
            stmt = stmt.where(PropertyIdentifier.identifier_type == identifier_type.strip().upper())

        stmt = stmt.options(
            selectinload(Property.identifiers),
            selectinload(Property.subdivisions),
        ).distinct()

        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def list_properties(
        self,
        state_code: Optional[str] = None,
        district: Optional[str] = None,
        village: Optional[str] = None,
        survey_no: Optional[str] = None,
        skip: int = 0,
        limit: int = 20,
    ) -> Tuple[List[Property], int]:
        """Fetch paginated properties with optional geographic filters."""
        base_query = select(Property)
        count_query = select(func.count(Property.id))

        filters = []
        if state_code:
            filters.append(func.upper(Property.state_code) == state_code.strip().upper())
        if district:
            filters.append(func.upper(Property.district_name).ilike(f"%{district.strip()}%"))
        if village:
            filters.append(
                (func.upper(Property.village_name).ilike(f"%{village.strip()}%"))
                | (Property.village_code == village.strip())
            )
        if survey_no:
            filters.append(Property.survey_number == survey_no.strip())

        if filters:
            base_query = base_query.where(*filters)
            count_query = count_query.where(*filters)

        # Count total
        count_result = await self.session.execute(count_query)
        total = count_result.scalar() or 0

        # Fetch items
        stmt = (
            base_query.options(selectinload(Property.identifiers))
            .order_by(Property.created_at.desc(), Property.id.desc())
            .offset(skip)
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        items = list(result.scalars().all())

        return items, total

    async def create_property(self, property_entity: Property) -> Property:
        """Persist a property entity with idempotent duplicate handling.

        If a race condition occurs on unique `normalized_parcel_id`, catches
        IntegrityError and returns the existing parcel.
        """
        try:
            async with self.session.begin_nested():
                self.session.add(property_entity)
                await self.session.flush()
            # Reload with selectin relationships to prevent MissingGreenlet on serialization
            loaded = await self.get_by_id(property_entity.id)
            return loaded or property_entity
        except IntegrityError:
            # Race condition / duplicate: fetch existing
            existing = await self.get_by_normalized_id(property_entity.normalized_parcel_id)
            if existing:
                return existing
            raise

    async def add_identifier_alias(
        self,
        property_id: uuid.UUID,
        identifier_type: str,
        identifier_value: str,
        effective_from_year: Optional[int] = None,
        effective_to_year: Optional[int] = None,
        source_document_id: Optional[uuid.UUID] = None,
        notes: Optional[str] = None,
    ) -> PropertyIdentifier:
        """Create and attach a historical resurvey or alias identifier to a parcel."""
        identifier = PropertyIdentifier(
            property_id=property_id,
            identifier_type=identifier_type.strip().upper(),
            identifier_value=identifier_value.strip().upper(),
            effective_from_year=effective_from_year,
            effective_to_year=effective_to_year,
            source_document_id=source_document_id,
            notes=notes,
        )
        self.session.add(identifier)
        await self.session.flush()
        return identifier

    async def get_aliases(self, property_id: uuid.UUID) -> List[PropertyIdentifier]:
        """Fetch all alias and historical identifiers attached to a parcel."""
        stmt = (
            select(PropertyIdentifier)
            .where(PropertyIdentifier.property_id == property_id)
            .order_by(PropertyIdentifier.created_at.desc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

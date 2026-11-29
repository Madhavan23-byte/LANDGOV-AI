"""
LandGov AI — User and DocumentSource Repositories.

Database query operations for identity management and institutional sources.
"""

from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.document import DocumentSource
from app.models.user import User
from app.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    """Data access repository for User entities."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(User, session)

    async def get_by_username(self, username: str) -> Optional[User]:
        """Fetch user by unique username."""
        stmt = select(User).where(User.username == username)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_by_email(self, email: str) -> Optional[User]:
        """Fetch user by unique email."""
        stmt = select(User).where(User.email == email)
        result = await self.session.execute(stmt)
        return result.scalars().first()


class DocumentSourceRepository(BaseRepository[DocumentSource]):
    """Data access repository for DocumentSource entities."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(DocumentSource, session)

    async def get_by_name(self, source_name: str) -> Optional[DocumentSource]:
        """Fetch document source by name."""
        stmt = select(DocumentSource).where(DocumentSource.source_name == source_name)
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_active_sources(self) -> List[DocumentSource]:
        """Fetch all active institutional sources."""
        stmt = select(DocumentSource).where(DocumentSource.is_active.is_(True))
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

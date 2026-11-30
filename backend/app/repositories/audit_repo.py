"""
LandGov AI — Audit Log Repository.

Provides append-only persistence for administrative, security, and document events.

References:
    - Phase 0: docs/phase-0/database_design.md (Section 3.12)
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (RSK-010)
"""

import uuid
from typing import Any, Dict, List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit import AuditLog
from app.repositories.base import BaseRepository


class AuditLogRepository(BaseRepository[AuditLog]):
    """Append-only audit trail repository."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(AuditLog, session)

    async def log_event(
        self,
        action: str,
        target_entity: str,
        target_entity_id: uuid.UUID,
        actor_user_id: Optional[uuid.UUID] = None,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
        payload_before: Optional[Dict[str, Any]] = None,
        payload_after: Optional[Dict[str, Any]] = None,
    ) -> AuditLog:
        """Create and commit an immutable audit log entry."""
        entry = AuditLog(
            actor_user_id=actor_user_id,
            action=action,
            target_entity=target_entity,
            target_entity_id=target_entity_id,
            ip_address=ip_address,
            user_agent=user_agent,
            payload_before=payload_before,
            payload_after=payload_after,
        )
        self.session.add(entry)
        await self.session.flush()
        return entry

    async def delete(self, entity: AuditLog) -> None:
        """Reject application-level deletion of immutable audit logs."""
        raise PermissionError(
            "AuditLog records are append-only and immutable; deletion is prohibited."
        )

    async def update(self, *args: Any, **kwargs: Any) -> None:
        """Reject application-level mutation of immutable audit logs."""
        raise PermissionError(
            "AuditLog records are append-only and immutable; updates are prohibited."
        )

    async def get_by_target(
        self, target_entity: str, target_entity_id: uuid.UUID
    ) -> List[AuditLog]:
        """Fetch audit trail for a specific entity ordered chronologically."""
        stmt = (
            select(AuditLog)
            .where(
                AuditLog.target_entity == target_entity,
                AuditLog.target_entity_id == target_entity_id,
            )
            .order_by(AuditLog.created_at.asc())
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_by_actor(
        self, actor_user_id: uuid.UUID, limit: int = 50
    ) -> List[AuditLog]:
        """Fetch audit events initiated by a specific user."""
        stmt = (
            select(AuditLog)
            .where(AuditLog.actor_user_id == actor_user_id)
            .order_by(AuditLog.created_at.desc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

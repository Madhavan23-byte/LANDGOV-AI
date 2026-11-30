"""
LandGov AI — AuditLog ORM Model.

Append-only, forensic audit log recording 100% of state-changing operations.

References:
    - Phase 0: docs/phase-0/database_design.md (Section 3.12)
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (RSK-010)
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, Optional

from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    event,
    func,
)
from sqlalchemy.dialects import postgresql
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.user import User


class AuditLog(Base):
    """Append-only audit trail capturing user actions, timestamps, and payload diffs."""

    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    actor_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    action: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )  # DOCUMENT_UPLOADED, FIELD_OVERRIDDEN, ORIGINAL_ACCESSED, REVIEW_SUBMITTED
    target_entity: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
    )  # documents, verified_fields, users, etc.
    target_entity_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        nullable=False,
    )
    ip_address: Mapped[Optional[str]] = mapped_column(
        String(45).with_variant(postgresql.INET, "postgresql"),
        nullable=True,
    )
    user_agent: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )
    payload_before: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON,
        nullable=True,
    )
    payload_after: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    actor: Mapped[Optional["User"]] = relationship(
        "User",
        back_populates="audit_logs",
    )

    __table_args__ = (
        Index("idx_audit_logs_actor", "actor_user_id"),
        Index("idx_audit_logs_target", "target_entity", "target_entity_id"),
        Index("idx_audit_logs_created_at", "created_at"),
    )


@event.listens_for(AuditLog, "before_update")
@event.listens_for(AuditLog, "before_delete")
def _prevent_audit_log_mutation(mapper, connection, target) -> None:
    """Enforce append-only immutability on persisted AuditLog records at ORM level."""
    raise PermissionError(
        "AuditLog records are append-only and immutable; application updates or deletes are prohibited."
    )

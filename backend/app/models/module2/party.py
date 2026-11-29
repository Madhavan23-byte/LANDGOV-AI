"""
LandGov AI — Module 2 CanonicalParty ORM Model.

Implements cross-document identity reconciliation:
- CanonicalParty: Master identity entity grouping historical variations, aliases, and
  multiple appearances of individuals, corporations, or institutions across deeds.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md
    - Phase 1.1 Validation Audit
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.module2.instrument import InstrumentParty
    from app.models.user import User


class CanonicalParty(Base):
    """Canonical party record resolving identities across multiple instruments."""

    __tablename__ = "canonical_parties"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    canonical_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    entity_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="INDIVIDUAL",
    )  # INDIVIDUAL, COMPANY, TRUST, GOVERNMENT_BODY
    pan_masked: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
    )  # e.g., XXXXX1234K
    aadhaar_masked: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
    )  # e.g., XXXX-XXXX-1234
    primary_address: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    # Relationships
    instrument_appearances: Mapped[List["InstrumentParty"]] = relationship(
        "InstrumentParty",
        back_populates="canonical_party",
        lazy="selectin",
    )
    merges_as_survivor: Mapped[List["CanonicalPartyMerge"]] = relationship(
        "CanonicalPartyMerge",
        foreign_keys="CanonicalPartyMerge.surviving_party_id",
        back_populates="surviving_party",
        lazy="selectin",
    )
    merges_as_absorbed: Mapped[List["CanonicalPartyMerge"]] = relationship(
        "CanonicalPartyMerge",
        foreign_keys="CanonicalPartyMerge.absorbed_party_id",
        back_populates="absorbed_party",
        lazy="selectin",
    )

    __table_args__ = (
        Index(
            "idx_canonical_parties_name",
            "canonical_name",
        ),
    )


class CanonicalPartyMerge(Base):
    """Audit and provenance record for merging two canonical party identities with human authorization."""

    __tablename__ = "canonical_party_merges"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    surviving_party_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("canonical_parties.id", ondelete="RESTRICT"),
        nullable=False,
    )
    absorbed_party_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("canonical_parties.id", ondelete="RESTRICT"),
        nullable=False,
    )
    merger_reason: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    evidence_summary: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="PROPOSED",
    )  # PROPOSED, APPROVED, REJECTED, REVERTED
    proposed_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    surviving_party: Mapped["CanonicalParty"] = relationship(
        "CanonicalParty",
        foreign_keys=[surviving_party_id],
        back_populates="merges_as_survivor",
        lazy="selectin",
    )
    absorbed_party: Mapped["CanonicalParty"] = relationship(
        "CanonicalParty",
        foreign_keys=[absorbed_party_id],
        back_populates="merges_as_absorbed",
        lazy="selectin",
    )
    proposed_by: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[proposed_by_user_id],
        lazy="selectin",
    )
    approved_by: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[approved_by_user_id],
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint(
            "surviving_party_id != absorbed_party_id",
            name="ck_party_merge_distinct",
        ),
        Index(
            "idx_party_merge_parties",
            "surviving_party_id",
            "absorbed_party_id",
        ),
        Index(
            "idx_party_merge_status",
            "status",
        ),
    )

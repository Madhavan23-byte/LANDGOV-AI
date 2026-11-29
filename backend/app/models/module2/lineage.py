"""
LandGov AI — Module 2 LineageRelationship ORM Model.

Implements the multi-relational ownership and devolution graph:
- LineageRelationship: Proposed vs. accepted relationship hypotheses between parties and
  transactions, supporting alternative interpretation branches, cycles, and co-ownership.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.7)
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.module2.instrument import InstrumentParty
    from app.models.module2.property import Property
    from app.models.module2.transaction import RecordedTransaction
    from app.models.user import User


class LineageRelationship(Base):
    """Proposed or reviewed relationship link between parties and transactions."""

    __tablename__ = "lineage_relationships"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("properties.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_party_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("instrument_parties.id", ondelete="RESTRICT"),
        nullable=False,
    )
    target_party_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("instrument_parties.id", ondelete="RESTRICT"),
        nullable=False,
    )
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("recorded_transactions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    relationship_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )  # TITLE_TRANSFER, CO_OWNERSHIP_SHARE, INTESTATE_DEVOLUTION, TESTAMENTARY_DEVISE, MORTGAGE_CHARGE, MORTGAGE_RELEASE, COMPETING_CLAIM
    hypothesis_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="PROPOSED",
    )  # PROPOSED, ACCEPTED, REJECTED, DISPUTED, ALTERNATIVE
    interpretation_branch_id: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="MAIN",
    )  # MAIN, BRANCH_A, BRANCH_B
    confidence_score: Mapped[Decimal] = mapped_column(
        Numeric(3, 2),
        nullable=False,
        default=Decimal("1.00"),
    )
    is_gap_bridge: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )
    reviewer_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    reviewer_notes: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    property: Mapped["Property"] = relationship(
        "Property",
        back_populates="lineage_relationships",
        lazy="selectin",
    )
    source_party: Mapped["InstrumentParty"] = relationship(
        "InstrumentParty",
        foreign_keys=[source_party_id],
        lazy="selectin",
    )
    target_party: Mapped["InstrumentParty"] = relationship(
        "InstrumentParty",
        foreign_keys=[target_party_id],
        lazy="selectin",
    )
    transaction: Mapped["RecordedTransaction"] = relationship(
        "RecordedTransaction",
        back_populates="lineage_relationships",
        lazy="selectin",
    )
    reviewer: Mapped[Optional["User"]] = relationship(
        "User",
        lazy="selectin",
    )

    __table_args__ = (
        UniqueConstraint(
            "property_id",
            "source_party_id",
            "target_party_id",
            "transaction_id",
            "relationship_type",
            "interpretation_branch_id",
            name="uq_lineage_rel_edge",
        ),
        CheckConstraint(
            "confidence_score >= 0.0 AND confidence_score <= 1.0",
            name="ck_rel_confidence_score",
        ),
        Index(
            "idx_lineage_rel_parties",
            "source_party_id",
            "target_party_id",
        ),
        Index(
            "idx_lineage_rel_property_status",
            "property_id",
            "hypothesis_status",
        ),
        Index(
            "idx_lineage_rel_branch",
            "property_id",
            "interpretation_branch_id",
        ),
    )

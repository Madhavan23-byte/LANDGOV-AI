"""
LandGov AI — Module 2 ReconciliationRecord ORM Model.

Implements cross-record verification between deeds, revenue registers, and field surveys:
- ReconciliationRecord: Detects, categorizes, and tracks discrepancies across registered
  instruments, Patta/Khatauni mutations, and survey boundary extents.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.9)
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.module2.instrument import LegalInstrument
    from app.models.module2.property import Property
    from app.models.user import User


class ReconciliationRecord(Base):
    """Discrepancy finding across registered deeds, revenue records, and surveys."""

    __tablename__ = "reconciliation_records"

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
    reconciliation_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )  # DEED_VS_REVENUE_PATTA, DEED_VS_SURVEY_EXTENT, BOUNDARY_DRIFT, UNMUTATED_TRANSFER, LINEAGE_GAP
    discrepancy_category: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )  # OWNER_MISMATCH, EXTENT_VARIANCE, SURVEY_NO_DISPARITY, MISSING_MUTATION, RIVAL_CLAIM
    severity: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )  # CRITICAL, HIGH, MEDIUM, LOW
    status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="UNRESOLVED",
    )  # UNRESOLVED, EXPLAINED, RESOLVED, WAIVED
    legal_instrument_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("legal_instruments.id", ondelete="RESTRICT"),
        nullable=True,
    )
    revenue_document_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("documents.id", ondelete="RESTRICT"),
        nullable=True,
    )
    registered_value: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    revenue_value: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    variance_percentage: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(5, 2),
        nullable=True,
    )
    legal_implication: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    explanation: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    resolved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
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
        back_populates="reconciliation_records",
        lazy="selectin",
    )
    legal_instrument: Mapped[Optional["LegalInstrument"]] = relationship(
        "LegalInstrument",
        lazy="selectin",
    )
    revenue_document: Mapped[Optional["Document"]] = relationship(
        "Document",
        lazy="selectin",
    )
    resolved_by: Mapped[Optional["User"]] = relationship(
        "User",
        lazy="selectin",
    )

    __table_args__ = (
        Index(
            "idx_reconciliation_prop_status",
            "property_id",
            "status",
            "severity",
        ),
    )

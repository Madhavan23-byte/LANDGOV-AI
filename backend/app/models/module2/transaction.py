"""
LandGov AI — Module 2 RecordedTransaction ORM Model.

Implements the substantive legal event tier:
- RecordedTransaction: Disambiguates substantive legal acts (Sales, Mortgages, Gifts,
  Partitions, Settlements, Attachments, Releases) from simple ownership transfers.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.6)
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.module2.encumbrance import EncumbranceRecord
    from app.models.module2.instrument import LegalInstrument
    from app.models.module2.lineage import LineageRelationship
    from app.models.module2.property import Property


class RecordedTransaction(Base):
    """Substantive legal act recorded in or evidenced by an instrument."""

    __tablename__ = "recorded_transactions"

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
    legal_instrument_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("legal_instruments.id", ondelete="RESTRICT"),
        nullable=False,
    )
    transaction_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )  # CONVEYANCE_SALE, GIFT_TRANSFER, PARTITION_ALLOCATION, FAMILY_SETTLEMENT, MORTGAGE_CREATION, MORTGAGE_DISCHARGE_RELEASE, LEASE_GRANT, TESTAMENTARY_DEVISE, INTESTATE_SUCCESSION, COURT_ATTACHMENT, LIS_PENDENS_NOTICE, REVENUE_MUTATION
    transaction_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )
    primary_executant_ids: Mapped[List[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )  # List of InstrumentParty UUID strings
    primary_claimant_ids: Mapped[List[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )  # List of InstrumentParty UUID strings
    share_affected: Mapped[Decimal] = mapped_column(
        Numeric(5, 4),
        nullable=False,
        default=Decimal("1.0000"),
    )
    consideration_amount: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )
    transaction_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="EFFECTIVE",
    )  # EFFECTIVE, DISCHARGED, DISPUTED, VOID_OR_UNREGISTERED
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    property: Mapped["Property"] = relationship(
        "Property",
        back_populates="recorded_transactions",
        lazy="selectin",
    )
    legal_instrument: Mapped["LegalInstrument"] = relationship(
        "LegalInstrument",
        back_populates="recorded_transactions",
        lazy="selectin",
    )
    lineage_relationships: Mapped[List["LineageRelationship"]] = relationship(
        "LineageRelationship",
        back_populates="transaction",
        lazy="selectin",
    )
    originated_encumbrances: Mapped[List["EncumbranceRecord"]] = relationship(
        "EncumbranceRecord",
        foreign_keys="EncumbranceRecord.originating_transaction_id",
        back_populates="originating_transaction",
        lazy="selectin",
    )
    discharged_encumbrances: Mapped[List["EncumbranceRecord"]] = relationship(
        "EncumbranceRecord",
        foreign_keys="EncumbranceRecord.discharge_transaction_id",
        back_populates="discharge_transaction",
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint(
            "share_affected > 0 AND share_affected <= 1.0",
            name="ck_tx_share_affected",
        ),
        CheckConstraint(
            "consideration_amount IS NULL OR consideration_amount >= 0",
            name="ck_tx_consideration_positive",
        ),
        Index(
            "idx_recorded_tx_property_date",
            "property_id",
            "transaction_date",
        ),
        Index(
            "idx_recorded_tx_type",
            "transaction_type",
        ),
    )

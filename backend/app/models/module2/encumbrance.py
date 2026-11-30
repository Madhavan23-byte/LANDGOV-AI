"""
LandGov AI — Module 2 EncumbranceRecord ORM Model.

Implements the financial, statutory, and judicial charge tracking tier:
- EncumbranceRecord: Correlates originating mortgage charges with subsequent discharge
  instruments or receipts, tracking active vs. discharged liabilities.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.8)
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, List, Optional

from sqlalchemy import (
    CheckConstraint,
    Date,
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
    from app.models.document import Document
    from app.models.module2.property import Property
    from app.models.module2.transaction import RecordedTransaction


class EncumbranceRecord(Base):
    """Financial, statutory, or judicial charge registered against property."""

    __tablename__ = "encumbrance_records"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    property_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("properties.id", ondelete="RESTRICT"),
        nullable=True,
    )
    ec_source_document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("documents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    ec_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
    )  # FORM_15, FORM_16
    search_period_start: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )
    search_period_end: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )
    originating_transaction_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("recorded_transactions.id", ondelete="RESTRICT"),
        nullable=True,
    )
    charge_nature: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )  # MORTGAGE_SIMPLE, MODTD, LEASEHOLD_BURDEN, LIS_PENDENS, COURT_ATTACHMENT, STATUTORY_CHARGE
    charge_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="ACTIVE",
    )  # ACTIVE, PARTIALLY_DISCHARGED, DISCHARGED, DISPUTED, UNMATCHED
    claimant_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    encumbered_amount: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )
    released_amount: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )
    remaining_amount: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )
    discharge_transaction_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("recorded_transactions.id", ondelete="SET NULL"),
        nullable=True,
    )
    discharge_date: Mapped[Optional[date]] = mapped_column(
        Date,
        nullable=True,
    )
    notes: Mapped[Optional[str]] = mapped_column(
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
    property: Mapped[Optional["Property"]] = relationship(
        "Property",
        back_populates="encumbrance_records",
        lazy="selectin",
    )
    ec_source_document: Mapped["Document"] = relationship(
        "Document",
        lazy="selectin",
    )
    originating_transaction: Mapped[Optional["RecordedTransaction"]] = relationship(
        "RecordedTransaction",
        foreign_keys=[originating_transaction_id],
        back_populates="originated_encumbrances",
        lazy="selectin",
    )
    discharge_transaction: Mapped[Optional["RecordedTransaction"]] = relationship(
        "RecordedTransaction",
        foreign_keys=[discharge_transaction_id],
        back_populates="discharged_encumbrances",
        lazy="selectin",
    )
    encumbrance_properties: Mapped[List["EncumbranceProperty"]] = relationship(
        "EncumbranceProperty",
        back_populates="encumbrance_record",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint(
            "search_period_start <= search_period_end",
            name="ck_ec_search_period",
        ),
        CheckConstraint(
            "encumbered_amount IS NULL OR encumbered_amount >= 0",
            name="ck_ec_amount_positive",
        ),
        CheckConstraint(
            "(released_amount IS NULL OR released_amount >= 0) AND (remaining_amount IS NULL OR remaining_amount >= 0)",
            name="ck_ec_amounts_positive",
        ),
        CheckConstraint(
            "released_amount IS NULL OR encumbered_amount IS NULL OR released_amount <= encumbered_amount",
            name="ck_ec_released_le_total",
        ),
        CheckConstraint(
            "encumbered_amount IS NULL OR released_amount IS NULL OR remaining_amount IS NULL OR (encumbered_amount = released_amount + remaining_amount)",
            name="ck_ec_amount_balance",
        ),
        Index(
            "idx_encumbrance_prop_status",
            "property_id",
            "charge_status",
        ),
        Index(
            "idx_encumbrance_period",
            "property_id",
            "search_period_start",
            "search_period_end",
        ),
    )


class EncumbranceProperty(Base):
    """Junction mapping multi-property mortgages and tracking parcel-specific releases."""

    __tablename__ = "encumbrance_properties"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    encumbrance_record_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("encumbrance_records.id", ondelete="CASCADE"),
        nullable=False,
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("properties.id", ondelete="RESTRICT"),
        nullable=False,
    )
    parcel_charge_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="ENCUMBERED",
    )  # ENCUMBERED, PARTIALLY_RELEASED, RELEASED
    allocated_amount: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )
    release_transaction_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("recorded_transactions.id", ondelete="SET NULL"),
        nullable=True,
    )
    release_date: Mapped[Optional[date]] = mapped_column(
        Date,
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    encumbrance_record: Mapped["EncumbranceRecord"] = relationship(
        "EncumbranceRecord",
        back_populates="encumbrance_properties",
        lazy="selectin",
    )
    property: Mapped["Property"] = relationship(
        "Property",
        back_populates="encumbrance_properties",
        lazy="selectin",
    )
    release_transaction: Mapped[Optional["RecordedTransaction"]] = relationship(
        "RecordedTransaction",
        lazy="selectin",
    )

    __table_args__ = (
        UniqueConstraint(
            "encumbrance_record_id",
            "property_id",
            name="uq_encumbrance_properties_enc_prop",
        ),
        CheckConstraint(
            "allocated_amount IS NULL OR allocated_amount >= 0",
            name="ck_enc_prop_allocated_amount",
        ),
        Index(
            "idx_enc_prop_encumbrance",
            "encumbrance_record_id",
        ),
        Index(
            "idx_enc_prop_property",
            "property_id",
        ),
        Index(
            "idx_enc_prop_status",
            "property_id",
            "parcel_charge_status",
        ),
    )

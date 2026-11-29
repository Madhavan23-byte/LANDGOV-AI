"""
LandGov AI — Module 2 LegalInstrument, InstrumentParty, PropertySchedule, and InstrumentProperty ORM Models.

Implements the formal documentary and statutory execution tier:
- LegalInstrument: Registered and statutory instruments (Sale, Gift, Partition, Mortgage, etc.).
- InstrumentProperty: Many-to-many junction mapping deeds covering multiple property parcels.
- InstrumentParty: Named parties linked to canonical identities with masked PII.
- PropertySchedule: Multi-schedule parcel descriptions (Schedule A, B, Item 1, 2) and boundaries.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Sections 4.3, 4.4, 4.5)
    - Phase 1.1 Validation Audit
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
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
    from app.models.module2.party import CanonicalParty
    from app.models.module2.property import Property
    from app.models.module2.transaction import RecordedTransaction
    from app.models.user import User


class LegalInstrument(Base):
    """Registered instrument or statutory title document affecting property."""

    __tablename__ = "legal_instruments"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    property_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("properties.id", ondelete="RESTRICT"),
        nullable=True,
    )  # Optional primary property link; multi-parcel deeds link via instrument_properties
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("documents.id", ondelete="RESTRICT"),
        nullable=False,
    )
    instrument_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )  # SALE_DEED, GIFT_DEED, PARTITION_DEED, SETTLEMENT_DEED, MORTGAGE_DEED, RECONVEYANCE_DEED, RELEASE_DEED, WILL, LEASE_DEED, PATTA_PASSBOOK, COURT_DECREE, ENCUMBRANCE_CERTIFICATE
    registration_status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default="REGISTERED",
    )  # REGISTERED, UNREGISTERED_CONTRACT, STATUTORY_EXEMPT_SEC17_2
    document_number: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    book_number: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="1",
    )
    sro_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    sro_code: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
    )
    execution_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )
    registration_date: Mapped[Optional[date]] = mapped_column(
        Date,
        nullable=True,
    )
    consideration_amount: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )
    market_value: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )
    stamp_duty_paid: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(14, 2),
        nullable=True,
    )
    recitals_summary: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    is_verified: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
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
        back_populates="legal_instruments",
        lazy="selectin",
    )
    document: Mapped["Document"] = relationship(
        "Document",
        lazy="selectin",
    )
    parties: Mapped[List["InstrumentParty"]] = relationship(
        "InstrumentParty",
        back_populates="legal_instrument",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    schedules: Mapped[List["PropertySchedule"]] = relationship(
        "PropertySchedule",
        back_populates="legal_instrument",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    instrument_properties: Mapped[List["InstrumentProperty"]] = relationship(
        "InstrumentProperty",
        back_populates="legal_instrument",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    recorded_transactions: Mapped[List["RecordedTransaction"]] = relationship(
        "RecordedTransaction",
        back_populates="legal_instrument",
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint(
            "registration_date IS NULL OR registration_date >= execution_date",
            name="ck_legal_instruments_dates",
        ),
        CheckConstraint(
            "consideration_amount IS NULL OR consideration_amount >= 0",
            name="ck_legal_instruments_consideration",
        ),
        UniqueConstraint(
            "document_number",
            "sro_name",
            "execution_date",
            name="uq_legal_instruments_doc_sro",
        ),
        Index(
            "idx_legal_instruments_property",
            "property_id",
            "execution_date",
        ),
        Index(
            "idx_legal_instruments_document_id",
            "document_id",
        ),
    )


class InstrumentProperty(Base):
    """Many-to-many junction mapping deeds that convey or mortgage multiple property parcels."""

    __tablename__ = "instrument_properties"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    legal_instrument_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("legal_instruments.id", ondelete="CASCADE"),
        nullable=False,
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("properties.id", ondelete="RESTRICT"),
        nullable=False,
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

    # Relationships
    legal_instrument: Mapped["LegalInstrument"] = relationship(
        "LegalInstrument",
        back_populates="instrument_properties",
        lazy="selectin",
    )
    property: Mapped["Property"] = relationship(
        "Property",
        lazy="selectin",
    )

    __table_args__ = (
        UniqueConstraint(
            "legal_instrument_id",
            "property_id",
            name="uq_instrument_properties_inst_prop",
        ),
        Index(
            "idx_instrument_properties_pair",
            "legal_instrument_id",
            "property_id",
        ),
    )


class InstrumentParty(Base):
    """Named executing, receiving, and claiming parties in the legal instrument."""

    __tablename__ = "instrument_parties"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    legal_instrument_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("legal_instruments.id", ondelete="CASCADE"),
        nullable=False,
    )
    canonical_party_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("canonical_parties.id", ondelete="SET NULL"),
        nullable=True,
    )  # Cross-document resolved identity
    canonical_match_status: Mapped[str] = mapped_column(
        String(30),
        nullable=False,
        default="UNLINKED",
    )  # UNLINKED, PROPOSED, CONFIRMED, REJECTED, DISPUTED
    canonical_match_basis: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
    )  # GOVERNMENT_ID_MATCH, RECITAL_ROOT_MATCH, PARENTAGE_GEO_CLUSTER, MANUAL_REVIEW, NAME_ALIAS_MATCH
    canonical_confidence_score: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(3, 2),
        nullable=True,
    )  # 0.00 to 1.00
    canonical_reviewed_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    canonical_reviewed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    canonical_review_notes: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    party_role: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )  # VENDOR, VENDEE, DONOR, DONEE, MORTGAGOR, MORTGAGEE, SETTLOR, SETTLEE, RELEASOR, RELEASEE, LESSOR, LESSEE, TESTATOR, BENEFICIARY, PATTADAR, DECREE_HOLDER, JUDGMENT_DEBTOR, GPA_HOLDER, CLAIMANT
    party_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
    )
    full_name: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
    )
    alias_names: Mapped[List[str]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    relation_type: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
    )  # S/O, D/O, W/O, C/O
    relative_name: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )
    address: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
    )
    id_proof_type: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
    )  # PAN, AADHAAR_MASKED, VOTER_ID, PASSPORT
    id_proof_masked: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
    )  # XXXX-XXXX-1234
    is_minor: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
    )
    guardian_name: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )
    share_fraction: Mapped[Decimal] = mapped_column(
        Numeric(5, 4),
        nullable=False,
        default=Decimal("1.0000"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    legal_instrument: Mapped["LegalInstrument"] = relationship(
        "LegalInstrument",
        back_populates="parties",
        lazy="selectin",
    )
    canonical_party: Mapped[Optional["CanonicalParty"]] = relationship(
        "CanonicalParty",
        back_populates="instrument_appearances",
        lazy="selectin",
    )
    canonical_reviewer: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[canonical_reviewed_by_user_id],
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint(
            "share_fraction > 0 AND share_fraction <= 1.0",
            name="ck_party_share_fraction",
        ),
        CheckConstraint(
            "canonical_confidence_score IS NULL OR (canonical_confidence_score >= 0.0 AND canonical_confidence_score <= 1.0)",
            name="ck_party_canonical_confidence",
        ),
        Index(
            "idx_instrument_parties_role",
            "legal_instrument_id",
            "party_role",
        ),
        Index(
            "idx_instrument_parties_name",
            "full_name",
        ),
        Index(
            "idx_instrument_parties_canonical",
            "canonical_party_id",
        ),
        Index(
            "idx_instrument_parties_canonical_match",
            "canonical_party_id",
            "canonical_match_status",
        ),
    )


class PropertySchedule(Base):
    """Physical boundaries and standardized measurements stated in the instrument."""

    __tablename__ = "property_schedules"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    legal_instrument_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("legal_instruments.id", ondelete="CASCADE"),
        nullable=False,
    )
    schedule_designation: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="A",
    )  # e.g., 'A', 'B', 'C', 'ITEM_1', 'ITEM_2'
    property_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("properties.id", ondelete="SET NULL"),
        nullable=True,
    )  # Directly link this schedule to a specific physical parcel
    extent_stated: Mapped[Decimal] = mapped_column(
        Numeric(14, 4),
        nullable=False,
    )
    unit_of_measure: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )  # ACRES_CENTS, SQ_FT, HECTARES_ARES, GUNTHAS, BIGHAS
    extent_sq_meters: Mapped[Decimal] = mapped_column(
        Numeric(14, 4),
        nullable=False,
    )
    north_boundary: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    south_boundary: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    east_boundary: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    west_boundary: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    linear_measurements: Mapped[Dict[str, Any]] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    # Relationships
    legal_instrument: Mapped["LegalInstrument"] = relationship(
        "LegalInstrument",
        back_populates="schedules",
        lazy="selectin",
    )
    property: Mapped[Optional["Property"]] = relationship(
        "Property",
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint(
            "extent_stated > 0 AND extent_sq_meters > 0",
            name="ck_schedule_extent_positive",
        ),
        UniqueConstraint(
            "legal_instrument_id",
            "schedule_designation",
            name="uq_schedule_instrument_designation",
        ),
        Index(
            "idx_property_schedules_property_id",
            "property_id",
        ),
    )

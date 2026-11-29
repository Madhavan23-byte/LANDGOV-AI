"""
LandGov AI — Module 2 Property and PropertyIdentifier ORM Models.

Implements the physical and cadastral land parcel core:
- Property: Master normalized parcel entity with LGD geo-hierarchy.
- PropertyIdentifier: Historical, resurvey, town survey, and Khasra alias mappings.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Sections 4.1, 4.2)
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
    from app.models.module2.encumbrance import EncumbranceProperty, EncumbranceRecord
    from app.models.module2.instrument import LegalInstrument
    from app.models.module2.lineage import LineageRelationship
    from app.models.module2.reconciliation import ReconciliationRecord
    from app.models.module2.title_report import TitleExaminationReport
    from app.models.module2.transaction import RecordedTransaction


class Property(Base):
    """Master cadastral / physical land parcel entity."""

    __tablename__ = "properties"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    state_code: Mapped[str] = mapped_column(
        String(10),
        nullable=False,
    )  # e.g., IN-TN, IN-UP
    district_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    taluk_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    village_code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )  # LGD / Census village code
    village_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    survey_number: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )
    subdivision_number: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
    )
    normalized_parcel_id: Mapped[str] = mapped_column(
        String(120),
        unique=True,
        nullable=False,
    )  # Composite: STATE:DIST:TALUK:VILL:SURVEY:SUBDIV
    total_extent_sq_meters: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(14, 4),
        nullable=True,
    )
    current_land_use: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="AGRICULTURAL",
    )  # AGRICULTURAL, RESIDENTIAL, COMMERCIAL, INDUSTRIAL
    parent_property_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("properties.id", ondelete="SET NULL"),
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
    identifiers: Mapped[List["PropertyIdentifier"]] = relationship(
        "PropertyIdentifier",
        back_populates="property",
        cascade="all, delete-orphan",
        lazy="selectin",
    )
    legal_instruments: Mapped[List["LegalInstrument"]] = relationship(
        "LegalInstrument",
        back_populates="property",
        lazy="selectin",
    )
    recorded_transactions: Mapped[List["RecordedTransaction"]] = relationship(
        "RecordedTransaction",
        back_populates="property",
        lazy="selectin",
    )
    lineage_relationships: Mapped[List["LineageRelationship"]] = relationship(
        "LineageRelationship",
        back_populates="property",
        lazy="selectin",
    )
    encumbrance_records: Mapped[List["EncumbranceRecord"]] = relationship(
        "EncumbranceRecord",
        back_populates="property",
        lazy="selectin",
    )
    encumbrance_properties: Mapped[List["EncumbranceProperty"]] = relationship(
        "EncumbranceProperty",
        back_populates="property",
        lazy="selectin",
    )
    reconciliation_records: Mapped[List["ReconciliationRecord"]] = relationship(
        "ReconciliationRecord",
        back_populates="property",
        lazy="selectin",
    )
    parent_property: Mapped[Optional["Property"]] = relationship(
        "Property",
        remote_side="Property.id",
        back_populates="subdivisions",
        lazy="selectin",
    )
    subdivisions: Mapped[List["Property"]] = relationship(
        "Property",
        back_populates="parent_property",
        lazy="selectin",
    )
    title_reports: Mapped[List["TitleExaminationReport"]] = relationship(
        "TitleExaminationReport",
        back_populates="property",
        lazy="selectin",
    )
    parent_lineage_transitions: Mapped[List["PropertyLineageTransition"]] = relationship(
        "PropertyLineageTransition",
        foreign_keys="PropertyLineageTransition.child_property_id",
        back_populates="child_property",
        lazy="selectin",
    )
    child_lineage_transitions: Mapped[List["PropertyLineageTransition"]] = relationship(
        "PropertyLineageTransition",
        foreign_keys="PropertyLineageTransition.parent_property_id",
        back_populates="parent_property",
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint(
            "total_extent_sq_meters IS NULL OR total_extent_sq_meters > 0",
            name="ck_properties_extent_positive",
        ),
        Index(
            "idx_properties_location_survey",
            "state_code",
            "district_name",
            "taluk_name",
            "village_code",
            "survey_number",
        ),
    )


class PropertyIdentifier(Base):
    """Historical, re-survey, and alias identifiers maintaining continuity."""

    __tablename__ = "property_identifiers"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    property_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("properties.id", ondelete="CASCADE"),
        nullable=False,
    )
    identifier_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )  # OLD_SURVEY_NO, RESURVEY_NO, TOWN_SURVEY_NO, KHASRA_NO, PAIMASH_NO
    identifier_value: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
    )
    effective_from_year: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
    )
    effective_to_year: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
    )
    source_document_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("documents.id", ondelete="RESTRICT"),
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

    # Relationships
    property: Mapped["Property"] = relationship(
        "Property",
        back_populates="identifiers",
        lazy="selectin",
    )
    source_document: Mapped[Optional["Document"]] = relationship(
        "Document",
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint(
            "effective_from_year IS NULL OR effective_to_year IS NULL OR effective_from_year <= effective_to_year",
            name="ck_prop_id_years",
        ),
        Index(
            "idx_prop_identifiers_value",
            "identifier_type",
            "identifier_value",
        ),
        Index(
            "idx_prop_identifiers_property_id",
            "property_id",
        ),
    )


class PropertyLineageTransition(Base):
    """Cadastral lineage transition tracking parcel splits, multi-parent mergers, and resurveys."""

    __tablename__ = "property_lineage_transitions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        primary_key=True,
        default=uuid.uuid4,
    )
    parent_property_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("properties.id", ondelete="RESTRICT"),
        nullable=False,
    )
    child_property_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("properties.id", ondelete="RESTRICT"),
        nullable=False,
    )
    transition_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
    )  # SUBDIVISION_SPLIT, MERGER_AMALGAMATION, RESURVEY_RENUMBERING, PARTITION_ALLOTMENT
    effective_date: Mapped[Optional[date]] = mapped_column(
        Date,
        nullable=True,
    )
    order_reference_number: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
    )
    source_document_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("documents.id", ondelete="RESTRICT"),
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

    # Relationships
    parent_property: Mapped["Property"] = relationship(
        "Property",
        foreign_keys=[parent_property_id],
        back_populates="child_lineage_transitions",
        lazy="selectin",
    )
    child_property: Mapped["Property"] = relationship(
        "Property",
        foreign_keys=[child_property_id],
        back_populates="parent_lineage_transitions",
        lazy="selectin",
    )
    source_document: Mapped[Optional["Document"]] = relationship(
        "Document",
        lazy="selectin",
    )

    __table_args__ = (
        UniqueConstraint(
            "parent_property_id",
            "child_property_id",
            "transition_type",
            name="uq_prop_lineage_transition",
        ),
        CheckConstraint(
            "parent_property_id != child_property_id",
            name="ck_lineage_no_self_parent",
        ),
        Index(
            "idx_lineage_trans_parent",
            "parent_property_id",
        ),
        Index(
            "idx_lineage_trans_child",
            "child_property_id",
        ),
    )

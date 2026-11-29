"""
LandGov AI — Module 2 TitleExaminationReport ORM Model.

Implements statutory title search and evidence-based examination reporting:
- TitleExaminationReport: Stores auditable title search summaries, examined records coverage,
  explicit scope limitations, and evidence-based analytical classifications.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.10)
"""

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.module2.property import Property
    from app.models.user import User


class TitleExaminationReport(Base):
    """Auditable title search and evidence-based examination report."""

    __tablename__ = "title_examination_reports"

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
    report_reference_no: Mapped[str] = mapped_column(
        String(100),
        unique=True,
        nullable=False,
    )  # TSR-YYYY-MM-XXXXX
    search_period_years: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=30,
    )
    search_start_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )
    search_end_date: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )
    analytical_classification: Mapped[str] = mapped_column(
        String(60),
        nullable=False,
    )  # NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS, POTENTIAL_ISSUES_REQUIRING_REVIEW, SIGNIFICANT_DOCUMENTARY_DISCREPANCIES, INSUFFICIENT_EVIDENCE, UNRESOLVED_CONFLICTS
    title_integrity_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )  # 0 to 100
    examined_records_coverage: Mapped[Dict[str, Any]] = mapped_column(
        JSON,
        nullable=False,
    )  # Coverage metadata: counts, types, search span, unexamined gaps
    examination_limitations: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )  # Explicit scope boundaries and unexamined areas
    red_flags: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    current_presumptive_owners: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSON,
        default=list,
        nullable=False,
    )
    active_encumbrances_summary: Mapped[Dict[str, Any]] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
    )
    reconciliation_summary: Mapped[Dict[str, Any]] = mapped_column(
        JSON,
        default=dict,
        nullable=False,
    )
    statutory_disclaimers: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )
    prepared_by_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
        nullable=False,
    )
    approved_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid,
        ForeignKey("users.id", ondelete="RESTRICT"),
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
    property: Mapped["Property"] = relationship(
        "Property",
        back_populates="title_reports",
        lazy="selectin",
    )
    prepared_by: Mapped["User"] = relationship(
        "User",
        foreign_keys=[prepared_by_user_id],
        lazy="selectin",
    )
    approved_by: Mapped[Optional["User"]] = relationship(
        "User",
        foreign_keys=[approved_by_user_id],
        lazy="selectin",
    )

    __table_args__ = (
        CheckConstraint(
            "title_integrity_index >= 0 AND title_integrity_index <= 100",
            name="ck_report_integrity_index",
        ),
        CheckConstraint(
            "search_start_date <= search_end_date",
            name="ck_report_search_period",
        ),
        Index(
            "idx_title_reports_property",
            "property_id",
            "created_at",
        ),
    )

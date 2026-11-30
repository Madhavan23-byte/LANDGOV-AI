"""
LandGov AI — Module 2 TitleReportRepository.

Data access repository for TitleExaminationReport persistence and querying:
- Auditable report record persistence and retrieval
- Multi-report parcel history and latest assessment tracking
- Unique reference number generation (TSR-YYYY-MM-XXXXX)
- Concurrency row-locking for supervisory approval workflows
"""

import datetime
import uuid
from typing import List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.module2.title_report import TitleExaminationReport
from app.repositories.base import BaseRepository


class TitleReportRepository(BaseRepository[TitleExaminationReport]):
    """Data access repository for TitleExaminationReport entities."""

    def __init__(self, session: AsyncSession) -> None:
        super().__init__(TitleExaminationReport, session)

    async def create_report(
        self, report: TitleExaminationReport
    ) -> TitleExaminationReport:
        """Persist a new TitleExaminationReport entity."""
        self.session.add(report)
        await self.session.flush()
        return report

    async def get_by_id(
        self, report_id: uuid.UUID, for_update: bool = False
    ) -> Optional[TitleExaminationReport]:
        """Fetch a single TitleExaminationReport by UUID, optionally with row lock."""
        stmt = (
            select(TitleExaminationReport)
            .where(TitleExaminationReport.id == report_id)
            .options(
                selectinload(TitleExaminationReport.property),
                selectinload(TitleExaminationReport.prepared_by),
                selectinload(TitleExaminationReport.approved_by),
            )
        )
        if for_update:
            stmt = stmt.with_for_update()
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_by_reference_no(
        self, reference_no: str
    ) -> Optional[TitleExaminationReport]:
        """Fetch a report by its unique audit reference number."""
        stmt = (
            select(TitleExaminationReport)
            .where(TitleExaminationReport.report_reference_no == reference_no.strip())
            .options(
                selectinload(TitleExaminationReport.property),
                selectinload(TitleExaminationReport.prepared_by),
                selectinload(TitleExaminationReport.approved_by),
            )
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def get_by_property_id(
        self, property_id: uuid.UUID, limit: int = 50, offset: int = 0
    ) -> List[TitleExaminationReport]:
        """Fetch all reports generated for a property parcel, ordered newest first."""
        stmt = (
            select(TitleExaminationReport)
            .where(TitleExaminationReport.property_id == property_id)
            .options(
                selectinload(TitleExaminationReport.property),
                selectinload(TitleExaminationReport.prepared_by),
                selectinload(TitleExaminationReport.approved_by),
            )
            .order_by(
                TitleExaminationReport.created_at.desc(),
                TitleExaminationReport.id.desc(),
            )
            .limit(limit)
            .offset(offset)
        )
        result = await self.session.execute(stmt)
        return list(result.scalars().all())

    async def get_latest_for_property(
        self, property_id: uuid.UUID
    ) -> Optional[TitleExaminationReport]:
        """Fetch the most recent TitleExaminationReport for a parcel."""
        stmt = (
            select(TitleExaminationReport)
            .where(TitleExaminationReport.property_id == property_id)
            .options(
                selectinload(TitleExaminationReport.property),
                selectinload(TitleExaminationReport.prepared_by),
                selectinload(TitleExaminationReport.approved_by),
            )
            .order_by(TitleExaminationReport.created_at.desc())
            .limit(1)
        )
        result = await self.session.execute(stmt)
        return result.scalars().first()

    async def generate_reference_number(self, attempt: int = 0) -> str:
        """
        Generate a unique, sequential audit reference number: TSR-YYYY-MM-XXXXX.
        Counts existing reports in current month to format a clean 5-digit sequence,
        appending short random hex if duplicate collision arises or on retry attempt.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        prefix = f"TSR-{now.year}-{now.month:02d}-"

        # If on retry attempt, directly append randomized entropy to avoid repeated collisions
        if attempt > 0:
            entropy = uuid.uuid4().hex[:5].upper()
            return f"{prefix}{entropy}"

        # Count existing reports for this year and month
        stmt = select(func.count(TitleExaminationReport.id)).where(
            TitleExaminationReport.report_reference_no.like(f"{prefix}%")
        )
        result = await self.session.execute(stmt)
        count = result.scalar() or 0
        seq_num = count + 1

        candidate_ref = f"{prefix}{seq_num:05d}"

        # Double check uniqueness in case of concurrent creations
        exists = await self.get_by_reference_no(candidate_ref)
        if exists:
            entropy = uuid.uuid4().hex[:5].upper()
            candidate_ref = f"{prefix}{entropy}"

        return candidate_ref

    async def update_report(
        self, report: TitleExaminationReport
    ) -> TitleExaminationReport:
        """Flush changes to a TitleExaminationReport (e.g. approval status)."""
        await self.session.flush()
        return report

"""
LandGov AI — Module 2 Phase 7 Concurrency Integration Tests.

Genuine concurrency integration tests for TSR reference-number uniqueness using
PostgreSQL 16 as the test database (`landgov_ai`, matching the runtime suite).

Design rationale
----------------
The existing sequential test (`test_concurrent_report_generation_concurrency_safe`
in `test_module2_phase7_title_reports.py`) validates sequential uniqueness but
cannot prove concurrent safety because SQLAlchemy `AsyncSession` is not
coroutine-concurrent within a single session object (`asyncio.gather` on a
single session raises `InvalidRequestError`).

True concurrency validation requires:
  1. Independent `AsyncSession` instances created via `async_sessionmaker` —
     one per concurrent task, each backed by its own database connection and
     independent transaction.
  2. Genuine `asyncio.gather` fan-out so concurrent database transactions race
     to generate and insert `TSR-YYYY-MM-XXXXX` identifiers.
  3. Deterministic forced-collision testing using `asyncio.Barrier` so two
     transactions read the exact same monthly count before either flushes,
     proving PostgreSQL's `UNIQUE` constraint on `report_reference_no` enforces
     atomicity and `TitleReportService`'s `begin_nested()` savepoint + retry
     loop recovers cleanly with UUID entropy.
  4. Full physical cleanup of all test-generated rows (`title_examination_reports`,
     `recorded_transactions`, `property_schedules`, `instrument_parties`,
     `legal_instruments`, `documents`, `properties`, `users`) in `finally`
     blocks so committed integration tests leave zero leftover rows.

If PostgreSQL is unreachable or migrations are not applied, every test skips
explicitly without claiming concurrency safety.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/database_design.md (Section 4.10)
    - Module 2 Phase 0: docs/module-2-phase-0/requirements_specification.md (FR-M2-017)
"""

import asyncio
import datetime
import logging
import re
import uuid
from decimal import Decimal
from typing import Dict, List, Optional

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.core.security import hash_password
from app.models.document import Document
from app.models.module2.instrument import (
    InstrumentParty,
    LegalInstrument,
    PropertySchedule,
)
from app.models.module2.property import Property
from app.models.module2.title_report import TitleExaminationReport
from app.models.module2.transaction import RecordedTransaction
from app.models.user import User
from app.repositories.encumbrance_repo import EncumbranceRepository
from app.repositories.instrument_repo import InstrumentRepository
from app.repositories.lineage_repo import LineageRepository
from app.repositories.property_repo import PropertyRepository
from app.repositories.reconciliation_repo import ReconciliationRepository
from app.repositories.title_report_repo import TitleReportRepository
from app.repositories.user_repo import UserRepository
from app.services.title_report_service import TitleReportService

TSR_FORMAT_RE = re.compile(r"^TSR-\d{4}-\d{2}-([0-9]{5}|[0-9A-F]{5})$")

# ---------------------------------------------------------------------------
# PostgreSQL availability probe
# ---------------------------------------------------------------------------

_PG_AVAILABLE: Optional[bool] = None
_PG_SKIP_REASON: str = ""


def _check_pg_available() -> bool:
    """Return True if PostgreSQL is reachable and Phase 7 schema is migrated."""
    global _PG_AVAILABLE, _PG_SKIP_REASON
    if _PG_AVAILABLE is not None:
        return _PG_AVAILABLE

    try:
        import asyncpg  # type: ignore[import-untyped]
    except ImportError:
        _PG_SKIP_REASON = "asyncpg is not installed."
        _PG_AVAILABLE = False
        return False

    settings = get_settings()
    dsn = settings.DATABASE_URL.replace("postgresql+asyncpg://", "postgresql://")
    result_box: List[str] = []

    async def _probe() -> bool:
        try:
            conn = await asyncpg.connect(dsn, timeout=5)
            row = await conn.fetchrow(
                "SELECT 1 FROM pg_tables"
                " WHERE schemaname='public'"
                " AND tablename='title_examination_reports'"
            )
            await conn.close()
            if row is None:
                result_box.append(
                    "table 'title_examination_reports' not found in database — "
                    "run Alembic migrations first."
                )
                return False
            return True
        except Exception as exc:  # noqa: BLE001
            result_box.append(f"PostgreSQL unreachable: {exc}")
            return False

    ok = asyncio.run(_probe())
    if not ok and result_box:
        _PG_SKIP_REASON = result_box[0]
    _PG_AVAILABLE = ok
    return _PG_AVAILABLE


requires_pg = pytest.mark.skipif(
    not _check_pg_available(),
    reason=_PG_SKIP_REASON or "PostgreSQL test database not available.",
)

# ---------------------------------------------------------------------------
# Engine, session factory, and fixture/cleanup helpers
# ---------------------------------------------------------------------------


def _make_engine_and_factory():
    """Create a fresh NullPool async engine and independent session factory."""
    settings = get_settings()
    engine = create_async_engine(settings.DATABASE_URL, poolclass=NullPool, echo=False)
    factory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
    return engine, factory


class _TrackedFixtures:
    """Tracks all DB entity IDs created during an integration test for clean teardown."""

    def __init__(self) -> None:
        self.user_ids: List[uuid.UUID] = []
        self.property_ids: List[uuid.UUID] = []
        self.document_ids: List[uuid.UUID] = []
        self.instrument_ids: List[uuid.UUID] = []
        self.report_ids: List[uuid.UUID] = []


async def _setup_shared_fixtures(
    session: AsyncSession,
    tracked: _TrackedFixtures,
    survey_no: str = "CONC-100",
) -> Dict[str, uuid.UUID]:
    """Create committed prerequisite records (user, property, document, instrument)."""
    user_repo = UserRepository(session)
    prop_repo = PropertyRepository(session)

    officer = User(
        username=f"conc_{uuid.uuid4().hex[:8]}",
        email=f"conc_{uuid.uuid4().hex[:8]}@landgov.internal",
        hashed_password=hash_password("Pass123!"),
        full_name="Concurrency Test Officer",
        role="OFFICER",
        is_active=True,
    )
    officer = await user_repo.create(officer)
    tracked.user_ids.append(officer.id)

    prop = Property(
        normalized_parcel_id=f"IN-TN:CHENNAI:MYLAPORE:CONC:{survey_no}:{uuid.uuid4().hex[:6]}",
        state_code="IN-TN",
        district_name="Chennai",
        taluk_name="Mylapore",
        village_code="600005",
        village_name="Triplicane",
        survey_number=survey_no,
        subdivision_number="1",
        current_land_use="AGRICULTURAL",
        total_extent_sq_meters=Decimal("4046.86"),
    )
    prop = await prop_repo.create_property(prop)
    tracked.property_ids.append(prop.id)

    doc = Document(
        sha256_hash=uuid.uuid4().hex * 2,
        file_number=f"CONC-DOC-{uuid.uuid4().hex[:8].upper()}",
        original_filename="sale_deed_conc.pdf",
        mime_type="application/pdf",
        file_size_bytes=4096,
        document_type="SALE_DEED",
        processing_status="VERIFIED",
        uploaded_by_user_id=officer.id,
    )
    session.add(doc)
    await session.flush()
    tracked.document_ids.append(doc.id)

    inst_repo = InstrumentRepository(session)
    exec_d = datetime.date(2015, 6, 1)
    inst = LegalInstrument(
        document_id=doc.id,
        property_id=prop.id,
        instrument_type="SALE_DEED",
        registration_status="REGISTERED",
        document_number=f"{uuid.uuid4().hex[:4].upper()}/{exec_d.year}",
        sro_code="SRO-TRI-01",
        sro_name="Triplicane SRO",
        book_number="Book I",
        execution_date=exec_d,
        registration_date=exec_d + datetime.timedelta(days=2),
        consideration_amount=Decimal("1000000.00"),
        is_verified=True,
    )
    inst = await inst_repo.create_instrument(inst)
    tracked.instrument_ids.append(inst.id)

    party = InstrumentParty(
        legal_instrument_id=inst.id,
        full_name="Ravi Chandran",
        party_role="EXECUTANT",
    )
    await inst_repo.create_party(party)

    schedule = PropertySchedule(
        legal_instrument_id=inst.id,
        schedule_designation="A",
        property_id=prop.id,
        extent_stated=Decimal("4046.86"),
        unit_of_measure="SQ_METERS",
        extent_sq_meters=Decimal("4046.86"),
        north_boundary="Survey 204",
        south_boundary="Panchayat Road",
        east_boundary="Survey 206",
        west_boundary="Survey 207",
    )
    await inst_repo.create_schedule(schedule)

    tx = RecordedTransaction(
        property_id=prop.id,
        legal_instrument_id=inst.id,
        transaction_type="CONVEYANCE_SALE",
        transaction_date=exec_d,
        primary_executant_ids=[str(party.id)],
        primary_claimant_ids=[str(uuid.uuid4())],
        share_affected=Decimal("1.0"),
        consideration_amount=Decimal("1000000.00"),
        transaction_status="EFFECTIVE",
    )
    session.add(tx)
    await session.flush()

    return {
        "officer_id": officer.id,
        "property_id": prop.id,
    }


def _make_service(
    session: AsyncSession,
    report_repo: Optional[TitleReportRepository] = None,
) -> TitleReportService:
    """Construct a TitleReportService wired to the given independent session."""
    return TitleReportService(
        db=session,
        report_repo=report_repo or TitleReportRepository(session),
        property_repo=PropertyRepository(session),
        instrument_repo=InstrumentRepository(session),
        lineage_repo=LineageRepository(session),
        encumbrance_repo=EncumbranceRepository(session),
        reconciliation_repo=ReconciliationRepository(session),
    )


async def _cleanup_test_data(
    factory: async_sessionmaker[AsyncSession],
    tracked: _TrackedFixtures,
) -> None:
    """Physically delete all rows created by the test in FK-safe dependency order."""
    async with factory() as session:
        try:
            if tracked.report_ids:
                await session.execute(
                    delete(TitleExaminationReport).where(
                        TitleExaminationReport.id.in_(tracked.report_ids)
                    )
                )
            if tracked.property_ids:
                await session.execute(
                    delete(TitleExaminationReport).where(
                        TitleExaminationReport.property_id.in_(tracked.property_ids)
                    )
                )
                await session.execute(
                    delete(RecordedTransaction).where(
                        RecordedTransaction.property_id.in_(tracked.property_ids)
                    )
                )
                await session.execute(
                    delete(PropertySchedule).where(
                        PropertySchedule.property_id.in_(tracked.property_ids)
                    )
                )
            if tracked.instrument_ids:
                await session.execute(
                    delete(InstrumentParty).where(
                        InstrumentParty.legal_instrument_id.in_(tracked.instrument_ids)
                    )
                )
                await session.execute(
                    delete(LegalInstrument).where(
                        LegalInstrument.id.in_(tracked.instrument_ids)
                    )
                )
            if tracked.document_ids:
                await session.execute(
                    delete(Document).where(Document.id.in_(tracked.document_ids))
                )
            if tracked.property_ids:
                await session.execute(
                    delete(Property).where(Property.id.in_(tracked.property_ids))
                )
            if tracked.user_ids:
                await session.execute(
                    delete(User).where(User.id.in_(tracked.user_ids))
                )
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ---------------------------------------------------------------------------
# Concurrency Integration Tests
# ---------------------------------------------------------------------------


@requires_pg
@pytest.mark.asyncio
async def test_concurrent_same_property_reports_unique_reference_numbers():
    """Three independent sessions simultaneously generate reports for the same property."""
    engine, factory = _make_engine_and_factory()
    tracked = _TrackedFixtures()

    try:
        async with factory() as setup_session:
            fixtures = await _setup_shared_fixtures(
                setup_session, tracked, survey_no="CONC-S1"
            )
            await setup_session.commit()

        officer_id = fixtures["officer_id"]
        property_id = fixtures["property_id"]

        async def _generate_in_own_session() -> TitleExaminationReport:
            async with factory() as session:
                svc = _make_service(session)
                report = await svc.generate_title_report(
                    property_id=property_id,
                    search_period_years=30,
                    user_id=officer_id,
                )
                await session.commit()
                tracked.report_ids.append(report.id)
                return report

        reports = await asyncio.gather(
            _generate_in_own_session(),
            _generate_in_own_session(),
            _generate_in_own_session(),
        )

        assert len(reports) == 3
        ref_numbers = [r.report_reference_no for r in reports]
        assert len(set(ref_numbers)) == 3, (
            f"Duplicate reference numbers across concurrent transactions: {ref_numbers}"
        )
        for ref in ref_numbers:
            assert TSR_FORMAT_RE.match(ref), f"Unexpected TSR reference format: {ref!r}"

        async with factory() as verify_session:
            report_repo = TitleReportRepository(verify_session)
            db_refs = set()
            for rpt in reports:
                persisted = await report_repo.get_by_id(rpt.id)
                assert persisted is not None
                db_refs.add(persisted.report_reference_no)
            assert len(db_refs) == 3
    finally:
        await _cleanup_test_data(factory, tracked)
        await engine.dispose()


@requires_pg
@pytest.mark.asyncio
async def test_concurrent_different_properties_reports_unique_reference_numbers():
    """Three independent sessions simultaneously generate reports for distinct properties."""
    engine, factory = _make_engine_and_factory()
    tracked = _TrackedFixtures()

    try:
        props_and_officers: List[Dict[str, uuid.UUID]] = []
        for i in range(3):
            async with factory() as setup_session:
                fixtures = await _setup_shared_fixtures(
                    setup_session, tracked, survey_no=f"CONC-D{i + 1}"
                )
                await setup_session.commit()
                props_and_officers.append(fixtures)

        async def _generate_for(prop_officer: Dict[str, uuid.UUID]) -> TitleExaminationReport:
            async with factory() as session:
                svc = _make_service(session)
                report = await svc.generate_title_report(
                    property_id=prop_officer["property_id"],
                    search_period_years=30,
                    user_id=prop_officer["officer_id"],
                )
                await session.commit()
                tracked.report_ids.append(report.id)
                return report

        reports = await asyncio.gather(
            _generate_for(props_and_officers[0]),
            _generate_for(props_and_officers[1]),
            _generate_for(props_and_officers[2]),
        )

        assert len(reports) == 3
        ref_numbers = [r.report_reference_no for r in reports]
        assert len(set(ref_numbers)) == 3, (
            f"Duplicate reference numbers across different properties: {ref_numbers}"
        )
        for ref in ref_numbers:
            assert TSR_FORMAT_RE.match(ref), f"Unexpected TSR reference format: {ref!r}"
    finally:
        await _cleanup_test_data(factory, tracked)
        await engine.dispose()


@requires_pg
@pytest.mark.asyncio
async def test_forced_reference_collision_triggers_savepoint_retry_and_commits(caplog):
    """
    Force an exact TOCTOU reference collision across two concurrent PostgreSQL
    transactions using asyncio.Barrier, verifying:
      1. Both transactions compute the exact same candidate TSR-YYYY-MM-XXXXX on attempt=0.
      2. PostgreSQL UNIQUE constraint blocks and rejects the second INSERT inside begin_nested().
      3. The service catches the collision, rolls back ONLY the savepoint, retries with
         UUID entropy (attempt=1), and both independent transactions commit cleanly.
    """
    engine, factory = _make_engine_and_factory()
    tracked = _TrackedFixtures()
    barrier = asyncio.Barrier(2)
    initial_candidates: List[str] = []

    class _BarrierReportRepo(TitleReportRepository):
        async def generate_reference_number(self, attempt: int = 0) -> str:
            ref = await super().generate_reference_number(attempt=attempt)
            if attempt == 0:
                initial_candidates.append(ref)
                # Hold both concurrent transactions until BOTH have read the identical
                # initial candidate reference number before either flushes to Postgres.
                await barrier.wait()
            return ref

    try:
        async with factory() as setup_session:
            fixtures = await _setup_shared_fixtures(
                setup_session, tracked, survey_no="CONC-RACE"
            )
            await setup_session.commit()

        officer_id = fixtures["officer_id"]
        property_id = fixtures["property_id"]

        async def _generate_raced() -> TitleExaminationReport:
            async with factory() as session:
                repo = _BarrierReportRepo(session)
                svc = _make_service(session, report_repo=repo)
                report = await svc.generate_title_report(
                    property_id=property_id,
                    search_period_years=30,
                    user_id=officer_id,
                )
                await session.commit()
                tracked.report_ids.append(report.id)
                return report

        with caplog.at_level(logging.WARNING, logger="app.services.title_report_service"):
            reports = await asyncio.gather(_generate_raced(), _generate_raced())

        # Prove the TOCTOU collision actually happened on attempt 0
        assert len(initial_candidates) == 2
        assert initial_candidates[0] == initial_candidates[1], (
            f"Expected forced identical attempt-0 candidates, got {initial_candidates}"
        )

        # Prove the service caught PostgreSQL's UniqueViolationError and retried
        assert any(
            "Collision on reference number" in rec.message for rec in caplog.records
        ), "Expected collision retry warning was not logged."

        # Prove both reports persisted cleanly with distinct valid reference numbers
        assert len(reports) == 2
        final_refs = {r.report_reference_no for r in reports}
        assert len(final_refs) == 2
        assert initial_candidates[0] in final_refs
        for ref in final_refs:
            assert TSR_FORMAT_RE.match(ref), f"Unexpected TSR reference format: {ref!r}"

        # Confirm both rows exist independently in PostgreSQL
        async with factory() as verify_session:
            verify_repo = TitleReportRepository(verify_session)
            persisted = await verify_repo.get_by_property_id(property_id)
            assert len(persisted) == 2
            assert {p.report_reference_no for p in persisted} == final_refs
    finally:
        await _cleanup_test_data(factory, tracked)
        await engine.dispose()


@requires_pg
@pytest.mark.asyncio
async def test_failed_transaction_leaves_no_partial_report():
    """
    A transaction that calls TitleReportService.generate_title_report() and then
    fails before commit (triggering rollback) must leave ZERO partial rows in DB,
    and must not block subsequent report creation.
    """
    engine, factory = _make_engine_and_factory()
    tracked = _TrackedFixtures()

    try:
        async with factory() as setup_session:
            fixtures = await _setup_shared_fixtures(
                setup_session, tracked, survey_no="CONC-FAIL"
            )
            await setup_session.commit()

        officer_id = fixtures["officer_id"]
        property_id = fixtures["property_id"]

        failed_ref_no: Optional[str] = None
        failed_report_id: Optional[uuid.UUID] = None

        async with factory() as fail_session:
            try:
                svc = _make_service(fail_session)
                report = await svc.generate_title_report(
                    property_id=property_id,
                    search_period_years=30,
                    user_id=officer_id,
                )
                failed_ref_no = report.report_reference_no
                failed_report_id = report.id
                raise RuntimeError("Simulated post-flush failure before commit")
            except RuntimeError:
                await fail_session.rollback()

        assert failed_ref_no is not None
        assert failed_report_id is not None

        async with factory() as verify_session:
            verify_repo = TitleReportRepository(verify_session)
            assert await verify_repo.get_by_reference_no(failed_ref_no) is None
            assert await verify_repo.get_by_id(failed_report_id) is None

        async with factory() as success_session:
            svc = _make_service(success_session)
            good_report = await svc.generate_title_report(
                property_id=property_id,
                search_period_years=30,
                user_id=officer_id,
            )
            await success_session.commit()
            tracked.report_ids.append(good_report.id)
            assert TSR_FORMAT_RE.match(good_report.report_reference_no)
    finally:
        await _cleanup_test_data(factory, tracked)
        await engine.dispose()


@requires_pg
@pytest.mark.asyncio
async def test_high_concurrency_reference_uniqueness():
    """Five independent sessions simultaneously generate reports for the same property."""
    engine, factory = _make_engine_and_factory()
    tracked = _TrackedFixtures()

    try:
        async with factory() as setup_session:
            fixtures = await _setup_shared_fixtures(
                setup_session, tracked, survey_no="CONC-H5"
            )
            await setup_session.commit()

        officer_id = fixtures["officer_id"]
        property_id = fixtures["property_id"]

        async def _generate() -> TitleExaminationReport:
            async with factory() as session:
                svc = _make_service(session)
                report = await svc.generate_title_report(
                    property_id=property_id,
                    search_period_years=30,
                    user_id=officer_id,
                )
                await session.commit()
                tracked.report_ids.append(report.id)
                return report

        reports = await asyncio.gather(*[_generate() for _ in range(5)])

        assert len(reports) == 5
        ref_numbers = [r.report_reference_no for r in reports]
        assert len(set(ref_numbers)) == 5, (
            f"Duplicate references in 5-way concurrent test: {ref_numbers}"
        )
        for ref in ref_numbers:
            assert TSR_FORMAT_RE.match(ref), f"Unexpected TSR reference format: {ref!r}"
    finally:
        await _cleanup_test_data(factory, tracked)
        await engine.dispose()

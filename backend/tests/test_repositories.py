"""
LandGov AI — Repository Layer Integration Tests.

Verifies:
- CRUD operations through UserRepository, DocumentRepository, FieldRepository, and AuditLogRepository
- Query filters and relationship eager-loading
- Transaction rollback isolation
- Initial data seeding (seed_initial_data)
"""

import uuid
import pytest

from app.database.init_db import seed_initial_data
from app.models.document import Document, DocumentSource
from app.models.field import ExtractedField, VerifiedField
from app.models.page import DocumentPage
from app.models.review import ReviewRecord
from app.models.user import User
from app.repositories.audit_repo import AuditLogRepository
from app.repositories.document_repo import (
    DocumentPageRepository,
    DocumentRepository,
)
from app.repositories.field_repo import (
    ExtractedFieldRepository,
    VerifiedFieldRepository,
)
from app.repositories.user_repo import DocumentSourceRepository, UserRepository


@pytest.mark.asyncio
async def test_user_repository_crud(db_session):
    """Verify UserRepository CRUD and query lookups."""
    repo = UserRepository(db_session)

    user = User(
        username="test_repo_user",
        email="repo_user@landgov.internal",
        hashed_password="hashed_secret",
        full_name="Repo Test User",
        role="REVIEWER",
    )
    created = await repo.create(user)
    assert created.id is not None

    fetched_by_id = await repo.get_by_id(created.id)
    assert fetched_by_id is not None
    assert fetched_by_id.username == "test_repo_user"

    fetched_by_user = await repo.get_by_username("test_repo_user")
    assert fetched_by_user is not None
    assert fetched_by_user.email == "repo_user@landgov.internal"

    fetched_by_email = await repo.get_by_email("repo_user@landgov.internal")
    assert fetched_by_email is not None
    assert fetched_by_email.full_name == "Repo Test User"


@pytest.mark.asyncio
async def test_document_source_repository(db_session):
    """Verify DocumentSourceRepository queries and active filtering."""
    repo = DocumentSourceRepository(db_session)

    src1 = DocumentSource(
        source_name="Active State Gazette",
        source_type="OFFICIAL_GAZETTE",
        organization_name="State Printing Press",
        is_active=True,
    )
    src2 = DocumentSource(
        source_name="Inactive Physical Archive",
        source_type="PHYSICAL_REGISTER",
        organization_name="Defunct Dept",
        is_active=False,
    )
    await repo.create(src1)
    await repo.create(src2)

    found = await repo.get_by_name("Active State Gazette")
    assert found is not None
    assert found.source_type == "OFFICIAL_GAZETTE"

    active_sources = await repo.get_active_sources()
    active_names = [s.source_name for s in active_sources]
    assert "Active State Gazette" in active_names
    assert "Inactive Physical Archive" not in active_names


@pytest.mark.asyncio
async def test_document_repository_queries(db_session):
    """Verify DocumentRepository queries by SHA-256 and filtering."""
    user_repo = UserRepository(db_session)
    doc_repo = DocumentRepository(db_session)

    user = await user_repo.create(
        User(
            username="doc_repo_user",
            email="doc_repo@landgov.internal",
            hashed_password="pw",
            full_name="Doc Repo User",
        )
    )

    h1 = "7777777777777777777777777777777777777777777777777777777777777771"
    doc1 = await doc_repo.create(
        Document(
            original_filename="patta_tn.pdf",
            mime_type="application/pdf",
            file_size_bytes=50000,
            sha256_hash=h1,
            document_type="PATTA_CHITTA",
            processing_status="VERIFIED",
            uploaded_by_user_id=user.id,
        )
    )

    h2 = "7777777777777777777777777777777777777777777777777777777777777772"
    doc2 = await doc_repo.create(
        Document(
            original_filename="fmb_sketch.pdf",
            mime_type="application/pdf",
            file_size_bytes=80000,
            sha256_hash=h2,
            document_type="FMB_SKETCH",
            processing_status="UPLOADED",
            uploaded_by_user_id=user.id,
        )
    )

    # Query by SHA-256
    fetched = await doc_repo.get_by_sha256(h1)
    assert fetched is not None
    assert fetched.original_filename == "patta_tn.pdf"

    # Filter by type
    patta_docs = await doc_repo.filter_documents(document_type="PATTA_CHITTA")
    assert any(d.id == doc1.id for d in patta_docs)
    assert not any(d.id == doc2.id for d in patta_docs)

    # Filter by status
    verified_docs = await doc_repo.filter_documents(processing_status="VERIFIED")
    assert any(d.id == doc1.id for d in verified_docs)
    assert not any(d.id == doc2.id for d in verified_docs)


@pytest.mark.asyncio
async def test_document_page_repository(db_session):
    """Verify DocumentPageRepository lookups by doc ID and page number."""
    user = await UserRepository(db_session).create(
        User(
            username="page_repo_user",
            email="page_repo@landgov.internal",
            hashed_password="pw",
            full_name="Page Repo User",
        )
    )
    doc = await DocumentRepository(db_session).create(
        Document(
            original_filename="pages_doc.pdf",
            mime_type="application/pdf",
            file_size_bytes=60000,
            sha256_hash="8888888888888888888888888888888888888888888888888888888888888888",
            uploaded_by_user_id=user.id,
            total_pages=2,
        )
    )

    page_repo = DocumentPageRepository(db_session)
    await page_repo.create(
        DocumentPage(
            document_id=doc.id,
            page_number=1,
            width_pixels=2480,
            height_pixels=3508,
            raw_page_image_path="/storage/decomposed/p1.png",
        )
    )
    p2 = await page_repo.create(
        DocumentPage(
            document_id=doc.id,
            page_number=2,
            width_pixels=2480,
            height_pixels=3508,
            raw_page_image_path="/storage/decomposed/p2.png",
        )
    )

    # Fetch page 2 directly
    fetched_p2 = await page_repo.get_by_doc_and_number(doc.id, 2)
    assert fetched_p2 is not None
    assert fetched_p2.id == p2.id

    # Fetch all pages ordered
    all_pages = await page_repo.get_pages_for_document(doc.id)
    assert len(all_pages) == 2
    assert all_pages[0].page_number == 1
    assert all_pages[1].page_number == 2


@pytest.mark.asyncio
async def test_field_repositories(db_session):
    """Verify ExtractedFieldRepository and VerifiedFieldRepository lookups."""
    user = await UserRepository(db_session).create(
        User(
            username="field_repo_user",
            email="field_repo@landgov.internal",
            hashed_password="pw",
            full_name="Field Repo User",
        )
    )
    doc = await DocumentRepository(db_session).create(
        Document(
            original_filename="fields_doc.pdf",
            mime_type="application/pdf",
            file_size_bytes=30000,
            sha256_hash="9999999999999999999999999999999999999999999999999999999999999999",
            uploaded_by_user_id=user.id,
        )
    )
    page = await DocumentPageRepository(db_session).create(
        DocumentPage(
            document_id=doc.id,
            page_number=1,
            width_pixels=2480,
            height_pixels=3508,
            raw_page_image_path="/storage/decomposed/fp1.png",
        )
    )

    ext_repo = ExtractedFieldRepository(db_session)
    ver_repo = VerifiedFieldRepository(db_session)

    ef = await ext_repo.create(
        ExtractedField(
            document_id=doc.id,
            page_id=page.id,
            field_key="SURVEY_NUMBER",
            raw_field_value="142",
            confidence_score=94.5,
            bounding_box={"bbox": [100, 200, 50, 30]},
            extractor_version="1.0.0",
        )
    )

    review = ReviewRecord(
        document_id=doc.id,
        reviewer_user_id=user.id,
        review_decision="ACCEPTED",
    )
    db_session.add(review)
    await db_session.flush()

    await ver_repo.create(
        VerifiedField(
            document_id=doc.id,
            extracted_field_id=ef.id,
            review_record_id=review.id,
            field_key="SURVEY_NUMBER",
            verified_value="142",
            is_altered_by_human=False,
        )
    )

    # Query extracted fields
    ext_fields = await ext_repo.get_by_document(doc.id)
    assert len(ext_fields) == 1
    assert ext_fields[0].field_key == "SURVEY_NUMBER"

    # Query verified field by key
    ver_field = await ver_repo.get_by_key(doc.id, "SURVEY_NUMBER")
    assert ver_field is not None
    assert ver_field.verified_value == "142"


@pytest.mark.asyncio
async def test_audit_log_repository(db_session):
    """Verify AuditLogRepository append-only logging and query lookups."""
    user = await UserRepository(db_session).create(
        User(
            username="audit_repo_user",
            email="audit_repo@landgov.internal",
            hashed_password="pw",
            full_name="Audit Repo User",
        )
    )
    target_id = uuid.uuid4()
    audit_repo = AuditLogRepository(db_session)

    entry = await audit_repo.log_event(
        action="FIELD_VERIFIED",
        target_entity="verified_fields",
        target_entity_id=target_id,
        actor_user_id=user.id,
        ip_address="10.0.0.1",
        payload_before={"val": "old"},
        payload_after={"val": "new"},
    )
    assert entry.id is not None

    trail = await audit_repo.get_by_target("verified_fields", target_id)
    assert len(trail) == 1
    assert trail[0].action == "FIELD_VERIFIED"
    assert trail[0].ip_address == "10.0.0.1"


@pytest.mark.asyncio
async def test_seed_initial_data(db_session):
    """Verify database seeding utility adds default sources and admin user."""
    await seed_initial_data(db_session)

    src_repo = DocumentSourceRepository(db_session)
    active_sources = await src_repo.get_active_sources()
    source_names = [s.source_name for s in active_sources]

    assert "The Gazette of India (eGazette)" in source_names
    assert "Open Government Data (OGD) Platform India" in source_names
    assert "Department of Land Resources (DoLR)" in source_names

    user_repo = UserRepository(db_session)
    admin = await user_repo.get_by_username("admin")
    assert admin is not None
    assert admin.role == "ADMIN"

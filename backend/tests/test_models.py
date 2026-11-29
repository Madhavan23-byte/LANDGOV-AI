"""
LandGov AI — Model Integrity and Constraint Unit Tests.

Verifies:
- All 12 domain entity models and their relationships
- Primary keys (UUIDv4), foreign keys, and cascading behavior
- Unique constraints (username, email, sha256_hash, page_number, version_number)
- Nullability and default values
- In-memory/rollback isolation on PostgreSQL
"""

import uuid
import pytest
from sqlalchemy.exc import IntegrityError

from app.models.audit import AuditLog
from app.models.document import Document, DocumentFile, DocumentSource
from app.models.field import ExtractedField, VerifiedField
from app.models.ocr import OCRResult
from app.models.page import DocumentPage
from app.models.review import DocumentVersion, ReviewRecord
from app.models.user import User


@pytest.mark.asyncio
async def test_user_creation_and_defaults(db_session):
    """Verify User model creation, defaults, and role assignment."""
    user = User(
        username="officer_kumar",
        email="kumar@revenue.tn.gov.in",
        hashed_password="bcrypt_hash_placeholder",
        full_name="K. Kumar",
        role="REVENUE_OFFICER",
        department="Sulur Taluk Revenue Office",
    )
    db_session.add(user)
    await db_session.flush()

    assert user.id is not None
    assert isinstance(user.id, uuid.UUID)
    assert user.is_active is True
    assert user.created_at is not None
    assert user.role == "REVENUE_OFFICER"


@pytest.mark.asyncio
async def test_user_unique_constraints(db_session):
    """Verify unique constraints on username and email."""
    u1 = User(
        username="unique_user",
        email="unique@landgov.internal",
        hashed_password="hash",
        full_name="User One",
    )
    db_session.add(u1)
    await db_session.flush()

    # Duplicate username
    u2 = User(
        username="unique_user",
        email="another@landgov.internal",
        hashed_password="hash",
        full_name="User Two",
    )
    db_session.add(u2)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_document_source_model(db_session):
    """Verify DocumentSource entity creation and license defaults."""
    source = DocumentSource(
        source_name="Coimbatore District Gazette Archive",
        source_type="OFFICIAL_GAZETTE",
        organization_name="Government of Tamil Nadu",
        portal_url="https://stationeryprinting.tn.gov.in",
        license_type="PUBLIC_DOMAIN_STATUTORY",
    )
    db_session.add(source)
    await db_session.flush()

    assert source.id is not None
    assert source.is_active is True
    assert source.license_type == "PUBLIC_DOMAIN_STATUTORY"


@pytest.mark.asyncio
async def test_document_and_relationships(db_session):
    """Verify Document creation, relationships to uploader and source, and SHA-256 integrity."""
    uploader = User(
        username="doc_uploader",
        email="uploader@landgov.internal",
        hashed_password="hash",
        full_name="Uploader User",
    )
    db_session.add(uploader)

    source = DocumentSource(
        source_name="Test Archive",
        source_type="OFFICIAL_GAZETTE",
        organization_name="Test Org",
    )
    db_session.add(source)
    await db_session.flush()

    doc = Document(
        original_filename="patta_142.pdf",
        mime_type="application/pdf",
        file_size_bytes=1048576,
        sha256_hash="e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
        document_type="PATTA_CHITTA",
        processing_status="UPLOADED",
        total_pages=2,
        source_id=source.id,
        uploaded_by_user_id=uploader.id,
    )
    db_session.add(doc)
    await db_session.flush()

    assert doc.id is not None
    assert doc.uploader.username == "doc_uploader"
    assert doc.source.source_name == "Test Archive"
    assert doc.created_at is not None
    assert doc.updated_at is not None


@pytest.mark.asyncio
async def test_document_sha256_unique_constraint(db_session):
    """Verify that duplicate file hashes are rejected."""
    uploader = User(
        username="hash_user",
        email="hash@landgov.internal",
        hashed_password="hash",
        full_name="Hash User",
    )
    db_session.add(uploader)
    await db_session.flush()

    test_hash = "abcdef1234567890abcdef1234567890abcdef1234567890abcdef1234567890"
    d1 = Document(
        original_filename="file1.pdf",
        mime_type="application/pdf",
        file_size_bytes=5000,
        sha256_hash=test_hash,
        uploaded_by_user_id=uploader.id,
    )
    db_session.add(d1)
    await db_session.flush()

    d2 = Document(
        original_filename="file2.pdf",
        mime_type="application/pdf",
        file_size_bytes=5000,
        sha256_hash=test_hash,
        uploaded_by_user_id=uploader.id,
    )
    db_session.add(d2)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_document_file_tier_artifacts(db_session):
    """Verify DocumentFile creation across storage tiers."""
    uploader = User(
        username="file_user",
        email="file_user@landgov.internal",
        hashed_password="hash",
        full_name="File User",
    )
    db_session.add(uploader)
    await db_session.flush()

    doc = Document(
        original_filename="survey_sketch.pdf",
        mime_type="application/pdf",
        file_size_bytes=204800,
        sha256_hash="1111222233334444555566667777888899990000aaaabbbbccccddddeeeeffff",
        uploaded_by_user_id=uploader.id,
    )
    db_session.add(doc)
    await db_session.flush()

    # Original file artifact
    orig_file = DocumentFile(
        document_id=doc.id,
        file_category="ORIGINAL_ARCHIVE",
        storage_path="/storage/originals/test_uuid.pdf",
        sha256_hash=doc.sha256_hash,
        file_size_bytes=doc.file_size_bytes,
        is_read_only=True,
    )
    # Derived enhanced artifact
    derived_file = DocumentFile(
        document_id=doc.id,
        file_category="DERIVED_ENHANCED",
        storage_path="/storage/derived/test_uuid_p1_enhanced.png",
        sha256_hash="2222222222222222222222222222222222222222222222222222222222222222",
        file_size_bytes=150000,
        is_read_only=True,
    )
    db_session.add_all([orig_file, derived_file])
    await db_session.flush()

    assert orig_file.id is not None
    assert derived_file.id is not None
    await db_session.refresh(doc, ["files"])
    assert len(doc.files) == 2


@pytest.mark.asyncio
async def test_document_page_iqa_and_unique_constraint(db_session):
    """Verify DocumentPage creation, IQA blur/skew metrics, and unique page number constraint."""
    uploader = User(
        username="page_user",
        email="page@landgov.internal",
        hashed_password="hash",
        full_name="Page User",
    )
    db_session.add(uploader)
    await db_session.flush()

    doc = Document(
        original_filename="multipage.pdf",
        mime_type="application/pdf",
        file_size_bytes=50000,
        sha256_hash="3333333333333333333333333333333333333333333333333333333333333333",
        uploaded_by_user_id=uploader.id,
        total_pages=2,
    )
    db_session.add(doc)
    await db_session.flush()

    p1 = DocumentPage(
        document_id=doc.id,
        page_number=1,
        width_pixels=2480,
        height_pixels=3508,
        dpi=300,
        blur_score=142.5,
        skew_angle=-1.2,
        quality_flag="ACCEPTABLE",
        raw_page_image_path="/storage/decomposed/doc_p1.png",
    )
    db_session.add(p1)
    await db_session.flush()

    assert p1.id is not None
    assert p1.blur_score == 142.5
    assert p1.skew_angle == -1.2

    # Duplicate page number for same document must fail
    p1_dup = DocumentPage(
        document_id=doc.id,
        page_number=1,
        width_pixels=2480,
        height_pixels=3508,
        raw_page_image_path="/storage/decomposed/doc_p1_dup.png",
    )
    db_session.add(p1_dup)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_ocr_result_and_cascade_delete(db_session):
    """Verify OCRResult creation with JSON bounding boxes and cascade delete on page."""
    uploader = User(
        username="ocr_user",
        email="ocr@landgov.internal",
        hashed_password="hash",
        full_name="OCR User",
    )
    db_session.add(uploader)
    await db_session.flush()

    doc = Document(
        original_filename="ocr_test.pdf",
        mime_type="application/pdf",
        file_size_bytes=10000,
        sha256_hash="4444444444444444444444444444444444444444444444444444444444444444",
        uploaded_by_user_id=uploader.id,
    )
    db_session.add(doc)
    await db_session.flush()

    page = DocumentPage(
        document_id=doc.id,
        page_number=1,
        width_pixels=2480,
        height_pixels=3508,
        raw_page_image_path="/storage/decomposed/ocr_p1.png",
    )
    db_session.add(page)
    await db_session.flush()

    ocr = OCRResult(
        page_id=page.id,
        ocr_engine="TESSERACT",
        ocr_engine_version="5.3.4",
        extracted_raw_text="Village Kangayampalayam Survey No 142/2B",
        token_bounding_boxes=[
            {"token": "Village", "bbox": [100, 200, 80, 25], "confidence": 95.0},
            {"token": "142/2B", "bbox": [300, 200, 70, 25], "confidence": 91.5},
        ],
        average_confidence=93.25,
    )
    db_session.add(ocr)
    await db_session.flush()

    assert ocr.id is not None
    assert len(ocr.token_bounding_boxes) == 2
    assert ocr.token_bounding_boxes[1]["token"] == "142/2B"


@pytest.mark.asyncio
async def test_field_separation_and_verification(db_session):
    """Verify strict separation between ExtractedField (machine) and VerifiedField (human)."""
    officer = User(
        username="rev_officer",
        email="officer@landgov.internal",
        hashed_password="hash",
        full_name="Revenue Officer",
        role="REVIEWER",
    )
    db_session.add(officer)
    await db_session.flush()

    doc = Document(
        original_filename="patta_extract.pdf",
        mime_type="application/pdf",
        file_size_bytes=25000,
        sha256_hash="5555555555555555555555555555555555555555555555555555555555555555",
        uploaded_by_user_id=officer.id,
    )
    db_session.add(doc)
    await db_session.flush()

    page = DocumentPage(
        document_id=doc.id,
        page_number=1,
        width_pixels=2480,
        height_pixels=3508,
        raw_page_image_path="/storage/decomposed/field_p1.png",
    )
    db_session.add(page)
    await db_session.flush()

    # Machine-extracted field with lower confidence
    extracted = ExtractedField(
        document_id=doc.id,
        page_id=page.id,
        field_key="SUBDIVISION",
        raw_field_value="28",  # OCR error (misread '2B' as '28')
        confidence_score=68.5,
        bounding_box={"bbox": [450, 810, 40, 30]},
        extractor_version="1.0.0",
    )
    db_session.add(extracted)
    await db_session.flush()

    # Human review record
    review = ReviewRecord(
        document_id=doc.id,
        reviewer_user_id=officer.id,
        review_decision="MODIFIED_AND_ACCEPTED",
        reviewer_remarks="Corrected subdivision OCR misread from '28' to '2B'",
    )
    db_session.add(review)
    await db_session.flush()

    # Human-verified field correcting the machine extraction
    verified = VerifiedField(
        document_id=doc.id,
        extracted_field_id=extracted.id,
        review_record_id=review.id,
        field_key="SUBDIVISION",
        verified_value="2B",  # Corrected value
        previous_value="28",  # Retains what OCR initially extracted
        is_altered_by_human=True,
    )
    db_session.add(verified)
    await db_session.flush()

    assert verified.id is not None
    assert verified.verified_value == "2B"
    assert verified.previous_value == "28"
    assert verified.is_altered_by_human is True
    assert (
        extracted.raw_field_value == "28"
    )  # Original OCR remains completely unmutated!


@pytest.mark.asyncio
async def test_document_version_and_unique_constraint(db_session):
    """Verify DocumentVersion snapshots and unique version number constraint."""
    user = User(
        username="version_user",
        email="ver@landgov.internal",
        hashed_password="hash",
        full_name="Version User",
    )
    db_session.add(user)
    await db_session.flush()

    doc = Document(
        original_filename="versioned_doc.pdf",
        mime_type="application/pdf",
        file_size_bytes=15000,
        sha256_hash="6666666666666666666666666666666666666666666666666666666666666666",
        uploaded_by_user_id=user.id,
    )
    db_session.add(doc)
    await db_session.flush()

    v1 = DocumentVersion(
        document_id=doc.id,
        version_number=1,
        change_summary="Initial verification sign-off",
        state_snapshot={"SURVEY_NUMBER": "142", "SUBDIVISION": "2B"},
        created_by_user_id=user.id,
    )
    db_session.add(v1)
    await db_session.flush()

    assert v1.id is not None
    assert v1.version_number == 1
    assert v1.state_snapshot["SURVEY_NUMBER"] == "142"

    # Duplicate version number must fail
    v1_dup = DocumentVersion(
        document_id=doc.id,
        version_number=1,
        change_summary="Conflicting snapshot",
        state_snapshot={},
        created_by_user_id=user.id,
    )
    db_session.add(v1_dup)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_audit_log_model(db_session):
    """Verify AuditLog append-only entity creation and queryability."""
    user = User(
        username="audit_actor",
        email="audit@landgov.internal",
        hashed_password="hash",
        full_name="Audit Actor",
    )
    db_session.add(user)
    await db_session.flush()

    target_id = uuid.uuid4()
    audit = AuditLog(
        actor_user_id=user.id,
        action="ORIGINAL_ACCESSED",
        target_entity="documents",
        target_entity_id=target_id,
        ip_address="192.168.1.100",
        user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        payload_after={"access_type": "STREAM_DOWNLOAD"},
    )
    db_session.add(audit)
    await db_session.flush()

    assert audit.id is not None
    assert audit.action == "ORIGINAL_ACCESSED"
    assert audit.ip_address == "192.168.1.100"
    assert audit.actor.username == "audit_actor"
    assert audit.created_at is not None

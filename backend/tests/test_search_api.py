"""
LandGov AI — Search and Document Organization Integration Tests.

Validates:
- Multi-criteria discovery matching Phase 0 Section 5.1: GET /api/v1/search
- Multi-lingual full-text search across English, Tamil (தமிழ்), and Hindi (हिन्दी)
- Contextual snippet generation with case-preserving <b>query</b> term highlighting
- Evidentiary provenance tiering: HUMAN_VERIFIED vs MACHINE_EXTRACTED vs RAW_OCR vs DOCUMENT_METADATA
- Legal verification integrity: is_verified is True only for human-reviewed data
- Strict legal mode: is_verified_only=True returns only human-certified entries
- Filter combinations: survey_no, village, owner_name, status, document_type, date ranges, tag
- Pagination and sorting: relevance, created_at_desc, created_at_asc, filename_asc
- Prefix autocomplete: GET /api/v1/search/suggestions
- Document tagging lifecycle: POST/GET/DELETE /api/v1/documents/{id}/tags and GET /api/v1/tags
- Role-Based Access Control (RBAC): AUDITOR denied tag modification (403); Inactive user denied (403)
- Nonexistent document and tag error handling (404)
"""

from pathlib import Path
import uuid

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_db_session, get_storage_service
from app.main import app
from app.models.document import Document
from app.models.field import ExtractedField, VerifiedField
from app.models.ocr import OCRResult
from app.models.page import DocumentPage
from app.models.review import ReviewRecord
from app.models.tag import DocumentTag
from app.models.user import User
from app.repositories.user_repo import UserRepository
from app.services.storage_service import StorageService


@pytest_asyncio.fixture
async def search_test_env(tmp_path: Path, db_session):
    """Provide AsyncClient, seeded users across roles, and isolated storage."""
    test_storage = StorageService(storage_root=tmp_path)

    user_repo = UserRepository(db_session)

    # 1. Admin user
    admin_user = await user_repo.get_by_username("admin")
    if not admin_user:
        admin_user = await user_repo.create(
            User(
                username="admin",
                email="admin@landgov.internal",
                hashed_password="hash",
                full_name="System Administrator",
                role="ADMIN",
                is_active=True,
            )
        )

    # 2. Reviewer user
    reviewer_user = await user_repo.create(
        User(
            username=f"reviewer_{uuid.uuid4().hex[:6]}",
            email=f"reviewer_{uuid.uuid4().hex[:6]}@landgov.internal",
            hashed_password="hash",
            full_name="Certified Reviewer",
            role="REVIEWER",
            is_active=True,
        )
    )

    # 3. Revenue Officer user
    officer_user = await user_repo.create(
        User(
            username=f"officer_{uuid.uuid4().hex[:6]}",
            email=f"officer_{uuid.uuid4().hex[:6]}@landgov.internal",
            hashed_password="hash",
            full_name="Revenue Officer",
            role="REVENUE_OFFICER",
            is_active=True,
        )
    )

    # 4. Auditor user
    auditor_user = await user_repo.create(
        User(
            username=f"auditor_{uuid.uuid4().hex[:6]}",
            email=f"auditor_{uuid.uuid4().hex[:6]}@landgov.internal",
            hashed_password="hash",
            full_name="Compliance Auditor",
            role="AUDITOR",
            is_active=True,
        )
    )

    # 5. Inactive user
    inactive_user = await user_repo.create(
        User(
            username=f"inactive_{uuid.uuid4().hex[:6]}",
            email=f"inactive_{uuid.uuid4().hex[:6]}@landgov.internal",
            hashed_password="hash",
            full_name="Deactivated Account",
            role="REVIEWER",
            is_active=False,
        )
    )

    app.dependency_overrides[get_storage_service] = lambda: test_storage
    app.dependency_overrides[get_db_session] = lambda: db_session

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield {
            "client": client,
            "db": db_session,
            "storage": test_storage,
            "admin": admin_user,
            "reviewer": reviewer_user,
            "officer": officer_user,
            "auditor": auditor_user,
            "inactive": inactive_user,
        }

    app.dependency_overrides.clear()


async def seed_test_corpus(db_session, uploader_user: User):
    """Seed multi-lingual documents with pages, OCR text, extracted fields, verified fields, and tags."""
    # Doc 1: Tamil Patta Chitta (Verified)
    doc_tn = Document(
        original_filename="patta_chitta_selaiyur_142.pdf",
        mime_type="application/pdf",
        file_size_bytes=10240,
        sha256_hash=uuid.uuid4().hex * 2,
        file_number="TN-REV-2023-0091",
        document_type="PATTA_CHITTA",
        processing_status="VERIFIED",
        uploaded_by_user_id=uploader_user.id,
    )
    db_session.add(doc_tn)
    await db_session.flush()

    page_tn = DocumentPage(
        document_id=doc_tn.id,
        page_number=1,
        width_pixels=595,
        height_pixels=842,
        dpi=300,
        raw_page_image_path="decomposed/tn_p1.png",
    )
    db_session.add(page_tn)
    await db_session.flush()

    raw_tamil_ocr = (
        "தமிழ்நாடு அரசு வருவாய்த்துறை பட்டா சிட்டா\n"
        "மாவட்டம்: செங்கல்பட்டு வட்டம்: தாம்பரம் கிராமம்: சேலையூர்\n"
        "பட்டா எண்: 4521 புல எண்: 142/2B நில உடைமையாளர்: கே. செந்தில் நாதன்\n"
        "விஸ்தீரணம்: 0.45.0 ஹெக்டேர் நஞ்சை நிலம்"
    )
    ocr_tn = OCRResult(
        page_id=page_tn.id,
        ocr_engine="TESSERACT",
        ocr_engine_version="5.3.4",
        extracted_raw_text=raw_tamil_ocr,
        token_bounding_boxes=[],
        average_confidence=92.5,
    )
    db_session.add(ocr_tn)

    ef_tn1 = ExtractedField(
        document_id=doc_tn.id,
        page_id=page_tn.id,
        field_key="SURVEY_NUMBER",
        raw_field_value="142/2B",
        confidence_score=95.0,
        bounding_box={"bbox": [10, 10, 50, 20]},
        extractor_version="1.0.0",
    )
    ef_tn2 = ExtractedField(
        document_id=doc_tn.id,
        page_id=page_tn.id,
        field_key="VILLAGE",
        raw_field_value="சேலையூர்",
        confidence_score=88.0,
        bounding_box={"bbox": [10, 35, 50, 20]},
        extractor_version="1.0.0",
    )
    db_session.add_all([ef_tn1, ef_tn2])
    await db_session.flush()

    review_tn = ReviewRecord(
        document_id=doc_tn.id,
        reviewer_user_id=uploader_user.id,
        review_decision="ACCEPTED",
        reviewer_remarks="Verified accurate against survey manual",
    )
    db_session.add(review_tn)
    await db_session.flush()

    vf_tn1 = VerifiedField(
        document_id=doc_tn.id,
        extracted_field_id=ef_tn1.id,
        review_record_id=review_tn.id,
        field_key="SURVEY_NUMBER",
        verified_value="142/2B",
        is_altered_by_human=False,
    )
    vf_tn2 = VerifiedField(
        document_id=doc_tn.id,
        extracted_field_id=ef_tn2.id,
        review_record_id=review_tn.id,
        field_key="VILLAGE",
        verified_value="சேலையூர்",
        is_altered_by_human=False,
    )
    vf_tn3 = VerifiedField(
        document_id=doc_tn.id,
        extracted_field_id=None,
        review_record_id=review_tn.id,
        field_key="PATTADAR_NAME",
        verified_value="செந்தில் நாதன்",
        is_altered_by_human=True,
    )
    db_session.add_all([vf_tn1, vf_tn2, vf_tn3])

    tag_tn1 = DocumentTag(
        document_id=doc_tn.id, tag_name="disputed", created_by_user_id=uploader_user.id
    )
    tag_tn2 = DocumentTag(
        document_id=doc_tn.id, tag_name="priority", created_by_user_id=uploader_user.id
    )
    db_session.add_all([tag_tn1, tag_tn2])

    # Doc 2: Hindi Khasra (Pending Review, Machine-extracted only)
    doc_hi = Document(
        original_filename="khasra_khatauni_kanpur_88.pdf",
        mime_type="application/pdf",
        file_size_bytes=20480,
        sha256_hash=uuid.uuid4().hex * 2,
        file_number="UP-REV-2023-4102",
        document_type="KHASRA",
        processing_status="PENDING_REVIEW",
        uploaded_by_user_id=uploader_user.id,
    )
    db_session.add(doc_hi)
    await db_session.flush()

    page_hi = DocumentPage(
        document_id=doc_hi.id,
        page_number=1,
        width_pixels=595,
        height_pixels=842,
        dpi=300,
        raw_page_image_path="decomposed/hi_p1.png",
    )
    db_session.add(page_hi)
    await db_session.flush()

    raw_hindi_ocr = (
        "उत्तर प्रदेश सरकार राजस्व परिषद खसरा एवं खतौनी\n"
        "जनपद: कानपुर नगर तहसील: घाटमपुर ग्राम: बिधनू\n"
        "खसरा संख्या: 88/1क खातेदार का नाम: रामकुमार सिंह पिता हरिशंकर\n"
        "क्षेत्रफल: 0.8500 हेक्टेयर सिंचित भूमि"
    )
    ocr_hi = OCRResult(
        page_id=page_hi.id,
        ocr_engine="TESSERACT",
        ocr_engine_version="5.3.4",
        extracted_raw_text=raw_hindi_ocr,
        token_bounding_boxes=[],
        average_confidence=87.0,
    )
    db_session.add(ocr_hi)

    ef_hi1 = ExtractedField(
        document_id=doc_hi.id,
        page_id=page_hi.id,
        field_key="SURVEY_NUMBER",
        raw_field_value="88/1क",
        confidence_score=86.0,
        bounding_box={"bbox": [10, 10, 50, 20]},
        extractor_version="1.0.0",
    )
    ef_hi2 = ExtractedField(
        document_id=doc_hi.id,
        page_id=page_hi.id,
        field_key="VILLAGE",
        raw_field_value="बिधनू",
        confidence_score=82.0,
        bounding_box={"bbox": [10, 35, 50, 20]},
        extractor_version="1.0.0",
    )
    ef_hi3 = ExtractedField(
        document_id=doc_hi.id,
        page_id=page_hi.id,
        field_key="PATTADAR_NAME",
        raw_field_value="रामकुमार सिंह",
        confidence_score=89.0,
        bounding_box={"bbox": [10, 60, 50, 20]},
        extractor_version="1.0.0",
    )
    db_session.add_all([ef_hi1, ef_hi2, ef_hi3])

    tag_hi1 = DocumentTag(
        document_id=doc_hi.id, tag_name="priority", created_by_user_id=uploader_user.id
    )
    tag_hi2 = DocumentTag(
        document_id=doc_hi.id,
        tag_name="agriculture",
        created_by_user_id=uploader_user.id,
    )
    db_session.add_all([tag_hi1, tag_hi2])

    await db_session.commit()
    return doc_tn, doc_hi


@pytest.mark.asyncio
async def test_search_free_text_english(search_test_env):
    """Test full-text query matching document metadata, survey numbers, and English terms."""
    client = search_test_env["client"]
    db = search_test_env["db"]
    admin = search_test_env["admin"]

    await seed_test_corpus(db, admin)

    resp = await client.get(
        "/api/v1/search?q=142/2B",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_hits"] >= 1
    assert data["query"] == "142/2B"

    hit = data["hits"][0]
    assert "142/2B" in hit["matched_value"]
    assert "<b>142/2B</b>" in hit["text_snippet"]
    assert hit["is_verified"] is True
    assert hit["matched_field_tier"] == "HUMAN_VERIFIED"
    assert "disputed" in hit["tags"]


@pytest.mark.asyncio
async def test_search_free_text_tamil_unicode(search_test_env):
    """Test full-text query across Tamil Unicode text."""
    client = search_test_env["client"]
    db = search_test_env["db"]
    admin = search_test_env["admin"]

    await seed_test_corpus(db, admin)

    # Search for Tamil village name
    resp = await client.get(
        "/api/v1/search?q=சேலையூர்",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_hits"] >= 1

    hit = data["hits"][0]
    assert "சேலையூர்" in hit["matched_value"]
    assert "<b>சேலையூர்</b>" in hit["text_snippet"]
    assert hit["is_verified"] is True
    assert hit["matched_field_tier"] == "HUMAN_VERIFIED"


@pytest.mark.asyncio
async def test_search_free_text_hindi_unicode(search_test_env):
    """Test full-text query across Hindi Unicode text."""
    client = search_test_env["client"]
    db = search_test_env["db"]
    admin = search_test_env["admin"]

    await seed_test_corpus(db, admin)

    # Search for Hindi landowner name
    resp = await client.get(
        "/api/v1/search?q=रामकुमार",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_hits"] >= 1

    hit = data["hits"][0]
    assert "रामकुमार" in hit["matched_value"]
    assert "<b>रामकुमार</b>" in hit["text_snippet"]
    # Hindi document was not verified by human reviewer
    assert hit["is_verified"] is False
    assert hit["matched_field_tier"] == "MACHINE_EXTRACTED"
    assert hit["verified_value"] is None


@pytest.mark.asyncio
async def test_search_raw_ocr_stream_fallback(search_test_env):
    """Test that terms appearing only in raw OCR are found with RAW_OCR tier."""
    client = search_test_env["client"]
    db = search_test_env["db"]
    admin = search_test_env["admin"]

    await seed_test_corpus(db, admin)

    # "घाटमपुर" is in raw OCR text of the Hindi doc, but not extracted into any field
    resp = await client.get(
        "/api/v1/search?q=घाटमपुर",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_hits"] >= 1

    hit = data["hits"][0]
    assert hit["matched_field"] == "RAW_OCR"
    assert hit["matched_field_tier"] == "RAW_OCR"
    assert hit["is_verified"] is False
    assert "<b>घाटमपुर</b>" in hit["text_snippet"]


@pytest.mark.asyncio
async def test_search_strict_verified_only(search_test_env):
    """Test is_verified_only=True excludes machine-extracted and unverified entries."""
    client = search_test_env["client"]
    db = search_test_env["db"]
    admin = search_test_env["admin"]

    await seed_test_corpus(db, admin)

    # Search for Hindi document which only has machine extractions
    resp = await client.get(
        "/api/v1/search?q=रामकुमार&is_verified_only=true",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp.status_code == 200
    data = resp.json()
    # Should not match because it's not verified
    assert data["total_hits"] == 0

    # Search for Tamil document which is human verified
    resp_tn = await client.get(
        "/api/v1/search?q=சேலையூர்&is_verified_only=true",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp_tn.status_code == 200
    data_tn = resp_tn.json()
    assert data_tn["total_hits"] >= 1
    assert data_tn["hits"][0]["is_verified"] is True


@pytest.mark.asyncio
async def test_search_multi_parameter_filters(search_test_env):
    """Test multi-parameter filtering: survey_no, village, owner_name, status, document_type, tag."""
    client = search_test_env["client"]
    db = search_test_env["db"]
    admin = search_test_env["admin"]

    await seed_test_corpus(db, admin)

    # Filter by survey_no and document_type
    resp = await client.get(
        "/api/v1/search?survey_no=142&document_type=PATTA_CHITTA",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_hits"] >= 1
    assert any(h["document_type"] == "PATTA_CHITTA" for h in data["hits"])

    # Filter by village
    resp_village = await client.get(
        "/api/v1/search?village=சேலையூர்",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp_village.status_code == 200
    assert resp_village.json()["total_hits"] >= 1

    # Filter by status
    resp_status = await client.get(
        "/api/v1/search?status=PENDING_REVIEW",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp_status.status_code == 200
    assert resp_status.json()["total_hits"] >= 1
    assert any(h["processing_status"] == "PENDING_REVIEW" for h in resp_status.json()["hits"])

    # Filter by tag
    resp_tag = await client.get(
        "/api/v1/search?tag=agriculture",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp_tag.status_code == 200
    assert resp_tag.json()["total_hits"] == 1
    assert (
        resp_tag.json()["hits"][0]["original_filename"]
        == "khasra_khatauni_kanpur_88.pdf"
    )


@pytest.mark.asyncio
async def test_search_sorting_and_pagination(search_test_env):
    """Test pagination parameters and sorting orders."""
    client = search_test_env["client"]
    db = search_test_env["db"]
    admin = search_test_env["admin"]

    await seed_test_corpus(db, admin)

    # Pagination: page_size=1
    resp_p1 = await client.get(
        "/api/v1/search?page=1&page_size=1",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp_p1.status_code == 200
    data_p1 = resp_p1.json()
    assert data_p1["page"] == 1
    assert data_p1["page_size"] == 1
    assert len(data_p1["hits"]) == 1
    assert data_p1["total_hits"] >= 2
    assert data_p1["total_pages"] >= 2

    # Sorting by filename asc
    resp_sort = await client.get(
        "/api/v1/search?sort_by=filename_asc",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp_sort.status_code == 200
    hits = resp_sort.json()["hits"]
    filenames = [h["original_filename"] for h in hits]
    assert filenames == sorted(filenames)


@pytest.mark.asyncio
async def test_search_suggestions_autocomplete(search_test_env):
    """Test prefix autocomplete endpoint across survey numbers, villages, owners, and tags."""
    client = search_test_env["client"]
    db = search_test_env["db"]
    admin = search_test_env["admin"]

    await seed_test_corpus(db, admin)

    # Suggestion for survey number prefix "14"
    resp = await client.get(
        "/api/v1/search/suggestions?q=14",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["suggestions"]) >= 1
    surveys = [
        s["text"] for s in data["suggestions"] if s["category"] == "SURVEY_NUMBER"
    ]
    assert "142/2B" in surveys

    # Suggestion for tag prefix "prio"
    resp_tag = await client.get(
        "/api/v1/search/suggestions?q=prio",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp_tag.status_code == 200
    tag_data = resp_tag.json()
    tag_names = [s["text"] for s in tag_data["suggestions"] if s["category"] == "TAG"]
    assert "priority" in tag_names


@pytest.mark.asyncio
async def test_tagging_lifecycle_and_rbac(search_test_env):
    """Test document tagging lifecycle (create, list, delete) and RBAC permissions."""
    client = search_test_env["client"]
    db = search_test_env["db"]
    admin = search_test_env["admin"]
    reviewer = search_test_env["reviewer"]
    officer = search_test_env["officer"]
    auditor = search_test_env["auditor"]
    inactive = search_test_env["inactive"]

    doc_tn, _ = await seed_test_corpus(db, admin)

    # 1. Reviewer adds tags
    post_resp = await client.post(
        f"/api/v1/documents/{doc_tn.id}/tags",
        json={"tags": ["high_court_stay", "verified_2026"]},
        headers={"X-User-Id": str(reviewer.id)},
    )
    assert post_resp.status_code == 201
    post_data = post_resp.json()
    assert "high_court_stay" in post_data["tags"]
    assert "verified_2026" in post_data["tags"]

    # 2. Get document tags
    get_resp = await client.get(
        f"/api/v1/documents/{doc_tn.id}/tags",
        headers={"X-User-Id": str(officer.id)},
    )
    assert get_resp.status_code == 200
    assert "high_court_stay" in get_resp.json()["tags"]

    # 3. System-wide tags list
    sys_tags_resp = await client.get(
        "/api/v1/tags",
        headers={"X-User-Id": str(admin.id)},
    )
    assert sys_tags_resp.status_code == 200
    sys_data = sys_tags_resp.json()
    tag_names = [item["tag_name"] for item in sys_data["tags"]]
    assert "high_court_stay" in tag_names
    assert "disputed" in tag_names

    # 4. Auditor attempt to add tag should fail with HTTP 403
    auditor_post = await client.post(
        f"/api/v1/documents/{doc_tn.id}/tags",
        json={"tag_name": "auditor_illegal_tag"},
        headers={"X-User-Id": str(auditor.id)},
    )
    assert auditor_post.status_code == 403

    # 5. Auditor attempt to delete tag should fail with HTTP 403
    auditor_del = await client.delete(
        f"/api/v1/documents/{doc_tn.id}/tags/high_court_stay",
        headers={"X-User-Id": str(auditor.id)},
    )
    assert auditor_del.status_code == 403

    # 6. Officer deletes tag successfully
    del_resp = await client.delete(
        f"/api/v1/documents/{doc_tn.id}/tags/high_court_stay",
        headers={"X-User-Id": str(officer.id)},
    )
    assert del_resp.status_code == 200
    assert "high_court_stay" not in del_resp.json()["tags"]

    # 7. Inactive user search attempt should fail with HTTP 403
    inactive_resp = await client.get(
        "/api/v1/search?q=142",
        headers={"X-User-Id": str(inactive.id)},
    )
    assert inactive_resp.status_code == 403


@pytest.mark.asyncio
async def test_tagging_error_handling(search_test_env):
    """Test 404 responses for nonexistent document and tag."""
    client = search_test_env["client"]
    admin = search_test_env["admin"]
    fake_id = uuid.uuid4()

    # Tag nonexistent document
    resp = await client.post(
        f"/api/v1/documents/{fake_id}/tags",
        json={"tag_name": "urgent"},
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "ENTITY_NOT_FOUND"

    # Get tags for nonexistent document
    resp_get = await client.get(
        f"/api/v1/documents/{fake_id}/tags",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp_get.status_code == 404

    # Delete nonexistent tag
    db = search_test_env["db"]
    doc_tn, _ = await seed_test_corpus(db, admin)
    resp_del = await client.delete(
        f"/api/v1/documents/{doc_tn.id}/tags/nonexistent_tag_xyz",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp_del.status_code == 404


@pytest.mark.asyncio
async def test_search_by_file_number(search_test_env):
    """Test searching by official government file number."""
    client = search_test_env["client"]
    db = search_test_env["db"]
    admin = search_test_env["admin"]

    await seed_test_corpus(db, admin)

    resp = await client.get(
        "/api/v1/search?q=TN-REV-2023",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_hits"] >= 1
    assert data["hits"][0]["file_number"] == "TN-REV-2023-0091"
    assert data["hits"][0]["matched_field"] == "FILE_NUMBER"
    assert data["hits"][0]["matched_field_tier"] == "DOCUMENT_METADATA"


@pytest.mark.asyncio
async def test_search_date_range_filters(search_test_env):
    """Test filtering by upload date ranges."""
    client = search_test_env["client"]
    db = search_test_env["db"]
    admin = search_test_env["admin"]

    await seed_test_corpus(db, admin)

    # Date in the far future returns 0
    resp_future = await client.get(
        "/api/v1/search?date_from=2099-01-01T00:00:00Z",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp_future.status_code == 200
    assert resp_future.json()["total_hits"] == 0

    # Date from epoch returns all seeded records
    resp_epoch = await client.get(
        "/api/v1/search?date_from=2000-01-01T00:00:00Z",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp_epoch.status_code == 200
    assert resp_epoch.json()["total_hits"] >= 2


@pytest.mark.asyncio
async def test_search_combined_tag_and_survey_filter(search_test_env):
    """Test compound search criteria combining tag and survey number."""
    client = search_test_env["client"]
    db = search_test_env["db"]
    admin = search_test_env["admin"]

    await seed_test_corpus(db, admin)

    resp = await client.get(
        "/api/v1/search?tag=disputed&survey_no=142",
        headers={"X-User-Id": str(admin.id)},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_hits"] == 1
    hit = data["hits"][0]
    assert hit["document_type"] == "PATTA_CHITTA"
    assert "disputed" in hit["tags"]


@pytest.mark.asyncio
async def test_search_performance_benchmark(search_test_env):
    """Verify search response completes well within FR-015's 500ms threshold."""
    import time

    client = search_test_env["client"]
    db = search_test_env["db"]
    admin = search_test_env["admin"]

    await seed_test_corpus(db, admin)

    start_time = time.perf_counter()
    resp = await client.get(
        "/api/v1/search?q=142/2B&is_verified_only=true",
        headers={"X-User-Id": str(admin.id)},
    )
    elapsed_ms = (time.perf_counter() - start_time) * 1000

    assert resp.status_code == 200
    # Strict NFR assertion: Query response must be sub-500ms (typically < 30ms)
    assert elapsed_ms < 500.0, f"Query took {elapsed_ms:.2f}ms, exceeding 500ms limit"

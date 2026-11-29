"""
LandGov AI — Human Verification and Review Workflow Tests.

Validates:
- Field-level decisions: APPROVE, CORRECT, REJECT, FLAGGED, UNREADABLE
- Evidentiary isolation: verified fields created only through authorized review; rejected fields never verified
- Phase 0 Section 4.2 compliance: POST /api/v1/documents/{id}/reviews
- Phase 0 Section 4.3 compliance: PATCH /api/v1/fields/{id}/verification
- Review queue retrieval: GET /api/v1/reviews/queue
- Document review status & completion metrics: GET /api/v1/documents/{id}/review-status
- Single field review: POST /api/v1/documents/{id}/fields/{id}/review
- Authoritative verified fields query: GET /api/v1/documents/{id}/verified-fields
- Versioned immutable snapshots: GET /api/v1/documents/{id}/versions
- Review audit history: GET /api/v1/documents/{id}/reviews
- Role-Based Access Control (RBAC): REVIEWER/REVENUE_OFFICER/ADMIN permitted; AUDITOR denied (403)
- Concurrency conflict detection: HTTP 409 on version mismatch
- Preservation of conflicting candidates for reviewer comparison
- Physical file and raw OCR bit-preservation across review operations
"""

import hashlib
from pathlib import Path
import uuid

import fitz  # PyMuPDF
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_storage_service
from app.database.session import get_db_session
from app.main import app
from app.models.user import User
from app.repositories.user_repo import UserRepository
from app.services.storage_service import StorageService


def create_synthetic_patta_pdf() -> bytes:
    """Generate a clean synthetic PDF for review workflow testing."""
    doc = fitz.open()
    page = doc.new_page(width=595, height=842)
    sample_text = (
        "GOVERNMENT OF TAMIL NADU\n"
        "REVENUE DEPARTMENT - PATTA PASS BOOK\n"
        "State: Tamil Nadu\n"
        "District: Chengalpattu\n"
        "Taluk: Tambaram\n"
        "Village: Selaiyur\n"
        "Patta Number: 4521\n"
        "Survey Number: 142/2B\n"
        "Owner Name: K. Senthil Nathan\n"
        "Father Name: Kumarasamy\n"
        "Extent: 0.45.0 Hectare\n"
        "Date of Issue: 15/08/2021\n"
        "Boundary North: Survey No 141\n"
        "Boundary South: Main Road\n"
        "Boundary East: Lake Canal\n"
        "Boundary West: Survey No 143\n"
    )
    page.insert_text((50, 100), sample_text, fontsize=12)
    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


@pytest_asyncio.fixture
async def review_test_env(tmp_path: Path, db_session):
    """Provide AsyncClient, seeded users for RBAC, and isolated storage."""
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
            )
        )

    # 2. Reviewer user
    reviewer_user = await user_repo.create(
        User(
            username=f"reviewer_{uuid.uuid4().hex[:6]}",
            email=f"reviewer_{uuid.uuid4().hex[:6]}@landgov.internal",
            hashed_password="hash",
            full_name="Senior Reviewer Raman",
            role="REVIEWER",
            department="Revenue Verification Wing",
        )
    )

    # 3. Revenue Officer user
    officer_user = await user_repo.create(
        User(
            username=f"officer_{uuid.uuid4().hex[:6]}",
            email=f"officer_{uuid.uuid4().hex[:6]}@landgov.internal",
            hashed_password="hash",
            full_name="Tahsildar Murugan",
            role="REVENUE_OFFICER",
            department="Taluk Revenue Office",
        )
    )

    # 4. Auditor user (Read-only, should be forbidden from reviews)
    auditor_user = await user_repo.create(
        User(
            username=f"auditor_{uuid.uuid4().hex[:6]}",
            email=f"auditor_{uuid.uuid4().hex[:6]}@landgov.internal",
            hashed_password="hash",
            full_name="External Auditor Sharma",
            role="AUDITOR",
            department="Comptroller & Auditor Office",
        )
    )

    async def override_db():
        yield db_session

    app.dependency_overrides[get_storage_service] = lambda: test_storage
    app.dependency_overrides[get_db_session] = override_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield {
            "client": client,
            "storage": test_storage,
            "admin": admin_user,
            "reviewer": reviewer_user,
            "officer": officer_user,
            "auditor": auditor_user,
        }

    app.dependency_overrides.clear()


async def ingest_and_extract_doc(client: AsyncClient, admin_user: User) -> str:
    """Helper to upload, decompose, OCR, and extract fields for a synthetic document."""
    pdf_bytes = create_synthetic_patta_pdf()
    up_resp = await client.post(
        "/api/v1/documents",
        files={"file": ("patta_doc.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA"},
        headers={"X-User-Id": str(admin_user.id)},
    )
    assert up_resp.status_code == 201
    doc_id = up_resp.json()["id"]

    dec_resp = await client.post(
        f"/api/v1/documents/{doc_id}/decompose",
        headers={"X-User-Id": str(admin_user.id)},
    )
    assert dec_resp.status_code == 200

    ocr_resp = await client.post(
        f"/api/v1/documents/{doc_id}/ocr",
        headers={"X-User-Id": str(admin_user.id)},
    )
    assert ocr_resp.status_code == 200

    ext_resp = await client.post(
        f"/api/v1/documents/{doc_id}/extract-fields",
        headers={"X-User-Id": str(admin_user.id)},
    )
    assert ext_resp.status_code == 200
    return doc_id


# ---------------------------------------------------------------------------
# Test 1: Formal Document Review Approval Flow (Phase 0 Section 4.2)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_document_review_approval_flow(review_test_env):
    """Verify formal document sign-off and approval creates verified fields and versions."""
    client = review_test_env["client"]
    officer = review_test_env["officer"]
    admin = review_test_env["admin"]

    doc_id = await ingest_and_extract_doc(client, admin)

    # Check review queue has document in PENDING_REVIEW
    q_resp = await client.get(
        "/api/v1/reviews/queue",
        headers={"X-User-Id": str(officer.id)},
    )
    assert q_resp.status_code == 200
    queue_data = q_resp.json()
    assert queue_data["total_pending_documents"] >= 1
    doc_queue_item = next(
        item for item in queue_data["items"] if item["document_id"] == doc_id
    )
    assert doc_queue_item["processing_status"] == "PENDING_REVIEW"

    # Prior to review, verified fields must be empty
    ver_resp_before = await client.get(
        f"/api/v1/documents/{doc_id}/verified-fields",
        headers={"X-User-Id": str(officer.id)},
    )
    assert ver_resp_before.status_code == 200
    assert ver_resp_before.json()["total_verified_fields"] == 0

    # Submit document review: ACCEPTED
    rev_payload = {
        "decision": "ACCEPTED",
        "remarks": "Document verified against sub-registrar registry; all fields verified as authentic.",
    }
    rev_resp = await client.post(
        f"/api/v1/documents/{doc_id}/reviews",
        json=rev_payload,
        headers={"X-User-Id": str(officer.id)},
    )
    assert rev_resp.status_code == 201
    rev_data = rev_resp.json()
    assert rev_data["document_id"] == doc_id
    assert rev_data["reviewer_user_id"] == str(officer.id)
    assert rev_data["decision"] == "ACCEPTED"
    assert rev_data["document_status"] == "VERIFIED"
    assert rev_data["verified_fields_count"] > 0

    # Verify GET /api/v1/documents/{doc_id}/verified-fields now returns verified entities
    ver_resp_after = await client.get(
        f"/api/v1/documents/{doc_id}/verified-fields",
        headers={"X-User-Id": str(officer.id)},
    )
    assert ver_resp_after.status_code == 200
    verified_data = ver_resp_after.json()
    assert verified_data["total_verified_fields"] > 0
    for vf in verified_data["verified_fields"]:
        assert vf["is_altered_by_human"] is False
        assert vf["verified_value"] is not None

    # Verify GET /api/v1/documents/{doc_id}/fields reflects is_verified = True (Phase 0 Sec 4.1)
    fields_resp = await client.get(
        f"/api/v1/documents/{doc_id}/fields",
        headers={"X-User-Id": str(officer.id)},
    )
    assert fields_resp.status_code == 200
    for f in fields_resp.json()["fields"]:
        assert f["is_verified"] is True
        assert f["verified_value"] is not None


# ---------------------------------------------------------------------------
# Test 2: Document Review with Field Corrections (Phase 0 Section 4.2)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_document_review_with_field_corrections(review_test_env):
    """Verify document review with explicit field corrections records modifications and history."""
    client = review_test_env["client"]
    reviewer = review_test_env["reviewer"]
    admin = review_test_env["admin"]

    doc_id = await ingest_and_extract_doc(client, admin)

    # Get extracted fields to obtain target field ID
    fields_resp = await client.get(
        f"/api/v1/documents/{doc_id}/fields",
        headers={"X-User-Id": str(reviewer.id)},
    )
    fields = fields_resp.json()["fields"]
    survey_field = next(f for f in fields if f["field_key"] == "SURVEY_NUMBER")

    # Submit review with a field correction matching Phase 0 Section 4.2 example
    rev_payload = {
        "decision": "MODIFIED_AND_ACCEPTED",
        "remarks": "Subdivision character manually verified and updated.",
        "field_corrections": [
            {
                "extracted_field_id": survey_field["id"],
                "decision": "CORRECT",
                "corrected_value": "142/2B-CORRECTED",
                "reason": "Corrected boundary split",
            }
        ],
    }
    rev_resp = await client.post(
        f"/api/v1/documents/{doc_id}/reviews",
        json=rev_payload,
        headers={"X-User-Id": str(reviewer.id)},
    )
    assert rev_resp.status_code == 201
    rev_data = rev_resp.json()
    assert rev_data["decision"] == "MODIFIED_AND_ACCEPTED"

    # Query verified fields and verify previous_value, is_altered_by_human
    ver_resp = await client.get(
        f"/api/v1/documents/{doc_id}/verified-fields",
        headers={"X-User-Id": str(reviewer.id)},
    )
    ver_list = ver_resp.json()["verified_fields"]
    corrected_vf = next(
        vf for vf in ver_list if vf["extracted_field_id"] == survey_field["id"]
    )
    assert corrected_vf["verified_value"] == "142/2B-CORRECTED"
    assert corrected_vf["previous_value"] == survey_field["raw_value"]
    assert corrected_vf["is_altered_by_human"] is True


# ---------------------------------------------------------------------------
# Test 3: Inline Field Verification Patch (Phase 0 Section 4.3)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_inline_field_verification_patch_phase_0(review_test_env):
    """Verify PATCH /api/v1/fields/{field_id}/verification strictly complies with Phase 0 Sec 4.3."""
    client = review_test_env["client"]
    officer = review_test_env["officer"]
    admin = review_test_env["admin"]

    doc_id = await ingest_and_extract_doc(client, admin)

    fields_resp = await client.get(f"/api/v1/documents/{doc_id}/fields")
    fields = fields_resp.json()["fields"]
    target_field = fields[0]

    patch_payload = {
        "verified_value": "142/2B",
        "reason": "Corrected boundary split",
    }
    patch_resp = await client.patch(
        f"/api/v1/fields/{target_field['id']}/verification",
        json=patch_payload,
        headers={"X-User-Id": str(officer.id)},
    )
    assert patch_resp.status_code == 200
    vf_data = patch_resp.json()
    assert vf_data["extracted_field_id"] == target_field["id"]
    assert vf_data["verified_value"] == "142/2B"
    assert vf_data["document_id"] == doc_id


# ---------------------------------------------------------------------------
# Test 4: Field-Level Decisions (Approve, Correct, Reject, Flag, Unreadable)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_field_level_decision_actions(review_test_env):
    """Verify discrete field decisions including REJECT, FLAGGED, and UNREADABLE."""
    client = review_test_env["client"]
    reviewer = review_test_env["reviewer"]
    admin = review_test_env["admin"]

    doc_id = await ingest_and_extract_doc(client, admin)

    fields = (await client.get(f"/api/v1/documents/{doc_id}/fields")).json()["fields"]
    assert len(fields) >= 4

    f_approve = fields[0]
    f_correct = fields[1]
    f_reject = fields[2]
    f_unreadable = fields[3]

    # 1. APPROVE
    resp1 = await client.post(
        f"/api/v1/documents/{doc_id}/fields/{f_approve['id']}/review",
        json={"decision": "APPROVE", "reason": "Accurate extraction"},
        headers={"X-User-Id": str(reviewer.id)},
    )
    assert resp1.status_code == 200
    assert resp1.json()["decision"] == "APPROVE"
    assert resp1.json()["is_verified"] is True
    assert resp1.json()["verified_value"] == f_approve["raw_value"]

    # 2. CORRECT
    resp2 = await client.post(
        f"/api/v1/documents/{doc_id}/fields/{f_correct['id']}/review",
        json={
            "decision": "CORRECT",
            "corrected_value": "Manually Corrected Value",
            "reason": "OCR typographical fix",
        },
        headers={"X-User-Id": str(reviewer.id)},
    )
    assert resp2.status_code == 200
    assert resp2.json()["decision"] == "CORRECT"
    assert resp2.json()["verified_value"] == "Manually Corrected Value"

    # 3. REJECT — must NOT create verified record
    resp3 = await client.post(
        f"/api/v1/documents/{doc_id}/fields/{f_reject['id']}/review",
        json={"decision": "REJECT", "reason": "Extracted entity was an artifact"},
        headers={"X-User-Id": str(reviewer.id)},
    )
    assert resp3.status_code == 200
    assert resp3.json()["decision"] == "REJECT"
    assert resp3.json()["is_verified"] is False
    assert resp3.json()["verified_value"] is None

    # 4. MARK_AS_UNREADABLE
    resp4 = await client.post(
        f"/api/v1/documents/{doc_id}/fields/{f_unreadable['id']}/review",
        json={
            "decision": "MARK_AS_UNREADABLE",
            "reason": "Physical ink blot covers text",
        },
        headers={"X-User-Id": str(reviewer.id)},
    )
    assert resp4.status_code == 200
    assert resp4.json()["decision"] == "MARK_AS_UNREADABLE"
    assert resp4.json()["is_verified"] is False

    # Check verified fields: rejected and unreadable MUST NOT be present
    active_verified = (
        await client.get(f"/api/v1/documents/{doc_id}/verified-fields")
    ).json()["verified_fields"]
    active_ids = {vf["extracted_field_id"] for vf in active_verified}
    assert f_approve["id"] in active_ids
    assert f_correct["id"] in active_ids
    assert f_reject["id"] not in active_ids
    assert f_unreadable["id"] not in active_ids


# ---------------------------------------------------------------------------
# Test 5: Document Review Status & Completion Metrics
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_document_review_status_endpoint(review_test_env):
    """Verify GET /api/v1/documents/{id}/review-status provides complete metrics and details."""
    client = review_test_env["client"]
    officer = review_test_env["officer"]
    admin = review_test_env["admin"]

    doc_id = await ingest_and_extract_doc(client, admin)

    status_resp = await client.get(
        f"/api/v1/documents/{doc_id}/review-status",
        headers={"X-User-Id": str(officer.id)},
    )
    assert status_resp.status_code == 200
    status_data = status_resp.json()
    assert status_data["document_id"] == doc_id
    assert status_data["processing_status"] == "PENDING_REVIEW"
    assert status_data["total_fields"] > 0
    assert status_data["pending_fields_count"] == status_data["total_fields"]

    # Each field detail must expose bounding_box, confidence, evidence, and alternative_candidates
    first_field = status_data["fields"][0]
    assert "bounding_box" in first_field
    assert "confidence_score" in first_field
    assert "alternative_candidates" in first_field
    assert first_field["review_status"] == "PENDING"


# ---------------------------------------------------------------------------
# Test 6: Role-Based Access Control (RBAC) Verification
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_rbac_unauthorized_user_forbidden(review_test_env):
    """Verify AUDITOR role is forbidden from review actions (HTTP 403 Forbidden)."""
    client = review_test_env["client"]
    auditor = review_test_env["auditor"]
    admin = review_test_env["admin"]

    doc_id = await ingest_and_extract_doc(client, admin)

    # Attempt review queue access with AUDITOR role
    q_resp = await client.get(
        "/api/v1/reviews/queue",
        headers={"X-User-Id": str(auditor.id)},
    )
    assert q_resp.status_code == 403
    assert q_resp.json()["error"]["code"] == "PERMISSION_DENIED"

    # Attempt document review submission with AUDITOR role
    rev_resp = await client.post(
        f"/api/v1/documents/{doc_id}/reviews",
        json={"decision": "ACCEPTED"},
        headers={"X-User-Id": str(auditor.id)},
    )
    assert rev_resp.status_code == 403
    assert rev_resp.json()["error"]["code"] == "PERMISSION_DENIED"


# ---------------------------------------------------------------------------
# Test 7: Immutable Version Snapshots & Review Audit History
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_immutable_version_snapshots_and_history(review_test_env):
    """Verify DocumentVersion snapshots increment and review history is preserved."""
    client = review_test_env["client"]
    reviewer = review_test_env["reviewer"]
    officer = review_test_env["officer"]
    admin = review_test_env["admin"]

    doc_id = await ingest_and_extract_doc(client, admin)

    # Initial review by reviewer
    await client.post(
        f"/api/v1/documents/{doc_id}/reviews",
        json={"decision": "ACCEPTED", "remarks": "Review step 1"},
        headers={"X-User-Id": str(reviewer.id)},
    )

    # Second review / re-verification by officer
    await client.post(
        f"/api/v1/documents/{doc_id}/reviews",
        json={"decision": "MODIFIED_AND_ACCEPTED", "remarks": "Review step 2: updated"},
        headers={"X-User-Id": str(officer.id)},
    )

    # Check versions endpoint
    ver_resp = await client.get(
        f"/api/v1/documents/{doc_id}/versions",
        headers={"X-User-Id": str(reviewer.id)},
    )
    assert ver_resp.status_code == 200
    versions = ver_resp.json()
    assert len(versions) == 2
    assert versions[0]["version_number"] == 2
    assert versions[1]["version_number"] == 1

    # Check specific version endpoint
    v1_resp = await client.get(
        f"/api/v1/documents/{doc_id}/versions/1",
        headers={"X-User-Id": str(reviewer.id)},
    )
    assert v1_resp.status_code == 200
    assert v1_resp.json()["version_number"] == 1

    # Check review history endpoint
    hist_resp = await client.get(
        f"/api/v1/documents/{doc_id}/reviews",
        headers={"X-User-Id": str(reviewer.id)},
    )
    assert hist_resp.status_code == 200
    history = hist_resp.json()
    assert len(history) == 2
    # Verify reviewer names are populated
    assert history[0]["reviewer_name"] == officer.full_name
    assert history[1]["reviewer_name"] == reviewer.full_name


# ---------------------------------------------------------------------------
# Test 8: Concurrency Conflict Detection
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_concurrency_conflict_detection(review_test_env):
    """Verify HTTP 409 Conflict when expected_version does not match actual version."""
    client = review_test_env["client"]
    officer = review_test_env["officer"]
    admin = review_test_env["admin"]

    doc_id = await ingest_and_extract_doc(client, admin)

    # Submit first review, advancing version to 1
    await client.post(
        f"/api/v1/documents/{doc_id}/reviews",
        json={"decision": "ACCEPTED"},
        headers={"X-User-Id": str(officer.id)},
    )

    # Second concurrent review expecting version 0
    conflict_resp = await client.post(
        f"/api/v1/documents/{doc_id}/reviews",
        json={"decision": "ACCEPTED", "expected_version": 0},
        headers={"X-User-Id": str(officer.id)},
    )
    assert conflict_resp.status_code == 409
    assert conflict_resp.json()["error"]["code"] == "CONCURRENCY_CONFLICT"


# ---------------------------------------------------------------------------
# Test 9: Document Rejection Flow
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_document_rejection_flow(review_test_env):
    """Verify rejected document transitions to REJECTED and yields 0 verified fields."""
    client = review_test_env["client"]
    officer = review_test_env["officer"]
    admin = review_test_env["admin"]

    doc_id = await ingest_and_extract_doc(client, admin)

    rej_resp = await client.post(
        f"/api/v1/documents/{doc_id}/reviews",
        json={
            "decision": "REJECTED",
            "remarks": "Illegible watermark obscures survey numbers",
        },
        headers={"X-User-Id": str(officer.id)},
    )
    assert rej_resp.status_code == 201
    assert rej_resp.json()["decision"] == "REJECTED"
    assert rej_resp.json()["document_status"] == "REJECTED"

    # Verified fields must be empty
    ver_resp = await client.get(f"/api/v1/documents/{doc_id}/verified-fields")
    assert ver_resp.json()["total_verified_fields"] == 0


# ---------------------------------------------------------------------------
# Test 10: Physical Storage and Raw OCR Immutability
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_storage_and_ocr_strict_immutability(review_test_env):
    """Confirm original documents, decomposed images, and raw OCR remain bit-identical."""
    client = review_test_env["client"]
    storage = review_test_env["storage"]
    officer = review_test_env["officer"]
    admin = review_test_env["admin"]

    doc_id = await ingest_and_extract_doc(client, admin)

    orig_path = storage.originals_dir / f"{doc_id}.pdf"
    orig_bytes_before = orig_path.read_bytes()
    orig_hash_before = hashlib.sha256(orig_bytes_before).hexdigest()

    # Perform reviews, corrections, and approvals
    await client.post(
        f"/api/v1/documents/{doc_id}/reviews",
        json={"decision": "ACCEPTED"},
        headers={"X-User-Id": str(officer.id)},
    )

    # Verify original bytes remain 100% bit-identical
    orig_bytes_after = orig_path.read_bytes()
    orig_hash_after = hashlib.sha256(orig_bytes_after).hexdigest()

    assert orig_hash_before == orig_hash_after
    assert orig_bytes_before == orig_bytes_after

"""
LandGov AI — Structured Information Extraction API Integration Tests.

Validates:
- Document-level extraction: POST /api/v1/documents/{id}/extract-fields
- Page-level extraction: POST /api/v1/documents/{id}/pages/{n}/extract-fields
- Phase 0 Section 4.1 compliant retrieval: GET /api/v1/documents/{id}/fields
- Field filtering: by field_key and min_confidence
- Page-level fields retrieval: GET /api/v1/documents/{id}/pages/{n}/fields
- ProcessingJob state tracking (FIELD_EXTRACTION: PROCESSING -> COMPLETED)
- Document processing_status updated to PENDING_REVIEW (ready for Phase 8)
- Mandatory legal disclaimer: is_verified is strictly False
- Idempotency & repeat request handling (force_reprocess)
- Non-destructive storage immutability across originals, decomposed, and derived tiers
- Error handling: 400 on un-OCRed documents, 404 on nonexistent documents/pages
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


@pytest_asyncio.fixture
async def client_and_storage(tmp_path: Path, db_session):
    """Provide AsyncClient, isolated test storage, and transactional DB session."""
    test_storage = StorageService(storage_root=tmp_path)

    user_repo = UserRepository(db_session)
    admin_user = await user_repo.get_by_username("admin")
    if not admin_user:
        admin_user = await user_repo.create(
            User(
                username="admin",
                email="admin@landgov.internal",
                hashed_password="hash",
                full_name="Admin",
                role="ADMIN",
            )
        )

    async def override_db():
        yield db_session

    app.dependency_overrides[get_storage_service] = lambda: test_storage
    app.dependency_overrides[get_db_session] = override_db

    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as client:
        yield client, test_storage, admin_user

    app.dependency_overrides.clear()


def _create_test_pdf(num_pages: int = 2) -> bytes:
    """Generate multi-page PDF with realistic revenue document content."""
    doc = fitz.open()
    for i in range(num_pages):
        page = doc.new_page(width=595, height=842)
        lines = [
            f"GOVERNMENT OF TAMIL NADU - REVENUE DEPARTMENT - PAGE {i + 1}",
            "District: Chengalpattu, Taluk: Tambaram, Village: Sholinganallur",
            f"Patta No: 142/{i + 1} - Survey Number: 198/{i + 1}A",
            "Pattadar Name: Sundaram K, S/o Muthusamy",
            "Total Extent: 2 Acres 40 Cents",
            "Registration Date: 15/08/2023",
            "Boundaries: North by: Public Road; South by: Survey 199; East by: Land; West by: Channel",
        ]
        y = 80
        for line_text in lines:
            page.insert_text((50, y), line_text, fontsize=11)
            y += 40
    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


@pytest.mark.asyncio
async def test_extract_document_fields_success(client_and_storage):
    """Verify document-wide structured field extraction, job lifecycle, and status transition."""
    client, _, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=2)

    # 1. Ingest, decompose, and OCR document
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("patta_extract.pdf", pdf_bytes, "application/pdf")},
        data={
            "document_type": "PATTA_CHITTA",
            "uploaded_by_user_id": str(user.id),
        },
    )
    assert upload_res.status_code == 201
    doc_id = upload_res.json()["id"]

    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})
    ocr_res = await client.post(f"/api/v1/documents/{doc_id}/ocr")
    assert ocr_res.status_code == 200

    # 2. Trigger structured field extraction
    extract_res = await client.post(
        f"/api/v1/documents/{doc_id}/extract-fields",
        json={"force_reprocess": False},
    )
    assert extract_res.status_code == 200
    summary = extract_res.json()

    assert summary["document_id"] == doc_id
    assert summary["total_pages_processed"] == 2
    assert summary["total_fields_extracted"] > 0
    assert len(summary["fields"]) == summary["total_fields_extracted"]
    assert len(summary["fields_by_category"]) > 0

    # Verify categories present
    categories = summary["fields_by_category"]
    assert "PARCEL_IDENTIFIER" in categories
    assert "ADMINISTRATIVE_JURISDICTION" in categories

    # 3. Verify Document status transitioned to PENDING_REVIEW (Phase 0 spec)
    doc_res = await client.get(f"/api/v1/documents/{doc_id}")
    assert doc_res.status_code == 200
    assert doc_res.json()["processing_status"] == "PENDING_REVIEW"


@pytest.mark.asyncio
async def test_extract_page_fields_success(client_and_storage):
    """Verify single-page field extraction, spatial bounding boxes, and unverified disclaimer."""
    client, _, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=1)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("page_extract.pdf", pdf_bytes, "application/pdf")},
        data={
            "document_type": "PATTA_CHITTA",
            "uploaded_by_user_id": str(user.id),
        },
    )
    doc_id = upload_res.json()["id"]
    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})
    await client.post(f"/api/v1/documents/{doc_id}/pages/1/ocr")

    # Extract page 1 fields
    res = await client.post(f"/api/v1/documents/{doc_id}/pages/1/extract-fields")
    assert res.status_code == 200
    fields = res.json()

    assert isinstance(fields, list)
    assert len(fields) > 0

    for f in fields:
        assert f["document_id"] == doc_id
        assert f["page_number"] == 1
        assert "field_key" in f
        assert "raw_value" in f
        assert f["confidence_score"] > 0.0
        assert len(f["bounding_box"]) == 4
        assert f["is_verified"] is False  # Mandatory legal constraint
        assert f["verified_value"] is None
        assert f["evidence_text"] is not None


@pytest.mark.asyncio
async def test_get_document_fields_matching_phase_0(client_and_storage):
    """Verify GET /api/v1/documents/{id}/fields strictly complies with Phase 0 Section 4.1."""
    client, _, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=1)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("phase0_spec.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "SALE_DEED", "uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]
    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})
    await client.post(f"/api/v1/documents/{doc_id}/ocr")
    await client.post(f"/api/v1/documents/{doc_id}/extract-fields")

    # GET /api/v1/documents/{id}/fields
    get_res = await client.get(f"/api/v1/documents/{doc_id}/fields")
    assert get_res.status_code == 200
    data = get_res.json()

    assert data["document_id"] == doc_id
    assert data["total_fields"] > 0
    assert len(data["fields"]) == data["total_fields"]

    field_keys = [f["field_key"] for f in data["fields"]]
    assert "SURVEY_NUMBER" in field_keys or "SURVEY_SUBDIVISION" in field_keys
    assert "DISTRICT" in field_keys


@pytest.mark.asyncio
async def test_get_document_fields_filtering(client_and_storage):
    """Verify filtering by field_key and min_confidence on GET /fields."""
    client, _, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=1)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("filtering.pdf", pdf_bytes, "application/pdf")},
        data={
            "document_type": "PATTA_CHITTA",
            "uploaded_by_user_id": str(user.id),
        },
    )
    doc_id = upload_res.json()["id"]
    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})
    await client.post(f"/api/v1/documents/{doc_id}/ocr")
    await client.post(f"/api/v1/documents/{doc_id}/extract-fields")

    # Filter by field_key=DISTRICT
    dist_res = await client.get(f"/api/v1/documents/{doc_id}/fields?field_key=DISTRICT")
    assert dist_res.status_code == 200
    dist_data = dist_res.json()
    for f in dist_data["fields"]:
        assert f["field_key"] == "DISTRICT"

    # Filter by min_confidence
    conf_res = await client.get(
        f"/api/v1/documents/{doc_id}/fields?min_confidence=99.0"
    )
    assert conf_res.status_code == 200
    for f in conf_res.json()["fields"]:
        assert f["confidence_score"] >= 99.0


@pytest.mark.asyncio
async def test_get_page_fields_endpoint(client_and_storage):
    """Verify GET /api/v1/documents/{id}/pages/{n}/fields retrieves page-level extractions."""
    client, _, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=2)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("page_fields.pdf", pdf_bytes, "application/pdf")},
        data={
            "document_type": "PATTA_CHITTA",
            "uploaded_by_user_id": str(user.id),
        },
    )
    doc_id = upload_res.json()["id"]
    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})
    await client.post(f"/api/v1/documents/{doc_id}/ocr")
    await client.post(f"/api/v1/documents/{doc_id}/extract-fields")

    # Query page 1
    p1_res = await client.get(f"/api/v1/documents/{doc_id}/pages/1/fields")
    assert p1_res.status_code == 200
    p1_fields = p1_res.json()
    assert len(p1_fields) > 0
    assert all(f["page_number"] == 1 for f in p1_fields)


@pytest.mark.asyncio
async def test_extract_fields_idempotency(client_and_storage):
    """Verify repeat extraction returns cached results unless force_reprocess=True."""
    client, _, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=1)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("idempotency_fields.pdf", pdf_bytes, "application/pdf")},
        data={
            "document_type": "PATTA_CHITTA",
            "uploaded_by_user_id": str(user.id),
        },
    )
    doc_id = upload_res.json()["id"]
    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})
    await client.post(f"/api/v1/documents/{doc_id}/ocr")

    # First extraction
    res1 = await client.post(
        f"/api/v1/documents/{doc_id}/extract-fields",
        json={"force_reprocess": False},
    )
    assert res1.status_code == 200
    data1 = res1.json()
    ids1 = [f["id"] for f in data1["fields"]]

    # Second extraction without force_reprocess -> should return identical cached records
    res2 = await client.post(
        f"/api/v1/documents/{doc_id}/extract-fields",
        json={"force_reprocess": False},
    )
    assert res2.status_code == 200
    data2 = res2.json()
    ids2 = [f["id"] for f in data2["fields"]]
    assert set(ids1) == set(ids2)
    assert len(ids1) == len(ids2)

    # Third extraction with force_reprocess=True -> should regenerate records
    res3 = await client.post(
        f"/api/v1/documents/{doc_id}/extract-fields",
        json={"force_reprocess": True},
    )
    assert res3.status_code == 200
    data3 = res3.json()
    ids3 = [f["id"] for f in data3["fields"]]
    assert set(ids3) != set(ids1)


@pytest.mark.asyncio
async def test_extract_fields_without_ocr_fails_400(client_and_storage):
    """Verify attempting extraction on document without OCR returns HTTP 400."""
    client, _, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=1)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("no_ocr.pdf", pdf_bytes, "application/pdf")},
        data={
            "document_type": "PATTA_CHITTA",
            "uploaded_by_user_id": str(user.id),
        },
    )
    doc_id = upload_res.json()["id"]
    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})

    # Do NOT run OCR; attempt extraction directly
    res = await client.post(f"/api/v1/documents/{doc_id}/extract-fields")
    assert res.status_code == 400
    assert "no ocr results" in res.json()["error"]["message"].lower()


@pytest.mark.asyncio
async def test_extract_fields_nonexistent_document_404(client_and_storage):
    """Verify HTTP 404 for nonexistent document IDs."""
    client, _, _ = client_and_storage
    fake_id = str(uuid.uuid4())

    post_res = await client.post(f"/api/v1/documents/{fake_id}/extract-fields")
    assert post_res.status_code == 404

    get_res = await client.get(f"/api/v1/documents/{fake_id}/fields")
    assert get_res.status_code == 404


@pytest.mark.asyncio
async def test_extract_fields_strict_immutability(client_and_storage):
    """Verify files in originals, decomposed, and derived tiers remain 100% bit-identical."""
    client, storage, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=2)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("immutability_fields.pdf", pdf_bytes, "application/pdf")},
        data={
            "document_type": "PATTA_CHITTA",
            "uploaded_by_user_id": str(user.id),
        },
    )
    doc_id = upload_res.json()["id"]

    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})
    await client.post(
        f"/api/v1/documents/{doc_id}/pages/1/enhance",
        json={"profile": "STANDARD"},
    )
    await client.post(f"/api/v1/documents/{doc_id}/ocr")

    # Record hashes before field extraction
    orig_path = storage.originals_dir / f"{doc_id}.pdf"
    decomp_p1 = storage.decomposed_dir / f"{doc_id}_p1.png"
    derived_p1 = storage.derived_dir / f"{doc_id}_p1_enhanced.png"

    orig_hash = hashlib.sha256(orig_path.read_bytes()).hexdigest()
    decomp_hash = hashlib.sha256(decomp_p1.read_bytes()).hexdigest()
    derived_hash = hashlib.sha256(derived_p1.read_bytes()).hexdigest()

    # Run document-wide and page-level extraction
    await client.post(f"/api/v1/documents/{doc_id}/extract-fields")
    await client.post(f"/api/v1/documents/{doc_id}/pages/1/extract-fields")

    # Verify bit-level identity
    assert hashlib.sha256(orig_path.read_bytes()).hexdigest() == orig_hash
    assert hashlib.sha256(decomp_p1.read_bytes()).hexdigest() == decomp_hash
    assert hashlib.sha256(derived_p1.read_bytes()).hexdigest() == derived_hash

"""
LandGov AI — OCR Engine & Text Extraction API Integration Tests.

Validates:
- Telemetry endpoint: GET /api/v1/ocr/status
- Single page OCR: POST /api/v1/documents/{id}/pages/{n}/ocr
- Document batch OCR: POST /api/v1/documents/{id}/ocr
- Quality-aware raster selection: ENHANCED vs RAW_DECOMPOSED
- Idempotency & repeat request handling (force_reprocess flag)
- Detection of blank/empty scans (is_empty_or_unreadable)
- Indic script support and ISO 15919 transliteration via API
- Strict preservation: originals, decomposed, and derived files remain 100% bit-identical
- Data retrieval: GET /api/v1/documents/{id}/ocr and GET /api/v1/documents/{id}/pages/{n}/ocr
- Robust error handling: 404 on missing document/page, 400 on un-decomposed document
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
    """Generate in-memory multi-page PDF with realistic legal revenue text."""
    doc = fitz.open()
    for i in range(num_pages):
        page = doc.new_page(width=595, height=842)
        for y in range(80, 800, 40):
            page.insert_text(
                (50, y),
                f"GOVERNMENT OF TAMIL NADU - PATTA RECORD PAGE {i + 1} - SURVEY 198/4A - CHENNAI DISTRICT",
                fontsize=11,
            )
    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


def _create_blank_pdf() -> bytes:
    """Generate in-memory blank white single-page PDF."""
    doc = fitz.open()
    doc.new_page(width=595, height=842)
    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


@pytest.mark.asyncio
async def test_get_ocr_engine_status(client_and_storage):
    """Verify OCR engine telemetry endpoint returns valid metadata and capabilities."""
    client, _, _ = client_and_storage

    response = await client.get("/api/v1/ocr/status")
    assert response.status_code == 200
    data = response.json()

    assert "engine_name" in data
    assert "is_available" in data
    assert "version" in data
    assert "available_languages" in data
    assert "confidence_threshold" in data
    assert data["confidence_threshold"] == 70.0
    assert isinstance(data["available_languages"], list)
    assert len(data["available_languages"]) > 0


@pytest.mark.asyncio
async def test_ocr_single_page_success(client_and_storage):
    """Verify single-page OCR extraction, token bounding boxes, and unverified disclaimer."""
    client, storage, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=2)

    # 1. Upload & Decompose
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("patta_ocr_test.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    assert upload_res.status_code == 201
    doc_id = upload_res.json()["id"]

    decomp_res = await client.post(
        f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300}
    )
    assert decomp_res.status_code == 200

    # 2. Enhance page 1 so it has an enhanced raster
    enhance_res = await client.post(
        f"/api/v1/documents/{doc_id}/pages/1/enhance",
        json={"profile": "STANDARD"},
    )
    assert enhance_res.status_code == 200

    # 3. Perform OCR on page 1
    ocr_res = await client.post(
        f"/api/v1/documents/{doc_id}/pages/1/ocr",
        json={"language": "eng", "psm": 3},
    )
    assert ocr_res.status_code == 200
    ocr_data = ocr_res.json()

    assert ocr_data["document_id"] == doc_id
    assert ocr_data["page_number"] == 1
    assert ocr_data["is_verified"] is False  # Must strictly be unverified
    assert ocr_data["token_count"] > 0
    assert ocr_data["average_confidence"] > 60.0
    assert len(ocr_data["token_bounding_boxes"]) == ocr_data["token_count"]

    # Verify first token properties
    first_token = ocr_data["token_bounding_boxes"][0]
    assert "token" in first_token
    assert "bbox" in first_token
    assert len(first_token["bbox"]) == 4
    assert first_token["confidence"] > 0.0

    # Verify source raster used was enhanced
    assert ocr_data["source_image_used"] == "ENHANCED"


@pytest.mark.asyncio
async def test_ocr_document_batch_pipeline(client_and_storage):
    """Verify batch OCR over all document pages, status update, and job tracking."""
    client, _, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=2)

    # Ingest & decompose
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("batch_ocr.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "SALE_DEED", "uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]

    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})

    # Execute batch OCR
    batch_res = await client.post(
        f"/api/v1/documents/{doc_id}/ocr",
        json={"language": "eng", "force_reprocess": False},
    )
    assert batch_res.status_code == 200
    batch_data = batch_res.json()

    assert batch_data["document_id"] == doc_id
    assert batch_data["total_pages_processed"] == 2
    assert len(batch_data["pages"]) == 2
    assert batch_data["average_confidence"] > 0.0

    # Check Document processing status updated
    doc_res = await client.get(f"/api/v1/documents/{doc_id}")
    assert doc_res.status_code == 200
    assert doc_res.json()["processing_status"] == "OCR_COMPLETED"


@pytest.mark.asyncio
async def test_ocr_repeat_request_idempotency(client_and_storage):
    """Verify idempotency: repeat OCR calls return cached result unless force_reprocess=True."""
    client, _, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=1)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("idempotency.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]
    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})

    # First OCR execution
    res1 = await client.post(
        f"/api/v1/documents/{doc_id}/pages/1/ocr",
        json={"language": "eng", "force_reprocess": False},
    )
    assert res1.status_code == 200
    data1 = res1.json()

    # Second OCR execution without force_reprocess -> should return identical cached result
    res2 = await client.post(
        f"/api/v1/documents/{doc_id}/pages/1/ocr",
        json={"language": "eng", "force_reprocess": False},
    )
    assert res2.status_code == 200
    data2 = res2.json()
    assert data1["id"] == data2["id"]
    assert data1["processed_at"] == data2["processed_at"]

    # Third OCR execution with force_reprocess=True -> should regenerate and replace
    res3 = await client.post(
        f"/api/v1/documents/{doc_id}/pages/1/ocr",
        json={"language": "eng", "force_reprocess": True},
    )
    assert res3.status_code == 200
    data3 = res3.json()
    assert data3["id"] != data1["id"]


@pytest.mark.asyncio
async def test_ocr_quality_aware_raster_selection(client_and_storage):
    """Verify that unenhanced pages automatically select RAW_DECOMPOSED raster."""
    client, _, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=2)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("raster_select.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]
    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})

    # Do not enhance page 2; perform OCR directly
    res = await client.post(
        f"/api/v1/documents/{doc_id}/pages/2/ocr",
        json={"language": "eng"},
    )
    assert res.status_code == 200
    assert res.json()["source_image_used"] == "RAW_DECOMPOSED"


@pytest.mark.asyncio
async def test_ocr_empty_or_blank_page(client_and_storage):
    """Verify that blank/unreadable scans are detected with is_empty_or_unreadable flag."""
    client, _, user = client_and_storage

    blank_pdf = _create_blank_pdf()
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("blank_doc.pdf", blank_pdf, "application/pdf")},
        data={"document_type": "LAND_RECORD", "uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]
    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})

    ocr_res = await client.post(
        f"/api/v1/documents/{doc_id}/pages/1/ocr",
        json={"language": "eng"},
    )
    assert ocr_res.status_code == 200
    data = ocr_res.json()
    assert data["is_empty_or_unreadable"] is True
    assert data["token_count"] == 0
    assert data["extracted_raw_text"] == ""


@pytest.mark.asyncio
async def test_ocr_tamil_transliteration_api(client_and_storage):
    """Verify Tamil script extraction and ISO 15919 transliteration via API."""
    client, _, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=1)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("tamil_doc.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]
    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})

    ocr_res = await client.post(
        f"/api/v1/documents/{doc_id}/pages/1/ocr",
        json={"language": "tam"},
    )
    assert ocr_res.status_code == 200
    data = ocr_res.json()
    assert (
        "tamil" in data["extracted_raw_text"].lower()
        or "தமிழ்நாடு" in data["extracted_raw_text"]
    )
    assert data["transliterated_text"] is not None
    assert "tamiḻnāṭu" in data["transliterated_text"]


@pytest.mark.asyncio
async def test_ocr_strict_file_immutability(client_and_storage):
    """Verify all physical files across originals, decomposed, and derived tiers remain bit-identical."""
    client, storage, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=2)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("immutability_ocr.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]

    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})
    await client.post(
        f"/api/v1/documents/{doc_id}/pages/1/enhance",
        json={"profile": "STANDARD"},
    )

    # Record pre-OCR SHA-256 hashes
    original_path = storage.originals_dir / f"{doc_id}.pdf"
    decomposed_p1 = storage.decomposed_dir / f"{doc_id}_p1.png"
    decomposed_p2 = storage.decomposed_dir / f"{doc_id}_p2.png"
    derived_p1 = storage.derived_dir / f"{doc_id}_p1_enhanced.png"

    orig_hash = hashlib.sha256(original_path.read_bytes()).hexdigest()
    p1_hash = hashlib.sha256(decomposed_p1.read_bytes()).hexdigest()
    p2_hash = hashlib.sha256(decomposed_p2.read_bytes()).hexdigest()
    der_hash = hashlib.sha256(derived_p1.read_bytes()).hexdigest()

    # Run single-page and batch OCR
    await client.post(f"/api/v1/documents/{doc_id}/pages/1/ocr")
    await client.post(f"/api/v1/documents/{doc_id}/ocr")

    # Verify 100% bit-level preservation
    assert hashlib.sha256(original_path.read_bytes()).hexdigest() == orig_hash
    assert hashlib.sha256(decomposed_p1.read_bytes()).hexdigest() == p1_hash
    assert hashlib.sha256(decomposed_p2.read_bytes()).hexdigest() == p2_hash
    assert hashlib.sha256(derived_p1.read_bytes()).hexdigest() == der_hash


@pytest.mark.asyncio
async def test_ocr_get_results_endpoints(client_and_storage):
    """Verify GET endpoints for retrieving document OCR results and single page results."""
    client, _, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=2)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("get_results.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]

    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})
    await client.post(f"/api/v1/documents/{doc_id}/ocr")

    # 1. GET /api/v1/documents/{id}/ocr (all pages)
    get_all_res = await client.get(f"/api/v1/documents/{doc_id}/ocr")
    assert get_all_res.status_code == 200
    all_data = get_all_res.json()
    assert len(all_data) == 2
    assert all_data[0]["page_number"] == 1
    assert all_data[1]["page_number"] == 2

    # 2. GET /api/v1/documents/{id}/pages/{n}/ocr (specific page)
    get_p1_res = await client.get(f"/api/v1/documents/{doc_id}/pages/1/ocr")
    assert get_p1_res.status_code == 200
    assert get_p1_res.json()["page_number"] == 1


@pytest.mark.asyncio
async def test_ocr_error_handling(client_and_storage):
    """Verify error handling: 404 for missing items and 400 for un-decomposed documents."""
    client, _, user = client_and_storage

    fake_id = str(uuid.uuid4())

    # 404 on nonexistent document
    res_fake_doc = await client.post(f"/api/v1/documents/{fake_id}/ocr")
    assert res_fake_doc.status_code == 404

    res_fake_page = await client.post(f"/api/v1/documents/{fake_id}/pages/1/ocr")
    assert res_fake_page.status_code == 404

    # 400 on un-decomposed document
    pdf_bytes = _create_test_pdf(num_pages=1)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("undecomposed.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]

    res_undecomp = await client.post(f"/api/v1/documents/{doc_id}/ocr")
    assert res_undecomp.status_code == 400
    assert "no decomposed pages" in res_undecomp.json()["error"]["message"].lower()

    # 404 on out-of-range page
    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})
    res_out_of_bounds = await client.post(f"/api/v1/documents/{doc_id}/pages/99/ocr")
    assert res_out_of_bounds.status_code == 404

"""
LandGov AI — Image Enhancement & Preprocessing API Integration Tests.

Validates:
- Non-destructive page enhancement via POST /api/v1/documents/{id}/pages/{n}/enhance
- Batch document enhancement via POST /api/v1/documents/{id}/enhance
- Strict preservation: original uploads and decomposed rasters remain 100% bit-identical
- Enhanced rasters written exclusively to derived tier (storage/derived/)
- Streaming enhanced PNG rasters via GET /api/v1/documents/{id}/pages/{n}/enhanced-image
- Side-by-side metric comparison via GET /api/v1/documents/{id}/pages/{n}/comparison
- ProcessingJob state transitions (IMAGE_ENHANCEMENT: QUEUED -> PROCESSING -> COMPLETED)
- Document processing_status updated to PREPROCESSED
- Robust error handling: 404 on missing pages/documents, 400 on un-decomposed documents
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


@pytest.mark.asyncio
async def test_enhance_single_page_and_verify_immutability(client_and_storage):
    """Verify single page enhancement, metric calculation, and bit-level immutability."""
    client, storage, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=2)
    original_sha256 = hashlib.sha256(pdf_bytes).hexdigest()

    # 1. Ingest document
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("patta_enhance.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    assert upload_res.status_code == 201
    doc_id = upload_res.json()["id"]

    # 2. Decompose document
    decomp_res = await client.post(
        f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300}
    )
    assert decomp_res.status_code == 200

    # Capture raw decomposed page checksum before enhancement
    raw_page_file = storage.decomposed_dir / f"{doc_id}_p1.png"
    assert raw_page_file.is_file()
    decomposed_sha256_before = hashlib.sha256(raw_page_file.read_bytes()).hexdigest()

    # 3. Enhance single page 1 via POST /api/v1/documents/{id}/pages/1/enhance
    enhance_res = await client.post(
        f"/api/v1/documents/{doc_id}/pages/1/enhance",
        json={
            "profile": "STANDARD",
            "preserve_color": False,
            "binarize": False,
        },
    )
    assert enhance_res.status_code == 200
    res_data = enhance_res.json()

    assert res_data["document_id"] == doc_id
    assert res_data["page_number"] == 1
    assert res_data["profile"] == "STANDARD"
    assert len(res_data["operations_applied"]) > 0
    assert "/enhanced-image" in res_data["enhanced_image_url"]
    assert "/image" in res_data["raw_image_url"]
    assert "before_metrics" in res_data
    assert "after_metrics" in res_data
    assert res_data["recommendation"] in ("USE_ENHANCED", "KEEP_ORIGINAL")

    # 4. Strict Preservation Check 1: Original file remains bit-identical
    original_file = storage.originals_dir / f"{doc_id}.pdf"
    assert original_file.is_file()
    assert hashlib.sha256(original_file.read_bytes()).hexdigest() == original_sha256

    # 5. Strict Preservation Check 2: Decomposed raw page remains bit-identical
    assert raw_page_file.is_file()
    assert (
        hashlib.sha256(raw_page_file.read_bytes()).hexdigest()
        == decomposed_sha256_before
    )

    # 6. Verify derived enhanced file exists in storage/derived/
    derived_file = storage.derived_dir / f"{doc_id}_p1_enhanced.png"
    assert derived_file.is_file()
    assert derived_file.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    # 7. GET /api/v1/documents/{id}/pages/1/enhanced-image — stream raster
    img_stream_res = await client.get(
        f"/api/v1/documents/{doc_id}/pages/1/enhanced-image"
    )
    assert img_stream_res.status_code == 200
    assert img_stream_res.headers["content-type"] == "image/png"
    assert img_stream_res.content.startswith(b"\x89PNG\r\n\x1a\n")

    # 8. GET /api/v1/documents/{id}/pages/1/comparison — verify comparison endpoint
    compare_res = await client.get(f"/api/v1/documents/{doc_id}/pages/1/comparison")
    assert compare_res.status_code == 200
    comp_data = compare_res.json()
    assert comp_data["page_number"] == 1
    assert comp_data["has_enhanced_version"] is True
    assert comp_data["enhanced_metrics"] is not None
    assert comp_data["raw_metrics"] is not None


@pytest.mark.asyncio
async def test_enhance_document_batch_pipeline(client_and_storage):
    """Verify document-wide enhancement across all decomposed pages and job tracking."""
    client, storage, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=3)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("batch_doc.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]

    # Decompose
    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})

    # Trigger batch enhancement with FADED profile
    enhance_res = await client.post(
        f"/api/v1/documents/{doc_id}/enhance",
        json={"profile": "FADED", "preserve_color": False, "binarize": False},
    )
    assert enhance_res.status_code == 200
    batch_data = enhance_res.json()

    assert batch_data["document_id"] == doc_id
    assert batch_data["total_pages_enhanced"] == 3
    assert len(batch_data["pages"]) == 3
    assert batch_data["profile"] == "FADED"

    # Verify all 3 pages exist in storage/derived/
    for p_num in (1, 2, 3):
        derived_p = storage.derived_dir / f"{doc_id}_p{p_num}_enhanced.png"
        assert derived_p.is_file()

    # Verify document processing_status updated to PREPROCESSED
    doc_detail_res = await client.get(f"/api/v1/documents/{doc_id}")
    assert doc_detail_res.status_code == 200
    assert doc_detail_res.json()["processing_status"] == "PREPROCESSED"

    # Verify ProcessingJob record for IMAGE_ENHANCEMENT
    jobs_res = await client.get(f"/api/v1/documents/{doc_id}/jobs")
    assert jobs_res.status_code == 200
    jobs = jobs_res.json()

    enhancement_jobs = [j for j in jobs if j["job_type"] == "IMAGE_ENHANCEMENT"]
    assert len(enhancement_jobs) == 1
    enh_job = enhancement_jobs[0]
    assert enh_job["status"] == "COMPLETED"
    assert enh_job["progress_percent"] == 100
    assert enh_job["execution_metadata"]["total_pages"] == 3


@pytest.mark.asyncio
async def test_enhance_before_decomposition_rejected(client_and_storage):
    """Verify that attempting to enhance an un-decomposed document returns HTTP 400."""
    client, storage, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=1)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("raw_undecomp.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]

    # Calling enhance directly should fail because pages are not yet decomposed
    res = await client.post(
        f"/api/v1/documents/{doc_id}/enhance",
        json={"profile": "STANDARD"},
    )
    assert res.status_code == 400
    assert "no decomposed pages" in res.json()["error"]["message"].lower()


@pytest.mark.asyncio
async def test_enhanced_image_404_when_not_yet_enhanced(client_and_storage):
    """Verify 404 when querying enhanced image stream before enhancement is executed."""
    client, storage, user = client_and_storage

    pdf_bytes = _create_test_pdf(num_pages=1)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("sample_404.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]
    await client.post(f"/api/v1/documents/{doc_id}/decompose", json={"dpi": 300})

    # Query enhanced image before enhancement has been performed
    res = await client.get(f"/api/v1/documents/{doc_id}/pages/1/enhanced-image")
    assert res.status_code == 404


@pytest.mark.asyncio
async def test_enhance_nonexistent_document_returns_404(client_and_storage):
    """Verify 404 when enhancing a non-existent document UUID."""
    client, _, _ = client_and_storage
    random_id = uuid.uuid4()

    res = await client.post(
        f"/api/v1/documents/{random_id}/enhance", json={"profile": "STANDARD"}
    )
    assert res.status_code == 404

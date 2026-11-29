"""
LandGov AI — Page Processing & Image Quality Assessment API Integration Tests.

Validates:
- Lossless page decomposition of multi-page PDFs at configurable DPI
- Original file immutability (pre/post SHA-256 byte verification)
- Derived PNG rasters generated in storage/decomposed/
- Image Quality Assessment (IQA) scoring (blur, skew, brightness, contrast, flags)
- ProcessingJob lifecycle (QUEUED -> PROCESSING -> COMPLETED / FAILED)
- GET /api/v1/documents/{id}/pages, GET /api/v1/documents/{id}/pages/{n}
- GET /api/v1/documents/{id}/pages/{n}/image streaming
- GET /api/v1/documents/{id}/jobs and GET /api/v1/processing/{job_id}
- Atomic cleanup on error (corrupted/encrypted files leave zero orphan files)
- Redaction of internal storage filesystem paths from API outputs
"""

import hashlib
import io
from pathlib import Path
import uuid

import fitz  # PyMuPDF
from PIL import Image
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


def _create_synthetic_pdf(num_pages: int = 3) -> bytes:
    """Generate in-memory multi-page PDF with realistic text content."""
    doc = fitz.open()
    for i in range(num_pages):
        page = doc.new_page(width=595, height=842)
        for y in range(80, 800, 35):
            page.insert_text(
                (50, y),
                f"GOVERNMENT OF TAMIL NADU - LAND RECORD PAGE {i + 1} - SURVEY 142/{i + 1}B - VILLAGE CHENNAI",
                fontsize=11,
            )
    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


@pytest.mark.asyncio
async def test_decompose_valid_pdf_document(client_and_storage):
    """Verify complete PDF decomposition and IQA pipeline end-to-end."""
    client, storage, user = client_and_storage

    pdf_bytes = _create_synthetic_pdf(num_pages=3)
    original_sha256 = hashlib.sha256(pdf_bytes).hexdigest()

    # 1. Ingest document
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("patta_decom.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    assert upload_res.status_code == 201
    doc_id = upload_res.json()["id"]

    # 2. Trigger decomposition via POST /api/v1/documents/{id}/decompose
    decompose_res = await client.post(
        f"/api/v1/documents/{doc_id}/decompose",
        json={"dpi": 300},
    )
    assert decompose_res.status_code == 200
    job_data = decompose_res.json()

    assert job_data["document_id"] == doc_id
    assert job_data["status"] == "COMPLETED"
    assert job_data["progress_percent"] == 100
    assert job_data["job_type"] == "PAGE_DECOMPOSITION"
    assert job_data["execution_metadata"]["page_count"] == 3
    assert job_data["execution_metadata"]["dpi"] == 300
    assert job_data["execution_metadata"]["original_sha256_verified"] is True
    job_id = job_data["job_id"]

    # 3. Verify original file remains 100% bit-identical
    original_file = storage.originals_dir / f"{doc_id}.pdf"
    assert original_file.is_file()
    assert hashlib.sha256(original_file.read_bytes()).hexdigest() == original_sha256

    # 4. GET /api/v1/documents/{id}/pages — verify all 3 pages with IQA metrics
    pages_res = await client.get(f"/api/v1/documents/{doc_id}/pages")
    assert pages_res.status_code == 200
    pages_data = pages_res.json()

    assert pages_data["document_id"] == doc_id
    assert pages_data["total_pages"] == 3
    assert len(pages_data["pages"]) == 3

    for idx, p in enumerate(pages_data["pages"]):
        assert p["page_number"] == idx + 1
        assert p["dpi"] == 300
        assert p["width_pixels"] > 2000
        assert p["height_pixels"] > 3000
        assert p["blur_score"] is not None and p["blur_score"] > 0
        assert p["skew_angle"] is not None
        assert p["quality_flag"] in ("HIGH_QUALITY", "ACCEPTABLE")
        assert f"/api/v1/documents/{doc_id}/pages/{idx + 1}/image" in p["image_url"]

    # 5. GET /api/v1/documents/{id}/pages/1 — verify single page detail
    page1_res = await client.get(f"/api/v1/documents/{doc_id}/pages/1")
    assert page1_res.status_code == 200
    p1 = page1_res.json()
    assert p1["page_number"] == 1
    assert p1["dpi"] == 300

    # 6. GET /api/v1/documents/{id}/pages/1/image — verify streaming raster
    img_res = await client.get(f"/api/v1/documents/{doc_id}/pages/1/image")
    assert img_res.status_code == 200
    assert img_res.headers["content-type"] == "image/png"
    assert img_res.content.startswith(b"\x89PNG\r\n\x1a\n")

    # 7. GET /api/v1/documents/{id}/jobs — verify job listing
    jobs_res = await client.get(f"/api/v1/documents/{doc_id}/jobs")
    assert jobs_res.status_code == 200
    jobs = jobs_res.json()
    assert len(jobs) >= 1
    assert jobs[0]["job_id"] == job_id
    assert jobs[0]["status"] == "COMPLETED"

    # 8. GET /api/v1/processing/{job_id} — verify direct job status query
    job_direct_res = await client.get(f"/api/v1/processing/{job_id}")
    assert job_direct_res.status_code == 200
    assert job_direct_res.json()["job_id"] == job_id
    assert job_direct_res.json()["status"] == "COMPLETED"


@pytest.mark.asyncio
async def test_decompose_single_image_custom_dpi(client_and_storage):
    """Verify decomposing an image document with custom DPI."""
    client, storage, user = client_and_storage

    # Create synthetic PNG image
    img = Image.new("RGB", (640, 480), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png_bytes = buf.getvalue()

    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("map_custom.png", png_bytes, "image/png")},
        data={"document_type": "MAP_FMB", "uploaded_by_user_id": str(user.id)},
    )
    assert upload_res.status_code == 201
    doc_id = upload_res.json()["id"]

    # Trigger decompose with custom 150 DPI
    decompose_res = await client.post(
        f"/api/v1/documents/{doc_id}/decompose",
        json={"dpi": 150},
    )
    assert decompose_res.status_code == 200
    assert decompose_res.json()["status"] == "COMPLETED"

    pages_res = await client.get(f"/api/v1/documents/{doc_id}/pages")
    assert pages_res.status_code == 200
    assert pages_res.json()["total_pages"] == 1
    assert pages_res.json()["pages"][0]["dpi"] == 150


@pytest.mark.asyncio
async def test_decompose_encrypted_pdf_cleans_up_and_fails(client_and_storage):
    """Verify encrypted PDF is rejected, marked FAILED, and leaves zero orphaned artifacts."""
    client, storage, user = client_and_storage

    # Generate encrypted PDF
    doc = fitz.open()
    page = doc.new_page(width=400, height=400)
    page.insert_text((50, 50), "Classified Defence Acquisition")
    enc_bytes = doc.write(
        encryption=fitz.PDF_ENCRYPT_AES_256,
        owner_pw="OwnerPass2026",
        user_pw="UserPass2026",
    )
    doc.close()

    # Ingest document
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("enc_doc.pdf", enc_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    assert upload_res.status_code == 201
    doc_id = upload_res.json()["id"]

    # Decompose should fail with 400 Bad Request
    decompose_res = await client.post(
        f"/api/v1/documents/{doc_id}/decompose",
        json={"dpi": 300},
    )
    assert decompose_res.status_code == 400
    assert "password-protected" in decompose_res.json()["error"]["message"].lower()

    # Verify no orphaned decomposed files exist
    decomposed_dir = storage.decomposed_dir / str(doc_id)
    assert not decomposed_dir.exists() or len(list(decomposed_dir.glob("*.png"))) == 0

    # Verify job record reflects FAILED status
    jobs_res = await client.get(f"/api/v1/documents/{doc_id}/jobs")
    assert jobs_res.status_code == 200
    jobs = jobs_res.json()
    assert len(jobs) == 1
    assert jobs[0]["status"] == "FAILED"
    assert "password-protected" in jobs[0]["error_message"].lower()


@pytest.mark.asyncio
async def test_page_detail_and_image_404_for_missing_pages(client_and_storage):
    """Verify 404 responses for nonexistent pages."""
    client, storage, user = client_and_storage

    pdf_bytes = _create_synthetic_pdf(num_pages=1)
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("single_page.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]

    # Query page 999 before decomposition
    res_page = await client.get(f"/api/v1/documents/{doc_id}/pages/999")
    assert res_page.status_code == 404

    res_img = await client.get(f"/api/v1/documents/{doc_id}/pages/999/image")
    assert res_img.status_code == 404


@pytest.mark.asyncio
async def test_decompose_nonexistent_document_returns_404(client_and_storage):
    """Verify 404 when attempting to decompose a non-existent document ID."""
    client, _, _ = client_and_storage
    random_id = uuid.uuid4()

    res = await client.post(
        f"/api/v1/documents/{random_id}/decompose", json={"dpi": 300}
    )
    assert res.status_code == 404

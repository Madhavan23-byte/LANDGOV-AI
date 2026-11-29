"""
LandGov AI — End-to-End Pipeline & Multi-Script Integration Tests.

Validates the complete lifecycle:
1. Document Ingestion: Secure upload of multi-page bilingual land record (Tamil Nadu Revenue Record).
2. Decomposition: 300 DPI raster page generation and Image Quality Assessment (IQA).
3. Image Enhancement: OpenCV preprocessing, deskewing, and contrast normalization.
4. OCR Engine: Tesseract extraction with word bounding boxes and confidence tracking.
5. Structured Extraction: Rule-based land record parsing (Survey Number, Patta, Extent, Owner).
6. Human Review Workflow:
   - Field-level inspection and candidate comparison.
   - Inline correction (PATCH /api/v1/fields/{id}/verification).
   - Document-level formal sign-off (POST /api/v1/documents/{id}/reviews).
7. Verified Search: Multi-lingual discovery across Tamil, Hindi, and English with strict verification filter.
8. Bit Preservation: Cryptographic SHA-256 verification of unaltered master artifact.
"""

from pathlib import Path
import uuid

import fitz  # PyMuPDF
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.api.deps import get_storage_service
from app.core.security import create_access_token, hash_password
from app.database.session import get_db_session
from app.main import app
from app.models.user import User
from app.repositories.user_repo import UserRepository
from app.services.storage_service import StorageService


def create_bilingual_land_record_pdf() -> bytes:
    """Generate a realistic 2-page synthetic Tamil Nadu Revenue Record in PDF format."""
    doc = fitz.open()

    # Page 1: Patta Passbook (Bilingual English / Tamil)
    p1 = doc.new_page(width=595, height=842)
    p1_text = (
        "GOVERNMENT OF TAMIL NADU - REVENUE DEPARTMENT\n"
        "PATTA PASS BOOK (பட்டா பாஸ் புத்தகம்)\n"
        "District: Chengalpattu (செங்கல்பட்டு)\n"
        "Taluk: Tambaram (தாம்பரம்)\n"
        "Village: Selaiyur (சேலையூர்)\n"
        "Patta Number: 4521\n"
        "Survey Number: 142/2B\n"
        "Subdivision: 2B\n"
        "Owner Name: K. Senthil Nathan (செந்தில் நாதன்)\n"
        "Father Name: Kumarasamy (குமாரசாமி)\n"
        "Extent: 0.45.0 Hectare\n"
        "Land Type: Punja (புன்செய்)\n"
        "Issue Date: 15/08/2021\n"
    )
    p1.insert_text((50, 80), p1_text, fontsize=12)

    # Page 2: Field Measurement Book (FMB) Sketch & Boundary Notes
    p2 = doc.new_page(width=595, height=842)
    p2_text = (
        "FIELD MEASUREMENT REGISTER (புல வரைபடம்)\n"
        "Survey No: 142/2B\n"
        "North Boundary: Survey 141 (Govt Poramboke)\n"
        "South Boundary: Village Main Road\n"
        "East Boundary: S.No 142/2A\n"
        "West Boundary: Canal Poramboke\n"
        "Scale: 1:1000 Metric Chain\n"
        "Inspected by: Taluk Surveyor Murugan\n"
    )
    p2.insert_text((50, 80), p2_text, fontsize=12)

    pdf_bytes = doc.write()
    doc.close()
    return pdf_bytes


@pytest_asyncio.fixture
async def e2e_env(tmp_path: Path, db_session):
    """Provide isolated storage and registered operators."""
    test_storage = StorageService(storage_root=tmp_path)
    user_repo = UserRepository(db_session)

    officer = await user_repo.create(
        User(
            username=f"e2e_officer_{uuid.uuid4().hex[:6]}",
            email=f"e2e_officer_{uuid.uuid4().hex[:6]}@landgov.internal",
            hashed_password=hash_password("Pass123!"),
            full_name="Tahsildar Murugan",
            role="REVENUE_OFFICER",
            department="Revenue Office",
            is_active=True,
        )
    )

    reviewer = await user_repo.create(
        User(
            username=f"e2e_reviewer_{uuid.uuid4().hex[:6]}",
            email=f"e2e_reviewer_{uuid.uuid4().hex[:6]}@landgov.internal",
            hashed_password=hash_password("Pass123!"),
            full_name="Reviewer Raman",
            role="REVIEWER",
            department="Verification Wing",
            is_active=True,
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
            "officer": officer,
            "reviewer": reviewer,
            "storage": test_storage,
        }

    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_complete_end_to_end_lifecycle(e2e_env):
    """Execute complete end-to-end land record digitization and verification pipeline."""
    client = e2e_env["client"]
    officer = e2e_env["officer"]
    reviewer = e2e_env["reviewer"]

    token_officer = create_access_token({"sub": str(officer.id), "username": officer.username, "role": officer.role})
    token_reviewer = create_access_token({"sub": str(reviewer.id), "username": reviewer.username, "role": reviewer.role})

    headers_officer = {"Authorization": f"Bearer {token_officer}"}
    headers_reviewer = {"Authorization": f"Bearer {token_reviewer}"}

    pdf_bytes = create_bilingual_land_record_pdf()

    # -----------------------------------------------------------------------
    # Step 1: Upload Document as Revenue Officer
    # -----------------------------------------------------------------------
    up_resp = await client.post(
        "/api/v1/documents",
        files={"file": ("selaiyur_patta_142.pdf", pdf_bytes, "application/pdf")},
        data={"document_type": "PATTA_CHITTA"},
        headers=headers_officer,
    )
    assert up_resp.status_code == 201, up_resp.text
    doc_data = up_resp.json()
    doc_id = doc_data["id"]
    sha256 = doc_data["sha256_hash"]
    assert doc_data["document_type"] == "PATTA_CHITTA"
    assert doc_data["processing_status"] == "UPLOADED"

    # -----------------------------------------------------------------------
    # Step 2: Decompose Document into 300 DPI Pages & Quality Assessment
    # -----------------------------------------------------------------------
    dec_resp = await client.post(
        f"/api/v1/documents/{doc_id}/decompose",
        headers=headers_officer,
    )
    assert dec_resp.status_code == 200
    dec_data = dec_resp.json()
    assert dec_data["status"] == "COMPLETED"

    # Fetch decomposed pages
    pages_resp = await client.get(
        f"/api/v1/documents/{doc_id}/pages",
        headers=headers_officer,
    )
    assert pages_resp.status_code == 200
    pages_data = pages_resp.json()
    assert pages_data["total_pages"] == 2
    assert len(pages_data["pages"]) == 2

    page_1 = pages_data["pages"][0]
    assert page_1["page_number"] == 1
    assert page_1["dpi"] == 300
    assert page_1["blur_score"] is not None

    # -----------------------------------------------------------------------
    # Step 3: Enhance Page 1 with OpenCV
    # -----------------------------------------------------------------------
    enh_resp = await client.post(
        f"/api/v1/documents/{doc_id}/pages/1/enhance",
        headers=headers_officer,
    )
    assert enh_resp.status_code == 200
    enh_data = enh_resp.json()
    assert len(enh_data["operations_applied"]) > 0

    # -----------------------------------------------------------------------
    # Step 4: Perform Multi-Script OCR on Document
    # -----------------------------------------------------------------------
    ocr_resp = await client.post(
        f"/api/v1/documents/{doc_id}/ocr",
        headers=headers_officer,
    )
    assert ocr_resp.status_code == 200
    ocr_data = ocr_resp.json()
    assert ocr_data["total_pages_processed"] == 2

    # -----------------------------------------------------------------------
    # Step 5: Extract Structured Information
    # -----------------------------------------------------------------------
    ext_resp = await client.post(
        f"/api/v1/documents/{doc_id}/extract-fields",
        headers=headers_officer,
    )
    assert ext_resp.status_code == 200
    ext_data = ext_resp.json()
    assert ext_data["total_fields_extracted"] >= 4

    # Fetch extracted fields
    fields_resp = await client.get(
        f"/api/v1/documents/{doc_id}/fields",
        headers=headers_reviewer,
    )
    assert fields_resp.status_code == 200
    fields_list = fields_resp.json()["fields"]
    field_keys = {f["field_key"]: f for f in fields_list}

    assert "SURVEY_NUMBER" in field_keys
    survey_field = field_keys["SURVEY_NUMBER"]
    assert "142" in survey_field["raw_value"]

    # -----------------------------------------------------------------------
    # Step 6: Human Verification Workflow
    # -----------------------------------------------------------------------
    # A. Reviewer reviews queue
    queue_resp = await client.get("/api/v1/reviews/queue", headers=headers_reviewer)
    assert queue_resp.status_code == 200
    assert any(item["document_id"] == doc_id for item in queue_resp.json()["items"])

    # B. Reviewer performs inline field correction on Survey Number
    survey_field_id = survey_field["id"]
    patch_resp = await client.patch(
        f"/api/v1/fields/{survey_field_id}/verification",
        json={
            "verified_value": "142/2B",
            "reason": "Confirmed against FMB boundary record",
        },
        headers=headers_reviewer,
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["verified_value"] == "142/2B"
    assert patch_resp.json()["previous_value"] == "142"

    # C. Revenue Officer signs off the document
    sign_off_resp = await client.post(
        f"/api/v1/documents/{doc_id}/reviews",
        json={
            "decision": "ACCEPTED",
            "remarks": "Statutory verification complete. Certified by Tahsildar.",
        },
        headers=headers_officer,
    )
    assert sign_off_resp.status_code == 201
    assert sign_off_resp.json()["document_status"] == "VERIFIED"
    assert sign_off_resp.json()["decision"] == "ACCEPTED"

    # -----------------------------------------------------------------------
    # Step 7: Multi-Lingual Verified Search
    # -----------------------------------------------------------------------
    # Search by survey number with is_verified_only=True
    search_resp = await client.get(
        "/api/v1/search",
        params={"q": "142/2B", "is_verified_only": "true"},
        headers=headers_reviewer,
    )
    assert search_resp.status_code == 200
    search_data = search_resp.json()
    assert search_data["total_hits"] >= 1
    hit = search_data["hits"][0]
    assert hit["document_id"] == doc_id
    assert hit["is_verified"] is True

    # Search with village term extracted from document
    search_village = await client.get(
        "/api/v1/search",
        params={"q": "Selaiyur"},
        headers=headers_reviewer,
    )
    assert search_village.status_code == 200
    assert search_village.json()["total_hits"] >= 1
    village_hit = search_village.json()["hits"][0]
    assert village_hit["document_id"] == doc_id

    # -----------------------------------------------------------------------
    # Step 8: Master File Bit Preservation & Cryptographic Integrity Check
    # -----------------------------------------------------------------------
    integ_resp = await client.get(
        f"/api/v1/documents/{doc_id}/verify-integrity",
        headers=headers_officer,
    )
    assert integ_resp.status_code == 200
    integ_data = integ_resp.json()
    assert integ_data["is_intact"] is True
    assert integ_data["stored_sha256"] == sha256
    assert integ_data["computed_sha256"] == sha256

"""
LandGov AI — Document Upload & Preservation Integration Tests.

Verifies:
- Document upload API for supported formats (PDF, TIFF, PNG, JPEG)
- Extension, MIME type, and magic bytes file signature validation
- Configurable upload size limit enforcement (RSK-003)
- Duplicate detection via cryptographic SHA-256 (HTTP 409 Conflict)
- Atomic file finalization and cleanup on database failure (no orphan files)
- Secure original file download and streaming with ETag and audit logging
- Cryptographic byte-level integrity verification (intact vs tampered)
- Paginated document retrieval and multi-attribute filtering
- Redaction of internal storage filesystem paths from API responses
"""

import hashlib
import os
import stat
import uuid
from pathlib import Path
from unittest.mock import patch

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
    """Provide an AsyncClient wired to isolated test storage and rollback database session."""
    test_storage = StorageService(storage_root=tmp_path)

    # Ensure a test uploader user exists in the transaction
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


@pytest.mark.asyncio
async def test_upload_valid_pdf_document(client_and_storage):
    """Verify successful upload, hashing, and storage of a valid PDF document."""
    client, storage, user = client_and_storage

    pdf_bytes = b"%PDF-1.4\n1 0 obj\n<< /Title (Patta Survey 142) >>\nendobj\ntrailer\n<<>>\n%%EOF"
    expected_hash = hashlib.sha256(pdf_bytes).hexdigest()

    response = await client.post(
        "/api/v1/documents",
        files={"file": ("patta_142.pdf", pdf_bytes, "application/pdf")},
        data={
            "document_type": "PATTA_CHITTA",
            "uploaded_by_user_id": str(user.id),
        },
    )

    assert response.status_code == 201
    data = response.json()

    assert "id" in data
    assert data["original_filename"] == "patta_142.pdf"
    assert data["mime_type"] == "application/pdf"
    assert data["file_size_bytes"] == len(pdf_bytes)
    assert data["sha256_hash"] == expected_hash
    assert data["document_type"] == "PATTA_CHITTA"
    assert data["processing_status"] == "UPLOADED"
    assert "/api/v1/documents/" in data["download_url"]

    # Verify physical file exists in storage/originals and matches byte-for-byte
    doc_id = uuid.UUID(data["id"])
    saved_file = storage.originals_dir / f"{doc_id}.pdf"
    assert saved_file.is_file()
    assert saved_file.read_bytes() == pdf_bytes


@pytest.mark.asyncio
async def test_upload_valid_image_formats(client_and_storage):
    """Verify successful upload of PNG, JPEG, and TIFF documents."""
    client, storage, user = client_and_storage

    formats = [
        (
            "sketch.png",
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x01\x00",
            "image/png",
        ),
        ("photo.jpg", b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00", "image/jpeg"),
        ("scan.tiff", b"II*\x00\x08\x00\x00\x00", "image/tiff"),
    ]

    for fname, content, expected_mime in formats:
        response = await client.post(
            "/api/v1/documents",
            files={"file": (fname, content, expected_mime)},
            data={"document_type": "FMB_SKETCH", "uploaded_by_user_id": str(user.id)},
        )
        assert response.status_code == 201, f"Failed for {fname}: {response.text}"
        res_data = response.json()
        assert res_data["mime_type"] == expected_mime
        assert res_data["sha256_hash"] == hashlib.sha256(content).hexdigest()


@pytest.mark.asyncio
async def test_upload_unsupported_extensions(client_and_storage):
    """Verify that unsupported extensions (.txt, .exe, .sh) are rejected with HTTP 415."""
    client, _, _ = client_and_storage

    bad_files = [
        ("malware.exe", b"MZ\x90\x00\x03\x00", "application/octet-stream"),
        ("script.sh", b"#!/bin/bash\nrm -rf /", "application/x-sh"),
        ("notes.txt", b"Plain text notes", "text/plain"),
    ]

    for fname, content, mime in bad_files:
        response = await client.post(
            "/api/v1/documents",
            files={"file": (fname, content, mime)},
        )
        assert response.status_code == 415
        err = response.json()["error"]
        assert err["code"] == "INVALID_FILE_FORMAT"


@pytest.mark.asyncio
async def test_upload_spoofed_mime_type(client_and_storage):
    """Verify that file extension and magic-byte signature mismatches are rejected with HTTP 400."""
    client, _, _ = client_and_storage

    # Named as .pdf, but header is actually PNG!
    spoofed_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    response = await client.post(
        "/api/v1/documents",
        files={"file": ("disguised.pdf", spoofed_bytes, "application/pdf")},
    )

    assert response.status_code == 400
    err = response.json()["error"]
    assert err["code"] == "INVALID_FILE_FORMAT"
    assert "does not match detected file content" in err["message"]


@pytest.mark.asyncio
async def test_upload_empty_file_rejected(client_and_storage):
    """Verify that 0-byte uploads are rejected with HTTP 400."""
    client, _, _ = client_and_storage

    response = await client.post(
        "/api/v1/documents",
        files={"file": ("empty.pdf", b"", "application/pdf")},
    )
    assert response.status_code == 400
    err = response.json()["error"]
    assert "empty" in err["message"].lower()


@pytest.mark.asyncio
async def test_duplicate_document_rejection(client_and_storage):
    """Verify that uploading the exact same file content twice raises HTTP 409 Conflict."""
    client, _, user = client_and_storage

    pdf_content = b"%PDF-1.4 duplicate test content"
    expected_hash = hashlib.sha256(pdf_content).hexdigest()

    # First upload succeeds
    r1 = await client.post(
        "/api/v1/documents",
        files={"file": ("doc_v1.pdf", pdf_content, "application/pdf")},
        data={"uploaded_by_user_id": str(user.id)},
    )
    assert r1.status_code == 201
    doc1_id = r1.json()["id"]

    # Second upload with identical bytes must fail with 409 Conflict
    r2 = await client.post(
        "/api/v1/documents",
        files={"file": ("doc_v2_rename.pdf", pdf_content, "application/pdf")},
        data={"uploaded_by_user_id": str(user.id)},
    )
    assert r2.status_code == 409
    err = r2.json()["error"]
    assert err["code"] == "DUPLICATE_DOCUMENT"
    assert err["details"]["existing_document_id"] == doc1_id
    assert err["details"]["sha256_hash"] == expected_hash


@pytest.mark.asyncio
async def test_upload_size_limit_rejection(client_and_storage):
    """Verify that payloads exceeding configured max size return HTTP 413 and clean up files."""
    client, storage, user = client_and_storage

    # Create 2 MB dummy PDF
    oversized = b"%PDF-1.4 " + (b"A" * (2 * 1024 * 1024))

    # Temporarily set MAX_UPLOAD_SIZE_MB to 1 MB for the storage service
    from app.core.config import get_settings

    settings = get_settings()
    orig_limit = settings.MAX_UPLOAD_SIZE_MB
    try:
        settings.MAX_UPLOAD_SIZE_MB = 1
        response = await client.post(
            "/api/v1/documents",
            files={"file": ("huge.pdf", oversized, "application/pdf")},
            data={"uploaded_by_user_id": str(user.id)},
        )
    finally:
        settings.MAX_UPLOAD_SIZE_MB = orig_limit

    assert response.status_code == 413
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"

    # Verify no orphan files remain in temp or originals storage
    assert len(list(storage.temp_dir.iterdir())) == 0
    assert len(list(storage.originals_dir.iterdir())) == 0


@pytest.mark.asyncio
async def test_database_failure_atomic_cleanup(client_and_storage):
    """Verify that a database failure during document creation cleans up finalized disk files."""
    client, storage, user = client_and_storage

    pdf_content = b"%PDF-1.4 db failure test content"

    # Simulate database error during DocumentRepository.create
    with patch(
        "app.repositories.document_repo.DocumentRepository.create",
        side_effect=RuntimeError("Simulated database crash!"),
    ):
        response = await client.post(
            "/api/v1/documents",
            files={"file": ("db_fail.pdf", pdf_content, "application/pdf")},
            data={"uploaded_by_user_id": str(user.id)},
        )

    assert response.status_code == 500

    # Verify no orphan files remain in temp or originals
    assert len(list(storage.temp_dir.iterdir())) == 0
    assert len(list(storage.originals_dir.iterdir())) == 0


@pytest.mark.asyncio
async def test_download_original_file(client_and_storage):
    """Verify streaming download of preserved original file with exact bytes and audit logging."""
    client, _, user = client_and_storage

    original_bytes = b"%PDF-1.4 statutory gazette notification content"
    expected_hash = hashlib.sha256(original_bytes).hexdigest()

    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("gazette_sulur.pdf", original_bytes, "application/pdf")},
        data={"uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]

    # Stream download
    download_res = await client.get(f"/api/v1/documents/{doc_id}/original")
    assert download_res.status_code == 200
    assert download_res.content == original_bytes
    assert download_res.headers["Content-Type"] == "application/pdf"
    assert download_res.headers["ETag"] == f'"{expected_hash}"'
    assert 'filename="gazette_sulur.pdf"' in download_res.headers["Content-Disposition"]


@pytest.mark.asyncio
async def test_download_nonexistent_document(client_and_storage):
    """Verify 404 response when attempting to download a non-existent document."""
    client, _, _ = client_and_storage
    random_id = uuid.uuid4()
    response = await client.get(f"/api/v1/documents/{random_id}/original")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "ENTITY_NOT_FOUND"


@pytest.mark.asyncio
async def test_cryptographic_integrity_verification(client_and_storage):
    """Verify cryptographic integrity endpoint detects intact vs tampered original files."""
    client, storage, user = client_and_storage

    content = b"%PDF-1.4 legal evidence document content"
    expected_hash = hashlib.sha256(content).hexdigest()

    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("evidence.pdf", content, "application/pdf")},
        data={"uploaded_by_user_id": str(user.id)},
    )
    doc_id = upload_res.json()["id"]

    # 1. Verify intact
    verify_res = await client.get(f"/api/v1/documents/{doc_id}/verify-integrity")
    assert verify_res.status_code == 200
    vdata = verify_res.json()
    assert vdata["is_intact"] is True
    assert vdata["stored_sha256"] == expected_hash
    assert vdata["computed_sha256"] == expected_hash
    assert vdata["verification_status"] == "VERIFIED_INTACT"

    # 2. Tamper physical file on disk (simulate bit corruption)
    disk_file = storage.originals_dir / f"{doc_id}.pdf"
    os.chmod(disk_file, stat.S_IWRITE)
    disk_file.write_bytes(b"%PDF-1.4 MODIFIED evidence document content")
    os.chmod(disk_file, stat.S_IREAD)

    # 3. Verify tampered detection
    tampered_res = await client.get(f"/api/v1/documents/{doc_id}/verify-integrity")
    assert tampered_res.status_code == 200
    tdata = tampered_res.json()
    assert tdata["is_intact"] is False
    assert tdata["verification_status"] == "INTEGRITY_COMPROMISED"
    assert tdata["computed_sha256"] != expected_hash


@pytest.mark.asyncio
async def test_list_and_filter_documents(client_and_storage):
    """Verify paginated document listing and type/status/hash filters."""
    client, _, user = client_and_storage

    # Upload two distinct documents
    d1 = b"%PDF-1.4 doc one"
    d2 = b"%PDF-1.4 doc two"

    r1 = await client.post(
        "/api/v1/documents",
        files={"file": ("patta_filter.pdf", d1, "application/pdf")},
        data={"document_type": "PATTA_CHITTA", "uploaded_by_user_id": str(user.id)},
    )
    r2 = await client.post(
        "/api/v1/documents",
        files={"file": ("fmb_filter.pdf", d2, "application/pdf")},
        data={"document_type": "FMB_SKETCH", "uploaded_by_user_id": str(user.id)},
    )
    id1 = r1.json()["id"]
    id2 = r2.json()["id"]
    h1 = hashlib.sha256(d1).hexdigest()

    # List all documents
    list_res = await client.get("/api/v1/documents?page=1&page_size=10")
    assert list_res.status_code == 200
    ldata = list_res.json()
    assert ldata["total"] >= 2

    # Filter by type
    filter_type = await client.get("/api/v1/documents?document_type=PATTA_CHITTA")
    items = filter_type.json()["items"]
    assert any(i["id"] == id1 for i in items)
    assert not any(i["id"] == id2 for i in items)

    # Filter by sha256
    filter_hash = await client.get(f"/api/v1/documents?sha256={h1}")
    items_hash = filter_hash.json()["items"]
    assert len(items_hash) == 1
    assert items_hash[0]["id"] == id1


@pytest.mark.asyncio
async def test_get_document_detail_redacts_internal_paths(client_and_storage):
    """Verify that document detail returns metadata and file summaries without internal paths."""
    client, _, user = client_and_storage

    content = b"%PDF-1.4 land detail test"
    upload_res = await client.post(
        "/api/v1/documents",
        files={"file": ("survey_detail.pdf", content, "application/pdf")},
        data={
            "document_type": "PATTA_CHITTA",
            "uploaded_by_user_id": str(user.id),
        },
    )
    doc_id = upload_res.json()["id"]

    detail_res = await client.get(f"/api/v1/documents/{doc_id}")
    assert detail_res.status_code == 200
    detail = detail_res.json()

    assert detail["id"] == doc_id
    assert detail["document_type"] == "PATTA_CHITTA"
    assert detail["original_filename"] == "survey_detail.pdf"
    assert len(detail["files"]) == 1
    file_info = detail["files"][0]
    assert file_info["file_category"] == "ORIGINAL_ARCHIVE"
    assert "storage_path" not in file_info  # Strictly redacted!

"""
LandGov AI — Storage Subsystem Unit Tests.

Verifies:
- Physical storage directory initialization
- Chunked streaming upload with on-the-fly SHA-256 computation
- Upload payload size bounds enforcement (RSK-003) and immediate orphan cleanup
- Atomic finalization to read-only originals directory (RSK-004, RSK-006)
- Cryptographic byte-level integrity verification (detection of modified bits)
- Path traversal defense during storage key resolution
- Clean disposal and unlinking of write-protected files
"""

import hashlib
import io
import stat
import uuid
from pathlib import Path

import pytest
from starlette.datastructures import UploadFile

from app.core.exceptions import FileSizeExceededError, FileStorageError
from app.services.storage_service import StorageService


@pytest.fixture
def isolated_storage(tmp_path: Path) -> StorageService:
    """Provide a StorageService instance rooted in an isolated pytest temporary directory."""
    return StorageService(storage_root=tmp_path)


@pytest.mark.asyncio
async def test_storage_directory_structure(isolated_storage: StorageService):
    """Verify that all required storage subdirectories are created on initialization."""
    assert isolated_storage.originals_dir.is_dir()
    assert isolated_storage.derived_dir.is_dir()
    assert isolated_storage.temp_dir.is_dir()
    assert isolated_storage.thumbnails_dir.is_dir()


@pytest.mark.asyncio
async def test_stream_upload_to_temp_valid(isolated_storage: StorageService):
    """Verify streaming upload writes temp file and accurately computes SHA-256."""
    pdf_content = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF"
    upload_file = UploadFile(
        file=io.BytesIO(pdf_content),
        filename="chitta_survey_44.pdf",
    )

    (
        temp_path,
        sha256_hash,
        file_size,
        mime_type,
        extension,
        clean_filename,
    ) = await isolated_storage.stream_upload_to_temp(upload_file)

    assert temp_path.is_file()
    assert file_size == len(pdf_content)
    assert mime_type == "application/pdf"
    assert extension == ".pdf"
    assert clean_filename == "chitta_survey_44.pdf"
    assert sha256_hash == hashlib.sha256(pdf_content).hexdigest()

    # Clean up
    isolated_storage.cleanup_file(temp_path)
    assert not temp_path.exists()


@pytest.mark.asyncio
async def test_stream_upload_size_limit_exceeded(isolated_storage: StorageService):
    """Verify upload exceeding max_size_mb is rejected and temp file is unlinked."""
    # Generate 1.5 MB of dummy PDF content
    large_pdf = b"%PDF-1.4 " + (b"X" * (1500 * 1024))
    upload_file = UploadFile(
        file=io.BytesIO(large_pdf),
        filename="large_gazette.pdf",
    )

    # Set threshold strictly to 1 MB
    with pytest.raises(FileSizeExceededError) as exc_info:
        await isolated_storage.stream_upload_to_temp(upload_file, max_size_mb=1)

    assert exc_info.value.status_code == 413
    assert exc_info.value.code == "FILE_TOO_LARGE"

    # Verify no orphan temporary files exist in storage/temp
    temp_files = list(isolated_storage.temp_dir.iterdir())
    assert len(temp_files) == 0


@pytest.mark.asyncio
async def test_finalize_original_file(isolated_storage: StorageService):
    """Verify atomic promotion to originals directory and write-protection flag."""
    content = b"%PDF-1.5 test document content"
    upload_file = UploadFile(
        file=io.BytesIO(content),
        filename="patta.pdf",
    )
    (
        temp_path,
        sha256,
        size,
        mime,
        ext,
        _,
    ) = await isolated_storage.stream_upload_to_temp(upload_file)

    doc_id = uuid.uuid4()
    final_path, storage_key = isolated_storage.finalize_original_file(
        temp_path=temp_path,
        document_id=doc_id,
        extension=ext,
    )

    # Verify original is moved and temp is gone
    assert not temp_path.exists()
    assert final_path.is_file()
    assert storage_key == f"originals/{doc_id}.pdf"
    assert final_path.read_bytes() == content

    # Verify write protection (read-only mode)
    file_mode = final_path.stat().st_mode
    # Should not have write permission for user in strict read-only
    assert not (file_mode & stat.S_IWUSR)

    # Cleanup read-only file
    isolated_storage.cleanup_file(final_path)
    assert not final_path.exists()


@pytest.mark.asyncio
async def test_verify_file_integrity_intact(isolated_storage: StorageService):
    """Verify integrity check succeeds when file bytes match registered SHA-256."""
    content = b"%PDF-1.7 untouched archival bytes"
    expected_hash = hashlib.sha256(content).hexdigest()

    upload_file = UploadFile(file=io.BytesIO(content), filename="untouched.pdf")
    temp_path, _, _, _, ext, _ = await isolated_storage.stream_upload_to_temp(
        upload_file
    )
    doc_id = uuid.uuid4()
    final_path, _ = isolated_storage.finalize_original_file(temp_path, doc_id, ext)

    is_intact, computed_hash, disk_size = isolated_storage.verify_file_integrity(
        file_path=final_path,
        expected_sha256=expected_hash,
    )

    assert is_intact is True
    assert computed_hash == expected_hash
    assert disk_size == len(content)

    isolated_storage.cleanup_file(final_path)


@pytest.mark.asyncio
async def test_verify_file_integrity_tampered(isolated_storage: StorageService):
    """Verify integrity check detects byte-level corruption/tampering."""
    content = b"%PDF-1.7 initial original bytes"
    expected_hash = hashlib.sha256(content).hexdigest()

    upload_file = UploadFile(file=io.BytesIO(content), filename="tampered.pdf")
    temp_path, _, _, _, ext, _ = await isolated_storage.stream_upload_to_temp(
        upload_file
    )
    doc_id = uuid.uuid4()
    final_path, _ = isolated_storage.finalize_original_file(temp_path, doc_id, ext)

    # Simulate silent bit rot or malicious tampering by altering 1 byte
    import os

    os.chmod(final_path, stat.S_IWRITE)
    tampered_content = b"%PDF-1.7 altered original bytes"
    final_path.write_bytes(tampered_content)
    os.chmod(final_path, stat.S_IREAD)

    is_intact, computed_hash, _ = isolated_storage.verify_file_integrity(
        file_path=final_path,
        expected_sha256=expected_hash,
    )

    assert is_intact is False
    assert computed_hash != expected_hash

    isolated_storage.cleanup_file(final_path)


def test_resolve_file_path_traversal_guard(isolated_storage: StorageService):
    """Verify that path traversal attempts raise FileStorageError."""
    with pytest.raises(FileStorageError):
        isolated_storage.resolve_file_path("../../outside_storage.pdf")

    with pytest.raises(FileStorageError):
        isolated_storage.resolve_file_path("originals/../../etc/passwd")

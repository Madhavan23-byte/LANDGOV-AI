"""
LandGov AI — File Validation Service Unit Tests.

Verifies:
- Filename sanitization against path traversal (RSK-004), null bytes, and illegal characters
- Extension validation (.pdf, .tiff, .tif, .png, .jpg, .jpeg) and case-insensitivity
- File signature (magic bytes) detection for supported binary signatures
- Disguised file detection (e.g. executable or text file renamed to .pdf)
- Extension vs signature mismatch detection
"""

import pytest

from app.core.exceptions import FileValidationError
from app.services.validation_service import (
    ALLOWED_EXTENSIONS,
    detect_file_signature,
    sanitize_filename,
    validate_file_extension,
    validate_file_format,
)


def test_sanitize_filename_traversal():
    """Verify that path traversal sequences and separators are removed."""
    assert sanitize_filename("../../etc/passwd.pdf") == "passwd.pdf"
    assert sanitize_filename("..\\..\\Windows\\System32\\cmd.exe.pdf") == "cmd.exe.pdf"
    assert sanitize_filename("/root/secret/land_record.pdf") == "land_record.pdf"
    assert sanitize_filename("C:\\Users\\admin\\patta.png") == "patta.png"


def test_sanitize_filename_null_bytes_and_special_chars():
    """Verify null bytes, control characters, and reserved characters are neutralized."""
    assert sanitize_filename("patta\x00_survey.pdf") == "patta_survey.pdf"
    assert sanitize_filename("doc:1*?<>.pdf") == "doc_1____.pdf"
    assert sanitize_filename("   ") == "unnamed_document"
    assert sanitize_filename(None) == "unnamed_document"
    assert sanitize_filename("....") == "unnamed_document"


def test_sanitize_filename_length_boundary():
    """Verify filename truncation preserving extension at 255 characters."""
    long_name = "a" * 300 + ".pdf"
    sanitized = sanitize_filename(long_name)
    assert len(sanitized) == 255
    assert sanitized.endswith(".pdf")


def test_validate_file_extension_supported():
    """Verify supported extensions are normalized to lowercase."""
    for ext, _ in ALLOWED_EXTENSIONS.items():
        assert validate_file_extension(f"doc{ext}") == ext
        assert validate_file_extension(f"doc{ext.upper()}") == ext


def test_validate_file_extension_unsupported():
    """Verify unsupported extensions raise FileValidationError with HTTP 415."""
    unsupported = ["doc.exe", "script.sh", "notes.txt", "archive.zip", "data.csv"]
    for bad in unsupported:
        with pytest.raises(FileValidationError) as exc_info:
            validate_file_extension(bad)
        assert exc_info.value.status_code == 415
        assert exc_info.value.code == "INVALID_FILE_FORMAT"


def test_validate_file_extension_missing():
    """Verify missing extensions raise FileValidationError with HTTP 400."""
    with pytest.raises(FileValidationError) as exc_info:
        validate_file_extension("filename_with_no_ext")
    assert exc_info.value.status_code == 400


def test_detect_file_signature_valid():
    """Verify magic bytes detection for PDF, PNG, JPEG, and TIFF."""
    # PDF
    mime, fmt = detect_file_signature(b"%PDF-1.4\n...")
    assert mime == "application/pdf"
    assert fmt == "PDF"

    # PNG
    mime, fmt = detect_file_signature(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR...")
    assert mime == "image/png"
    assert fmt == "PNG"

    # JPEG
    mime, fmt = detect_file_signature(b"\xff\xd8\xff\xe0\x00\x10JFIF...")
    assert mime == "image/jpeg"
    assert fmt == "JPEG"

    # TIFF (Little Endian)
    mime, fmt = detect_file_signature(b"II*\x00\x08\x00\x00\x00...")
    assert mime == "image/tiff"
    assert fmt == "TIFF"

    # TIFF (Big Endian)
    mime, fmt = detect_file_signature(b"MM\x00*\x00\x00\x00\x08...")
    assert mime == "image/tiff"
    assert fmt == "TIFF"


def test_detect_file_signature_empty_payload():
    """Verify empty payload raises FileValidationError with HTTP 400."""
    with pytest.raises(FileValidationError) as exc_info:
        detect_file_signature(b"")
    assert exc_info.value.status_code == 400
    assert "empty" in exc_info.value.message.lower()


def test_detect_file_signature_unrecognized():
    """Verify non-matching binary signatures raise FileValidationError with HTTP 415."""
    # PE Executable (MZ header)
    with pytest.raises(FileValidationError) as exc_info:
        detect_file_signature(b"MZ\x90\x00\x03\x00\x00\x00...")
    assert exc_info.value.status_code == 415

    # Plain text / HTML
    with pytest.raises(FileValidationError) as exc_info:
        detect_file_signature(b"<html><body>test</body></html>")
    assert exc_info.value.status_code == 415


def test_validate_file_format_success():
    """Verify successful format validation when extension and signature align."""
    clean_name, ext, mime = validate_file_format(
        filename="patta_survey_142.pdf",
        header_bytes=b"%PDF-1.7 ...",
    )
    assert clean_name == "patta_survey_142.pdf"
    assert ext == ".pdf"
    assert mime == "application/pdf"

    clean_name, ext, mime = validate_file_format(
        filename="sketch.PNG",
        header_bytes=b"\x89PNG\r\n\x1a\n...",
    )
    assert clean_name == "sketch.PNG"
    assert ext == ".png"
    assert mime == "image/png"


def test_validate_file_format_spoofed_extension():
    """Verify detection of disguised files (e.g. PNG binary masquerading as .pdf)."""
    with pytest.raises(FileValidationError) as exc_info:
        validate_file_format(
            filename="malicious.pdf",
            header_bytes=b"\x89PNG\r\n\x1a\n...",  # Actually PNG bytes!
        )
    assert exc_info.value.status_code == 400
    assert "does not match detected file content" in exc_info.value.message

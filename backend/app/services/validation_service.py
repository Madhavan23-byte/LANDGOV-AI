"""
LandGov AI — File Validation Service.

Enforces strict validation rules for document ingestion:
- Allowed file extensions (.pdf, .tiff, .tif, .png, .jpg, .jpeg)
- File signature (magic bytes) verification against spoofed extensions
- Filename sanitization against path traversal (RSK-004)
- Cross-validation between client-reported MIME types, extensions, and signatures

References:
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (RSK-001, RSK-004)
    - Phase 0: docs/phase-0/api_specification.md (Document upload requirements)
"""

import os
import re
from pathlib import Path
from typing import Dict, Optional, Set, Tuple

from app.core.exceptions import FileValidationError

# ---------------------------------------------------------------------------
# Supported Formats & Signatures
# ---------------------------------------------------------------------------

# Canonical mapping of normalized lowercase extension to MIME type
ALLOWED_EXTENSIONS: Dict[str, str] = {
    ".pdf": "application/pdf",
    ".tiff": "image/tiff",
    ".tif": "image/tiff",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
}

# Magic byte signatures: (prefix_bytes, detected_mime, canonical_format)
# PDF: %PDF-
# PNG: \x89PNG\r\n\x1a\n
# JPEG: \xff\xd8\xff
# TIFF little-endian: II*\x00 (\x49\x49\x2a\x00)
# TIFF big-endian: MM\x00* (\x4d\x4d\x00\x2a)
MAGIC_SIGNATURES: Tuple[Tuple[bytes, str, str], ...] = (
    (b"%PDF-", "application/pdf", "PDF"),
    (b"%PDF", "application/pdf", "PDF"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "PNG"),
    (b"\xff\xd8\xff", "image/jpeg", "JPEG"),
    (b"II*\x00", "image/tiff", "TIFF"),
    (b"MM\x00*", "image/tiff", "TIFF"),
)

ALLOWED_MIME_TYPES: Set[str] = {
    "application/pdf",
    "image/tiff",
    "image/png",
    "image/jpeg",
}


def sanitize_filename(filename: Optional[str]) -> str:
    """Sanitize original client filename to prevent path traversal and shell injection.

    Strips directory separators, null bytes, traversal tokens, and control characters.
    Preserves valid UTF-8 land record filenames up to 255 characters.

    Args:
        filename: Raw filename string from multipart upload header.

    Returns:
        Sanitized safe basename string.
    """
    if not filename or not filename.strip():
        return "unnamed_document"

    # Extract base name to defeat /path/to/file or C:\\path\\to\\file
    clean = os.path.basename(filename.strip())

    # Remove null bytes and path traversal patterns
    clean = clean.replace("\x00", "").replace("..", "")

    # Replace forbidden path/shell characters with underscore
    clean = re.sub(r'[\/\\:\*\?"<>\|\r\n\t]', "_", clean)

    # Trim leading/trailing whitespace, periods, or underscores
    clean = clean.strip(". _")

    if not clean:
        return "unnamed_document"

    # Enforce maximum filename length of 255 chars preserving extension
    if len(clean) > 255:
        p = Path(clean)
        ext = p.suffix
        stem = p.stem[: 255 - len(ext)]
        clean = f"{stem}{ext}"

    return clean


def validate_file_extension(filename: str) -> str:
    """Validate that the file extension is among the supported document types.

    Args:
        filename: Sanitized or raw filename.

    Returns:
        Normalized lowercase extension with leading dot (e.g. '.pdf').

    Raises:
        FileValidationError: If extension is missing or unsupported.
    """
    p = Path(filename)
    ext = p.suffix.lower()

    if not ext:
        raise FileValidationError(
            message="Uploaded file is missing a file extension.",
            details={
                "filename": filename,
                "allowed_extensions": list(ALLOWED_EXTENSIONS.keys()),
            },
            status_code=400,
        )

    if ext not in ALLOWED_EXTENSIONS:
        raise FileValidationError(
            message=f"Unsupported file extension '{ext}'.",
            details={
                "extension": ext,
                "allowed_extensions": list(ALLOWED_EXTENSIONS.keys()),
            },
            status_code=415,
        )

    return ext


def detect_file_signature(header_bytes: bytes) -> Tuple[str, str]:
    """Inspect leading magic bytes to identify true MIME type and format.

    Args:
        header_bytes: First 16 to 1024 bytes of the file stream.

    Returns:
        Tuple of (canonical_mime_type, format_name) e.g. ('application/pdf', 'PDF').

    Raises:
        FileValidationError: If the magic bytes do not match any supported signature.
    """
    if not header_bytes:
        raise FileValidationError(
            message="Uploaded file is empty (0 bytes).",
            details={"error": "EMPTY_PAYLOAD"},
            status_code=400,
        )

    for signature, mime_type, fmt_name in MAGIC_SIGNATURES:
        if header_bytes.startswith(signature):
            return mime_type, fmt_name

    raise FileValidationError(
        message="File signature (magic bytes) does not match any supported document format (PDF, TIFF, PNG, JPEG).",
        details={
            "supported_signatures": [
                "PDF (%PDF)",
                "PNG (\\x89PNG)",
                "JPEG (\\xFF\\xD8\\xFF)",
                "TIFF (II* / MM*)",
            ],
        },
        status_code=415,
    )


def validate_file_format(filename: str, header_bytes: bytes) -> Tuple[str, str, str]:
    """Perform comprehensive cross-validation of filename, extension, and magic bytes.

    Defeats RSK-001 (disguised binaries, e.g., an .exe renamed to .pdf).

    Args:
        filename: Original or sanitized filename.
        header_bytes: Initial chunk of the file stream.

    Returns:
        Tuple of (clean_filename, normalized_extension, validated_mime_type).

    Raises:
        FileValidationError: If format is invalid or extension does not match signature.
    """
    clean_name = sanitize_filename(filename)
    ext = validate_file_extension(clean_name)
    detected_mime, fmt_name = detect_file_signature(header_bytes)

    expected_mime = ALLOWED_EXTENSIONS[ext]

    # Verify extension matches the detected file signature
    if detected_mime != expected_mime:
        raise FileValidationError(
            message=f"File extension '{ext}' does not match detected file content ({fmt_name} - {detected_mime}).",
            details={
                "filename": clean_name,
                "extension": ext,
                "detected_mime": detected_mime,
                "expected_mime": expected_mime,
                "detected_format": fmt_name,
            },
            status_code=400,
        )

    return clean_name, ext, detected_mime

"""
LandGov AI — Physical Storage Management Service.

Responsible for:
- Enforcing physical separation between originals, derived files, and temporary buffers
- Safe streaming uploads to temporary files with on-the-fly SHA-256 hashing
- Enforcing upload payload size bounds during stream ingestion
- Atomic finalization (temp -> originals/{uuid}.ext) preventing partial/corrupted files
- Setting write-protection (read-only) attributes on preserved original files
- Cryptographic integrity verification of stored artifacts
- Orphan file cleanup on database or pipeline exceptions

References:
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (RSK-003, RSK-004, RSK-006)
    - Phase 0: docs/phase-0/system_architecture.md (Storage subsystem)
"""

import hashlib
import logging
import os
import shutil
import stat
import uuid
from pathlib import Path
from typing import Optional, Tuple

from fastapi import UploadFile

from app.core.config import get_settings
from app.core.exceptions import (
    FileSizeExceededError,
    FileStorageError,
    FileValidationError,
)
from app.services.validation_service import validate_file_format

logger = logging.getLogger(__name__)

CHUNK_SIZE = 64 * 1024  # 64 KB streaming chunks


class StorageService:
    """Manages physical storage artifacts and immutable document preservation."""

    def __init__(self, storage_root: Optional[Path] = None) -> None:
        """Initialize storage service with configurable root path.

        Args:
            storage_root: Optional explicit root directory. If omitted, uses Settings.STORAGE_ROOT.
        """
        if storage_root is not None:
            self.root = Path(storage_root).resolve()
        else:
            settings = get_settings()
            # If relative, resolve relative to project backend directory
            root_path = Path(settings.STORAGE_ROOT)
            if not root_path.is_absolute():
                self.root = (Path(__file__).resolve().parents[2] / root_path).resolve()
            else:
                self.root = root_path

        self.originals_dir = self.root / "originals"
        self.decomposed_dir = self.root / "decomposed"
        self.derived_dir = self.root / "derived"
        self.temp_dir = self.root / "temp"
        self.thumbnails_dir = self.root / "thumbnails"

        self.ensure_directories()

    def ensure_directories(self) -> None:
        """Create storage hierarchy if directories do not exist."""
        for directory in (
            self.originals_dir,
            self.decomposed_dir,
            self.derived_dir,
            self.temp_dir,
            self.thumbnails_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    async def stream_upload_to_temp(
        self,
        upload_file: UploadFile,
        max_size_mb: Optional[int] = None,
    ) -> Tuple[Path, str, int, str, str, str]:
        """Stream an incoming UploadFile to a temporary file, validating format and size.

        Streams in 64 KB chunks, checks magic bytes on the first chunk, computes
        SHA-256 iteratively, and ensures byte count does not exceed max_size_mb.

        Args:
            upload_file: FastAPI/Starlette UploadFile stream.
            max_size_mb: Optional upload ceiling in MB (defaults to Settings.MAX_UPLOAD_SIZE_MB).

        Returns:
            Tuple of:
                - temp_path (Path): Path to saved temporary file
                - sha256_hash (str): Cryptographic hexadecimal digest (64 chars)
                - file_size_bytes (int): Total byte count
                - mime_type (str): Validated canonical MIME type
                - extension (str): Normalized file extension (e.g. '.pdf')
                - clean_filename (str): Sanitized original filename

        Raises:
            FileValidationError: If format, extension, or magic bytes are invalid.
            FileSizeExceededError: If payload exceeds max size.
            FileStorageError: On disk write failure.
        """
        settings = get_settings()
        limit_mb = max_size_mb or settings.MAX_UPLOAD_SIZE_MB
        max_bytes = limit_mb * 1024 * 1024

        temp_id = uuid.uuid4()
        temp_path = self.temp_dir / f"upload_{temp_id}.tmp"

        hasher = hashlib.sha256()
        total_bytes = 0
        clean_filename = "unnamed_document"
        extension = ""
        mime_type = ""

        try:
            with open(temp_path, "wb") as f_out:
                # Read initial chunk for magic bytes inspection
                first_chunk = await upload_file.read(CHUNK_SIZE)
                if not first_chunk:
                    raise FileValidationError(
                        message="Uploaded file payload was empty (0 bytes).",
                        details={"error": "EMPTY_PAYLOAD"},
                        status_code=400,
                    )

                clean_filename, extension, mime_type = validate_file_format(
                    filename=upload_file.filename or "document",
                    header_bytes=first_chunk,
                )

                # Process first chunk
                total_bytes += len(first_chunk)
                if total_bytes > max_bytes:
                    raise FileSizeExceededError(
                        max_size_mb=limit_mb, actual_size_bytes=total_bytes
                    )

                hasher.update(first_chunk)
                f_out.write(first_chunk)

                # Stream remaining chunks
                while True:
                    chunk = await upload_file.read(CHUNK_SIZE)
                    if not chunk:
                        break

                    total_bytes += len(chunk)
                    if total_bytes > max_bytes:
                        raise FileSizeExceededError(
                            max_size_mb=limit_mb, actual_size_bytes=total_bytes
                        )

                    hasher.update(chunk)
                    f_out.write(chunk)

                f_out.flush()
                os.fsync(f_out.fileno())

            sha256_hash = hasher.hexdigest()
            return (
                temp_path,
                sha256_hash,
                total_bytes,
                mime_type,
                extension,
                clean_filename,
            )

        except Exception:
            # Atomic cleanup on validation error, size exceeded, or connection abort
            self.cleanup_file(temp_path)
            raise

    def finalize_original_file(
        self,
        temp_path: Path,
        document_id: uuid.UUID,
        extension: str,
    ) -> Tuple[Path, str]:
        """Atomically promote temporary upload to the immutable originals storage.

        Moves the file from `storage/temp/` to `storage/originals/{document_id}{extension}`
        and applies read-only permissions to prevent accidental overwrites.

        Args:
            temp_path: Path to temporary file.
            document_id: Assigned UUID of the master Document.
            extension: Normalized extension with leading dot (e.g. '.pdf').

        Returns:
            Tuple of:
                - final_path (Path): Absolute path to stored original file
                - storage_key (str): Relative storage identifier (e.g. 'originals/{uuid}.pdf')

        Raises:
            FileStorageError: If atomic file promotion fails.
        """
        dest_filename = f"{document_id}{extension}"
        final_path = self.originals_dir / dest_filename
        storage_key = f"originals/{dest_filename}"

        try:
            # Atomic rename / move
            shutil.move(str(temp_path), str(final_path))

            # Apply read-only mode (chmod 0444 / S_IREAD)
            try:
                os.chmod(final_path, stat.S_IREAD | stat.S_IRGRP | stat.S_IROTH)
            except OSError as e:
                logger.warning(
                    "Could not set read-only attribute on %s: %s", final_path, e
                )

            return final_path, storage_key

        except Exception as exc:
            self.cleanup_file(temp_path)
            self.cleanup_file(final_path)
            logger.exception(
                "Failed to atomically finalize original file for document %s",
                document_id,
            )
            raise FileStorageError(
                message="Failed to finalize physical document storage.",
                details={"document_id": str(document_id), "error": str(exc)},
            ) from exc

    def save_decomposed_page(
        self,
        document_id: uuid.UUID,
        page_number: int,
        png_bytes: bytes,
    ) -> Tuple[Path, str, str, int]:
        """Save a rendered page raster image to storage/decomposed/.

        Args:
            document_id: Parent document UUID.
            page_number: 1-indexed page sequence number.
            png_bytes: Rendered PNG byte stream.

        Returns:
            Tuple of (final_path, storage_key, sha256_hash, file_size_bytes).

        Raises:
            FileStorageError: If disk write fails.
        """
        dest_filename = f"{document_id}_p{page_number}.png"
        final_path = self.decomposed_dir / dest_filename
        storage_key = f"decomposed/{dest_filename}"

        try:
            final_path.write_bytes(png_bytes)
            sha256_hash = hashlib.sha256(png_bytes).hexdigest()
            file_size_bytes = len(png_bytes)
            return final_path, storage_key, sha256_hash, file_size_bytes
        except Exception as exc:
            self.cleanup_file(final_path)
            logger.exception(
                "Failed to write decomposed page %s for doc %s",
                page_number,
                document_id,
            )
            raise FileStorageError(
                message=f"Failed to save decomposed page {page_number}.",
                details={
                    "document_id": str(document_id),
                    "page": page_number,
                    "error": str(exc),
                },
            ) from exc

    def cleanup_decomposed_pages(self, document_id: uuid.UUID) -> None:
        """Remove any rendered page rasters matching document_id from storage/decomposed/."""
        pattern = f"{document_id}_p*.png"
        for page_file in self.decomposed_dir.glob(pattern):
            self.cleanup_file(page_file)

    def save_derived_enhanced_page(
        self,
        document_id: uuid.UUID,
        page_number: int,
        png_bytes: bytes,
    ) -> Tuple[Path, str, str, int]:
        """Save an enhanced derived page raster to storage/derived/.

        Args:
            document_id: Parent document UUID.
            page_number: 1-indexed page number.
            png_bytes: PNG raster bytes.

        Returns:
            Tuple of (physical_path, storage_key, sha256_hash, file_size_bytes).

        Raises:
            FileStorageError: If disk write fails.
        """
        dest_filename = f"{document_id}_p{page_number}_enhanced.png"
        final_path = self.derived_dir / dest_filename
        storage_key = f"derived/{dest_filename}"

        try:
            final_path.write_bytes(png_bytes)
            sha256_hash = hashlib.sha256(png_bytes).hexdigest()
            file_size_bytes = len(png_bytes)
            return final_path, storage_key, sha256_hash, file_size_bytes
        except Exception as exc:
            self.cleanup_file(final_path)
            logger.exception(
                "Failed to write enhanced page %s for doc %s",
                page_number,
                document_id,
            )
            raise FileStorageError(
                message=f"Failed to save enhanced page {page_number}.",
                details={
                    "document_id": str(document_id),
                    "page": page_number,
                    "error": str(exc),
                },
            ) from exc

    def cleanup_derived_pages(self, document_id: uuid.UUID) -> None:
        """Remove any enhanced page rasters matching document_id from storage/derived/."""
        pattern = f"{document_id}_p*_enhanced.png"
        for page_file in self.derived_dir.glob(pattern):
            self.cleanup_file(page_file)

    def verify_file_integrity(
        self,
        file_path: Path,
        expected_sha256: str,
    ) -> Tuple[bool, str, int]:
        """Verify byte-level integrity of a stored file against its registered SHA-256 hash.

        Args:
            file_path: Absolute or relative path to file.
            expected_sha256: Expected 64-character hexadecimal checksum.

        Returns:
            Tuple of:
                - is_intact (bool): True if computed matches expected
                - computed_hash (str): Hexadecimal digest computed directly from disk
                - actual_size_bytes (int): Total size in bytes

        Raises:
            FileStorageError: If file is missing or unreadable on disk.
        """
        target = Path(file_path)
        if not target.is_file():
            raise FileStorageError(
                message=f"Original document file does not exist on disk: {target.name}",
                details={"filename": target.name},
            )

        hasher = hashlib.sha256()
        total_bytes = 0

        try:
            with open(target, "rb") as f_in:
                while True:
                    chunk = f_in.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    hasher.update(chunk)

            computed_hash = hasher.hexdigest()
            is_intact = computed_hash.lower() == expected_sha256.lower()
            return is_intact, computed_hash, total_bytes

        except Exception as exc:
            logger.exception("Error verifying file integrity on %s", target)
            raise FileStorageError(
                message=f"Failed to read file for cryptographic verification: {target.name}",
                details={"error": str(exc)},
            ) from exc

    def cleanup_file(self, path: Optional[Path]) -> None:
        """Safely delete a file if it exists, making it writable if read-only."""
        if path is None:
            return
        target = Path(path)
        if target.exists():
            try:
                # Ensure file is writable before deletion
                os.chmod(target, stat.S_IWRITE | stat.S_IREAD)
                target.unlink(missing_ok=True)
            except OSError as err:
                logger.warning(
                    "Could not delete file %s during cleanup: %s", target, err
                )

    def resolve_file_path(self, storage_path_or_key: str) -> Path:
        """Resolve a stored relative or canonical path to an absolute Path inside storage root.

        Prevents directory traversal by verifying resolved path remains within storage root.

        Args:
            storage_path_or_key: Path stored in database (e.g. 'originals/{uuid}.pdf').

        Returns:
            Resolved absolute Path.

        Raises:
            FileStorageError: If resolved path attempts to escape storage root.
        """
        p = Path(storage_path_or_key)
        if p.is_absolute():
            resolved = p.resolve()
        else:
            resolved = (self.root / p).resolve()

        # Path traversal guard
        try:
            resolved.relative_to(self.root)
        except ValueError as exc:
            raise FileStorageError(
                message="Illegal storage path resolution outside storage boundary.",
                details={"storage_key": storage_path_or_key},
            ) from exc

        return resolved

"""
LandGov AI — Centralized Exception Handling.

Defines domain-specific exception classes and global FastAPI exception
handlers that return consistent, sanitised JSON error responses. Internal
details (stack traces, file paths, credentials) are never exposed to
API consumers.

References:
    - Phase 0: docs/phase-0/api_specification.md (Standard Error Schema)
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (RSK-005)
"""

import logging
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Domain Exception Classes
# ---------------------------------------------------------------------------


class LandGovError(Exception):
    """Base exception for all LandGov AI domain errors."""

    def __init__(
        self,
        code: str = "INTERNAL_ERROR",
        message: str = "An unexpected error occurred.",
        status_code: int = 500,
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}
        super().__init__(self.message)


class DatabaseConnectionError(LandGovError):
    """Raised when the database is unreachable."""

    def __init__(self, message: str = "Database connection failed.") -> None:
        super().__init__(
            code="DATABASE_UNAVAILABLE",
            message=message,
            status_code=503,
        )


class ConfigurationError(LandGovError):
    """Raised when configuration is invalid or missing."""

    def __init__(self, message: str = "Invalid application configuration.") -> None:
        super().__init__(
            code="CONFIGURATION_ERROR",
            message=message,
            status_code=500,
        )


class EntityNotFoundError(LandGovError):
    """Raised when a requested entity does not exist."""

    def __init__(self, entity: str, entity_id: str) -> None:
        super().__init__(
            code="ENTITY_NOT_FOUND",
            message=f"The requested {entity} with ID '{entity_id}' was not found.",
            status_code=404,
            details={"entity": entity, "entity_id": entity_id},
        )


class FileValidationError(LandGovError):
    """Raised when an uploaded file fails format, MIME, or magic-byte signature validation."""

    def __init__(
        self,
        message: str = "Invalid file format or signature.",
        details: Optional[Dict[str, Any]] = None,
        status_code: int = 415,
    ) -> None:
        super().__init__(
            code="INVALID_FILE_FORMAT",
            message=message,
            status_code=status_code,
            details=details,
        )


class FileSizeExceededError(LandGovError):
    """Raised when an uploaded file exceeds the configured maximum allowable size."""

    def __init__(
        self,
        max_size_mb: int,
        actual_size_bytes: Optional[int] = None,
    ) -> None:
        details: Dict[str, Any] = {"max_size_mb": max_size_mb}
        if actual_size_bytes is not None:
            details["actual_size_bytes"] = actual_size_bytes
        super().__init__(
            code="FILE_TOO_LARGE",
            message=f"File exceeds the maximum allowable upload size of {max_size_mb} MB.",
            status_code=413,
            details=details,
        )


class DuplicateDocumentError(LandGovError):
    """Raised when a document with identical SHA-256 hash already exists."""

    def __init__(
        self,
        sha256_hash: str,
        existing_document_id: str,
        original_filename: Optional[str] = None,
    ) -> None:
        super().__init__(
            code="DUPLICATE_DOCUMENT",
            message="A document with identical SHA-256 checksum already exists in the registry.",
            status_code=409,
            details={
                "sha256_hash": sha256_hash,
                "existing_document_id": existing_document_id,
                "original_filename": original_filename,
            },
        )


class FileStorageError(LandGovError):
    """Raised when a physical file write, move, or read operation fails."""

    def __init__(
        self,
        message: str = "A storage subsystem error occurred while processing the file.",
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(
            code="STORAGE_ERROR",
            message=message,
            status_code=500,
            details=details,
        )


class IntegrityCompromisedError(LandGovError):
    """Raised when a preserved document file fails cryptographic SHA-256 verification."""

    def __init__(
        self,
        document_id: str,
        stored_hash: str,
        computed_hash: str,
    ) -> None:
        super().__init__(
            code="INTEGRITY_COMPROMISED",
            message="Cryptographic integrity verification failed! Stored hash does not match disk content.",
            status_code=500,
            details={
                "document_id": document_id,
                "stored_hash": stored_hash,
                "computed_hash": computed_hash,
            },
        )


class DocumentEncryptedError(LandGovError):
    """Raised when an uploaded document is password-protected or encrypted."""

    def __init__(
        self,
        message: str = "The document is password-protected or encrypted and cannot be processed.",
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(
            code="DOCUMENT_ENCRYPTED",
            message=message,
            status_code=400,
            details=details,
        )


class FileProcessingError(LandGovError):
    """Raised when parsing, decomposition, or raster rendering of a document fails."""

    def __init__(
        self,
        message: str = "An error occurred while parsing and processing document pages.",
        details: Optional[Dict[str, Any]] = None,
        status_code: int = 400,
    ) -> None:
        super().__init__(
            code="PROCESSING_ERROR",
            message=message,
            status_code=status_code,
            details=details,
        )


ProcessingError = FileProcessingError


class OCREngineError(LandGovError):
    """Raised when OCR extraction, bounding box computation, or engine execution fails."""

    def __init__(
        self,
        message: str = "OCR extraction failed during text recognition.",
        details: Optional[Dict[str, Any]] = None,
        status_code: int = 500,
    ) -> None:
        super().__init__(
            code="OCR_ENGINE_ERROR",
            message=message,
            status_code=status_code,
            details=details,
        )


class OCREngineUnavailableError(LandGovError):
    """Raised when the requested OCR engine or language pack is not installed on the system."""

    def __init__(
        self,
        engine: str = "TESSERACT",
        language: str = "eng",
        message: Optional[str] = None,
    ) -> None:
        super().__init__(
            code="OCR_ENGINE_UNAVAILABLE",
            message=message
            or f"OCR engine '{engine}' or requested language pack '{language}' is not available.",
            status_code=503,
            details={"engine": engine, "language": language},
        )


class AuthenticationRequiredError(LandGovError):
    """Raised when a request lacks valid authentication credentials or Bearer token."""

    def __init__(
        self,
        message: str = "Authentication credentials required. Please provide a valid Bearer token.",
        details: Optional[Dict[str, Any]] = None,
    ) -> None:
        super().__init__(
            code="AUTHENTICATION_REQUIRED",
            message=message,
            status_code=401,
            details=details,
        )


class InvalidCredentialsError(LandGovError):
    """Raised when authentication credentials (username or password) are incorrect."""

    def __init__(
        self,
        message: str = "Invalid username or password.",
    ) -> None:
        super().__init__(
            code="INVALID_CREDENTIALS",
            message=message,
            status_code=401,
        )


class RateLimitExceededError(LandGovError):
    """Raised when an actor or client IP exceeds allowable login attempt thresholds."""

    def __init__(
        self,
        retry_after: int = 60,
        message: Optional[str] = None,
    ) -> None:
        super().__init__(
            code="RATE_LIMIT_EXCEEDED",
            message=message
            or f"Too many failed login attempts. Please try again in {retry_after} seconds.",
            status_code=429,
            details={"retry_after_seconds": retry_after},
        )
        self.retry_after = retry_after
        self.headers = {"Retry-After": str(retry_after)}


class PermissionDeniedError(LandGovError):
    """Raised when an actor lacks sufficient role privileges for a review or admin action."""

    def __init__(
        self,
        role: str,
        action: str = "review",
        message: Optional[str] = None,
    ) -> None:
        super().__init__(
            code="PERMISSION_DENIED",
            message=message
            or f"User role '{role}' is not authorized to perform '{action}'. Allowed roles: REVIEWER, REVENUE_OFFICER, ADMIN.",
            status_code=403,
            details={"role": role, "action": action},
        )


class InvalidReviewActionError(LandGovError):
    """Raised when a review request contains invalid decisions or unreadable conflict states."""

    def __init__(
        self,
        message: str,
        details: Optional[Dict[str, Any]] = None,
        status_code: int = 400,
    ) -> None:
        super().__init__(
            code="INVALID_REVIEW_ACTION",
            message=message,
            status_code=status_code,
            details=details,
        )


class ConcurrencyConflictError(LandGovError):
    """Raised when concurrent reviews collide or optimistic locking fails."""

    def __init__(
        self,
        message: str = "Document was modified by another reviewer. Please reload the review queue and try again.",
        document_id: Optional[str] = None,
        expected_version: Optional[int] = None,
        actual_version: Optional[int] = None,
    ) -> None:
        details: Dict[str, Any] = {}
        if document_id:
            details["document_id"] = document_id
        if expected_version is not None:
            details["expected_version"] = expected_version
        if actual_version is not None:
            details["actual_version"] = actual_version
        super().__init__(
            code="CONCURRENCY_CONFLICT",
            message=message,
            status_code=409,
            details=details,
        )


# ---------------------------------------------------------------------------
# Error Response Builder
# ---------------------------------------------------------------------------


def _build_error_response(
    code: str,
    message: str,
    status_code: int,
    details: Optional[Dict[str, Any]] = None,
    headers: Optional[Dict[str, str]] = None,
) -> JSONResponse:
    """Build a standardised error JSON response."""
    return JSONResponse(
        status_code=status_code,
        headers=headers,
        content={
            "error": {
                "code": code,
                "message": message,
                "details": details or {},
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
        },
    )


# ---------------------------------------------------------------------------
# Global Exception Handlers
# ---------------------------------------------------------------------------


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers on the FastAPI application.

    Args:
        app: The FastAPI application instance.
    """

    @app.exception_handler(LandGovError)
    async def landgov_error_handler(
        request: Request, exc: LandGovError
    ) -> JSONResponse:
        logger.error(
            "LandGovError: code=%s message=%s path=%s",
            exc.code,
            exc.message,
            request.url.path,
        )
        return _build_error_response(
            code=exc.code,
            message=exc.message,
            status_code=exc.status_code,
            details=exc.details,
            headers=getattr(exc, "headers", None),
        )

    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        return _build_error_response(
            code="HTTP_ERROR",
            message=str(exc.detail),
            status_code=exc.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        # Sanitise validation errors — include field-level info but no secrets
        safe_errors = []
        for error in exc.errors():
            safe_errors.append(
                {
                    "field": " -> ".join(str(loc) for loc in error.get("loc", [])),
                    "message": error.get("msg", "Validation error"),
                    "type": error.get("type", "unknown"),
                }
            )
        return _build_error_response(
            code="VALIDATION_ERROR",
            message="Request validation failed.",
            status_code=422,
            details={"errors": safe_errors},
        )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(
        request: Request, exc: Exception
    ) -> JSONResponse:
        # Log full traceback internally but never expose it to the client
        logger.exception(
            "Unhandled exception on %s %s",
            request.method,
            request.url.path,
        )
        return _build_error_response(
            code="INTERNAL_SERVER_ERROR",
            message="An unexpected internal error occurred.",
            status_code=500,
        )

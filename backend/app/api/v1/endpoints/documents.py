"""
LandGov AI — Document Ingestion and Preservation Endpoints.

Implements RESTful contracts for:
- POST /api/v1/documents: Ingest, validate, hash, and store immutable original documents
- GET /api/v1/documents: Paginated listing and multi-attribute filtering
- GET /api/v1/documents/{document_id}: Detailed metadata view
- GET /api/v1/documents/{document_id}/original: Authenticated bit-preserved file streaming
- GET /api/v1/documents/{document_id}/verify-integrity: Cryptographic SHA-256 verification

References:
    - Phase 0: docs/phase-0/api_specification.md (Sections 2.1 - 2.4)
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (RSK-001 through RSK-006)
"""

import math
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user, get_storage_service
from app.core.exceptions import (
    DuplicateDocumentError,
    EntityNotFoundError,
    FileStorageError,
    LandGovError,
)
from app.database.session import get_db_session
from app.models.document import Document, DocumentFile
from app.models.user import User
from app.repositories.audit_repo import AuditLogRepository
from app.repositories.document_repo import DocumentFileRepository, DocumentRepository
from app.schemas.document import (
    DocumentCreateResponse,
    DocumentDetailResponse,
    DocumentFileSummary,
    DocumentListResponse,
    IntegrityVerificationResponse,
)
from app.services.storage_service import StorageService

router = APIRouter(prefix="/documents", tags=["Documents"])


def _build_download_url(request: Request, document_id: uuid.UUID) -> str:
    """Build canonical API download URL for document's preserved original file."""
    return f"{request.base_url}api/v1/documents/{document_id}/original"


# ---------------------------------------------------------------------------
# POST /api/v1/documents — Ingest & Preserve Document
# ---------------------------------------------------------------------------


@router.post(
    "",
    response_model=DocumentCreateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and preserve a land document",
    description=(
        "Upload a land record (PDF, TIFF, PNG, JPEG), validate file signatures, "
        "compute SHA-256 digest, reject duplicates, and preserve original file immutably."
    ),
)
async def upload_document(
    request: Request,
    file: UploadFile = File(..., description="Document binary stream"),
    source_id: Optional[uuid.UUID] = Form(
        None, description="Institutional provenance source UUID"
    ),
    document_type: str = Form("UNCLASSIFIED", description="Land record classification"),
    uploaded_by_user_id: Optional[uuid.UUID] = Form(
        None, description="Optional explicit uploader user UUID"
    ),
    db: AsyncSession = Depends(get_db_session),
    storage: StorageService = Depends(get_storage_service),
    current_user: User = Depends(get_current_user),
) -> DocumentCreateResponse:
    """Ingest, validate, hash, and store a land document."""
    doc_repo = DocumentRepository(db)
    file_repo = DocumentFileRepository(db)
    audit_repo = AuditLogRepository(db)

    uploader_id = uploaded_by_user_id or current_user.id

    # 1. Stream upload to temporary file while hashing and checking magic bytes
    (
        temp_path,
        sha256_hash,
        file_size,
        mime_type,
        extension,
        clean_filename,
    ) = await storage.stream_upload_to_temp(file)

    # 2. Check for duplicate SHA-256 hash
    existing_doc = await doc_repo.get_by_sha256(sha256_hash)
    if existing_doc is not None:
        storage.cleanup_file(temp_path)
        raise DuplicateDocumentError(
            sha256_hash=sha256_hash,
            existing_document_id=str(existing_doc.id),
            original_filename=existing_doc.original_filename,
        )

    # 3. Generate document UUID and finalize original file atomically
    doc_id = uuid.uuid4()
    final_path = None
    try:
        final_path, storage_key = storage.finalize_original_file(
            temp_path=temp_path,
            document_id=doc_id,
            extension=extension,
        )

        # 4. Insert Document master record
        doc = Document(
            id=doc_id,
            original_filename=clean_filename,
            mime_type=mime_type,
            file_size_bytes=file_size,
            sha256_hash=sha256_hash,
            document_type=document_type.upper(),
            processing_status="UPLOADED",
            total_pages=1,
            source_id=source_id,
            uploaded_by_user_id=uploader_id,
        )
        await doc_repo.create(doc)

        # 5. Insert DocumentFile record for ORIGINAL_ARCHIVE tier
        orig_file = DocumentFile(
            document_id=doc_id,
            file_category="ORIGINAL_ARCHIVE",
            storage_path=storage_key,
            sha256_hash=sha256_hash,
            file_size_bytes=file_size,
            is_read_only=True,
        )
        await file_repo.create(orig_file)

        # 6. Record audit log entry
        client_ip = request.client.host if request.client else None
        user_agent = request.headers.get("user-agent")
        await audit_repo.log_event(
            action="DOCUMENT_UPLOADED",
            target_entity="documents",
            target_entity_id=doc_id,
            actor_user_id=uploader_id,
            ip_address=client_ip,
            user_agent=user_agent,
            payload_after={
                "filename": clean_filename,
                "sha256": sha256_hash,
                "size_bytes": file_size,
                "document_type": document_type.upper(),
            },
        )

        # Commit transaction
        await db.flush()

        return DocumentCreateResponse(
            id=doc.id,
            file_number=doc.file_number,
            original_filename=doc.original_filename,
            mime_type=doc.mime_type,
            file_size_bytes=doc.file_size_bytes,
            sha256_hash=doc.sha256_hash,
            document_type=doc.document_type,
            processing_status=doc.processing_status,
            total_pages=doc.total_pages,
            source_id=doc.source_id,
            uploaded_by_user_id=doc.uploaded_by_user_id,
            created_at=doc.created_at,
            download_url=_build_download_url(request, doc.id),
        )

    except Exception as exc:
        # Atomic rollback: remove finalized file so no orphan exists on disk
        if final_path:
            storage.cleanup_file(final_path)
        if isinstance(exc, LandGovError):
            raise
        raise FileStorageError(
            message="Database persistence failed during document ingestion.",
            details={"document_id": str(doc_id), "error": str(exc)},
        ) from exc


# ---------------------------------------------------------------------------
# GET /api/v1/documents — Paginated List & Search
# ---------------------------------------------------------------------------


@router.get(
    "",
    response_model=DocumentListResponse,
    summary="List and filter ingested documents",
    description="Retrieve a paginated collection of documents with optional filtering by type, status, or SHA-256.",
)
async def list_documents(
    request: Request,
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page"),
    document_type: Optional[str] = Query(None, description="Filter by document type"),
    status_filter: Optional[str] = Query(
        None, alias="status", description="Filter by processing status"
    ),
    sha256: Optional[str] = Query(None, description="Filter by exact SHA-256 checksum"),
    db: AsyncSession = Depends(get_db_session),
) -> DocumentListResponse:
    """List documents with pagination and filters."""
    doc_repo = DocumentRepository(db)

    skip = (page - 1) * page_size
    items = await doc_repo.filter_documents(
        document_type=document_type.upper() if document_type else None,
        processing_status=status_filter.upper() if status_filter else None,
        sha256_hash=sha256.lower() if sha256 else None,
        skip=skip,
        limit=page_size,
    )
    total = await doc_repo.count_documents(
        document_type=document_type.upper() if document_type else None,
        processing_status=status_filter.upper() if status_filter else None,
        sha256_hash=sha256.lower() if sha256 else None,
    )

    total_pages = math.ceil(total / page_size) if total > 0 else 1

    response_items = [
        DocumentCreateResponse(
            id=d.id,
            file_number=d.file_number,
            original_filename=d.original_filename,
            mime_type=d.mime_type,
            file_size_bytes=d.file_size_bytes,
            sha256_hash=d.sha256_hash,
            document_type=d.document_type,
            processing_status=d.processing_status,
            total_pages=d.total_pages,
            source_id=d.source_id,
            uploaded_by_user_id=d.uploaded_by_user_id,
            created_at=d.created_at,
            download_url=_build_download_url(request, d.id),
        )
        for d in items
    ]

    return DocumentListResponse(
        items=response_items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id} — Detail View
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}",
    response_model=DocumentDetailResponse,
    summary="Get document details",
    description="Retrieve comprehensive metadata, jurisdictional properties, and file artifacts for a document.",
)
async def get_document(
    request: Request,
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_session),
) -> DocumentDetailResponse:
    """Fetch complete metadata and file artifact references for a document."""
    doc_repo = DocumentRepository(db)
    doc = await doc_repo.get_with_files(document_id)

    if doc is None:
        raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

    file_summaries = [
        DocumentFileSummary(
            id=f.id,
            file_category=f.file_category,
            file_size_bytes=f.file_size_bytes,
            sha256_hash=f.sha256_hash,
            is_read_only=f.is_read_only,
            created_at=f.created_at,
        )
        for f in doc.files
    ]

    return DocumentDetailResponse(
        id=doc.id,
        file_number=doc.file_number,
        original_filename=doc.original_filename,
        mime_type=doc.mime_type,
        file_size_bytes=doc.file_size_bytes,
        sha256_hash=doc.sha256_hash,
        document_type=doc.document_type,
        processing_status=doc.processing_status,
        total_pages=doc.total_pages,
        district=None,
        taluk=None,
        village=None,
        survey_number=None,
        subdivision=None,
        source_id=doc.source_id,
        uploaded_by_user_id=doc.uploaded_by_user_id,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
        files=file_summaries,
        download_url=_build_download_url(request, doc.id),
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/original — Streaming Download
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/original",
    summary="Download bit-preserved original file",
    description="Stream the unaltered original file bytes with cryptographic ETag and audit tracking.",
)
async def download_original(
    request: Request,
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_session),
    storage: StorageService = Depends(get_storage_service),
    current_user: User = Depends(get_current_user),
) -> FileResponse:
    """Stream the unaltered, bit-preserved original document file."""
    doc_repo = DocumentRepository(db)
    file_repo = DocumentFileRepository(db)
    audit_repo = AuditLogRepository(db)

    doc = await doc_repo.get_by_id(document_id)
    if doc is None:
        raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

    orig_file = await file_repo.get_original_file(document_id)
    if orig_file is None:
        raise EntityNotFoundError(
            entity="Original file artifact for Document", entity_id=str(document_id)
        )

    physical_path = storage.resolve_file_path(orig_file.storage_path)
    if not physical_path.is_file():
        raise FileStorageError(
            message="Original document file is missing from physical storage.",
            details={"document_id": str(document_id)},
        )

    # Record access audit event
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    await audit_repo.log_event(
        action="ORIGINAL_ACCESSED",
        target_entity="documents",
        target_entity_id=document_id,
        actor_user_id=current_user.id,
        ip_address=client_ip,
        user_agent=user_agent,
        payload_after={
            "access_type": "STREAM_DOWNLOAD",
            "filename": doc.original_filename,
            "sha256": doc.sha256_hash,
        },
    )

    return FileResponse(
        path=physical_path,
        media_type=doc.mime_type,
        filename=doc.original_filename,
        headers={
            "ETag": f'"{doc.sha256_hash}"',
            "Accept-Ranges": "bytes",
        },
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/verify-integrity — Integrity Check
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/verify-integrity",
    response_model=IntegrityVerificationResponse,
    summary="Cryptographic integrity verification",
    description="Recompute the SHA-256 hash directly from physical disk storage and compare against the registered database hash.",
)
async def verify_document_integrity(
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_session),
    storage: StorageService = Depends(get_storage_service),
) -> IntegrityVerificationResponse:
    """Verify cryptographic byte-for-byte integrity of the preserved original file."""
    doc_repo = DocumentRepository(db)
    file_repo = DocumentFileRepository(db)

    doc = await doc_repo.get_by_id(document_id)
    if doc is None:
        raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

    orig_file = await file_repo.get_original_file(document_id)
    if orig_file is None:
        raise EntityNotFoundError(
            entity="Original file artifact for Document", entity_id=str(document_id)
        )

    physical_path = storage.resolve_file_path(orig_file.storage_path)
    is_intact, computed_hash, disk_size = storage.verify_file_integrity(
        file_path=physical_path,
        expected_sha256=doc.sha256_hash,
    )

    verification_status = "VERIFIED_INTACT" if is_intact else "INTEGRITY_COMPROMISED"

    return IntegrityVerificationResponse(
        document_id=doc.id,
        is_intact=is_intact,
        stored_sha256=doc.sha256_hash,
        computed_sha256=computed_hash,
        file_size_bytes=disk_size,
        verification_status=verification_status,
        verified_at=datetime.now(timezone.utc),
    )

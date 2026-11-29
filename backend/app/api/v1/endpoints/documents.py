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
from typing import List, Optional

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

from app.api.deps import (
    get_current_user,
    get_field_extraction_service,
    get_ocr_service,
    get_processing_service,
    get_review_service,
    get_storage_service,
)
from app.core.exceptions import (
    DuplicateDocumentError,
    EntityNotFoundError,
    FileStorageError,
    LandGovError,
    PermissionDeniedError,
)
from app.database.session import get_db_session
from app.models.document import Document, DocumentFile
from app.models.user import User
from app.repositories.audit_repo import AuditLogRepository
from app.repositories.document_repo import (
    DocumentFileRepository,
    DocumentPageRepository,
    DocumentRepository,
    ProcessingJobRepository,
)
from app.extraction.service import FieldExtractionService
from app.ocr.service import OCRService
from app.processing.enhancer import EnhancementConfig
from app.services.review_service import ReviewService
from app.schemas.review import (
    DocumentReviewRequest,
    DocumentReviewResponse,
    DocumentReviewStatusResponse,
    DocumentVersionResponse,
    ReviewHistoryItemResponse,
    SingleFieldReviewRequest,
    VerifiedFieldsListResponse,
)
from app.schemas.document import (
    DocumentCreateResponse,
    DocumentDetailResponse,
    DocumentFileSummary,
    DocumentListResponse,
    IntegrityVerificationResponse,
)
from app.schemas.field import (
    DocumentFieldsResponse,
    ExtractedFieldResponse,
    ExtractFieldsRequest,
    FieldExtractionSummaryResponse,
)
from app.schemas.ocr import (
    DocumentOCRSummaryResponse,
    OCRDocumentRequest,
    OCRPageRequest,
    OCRResultResponse,
)
from app.schemas.processing import (
    DecomposeRequest,
    DocumentEnhancementResponse,
    DocumentPagesResponse,
    EnhanceDocumentRequest,
    EnhancePageRequest,
    PageComparisonResponse,
    PageDetailResponse,
    PageEnhancementResponse,
    ProcessingJobResponse,
)
from app.services.processing_service import ProcessingService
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

    # RBAC Enforcement: Only REVENUE_OFFICER and ADMIN can upload documents
    user_role = (current_user.role or "").upper()
    if user_role not in ("ADMIN", "REVENUE_OFFICER"):
        raise PermissionDeniedError(
            role=user_role,
            action="upload_document",
            message=f"Document ingestion restricted to REVENUE_OFFICER or ADMIN roles. Current role: {user_role}.",
        )

    # Prevent uploader identity spoofing: unless caller is ADMIN, uploader is strictly current_user.id
    if uploaded_by_user_id and user_role == "ADMIN":
        uploader_id = uploaded_by_user_id
    else:
        uploader_id = current_user.id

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
    current_user: User = Depends(get_current_user),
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

    # RBAC Enforcement: REVIEWER role is restricted from direct master original file download
    user_role = (current_user.role or "").upper()
    if user_role == "REVIEWER":
        raise PermissionDeniedError(
            role=user_role,
            action="download_original_master",
            message="Direct download of bit-preserved master original file is restricted. Reviewers must view decomposed or derived imagery only.",
        )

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


def _build_page_image_url(
    request: Request, document_id: uuid.UUID, page_number: int
) -> str:
    """Build canonical API download URL to stream page PNG image."""
    return f"{request.base_url}api/v1/documents/{document_id}/pages/{page_number}/image"


# ---------------------------------------------------------------------------
# POST /api/v1/documents/{document_id}/decompose — Decompose Pages & Run IQA
# ---------------------------------------------------------------------------


@router.post(
    "/{document_id}/decompose",
    response_model=ProcessingJobResponse,
    summary="Decompose document pages and compute Image Quality Assessment",
    description=(
        "Losslessly decompose a multi-page PDF or image into discrete 300 DPI page rasters, "
        "compute optical IQA metrics (blur, skew, brightness, contrast), and track execution."
    ),
)
async def decompose_document(
    document_id: uuid.UUID,
    body: DecomposeRequest = DecomposeRequest(),
    service: ProcessingService = Depends(get_processing_service),
) -> ProcessingJobResponse:
    """Trigger lossless page decomposition and IQA pipeline."""
    job = await service.decompose_document(document_id=document_id, dpi=body.dpi)
    return ProcessingJobResponse(
        job_id=job.id,
        document_id=job.document_id,
        job_type=job.job_type,
        status=job.status,
        progress_percent=job.progress_percent,
        error_message=job.error_message,
        execution_metadata=job.execution_metadata,
        started_at=job.started_at,
        completed_at=job.completed_at,
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/pages — List Decomposed Pages
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/pages",
    response_model=DocumentPagesResponse,
    summary="List decomposed pages and quality assessment metrics",
    description="Retrieve all decomposed pages for a document with pixel dimensions, DPI, blur score, skew, and quality flags.",
)
async def list_document_pages(
    request: Request,
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_session),
) -> DocumentPagesResponse:
    """List decomposed pages and IQA metrics for a document."""
    doc_repo = DocumentRepository(db)
    page_repo = DocumentPageRepository(db)

    doc = await doc_repo.get_by_id(document_id)
    if doc is None:
        raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

    pages = await page_repo.get_pages_for_document(document_id)
    items = [
        PageDetailResponse(
            id=p.id,
            document_id=p.document_id,
            page_number=p.page_number,
            width_pixels=p.width_pixels,
            height_pixels=p.height_pixels,
            dpi=p.dpi,
            blur_score=p.blur_score,
            skew_angle=p.skew_angle,
            quality_flag=p.quality_flag,
            image_url=_build_page_image_url(request, document_id, p.page_number),
            created_at=p.created_at,
        )
        for p in pages
    ]

    return DocumentPagesResponse(
        document_id=document_id,
        total_pages=len(items),
        pages=items,
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/pages/{page_number} — Single Page Detail
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/pages/{page_number}",
    response_model=PageDetailResponse,
    summary="Get single page details and quality metrics",
    description="Fetch optical dimensions, DPI, and IQA metrics for a single 1-indexed page.",
)
async def get_document_page(
    request: Request,
    document_id: uuid.UUID,
    page_number: int,
    db: AsyncSession = Depends(get_db_session),
) -> PageDetailResponse:
    """Fetch optical dimensions and IQA metrics for a single page."""
    page_repo = DocumentPageRepository(db)
    page = await page_repo.get_by_doc_and_number(document_id, page_number)

    if page is None:
        raise EntityNotFoundError(
            entity=f"Page {page_number} for Document", entity_id=str(document_id)
        )

    return PageDetailResponse(
        id=page.id,
        document_id=page.document_id,
        page_number=page.page_number,
        width_pixels=page.width_pixels,
        height_pixels=page.height_pixels,
        dpi=page.dpi,
        blur_score=page.blur_score,
        skew_angle=page.skew_angle,
        quality_flag=page.quality_flag,
        image_url=_build_page_image_url(request, document_id, page.page_number),
        created_at=page.created_at,
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/pages/{page_number}/image — Stream Page Image
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/pages/{page_number}/image",
    summary="Stream decomposed page raster image",
    description="Stream the rendered 300 DPI PNG page raster from derived storage.",
)
async def get_page_image(
    document_id: uuid.UUID,
    page_number: int,
    db: AsyncSession = Depends(get_db_session),
    storage: StorageService = Depends(get_storage_service),
) -> FileResponse:
    """Stream rendered PNG raster for a decomposed page."""
    page_repo = DocumentPageRepository(db)
    page = await page_repo.get_by_doc_and_number(document_id, page_number)

    if page is None:
        raise EntityNotFoundError(
            entity=f"Page {page_number} for Document", entity_id=str(document_id)
        )

    physical_path = storage.resolve_file_path(page.raw_page_image_path)
    if not physical_path.is_file():
        raise FileStorageError(
            message=f"Decomposed image file for page {page_number} is missing from disk.",
            details={"document_id": str(document_id), "page": page_number},
        )

    return FileResponse(
        path=physical_path,
        media_type="image/png",
        filename=f"doc_{document_id}_p{page_number}.png",
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/jobs — List Jobs for Document
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/jobs",
    response_model=List[ProcessingJobResponse],
    summary="List processing jobs for document",
    description="Retrieve all processing jobs dispatched for a document with status, progress, and metadata.",
)
async def list_document_jobs(
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_session),
) -> List[ProcessingJobResponse]:
    """List all processing jobs associated with a document."""
    job_repo = ProcessingJobRepository(db)
    jobs = await job_repo.get_jobs_for_document(document_id)

    return [
        ProcessingJobResponse(
            job_id=j.id,
            document_id=j.document_id,
            job_type=j.job_type,
            status=j.status,
            progress_percent=j.progress_percent,
            error_message=j.error_message,
            execution_metadata=j.execution_metadata,
            started_at=j.started_at,
            completed_at=j.completed_at,
        )
        for j in jobs
    ]


# ---------------------------------------------------------------------------
# POST /api/v1/documents/{document_id}/enhance — Document-Wide Enhancement
# ---------------------------------------------------------------------------


@router.post(
    "/{document_id}/enhance",
    response_model=DocumentEnhancementResponse,
    summary="Enhance all decomposed pages for a document",
    description=(
        "Execute non-destructive OpenCV preprocessing across all decomposed pages: "
        "deskewing, noise reduction, illumination correction, CLAHE contrast enhancement, "
        "and optional stamp/seal color preservation. Enhanced rasters are saved in storage/derived/."
    ),
)
async def enhance_document(
    request: Request,
    document_id: uuid.UUID,
    body: EnhanceDocumentRequest = EnhanceDocumentRequest(),
    service: ProcessingService = Depends(get_processing_service),
) -> DocumentEnhancementResponse:
    """Enhance all pages in a document with the selected profile."""
    config = EnhancementConfig.from_profile(
        profile=body.profile,
        preserve_color=body.preserve_color,
        binarize_enabled=body.binarize,
    )
    return await service.enhance_document(
        document_id=document_id,
        config=config,
        base_url=str(request.base_url),
    )


# ---------------------------------------------------------------------------
# POST /api/v1/documents/{document_id}/pages/{page_number}/enhance — Single Page
# ---------------------------------------------------------------------------


@router.post(
    "/{document_id}/pages/{page_number}/enhance",
    response_model=PageEnhancementResponse,
    summary="Enhance a single decomposed page",
    description=(
        "Apply tailored preprocessing filters to an individual decomposed page, "
        "measure before/after optical metrics, and evaluate quality improvement."
    ),
)
async def enhance_page(
    request: Request,
    document_id: uuid.UUID,
    page_number: int,
    body: EnhancePageRequest = EnhancePageRequest(),
    service: ProcessingService = Depends(get_processing_service),
) -> PageEnhancementResponse:
    """Enhance a specific page with fine-grained configuration."""
    overrides = body.custom_params or {}
    overrides["preserve_color"] = body.preserve_color
    overrides["binarize_enabled"] = body.binarize

    config = EnhancementConfig.from_profile(
        profile=body.profile,
        **overrides,
    )
    return await service.enhance_page(
        document_id=document_id,
        page_number=page_number,
        config=config,
        base_url=str(request.base_url),
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/pages/{page_number}/enhanced-image — Stream
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/pages/{page_number}/enhanced-image",
    summary="Stream enhanced derived page raster",
    description="Stream the preprocessed 300 DPI PNG page raster from derived storage.",
)
async def get_enhanced_page_image(
    document_id: uuid.UUID,
    page_number: int,
    db: AsyncSession = Depends(get_db_session),
    storage: StorageService = Depends(get_storage_service),
) -> FileResponse:
    """Stream enhanced PNG raster from derived storage tier."""
    page_repo = DocumentPageRepository(db)
    page = await page_repo.get_by_doc_and_number(document_id, page_number)

    if page is None:
        raise EntityNotFoundError(
            entity=f"Page {page_number} for Document", entity_id=str(document_id)
        )

    if not page.enhanced_image_path:
        raise EntityNotFoundError(
            entity=f"Enhanced image for page {page_number}", entity_id=str(document_id)
        )

    physical_path = storage.resolve_file_path(page.enhanced_image_path)
    if not physical_path.is_file():
        raise FileStorageError(
            message=f"Enhanced image file for page {page_number} is missing on disk.",
            details={"document_id": str(document_id), "page": page_number},
        )

    return FileResponse(
        path=physical_path,
        media_type="image/png",
        filename=f"doc_{document_id}_p{page_number}_enhanced.png",
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/pages/{page_number}/comparison — Metrics
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/pages/{page_number}/comparison",
    response_model=PageComparisonResponse,
    summary="Compare raw decomposed and enhanced page metrics",
    description="Retrieve side-by-side optical metrics and recommendation between raw and enhanced versions.",
)
async def compare_page_versions(
    request: Request,
    document_id: uuid.UUID,
    page_number: int,
    service: ProcessingService = Depends(get_processing_service),
) -> PageComparisonResponse:
    """Fetch optical metric comparison and recommendation for a page."""
    return await service.compare_page(
        document_id=document_id,
        page_number=page_number,
        base_url=str(request.base_url),
    )


# ---------------------------------------------------------------------------
# POST /api/v1/documents/{document_id}/ocr — Document-Wide Batch OCR
# ---------------------------------------------------------------------------


@router.post(
    "/{document_id}/ocr",
    response_model=DocumentOCRSummaryResponse,
    summary="Extract OCR text across all pages of document",
    description=(
        "Execute optical character recognition across all pages of a document using Tesseract 5.x. "
        "Respects Phase 5 enhancement recommendations, extracts word bounding boxes, average confidence, "
        "and auxiliary Indic transliterations. Persists raw text in ocr_results table."
    ),
)
async def process_document_ocr(
    document_id: uuid.UUID,
    body: OCRDocumentRequest = OCRDocumentRequest(),
    ocr_service: OCRService = Depends(get_ocr_service),
    current_user: User = Depends(get_current_user),
) -> DocumentOCRSummaryResponse:
    """Extract OCR text and bounding boxes across all pages in document."""
    return await ocr_service.process_document_ocr(
        document_id=document_id,
        language=body.language,
        psm=body.psm,
        source_image_mode=body.source_image_mode,
        force_reprocess=body.force_reprocess,
        operator_user_id=current_user.id,
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/ocr — Retrieve Document OCR Results
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/ocr",
    response_model=List[OCRResultResponse],
    summary="Get OCR extraction results for all pages",
    description="Retrieve extracted raw text, word token bounding boxes, confidence, and transliterations for all pages.",
)
async def get_document_ocr_results(
    document_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_session),
    ocr_service: OCRService = Depends(get_ocr_service),
) -> List[OCRResultResponse]:
    """Fetch stored OCR results across all pages of a document."""
    page_repo = DocumentPageRepository(db)
    pages = await page_repo.get_pages_for_document(document_id)

    results: List[OCRResultResponse] = []
    for p in pages:
        try:
            res = await ocr_service.get_page_ocr_result(document_id, p.page_number)
            results.append(res)
        except EntityNotFoundError:
            pass

    return results


# ---------------------------------------------------------------------------
# POST /api/v1/documents/{document_id}/pages/{page_number}/ocr — Page OCR
# ---------------------------------------------------------------------------


@router.post(
    "/{document_id}/pages/{page_number}/ocr",
    response_model=OCRResultResponse,
    summary="Extract OCR text and bounding boxes for single page",
    description=(
        "Run OCR recognition on a specific page raster, extract word-level bounding boxes, "
        "compute confidence metrics, generate auxiliary Indic transliterations, and record audit log."
    ),
)
async def process_page_ocr(
    document_id: uuid.UUID,
    page_number: int,
    body: OCRPageRequest = OCRPageRequest(),
    ocr_service: OCRService = Depends(get_ocr_service),
    current_user: User = Depends(get_current_user),
) -> OCRResultResponse:
    """Extract OCR tokens and text for an individual page."""
    return await ocr_service.process_page_ocr(
        document_id=document_id,
        page_number=page_number,
        request=body,
        operator_user_id=current_user.id,
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/pages/{page_number}/ocr — Page OCR Detail
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/pages/{page_number}/ocr",
    response_model=OCRResultResponse,
    summary="Get stored OCR extraction for single page",
    description="Retrieve stored OCR output, tokens, spatial coordinates, and engine telemetry for a single page.",
)
async def get_page_ocr_result(
    document_id: uuid.UUID,
    page_number: int,
    ocr_service: OCRService = Depends(get_ocr_service),
) -> OCRResultResponse:
    """Fetch stored OCR extraction output for a single page."""
    return await ocr_service.get_page_ocr_result(
        document_id=document_id,
        page_number=page_number,
    )


# ---------------------------------------------------------------------------
# POST /api/v1/documents/{document_id}/extract-fields — Document Field Extraction
# ---------------------------------------------------------------------------


@router.post(
    "/{document_id}/extract-fields",
    response_model=FieldExtractionSummaryResponse,
    summary="Extract structured fields for entire document",
    description="Extract domain land record entities (survey, subdivision, taluk, village, owner, extent, dates) across all pages.",
)
async def extract_document_fields(
    document_id: uuid.UUID,
    body: ExtractFieldsRequest = ExtractFieldsRequest(),
    field_service: FieldExtractionService = Depends(get_field_extraction_service),
    current_user: User = Depends(get_current_user),
) -> FieldExtractionSummaryResponse:
    """Trigger document-wide structured information extraction."""
    return await field_service.extract_document_fields(
        document_id=document_id,
        request=body,
        operator_user_id=current_user.id,
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/fields — Document Structured Fields
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/fields",
    response_model=DocumentFieldsResponse,
    summary="Get all extracted fields for a document",
    description="Retrieve structured key-value extractions, coordinates, confidence scores, and verification flags (Phase 0 Sec 4.1).",
)
async def get_document_fields(
    document_id: uuid.UUID,
    field_key: Optional[str] = Query(None, description="Filter by specific field key"),
    min_confidence: Optional[float] = Query(
        None, description="Filter by minimum confidence threshold"
    ),
    field_service: FieldExtractionService = Depends(get_field_extraction_service),
) -> DocumentFieldsResponse:
    """Fetch structured extracted fields for a document."""
    return await field_service.get_document_fields(
        document_id=document_id,
        field_key=field_key,
        min_confidence=min_confidence,
    )


# ---------------------------------------------------------------------------
# POST /api/v1/documents/{document_id}/pages/{page_number}/extract-fields
# ---------------------------------------------------------------------------


@router.post(
    "/{document_id}/pages/{page_number}/extract-fields",
    response_model=List[ExtractedFieldResponse],
    summary="Extract structured fields for single page",
    description="Extract domain land record entities from a specific page's OCR tokens.",
)
async def extract_page_fields(
    document_id: uuid.UUID,
    page_number: int,
    body: ExtractFieldsRequest = ExtractFieldsRequest(),
    field_service: FieldExtractionService = Depends(get_field_extraction_service),
    current_user: User = Depends(get_current_user),
) -> List[ExtractedFieldResponse]:
    """Trigger page-level structured information extraction."""
    return await field_service.extract_page_fields(
        document_id=document_id,
        page_number=page_number,
        request=body,
        operator_user_id=current_user.id,
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/pages/{page_number}/fields
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/pages/{page_number}/fields",
    response_model=List[ExtractedFieldResponse],
    summary="Get extracted fields for single page",
    description="Retrieve all extracted fields for a specific document page.",
)
async def get_page_fields(
    document_id: uuid.UUID,
    page_number: int,
    field_service: FieldExtractionService = Depends(get_field_extraction_service),
) -> List[ExtractedFieldResponse]:
    """Fetch extracted fields for a single page."""
    return await field_service.get_page_fields(
        document_id=document_id,
        page_number=page_number,
    )


# ---------------------------------------------------------------------------
# POST /api/v1/documents/{document_id}/reviews — Phase 0 Section 4.2
# ---------------------------------------------------------------------------


@router.post(
    "/{document_id}/reviews",
    response_model=DocumentReviewResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit formal human verification decisions and sign-off",
    description="Submit formal human verification decisions, field corrections, and sign-off matching Phase 0 Section 4.2.",
)
async def submit_document_review(
    document_id: uuid.UUID,
    body: DocumentReviewRequest,
    review_service: ReviewService = Depends(get_review_service),
    current_user: User = Depends(get_current_user),
) -> DocumentReviewResponse:
    """Submit formal document review and sign-off."""
    return await review_service.submit_document_review(
        document_id=document_id,
        request=body,
        reviewer_user=current_user,
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/review-status — Review State & Counts
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/review-status",
    response_model=DocumentReviewStatusResponse,
    summary="Get document review status, completion metrics, and field details",
    description="Retrieve full verification state, field review counts, bounding boxes, evidence, and alternative candidates.",
)
async def get_document_review_status(
    document_id: uuid.UUID,
    review_service: ReviewService = Depends(get_review_service),
    current_user: User = Depends(get_current_user),
) -> DocumentReviewStatusResponse:
    """Fetch complete review metrics and field verification state."""
    review_service.verify_reviewer_permission(current_user, action="view_review_status")
    return await review_service.get_document_review_status(document_id=document_id)


# ---------------------------------------------------------------------------
# POST /api/v1/documents/{document_id}/fields/{field_id}/review — Single Field Decision
# ---------------------------------------------------------------------------


@router.post(
    "/{document_id}/fields/{field_id}/review",
    summary="Review an individual extracted field",
    description="Submit a decision for an individual field: APPROVE, CORRECT, REJECT, FLAG_FOR_CLARIFICATION, MARK_AS_UNREADABLE.",
)
async def review_single_field(
    document_id: uuid.UUID,
    field_id: uuid.UUID,
    body: SingleFieldReviewRequest,
    review_service: ReviewService = Depends(get_review_service),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Submit a review decision for a single extracted field."""
    return await review_service.review_single_field(
        document_id=document_id,
        field_id=field_id,
        request=body,
        reviewer_user=current_user,
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/reviews — Review History
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/reviews",
    response_model=List[ReviewHistoryItemResponse],
    summary="Get document review history",
    description="Retrieve chronological history of all formal review records and reviewer attribution for a document.",
)
async def get_document_review_history(
    document_id: uuid.UUID,
    review_service: ReviewService = Depends(get_review_service),
    current_user: User = Depends(get_current_user),
) -> List[ReviewHistoryItemResponse]:
    """Fetch all historical review sign-offs for a document."""
    return await review_service.get_document_review_history(document_id=document_id)


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/versions — Immutable State Snapshots
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/versions",
    response_model=List[DocumentVersionResponse],
    summary="List document immutable version snapshots",
    description="Retrieve all state snapshots created upon review events.",
)
async def list_document_versions(
    document_id: uuid.UUID,
    review_service: ReviewService = Depends(get_review_service),
    current_user: User = Depends(get_current_user),
) -> List[DocumentVersionResponse]:
    """Fetch immutable version snapshots for a document."""
    return await review_service.get_document_versions(document_id=document_id)


@router.get(
    "/{document_id}/versions/{version_number}",
    response_model=DocumentVersionResponse,
    summary="Get specific document version snapshot",
    description="Retrieve a specific immutable state snapshot by integer version number.",
)
async def get_document_version(
    document_id: uuid.UUID,
    version_number: int,
    review_service: ReviewService = Depends(get_review_service),
    current_user: User = Depends(get_current_user),
) -> DocumentVersionResponse:
    """Fetch specific version snapshot."""
    return await review_service.get_document_version(
        document_id=document_id, version_number=version_number
    )


# ---------------------------------------------------------------------------
# GET /api/v1/documents/{document_id}/verified-fields — Authoritative Verified Fields
# ---------------------------------------------------------------------------


@router.get(
    "/{document_id}/verified-fields",
    response_model=VerifiedFieldsListResponse,
    summary="Get authoritative human-verified fields",
    description="Retrieve only genuine human-verified land record entities for downstream modules (Module 2/3).",
)
async def get_verified_fields(
    document_id: uuid.UUID,
    review_service: ReviewService = Depends(get_review_service),
    current_user: User = Depends(get_current_user),
) -> VerifiedFieldsListResponse:
    """Fetch authoritative verified fields for a document."""
    return await review_service.get_verified_fields(document_id=document_id)

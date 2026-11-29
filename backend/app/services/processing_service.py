"""
LandGov AI — Processing Pipeline Orchestration Service.

Coordinates:
- Verification of original physical file SHA-256 integrity before and after decomposition
- Page raster rendering and OpenCV Image Quality Assessment (IQA)
- Persistence of DocumentPage and DocumentFile records in PostgreSQL
- ProcessingJob state tracking (QUEUED -> PROCESSING -> COMPLETED / FAILED)
- Safe cleanup of partial artifacts upon failure (zero orphan files)
- Updating master Document total_pages and processing_status

References:
    - Phase 0: docs/phase-0/system_architecture.md (Section 3: Pipeline Flow)
    - Phase 0: docs/phase-0/requirements_specification.md (FR-005, FR-006, NFR-004)
    - Phase 0: docs/phase-0/security_and_risk_assessment.md (RSK-006: Bit-Preservation)
"""

import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    EntityNotFoundError,
    FileStorageError,
    IntegrityCompromisedError,
)
from app.models.document import DocumentFile
from app.models.job import ProcessingJob
from app.models.page import DocumentPage
from app.processing.decomposer import DocumentDecomposer
from app.repositories.document_repo import (
    DocumentFileRepository,
    DocumentPageRepository,
    DocumentRepository,
    ProcessingJobRepository,
)
from app.services.storage_service import StorageService

logger = logging.getLogger(__name__)


class ProcessingService:
    """Orchestrates page decomposition and quality assessment jobs."""

    def __init__(
        self,
        db: AsyncSession,
        storage_service: Optional[StorageService] = None,
        decomposer: Optional[DocumentDecomposer] = None,
    ) -> None:
        """Initialize processing orchestrator.

        Args:
            db: Database async session.
            storage_service: Physical storage manager.
            decomposer: Page decomposition engine.
        """
        self.db = db
        self.storage = storage_service or StorageService()
        self.decomposer = decomposer or DocumentDecomposer()
        self.doc_repo = DocumentRepository(db)
        self.file_repo = DocumentFileRepository(db)
        self.page_repo = DocumentPageRepository(db)
        self.job_repo = ProcessingJobRepository(db)

    async def decompose_document(
        self,
        document_id: uuid.UUID,
        dpi: int = 300,
    ) -> ProcessingJob:
        """Execute lossless page decomposition and IQA pipeline for a document.

        Guarantees that the original file is checked for SHA-256 integrity before
        and after decomposition, ensuring original archival bytes remain unmutated.

        Args:
            document_id: UUID of document to decompose.
            dpi: Output raster DPI (default 300).

        Returns:
            Completed or failed ProcessingJob entity.

        Raises:
            EntityNotFoundError: If document or original file record is not found.
            IntegrityCompromisedError: If original file hash fails verification.
            FileProcessingError: On parsing or decomposition failure.
        """
        start_time = time.perf_counter()

        # 1. Fetch document and original file artifact
        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        orig_file_record = await self.file_repo.get_original_file(document_id)
        if orig_file_record is None:
            raise EntityNotFoundError(
                entity="Original file artifact for Document", entity_id=str(document_id)
            )

        original_path = self.storage.resolve_file_path(orig_file_record.storage_path)
        if not original_path.is_file():
            raise FileStorageError(
                message="Original document file missing from physical storage.",
                details={"document_id": str(document_id)},
            )

        # 2. Mandatory Security Check: Verify original SHA-256 before processing
        is_intact_before, computed_before, _ = self.storage.verify_file_integrity(
            file_path=original_path,
            expected_sha256=doc.sha256_hash,
        )
        if not is_intact_before:
            raise IntegrityCompromisedError(
                document_id=str(document_id),
                stored_hash=doc.sha256_hash,
                computed_hash=computed_before,
            )

        # 3. Create ProcessingJob tracking record
        job = ProcessingJob(
            document_id=document_id,
            job_type="PAGE_DECOMPOSITION",
            status="PROCESSING",
            progress_percent=10,
            started_at=datetime.now(timezone.utc),
        )
        await self.job_repo.create(job)
        await self.db.flush()

        created_page_files: List[DocumentFile] = []

        try:
            # 4. Decompose pages using PyMuPDF / Pillow and run IQA
            pages_data = self.decomposer.decompose(
                file_path=original_path,
                mime_type=doc.mime_type,
                dpi=dpi,
            )
            total_pages = len(pages_data)

            # 5. Save decomposed page rasters and persist records
            quality_counts: Dict[str, int] = {}

            for idx, p_data in enumerate(pages_data):
                # Save page image to storage/decomposed/
                final_path, storage_key, page_hash, page_size = (
                    self.storage.save_decomposed_page(
                        document_id=document_id,
                        page_number=p_data.page_number,
                        png_bytes=p_data.png_bytes,
                    )
                )

                # Persist DocumentPage row
                doc_page = DocumentPage(
                    document_id=document_id,
                    page_number=p_data.page_number,
                    width_pixels=p_data.width_pixels,
                    height_pixels=p_data.height_pixels,
                    dpi=p_data.dpi,
                    blur_score=p_data.iqa.blur_score,
                    skew_angle=p_data.iqa.skew_angle,
                    quality_flag=p_data.iqa.quality_flag,
                    raw_page_image_path=storage_key,
                )
                await self.page_repo.create(doc_page)

                # Persist DocumentFile row under DECOMPOSED_PAGE category
                page_file = DocumentFile(
                    document_id=document_id,
                    file_category="DECOMPOSED_PAGE",
                    storage_path=storage_key,
                    sha256_hash=page_hash,
                    file_size_bytes=page_size,
                    is_read_only=True,
                )
                await self.file_repo.create(page_file)
                created_page_files.append(page_file)

                # Track quality distribution
                q_flag = p_data.iqa.quality_flag
                quality_counts[q_flag] = quality_counts.get(q_flag, 0) + 1

                # Update job progress (scaled between 10% and 90%)
                progress = int(10 + 80 * ((idx + 1) / total_pages))
                job.progress_percent = progress
                await self.db.flush()

            # 6. Mandatory Security Check: Verify original SHA-256 after processing
            is_intact_after, computed_after, _ = self.storage.verify_file_integrity(
                file_path=original_path,
                expected_sha256=doc.sha256_hash,
            )
            if not is_intact_after or computed_before != computed_after:
                raise IntegrityCompromisedError(
                    document_id=str(document_id),
                    stored_hash=doc.sha256_hash,
                    computed_hash=computed_after,
                )

            # 7. Update Document status and page count
            doc.total_pages = total_pages
            doc.processing_status = "DECOMPOSED"

            # 8. Mark job completed
            duration_ms = int((time.perf_counter() - start_time) * 1000)
            job.status = "COMPLETED"
            job.progress_percent = 100
            job.completed_at = datetime.now(timezone.utc)
            job.execution_metadata = {
                "page_count": total_pages,
                "dpi": dpi,
                "duration_ms": duration_ms,
                "quality_distribution": quality_counts,
                "original_sha256_verified": True,
            }

            await self.db.flush()
            return job

        except Exception as exc:
            # Atomic cleanup on partial failure: clean up decomposed image files
            self.storage.cleanup_decomposed_pages(document_id)

            logger.exception("Page decomposition failed for document %s", document_id)
            job.status = "FAILED"
            job.error_message = str(exc)
            job.completed_at = datetime.now(timezone.utc)
            doc.processing_status = "FAILED"

            try:
                await self.db.flush()
            except Exception:
                pass

            raise

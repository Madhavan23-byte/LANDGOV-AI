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

import hashlib
import logging
import time
import uuid
from datetime import datetime, timezone
from typing import Dict, List, Optional

import cv2
import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    EntityNotFoundError,
    FileProcessingError,
    FileStorageError,
    IntegrityCompromisedError,
)
from app.models.document import DocumentFile
from app.models.job import ProcessingJob
from app.models.page import DocumentPage
from app.processing.decomposer import DocumentDecomposer
from app.processing.enhancer import EnhancementConfig, ImageEnhancer, ImageMetrics
from app.repositories.document_repo import (
    DocumentFileRepository,
    DocumentPageRepository,
    DocumentRepository,
    ProcessingJobRepository,
)
from app.schemas.processing import (
    DocumentEnhancementResponse,
    ImageMetricsResponse,
    PageComparisonResponse,
    PageEnhancementResponse,
)
from app.services.storage_service import StorageService

logger = logging.getLogger(__name__)


class ProcessingService:
    """Orchestrates page decomposition, quality assessment, and image enhancement jobs."""

    def __init__(
        self,
        db: AsyncSession,
        storage_service: Optional[StorageService] = None,
        decomposer: Optional[DocumentDecomposer] = None,
        enhancer: Optional[ImageEnhancer] = None,
    ) -> None:
        """Initialize processing orchestrator.

        Args:
            db: Database async session.
            storage_service: Physical storage manager.
            decomposer: Page decomposition engine.
            enhancer: Image enhancement and preprocessing engine.
        """
        self.db = db
        self.storage = storage_service or StorageService()
        self.decomposer = decomposer or DocumentDecomposer()
        self.enhancer = enhancer or ImageEnhancer()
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

    def _metrics_to_schema(self, m: ImageMetrics) -> ImageMetricsResponse:
        """Convert internal ImageMetrics to API response schema."""
        return ImageMetricsResponse(
            blur_score=m.blur_score,
            contrast=m.contrast,
            brightness=m.brightness,
            skew_angle=m.skew_angle,
            noise_metric=m.noise_metric,
            width=m.width,
            height=m.height,
            dpi=m.dpi,
        )

    async def enhance_page(
        self,
        document_id: uuid.UUID,
        page_number: int,
        config: Optional[EnhancementConfig] = None,
        base_url: str = "",
    ) -> PageEnhancementResponse:
        """Enhance a single decomposed page raster and record derived artifact.

        Preservation Mandate:
        - Neither original upload in storage/originals/ nor decomposed page in storage/decomposed/
          is modified. Both checksums are verified before and after enhancement.
        - Enhanced raster is saved exclusively under storage/derived/.
        """
        cfg = config or EnhancementConfig.from_profile("STANDARD")

        # 1. Fetch document and page
        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        page = await self.page_repo.get_by_doc_and_number(document_id, page_number)
        if page is None:
            raise EntityNotFoundError(
                entity=f"Page {page_number} for Document", entity_id=str(document_id)
            )

        # 2. Resolve raw decomposed image path and verify it exists
        raw_path = self.storage.resolve_file_path(page.raw_page_image_path)
        if not raw_path.is_file():
            raise FileStorageError(
                message=f"Raw decomposed image for page {page_number} is missing on disk.",
                details={"document_id": str(document_id), "page": page_number},
            )

        # 3. Pre-enhancement immutability check: verify original file integrity
        ext = doc.mime_type.split("/")[-1] if "pdf" not in doc.mime_type else "pdf"
        original_path = self.storage.resolve_file_path(f"originals/{doc.id}.{ext}")
        if not original_path.is_file():
            matching = list(self.storage.originals_dir.glob(f"{doc.id}.*"))
            if matching:
                original_path = matching[0]

        is_intact_pre, pre_hash, _ = self.storage.verify_file_integrity(
            file_path=original_path,
            expected_sha256=doc.sha256_hash,
        )
        if not is_intact_pre:
            raise IntegrityCompromisedError(
                document_id=str(document_id),
                stored_hash=doc.sha256_hash,
                computed_hash=pre_hash,
            )

        # Record raw decomposed page checksum before processing
        raw_bytes_before = raw_path.read_bytes()
        raw_hash_before = hashlib.sha256(raw_bytes_before).hexdigest()

        # 4. Load raw image into OpenCV matrix
        raw_img_np = cv2.imdecode(
            np.frombuffer(raw_bytes_before, np.uint8), cv2.IMREAD_COLOR
        )
        if raw_img_np is None:
            raise FileProcessingError(
                message=f"Failed to decode page {page_number} image buffer.",
                details={"page": page_number},
            )

        # 5. Execute image enhancement pipeline
        cfg.dpi = page.dpi
        result = self.enhancer.enhance(raw_img_np, config=cfg)

        # 6. Save derived enhanced raster into storage/derived/
        final_path, storage_key, enhanced_hash, enhanced_size = (
            self.storage.save_derived_enhanced_page(
                document_id=document_id,
                page_number=page_number,
                png_bytes=result.png_bytes,
            )
        )

        # 7. Post-enhancement immutability check: verify original and raw decomposed files are untouched
        is_intact_post, post_hash, _ = self.storage.verify_file_integrity(
            file_path=original_path,
            expected_sha256=doc.sha256_hash,
        )
        raw_bytes_after = raw_path.read_bytes()
        raw_hash_after = hashlib.sha256(raw_bytes_after).hexdigest()

        if not is_intact_post or raw_hash_before != raw_hash_after:
            self.storage.cleanup_file(final_path)
            raise IntegrityCompromisedError(
                document_id=str(document_id),
                stored_hash=doc.sha256_hash,
                computed_hash=post_hash,
            )

        # 8. Update page record and create DocumentFile record
        page.enhanced_image_path = storage_key

        # Persist DocumentFile row under DERIVED_ENHANCED category
        enhanced_file = DocumentFile(
            document_id=document_id,
            file_category="DERIVED_ENHANCED",
            storage_path=storage_key,
            sha256_hash=enhanced_hash,
            file_size_bytes=enhanced_size,
            is_read_only=True,
        )
        await self.file_repo.create(enhanced_file)
        await self.db.flush()

        clean_base = base_url.rstrip("/")
        raw_url = (
            f"{clean_base}/api/v1/documents/{document_id}/pages/{page_number}/image"
        )
        enhanced_url = f"{clean_base}/api/v1/documents/{document_id}/pages/{page_number}/enhanced-image"

        return PageEnhancementResponse(
            page_id=page.id,
            document_id=document_id,
            page_number=page_number,
            profile=result.profile,
            operations_applied=result.operations_applied,
            skew_angle_corrected=result.skew_angle_corrected,
            enhanced_image_url=enhanced_url,
            raw_image_url=raw_url,
            before_metrics=self._metrics_to_schema(result.before_metrics),
            after_metrics=self._metrics_to_schema(result.after_metrics),
            is_improved=result.is_improved,
            recommendation=result.recommendation,
            created_at=datetime.now(timezone.utc),
        )

    async def enhance_document(
        self,
        document_id: uuid.UUID,
        config: Optional[EnhancementConfig] = None,
        base_url: str = "",
    ) -> DocumentEnhancementResponse:
        """Enhance all decomposed pages for a document and track job state."""
        cfg = config or EnhancementConfig.from_profile("STANDARD")
        start_time = time.perf_counter()

        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        pages = await self.page_repo.get_pages_for_document(document_id)
        if not pages:
            raise FileProcessingError(
                message=f"Document {document_id} has no decomposed pages to enhance.",
                details={"document_id": str(document_id)},
            )

        job = ProcessingJob(
            document_id=document_id,
            job_type="IMAGE_ENHANCEMENT",
            status="PROCESSING",
            progress_percent=5,
            started_at=datetime.now(timezone.utc),
        )
        await self.job_repo.create(job)
        await self.db.flush()

        page_responses: List[PageEnhancementResponse] = []

        try:
            total_pages = len(pages)
            for idx, p in enumerate(pages):
                res = await self.enhance_page(
                    document_id=document_id,
                    page_number=p.page_number,
                    config=cfg,
                    base_url=base_url,
                )
                page_responses.append(res)

                progress = int(10 + 80 * ((idx + 1) / total_pages))
                job.progress_percent = progress
                await self.db.flush()

            duration_ms = int((time.perf_counter() - start_time) * 1000)
            doc.processing_status = "PREPROCESSED"
            job.status = "COMPLETED"
            job.progress_percent = 100
            job.completed_at = datetime.now(timezone.utc)
            job.execution_metadata = {
                "profile": cfg.profile,
                "total_pages": total_pages,
                "duration_ms": duration_ms,
            }
            await self.db.flush()

            return DocumentEnhancementResponse(
                document_id=document_id,
                job_id=job.id,
                profile=cfg.profile,
                total_pages_enhanced=total_pages,
                pages=page_responses,
            )

        except Exception as exc:
            self.storage.cleanup_derived_pages(document_id)
            logger.exception("Document enhancement failed for %s", document_id)
            job.status = "FAILED"
            job.error_message = str(exc)
            job.completed_at = datetime.now(timezone.utc)
            try:
                await self.db.flush()
            except Exception:
                pass
            raise

    async def compare_page(
        self,
        document_id: uuid.UUID,
        page_number: int,
        base_url: str = "",
    ) -> PageComparisonResponse:
        """Compare raw decomposed raster with enhanced raster metrics."""
        page = await self.page_repo.get_by_doc_and_number(document_id, page_number)
        if page is None:
            raise EntityNotFoundError(
                entity=f"Page {page_number} for Document", entity_id=str(document_id)
            )

        raw_path = self.storage.resolve_file_path(page.raw_page_image_path)
        if not raw_path.is_file():
            raise FileStorageError(
                message=f"Raw page {page_number} image missing from disk.",
                details={"document_id": str(document_id), "page": page_number},
            )

        raw_img = cv2.imread(str(raw_path))
        raw_metrics = self.enhancer.compute_metrics(raw_img, dpi=page.dpi)

        clean_base = base_url.rstrip("/")
        raw_url = (
            f"{clean_base}/api/v1/documents/{document_id}/pages/{page_number}/image"
        )

        enhanced_metrics: Optional[ImageMetricsResponse] = None
        enhanced_url: Optional[str] = None
        has_enhanced = False
        is_improved: Optional[bool] = None
        recommendation = "KEEP_ORIGINAL"

        if page.enhanced_image_path:
            enhanced_path = self.storage.resolve_file_path(page.enhanced_image_path)
            if enhanced_path.is_file():
                has_enhanced = True
                enhanced_img = cv2.imread(str(enhanced_path))
                enh_m = self.enhancer.compute_metrics(enhanced_img, dpi=page.dpi)
                enhanced_metrics = self._metrics_to_schema(enh_m)
                enhanced_url = f"{clean_base}/api/v1/documents/{document_id}/pages/{page_number}/enhanced-image"
                improved, rec = self.enhancer.evaluate_improvement(
                    raw_metrics, enh_m, operations=["compare"]
                )
                is_improved = improved
                recommendation = rec

        return PageComparisonResponse(
            page_id=page.id,
            document_id=document_id,
            page_number=page_number,
            raw_image_url=raw_url,
            enhanced_image_url=enhanced_url,
            raw_metrics=self._metrics_to_schema(raw_metrics),
            enhanced_metrics=enhanced_metrics,
            has_enhanced_version=has_enhanced,
            is_improved=is_improved,
            recommendation=recommendation,
        )

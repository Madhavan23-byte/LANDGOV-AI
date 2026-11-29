"""
LandGov AI — Optical Character Recognition (OCR) Service.

Coordinates:
- Resolution of source image raster (respecting Phase 5 quality recommendations)
- Non-destructive processing and dual evidentiary immutability checks
- Invoking the selected OCREngine adapter (Tesseract 5.x or Simulated)
- Token-level bounding box and confidence extraction
- Repeat-request idempotency and cache handling
- Persisting raw OCR output in `ocr_results` (strictly isolated from verified fields)
- Background job tracking via `ProcessingJob` (OCR_EXTRACTION: QUEUED -> PROCESSING -> COMPLETED)
- Audit logging for evidentiary chain of custody

References:
    - Phase 0: docs/phase-0/system_architecture.md (Section 3: Pipeline Flow)
    - Phase 0: docs/phase-0/requirements_specification.md (FR-008: Multi-Lingual OCR)
"""

import hashlib
import logging
from pathlib import Path
import time
from typing import List, Optional, Tuple
import uuid
from datetime import datetime, timezone

import cv2
import numpy as np
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.exceptions import (
    EntityNotFoundError,
    FileProcessingError,
    FileStorageError,
    IntegrityCompromisedError,
)
from app.models.document import Document
from app.models.job import ProcessingJob
from app.models.ocr import OCRResult
from app.models.page import DocumentPage
from app.ocr.engine import (
    BaseOCREngine,
    OCRPageResult,
    SimulatedOCREngine,
    TesseractEngine,
)
from app.ocr.transliteration import IndicTransliterationService
from app.repositories.audit_repo import AuditLogRepository
from app.repositories.document_repo import (
    DocumentFileRepository,
    DocumentPageRepository,
    DocumentRepository,
    ProcessingJobRepository,
)
from app.repositories.field_repo import OCRResultRepository
from app.schemas.ocr import (
    DocumentOCRSummaryResponse,
    OCREngineStatusResponse,
    OCRPageRequest,
    OCRResultResponse,
    OCRTokenResponse,
)
from app.services.storage_service import StorageService

logger = logging.getLogger(__name__)


class OCRService:
    """Orchestrates page-level and document-wide OCR recognition."""

    def __init__(
        self,
        db: AsyncSession,
        storage_service: Optional[StorageService] = None,
        ocr_engine: Optional[BaseOCREngine] = None,
    ) -> None:
        """Initialize OCR orchestrator.

        Args:
            db: Async database session.
            storage_service: Physical storage manager.
            ocr_engine: Optional custom OCR engine adapter. Defaults to Tesseract if available,
                        or SimulatedOCREngine as graceful fallback.
        """
        self.db = db
        self.storage = storage_service or StorageService()

        # Engine selection: prefer Tesseract if installed, otherwise use simulated adapter
        if ocr_engine is not None:
            self.engine = ocr_engine
        else:
            tess = TesseractEngine()
            if tess.is_available():
                self.engine = tess
            else:
                logger.info(
                    "Tesseract binary not detected in PATH. Using SimulatedOCREngine for test/CI reliability."
                )
                self.engine = SimulatedOCREngine()

        self.doc_repo = DocumentRepository(db)
        self.page_repo = DocumentPageRepository(db)
        self.ocr_repo = OCRResultRepository(db)
        self.job_repo = ProcessingJobRepository(db)
        self.file_repo = DocumentFileRepository(db)
        self.audit_repo = AuditLogRepository(db)

    def get_engine_status(self) -> OCREngineStatusResponse:
        """Retrieve host environment OCR engine status and available language packs."""
        settings = get_settings()
        return OCREngineStatusResponse(
            engine_name=self.engine.name,
            is_available=self.engine.is_available(),
            version=self.engine.version,
            available_languages=self.engine.get_available_languages(),
            confidence_threshold=settings.OCR_CONFIDENCE_THRESHOLD,
        )

    def _resolve_source_raster(
        self,
        page: DocumentPage,
        mode: str = "AUTO",
    ) -> Tuple[Path, str]:
        """Resolve physical image path based on Phase 5 recommendations and request mode.

        Args:
            page: DocumentPage entity.
            mode: 'AUTO', 'ENHANCED', or 'RAW'.

        Returns:
            Tuple of (physical_path: Path, source_tier: str).
        """
        norm_mode = mode.upper()

        if norm_mode == "ENHANCED":
            if not page.enhanced_image_path:
                raise FileProcessingError(
                    message=f"Page {page.page_number} has no enhanced image artifact.",
                    details={
                        "page": page.page_number,
                        "document_id": str(page.document_id),
                    },
                )
            p = self.storage.resolve_file_path(page.enhanced_image_path)
            if not p.is_file():
                raise FileStorageError(
                    message=f"Enhanced image for page {page.page_number} is missing on disk.",
                    details={"storage_key": page.enhanced_image_path},
                )
            return p, "ENHANCED"

        elif norm_mode == "RAW":
            p = self.storage.resolve_file_path(page.raw_page_image_path)
            if not p.is_file():
                raise FileStorageError(
                    message=f"Raw decomposed image for page {page.page_number} is missing on disk.",
                    details={"storage_key": page.raw_page_image_path},
                )
            return p, "RAW_DECOMPOSED"

        else:  # AUTO (default)
            # Respect Phase 5 quality recommendations: if enhanced version exists, use it
            if page.enhanced_image_path:
                try:
                    p = self.storage.resolve_file_path(page.enhanced_image_path)
                    if p.is_file():
                        return p, "ENHANCED"
                except Exception:
                    pass

            # Fall back to raw decomposed master
            p = self.storage.resolve_file_path(page.raw_page_image_path)
            if not p.is_file():
                raise FileStorageError(
                    message=f"Decomposed image for page {page.page_number} is missing on disk.",
                    details={"storage_key": page.raw_page_image_path},
                )
            return p, "RAW_DECOMPOSED"

    async def process_page_ocr(
        self,
        document_id: uuid.UUID,
        page_number: int,
        request: Optional[OCRPageRequest] = None,
        operator_user_id: Optional[uuid.UUID] = None,
    ) -> OCRResultResponse:
        """Execute OCR extraction on a single page, enforcing preservation and idempotency.

        Args:
            document_id: Parent document UUID.
            page_number: 1-indexed page number.
            request: Optional request parameters.
            operator_user_id: Optional operator user UUID for audit tracking.

        Returns:
            OCRResultResponse with extracted text, bounding boxes, and transliteration.
        """
        req = request or OCRPageRequest()

        # 1. Fetch document and page
        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        page = await self.page_repo.get_by_doc_and_number(document_id, page_number)
        if page is None:
            raise EntityNotFoundError(
                entity=f"Page {page_number} for Document", entity_id=str(document_id)
            )

        # 2. Repeat-request idempotency check
        existing_result = await self.ocr_repo.get_by_page(page.id)
        if existing_result and not req.force_reprocess:
            return self._build_result_response(
                doc=doc,
                page=page,
                ocr_res=existing_result,
                source_image_used="CACHED",
            )

        # If force_reprocess is True, delete existing result to avoid duplicates
        if existing_result and req.force_reprocess:
            await self.ocr_repo.delete_by_page(page.id)

        # 3. Resolve source raster (AUTO respects Phase 5 enhancement recommendation)
        source_path, source_tier = self._resolve_source_raster(
            page=page,
            mode=req.source_image_mode,
        )

        # 4. Pre-processing cryptographic check: verify original file and raw page remain untouched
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

        raw_path = self.storage.resolve_file_path(page.raw_page_image_path)
        raw_hash_pre = hashlib.sha256(raw_path.read_bytes()).hexdigest()

        # 5. Read image into memory and decode
        img_bytes = source_path.read_bytes()
        img_np = cv2.imdecode(np.frombuffer(img_bytes, np.uint8), cv2.IMREAD_COLOR)
        if img_np is None:
            raise FileProcessingError(
                message=f"Failed to decode image raster for page {page_number}.",
                details={"page": page_number, "source_path": str(source_path.name)},
            )

        # 6. Execute OCR recognition via configured engine
        settings = get_settings()
        timeout = settings.OCR_TIMEOUT_SECONDS
        ocr_output: OCRPageResult = self.engine.extract_page_text(
            image_np=img_np,
            lang=req.language,
            psm=req.psm,
            timeout_seconds=timeout,
        )
        ocr_output.source_image_type = source_tier

        # 7. Post-processing cryptographic check: verify original and decomposed files remained unmodified
        if matching:
            is_intact_post, post_hash, _ = self.storage.verify_file_integrity(
                file_path=original_path,
                expected_sha256=doc.sha256_hash,
            )
            raw_hash_post = hashlib.sha256(raw_path.read_bytes()).hexdigest()
            if not is_intact_post or raw_hash_pre != raw_hash_post:
                raise IntegrityCompromisedError(
                    document_id=str(document_id),
                    stored_hash=doc.sha256_hash,
                    computed_hash=post_hash,
                )

        # 8. Persist raw OCR output in ocr_results table (isolated from verified data)
        token_dicts = [t.to_dict() for t in ocr_output.tokens]
        ocr_record = OCRResult(
            page_id=page.id,
            ocr_engine=ocr_output.engine_name,
            ocr_engine_version=ocr_output.engine_version,
            extracted_raw_text=ocr_output.raw_text,
            token_bounding_boxes=token_dicts,
            average_confidence=ocr_output.average_confidence,
        )
        await self.ocr_repo.create(ocr_record)

        # 9. Audit log entry
        await self.audit_repo.log_event(
            action="OCR_PROCESSED",
            target_entity="documents",
            target_entity_id=document_id,
            actor_user_id=operator_user_id,
            payload_after={
                "page_number": page_number,
                "engine": ocr_output.engine_name,
                "language": req.language,
                "confidence": ocr_output.average_confidence,
                "source_image_used": source_tier,
                "token_count": len(ocr_output.tokens),
            },
        )

        return self._build_result_response(
            doc=doc,
            page=page,
            ocr_res=ocr_record,
            source_image_used=source_tier,
            transliterated_text=ocr_output.transliterated_text,
            is_empty_or_unreadable=ocr_output.is_empty_or_unreadable,
        )

    async def process_document_ocr(
        self,
        document_id: uuid.UUID,
        language: str = "eng",
        psm: int = 3,
        source_image_mode: str = "AUTO",
        force_reprocess: bool = False,
        operator_user_id: Optional[uuid.UUID] = None,
    ) -> DocumentOCRSummaryResponse:
        """Process OCR across all decomposed pages of a document and track job state."""
        start_time = time.perf_counter()

        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        pages = await self.page_repo.get_pages_for_document(document_id)
        if not pages:
            raise FileProcessingError(
                message=f"Document {document_id} has no decomposed pages to perform OCR on.",
                details={"document_id": str(document_id)},
            )

        job = ProcessingJob(
            document_id=document_id,
            job_type="OCR_EXTRACTION",
            status="PROCESSING",
            progress_percent=5,
            started_at=datetime.now(timezone.utc),
        )
        await self.job_repo.create(job)
        await self.db.flush()

        page_results: List[OCRResultResponse] = []
        conf_sum = 0.0

        try:
            total_pages = len(pages)
            for idx, p in enumerate(pages):
                req = OCRPageRequest(
                    language=language,
                    psm=psm,
                    source_image_mode=source_image_mode,
                    force_reprocess=force_reprocess,
                )
                res = await self.process_page_ocr(
                    document_id=document_id,
                    page_number=p.page_number,
                    request=req,
                    operator_user_id=operator_user_id,
                )
                page_results.append(res)
                conf_sum += res.average_confidence

                progress = int(10 + 80 * ((idx + 1) / total_pages))
                job.progress_percent = progress
                await self.db.flush()

            duration_ms = int((time.perf_counter() - start_time) * 1000)
            overall_avg_conf = (conf_sum / total_pages) if total_pages > 0 else 0.0

            doc.processing_status = "OCR_COMPLETED"
            job.status = "COMPLETED"
            job.progress_percent = 100
            job.completed_at = datetime.now(timezone.utc)
            job.execution_metadata = {
                "engine": self.engine.name,
                "language": language,
                "total_pages": total_pages,
                "average_confidence": round(overall_avg_conf, 2),
                "duration_ms": duration_ms,
            }
            await self.db.flush()

            return DocumentOCRSummaryResponse(
                document_id=document_id,
                job_id=job.id,
                total_pages_processed=total_pages,
                average_confidence=round(overall_avg_conf, 2),
                language=language,
                pages=page_results,
            )

        except Exception as exc:
            logger.exception("Document OCR failed for %s", document_id)
            job.status = "FAILED"
            job.error_message = str(exc)
            job.completed_at = datetime.now(timezone.utc)
            try:
                await self.db.flush()
            except Exception:
                pass
            raise

    async def get_page_ocr_result(
        self,
        document_id: uuid.UUID,
        page_number: int,
    ) -> OCRResultResponse:
        """Fetch existing stored OCR result for a page."""
        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        page = await self.page_repo.get_by_doc_and_number(document_id, page_number)
        if page is None:
            raise EntityNotFoundError(
                entity=f"Page {page_number} for Document", entity_id=str(document_id)
            )

        ocr_record = await self.ocr_repo.get_by_page(page.id)
        if ocr_record is None:
            raise EntityNotFoundError(
                entity=f"OCR result for Page {page_number}", entity_id=str(document_id)
            )

        return self._build_result_response(
            doc=doc,
            page=page,
            ocr_res=ocr_record,
            source_image_used="STORED",
        )

    def _build_result_response(
        self,
        doc: Document,
        page: DocumentPage,
        ocr_res: OCRResult,
        source_image_used: str,
        transliterated_text: Optional[str] = None,
        is_empty_or_unreadable: Optional[bool] = None,
    ) -> OCRResultResponse:
        """Construct validated Pydantic OCRResultResponse from ORM model."""
        raw_boxes = ocr_res.token_bounding_boxes or []
        tokens = [
            OCRTokenResponse(
                token=t.get("token", ""),
                bbox=t.get("bbox", [0, 0, 0, 0]),
                confidence=float(t.get("confidence", 0.0)),
                line_num=int(t.get("line_num", 1)),
                block_num=int(t.get("block_num", 1)),
                par_num=int(t.get("par_num", 1)),
                word_num=int(t.get("word_num", 1)),
            )
            for t in raw_boxes
            if isinstance(t, dict)
        ]

        if is_empty_or_unreadable is None:
            is_empty = len(tokens) == 0 or ocr_res.average_confidence < 30.0
        else:
            is_empty = is_empty_or_unreadable

        # Auto-compute transliteration if not supplied
        if transliterated_text is None:
            transliterated_text = IndicTransliterationService().transliterate(
                ocr_res.extracted_raw_text
            )

        return OCRResultResponse(
            id=ocr_res.id,
            page_id=page.id,
            document_id=doc.id,
            page_number=page.page_number,
            ocr_engine=ocr_res.ocr_engine,
            ocr_engine_version=ocr_res.ocr_engine_version,
            language="eng",
            extracted_raw_text=ocr_res.extracted_raw_text,
            transliterated_text=transliterated_text,
            average_confidence=ocr_res.average_confidence,
            token_count=len(tokens),
            token_bounding_boxes=tokens,
            is_empty_or_unreadable=is_empty,
            source_image_used=source_image_used,
            is_verified=False,  # Raw OCR is never treated as verified data
            processed_at=ocr_res.processed_at,
        )

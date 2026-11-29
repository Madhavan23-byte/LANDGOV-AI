"""
LandGov AI — Structured Information Extraction Service.

Orchestrates:
- Page-level and document-wide structured information extraction
- Idempotency controls (force_reprocess)
- Background ProcessingJob tracking and state transitions
- Audit logging for evidentiary chain of custody
- Persistence of ExtractedField records strictly isolated from verified records
"""

from datetime import datetime, timezone
import logging
import time
from typing import Dict, List, Optional
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import EntityNotFoundError, ProcessingError
from app.extraction.base import ExtractionContext
from app.extraction.pipeline import InformationExtractionPipeline
from app.models.field import ExtractedField
from app.models.job import ProcessingJob
from app.repositories.audit_repo import AuditLogRepository
from app.repositories.document_repo import (
    DocumentPageRepository,
    DocumentRepository,
    ProcessingJobRepository,
)
from app.repositories.field_repo import (
    ExtractedFieldRepository,
    OCRResultRepository,
    VerifiedFieldRepository,
)
from app.schemas.field import (
    DocumentFieldsResponse,
    ExtractedFieldResponse,
    ExtractFieldsRequest,
    FieldExtractionSummaryResponse,
)

logger = logging.getLogger(__name__)


class FieldExtractionService:
    """Service orchestrating domain entity extraction from OCR outputs."""

    def __init__(
        self,
        db: AsyncSession,
        pipeline: Optional[InformationExtractionPipeline] = None,
    ) -> None:
        """Initialize extraction service with async DB session and extraction pipeline."""
        self.db = db
        self.pipeline = pipeline or InformationExtractionPipeline()

        self.doc_repo = DocumentRepository(db)
        self.page_repo = DocumentPageRepository(db)
        self.ocr_repo = OCRResultRepository(db)
        self.field_repo = ExtractedFieldRepository(db)
        self.verified_repo = VerifiedFieldRepository(db)
        self.job_repo = ProcessingJobRepository(db)
        self.audit_repo = AuditLogRepository(db)

    def _build_field_response(
        self,
        field_record: ExtractedField,
        page_number: int,
        verified_map: Optional[Dict[uuid.UUID, str]] = None,
    ) -> ExtractedFieldResponse:
        """Construct Pydantic response schema from ORM ExtractedField entity."""
        bbox_dict = field_record.bounding_box or {}
        bbox_coords = bbox_dict.get("bbox", [0, 0, 0, 0])
        evidence = bbox_dict.get("evidence_text")
        method = bbox_dict.get("extraction_method", "RULE_BASED_PATTERN")
        normalized_val = bbox_dict.get("normalized_value", field_record.raw_field_value)
        alternatives = bbox_dict.get("alternative_candidates", [])

        # Check if field has been confirmed or corrected by human reviewer (Phase 8)
        if verified_map and field_record.id in verified_map:
            is_verified = True
            verified_val = verified_map[field_record.id]
        else:
            is_verified = False
            verified_val = None

        return ExtractedFieldResponse(
            id=field_record.id,
            document_id=field_record.document_id,
            page_id=field_record.page_id,
            page_number=page_number,
            field_key=field_record.field_key,
            raw_value=field_record.raw_field_value,
            normalized_value=normalized_val,
            confidence_score=field_record.confidence_score,
            bounding_box=bbox_coords,
            evidence_text=evidence,
            extraction_method=method,
            extractor_version=field_record.extractor_version,
            alternative_candidates=alternatives,
            is_verified=is_verified,
            verified_value=verified_val,
            extracted_at=field_record.extracted_at,
        )

    async def extract_page_fields(
        self,
        document_id: uuid.UUID,
        page_number: int,
        request: Optional[ExtractFieldsRequest] = None,
        operator_user_id: Optional[uuid.UUID] = None,
    ) -> List[ExtractedFieldResponse]:
        """Extract domain land record entities from a single document page."""
        req = request or ExtractFieldsRequest()

        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        page = await self.page_repo.get_by_doc_and_number(document_id, page_number)
        if page is None:
            raise EntityNotFoundError(
                entity="DocumentPage",
                entity_id=f"doc={document_id},page={page_number}",
            )

        # Retrieve OCR results for this page
        ocr_result = await self.ocr_repo.get_by_page(page.id)
        if ocr_result is None:
            raise ProcessingError(
                message=f"Page {page_number} of document {document_id} has no OCR result. Please run OCR before field extraction.",
                details={
                    "document_id": str(document_id),
                    "page_number": page_number,
                },
            )

        # Idempotency check: if force_reprocess is False and extractions already exist, return them
        existing_fields = await self.field_repo.get_by_page(page.id)
        if existing_fields and not req.force_reprocess:
            logger.info(
                "Returning %d existing extracted fields for document %s page %d (idempotent)",
                len(existing_fields),
                document_id,
                page_number,
            )
            return [self._build_field_response(f, page_number) for f in existing_fields]

        # Clean existing fields if re-processing
        if existing_fields and req.force_reprocess:
            await self.field_repo.delete_by_page(page.id)

        # Construct extraction context
        tokens_json = ocr_result.token_bounding_boxes or []
        language_val = (
            req.language_hint or getattr(ocr_result, "language", None) or "eng"
        )
        translit_val = getattr(ocr_result, "transliterated_text", None)
        context = ExtractionContext.from_ocr_result(
            document_id=document_id,
            page_id=page.id,
            page_number=page.page_number,
            raw_text=ocr_result.extracted_raw_text or "",
            token_bounding_boxes=tokens_json,
            language=language_val,
            transliterated_text=translit_val,
        )

        # Execute extraction pipeline
        extracted_entities = self.pipeline.extract(
            context=context, min_confidence=req.min_confidence
        )

        # Persist extracted fields
        persisted_fields: List[ExtractedField] = []
        for ent in extracted_entities:
            field_model = ExtractedField(
                document_id=document_id,
                page_id=page.id,
                field_key=ent.field_key,
                raw_field_value=ent.raw_value,
                confidence_score=ent.confidence_score,
                bounding_box={
                    "bbox": ent.bounding_box,
                    "evidence_text": ent.evidence_text,
                    "extraction_method": ent.extraction_method,
                    "normalized_value": ent.normalized_value,
                    "category": ent.category,
                    "language": ent.language,
                    "alternative_candidates": getattr(
                        ent, "alternative_candidates", []
                    ),
                },
                extractor_version=self.pipeline.version,
            )
            created = await self.field_repo.create(field_model)
            persisted_fields.append(created)

        # Audit log entry
        await self.audit_repo.log_event(
            action="PAGE_FIELDS_EXTRACTED",
            target_entity="documents",
            target_entity_id=document_id,
            actor_user_id=operator_user_id,
            payload_after={
                "page_number": page_number,
                "fields_extracted": len(persisted_fields),
                "field_keys": [f.field_key for f in persisted_fields],
            },
        )
        await self.db.flush()

        return [self._build_field_response(f, page_number) for f in persisted_fields]

    async def extract_document_fields(
        self,
        document_id: uuid.UUID,
        request: Optional[ExtractFieldsRequest] = None,
        operator_user_id: Optional[uuid.UUID] = None,
    ) -> FieldExtractionSummaryResponse:
        """Extract structured fields across all pages of a document with job and audit tracking."""
        req = request or ExtractFieldsRequest()
        start_time = time.perf_counter()

        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        # Query all pages for document
        pages = await self.page_repo.get_pages_for_document(document_id)
        if not pages:
            raise ProcessingError(
                message=f"Document {document_id} has no decomposed pages. Please decompose document first.",
                details={"document_id": str(document_id)},
            )

        # Check if OCR has been run on this document
        ocr_results = await self.ocr_repo.get_results_for_document(document_id)
        if not ocr_results:
            raise ProcessingError(
                message=f"Document {document_id} has no OCR results. Please run OCR before field extraction.",
                details={"document_id": str(document_id)},
            )

        # Idempotency check: if force_reprocess is False and document already has extracted fields
        existing_doc_fields = await self.field_repo.get_by_document(document_id)
        if existing_doc_fields and not req.force_reprocess:
            page_map = {p.id: p.page_number for p in pages}
            field_responses = [
                self._build_field_response(f, page_map.get(f.page_id, 1))
                for f in existing_doc_fields
            ]

            category_counts: Dict[str, int] = {}
            for f in existing_doc_fields:
                bbox_dict = f.bounding_box or {}
                cat = bbox_dict.get("category", "GENERAL")
                category_counts[cat] = category_counts.get(cat, 0) + 1

            # Retrieve existing job or create a completed reference job
            job = ProcessingJob(
                document_id=document_id,
                job_type="FIELD_EXTRACTION",
                status="COMPLETED",
                progress_percent=100,
                completed_at=datetime.now(timezone.utc),
            )
            await self.job_repo.create(job)
            await self.db.flush()

            return FieldExtractionSummaryResponse(
                document_id=document_id,
                job_id=job.id,
                total_pages_processed=len(pages),
                total_fields_extracted=len(existing_doc_fields),
                fields_by_category=category_counts,
                fields=field_responses,
            )

        # Initialize background processing job
        job = ProcessingJob(
            document_id=document_id,
            job_type="FIELD_EXTRACTION",
            status="PROCESSING",
            progress_percent=5,
            started_at=datetime.now(timezone.utc),
        )
        await self.job_repo.create(job)
        await self.db.flush()

        all_extracted_responses: List[ExtractedFieldResponse] = []
        category_counts = {}

        try:
            total_pages = len(pages)
            for idx, page in enumerate(pages):
                # Extract fields for this page
                page_responses = await self.extract_page_fields(
                    document_id=document_id,
                    page_number=page.page_number,
                    request=req,
                    operator_user_id=operator_user_id,
                )
                all_extracted_responses.extend(page_responses)

                for resp in page_responses:
                    # Tally categories
                    all_fields = await self.field_repo.get_by_page(page.id)
                    for f in all_fields:
                        if f.id == resp.id:
                            cat = (f.bounding_box or {}).get("category", "GENERAL")
                            category_counts[cat] = category_counts.get(cat, 0) + 1

                # Update job progress
                progress = int(10 + (idx + 1) / total_pages * 80)
                job.progress_percent = min(progress, 90)
                await self.db.flush()

            # Update document status to PENDING_REVIEW (ready for Phase 8 human verification)
            doc.processing_status = "PENDING_REVIEW"

            # Finalize ProcessingJob
            elapsed_ms = int((time.perf_counter() - start_time) * 1000)
            job.status = "COMPLETED"
            job.progress_percent = 100
            job.completed_at = datetime.now(timezone.utc)
            job.execution_time_ms = elapsed_ms

            # Audit log entry for document extraction
            await self.audit_repo.log_event(
                action="DOCUMENT_FIELDS_EXTRACTED",
                target_entity="documents",
                target_entity_id=document_id,
                actor_user_id=operator_user_id,
                payload_after={
                    "total_pages": total_pages,
                    "total_fields": len(all_extracted_responses),
                    "categories": category_counts,
                    "execution_time_ms": elapsed_ms,
                },
            )
            await self.db.flush()

            return FieldExtractionSummaryResponse(
                document_id=document_id,
                job_id=job.id,
                total_pages_processed=total_pages,
                total_fields_extracted=len(all_extracted_responses),
                fields_by_category=category_counts,
                fields=all_extracted_responses,
            )

        except Exception as exc:
            logger.error("Document %s field extraction failed: %s", document_id, exc)
            job.status = "FAILED"
            job.error_message = str(exc)
            job.completed_at = datetime.now(timezone.utc)
            await self.db.flush()
            raise

    async def get_document_fields(
        self,
        document_id: uuid.UUID,
        field_key: Optional[str] = None,
        min_confidence: Optional[float] = None,
    ) -> DocumentFieldsResponse:
        """Retrieve extracted fields for a document, strictly matching Phase 0 Section 4.1."""
        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        if field_key:
            fields = await self.field_repo.get_by_key(document_id, field_key)
        else:
            fields = await self.field_repo.get_by_document(document_id)

        if min_confidence is not None:
            fields = [f for f in fields if f.confidence_score >= min_confidence]

        pages = await self.page_repo.get_pages_for_document(document_id)
        page_map = {p.id: p.page_number for p in pages}

        verified_fields = await self.verified_repo.get_by_document(document_id)
        verified_map = {
            vf.extracted_field_id: vf.verified_value
            for vf in verified_fields
            if vf.extracted_field_id is not None
        }

        field_responses = [
            self._build_field_response(f, page_map.get(f.page_id, 1), verified_map)
            for f in fields
        ]

        return DocumentFieldsResponse(
            document_id=document_id,
            total_fields=len(field_responses),
            fields=field_responses,
        )

    async def get_page_fields(
        self,
        document_id: uuid.UUID,
        page_number: int,
    ) -> List[ExtractedFieldResponse]:
        """Retrieve extracted fields for a specific page."""
        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        page = await self.page_repo.get_by_doc_and_number(document_id, page_number)
        if page is None:
            raise EntityNotFoundError(
                entity="DocumentPage",
                entity_id=f"doc={document_id},page={page_number}",
            )

        fields = await self.field_repo.get_by_page(page.id)
        verified_fields = await self.verified_repo.get_by_document(document_id)
        verified_map = {
            vf.extracted_field_id: vf.verified_value
            for vf in verified_fields
            if vf.extracted_field_id is not None
        }
        return [
            self._build_field_response(f, page_number, verified_map) for f in fields
        ]

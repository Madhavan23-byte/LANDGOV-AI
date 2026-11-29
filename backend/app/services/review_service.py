"""
LandGov AI — Human Verification and Review Service.

Orchestrates:
- Role-Based Access Control (RBAC) enforcing authorized review sign-offs
- Field-level review actions (APPROVE, CORRECT, REJECT, FLAGGED, UNREADABLE)
- Document review queue and document-level status transitions (PENDING_REVIEW, PARTIALLY_REVIEWED, VERIFIED, REJECTED)
- Evidentiary isolation: verified fields created exclusively through human actions; rejected fields never appear as verified
- Non-destructive preservation: original scans, decomposed images, and raw OCR remain 100% untouched
- Immutable state versioning (DocumentVersion snapshots) and forensic audit logging (AuditLog)
- Safe concurrency handling with pessimistic row locks and optimistic version verification

References:
    - Phase 0: docs/phase-0/api_specification.md (Sections 4.1, 4.2, 4.3)
    - Phase 0: docs/phase-0/database_design.md (Sections 3.9, 3.10, 3.11)
    - Phase 0: docs/phase-0/requirements_specification.md (FR-012, FR-013, NFR-003, NFR-004)
"""

from datetime import datetime, timezone
import logging
from typing import Any, Dict, List, Optional, Set
import uuid

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import (
    ConcurrencyConflictError,
    EntityNotFoundError,
    InvalidReviewActionError,
    PermissionDeniedError,
)
from app.models.field import VerifiedField
from app.models.review import DocumentVersion, ReviewRecord
from app.models.user import User
from app.repositories.audit_repo import AuditLogRepository
from app.repositories.document_repo import (
    DocumentPageRepository,
    DocumentRepository,
    DocumentVersionRepository,
)
from app.repositories.field_repo import (
    ExtractedFieldRepository,
    ReviewRecordRepository,
    VerifiedFieldRepository,
)
from app.schemas.review import (
    AlternativeCandidateSchema,
    DocumentReviewRequest,
    DocumentReviewResponse,
    DocumentReviewStatusResponse,
    DocumentVersionResponse,
    FieldCorrectionItem,
    FieldReviewDetail,
    FieldVerificationPatchRequest,
    ReviewerInfo,
    ReviewHistoryItemResponse,
    ReviewQueueItem,
    ReviewQueueResponse,
    SingleFieldReviewRequest,
    VerifiedFieldResponse,
    VerifiedFieldsListResponse,
)

logger = logging.getLogger(__name__)

# Authorized roles permitted to perform human review and verification sign-offs
AUTHORIZED_REVIEW_ROLES: Set[str] = {"ADMIN", "REVIEWER", "REVENUE_OFFICER"}


class ReviewService:
    """Core domain service orchestrating human review, verification, and state snapshots."""

    def __init__(self, db: AsyncSession) -> None:
        """Initialize review service with active database session and repositories."""
        self.db = db
        self.doc_repo = DocumentRepository(db)
        self.page_repo = DocumentPageRepository(db)
        self.extracted_repo = ExtractedFieldRepository(db)
        self.verified_repo = VerifiedFieldRepository(db)
        self.review_repo = ReviewRecordRepository(db)
        self.version_repo = DocumentVersionRepository(db)
        self.audit_repo = AuditLogRepository(db)

    # -----------------------------------------------------------------------
    # RBAC Authorization Helpers
    # -----------------------------------------------------------------------

    def verify_reviewer_permission(self, user: User, action: str = "review") -> None:
        """Enforce role-based access control for review operations.

        Args:
            user: Operating user entity.
            action: Action being attempted.

        Raises:
            PermissionDeniedError: If user lacks reviewer or officer privileges.
        """
        role = (user.role or "").upper()
        if role not in AUTHORIZED_REVIEW_ROLES:
            logger.warning(
                "Unauthorized review attempt: user '%s' with role '%s' denied action '%s'",
                user.username,
                role,
                action,
            )
            raise PermissionDeniedError(
                role=role,
                action=action,
                message=f"User role '{role}' is not authorized to perform '{action}'. Required roles: REVIEWER, REVENUE_OFFICER, ADMIN.",
            )

    # -----------------------------------------------------------------------
    # Review Queue & Status
    # -----------------------------------------------------------------------

    async def get_review_queue(
        self,
        status: Optional[str] = None,
        document_type: Optional[str] = None,
        skip: int = 0,
        limit: int = 20,
    ) -> ReviewQueueResponse:
        """Query documents awaiting review or in partial review with priority scoring."""
        docs = await self.doc_repo.get_review_queue(
            status=status,
            document_type=document_type,
            skip=skip,
            limit=limit,
        )
        total_count = await self.doc_repo.count_review_queue(
            status=status,
            document_type=document_type,
        )

        items: List[ReviewQueueItem] = []
        for doc in docs:
            fields = await self.extracted_repo.get_by_document(doc.id)
            total_fields = len(fields)
            avg_conf = (
                sum(f.confidence_score for f in fields) / total_fields
                if total_fields > 0
                else 0.0
            )

            # Assign priority based on confidence and processing status
            priority = "MEDIUM"
            if avg_conf < 70.0 or doc.processing_status == "PARTIALLY_REVIEWED":
                priority = "HIGH"
            elif avg_conf >= 90.0:
                priority = "LOW"

            items.append(
                ReviewQueueItem(
                    document_id=doc.id,
                    file_number=doc.file_number,
                    original_filename=doc.original_filename,
                    document_type=doc.document_type,
                    processing_status=doc.processing_status,
                    total_pages=doc.total_pages,
                    total_fields=total_fields,
                    average_confidence=round(avg_conf, 1),
                    created_at=doc.created_at,
                    priority=priority,
                )
            )

        return ReviewQueueResponse(
            total_pending_documents=total_count,
            items=items,
        )

    async def get_document_review_status(
        self, document_id: uuid.UUID
    ) -> DocumentReviewStatusResponse:
        """Retrieve complete review state, field counts, and per-field details for a document."""
        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        extracted_fields = await self.extracted_repo.get_by_document(document_id)
        verified_fields = await self.verified_repo.get_by_document(document_id)
        pages = await self.page_repo.get_pages_for_document(document_id)
        page_map = {p.id: p.page_number for p in pages}

        # Map active verified fields by extracted_field_id
        verified_map: Dict[uuid.UUID, VerifiedField] = {
            vf.extracted_field_id: vf
            for vf in verified_fields
            if vf.extracted_field_id is not None
        }

        # Get latest review records for remarks / reviewer attribution
        recent_reviews = await self.review_repo.get_history_for_document(document_id)

        latest_version = await self.version_repo.get_latest_version(document_id)
        latest_ver_num = latest_version.version_number if latest_version else 0

        # Review record by ID lookup
        reviews_by_id: Dict[uuid.UUID, ReviewRecord] = {r.id: r for r in recent_reviews}

        field_details: List[FieldReviewDetail] = []
        approved_count = 0
        corrected_count = 0
        rejected_count = 0
        flagged_count = 0
        unreadable_count = 0

        for ef in extracted_fields:
            bbox_dict = ef.bounding_box or {}
            bbox_coords = bbox_dict.get("bbox", [0, 0, 0, 0])
            evidence = bbox_dict.get("evidence_text")
            method = bbox_dict.get("extraction_method", "RULE_BASED_PATTERN")
            normalized_val = bbox_dict.get("normalized_value", ef.raw_field_value)
            raw_alts = bbox_dict.get("alternative_candidates", [])
            alt_schemas = [
                AlternativeCandidateSchema(
                    raw_value=a.get("raw_value", ""),
                    normalized_value=a.get("normalized_value"),
                    confidence_score=float(a.get("confidence_score", 0.0)),
                    bounding_box=a.get("bounding_box", [0, 0, 0, 0]),
                    extraction_method=a.get("extraction_method"),
                    evidence_text=a.get("evidence_text"),
                )
                for a in raw_alts
            ]

            vf = verified_map.get(ef.id)
            if vf is not None:
                is_verified = True
                verified_val = vf.verified_value
                prev_val = vf.previous_value
                is_altered = vf.is_altered_by_human
                rev_id = vf.review_record_id
                rev_at = vf.verified_at
                rev_record = reviews_by_id.get(vf.review_record_id)
                rev_user = (
                    ReviewerInfo(
                        id=rev_record.reviewer.id,
                        username=rev_record.reviewer.username,
                        full_name=rev_record.reviewer.full_name,
                        role=rev_record.reviewer.role,
                        department=rev_record.reviewer.department,
                    )
                    if rev_record and rev_record.reviewer
                    else None
                )
                rev_remarks = rev_record.reviewer_remarks if rev_record else None

                if is_altered:
                    status_str = "CORRECTED"
                    corrected_count += 1
                else:
                    status_str = "APPROVED"
                    approved_count += 1
            else:
                is_verified = False
                verified_val = None
                prev_val = None
                is_altered = False
                rev_id = None
                rev_at = None
                rev_user = None
                rev_remarks = None
                status_str = "PENDING"

            field_details.append(
                FieldReviewDetail(
                    extracted_field_id=ef.id,
                    field_key=ef.field_key,
                    page_number=page_map.get(ef.page_id, 1),
                    page_id=ef.page_id,
                    raw_value=ef.raw_field_value,
                    normalized_value=normalized_val,
                    confidence_score=ef.confidence_score,
                    bounding_box=bbox_coords,
                    evidence_text=evidence,
                    extraction_method=method,
                    extractor_version=ef.extractor_version,
                    alternative_candidates=alt_schemas,
                    review_status=status_str,
                    is_verified=is_verified,
                    verified_value=verified_val,
                    previous_value=prev_val,
                    is_altered_by_human=is_altered,
                    review_record_id=rev_id,
                    reviewed_at=rev_at,
                    reviewer=rev_user,
                    review_remarks=rev_remarks,
                )
            )

        total_fields = len(extracted_fields)
        reviewed_count = (
            approved_count
            + corrected_count
            + rejected_count
            + flagged_count
            + unreadable_count
        )
        pending_count = max(0, total_fields - reviewed_count)

        return DocumentReviewStatusResponse(
            document_id=doc.id,
            file_number=doc.file_number,
            original_filename=doc.original_filename,
            document_type=doc.document_type,
            processing_status=doc.processing_status,
            total_pages=doc.total_pages,
            total_fields=total_fields,
            reviewed_fields_count=reviewed_count,
            pending_fields_count=pending_count,
            approved_fields_count=approved_count,
            corrected_fields_count=corrected_count,
            rejected_fields_count=rejected_count,
            flagged_fields_count=flagged_count,
            unreadable_fields_count=unreadable_count,
            latest_version_number=latest_ver_num,
            fields=field_details,
        )

    # -----------------------------------------------------------------------
    # Document Review Submission (Phase 0 Section 4.2)
    # -----------------------------------------------------------------------

    async def submit_document_review(
        self,
        document_id: uuid.UUID,
        request: DocumentReviewRequest,
        reviewer_user: User,
    ) -> DocumentReviewResponse:
        """Process batch document review, apply field decisions, version state, and audit trail.

        Enforces Phase 0 Section 4.2 API contract.
        """
        self.verify_reviewer_permission(reviewer_user, action="submit_document_review")

        # Concurrency safety: acquire pessimistic row lock
        doc = await self.doc_repo.get_for_update(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        # Check optimistic version if provided
        latest_version = await self.version_repo.get_latest_version(document_id)
        current_version_num = latest_version.version_number if latest_version else 0
        if (
            request.expected_version is not None
            and request.expected_version != current_version_num
        ):
            raise ConcurrencyConflictError(
                message=f"Document version mismatch: expected {request.expected_version}, but actual is {current_version_num}.",
                document_id=str(document_id),
                expected_version=request.expected_version,
                actual_version=current_version_num,
            )

        review_decision_norm = request.decision.strip().upper()
        review_remarks = request.remarks

        # 1. Create formal ReviewRecord
        review_record = ReviewRecord(
            document_id=document_id,
            reviewer_user_id=reviewer_user.id,
            review_decision=review_decision_norm,
            reviewer_remarks=review_remarks,
            reviewed_at=datetime.now(timezone.utc),
        )
        await self.review_repo.create(review_record)
        await self.db.flush()

        # Combine field_corrections and field_reviews
        items_to_process = request.field_corrections or request.field_reviews or []

        # If document is rejected overall, reject all or delete existing verified fields
        if review_decision_norm in ("REJECTED", "REJECTED_UNREADABLE"):
            await self.verified_repo.delete_by_document(document_id)
            doc.processing_status = "REJECTED"
        else:
            # Process discrete field items
            extracted_fields = await self.extracted_repo.get_by_document(document_id)
            extracted_by_id = {ef.id: ef for ef in extracted_fields}

            # If no individual field items were supplied and decision is ACCEPTED, auto-approve all extracted fields
            if not items_to_process and review_decision_norm == "ACCEPTED":
                for ef in extracted_fields:
                    items_to_process.append(
                        FieldCorrectionItem(
                            extracted_field_id=ef.id,
                            decision="APPROVE",
                        )
                    )

            for item in items_to_process:
                ef = extracted_by_id.get(item.extracted_field_id)
                if ef is None:
                    continue

                decision = (item.decision or "CORRECT").strip().upper()

                if decision in ("APPROVE", "ACCEPTED"):
                    # Accept machine-extracted value or preserve existing human correction
                    existing_vf = await self.verified_repo.get_by_extracted_field_id(
                        ef.id
                    )
                    if existing_vf:
                        if not existing_vf.is_altered_by_human:
                            existing_vf.verified_value = ef.raw_field_value
                            existing_vf.previous_value = None
                        existing_vf.review_record_id = review_record.id
                        existing_vf.verified_at = datetime.now(timezone.utc)
                    else:
                        new_vf = VerifiedField(
                            document_id=document_id,
                            extracted_field_id=ef.id,
                            review_record_id=review_record.id,
                            field_key=ef.field_key,
                            verified_value=ef.raw_field_value,
                            previous_value=None,
                            is_altered_by_human=False,
                            verified_at=datetime.now(timezone.utc),
                        )
                        await self.verified_repo.create(new_vf)

                elif decision in ("CORRECT", "MODIFIED", "MODIFIED_AND_ACCEPTED"):
                    # Human reviewer correction
                    val = item.corrected_value
                    if val is None or not val.strip():
                        val = ef.raw_field_value
                    existing_vf = await self.verified_repo.get_by_extracted_field_id(
                        ef.id
                    )
                    if existing_vf:
                        existing_vf.previous_value = existing_vf.verified_value
                        existing_vf.verified_value = val.strip()
                        existing_vf.is_altered_by_human = True
                        existing_vf.review_record_id = review_record.id
                        existing_vf.verified_at = datetime.now(timezone.utc)
                    else:
                        new_vf = VerifiedField(
                            document_id=document_id,
                            extracted_field_id=ef.id,
                            review_record_id=review_record.id,
                            field_key=ef.field_key,
                            verified_value=val.strip(),
                            previous_value=ef.raw_field_value,
                            is_altered_by_human=True,
                            verified_at=datetime.now(timezone.utc),
                        )
                        await self.verified_repo.create(new_vf)

                elif decision in (
                    "REJECT",
                    "REJECTED",
                    "FLAG_FOR_CLARIFICATION",
                    "FLAGGED",
                    "MARK_AS_UNREADABLE",
                    "UNREADABLE",
                ):
                    # Evidentiary isolation: remove from verified fields immediately
                    await self.verified_repo.delete_by_extracted_field_id(ef.id)

            # Update document completion status
            total_doc_fields = len(extracted_fields)
            active_verified = await self.verified_repo.get_by_document(document_id)
            if len(active_verified) >= total_doc_fields and total_doc_fields > 0:
                doc.processing_status = "VERIFIED"
            elif len(active_verified) > 0:
                doc.processing_status = "PARTIALLY_REVIEWED"
            elif review_decision_norm == "NEEDS_CLARIFICATION":
                doc.processing_status = "PENDING_REVIEW"

        await self.db.flush()

        # 2. Capture immutable DocumentVersion state snapshot
        all_active_verified = await self.verified_repo.get_by_document(document_id)
        state_snapshot: Dict[str, Any] = {
            "document_id": str(document_id),
            "review_record_id": str(review_record.id),
            "decision": review_decision_norm,
            "verified_fields": {
                vf.field_key: {
                    "verified_value": vf.verified_value,
                    "previous_value": vf.previous_value,
                    "is_altered_by_human": vf.is_altered_by_human,
                    "verified_at": vf.verified_at.isoformat(),
                    "extracted_field_id": str(vf.extracted_field_id)
                    if vf.extracted_field_id
                    else None,
                }
                for vf in all_active_verified
            },
        }

        new_version_num = current_version_num + 1
        summary_text = f"Review decision '{review_decision_norm}': {len(all_active_verified)} verified fields."
        if review_remarks:
            summary_text += f" Remarks: {review_remarks[:100]}"

        doc_version = DocumentVersion(
            document_id=document_id,
            version_number=new_version_num,
            change_summary=summary_text[:255],
            state_snapshot=state_snapshot,
            created_by_user_id=reviewer_user.id,
            created_at=datetime.now(timezone.utc),
        )
        await self.version_repo.create(doc_version)

        # 3. Append-only forensic audit trail
        await self.audit_repo.log_event(
            action="REVIEW_SUBMITTED",
            target_entity="documents",
            target_entity_id=document_id,
            actor_user_id=reviewer_user.id,
            payload_after={
                "review_id": str(review_record.id),
                "decision": review_decision_norm,
                "version_number": new_version_num,
                "document_status": doc.processing_status,
                "verified_fields_count": len(all_active_verified),
            },
        )
        await self.db.flush()

        return DocumentReviewResponse(
            review_id=review_record.id,
            document_id=document_id,
            reviewer_user_id=reviewer_user.id,
            decision=review_decision_norm,
            reviewed_at=review_record.reviewed_at,
            reviewer_remarks=review_record.reviewer_remarks,
            document_status=doc.processing_status,
            verified_fields_count=len(all_active_verified),
        )

    # -----------------------------------------------------------------------
    # Inline Field Verification (Phase 0 Section 4.3)
    # -----------------------------------------------------------------------

    async def patch_field_verification(
        self,
        field_id: uuid.UUID,
        request: FieldVerificationPatchRequest,
        reviewer_user: User,
    ) -> VerifiedFieldResponse:
        """Inline field correction and verification matching Phase 0 Section 4.3."""
        self.verify_reviewer_permission(
            reviewer_user, action="patch_field_verification"
        )

        # Find target ExtractedField
        ef = await self.extracted_repo.get_by_id(field_id)
        if ef is None:
            raise EntityNotFoundError(entity="ExtractedField", entity_id=str(field_id))

        doc = await self.doc_repo.get_for_update(ef.document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(ef.document_id))

        new_val = request.verified_value.strip()
        reason = request.reason or "Inline field verification correction"

        # Check if value was altered compared to raw OCR extraction
        is_altered = new_val != ef.raw_field_value

        # Create formal review record for this granular correction
        review_record = ReviewRecord(
            document_id=ef.document_id,
            reviewer_user_id=reviewer_user.id,
            review_decision="MODIFIED_AND_ACCEPTED" if is_altered else "ACCEPTED",
            reviewer_remarks=reason,
            reviewed_at=datetime.now(timezone.utc),
        )
        await self.review_repo.create(review_record)
        await self.db.flush()

        # Update or create VerifiedField
        existing_vf = await self.verified_repo.get_by_extracted_field_id(ef.id)
        if existing_vf:
            prev = existing_vf.verified_value
            existing_vf.previous_value = prev
            existing_vf.verified_value = new_val
            existing_vf.is_altered_by_human = is_altered
            existing_vf.review_record_id = review_record.id
            existing_vf.verified_at = datetime.now(timezone.utc)
            vf = existing_vf
        else:
            vf = VerifiedField(
                document_id=ef.document_id,
                extracted_field_id=ef.id,
                review_record_id=review_record.id,
                field_key=ef.field_key,
                verified_value=new_val,
                previous_value=ef.raw_field_value if is_altered else None,
                is_altered_by_human=is_altered,
                verified_at=datetime.now(timezone.utc),
            )
            await self.verified_repo.create(vf)
        await self.db.flush()

        # Update document completion status
        extracted_fields = await self.extracted_repo.get_by_document(ef.document_id)
        active_verified = await self.verified_repo.get_by_document(ef.document_id)
        if len(active_verified) >= len(extracted_fields) and len(extracted_fields) > 0:
            doc.processing_status = "VERIFIED"
        elif doc.processing_status == "PENDING_REVIEW":
            doc.processing_status = "PARTIALLY_REVIEWED"

        # Create version snapshot
        latest_ver = await self.version_repo.get_latest_version(ef.document_id)
        new_ver_num = (latest_ver.version_number + 1) if latest_ver else 1
        doc_version = DocumentVersion(
            document_id=ef.document_id,
            version_number=new_ver_num,
            change_summary=f"Field '{ef.field_key}' verified/corrected: {reason[:100]}",
            state_snapshot={
                "document_id": str(ef.document_id),
                "field_key": ef.field_key,
                "verified_value": vf.verified_value,
                "is_altered_by_human": vf.is_altered_by_human,
            },
            created_by_user_id=reviewer_user.id,
            created_at=datetime.now(timezone.utc),
        )
        await self.version_repo.create(doc_version)

        # Audit log entry
        await self.audit_repo.log_event(
            action="FIELD_OVERRIDDEN" if is_altered else "FIELD_VERIFIED",
            target_entity="verified_fields",
            target_entity_id=vf.id,
            actor_user_id=reviewer_user.id,
            payload_after={
                "document_id": str(ef.document_id),
                "field_key": ef.field_key,
                "verified_value": vf.verified_value,
                "previous_value": vf.previous_value,
                "reason": reason,
            },
        )
        await self.db.flush()

        return VerifiedFieldResponse.model_validate(vf)

    # -----------------------------------------------------------------------
    # Single Field Decision API
    # -----------------------------------------------------------------------

    async def review_single_field(
        self,
        document_id: uuid.UUID,
        field_id: uuid.UUID,
        request: SingleFieldReviewRequest,
        reviewer_user: User,
    ) -> Dict[str, Any]:
        """Apply explicit field decision: APPROVE, CORRECT, REJECT, FLAGGED, UNREADABLE."""
        self.verify_reviewer_permission(reviewer_user, action="review_single_field")

        ef = await self.extracted_repo.get_by_id(field_id)
        if ef is None or ef.document_id != document_id:
            raise EntityNotFoundError(
                entity="ExtractedField",
                entity_id=f"doc={document_id},field={field_id}",
            )

        doc = await self.doc_repo.get_for_update(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        decision = request.decision.strip().upper()
        reason = request.reason or f"Field review decision: {decision}"

        # 1. Create ReviewRecord for traceability
        review_record = ReviewRecord(
            document_id=document_id,
            reviewer_user_id=reviewer_user.id,
            review_decision=decision,
            reviewer_remarks=reason,
            reviewed_at=datetime.now(timezone.utc),
        )
        await self.review_repo.create(review_record)
        await self.db.flush()

        vf_response = None
        if decision in ("APPROVE", "ACCEPTED"):
            existing_vf = await self.verified_repo.get_by_extracted_field_id(ef.id)
            if existing_vf:
                existing_vf.verified_value = ef.raw_field_value
                existing_vf.previous_value = None
                existing_vf.is_altered_by_human = False
                existing_vf.review_record_id = review_record.id
                existing_vf.verified_at = datetime.now(timezone.utc)
                vf_response = existing_vf
            else:
                new_vf = VerifiedField(
                    document_id=document_id,
                    extracted_field_id=ef.id,
                    review_record_id=review_record.id,
                    field_key=ef.field_key,
                    verified_value=ef.raw_field_value,
                    previous_value=None,
                    is_altered_by_human=False,
                    verified_at=datetime.now(timezone.utc),
                )
                await self.verified_repo.create(new_vf)
                vf_response = new_vf

        elif decision in ("CORRECT", "MODIFIED"):
            corr_val = request.corrected_value
            if corr_val is None or not corr_val.strip():
                raise InvalidReviewActionError(
                    "Corrected value cannot be empty when decision is CORRECT."
                )
            existing_vf = await self.verified_repo.get_by_extracted_field_id(ef.id)
            if existing_vf:
                existing_vf.previous_value = existing_vf.verified_value
                existing_vf.verified_value = corr_val.strip()
                existing_vf.is_altered_by_human = True
                existing_vf.review_record_id = review_record.id
                existing_vf.verified_at = datetime.now(timezone.utc)
                vf_response = existing_vf
            else:
                new_vf = VerifiedField(
                    document_id=document_id,
                    extracted_field_id=ef.id,
                    review_record_id=review_record.id,
                    field_key=ef.field_key,
                    verified_value=corr_val.strip(),
                    previous_value=ef.raw_field_value,
                    is_altered_by_human=True,
                    verified_at=datetime.now(timezone.utc),
                )
                await self.verified_repo.create(new_vf)
                vf_response = new_vf

        elif decision in (
            "REJECT",
            "REJECTED",
            "FLAG_FOR_CLARIFICATION",
            "FLAGGED",
            "MARK_AS_UNREADABLE",
            "UNREADABLE",
        ):
            # Ensure not present in verified records
            await self.verified_repo.delete_by_extracted_field_id(ef.id)

        else:
            raise InvalidReviewActionError(
                f"Unsupported decision '{decision}'. Must be one of APPROVE, CORRECT, REJECT, FLAG_FOR_CLARIFICATION, MARK_AS_UNREADABLE."
            )

        await self.db.flush()

        # Update document status
        all_doc_fields = await self.extracted_repo.get_by_document(document_id)
        all_verified = await self.verified_repo.get_by_document(document_id)
        if len(all_verified) >= len(all_doc_fields) and len(all_doc_fields) > 0:
            doc.processing_status = "VERIFIED"
        elif len(all_verified) > 0:
            doc.processing_status = "PARTIALLY_REVIEWED"

        # Version snapshot
        latest_ver = await self.version_repo.get_latest_version(document_id)
        new_ver_num = (latest_ver.version_number + 1) if latest_ver else 1
        doc_version = DocumentVersion(
            document_id=document_id,
            version_number=new_ver_num,
            change_summary=f"Field '{ef.field_key}' review decision '{decision}'.",
            state_snapshot={
                "document_id": str(document_id),
                "field_key": ef.field_key,
                "decision": decision,
                "verified_value": vf_response.verified_value if vf_response else None,
            },
            created_by_user_id=reviewer_user.id,
            created_at=datetime.now(timezone.utc),
        )
        await self.version_repo.create(doc_version)

        # Audit log entry
        await self.audit_repo.log_event(
            action=f"FIELD_{decision}",
            target_entity="extracted_fields",
            target_entity_id=ef.id,
            actor_user_id=reviewer_user.id,
            payload_after={
                "document_id": str(document_id),
                "field_key": ef.field_key,
                "decision": decision,
                "reason": reason,
            },
        )
        await self.db.flush()

        return {
            "field_id": str(field_id),
            "document_id": str(document_id),
            "decision": decision,
            "is_verified": vf_response is not None,
            "verified_value": vf_response.verified_value if vf_response else None,
            "document_status": doc.processing_status,
            "version_number": new_ver_num,
        }

    # -----------------------------------------------------------------------
    # Verified Fields & History Retrieval
    # -----------------------------------------------------------------------

    async def get_verified_fields(
        self, document_id: uuid.UUID
    ) -> VerifiedFieldsListResponse:
        """Retrieve authoritative verified fields for downstream consumption (Modules 2/3)."""
        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        verified = await self.verified_repo.get_by_document(document_id)
        items = [VerifiedFieldResponse.model_validate(vf) for vf in verified]
        return VerifiedFieldsListResponse(
            document_id=document_id,
            total_verified_fields=len(items),
            verified_fields=items,
        )

    async def get_document_review_history(
        self, document_id: uuid.UUID
    ) -> List[ReviewHistoryItemResponse]:
        """Retrieve chronological history of all human review sign-offs for a document."""
        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        records = await self.review_repo.get_history_for_document(document_id)
        history: List[ReviewHistoryItemResponse] = []
        for r in records:
            history.append(
                ReviewHistoryItemResponse(
                    review_id=r.id,
                    document_id=r.document_id,
                    reviewer_user_id=r.reviewer_user_id,
                    reviewer_name=r.reviewer.full_name if r.reviewer else None,
                    reviewer_role=r.reviewer.role if r.reviewer else None,
                    decision=r.review_decision,
                    reviewer_remarks=r.reviewer_remarks,
                    reviewed_at=r.reviewed_at,
                    verified_fields=[
                        VerifiedFieldResponse.model_validate(vf)
                        for vf in (r.verified_fields or [])
                    ],
                )
            )
        return history

    async def get_document_versions(
        self, document_id: uuid.UUID
    ) -> List[DocumentVersionResponse]:
        """Fetch all immutable state snapshots for a document."""
        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        versions = await self.version_repo.get_versions(document_id)
        return [DocumentVersionResponse.model_validate(v) for v in versions]

    async def get_document_version(
        self, document_id: uuid.UUID, version_number: int
    ) -> DocumentVersionResponse:
        """Fetch a specific historical snapshot by version integer."""
        doc = await self.doc_repo.get_by_id(document_id)
        if doc is None:
            raise EntityNotFoundError(entity="Document", entity_id=str(document_id))

        ver = await self.version_repo.get_by_version_number(document_id, version_number)
        if ver is None:
            raise EntityNotFoundError(
                entity="DocumentVersion",
                entity_id=f"doc={document_id},ver={version_number}",
            )
        return DocumentVersionResponse.model_validate(ver)

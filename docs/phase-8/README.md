# LandGov AI — Module 1 | Phase 8: Human Verification & Review Workflow
## Overview and Architecture Specification

---

## 1. Executive Summary

Phase 8 implements the **Human-in-the-Loop (HITL) Verification and Review Workflow** for the LandGov AI platform. In historical Indian land record administration, automated machine learning and OCR extractions cannot be admitted as legally authoritative title records without formal human revenue officer review and evidentiary sign-off.

Phase 8 bridges the automated digitization pipeline (Phases 3–7) and downstream legal intelligence modules (Module 2: Reconciliation & Module 3: GIS Parcel Intelligence) by establishing a strictly auditable, role-governed verification workflow.

```
+--------------------------------------------------------------------------------------------------+
|                                    LANDGOV AI ARCHITECTURE                                      |
+--------------------------------------------------------------------------------------------------+
|  Phase 3: Original Upload & Cryptographic Preservation (SHA-256)                                 |
|  Phase 4: Lossless Page Decomposition & Image Quality Assessment (IQA)                          |
|  Phase 5: Configurable Non-Destructive Image Enhancement                                         |
|  Phase 6: Multi-Lingual OCR Engine Integration (Tesseract / Indic Text)                           |
|  Phase 7: Structured Information Extraction (Rules, Coordinates, Candidates)                      |
|                                                                                                  |
|  ================================== PHASE 8 MILESTONE ========================================  |
|  * Review Queue Management (/api/v1/reviews/queue)                                               |
|  * Field-Level Human Decisions (APPROVE, CORRECT, REJECT, FLAGGED, UNREADABLE)                   |
|  * Formal Document Sign-Off & Verification (/api/v1/documents/{id}/reviews - Phase 0 Sec 4.2)   |
|  * Inline Fine-Grained Field Patching (/api/v1/fields/{id}/verification - Phase 0 Sec 4.3)     |
|  * Authoritative Verified Field Isolation (VerifiedField table vs. ExtractedField table)        |
|  * Immutable Snapshot State Versioning (DocumentVersion table)                                   |
|  * Append-Only Forensic Audit Logging (AuditLog table)                                           |
|  * Role-Based Access Control (RBAC: REVIEWER, REVENUE_OFFICER, ADMIN)                            |
|  * Concurrency Conflict Prevention (Pessimistic Row Locks & Optimistic Version Checks)          |
+--------------------------------------------------------------------------------------------------+
```

---

## 2. Core Invariants & Evidentiary Principles

1. **Evidentiary Legal Isolation**:
   - Machine extractions residing in `ExtractedField` are strictly unverified (`is_verified = False`).
   - Authoritative land records exist solely in `VerifiedField` and are created or updated exclusively through authorized human decisions.
   - Rejected, flagged, unreadable, and pending fields **never** enter or remain in the verified fields table.
2. **Non-Destructive Storage Preservation**:
   - Archival source files (`storage/originals/`), decomposed rasters (`storage/decomposed/`), and enhanced images (`storage/derived/`) remain 100% bit-identical.
   - Raw OCR tokens and text in `OCRResult` and raw extraction values in `ExtractedField` are immutable and never overwritten.
3. **Traceability and Reviewer Attribution**:
   - Every human action captures reviewer identity (`User.id`), role (`User.role`), timestamp, decision enum, remarks, original value, and corrected value.
4. **Immutable State Versioning**:
   - Every verification sign-off or field correction event creates a new `DocumentVersion` snapshot containing a complete serialized JSON snapshot of all current verified fields.
   - Previous versions and review decisions are never deleted or modified.
5. **Role-Based Governance (RBAC)**:
   - Only users with roles `REVIEWER`, `REVENUE_OFFICER`, or `ADMIN` can view the review queue or execute review actions. Unauthorized roles (such as `AUDITOR` or citizen users) are rejected with `HTTP 403 Forbidden`.

---

## 3. Phase 8 Deliverables Summary

| Component | Path | Purpose |
| :--- | :--- | :--- |
| **Exceptions** | `backend/app/core/exceptions.py` | `PermissionDeniedError`, `InvalidReviewActionError`, `ConcurrencyConflictError` |
| **Schemas** | `backend/app/schemas/review.py` | Request/response Pydantic models for reviews, queues, versions, and field decisions |
| **Service Layer** | `backend/app/services/review_service.py` | Core domain workflow orchestration, RBAC, version snapshots, concurrency locks |
| **Data Repositories** | `backend/app/repositories/field_repo.py`, `document_repo.py` | Data access for `VerifiedField`, `ReviewRecord`, `DocumentVersion`, `Document` |
| **API Endpoints** | `backend/app/api/v1/endpoints/reviews.py`, `fields.py`, `documents.py` | REST endpoints complying with Phase 0 Sections 4.1, 4.2, and 4.3 |
| **Integration Tests** | `backend/tests/test_review_workflow.py`, `test_review_service.py` | 14 test cases covering full review lifecycle, RBAC, concurrency, and immutability |

---

## 4. Phase Documentation Directory

- [review_workflow_and_decisions.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-8/review_workflow_and_decisions.md): Field decisions and candidate comparison.
- [reviewer_permissions_and_rbac.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-8/reviewer_permissions_and_rbac.md): Role matrix and authorization enforcement.
- [state_transitions_and_completion_tracking.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-8/state_transitions_and_completion_tracking.md): Document status transitions and concurrency protection.
- [api_and_data_persistence.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-8/api_and_data_persistence.md): Detailed API contracts and database schema mappings.
- [testing_and_verification_report.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-8/testing_and_verification_report.md): Test execution matrix and regression report.

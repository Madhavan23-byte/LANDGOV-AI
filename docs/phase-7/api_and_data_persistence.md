# LandGov AI — Extraction API & Data Persistence Specification

### Overview

Module 1 Phase 7 introduces RESTful endpoints for document-level and page-level structured information extraction, result querying, and filtering. The persistence layer strictly enforces the separation of machine extractions from authoritative human-verified records as required by Phase 0 architecture.

---

### REST API Endpoints

#### 1. Batch Document Field Extraction
`POST /api/v1/documents/{document_id}/extract-fields`

Triggers structured information extraction across all pages of a document. Creates an asynchronous `ProcessingJob` (`job_type = "FIELD_EXTRACTION"`), records an audit event, and updates `Document.processing_status = "PENDING_REVIEW"`.

**Request Body**:
```json
{
  "force_reprocess": false,
  "language_hint": "eng",
  "min_confidence": 0.0
}
```

**Response (HTTP 200)**:
```json
{
  "document_id": "7fdae1a6-400a-47fd-bd4c-da616fc483f0",
  "job_id": "a90b41c1-495f-462e-8eed-7ade865c79dd",
  "total_pages_processed": 2,
  "total_fields_extracted": 14,
  "fields_by_category": {
    "PARCEL_IDENTIFIER": 3,
    "ADMINISTRATIVE_JURISDICTION": 4,
    "PARTY_DETAILS": 2,
    "LAND_MEASUREMENT": 2,
    "DOCUMENT_METADATA": 1,
    "BOUNDARY_DESCRIPTION": 2
  },
  "fields": [...]
}
```

---

#### 2. Page-Level Field Extraction
`POST /api/v1/documents/{document_id}/pages/{page_number}/extract-fields`

Triggers extraction specifically on the designated page. Returns list of `ExtractedFieldResponse` objects.

---

#### 3. Retrieve Document Fields (Phase 0 Section 4.1 Specification)
`GET /api/v1/documents/{document_id}/fields`

Retrieves all structured key-value extractions, confidence scores, spatial coordinates, and verification flags.

**Query Parameters**:
- `field_key` (Optional[str]): Filter for specific property (e.g. `SURVEY_NUMBER`).
- `min_confidence` (Optional[float]): Filter for fields exceeding confidence threshold.

**Response (HTTP 200)**:
```json
{
  "document_id": "7fdae1a6-400a-47fd-bd4c-da616fc483f0",
  "total_fields": 14,
  "fields": [
    {
      "id": "8c799437-71a6-43a8-9eb5-e0a4001613a4",
      "document_id": "7fdae1a6-400a-47fd-bd4c-da616fc483f0",
      "page_id": "9d12f3f6-1573-41b1-b025-9a27f5aa5c86",
      "page_number": 1,
      "field_key": "SURVEY_NUMBER",
      "raw_value": "142",
      "normalized_value": "142",
      "confidence_score": 93.8,
      "bounding_box": [50, 230, 260, 26],
      "evidence_text": "Survey Number: 142/5A",
      "extraction_method": "COMPOSITE_SPLIT",
      "extractor_version": "1.0.0",
      "is_verified": false,
      "verified_value": null,
      "extracted_at": "2026-11-29T13:58:00.123456Z"
    }
  ]
}
```

---

#### 4. Retrieve Page Fields
`GET /api/v1/documents/{document_id}/pages/{page_number}/fields`

Retrieves structured fields extracted from an individual page.

---

### Database Persistence & Schema Isolation

```
+-----------------------------------------------------------------------------------+
|                                 DATABASE ISOLATION                                |
+-----------------------------------------------------------------------------------+
|                                                                                   |
|   [Raw OCR Layer]            ocr_results table                                    |
|                              - extracted_raw_text: TEXT                           |
|                              - token_bounding_boxes: JSONB                        |
|                                       |                                           |
|                                       v                                           |
|   [Machine Extractions]      extracted_fields table (PHASE 7)                     |
|                              - field_key: VARCHAR(64)                             |
|                              - raw_field_value: TEXT                              |
|                              - confidence_score: FLOAT                            |
|                              - bounding_box: JSONB (with evidence & provenance)   |
|                              - is_verified: FALSE (Mandatory Legal Invariant)     |
|                                       |                                           |
|                                       | (Reviewer Sign-Off in Phase 8)            |
|                                       v                                           |
|   [Verified Truth Layer]     verified_fields table (PHASE 8)                      |
|                              - verified_value: TEXT                               |
|                              - verified_by_user_id: UUID                          |
|                              - is_altered_by_human: BOOLEAN                       |
|                                                                                   |
+-----------------------------------------------------------------------------------+
```

#### Idempotency & Repeat Request Handling
- When `force_reprocess = False`, repeat requests return existing database records immediately without duplicating entities.
- When `force_reprocess = True`, previously extracted fields for that document or page are deleted via transactional repository methods and re-extracted cleanly.
- Forensic audit logging records every extraction execution with user ID, document ID, and category counts in `audit_logs`.

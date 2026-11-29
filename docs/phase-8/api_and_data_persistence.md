# LandGov AI — APIs and Data Persistence Specification
## Endpoints, Request/Response Payloads, and Database Architecture

---

## 1. REST API Specification

### 1.1. `GET /api/v1/reviews/queue`
- **Purpose**: Paginated queue of documents pending review or partially reviewed.
- **Authentication**: Required (`REVIEWER`, `REVENUE_OFFICER`, `ADMIN`).
- **Query Parameters**:
  - `status`: Optional filter (e.g. `PENDING_REVIEW`, `PARTIALLY_REVIEWED`)
  - `document_type`: Optional filter (e.g. `PATTA_CHITTA`)
  - `skip`: Integer offset (default `0`)
  - `limit`: Page size (default `20`, max `100`)
- **Response (`HTTP 200 OK`)**:
```json
{
  "total_pending_documents": 14,
  "items": [
    {
      "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
      "file_number": "REV-2026-CH-0042",
      "original_filename": "patta_scan_142.pdf",
      "document_type": "PATTA_CHITTA",
      "processing_status": "PENDING_REVIEW",
      "total_pages": 2,
      "total_fields": 12,
      "average_confidence": 88.5,
      "created_at": "2026-11-29T10:30:00Z",
      "priority": "MEDIUM"
    }
  ]
}
```

---

### 1.2. `POST /api/v1/documents/{document_id}/reviews` (Phase 0 Section 4.2)
- **Purpose**: Submit formal human verification decisions and sign-off for a document.
- **Authentication**: Required (`REVIEWER`, `REVENUE_OFFICER`, `ADMIN`).
- **Request Body**:
```json
{
  "decision": "MODIFIED_AND_ACCEPTED",
  "remarks": "Subdivision character 'B' misread as '8' by OCR; manually corrected to '2B'.",
  "field_corrections": [
    {
      "extracted_field_id": "f3b16162-04ad-4f71-93d8-9787f365cb63",
      "decision": "CORRECT",
      "corrected_value": "2B",
      "reason": "Corrected boundary split"
    }
  ],
  "expected_version": 1
}
```
- **Response (`HTTP 201 Created`)**:
```json
{
  "review_id": "9c12a45d-7425-40de-944b-e07fc1f90ae7",
  "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "reviewer_user_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "decision": "MODIFIED_AND_ACCEPTED",
  "reviewed_at": "2026-11-29T10:35:00Z",
  "reviewer_remarks": "Subdivision character 'B' misread as '8' by OCR; manually corrected to '2B'.",
  "document_status": "VERIFIED",
  "verified_fields_count": 12
}
```

---

### 1.3. `PATCH /api/v1/fields/{field_id}/verification` (Phase 0 Section 4.3)
- **Purpose**: Fine-grained inline correction of an individual extracted field.
- **Authentication**: Required (`REVIEWER`, `REVENUE_OFFICER`, `ADMIN`).
- **Request Body**:
```json
{
  "verified_value": "142/2B",
  "reason": "Corrected boundary split"
}
```
- **Response (`HTTP 200 OK`)**:
```json
{
  "id": "8c12a45d-7425-40de-944b-e07fc1f90ae7",
  "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "extracted_field_id": "f3b16162-04ad-4f71-93d8-9787f365cb63",
  "review_record_id": "9c12a45d-7425-40de-944b-e07fc1f90ae7",
  "field_key": "SURVEY_NUMBER",
  "verified_value": "142/2B",
  "previous_value": "142/28",
  "is_altered_by_human": true,
  "verified_at": "2026-11-29T10:35:00Z"
}
```

---

### 1.4. `GET /api/v1/documents/{document_id}/review-status`
- **Purpose**: Inspect comprehensive verification state, counts, and spatial evidence.
- **Authentication**: Required.
- **Response (`HTTP 200 OK`)**: Returns `DocumentReviewStatusResponse`.

---

### 1.5. `GET /api/v1/documents/{document_id}/verified-fields`
- **Purpose**: Retrieve authoritative human-verified fields for downstream modules (Module 2: Reconciliation, Module 3: GIS Parcel Intelligence).
- **Authentication**: Required.
- **Response (`HTTP 200 OK`)**: Returns `VerifiedFieldsListResponse`.

---

## 2. Database Model Schema Relationships

```
+---------------------------------------------------------------------------------------+
|                                DATABASE ER RELATIONSHIPS                              |
+---------------------------------------------------------------------------------------+
|  users (id)                                                                           |
|    |                                                                                  |
|    +--< documents (uploaded_by_user_id)                                               |
|    +--< review_records (reviewer_user_id)                                             |
|    +--< document_versions (created_by_user_id)                                        |
|    +--< audit_logs (actor_user_id)                                                    |
|                                                                                       |
|  documents (id)                                                                       |
|    +--< extracted_fields (document_id)                                                |
|    +--< verified_fields (document_id)                                                 |
|    +--< review_records (document_id)                                                  |
|    +--< document_versions (document_id)                                               |
|                                                                                       |
|  review_records (id)                                                                  |
|    +--< verified_fields (review_record_id)                                             |
|                                                                                       |
|  extracted_fields (id)                                                                |
|    +--o| verified_fields (extracted_field_id, ON DELETE SET NULL)                     |
+---------------------------------------------------------------------------------------+
```

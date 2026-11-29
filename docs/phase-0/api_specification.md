# LandGov AI — API Specification
## Module 1: Legacy Land Document Digitization and Preservation
### OpenAPI 3.0 RESTful API Contracts, Request/Response Schemas, and Error Models

---

## 1. API Standards and Conventions

All RESTful endpoints for LandGov AI Module 1 conform to the following architectural standards:
1. **Root URL Prefix**: All endpoints are strictly mounted under `/api/v1/`.
2. **Data Format**: All request payloads and response bodies are JSON formatted (`Content-Type: application/json`), except for file upload endpoints which consume `multipart/form-data` and file download endpoints which stream binary MIME buffers.
3. **HTTP Status Codes**:
   - `200 OK`: Successful read or update.
   - `201 Created`: Successful entity creation (e.g., upload or review creation).
   - `202 Accepted`: Asynchronous background processing job scheduled.
   - `400 Bad Request`: Schema validation error, malformed JSON, or invalid business state.
   - `401 Unauthorized`: Missing or expired JWT bearer token.
   - `403 Forbidden`: Insufficient role privileges (e.g., non-reviewer attempting verification).
   - `404 Not Found`: Resource ID does not exist.
   - `415 Unsupported Media Type`: Non-allowed MIME type uploaded.
   - `422 Unprocessable Entity`: Pydantic field-level validation failure.
   - `500 Internal Server Error`: Unhandled server exception (sanitized, internal details redacted).
4. **Standard Error Schema**:
   ```json
   {
     "error": {
       "code": "ENTITY_NOT_FOUND",
       "message": "The requested document with ID '9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d' was not found.",
       "details": {},
       "timestamp": "2026-11-29T10:30:00Z"
     }
   }
   ```

---

## 2. Document Management Endpoints

### 2.1. `POST /api/v1/documents`
* **Purpose**: Ingest a new land record file, compute its SHA-256 hash, and store the immutable original.
* **Authentication**: Required (`REVENUE_OFFICER`, `ADMIN`).
* **Request Format**: `multipart/form-data`
  * `file`: Binary file stream (PDF, TIFF, PNG, JPEG; max 50 MB).
  * `source_id`: Optional UUID string referencing `document_sources`.
  * `document_type`: Optional string (default: `"UNCLASSIFIED"`).
* **Response (HTTP 201 Created)**:
  ```json
  {
    "id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "original_filename": "patta_chitta_survey_142.pdf",
    "mime_type": "application/pdf",
    "file_size_bytes": 482910,
    "sha256_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "document_type": "UNCLASSIFIED",
    "processing_status": "UPLOADED",
    "total_pages": 1,
    "created_at": "2026-11-29T10:30:00Z"
  }
  ```
* **Errors**: `400 Bad Request` (Empty file), `415 Unsupported Media Type` (Invalid magic bytes), `409 Conflict` (Exact duplicate SHA-256 already exists).

---

### 2.2. `GET /api/v1/documents`
* **Purpose**: Paginated retrieval and multi-attribute filtering of ingested documents.
* **Authentication**: Required (Any authenticated role).
* **Query Parameters**:
  * `page` (int, default: 1): Page number.
  * `page_size` (int, default: 20, max: 100): Records per page.
  * `document_type` (string, optional): Filter by type (e.g., `PATTA_CHITTA`).
  * `status` (string, optional): Filter by `processing_status`.
  * `sha256` (string, optional): Search by exact checksum.
* **Response (HTTP 200 OK)**:
  ```json
  {
    "items": [
      {
        "id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
        "original_filename": "patta_chitta_survey_142.pdf",
        "mime_type": "application/pdf",
        "file_size_bytes": 482910,
        "sha256_hash": "e3b0c442...",
        "document_type": "PATTA_CHITTA",
        "processing_status": "VERIFIED",
        "total_pages": 2,
        "created_at": "2026-11-29T10:30:00Z"
      }
    ],
    "total": 1,
    "page": 1,
    "page_size": 20,
    "total_pages": 1
  }
  ```

---

### 2.3. `GET /api/v1/documents/{document_id}`
* **Purpose**: Fetch complete metadata and processing overview for a single document.
* **Authentication**: Required.
* **Response (HTTP 200 OK)**:
  ```json
  {
    "id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "file_number": "REV-2026-COI-0089",
    "original_filename": "patta_chitta_survey_142.pdf",
    "mime_type": "application/pdf",
    "file_size_bytes": 482910,
    "sha256_hash": "e3b0c442...",
    "document_type": "PATTA_CHITTA",
    "processing_status": "VERIFIED",
    "total_pages": 2,
    "uploaded_by_user_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    "created_at": "2026-11-29T10:30:00Z",
    "updated_at": "2026-11-29T10:35:12Z"
  }
  ```
* **Errors**: `404 Not Found`.

---

### 2.4. `GET /api/v1/documents/{document_id}/original`
* **Purpose**: Authenticated streaming download of the unaltered, bit-preserved original file.
* **Authentication**: Required (`ADMIN`, `REVENUE_OFFICER`, `AUDITOR`).
* **Response (HTTP 200 OK)**:
  * Headers: `Content-Type: application/pdf`, `Content-Disposition: attachment; filename="patta_chitta_survey_142.pdf"`.
  * Body: Raw binary octet stream.
* **Audit Enforcement**: Access triggers an automatic `ORIGINAL_ACCESSED` audit event.

---

### 2.5. `GET /api/v1/documents/{document_id}/pages`
* **Purpose**: List decomposed pages, optical dimensions, and quality assessment metrics.
* **Authentication**: Required.
* **Response (HTTP 200 OK)**:
  ```json
  {
    "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "pages": [
      {
        "id": "1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed",
        "page_number": 1,
        "width_pixels": 2480,
        "height_pixels": 3508,
        "dpi": 300,
        "blur_score": 182.4,
        "skew_angle": -0.85,
        "quality_flag": "ACCEPTABLE",
        "preview_url": "/api/v1/pages/1b9d6bcd-bbfd-4b2d-9b5d-ab8dfbbd4bed/thumbnail"
      }
    ]
  }
  ```

---

## 3. Document Processing & OCR Endpoints

### 3.1. `POST /api/v1/documents/{document_id}/process`
* **Purpose**: Dispatch background pipeline processing (decomposition, IQA, deskewing, OCR, field parsing).
* **Authentication**: Required (`REVENUE_OFFICER`, `ADMIN`).
* **Request Body**:
  ```json
  {
    "ocr_engine": "TESSERACT",
    "language": "tam+eng",
    "force_reprocess": false
  }
  ```
* **Response (HTTP 202 Accepted)**:
  ```json
  {
    "job_id": "8a0980fa-40ee-49cb-8260-1e5b87163f45",
    "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "job_type": "FULL_PIPELINE",
    "status": "QUEUED",
    "created_at": "2026-11-29T10:31:00Z"
  }
  ```

---

### 3.2. `GET /api/v1/processing/{job_id}`
* **Purpose**: Query processing progress and execution status.
* **Authentication**: Required.
* **Response (HTTP 200 OK)**:
  ```json
  {
    "job_id": "8a0980fa-40ee-49cb-8260-1e5b87163f45",
    "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "status": "PROCESSING",
    "progress_percent": 65,
    "error_message": null,
    "started_at": "2026-11-29T10:31:02Z",
    "completed_at": null
  }
  ```

---

### 3.3. `GET /api/v1/documents/{document_id}/ocr`
* **Purpose**: Retrieve full OCR tokens, text layout, and bounding boxes for all pages.
* **Authentication**: Required.
* **Response (HTTP 200 OK)**:
  ```json
  {
    "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "pages": [
      {
        "page_number": 1,
        "ocr_engine": "TESSERACT",
        "average_confidence": 88.6,
        "raw_text": "கிராமம்: காங்கேயம்பாளையம் புல எண்: 142/2B...",
        "tokens": [
          {
            "text": "142/2B",
            "confidence": 94.2,
            "bbox": [420, 810, 110, 32]
          }
        ]
      }
    ]
  }
  ```

---

## 4. Entity Extraction and Human Verification Endpoints

### 4.1. `GET /api/v1/documents/{document_id}/fields`
* **Purpose**: Retrieve structured key-value extractions, confidence scores, and verification flags.
* **Authentication**: Required.
* **Response (HTTP 200 OK)**:
  ```json
  {
    "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "fields": [
      {
        "id": "e2a05051-93fc-4e60-82c7-8676e254ba52",
        "page_number": 1,
        "field_key": "SURVEY_NUMBER",
        "raw_value": "142",
        "confidence_score": 96.5,
        "bounding_box": [420, 810, 50, 32],
        "is_verified": true,
        "verified_value": "142"
      },
      {
        "id": "f3b16162-04ad-4f71-93d8-9787f365cb63",
        "page_number": 1,
        "field_key": "SUBDIVISION",
        "raw_value": "28",
        "confidence_score": 68.0,
        "bounding_box": [475, 810, 40, 32],
        "is_verified": true,
        "verified_value": "2B"
      }
    ]
  }
  ```

---

### 4.2. `POST /api/v1/documents/{document_id}/reviews`
* **Purpose**: Submit formal human verification decisions and sign-off for a document.
* **Authentication**: Required (`REVIEWER`, `REVENUE_OFFICER`).
* **Request Body**:
  ```json
  {
    "decision": "MODIFIED_AND_ACCEPTED",
    "remarks": "Subdivision character 'B' misread as '8' by OCR; manually corrected to '2B'.",
    "field_corrections": [
      {
        "extracted_field_id": "f3b16162-04ad-4f71-93d8-9787f365cb63",
        "corrected_value": "2B"
      }
    ]
  }
  ```
* **Response (HTTP 201 Created)**:
  ```json
  {
    "review_id": "9c12a45d-7425-40de-944b-e07fc1f90ae7",
    "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "reviewer_user_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    "decision": "MODIFIED_AND_ACCEPTED",
    "reviewed_at": "2026-11-29T10:35:00Z"
  }
  ```

---

### 4.3. `PATCH /api/v1/fields/{field_id}/verification`
* **Purpose**: Fine-grained inline correction of an individual extracted field.
* **Authentication**: Required (`REVIEWER`, `REVENUE_OFFICER`).
* **Request Body**:
  ```json
  {
    "verified_value": "142/2B",
    "reason": "Corrected boundary split"
  }
  ```
* **Response (HTTP 200 OK)**: Returns updated `verified_fields` representation.

---

## 5. Search & Discovery Endpoints

### 5.1. `GET /api/v1/search`
* **Purpose**: Multi-criteria search across metadata, structured entities, and OCR full-text.
* **Authentication**: Required.
* **Query Parameters**:
  * `q` (string, optional): Full-text search term.
  * `survey_no` (string, optional): Filter by exact or partial survey number.
  * `village` (string, optional): Revenue village name.
  * `owner_name` (string, optional): Landowner or Pattadar name.
  * `status` (string, optional): Document status.
* **Response (HTTP 200 OK)**:
  ```json
  {
    "query": "142/2B",
    "total_hits": 1,
    "hits": [
      {
        "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
        "original_filename": "patta_chitta_survey_142.pdf",
        "document_type": "PATTA_CHITTA",
        "matched_field": "SURVEY_NUMBER",
        "matched_value": "142",
        "source_page": 1,
        "text_snippet": "...கிராமம் காங்கேயம்பாளையம் புல எண் <b>142/2B</b>..."
      }
    ]
  }
  ```

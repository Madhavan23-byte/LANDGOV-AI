# LandGov AI — Document API Specification
## Module 1 | Phase 3: Ingestion, Retrieval & Integrity Endpoints

---

## 1. Overview of Endpoints

All endpoints are mounted under `/api/v1/documents` and consume/return standard JSON payloads conforming to Phase 0 OpenAPI conventions, except multipart upload endpoints and binary file streaming routes.

| HTTP Method | Route | Purpose | Success Code | Error Codes |
|---|---|---|---|---|
| `POST` | `/api/v1/documents` | Upload, validate, hash, and immutably store a land document | `201 Created` | `400`, `409`, `413`, `415`, `500` |
| `GET` | `/api/v1/documents` | Paginated listing with multi-attribute filtering | `200 OK` | `422`, `500` |
| `GET` | `/api/v1/documents/{document_id}` | Detailed metadata and file artifact summary (internal paths redacted) | `200 OK` | `404`, `500` |
| `GET` | `/api/v1/documents/{document_id}/original` | Authenticated streaming download of bit-preserved original file | `200 OK` | `404`, `500` |
| `GET` | `/api/v1/documents/{document_id}/verify-integrity` | Cryptographic SHA-256 integrity verification against physical disk bytes | `200 OK` | `404`, `500` |

---

## 2. Endpoint Details

### 2.1. `POST /api/v1/documents`
* **Request Format**: `multipart/form-data`
* **Form Fields**:
  - `file`: `UploadFile` (Required) — Binary file stream (PDF, TIFF, PNG, JPEG).
  - `document_type`: `string` (Optional, default: `"UNCLASSIFIED"`) — e.g., `PATTA_CHITTA`, `FMB_SKETCH`, `SETTLEMENT_REGISTER`, `ACQUISITION_GAZETTE_SEC11`.
  - `source_id`: `UUID` (Optional) — Institutional source foreign key from `document_sources`.
  - `uploaded_by_user_id`: `UUID` (Optional) — Explicit uploader UUID (defaults to authenticated operator/admin).
* **Response (HTTP 201 Created)**:
  ```json
  {
    "id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "file_number": null,
    "original_filename": "patta_survey_142.pdf",
    "mime_type": "application/pdf",
    "file_size_bytes": 482910,
    "sha256_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "document_type": "PATTA_CHITTA",
    "processing_status": "UPLOADED",
    "total_pages": 1,
    "source_id": null,
    "uploaded_by_user_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    "created_at": "2026-11-29T10:30:00Z",
    "download_url": "http://localhost:8000/api/v1/documents/7c9e6679-7425-40de-944b-e07fc1f90ae7/original"
  }
  ```
* **Error Responses**:
  - `400 Bad Request`: Empty file or extension/signature mismatch.
  - `409 Conflict`: Duplicate SHA-256 hash already registered.
  - `413 Payload Too Large`: Upload exceeds 50 MB ceiling.
  - `415 Unsupported Media Type`: Non-allowed extension or invalid magic bytes.

---

### 2.2. `GET /api/v1/documents`
* **Query Parameters**:
  - `page` (`integer`, default: 1, `ge=1`): Current page number.
  - `page_size` (`integer`, default: 20, `ge=1`, `le=100`): Items per page.
  - `document_type` (`string`, optional): Filter by classification (case-insensitive).
  - `status` (`string`, optional): Filter by `processing_status` (e.g., `UPLOADED`, `VERIFIED`).
  - `sha256` (`string`, optional): Exact 64-character hash search.
* **Response (HTTP 200 OK)**:
  ```json
  {
    "items": [
      {
        "id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
        "file_number": null,
        "original_filename": "patta_survey_142.pdf",
        "mime_type": "application/pdf",
        "file_size_bytes": 482910,
        "sha256_hash": "e3b0c442...",
        "document_type": "PATTA_CHITTA",
        "processing_status": "UPLOADED",
        "total_pages": 1,
        "source_id": null,
        "uploaded_by_user_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
        "created_at": "2026-11-29T10:30:00Z",
        "download_url": "http://localhost:8000/api/v1/documents/7c9e6679-7425-40de-944b-e07fc1f90ae7/original"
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
* **Response (HTTP 200 OK)**:
  ```json
  {
    "id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "file_number": null,
    "original_filename": "patta_survey_142.pdf",
    "mime_type": "application/pdf",
    "file_size_bytes": 482910,
    "sha256_hash": "e3b0c442...",
    "document_type": "PATTA_CHITTA",
    "processing_status": "UPLOADED",
    "total_pages": 1,
    "district": null,
    "taluk": null,
    "village": null,
    "survey_number": null,
    "subdivision": null,
    "source_id": null,
    "uploaded_by_user_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
    "created_at": "2026-11-29T10:30:00Z",
    "updated_at": "2026-11-29T10:30:00Z",
    "files": [
      {
        "id": "d4e287a2-11c7-40b4-82a1-fa521f579124",
        "file_category": "ORIGINAL_ARCHIVE",
        "file_size_bytes": 482910,
        "sha256_hash": "e3b0c442...",
        "is_read_only": true,
        "created_at": "2026-11-29T10:30:00Z"
      }
    ],
    "download_url": "http://localhost:8000/api/v1/documents/7c9e6679-7425-40de-944b-e07fc1f90ae7/original"
  }
  ```

---

### 2.4. `GET /api/v1/documents/{document_id}/original`
* **Response (HTTP 200 OK)**:
  - `Content-Type`: Matching document MIME type (`application/pdf`, `image/tiff`, etc.)
  - `Content-Disposition`: `attachment; filename="patta_survey_142.pdf"`
  - `ETag`: `"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"`
  - `Accept-Ranges`: `bytes`
  - Body: Unaltered binary file stream.
* **Audit Tracking**: Access triggers an automatic `ORIGINAL_ACCESSED` event in `audit_logs`.

---

### 2.5. `GET /api/v1/documents/{document_id}/verify-integrity`
* **Response (HTTP 200 OK)**:
  ```json
  {
    "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
    "is_intact": true,
    "stored_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "computed_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "file_size_bytes": 482910,
    "verification_status": "VERIFIED_INTACT",
    "verified_at": "2026-11-29T12:00:00Z"
  }
  ```

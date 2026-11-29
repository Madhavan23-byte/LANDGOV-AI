# LandGov AI — Module 1 | Phase 4
## API Endpoints & Processing Job Lifecycle

---

## 1. RESTful API Specification

Phase 4 introduces endpoints for triggering decomposition, retrieving page metadata, streaming rendered page rasters, and tracking background job lifecycles.

### Endpoint Summary

| HTTP Verb | Path | Summary | Success Status |
| :--- | :--- | :--- | :---: |
| `POST` | `/api/v1/documents/{id}/decompose` | Trigger lossless page decomposition and IQA | `200 OK` |
| `GET` | `/api/v1/documents/{id}/pages` | List all decomposed pages and IQA scores | `200 OK` |
| `GET` | `/api/v1/documents/{id}/pages/{page_num}` | Retrieve single page optical details | `200 OK` |
| `GET` | `/api/v1/documents/{id}/pages/{page_num}/image` | Stream rendered 300 DPI PNG raster | `200 OK` |
| `GET` | `/api/v1/documents/{id}/jobs` | List all processing jobs for document | `200 OK` |
| `GET` | `/api/v1/processing/{job_id}` | Fetch status and diagnostics for a job | `200 OK` |

---

## 2. Endpoint Details

### 2.1 Trigger Decomposition
`POST /api/v1/documents/{document_id}/decompose`

#### Request Body
```json
{
  "dpi": 300
}
```
*Note: Default `dpi` is 300 if body is empty or omitted.*

#### Success Response (`200 OK`)
```json
{
  "job_id": "c1f7b764-7933-4df7-8025-a1cba29cf471",
  "document_id": "9b2d3c14-22b7-4c3d-b4f7-e23a4b910123",
  "job_type": "PAGE_DECOMPOSITION",
  "status": "COMPLETED",
  "progress_percent": 100,
  "error_message": null,
  "execution_metadata": {
    "page_count": 3,
    "dpi": 300,
    "duration_ms": 342,
    "quality_distribution": {
      "HIGH_QUALITY": 3
    },
    "original_sha256_verified": true
  },
  "started_at": "2026-11-29T12:00:00.123456Z",
  "completed_at": "2026-11-29T12:00:00.465456Z"
}
```

---

### 2.2 List Decomposed Pages
`GET /api/v1/documents/{document_id}/pages`

#### Success Response (`200 OK`)
```json
{
  "document_id": "9b2d3c14-22b7-4c3d-b4f7-e23a4b910123",
  "total_pages": 3,
  "pages": [
    {
      "id": "e4a5d891-1122-3344-5566-778899aabbcc",
      "document_id": "9b2d3c14-22b7-4c3d-b4f7-e23a4b910123",
      "page_number": 1,
      "width_pixels": 2480,
      "height_pixels": 3508,
      "dpi": 300,
      "blur_score": 1949.98,
      "skew_angle": 0.0,
      "quality_flag": "HIGH_QUALITY",
      "image_url": "http://localhost:8000/api/v1/documents/9b2d3c14-22b7-4c3d-b4f7-e23a4b910123/pages/1/image",
      "created_at": "2026-11-29T12:00:00.250000Z"
    }
  ]
}
```

---

### 2.3 Stream Rendered Page Raster
`GET /api/v1/documents/{document_id}/pages/{page_number}/image`

- **Response Headers**:
  - `Content-Type: image/png`
  - `Content-Disposition: inline; filename="doc_{document_id}_p{page_number}.png"`
- **Response Body**: Raw binary stream of the rendered 300 DPI PNG file.
- **Path Traversal Protection**: Paths are resolved through `StorageService.resolve_file_path()` which enforces absolute boundary checks against `storage/`.

---

## 3. Processing Job Lifecycle State Machine

Processing execution is modeled as a deterministic state machine:

```mermaid
stateDiagram-v2
    [*] --> QUEUED: Job Created (POST /decompose)
    QUEUED --> PROCESSING: Worker Begins Execution
    
    PROCESSING --> PROCESSING: Incremental Progress (10% -> 90%)
    
    PROCESSING --> COMPLETED: All Pages Rendered & Original SHA-256 Verified
    PROCESSING --> FAILED: Encrypted / Corrupt / Decompression Bomb / Error
    
    FAILED --> [*]
    COMPLETED --> [*]
```

### State Definitions

1. `QUEUED`: Job record persisted in PostgreSQL (`processing_jobs` table) with `progress_percent = 0`.
2. `PROCESSING`: Pipeline opened the source file and verified pre-processing SHA-256 integrity. Progress scales incrementally from 10% to 90% as individual pages are rendered and evaluated.
3. `COMPLETED`: All pages rendered to PNG, written to `storage/decomposed/`, IQA metrics recorded, post-processing SHA-256 verified identical, and `progress_percent = 100`.
4. `FAILED`: An unrecoverable exception occurred. The database transaction is rolled back, the error message and traceback are recorded in `processing_jobs.error_message`, and all partial page files are purged from disk.

---

## 4. Error Response Taxonomy

All endpoints adhere to the standard Phase 0 error envelope:

```json
{
  "error": {
    "code": "DOCUMENT_ENCRYPTED",
    "message": "PDF document is password-protected or encrypted: patta.pdf",
    "details": {
      "filename": "patta.pdf"
    },
    "timestamp": "2026-11-29T12:00:00.000000Z"
  }
}
```

### Phase 4 Error Codes

| Error Code | HTTP Status | Trigger Condition |
| :--- | :---: | :--- |
| `DOCUMENT_ENCRYPTED` | `400` | Uploaded PDF requires a password (`doc.is_encrypted` or `doc.needs_pass`) |
| `PROCESSING_ERROR` | `400` | Corrupt file structure, truncated stream, or unreadable frame |
| `PROCESSING_ERROR` | `400` | Decompression bomb: dimension exceeds 10,000 px or page count exceeds 500 |
| `ENTITY_NOT_FOUND` | `404` | Non-existent document ID, job ID, or page number |
| `UNSUPPORTED_MEDIA_TYPE` | `415` | Decomposition requested on non-renderable MIME type |
| `INTEGRITY_COMPROMISED` | `409` | Physical file SHA-256 altered during decomposition (tampering detected) |

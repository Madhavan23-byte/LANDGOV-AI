# LandGov AI — Database Design Specification
## Module 1: Legacy Land Document Digitization and Preservation
### Normalized PostgreSQL Relational Schema, Entity-Relationship Models, and Audit Architecture

---

## 1. Schema Design Principles & Justification

The relational database schema for Module 1 is designed in **PostgreSQL 16** adhering to third normal form (3NF) while accommodating high-throughput text search and strict evidentiary immutability.

### Core Architectural Decisions:
1. **UUIDv4 Primary Keys**: All business entities use standard UUIDv4 (`gen_random_uuid()`) primary keys to prevent enumeration attacks, enable distributed client-side ID generation where helpful, and prevent integer ID collisions during future multi-district federation.
2. **Separation of Extraction vs. Verification**: Raw machine OCR output is stored in `ocr_results` and `extracted_fields`. Human corrections and confirmations reside in `verified_fields` and `review_records`. This prevents machine hallucination from corrupting verified records.
3. **Immutable Audit Trail (`audit_logs`)**: Operates on an append-only basis. A database trigger rejects `UPDATE` and `DELETE` queries on the audit table to ensure forensic defensibility.
4. **Time & Checksum Invariants**: All timestamps are stored with timezone (`TIMESTAMPTZ`), defaulting to `NOW()`. Checksums are stored as fixed-length hexadecimal strings (`VARCHAR(64)` for SHA-256).

---

## 2. Entity-Relationship (ER) Diagram

```mermaid
erDiagram
    users ||--o{ documents : "uploads"
    users ||--o{ review_records : "reviews"
    users ||--o{ audit_logs : "triggers"
    
    document_sources ||--o{ documents : "provides"
    
    documents ||--|{ document_files : "contains"
    documents ||--|{ document_pages : "decomposes into"
    documents ||--o{ processing_jobs : "triggers"
    documents ||--o{ document_versions : "versions"
    documents ||--o{ extracted_fields : "yields"
    documents ||--o{ verified_fields : "contains"
    documents ||--o{ review_records : "reviewed in"
    
    document_pages ||--o{ ocr_results : "yields tokens"
    document_pages ||--o{ extracted_fields : "locates"
    
    extracted_fields ||--o{ verified_fields : "reconciles"
    review_records ||--|{ verified_fields : "formalizes"
    
    documents {
        uuid id PK
        varchar file_number UK
        varchar original_filename
        varchar mime_type
        bigint file_size_bytes
        varchar sha256_hash UK
        varchar document_type
        varchar processing_status
        int total_pages
        uuid source_id FK
        uuid uploaded_by_user_id FK
        timestamptz created_at
        timestamptz updated_at
    }

    document_sources {
        uuid id PK
        varchar source_name
        varchar source_type
        varchar organization_name
        text portal_url
        varchar license_type
        boolean is_active
        timestamptz created_at
    }

    document_files {
        uuid id PK
        uuid document_id FK
        varchar file_category
        text storage_path
        varchar sha256_hash
        bigint file_size_bytes
        boolean is_read_only
        timestamptz created_at
    }

    document_pages {
        uuid id PK
        uuid document_id FK
        int page_number
        int width_pixels
        int height_pixels
        int dpi
        float blur_score
        float skew_angle
        varchar quality_flag
        text raw_page_image_path
        text enhanced_image_path
        timestamptz created_at
    }

    processing_jobs {
        uuid id PK
        uuid document_id FK
        varchar job_type
        varchar status
        int progress_percent
        text error_message
        jsonb execution_metadata
        timestamptz started_at
        timestamptz completed_at
    }

    ocr_results {
        uuid id PK
        uuid page_id FK
        varchar ocr_engine
        varchar ocr_engine_version
        text extracted_raw_text
        jsonb token_bounding_boxes
        float average_confidence
        timestamptz processed_at
    }

    extracted_fields {
        uuid id PK
        uuid document_id FK
        uuid page_id FK
        varchar field_key
        text raw_field_value
        float confidence_score
        jsonb bounding_box
        varchar extractor_version
        timestamptz extracted_at
    }

    review_records {
        uuid id PK
        uuid document_id FK
        uuid reviewer_user_id FK
        varchar review_decision
        text reviewer_remarks
        timestamptz reviewed_at
    }

    verified_fields {
        uuid id PK
        uuid document_id FK
        uuid extracted_field_id FK
        uuid review_record_id FK
        varchar field_key
        text verified_value
        text previous_value
        boolean is_altered_by_human
        timestamptz verified_at
    }

    document_versions {
        uuid id PK
        uuid document_id FK
        int version_number
        varchar change_summary
        jsonb state_snapshot
        uuid created_by_user_id FK
        timestamptz created_at
    }

    users {
        uuid id PK
        varchar username UK
        varchar email UK
        varchar hashed_password
        varchar full_name
        varchar role
        varchar department
        boolean is_active
        timestamptz created_at
    }

    audit_logs {
        uuid id PK
        uuid actor_user_id FK
        varchar action
        varchar target_entity
        uuid target_entity_id
        inet ip_address
        varchar user_agent
        jsonb payload_before
        jsonb payload_after
        timestamptz created_at
    }
```

---

## 3. Comprehensive Table Specifications

### 3.1. `users`
Represents administrative, revenue, and reviewer personnel.
- `id` (UUID, PK, default `gen_random_uuid()`): Unique user ID.
- `username` (VARCHAR(64), UNIQUE, NOT NULL): Login username.
- `email` (VARCHAR(255), UNIQUE, NOT NULL): Official email.
- `hashed_password` (VARCHAR(255), NOT NULL): Argon2id / bcrypt password hash.
- `full_name` (VARCHAR(128), NOT NULL): Official employee name.
- `role` (VARCHAR(32), NOT NULL): Role (`ADMIN`, `REVENUE_OFFICER`, `REVIEWER`, `AUDITOR`).
- `department` (VARCHAR(128), NULL): Administrative revenue department name.
- `is_active` (BOOLEAN, NOT NULL, default `TRUE`): Status flag.
- `created_at` (TIMESTAMPTZ, NOT NULL, default `NOW()`).
*Indexes*: `CREATE INDEX idx_users_role ON users(role);`

### 3.2. `document_sources`
Tracks the institutional origin and provenance of documents.
- `id` (UUID, PK, default `gen_random_uuid()`).
- `source_name` (VARCHAR(128), NOT NULL): Name (e.g., "District Gazette Collection", "Village 12 Taluk Archive").
- `source_type` (VARCHAR(64), NOT NULL): (`OFFICIAL_GAZETTE`, `PHYSICAL_REGISTER`, `CITIZEN_SUBMISSION`, `OGD_PORTAL`).
- `organization_name` (VARCHAR(255), NOT NULL): Publishing agency.
- `portal_url` (TEXT, NULL): Official verified repository URL.
- `license_type` (VARCHAR(64), NOT NULL, default `'GODL_INDIA'`): License identifier.
- `is_active` (BOOLEAN, NOT NULL, default `TRUE`).
- `created_at` (TIMESTAMPTZ, NOT NULL, default `NOW()`).

### 3.3. `documents`
Master evidentiary document registry.
- `id` (UUID, PK, default `gen_random_uuid()`).
- `file_number` (VARCHAR(64), UNIQUE, NULL): Official government file/record number if present.
- `original_filename` (VARCHAR(255), NOT NULL): Name of file at upload.
- `mime_type` (VARCHAR(64), NOT NULL): Validated MIME type (`application/pdf`, `image/tiff`, etc.).
- `file_size_bytes` (BIGINT, NOT NULL): Exact size in bytes.
- `sha256_hash` (VARCHAR(64), UNIQUE, NOT NULL): Cryptographic SHA-256 digest of original bytes.
- `document_type` (VARCHAR(64), NOT NULL, default `'UNCLASSIFIED'`): (`PATTA_CHITTA`, `SETTLEMENT_REGISTER`, `FMB_SKETCH`, `ACQUISITION_GAZETTE_SEC11`, `UNCLASSIFIED`).
- `processing_status` (VARCHAR(32), NOT NULL, default `'UPLOADED'`): (`UPLOADED`, `DECOMPOSED`, `PREPROCESSED`, `OCR_COMPLETE`, `PENDING_REVIEW`, `VERIFIED`, `FAILED`).
- `total_pages` (INT, NOT NULL, default `1`).
- `source_id` (UUID, FK -> `document_sources.id`, NULL).
- `uploaded_by_user_id` (UUID, FK -> `users.id`, NOT NULL).
- `created_at` (TIMESTAMPTZ, NOT NULL, default `NOW()`).
- `updated_at` (TIMESTAMPTZ, NOT NULL, default `NOW()`).
*Indexes*:
- `CREATE INDEX idx_documents_sha256 ON documents(sha256_hash);`
- `CREATE INDEX idx_documents_status ON documents(processing_status);`
- `CREATE INDEX idx_documents_type ON documents(document_type);`

### 3.4. `document_files`
Manages file paths across storage boundaries.
- `id` (UUID, PK, default `gen_random_uuid()`).
- `document_id` (UUID, FK -> `documents.id` ON DELETE RESTRICT, NOT NULL).
- `file_category` (VARCHAR(32), NOT NULL): (`ORIGINAL_ARCHIVE`, `DECOMPOSED_PAGE`, `DERIVED_ENHANCED`, `THUMBNAIL`, `SEARCHABLE_PDF`).
- `storage_path` (TEXT, NOT NULL): Absolute internal storage filepath.
- `sha256_hash` (VARCHAR(64), NOT NULL): Hash of this specific stored artifact.
- `file_size_bytes` (BIGINT, NOT NULL).
- `is_read_only` (BOOLEAN, NOT NULL, default `TRUE`).
- `created_at` (TIMESTAMPTZ, NOT NULL, default `NOW()`).
*Indexes*: `CREATE INDEX idx_document_files_doc_id ON document_files(document_id, file_category);`

### 3.5. `document_pages`
Decomposed page details and optical quality metrics.
- `id` (UUID, PK, default `gen_random_uuid()`).
- `document_id` (UUID, FK -> `documents.id` ON DELETE CASCADE, NOT NULL).
- `page_number` (INT, NOT NULL): 1-indexed page number.
- `width_pixels` (INT, NOT NULL).
- `height_pixels` (INT, NOT NULL).
- `dpi` (INT, NOT NULL, default `300`).
- `blur_score` (FLOAT, NULL): Laplacian variance quality score.
- `skew_angle` (FLOAT, NULL): Detected skew angle in degrees.
- `quality_flag` (VARCHAR(32), NOT NULL, default `'ACCEPTABLE'`): (`ACCEPTABLE`, `LOW_RESOLUTION`, `BLURRED`, `SEVERE_SKEW`).
- `raw_page_image_path` (TEXT, NOT NULL): Path to pristine page raster.
- `enhanced_image_path` (TEXT, NULL): Path to deskewed, thresholded working image.
- `created_at` (TIMESTAMPTZ, NOT NULL, default `NOW()`).
*Constraints*: `UNIQUE(document_id, page_number)`.

### 3.6. `processing_jobs`
Asynchronous pipeline execution tracking.
- `id` (UUID, PK, default `gen_random_uuid()`).
- `document_id` (UUID, FK -> `documents.id`, NOT NULL).
- `job_type` (VARCHAR(64), NOT NULL): (`FULL_PIPELINE`, `PAGE_DECOMPOSITION`, `OCR_EXTRACTION`, `FIELD_PARSING`).
- `status` (VARCHAR(32), NOT NULL, default `'QUEUED'`): (`QUEUED`, `PROCESSING`, `COMPLETED`, `FAILED`, `CANCELLED`).
- `progress_percent` (INT, NOT NULL, default `0`).
- `error_message` (TEXT, NULL).
- `execution_metadata` (JSONB, NULL): Worker timing, memory stats, parameters.
- `started_at` (TIMESTAMPTZ, NULL).
- `completed_at` (TIMESTAMPTZ, NULL).

### 3.7. `ocr_results`
Page-level OCR engine output and bounding boxes.
- `id` (UUID, PK, default `gen_random_uuid()`).
- `page_id` (UUID, FK -> `document_pages.id` ON DELETE CASCADE, NOT NULL).
- `ocr_engine` (VARCHAR(32), NOT NULL, default `'TESSERACT'`): (`TESSERACT`, `PADDLEOCR`).
- `ocr_engine_version` (VARCHAR(32), NOT NULL): e.g., `'5.3.4'`.
- `extracted_raw_text` (TEXT, NOT NULL): Unstructured text stream.
- `token_bounding_boxes` (JSONB, NOT NULL): Array of objects `[{ "token": "...", "bbox": [x,y,w,h], "confidence": 92.5 }]`.
- `average_confidence` (FLOAT, NOT NULL): Page aggregate confidence score.
- `processed_at` (TIMESTAMPTZ, NOT NULL, default `NOW()`).
*Indexes*: `CREATE INDEX idx_ocr_results_page_id ON ocr_results(page_id);`

### 3.8. `extracted_fields`
Machine-parsed key-value entities.
- `id` (UUID, PK, default `gen_random_uuid()`).
- `document_id` (UUID, FK -> `documents.id` ON DELETE CASCADE, NOT NULL).
- `page_id` (UUID, FK -> `document_pages.id`, NOT NULL).
- `field_key` (VARCHAR(64), NOT NULL): e.g., `'SURVEY_NUMBER'`, `'SUBDIVISION'`, `'EXTENT_ACRES'`, `'PATTADAR_NAME'`.
- `raw_field_value` (TEXT, NOT NULL): Extracted string.
- `confidence_score` (FLOAT, NOT NULL): Extraction confidence ($0.0 \dots 100.0$).
- `bounding_box` (JSONB, NOT NULL): Spatial location `[x, y, w, h]`.
- `extractor_version` (VARCHAR(32), NOT NULL): Schema parser version.
- `extracted_at` (TIMESTAMPTZ, NOT NULL, default `NOW()`).
*Indexes*: `CREATE INDEX idx_extracted_fields_doc_key ON extracted_fields(document_id, field_key);`

### 3.9. `review_records`
Formal reviewer inspection and sign-off events.
- `id` (UUID, PK, default `gen_random_uuid()`).
- `document_id` (UUID, FK -> `documents.id`, NOT NULL).
- `reviewer_user_id` (UUID, FK -> `users.id`, NOT NULL).
- `review_decision` (VARCHAR(32), NOT NULL): (`ACCEPTED`, `MODIFIED_AND_ACCEPTED`, `REJECTED_UNREADABLE`).
- `reviewer_remarks` (TEXT, NULL).
- `reviewed_at` (TIMESTAMPTZ, NOT NULL, default `NOW()`).

### 3.10. `verified_fields`
Final verified land-record entities (consumable by Module 2 and Module 3).
- `id` (UUID, PK, default `gen_random_uuid()`).
- `document_id` (UUID, FK -> `documents.id`, NOT NULL).
- `extracted_field_id` (UUID, FK -> `extracted_fields.id`, NULL): Nullable if added manually.
- `review_record_id` (UUID, FK -> `review_records.id`, NOT NULL).
- `field_key` (VARCHAR(64), NOT NULL).
- `verified_value` (TEXT, NOT NULL): Verified accurate value.
- `previous_value` (TEXT, NULL): Value before manual correction.
- `is_altered_by_human` (BOOLEAN, NOT NULL, default `FALSE`).
- `verified_at` (TIMESTAMPTZ, NOT NULL, default `NOW()`).
*Indexes*: `CREATE INDEX idx_verified_fields_lookup ON verified_fields(document_id, field_key);`

### 3.11. `document_versions`
Audit snapshots capturing state transitions.
- `id` (UUID, PK, default `gen_random_uuid()`).
- `document_id` (UUID, FK -> `documents.id`, NOT NULL).
- `version_number` (INT, NOT NULL).
- `change_summary` (VARCHAR(255), NOT NULL).
- `state_snapshot` (JSONB, NOT NULL): Complete serialised JSON of all verified fields at that version.
- `created_by_user_id` (UUID, FK -> `users.id`, NOT NULL).
- `created_at` (TIMESTAMPTZ, NOT NULL, default `NOW()`).
*Constraints*: `UNIQUE(document_id, version_number)`.

### 3.12. `audit_logs`
Append-only system audit trail.
- `id` (UUID, PK, default `gen_random_uuid()`).
- `actor_user_id` (UUID, FK -> `users.id`, NULL): Nullable for system tasks.
- `action` (VARCHAR(64), NOT NULL): e.g., `'DOCUMENT_UPLOADED'`, `'FIELD_OVERRIDDEN'`, `'ORIGINAL_ACCESSED'`.
- `target_entity` (VARCHAR(64), NOT NULL): e.g., `'documents'`, `'verified_fields'`.
- `target_entity_id` (UUID, NOT NULL).
- `ip_address` (INET, NULL).
- `user_agent` (VARCHAR(255), NULL).
- `payload_before` (JSONB, NULL).
- `payload_after` (JSONB, NULL).
- `created_at` (TIMESTAMPTZ, NOT NULL, default `NOW()`).
*Indexes*:
- `CREATE INDEX idx_audit_logs_actor ON audit_logs(actor_user_id);`
- `CREATE INDEX idx_audit_logs_target ON audit_logs(target_entity, target_entity_id);`
- `CREATE INDEX idx_audit_logs_created_at ON audit_logs(created_at);`

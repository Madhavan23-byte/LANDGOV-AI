# LandGov AI — Database Schema Specification
## Module 1 | Phase 2: Relational Data Dictionary & Schema Constraints

---

## 1. Schema Architecture & Design Choices

The database schema is designed for PostgreSQL 16 using standard SQL types, foreign keys with appropriate cascading rules, check constraints for enumerated categories, and B-tree indexes optimized for high-throughput query patterns.

### Key Conventions
- **Identifiers**: Every table uses a `UUID` primary key (`gen_random_uuid()` or client-generated RFC 4122 UUIDv4).
- **Timestamps**: All timestamps use `TIMESTAMPTZ` (UTC with timezone information). `created_at` defaults to `CURRENT_TIMESTAMP`. `updated_at` defaults to `CURRENT_TIMESTAMP` with on-update trigger behavior.
- **Integrity Hashes**: SHA-256 hexadecimal digests are strictly stored as `VARCHAR(64)` for exact representation without truncation or overhead.
- **Semi-Structured Payloads**: Spatial bounding boxes, OCR tokens, version snapshots, and audit deltas utilize PostgreSQL `JSONB` for schema flexibility and efficient binary indexing.
- **Audit Logging**: The `audit_logs` table is strictly append-only. No UPDATE or DELETE foreign key cascades mutate historical audit records.

---

## 2. Table Specifications

### 2.1 Table: `users`
Identity registry for system operators, revenue officers, and reviewers.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `UUID` | `PRIMARY KEY` | Unique user identifier |
| `username` | `VARCHAR(64)` | `NOT NULL, UNIQUE` | Unique login username |
| `email` | `VARCHAR(255)` | `NOT NULL, UNIQUE` | Institutional email address |
| `hashed_password` | `VARCHAR(255)` | `NOT NULL` | Bcrypt/Argon2 password hash |
| `full_name` | `VARCHAR(128)` | `NOT NULL` | Full legal or official name |
| `role` | `VARCHAR(32)` | `NOT NULL, DEFAULT 'REVIEWER'` | RBAC role (`ADMIN`, `REVIEWER`, `REVENUE_OFFICER`, `AUDITOR`) |
| `department` | `VARCHAR(128)` | `NULLABLE` | Institutional department (e.g., "Sulur Taluk Revenue Office") |
| `is_active` | `BOOLEAN` | `NOT NULL, DEFAULT TRUE` | Active account status flag |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Account creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Last profile update timestamp |

**Indexes**:
- `ix_users_username` on `username` (`UNIQUE`)
- `ix_users_email` on `email` (`UNIQUE`)

---

### 2.2 Table: `document_sources`
Registry of statutory publications, official portals, and departmental archives.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `UUID` | `PRIMARY KEY` | Unique source identifier |
| `source_name` | `VARCHAR(128)` | `NOT NULL, UNIQUE` | Official name of publication source |
| `source_type` | `VARCHAR(64)` | `NOT NULL` | Categorization (`OFFICIAL_GAZETTE`, `PHYSICAL_REGISTER`, `DISTRICT_PORTAL`, `SURVEY_OFFICE`) |
| `organization_name` | `VARCHAR(255)` | `NOT NULL` | Responsible governmental body |
| `portal_url` | `VARCHAR(512)` | `NULLABLE` | Public portal or archive URL |
| `license_type` | `VARCHAR(64)` | `NOT NULL, DEFAULT 'GOVERNMENT_OPEN_DATA'` | Licensing or statutory access framework |
| `is_active` | `BOOLEAN` | `NOT NULL, DEFAULT TRUE` | Active intake status |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Registration timestamp |

**Indexes**:
- `ix_document_sources_source_name` on `source_name` (`UNIQUE`)

---

### 2.3 Table: `documents`
Master entity for uploaded land documents, survey identity, and processing lifecycle.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `UUID` | `PRIMARY KEY` | Unique document identifier |
| `original_filename`| `VARCHAR(255)` | `NOT NULL` | Original uploaded file name |
| `mime_type` | `VARCHAR(64)` | `NOT NULL` | Document MIME type (`application/pdf`, `image/tiff`, `image/jpeg`, `image/png`) |
| `file_size_bytes` | `BIGINT` | `NOT NULL` | Raw file size in bytes |
| `sha256_hash` | `VARCHAR(64)` | `NOT NULL, UNIQUE` | Cryptographic SHA-256 checksum for deduplication and provenance |
| `document_type` | `VARCHAR(64)` | `NOT NULL, DEFAULT 'UNKNOWN'` | Document classification (`PATTA_CHITTA`, `FMB_SKETCH`, `SALE_DEED`, `GAZETTE_NOTIFICATION`, `A_REGISTER`) |
| `processing_status`| `VARCHAR(32)` | `NOT NULL, DEFAULT 'UPLOADED'` | State machine stage (`UPLOADED`, `PREPROCESSED`, `OCR_EXTRACTED`, `NEEDS_REVIEW`, `VERIFIED`, `REJECTED`, `FAILED`) |
| `district` | `VARCHAR(64)` | `NULLABLE` | District jurisdiction (e.g., "Coimbatore") |
| `taluk` | `VARCHAR(64)` | `NULLABLE` | Taluk jurisdiction (e.g., "Sulur") |
| `village` | `VARCHAR(64)` | `NULLABLE` | Revenue village jurisdiction (e.g., "Kangayampalayam") |
| `survey_number` | `VARCHAR(64)` | `NULLABLE` | Primary survey number |
| `subdivision` | `VARCHAR(32)` | `NULLABLE` | Land parcel subdivision (e.g., "2B") |
| `total_pages` | `INTEGER` | `NOT NULL, DEFAULT 1` | Total page count |
| `source_id` | `UUID` | `FOREIGN KEY (document_sources.id) ON DELETE SET NULL` | Provenance source reference |
| `uploaded_by_user_id`| `UUID` | `FOREIGN KEY (users.id) ON DELETE RESTRICT` | Uploader reference |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Upload timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Last modification timestamp |

**Indexes**:
- `ix_documents_sha256_hash` on `sha256_hash` (`UNIQUE`)
- `ix_documents_document_type` on `document_type`
- `ix_documents_processing_status` on `processing_status`
- `ix_documents_district_taluk_village` on `(district, taluk, village)`
- `ix_documents_survey_subdivision` on `(survey_number, subdivision)`

---

### 2.4 Table: `document_files`
Storage tracking for multi-tier file artifacts across preprocessing and archival tiers.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `UUID` | `PRIMARY KEY` | Unique file artifact identifier |
| `document_id` | `UUID` | `NOT NULL, FOREIGN KEY (documents.id) ON DELETE CASCADE` | Parent document reference |
| `file_category` | `VARCHAR(64)` | `NOT NULL` | Artifact tier (`ORIGINAL_ARCHIVE`, `DECOMPOSED_PAGE`, `DERIVED_ENHANCED`, `THUMBNAIL`, `REVIEW_PACKAGE`) |
| `storage_path` | `VARCHAR(512)` | `NOT NULL` | Storage filesystem or object path |
| `sha256_hash` | `VARCHAR(64)` | `NOT NULL` | Checksum of artifact |
| `file_size_bytes` | `BIGINT` | `NOT NULL` | Artifact size in bytes |
| `is_read_only` | `BOOLEAN` | `NOT NULL, DEFAULT TRUE` | Write-protection flag |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |

**Indexes**:
- `ix_document_files_document_id` on `document_id`
- `ix_document_files_category` on `file_category`

---

### 2.5 Table: `document_pages`
Page-level image metrics, dimensional properties, and Image Quality Assessment (IQA).

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `UUID` | `PRIMARY KEY` | Unique page identifier |
| `document_id` | `UUID` | `NOT NULL, FOREIGN KEY (documents.id) ON DELETE CASCADE` | Parent document reference |
| `page_number` | `INTEGER` | `NOT NULL` | 1-based page sequence number |
| `width_pixels` | `INTEGER` | `NOT NULL` | Image pixel width |
| `height_pixels` | `INTEGER` | `NOT NULL` | Image pixel height |
| `dpi` | `INTEGER` | `NOT NULL, DEFAULT 300` | Resolved or estimated resolution |
| `blur_score` | `FLOAT` | `NULLABLE` | Laplacian variance metric for sharpness |
| `skew_angle` | `FLOAT` | `NULLABLE` | Detected skew in degrees |
| `quality_flag` | `VARCHAR(32)` | `NOT NULL, DEFAULT 'ACCEPTABLE'` | Quality assessment (`HIGH_QUALITY`, `ACCEPTABLE`, `DEGRADED`, `UNREADABLE`) |
| `raw_page_image_path`| `VARCHAR(512)`| `NOT NULL` | Path to page decomposition image |
| `enhanced_page_image_path`| `VARCHAR(512)`| `NULLABLE` | Path to deskewed/binarized image |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |

**Indexes & Constraints**:
- `uq_document_pages_doc_page` on `(document_id, page_number)` (`UNIQUE`)
- `ix_document_pages_document_id` on `document_id`

---

### 2.6 Table: `processing_jobs`
Asynchronous pipeline execution, status tracking, and error diagnostics.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `UUID` | `PRIMARY KEY` | Unique execution job identifier |
| `document_id` | `UUID` | `NOT NULL, FOREIGN KEY (documents.id) ON DELETE CASCADE` | Associated document |
| `job_type` | `VARCHAR(64)` | `NOT NULL` | Pipeline stage (`DECOMPOSITION`, `PREPROCESSING`, `OCR_EXTRACTION`, `FIELD_PARSING`, `FULL_INGESTION`) |
| `status` | `VARCHAR(32)` | `NOT NULL, DEFAULT 'PENDING'` | Lifecycle state (`PENDING`, `IN_PROGRESS`, `COMPLETED`, `FAILED`, `CANCELLED`) |
| `started_at` | `TIMESTAMPTZ` | `NULLABLE` | Job dispatch timestamp |
| `completed_at` | `TIMESTAMPTZ` | `NULLABLE` | Job finish timestamp |
| `error_message` | `TEXT` | `NULLABLE` | Traceback or failure diagnostic |
| `progress_percent`| `INTEGER` | `NOT NULL, DEFAULT 0` | Progress indicator (0 to 100) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Job enqueue timestamp |

**Indexes**:
- `ix_processing_jobs_document_id` on `document_id`
- `ix_processing_jobs_status` on `status`

---

### 2.7 Table: `ocr_results`
Engine-level raw text output and token-level spatial coordinates.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `UUID` | `PRIMARY KEY` | Unique OCR result identifier |
| `page_id` | `UUID` | `NOT NULL, FOREIGN KEY (document_pages.id) ON DELETE CASCADE` | Associated page |
| `ocr_engine` | `VARCHAR(64)` | `NOT NULL` | OCR engine utilized (`PADDLEOCR`, `TESSERACT`, `EASYOCR`, `BILINGUAL_COMBINED`) |
| `ocr_engine_version`| `VARCHAR(32)` | `NOT NULL` | Engine release version |
| `extracted_raw_text`| `TEXT` | `NOT NULL` | Full raw text output from engine |
| `token_bounding_boxes`| `JSONB` | `NOT NULL, DEFAULT '[]'` | Token-level bounding boxes `[{"token": "...", "bbox": [x, y, w, h], "confidence": 95.0}]` |
| `average_confidence`| `FLOAT` | `NOT NULL, DEFAULT 0.0` | Global page confidence percentage (0-100) |
| `execution_time_ms` | `INTEGER` | `NULLABLE` | Execution duration in milliseconds |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Extraction timestamp |

**Indexes**:
- `ix_ocr_results_page_id` on `page_id`
- `ix_ocr_results_engine` on `ocr_engine`

---

### 2.8 Table: `extracted_fields`
Machine-extracted land record fields with spatial coordinates and confidence ratings.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `UUID` | `PRIMARY KEY` | Unique extracted field identifier |
| `document_id` | `UUID` | `NOT NULL, FOREIGN KEY (documents.id) ON DELETE CASCADE` | Associated document |
| `page_id` | `UUID` | `NOT NULL, FOREIGN KEY (document_pages.id) ON DELETE CASCADE` | Associated page of extraction |
| `field_key` | `VARCHAR(64)` | `NOT NULL` | Canonical field key (`DISTRICT`, `TALUK`, `VILLAGE`, `SURVEY_NUMBER`, `SUBDIVISION`, `PATTA_NUMBER`, `OWNER_NAME`, `EXTENT_HECTARES`, `LAND_CLASSIFICATION`) |
| `raw_field_value` | `TEXT` | `NOT NULL` | Raw machine-extracted string value |
| `confidence_score` | `FLOAT` | `NOT NULL` | Extraction confidence (0.0 to 100.0) |
| `bounding_box` | `JSONB` | `NULLABLE` | Spatial coordinates `{"bbox": [x, y, w, h]}` on page |
| `extractor_version`| `VARCHAR(32)` | `NOT NULL, DEFAULT '1.0.0'` | Model or parser version |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Extraction timestamp |

**Indexes**:
- `ix_extracted_fields_document_id` on `document_id`
- `ix_extracted_fields_field_key` on `field_key`
- `ix_extracted_fields_doc_key` on `(document_id, field_key)`

---

### 2.9 Table: `review_records`
Formal verification decisions, reviewer identity, and audit sign-off remarks.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `UUID` | `PRIMARY KEY` | Unique review session identifier |
| `document_id` | `UUID` | `NOT NULL, FOREIGN KEY (documents.id) ON DELETE CASCADE` | Associated document |
| `reviewer_user_id` | `UUID` | `NOT NULL, FOREIGN KEY (users.id) ON DELETE RESTRICT` | Verifying reviewer reference |
| `review_decision` | `VARCHAR(32)` | `NOT NULL` | Formal decision (`ACCEPTED`, `MODIFIED_AND_ACCEPTED`, `REJECTED_UNREADABLE`, `ESCALATED_DISPUTED`) |
| `reviewer_remarks` | `TEXT` | `NULLABLE` | Official notes or correction justification |
| `reviewed_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Verification sign-off timestamp |

**Indexes**:
- `ix_review_records_document_id` on `document_id`
- `ix_review_records_reviewer` on `reviewer_user_id`

---

### 2.10 Table: `verified_fields`
Canonical verified field values reflecting human review and corrections.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `UUID` | `PRIMARY KEY` | Unique verified field identifier |
| `document_id` | `UUID` | `NOT NULL, FOREIGN KEY (documents.id) ON DELETE CASCADE` | Associated document |
| `extracted_field_id`| `UUID` | `NULLABLE, FOREIGN KEY (extracted_fields.id) ON DELETE SET NULL` | Source extraction reference |
| `review_record_id` | `UUID` | `NOT NULL, FOREIGN KEY (review_records.id) ON DELETE CASCADE` | Verifying review reference |
| `field_key` | `VARCHAR(64)` | `NOT NULL` | Canonical field key |
| `verified_value` | `TEXT` | `NOT NULL` | Final human-verified value |
| `previous_value` | `TEXT` | `NULLABLE` | Value prior to human alteration |
| `is_altered_by_human`| `BOOLEAN` | `NOT NULL, DEFAULT FALSE` | Flag indicating manual correction |
| `verified_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Verification timestamp |

**Indexes & Constraints**:
- `uq_verified_fields_doc_key` on `(document_id, field_key)` (`UNIQUE`)
- `ix_verified_fields_document_id` on `document_id`
- `ix_verified_fields_field_key` on `field_key`

---

### 2.11 Table: `document_versions`
Historical state snapshots providing immutable audit checkpoints.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `UUID` | `PRIMARY KEY` | Unique snapshot identifier |
| `document_id` | `UUID` | `NOT NULL, FOREIGN KEY (documents.id) ON DELETE CASCADE` | Associated document |
| `version_number` | `INTEGER` | `NOT NULL` | Sequential version index (1, 2, 3...) |
| `change_summary` | `TEXT` | `NOT NULL` | High-level summary of state alteration |
| `state_snapshot` | `JSONB` | `NOT NULL` | Complete verified field state snapshot at version cut |
| `created_by_user_id`| `UUID` | `NOT NULL, FOREIGN KEY (users.id) ON DELETE RESTRICT` | Sign-off actor reference |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Snapshot timestamp |

**Indexes & Constraints**:
- `uq_document_versions_doc_version` on `(document_id, version_number)` (`UNIQUE`)
- `ix_document_versions_document_id` on `document_id`

---

### 2.12 Table: `audit_logs`
Append-only legal evidence log capturing mutations and administrative access.

| Column | Type | Constraints | Description |
|--------|------|-------------|-------------|
| `id` | `UUID` | `PRIMARY KEY` | Unique audit event identifier |
| `actor_user_id` | `UUID` | `NULLABLE, FOREIGN KEY (users.id) ON DELETE SET NULL` | Triggering actor |
| `action` | `VARCHAR(64)` | `NOT NULL` | Event action (`DOCUMENT_UPLOADED`, `ORIGINAL_ACCESSED`, `FIELD_VERIFIED`, `DOCUMENT_EXPORTED`, `STATUS_CHANGED`) |
| `target_entity` | `VARCHAR(64)` | `NOT NULL` | Target table or domain entity |
| `target_entity_id` | `UUID` | `NULLABLE` | Target primary key UUID |
| `ip_address` | `VARCHAR(45)` | `NULLABLE` | Client IPv4 or IPv6 address |
| `user_agent` | `VARCHAR(255)` | `NULLABLE` | Client HTTP User-Agent string |
| `payload_before` | `JSONB` | `NULLABLE` | State prior to modification |
| `payload_after` | `JSONB` | `NULLABLE` | State following modification |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Immutably generated event timestamp |

**Indexes**:
- `ix_audit_logs_action` on `action`
- `ix_audit_logs_actor` on `actor_user_id`
- `ix_audit_logs_target` on `(target_entity, target_entity_id)`
- `ix_audit_logs_created_at` on `created_at`

# Module 1: Database Schema & Migration Guide

This document details the PostgreSQL 16+ relational schema, SQLAlchemy 2.0 (asyncio) object relational mapping, Alembic migration history, database seeding protocols, and rollback procedures for **LandGov AI Module 1**.

---

## 1. Database Architecture & Design Standards

The persistence layer is engineered with strict adherence to enterprise data governance and evidentiary preservation:
1. **PostgreSQL 16+ Native Engine**: Leverages native PostgreSQL `UUID` primary keys (`gen_random_uuid()`), JSONB columns for flexible candidate storage, and GIN/GiST indexes for fast full-text searching across multilingual transcripts.
2. **Asynchronous Connection Pooling**: Managed via `create_async_engine` and `async_sessionmaker` utilizing the high-performance `asyncpg` driver.
3. **Transaction Isolation**: FastAPI endpoints wrap operations in explicit atomic transactions (`get_db_session` dependency) with automatic rollback upon unhandled exceptions.
4. **Optimistic Version Locking**: The `documents` table carries an integer `version` incremented on review submission to prevent concurrent sign-off conflicts.

---

## 2. Relational Entity-Relationship Model (Mermaid ERD)

```mermaid
erDiagram
    DOCUMENT_SOURCES ||--o{ DOCUMENTS : "ingests from"
    USERS ||--o{ DOCUMENTS : "uploads / owns"
    USERS ||--o{ REVIEW_RECORDS : "conducts review"
    USERS ||--o{ AUDIT_LOGS : "acts in"

    DOCUMENTS ||--|{ DOCUMENT_FILES : "persists bit-level"
    DOCUMENTS ||--|{ DOCUMENT_PAGES : "decomposes into"
    DOCUMENTS ||--o{ PROCESSING_JOBS : "tracks pipeline"
    DOCUMENTS ||--o{ OCR_RESULTS : "transcribed by"
    DOCUMENTS ||--o{ EXTRACTED_FIELDS : "parsed into"
    DOCUMENTS ||--o{ REVIEW_RECORDS : "formally reviewed"
    DOCUMENTS ||--o{ VERIFIED_FIELDS : "authoritative certified"
    DOCUMENTS ||--o{ DOCUMENT_TAGS : "categorized by"
    DOCUMENTS ||--o{ AUDIT_LOGS : "audited"

    DOCUMENT_PAGES ||--o{ OCR_RESULTS : "page OCR"
    DOCUMENT_PAGES ||--o{ EXTRACTED_FIELDS : "page field origin"
    OCR_RESULTS ||--o{ OCR_WORDS : "contains tokens"
    EXTRACTED_FIELDS ||--o| VERIFIED_FIELDS : "human verified"
    REVIEW_RECORDS ||--o{ VERIFIED_FIELDS : "signs off"

    TAGS ||--o{ DOCUMENT_TAGS : "applies to"

    DOCUMENTS {
        uuid id PK
        string original_filename
        string document_type
        string processing_status
        string sha256_hash
        int version
        uuid uploaded_by_user_id FK
        timestamp created_at
        timestamp updated_at
    }

    USERS {
        uuid id PK
        string username UK
        string email UK
        string hashed_password
        string role
        string department
        bool is_active
        bool must_change_password
        timestamp created_at
    }

    DOCUMENT_PAGES {
        uuid id PK
        uuid document_id FK
        int page_number
        int width_pixels
        int height_pixels
        int dpi
        float blur_score
        float skew_angle
        string quality_flag
        string raw_image_path
        string enhanced_image_path
    }

    VERIFIED_FIELDS {
        uuid id PK
        uuid document_id FK
        uuid extracted_field_id FK
        uuid review_record_id FK
        string field_key
        string verified_value
        string previous_value
        bool is_altered_by_human
        timestamp verified_at
    }
```

---

## 3. Core Table Inventory

| Table Name | Model Class | Primary Purpose |
| :--- | :--- | :--- |
| `document_sources` | `DocumentSource` | Authoritative registry of institutional issuing portals (e.g. e-Services Tamil Nadu, Bhulekh UP). |
| `users` | `User` | Institutional operator accounts, PBKDF2 password hashes, RBAC roles, and forced-rotation flags. |
| `documents` | `Document` | Master land document metadata, processing status, cryptographic SHA-256 digest, and version. |
| `document_files` | `DocumentFile` | Physical storage tracking for original master PDFs, decomposed images, and derived rasters. |
| `document_pages` | `DocumentPage` | Page-level optical measurements, 300 DPI geometry, IQA metrics (blur, skew, brightness, contrast). |
| `processing_jobs` | `ProcessingJob` | Execution tracking for background decomposition, enhancement, OCR, and extraction jobs. |
| `ocr_results` | `OCRResult` | Page-level OCR transcription text, language detected, average confidence score, and engine used. |
| `ocr_words` | `OCRWord` | Word and token-level spatial coordinates `[x, y, w, h]` and per-word confidence percentages. |
| `extracted_fields` | `ExtractedField` | Machine-extracted candidate land entities, extraction rules, spatial bounding boxes, and candidates. |
| `review_records` | `ReviewRecord` | Formal document-level sign-offs, revenue officer decisions (`ACCEPTED`, `REJECTED`), and remarks. |
| `verified_fields` | `VerifiedField` | Authoritative certified fields confirmed or corrected by human reviewers (`is_altered_by_human`). |
| `tags` | `Tag` | Custom and institutional organizational categorization labels. |
| `document_tags` | `DocumentTag` | Many-to-many relationship mapping tags to documents with tagging officer audit metadata. |
| `audit_logs` | `AuditLog` | Cryptographically verifiable immutable trail recording all uploads, reviews, overrides, and downloads. |

---

## 4. Alembic Migration History & Tree

All schema transformations are tracked under `backend/migrations/versions/`:

```
[Base: Empty DB]
       │
       ▼ (Revision: 26d4a09cc7d0)
"create_module_1_land_document_tables"
  - Creates 12 core tables: document_sources, users, documents, document_files,
    document_pages, processing_jobs, ocr_results, ocr_words, extracted_fields,
    review_records, verified_fields, audit_logs.
  - Establishes foreign keys, unique constraints, and B-Tree indexes.
       │
       ▼ (Revision: e7b3910c5a21)
"create_document_tags_and_search_indexes"
  - Creates tags and document_tags tables.
  - Adds PostgreSQL GIN full-text search indexes on OCR transcripts and extracted values.
       │
       ▼ (Revision: 8f2c3a1b4d5e — HEAD)
"add_must_change_password_to_users"
  - Adds must_change_password: bool (default=False, nullable=False) column to users table.
  - Hardens institutional credential bootstrapping and forced first-login rotation.
```

---

## 5. Migration Execution & Maintenance Runbook

### Upgrading to Latest Head:
```bash
cd backend
alembic upgrade head
```

### Checking Current Migration Version:
```bash
alembic current
# Expected: 8f2c3a1b4d5e (head)
```

### Rolling Back a Migration:
```bash
# Roll back one step
alembic downgrade -1

# Roll back to clean baseline
alembic downgrade base
```

---

## 6. Institutional Seeding Protocol (`seed_initial_data`)

During application bootstrap (`lifespan` in `app/main.py`), `seed_initial_data` executes in `app/database/init_db.py`:
1. **Document Sources**: Seeds statutory data portals (e-Services Tamil Nadu, Bhulekh Uttar Pradesh, Meebhoomi Andhra Pradesh, Land Records Karnataka).
2. **Institutional Users**:
   - Four core role accounts are provisioned: `admin` (`ADMIN`), `revenue_officer` (`REVENUE_OFFICER`), `reviewer` (`REVIEWER`), `auditor` (`AUDITOR`).
   - Passwords are **never hardcoded**. In production, independent random passwords are generated using `secrets.token_urlsafe(20)` (or loaded from environment variables `INITIAL_<ROLE>_PASSWORD`).
   - Every seeded institutional account has `must_change_password = True` set in the database, blocking normal API usage until password rotation is performed via `POST /api/v1/auth/change-password`.

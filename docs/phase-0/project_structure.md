# LandGov AI — Project Folder Structure Specification
## Module 1: Legacy Land Document Digitization and Preservation
### Repository Layout, Packaging Standards, and Clean Architectural Boundaries

---

## 1. Architectural Layout Principles

The LandGov AI codebase follows a **Clean, Modular Monolithic Python layout**:
1. **Separation of Presentation, Domain Logic, and Storage**:
   - `api/`: Lightweight FastAPI routers handling HTTP status codes, request decoding, and response serialization.
   - `services/`: Pure business logic and pipeline orchestration (zero HTTP request/response dependencies).
   - `repositories/`: Database query logic and SQLAlchemy transaction management.
   - `models/`: SQLAlchemy 2.0 ORM entity definitions.
   - `schemas/`: Pydantic v2 data validation schemas.
2. **Specialized Document AI Processing Packages**:
   - `processing/`: PDF decomposition, image quality assessment (IQA), and OpenCV preprocessing.
   - `ocr/`: OCR engine adapters (Tesseract, PaddleOCR) and token normalizers.
   - `extraction/`: Revenue schema parsers, regex extractors, and table parsers.
   - `verification/`: Human-in-the-loop (HITL) review logic, diff calculations, and versioning.
   - `search/`: PostgreSQL full-text search indexing and query builder.
3. **Dedicated Storage Subsystem**:
   - `/storage/` resides outside the Python package root, strictly organized into read-only originals and derived assets.

---

## 2. Complete Repository Directory Tree

```
LandGov-AI/
├── .gitignore                          # Standard Python, virtualenv, IDE, and storage ignore rules
├── README.md                           # Master Project Documentation & Quickstart
│
├── backend/
│   ├── alembic.ini                     # Alembic database migration configuration
│   ├── requirements.txt                # Pinned production Python dependencies
│   ├── requirements-dev.txt            # Development and testing dependencies (pytest, httpx, ruff)
│   ├── pytest.ini                      # Pytest runner configuration
│   ├── .env.example                    # Template environment variables (safe placeholders only)
│   ├── README.md                       # Backend-specific architecture and setup guide
│   │
│   ├── app/
│   │   ├── __init__.py                 # Application package marker
│   │   ├── main.py                     # FastAPI application factory, lifespan, and middleware registration
│   │   │
│   │   ├── api/
│   │   │   ├── __init__.py
│   │   │   ├── deps.py                 # Dependency injection (DB session, current user, permissions)
│   │   │   └── v1/
│   │   │       ├── __init__.py
│   │   │       ├── router.py           # Master v1 router aggregating endpoint sub-routers
│   │   │       └── endpoints/
│   │   │           ├── __init__.py
│   │   │           ├── health.py       # Liveness, readiness, and DB connectivity checks
│   │   │           ├── documents.py    # Document upload, metadata, original file streaming
│   │   │           ├── pages.py        # Decomposed page inspection and thumbnail delivery
│   │   │           ├── processing.py   # Pipeline triggering and job status polling
│   │   │           ├── ocr.py          # Raw OCR token and bounding box retrieval
│   │   │           ├── extraction.py   # Structured key-value fields and tables
│   │   │           ├── verification.py # Human review submission and field corrections
│   │   │           └── search.py       # Full-text and metadata search endpoints
│   │   │
│   │   ├── core/
│   │   │   ├── __init__.py
│   │   │   ├── config.py               # Pydantic Settings (ENV loading, validation, defaults)
│   │   │   ├── logging.py              # Centralized structured logging configuration
│   │   │   ├── exceptions.py           # Domain exceptions and standardized HTTP error handlers
│   │   │   └── security.py             # Password hashing (Argon2id/bcrypt), JWT token creation/decoding
│   │   │
│   │   ├── database/
│   │   │   ├── __init__.py
│   │   │   ├── base.py                 # SQLAlchemy declarative Base and model registry
│   │   │   ├── session.py              # Async / Sync engine factory and session maker
│   │   │   └── init_db.py              # Seed initial admin user and default document sources
│   │   │
│   │   ├── models/
│   │   │   ├── __init__.py             # Exports all SQLAlchemy models for Alembic auto-discovery
│   │   │   ├── user.py                 # User and Role models
│   │   │   ├── document.py             # Document, DocumentSource, and DocumentFile models
│   │   │   ├── page.py                 # DocumentPage model
│   │   │   ├── job.py                  # ProcessingJob model
│   │   │   ├── ocr.py                  # OCRResult model
│   │   │   ├── field.py                # ExtractedField and VerifiedField models
│   │   │   ├── review.py               # ReviewRecord and DocumentVersion models
│   │   │   └── audit.py                # AuditLog model
│   │   │
│   │   ├── schemas/
│   │   │   ├── __init__.py
│   │   │   ├── common.py               # Shared Pydantic schemas (Pagination, ErrorResponse)
│   │   │   ├── document.py             # DocumentCreate, DocumentResponse, DocumentFilter
│   │   │   ├── page.py                 # PageResponse, PageQualityMetrics
│   │   │   ├── job.py                  # JobCreate, JobResponse
│   │   │   ├── ocr.py                  # OCRToken, OCRPageResponse
│   │   │   ├── extraction.py           # ExtractedFieldResponse, RevenueTableResponse
│   │   │   ├── verification.py         # ReviewSubmission, FieldCorrectionRequest
│   │   │   └── search.py               # SearchQuery, SearchResultHit
│   │   │
│   │   ├── repositories/
│   │   │   ├── __init__.py
│   │   │   ├── base.py                 # Generic CRUD repository base class
│   │   │   ├── document_repo.py        # Document entity queries and status mutations
│   │   │   ├── page_repo.py            # Page and quality metrics queries
│   │   │   ├── field_repo.py           # Extracted and verified field queries
│   │   │   └── audit_repo.py           # Append-only audit log persistence
│   │   │
│   │   ├── services/
│   │   │   ├── __init__.py
│   │   │   ├── document_service.py     # Document ingestion, SHA-256 verification, metadata
│   │   │   ├── storage_service.py      # Multi-tier disk storage manager (read-only enforcement)
│   │   │   ├── processing_service.py   # Job queue dispatcher and lifecycle state machine
│   │   │   └── verification_service.py # Human review application, diff calculation, versioning
│   │   │
│   │   ├── processing/
│   │   │   ├── __init__.py
│   │   │   ├── decomposer.py           # PyMuPDF PDF parsing and page image rasterization
│   │   │   ├── iqa.py                  # OpenCV Laplacian variance (blur) and skew analysis
│   │   │   └── preprocessor.py         # OpenCV deskewing, thresholding, and noise removal
│   │   │
│   │   ├── ocr/
│   │   │   ├── __init__.py
│   │   │   ├── base.py                 # Abstract base class for OCR engine adapters
│   │   │   ├── tesseract_adapter.py    # Tesseract 5.x wrapper (Tamil, English, Hindi)
│   │   │   └── token_normalizer.py     # Bounding box coordinate and confidence normalizer
│   │   │
│   │   ├── extraction/
│   │   │   ├── __init__.py
│   │   │   ├── regex_patterns.py       # Compiled regular expressions for Survey No, Extent, etc.
│   │   │   ├── revenue_parser.py       # State-specific revenue layout parser (Patta/Chitta)
│   │   │   └── table_extractor.py      # Grid line detector and table cell reconstructor
│   │   │
│   │   └── search/
│   │       ├── __init__.py
│   │       └── query_builder.py        # PostgreSQL tsvector full-text query builder
│   │
│   ├── migrations/
│   │   ├── env.py                      # Alembic migration environment integrating SQLAlchemy metadata
│   │   ├── script.py.mako              # Migration file template
│   │   └── versions/                   # Versioned migration revision scripts
│   │
│   └── tests/
│       ├── __init__.py
│       ├── conftest.py                 # Pytest fixtures (test database, test client, mock files)
│       ├── unit/
│       │   ├── test_config.py          # Configuration loading and rejection tests
│       │   ├── test_hash.py            # SHA-256 computation and integrity tests
│       │   └── test_preprocessor.py    # OpenCV deskew and filter tests
│       ├── integration/
│       │   ├── test_health.py          # Health check and database connectivity tests
│       │   ├── test_documents_api.py   # Ingestion, validation, and retrieval API tests
│       │   └── test_verification.py    # Human review submission and audit log tests
│       └── fixtures/
│           └── sample_patta.pdf        # Synthetic, unencumbered demonstration test file
│
├── frontend/                           # Planned Phase 10 Web Application (React + Vite + Tailwind)
│   ├── package.json
│   ├── vite.config.ts
│   └── src/
│
├── storage/                            # Physical storage directory (gitignored, read-only originals)
│   ├── originals/
│   ├── decomposed/
│   ├── derived/
│   ├── thumbnails/
│   └── archival/
│
└── docs/                               # Comprehensive project documentation suite
    ├── phase-0/                        # Complete Phase 0 Architecture Blueprint (11 files)
    ├── phase-1/                        # Phase 1 Implementation Reports
    └── user_manual/                    # Future user manuals and deployment guidelines
```

---

## 3. Packaging and Dependency Isolation

1. **Python Virtual Environment**:
   - Environment folder `.venv/` strictly isolated at project root.
   - Pinned via `requirements.txt` with exact hashes or semantic version pins (`==`).
2. **Exclusion Invariants (`.gitignore`)**:
   - Virtual environments: `.venv/`, `env/`, `venv/`.
   - Python caches: `__pycache__/`, `*.pyc`, `*.pyo`.
   - Local configurations: `.env`.
   - Testing artifacts: `.pytest_cache/`, `.coverage`, `htmlcov/`.
   - Storage payloads: `storage/originals/*`, `storage/derived/*`, `storage/decomposed/*` (preserving `.gitkeep`).
   - IDE artifacts: `.vscode/`, `.idea/`.

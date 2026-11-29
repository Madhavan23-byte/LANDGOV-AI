# LandGov AI — Development Roadmap & Execution Plan
## Module 1: Legacy Land Document Digitization and Preservation
### 13-Phase Engineering Breakdown, Milestone Gates, Dependencies, and Workload Distribution

---

## 1. Roadmap Overview & Timeline Context

This roadmap establishes the 13 implementation phases for **Module 1 (Legacy Land Document Digitization and Preservation)** within the broader six-month development timeline of the entire **LandGov AI** platform.

- **Total Platform Timeline**: 6 months (approx. 24 weeks) covering Modules 1 through 7.
- **Module 1 Target Allocation**: Weeks 1 through 8 (approx. 2 months), establishing the foundational document preservation, processing, and OCR intelligence on which subsequent modules depend.
- **Engineering Resources**:
  - **Student 1 (Computer Science & Engineering - CSE)**: Backend architecture, database infrastructure, API design, security, storage management, and frontend integration.
  - **Student 2 (Artificial Intelligence & Data Science - AI & DS)**: Image processing, OpenCV preprocessing pipelines, OCR engine benchmarking, layout detection, regex/heuristic entity extraction, and evaluation metrics.

```mermaid
flowchart TD
    subgraph TrackA["Track 1: Architectural & Ingestion Foundations (Weeks 1 - 3)"]
        direction LR
        P0["Phase 0: Research & Architecture"] --> P1["Phase 1: Environment & Backend Foundation"]
        P1 --> P2["Phase 2: Database Design & Document Mgmt"]
        P2 --> P3["Phase 3: Document Upload & File Preservation"]
    end

    subgraph TrackB["Track 2: Optical Decomposition & Enhancement (Weeks 4 - 5)"]
        direction LR
        P4["Phase 4: PDF Processing & Image Quality"] --> P5["Phase 5: Image Preprocessing Pipeline"]
    end

    subgraph TrackC["Track 3: Extraction & Verification Intelligence (Weeks 6 - 7)"]
        direction LR
        P6["Phase 6: OCR Engine Integration"] --> P7["Phase 7: Structured Information Extraction"]
        P7 --> P8["Phase 8: Human Verification & Review Queue"]
        P8 --> P9["Phase 9: Full-Text Search & Archival PDF/A"]
    end

    subgraph TrackD["Track 4: Delivery, Hardening & Evaluation (Week 8)"]
        direction LR
        P10["Phase 10: Frontend Integration (React)"] --> P11["Phase 11: Security & Evaluation"]
        P11 --> P12["Phase 12: Final Integration & Demonstration"]
    end

    TrackA --> TrackB --> TrackC --> TrackD
```

---

## 2. Detailed 13-Phase Specification

### Phase 0: Requirements, Research and Architecture
* **Objectives**: Define requirements, research official data sources, evaluate open-source OCR engines, specify database schema, design API contracts, perform risk assessment, and establish the Phase 0 blueprint.
* **Key Tasks**: Author 11 formal specification documents; model normalized PostgreSQL schema; design OpenAPI endpoints; evaluate Tesseract vs. PaddleOCR.
* **Deliverables**: Complete `docs/phase-0/` directory containing all 11 specification files.
* **Dependencies**: None.
* **Acceptance Criteria**: All 11 documents created, internally consistent, validated Mermaid diagrams, zero code or database mutations.
* **Estimated Effort**: 10 days (Completed).

---

### Phase 1: Project Environment and Backend Foundation
* **Objectives**: Initialize clean Python-first backend foundation using FastAPI, Pydantic, SQLAlchemy 2.0, Alembic, and PostgreSQL.
* **Key Tasks**: Setup virtual environment (`.venv`), configure Pydantic Settings (`config.py`), establish centralized logging, implement application factory (`main.py`), configure CORS, create health check endpoints (`/health`, `/health/database`), write automated tests via pytest and HTTPX.
* **Deliverables**: Working FastAPI skeleton, `app/core/`, `app/api/v1/endpoints/health.py`, `pytest.ini`, passing automated test suite.
* **Dependencies**: Approved Phase 0 specification.
* **Acceptance Criteria**: Backend starts with `uvicorn`; `/api/v1/health` returns HTTP 200; `/api/v1/health/database` verifies DB connectivity; test suite passes 100%.
* **Estimated Effort**: 5 days (CSE: 70%, AI & DS: 30%).

---

### Phase 2: Database Design and Document Management
* **Objectives**: Implement the approved normalized PostgreSQL schema via SQLAlchemy models and generate initial Alembic migrations.
* **Key Tasks**: Define models in `app/models/` (`User`, `Document`, `DocumentSource`, `DocumentFile`, `DocumentPage`, `ProcessingJob`, `OCRResult`, `ExtractedField`, `VerifiedField`, `ReviewRecord`, `AuditLog`); configure Alembic migrations; create database seed scripts (`init_db.py`).
* **Deliverables**: SQLAlchemy ORM classes, initial migration revision script, database initialization utility.
* **Dependencies**: Phase 1 foundation.
* **Acceptance Criteria**: Alembic applies migrations cleanly to a fresh PostgreSQL instance; tables, constraints, foreign keys, and indexes match Phase 0 specifications.
* **Estimated Effort**: 6 days (CSE: 80%, AI & DS: 20%).

---

### Phase 3: Document Upload and Original Preservation
* **Objectives**: Implement secure multipart document ingestion, streaming SHA-256 calculation, and write-protected immutable storage.
* **Key Tasks**: Create `POST /api/v1/documents` endpoint; integrate `python-magic` MIME type validation; implement streaming SHA-256 hashing; create `storage_service.py` to enforce `chmod 0400` read-only storage in `/storage/originals/`.
* **Deliverables**: `app/api/v1/endpoints/documents.py`, `app/services/storage_service.py`, unit/integration tests for upload validation.
* **Dependencies**: Phase 2 database models.
* **Acceptance Criteria**: Multi-format uploads (PDF/TIFF/PNG/JPEG) succeed; raw bytes bit-preserved on disk; SHA-256 stored in DB matches disk file; duplicate uploads detected.
* **Estimated Effort**: 6 days (CSE: 70%, AI & DS: 30%).

---

### Phase 4: PDF Processing and Image Quality Assessment
* **Objectives**: Implement lossless page decomposition via PyMuPDF and optical Image Quality Assessment (IQA) via OpenCV.
* **Key Tasks**: Build `decomposer.py` to split multi-page PDFs into 300 DPI PNG rasters in `/storage/decomposed/`; build `iqa.py` computing Laplacian variance blur scores and Radon skew angles; update `document_pages` records.
* **Deliverables**: `app/processing/decomposer.py`, `app/processing/iqa.py`, `GET /api/v1/documents/{id}/pages` endpoint.
* **Dependencies**: Phase 3 file preservation.
* **Acceptance Criteria**: Multi-page PDF extracts correct page count; blur and skew scores accurately identify degraded test samples.
* **Estimated Effort**: 6 days (AI & DS: 70%, CSE: 30%).

---

### Phase 5: Image Preprocessing Pipeline
* **Objectives**: Build a non-destructive image enhancement pipeline generating optimized working rasters for the OCR engine.
* **Key Tasks**: Implement automated deskewing (affine transformation by $-\theta$); apply adaptive Gaussian/Otsu thresholding; apply morphological noise removal; save derived images strictly to `/storage/derived/`.
* **Deliverables**: `app/processing/preprocessor.py`, test suite comparing raw vs. enhanced image contrast.
* **Dependencies**: Phase 4 decomposed pages.
* **Acceptance Criteria**: Original decomposed images remain unaltered; enhanced images saved to `/storage/derived/`; preprocessed rasters show visibly improved text separation.
* **Estimated Effort**: 6 days (AI & DS: 80%, CSE: 20%).

---

### Phase 6: OCR Engine Integration
* **Objectives**: Integrate and benchmark local open-source OCR engines (Tesseract 5.x / PaddleOCR) supporting English and Indic scripts.
* **Key Tasks**: Implement `tesseract_adapter.py` with multi-language packs (`tam+eng+hin`); parse hOCR/TSV output to extract word tokens, bounding boxes, and confidence scores; persist into `ocr_results` table.
* **Deliverables**: `app/ocr/tesseract_adapter.py`, `app/ocr/token_normalizer.py`, `GET /api/v1/documents/{id}/ocr` endpoint.
* **Dependencies**: Phase 5 preprocessed rasters.
* **Acceptance Criteria**: OCR extracts tokens with $> 85\%$ accuracy on clean test gazettes; token coordinates and confidence scores correctly saved in database.
* **Estimated Effort**: 7 days (AI & DS: 70%, CSE: 30%).

---

### Phase 7: Structured Information Extraction
* **Objectives**: Parse revenue-specific entities (Survey Number, Subdivision, Extent, Pattadar Names, Village, Taluk) from raw OCR tokens.
* **Key Tasks**: Build `regex_patterns.py` for Tamil Nadu and Central revenue schemas; implement table structure reconstruction; extract key-value pairs into `extracted_fields`.
* **Deliverables**: `app/extraction/revenue_parser.py`, `app/extraction/table_extractor.py`, `GET /api/v1/documents/{id}/fields` endpoint.
* **Dependencies**: Phase 6 OCR output.
* **Acceptance Criteria**: Key fields successfully extracted from benchmark Patta/Chitta documents; missing or low-confidence fields explicitly tagged as `UNREADABLE`, never hallucinated.
* **Estimated Effort**: 6 days (AI & DS: 80%, CSE: 20%).

---

### Phase 8: Human Verification and Review System
* **Objectives**: Implement the Human-in-the-Loop (HITL) review workflow, side-by-side verification, and immutable versioning.
* **Key Tasks**: Create `POST /api/v1/documents/{id}/reviews` and `PATCH /api/v1/fields/{id}/verification` endpoints; implement version snapshot creation in `document_versions`; enforce audit logging of all field edits.
* **Deliverables**: `app/services/verification_service.py`, review endpoints, field diff calculator.
* **Dependencies**: Phase 7 extracted fields.
* **Acceptance Criteria**: Reviewer can confirm or correct fields; system preserves original OCR value alongside corrected value; version history reflects changes with reviewer ID.
* **Estimated Effort**: 6 days (CSE: 75%, AI & DS: 25%).

---

### Phase 9: Search and Document Organization
* **Objectives**: Implement full-text and metadata search capabilities across the land document archive and generate searchable archival PDFs.
* **Key Tasks**: Setup PostgreSQL `tsvector` / `GIN` indexing on OCR text; create `GET /api/v1/search` with composable filters; implement searchable PDF generator combining original page rasters with invisible OCR text layer.
* **Deliverables**: `app/search/query_builder.py`, search endpoints, PDF/A generator.
* **Dependencies**: Phase 8 verified documents.
* **Acceptance Criteria**: Full-text queries return matching documents and snippets in $< 500$ ms; generated PDF text is selectable and searchable in standard PDF viewers.
* **Estimated Effort**: 6 days (CSE: 60%, AI & DS: 40%).

---

### Phase 10: Frontend Development and Integration
* **Objectives**: Build a lightweight, responsive React web interface for document upload, review queue, and side-by-side bounding box verification.
* **Key Tasks**: Initialize React 18 + Vite + Tailwind CSS frontend; implement upload widget with SHA-256 verification indicator; build canvas-based document viewer highlighting bounding boxes; build review queue.
* **Deliverables**: `frontend/` codebase, interactive verification UI.
* **Dependencies**: Phase 1 through 9 API endpoints.
* **Acceptance Criteria**: Web UI connects to FastAPI backend; allows user to upload a document, view decomposed pages, inspect bounding boxes, and submit field corrections.
* **Estimated Effort**: 7 days (CSE: 70%, AI & DS: 30%).

---

### Phase 11: Security, Testing and Research Evaluation
* **Objectives**: Harden the application against vulnerabilities, expand automated test coverage, and conduct research accuracy evaluations.
* **Key Tasks**: Perform security penetration checks (path traversal, malicious PDFs, oversized payloads); enforce audit trail trigger locks; evaluate Character Error Rate (CER), Word Error Rate (WER), and field extraction precision/recall.
* **Deliverables**: Automated test suite with $\ge 85\%$ coverage, formal research evaluation report.
* **Dependencies**: Phase 10 frontend and backend integration.
* **Acceptance Criteria**: Zero critical security vulnerabilities; test suite passes completely; empirical CER/WER metrics documented.
* **Estimated Effort**: 6 days (CSE: 50%, AI & DS: 50%).

---

### Phase 12: Final Integration, Documentation and Demonstration
* **Objectives**: Complete end-to-end integration, compile comprehensive documentation, and prepare the Module 1 demonstration package.
* **Key Tasks**: Author user manual and deployment instructions; prepare demonstration dataset of verified public gazettes and synthetic Patta records; record demonstration walkthrough video.
* **Deliverables**: Module 1 Final Report, demonstration package, user documentation.
* **Dependencies**: Phase 11 hardening.
* **Acceptance Criteria**: System executes cleanly from a fresh checkout; demonstration dataset demonstrates end-to-end workflow; ready for Phase 1 of Module 2.
* **Estimated Effort**: 5 days (CSE: 50%, AI & DS: 50%).

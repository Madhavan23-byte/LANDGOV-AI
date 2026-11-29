# LandGov AI — Module 1 | Phase 4
## PDF Processing & Image Quality Assessment

---

## 1. Executive Summary

Phase 4 delivers the automated page decomposition and non-destructive Image Quality Assessment (IQA) pipeline for **LandGov AI** — Python-First Integrated Land Record Digitization and Acquisition Intelligence Platform for India.

This phase bridges document archival (Phase 3) with downstream optical character recognition (Phase 6), transforming multi-page legal documents (PDFs, multi-frame TIFFs, scanned PNGs/JPEGs) into discrete, high-resolution 300 DPI raster representations while systematically assessing optical and geometric quality parameters.

### Core Architecture & Preservation Principles Enforced

1. **Strict Immutability of Original Files (FR-001, FR-003)**:
   - Original legal archives in `storage/originals/` are treated as read-only legal evidence.
   - Decomposition processes read the original bitstream without modifying bytes or timestamps.
   - The SHA-256 digest of the physical file is verified before processing begins and verified again after all pages are rendered. If any byte alters, the transaction aborts with `IntegrityCompromisedError`.
2. **Derived Storage Tier Isolation (FR-004)**:
   - All rendered page rasters are stored strictly under the derived tier: `storage/decomposed/{document_id}/page_{page_number}.png`.
   - Never mixed with original files (`storage/originals/`) or upload buffers (`storage/temp/`).
3. **Lossless Multi-Page Decomposition (FR-005)**:
   - Multi-page PDFs are decomposed into crisp rasters using PyMuPDF (`fitz`) at a configurable resolution (default 300 DPI per Indic OCR best practices).
   - Multi-frame TIFF and image formats are unpacked losslessly via Pillow.
4. **Non-Destructive Image Quality Assessment (FR-006)**:
   - Every rendered page raster is evaluated on-the-fly for focus sharpness (Laplacian variance), geometric skew angle (ink contour analysis), brightness, and contrast.
   - Quality classification categorizes pages into deterministic buckets: `HIGH_QUALITY`, `ACCEPTABLE`, `LOW_RESOLUTION`, `BLURRED`, `SEVERE_SKEW`, and `UNREADABLE`.
   - Optical metrics are recorded in PostgreSQL (`document_pages` table) without altering pixel values (deskewing and binarization are strictly deferred to Phase 5).
5. **Robust Job Lifecycle & Error Handling**:
   - Every decomposition task is tracked via `ProcessingJob` (`QUEUED` $\to$ `PROCESSING` $\to$ `COMPLETED` / `FAILED`).
   - Partial processing failures trigger immediate atomic cleanup of rendered rasters, preventing orphan files on disk.
   - Password-protected/encrypted files are rejected with `DocumentEncryptedError` (RSK-002).
   - Oversized documents or decompression bombs ($W, H > 10,000$ px or $> 500$ pages) are halted with `FileProcessingError` (RSK-003).

---

## 2. Architecture Overview

```mermaid
flowchart TD
    Client["Client / API Consumer"] -->|POST /api/v1/documents/{id}/decompose| DecompAPI["Decompose Endpoint"]
    
    subgraph "Processing Service & Integrity Checks"
        DecompAPI --> InitJob["Create ProcessingJob (QUEUED -> PROCESSING)"]
        InitJob --> PreCheck["Verify Original SHA-256 (Pre-decomposition)"]
        PreCheck --> Parse["DocumentDecomposer Engine"]
    end

    subgraph "Decomposition Engine"
        Parse -->|PDF| PyMuPDF["PyMuPDF (fitz) Matrix(300/72, 300/72)"]
        Parse -->|TIFF/PNG/JPEG| Pillow["Pillow (Frame Iterator)"]
        PyMuPDF --> Safety{"Dimension & Page Limits OK?"}
        Pillow --> Safety
        Safety -->|Exceeds 10k px or 500 pgs| BombAbort["Abort: FileProcessingError"]
        Safety -->|Encrypted PDF| EncAbort["Abort: DocumentEncryptedError"]
        Safety -->|Valid| Rasterize["Generate 300 DPI PNG Rasters"]
    end

    subgraph "Optical Quality Assessment (IQA)"
        Rasterize --> IQA["ImageQualityAssessor"]
        IQA --> Blur["Blur: cv2.Laplacian Variance"]
        IQA --> Skew["Skew: cv2.findNonZero + minAreaRect"]
        IQA --> Illum["Brightness & Contrast: mean & std"]
        IQA --> Classify["Classify: HIGH_QUALITY / ACCEPTABLE / BLURRED / SEVERE_SKEW / UNREADABLE"]
    end

    subgraph "Persistence & Finalization"
        Classify --> SaveDisk["Save storage/decomposed/{doc_id}/page_{n}.png"]
        SaveDisk --> PostCheck["Verify Original SHA-256 (Post-decomposition)"]
        PostCheck --> DBCommit["Commit DocumentPage + DocumentFile + Job COMPLETED"]
        BombAbort --> AtomicCleanup["Clean Partial Files + Mark Job FAILED"]
        EncAbort --> AtomicCleanup
    end
```

---

## 3. Technology Stack & Dependencies

- **Web Framework**: FastAPI 0.115.6 + Starlette
- **PDF Rendering Engine**: `PyMuPDF` (`fitz`) 1.25.1
- **Computer Vision & IQA**: `opencv-python-headless` 4.10.0.84 + `numpy` 2.2.5
- **Image Processing**: `Pillow` 11.0.0
- **Database Engine**: PostgreSQL 16 (`postgresql+asyncpg`)
- **ORM & Models**: SQLAlchemy 2.0.36 (`Document`, `DocumentFile`, `DocumentPage`, `ProcessingJob`)
- **Runtime**: Python 3.12.10
- **Test Suite**: Pytest 8.3.4 (80 passed tests) + `pytest-asyncio`
- **Code Quality**: Ruff 0.8+ (Zero lint errors, 100% formatted)

---

## 4. Phase 4 Documentation Index

The complete Phase 4 technical documentation suite consists of:

1. [README.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-4/README.md) — Phase overview, architecture, and index (this document).
2. [processing_pipeline.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-4/processing_pipeline.md) — Decomposition architecture, PyMuPDF matrix scaling, Pillow multi-frame unpacking, and resource limits.
3. [image_quality_assessment.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-4/image_quality_assessment.md) — Optical metrics, mathematical definitions, OpenCV algorithms, and classification taxonomy.
4. [api_and_job_lifecycle.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-4/api_and_job_lifecycle.md) — RESTful endpoints, request/response schemas, lifecycle transitions, and error handling.
5. [testing_report.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-4/testing_report.md) — Pytest test coverage report, unit tests, integration tests, and verification matrix.

---

## 5. Scope Boundary Compliance

In strict accordance with project boundaries:
- **No Image Enhancement (Phase 5)**: Deskewing transformations, Otsu/adaptive binarization, Sauvola local thresholding, morphological closing, and background illumination flattening remain deferred to Phase 5.
- **No OCR Execution (Phase 6)**: PaddleOCR, Tesseract, text bounding box generation, and Indic transliteration remain deferred to Phase 6.
- **No Structured Extraction or Web UI (Phase 7+)**: Revenue field extraction, confidence scoring, reconciliation, and frontend UI remain scheduled for later phases.
- **All Previous Work Preserved**: Phase 0 blueprints, Phase 1 backend foundations, Phase 2 data models, and Phase 3 upload pipelines remain completely intact.

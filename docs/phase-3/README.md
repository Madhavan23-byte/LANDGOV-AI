# LandGov AI — Module 1 | Phase 3
## Document Upload & Original Preservation

---

## 1. Executive Summary

Phase 3 implements the secure document ingestion, cryptographic verification, and physical archival foundation for **LandGov AI** — Python-First Integrated Land Record Digitization and Acquisition Intelligence Platform for India.

This phase bridges the relational data models established in Phase 2 with a hardened physical storage subsystem, enforcing statutory evidence preservation standards for Indian land records (e.g., Patta/Chitta, FMB sketches, Gazette notifications).

### Core Preservation Mandates Enforced
1. **Absolute Immutability**: Uploaded original files are placed into dedicated storage (`storage/originals/`) and immediately marked read-only (`chmod 0444`). Originals are never overwritten, modified, or deleted by subsequent OCR or enhancement operations.
2. **Physical Tier Separation**: Original archives are strictly segregated from temporary staging buffers (`storage/temp/`) and downstream computer vision outputs (`storage/derived/`).
3. **Atomic Finalization & Zero-Orphan Ingestion**: All incoming uploads stream directly into isolated temporary files. Promotion to the original archive occurs only after full byte-stream validation, SHA-256 calculation, and database transaction commit. If a database error occurs, temporary and finalized files are atomically cleaned up, leaving zero orphan files on disk.
4. **Cryptographic Provenance**: Exact 64-character SHA-256 hashes are calculated on-the-fly during streaming. Duplicate document uploads are detected in $O(1)$ time and rejected with HTTP 409 Conflict.
5. **No Raw Bytes in Git or Database**: File bytes reside strictly on disk; Git tracks only structure and code via `.gitignore`, and PostgreSQL stores only metadata, hashes, and internal storage keys.
6. **Information Redaction**: Internal filesystem paths are never returned to clients or exposed across API responses.

---

## 2. Architecture Overview

```mermaid
flowchart TD
    Client["Client / Revenue Officer"] -->|multipart/form-data| API["POST /api/v1/documents"]
    
    subgraph "Validation & Streaming Subsystem"
        API --> Val["Magic Bytes & Extension Validation"]
        Val -->|Valid (PDF/TIFF/PNG/JPEG)| Stream["Streaming File Writer & SHA-256 Hasher"]
        Stream -->|Stream 64KB Chunks| TempFile["storage/temp/upload_{uuid}.tmp"]
        Stream -->|Exceeds 50MB| AbortSize["413 Payload Too Large + Atomic Unlink"]
    end

    subgraph "Deduplication & Transaction"
        Stream --> DupCheck{"SHA-256 Exists in DB?"}
        DupCheck -->|Yes| Conflict["409 Conflict + Atomic Unlink"]
        DupCheck -->|No| AtomicMove["Atomic Move (shutil.move)"]
        AtomicMove --> Originals["storage/originals/{document_id}.ext (Read-Only)"]
        AtomicMove --> DBInsert["PostgreSQL Transaction (Document + DocumentFile + AuditLog)"]
        DBInsert -->|DB Failure| Rollback["Atomic File Cleanup + DB Rollback"]
        DBInsert -->|Success| Response["201 Created (with Download URL)"]
    end
```

---

## 3. Technology Stack & Environment

- **Web Framework**: FastAPI 0.115.6 + Starlette
- **Multipart Parsing**: `python-multipart` 0.0.20
- **Database Engine**: PostgreSQL 16 (`postgresql+asyncpg`)
- **ORM & Models**: SQLAlchemy 2.0.36 (`Document`, `DocumentFile`, `AuditLog`)
- **Runtime**: Python 3.12.10
- **Test Suite**: Pytest 8.3.4 (62 passed tests) + `pytest-asyncio`
- **Linter**: Ruff 0.8+ (All checks passed)

---

## 4. Phase 3 Deliverables Directory

The documentation suite for Phase 3 includes:

1. [README.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-3/README.md) — Phase overview, architecture, and index (this file).
2. [upload_api.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-3/upload_api.md) — RESTful API contracts, schemas, headers, query parameters, and error models.
3. [storage_architecture.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-3/storage_architecture.md) — Physical storage design, streaming mechanics, atomic promotion, and path traversal guards.
4. [preservation_and_integrity.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-3/preservation_and_integrity.md) — Immutability protocols, duplicate detection, and cryptographic integrity verification.
5. [security_and_validation.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-3/security_and_validation.md) — Threat mitigation matrix (RSK-001 to RSK-006), magic byte signatures, and audit event tracking.
6. [testing_report.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-3/testing_report.md) — Comprehensive test execution report, isolation patterns, and code quality audits.

---

## 5. Scope Boundary Compliance

In strict adherence to project boundaries:
- **No OCR Execution**: OCR processing pipelines (PaddleOCR, Tesseract) remain deferred to Phase 4.
- **No Image Enhancement**: OpenCV deskewing, binarization, and contrast adjustments belong to Phase 4.
- **No Frontend**: Web user interfaces and visual viewers belong to later phases.
- **Preserved Work**: All Phase 0 architectural blueprints, Phase 1 backend foundations, and Phase 2 database models remain 100% intact.

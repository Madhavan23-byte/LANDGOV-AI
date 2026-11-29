# LandGov AI — Module 1 | Phase 2
## Database Design & Document Management

---

## 1. Executive Summary

Phase 2 of Module 1 establishes the complete relational data persistence architecture for **LandGov AI** — Python-First Integrated Land Record Digitization and Acquisition Intelligence Platform for India.

This phase translates the conceptual and logical database schemas defined in Phase 0 (`docs/phase-0/database_design.md`) into fully operational SQLAlchemy 2.0 asynchronous ORM models, an automated Alembic migration pipeline, asynchronous data access repositories, and comprehensive constraint verification test suites against PostgreSQL 16.

### Core Architectural Principles Maintained
1. **Immutable Ground Truth**: Raw document files and original OCR extractions are treated as immutable legal evidence. Verified corrections and annotations are captured in separate audit-logged structures without overwriting primary machine outputs.
2. **Strict Dual Field Representation**: Complete separation between machine-extracted fields (`ExtractedField`) and human-verified fields (`VerifiedField`).
3. **Multi-Tier File Artifact Tracking**: Distinct tracking for original uploaded files, decomposed page images, derived preprocessed files, and review exports.
4. **Enterprise Auditability**: Append-only audit logs capturing actor, action, network IP, user agent, timestamps, and before/after JSON payloads.
5. **UUIDv4 Primary Keys**: Non-sequential globally unique identifiers across all domain entities, eliminating enumeration vulnerabilities and supporting distributed scaling.
6. **Statutory Data Governance**: Modeling institutional sources (e.g., eGazette, OGD, DoLR) and compliance with statutory record retention.

---

## 2. Implemented Schema Overview

The Phase 2 schema comprises 12 interconnected relational tables managed via PostgreSQL 16:

| # | Entity / Table | Model Class | Primary Purpose |
|---|----------------|-------------|-----------------|
| 1 | `users` | `User` | Authentication, RBAC (ADMIN, REVIEWER, REVENUE_OFFICER, AUDITOR), and institutional department context |
| 2 | `document_sources` | `DocumentSource` | Registry of institutional source portals, gazette offices, and licensing frameworks |
| 3 | `documents` | `Document` | Central record for land documents, survey identity, status tracking, and file integrity (SHA-256) |
| 4 | `document_files` | `DocumentFile` | Multi-tier file storage registry (original archives, decomposed pages, derived enhanced files) |
| 5 | `document_pages` | `DocumentPage` | Page-level decomposition metrics (dimensions, DPI, blur score, skew angle, quality flag) |
| 6 | `processing_jobs` | `ProcessingJob` | Asynchronous pipeline execution tracking, stage progression, and failure handling |
| 7 | `ocr_results` | `OCRResult` | Engine-specific raw text and bounding-box token extractions (Tesseract, PaddleOCR, EasyOCR) |
| 8 | `extracted_fields` | `ExtractedField` | Machine-extracted key-value pairs with spatial coordinates and confidence scores |
| 9 | `verified_fields` | `VerifiedField` | Human-verified canonical field values linked to formal review decisions |
| 10 | `review_records` | `ReviewRecord` | Formal verification decisions, reviewer identity, and audit sign-off remarks |
| 11 | `document_versions` | `DocumentVersion` | Versioned state snapshots providing historical auditability across reconciliation iterations |
| 12 | `audit_logs` | `AuditLog` | Tamper-evident append-only audit trail capturing security-sensitive actions and data mutations |

---

## 3. Technology Stack & Environment

- **Database Engine**: PostgreSQL 16.x (`postgresql+asyncpg`)
- **ORM**: SQLAlchemy 2.0 (fully asynchronous with mapped types `Mapped[...]` and `mapped_column`)
- **Migration Engine**: Alembic 1.14+ (asynchronous execution using `async_engine_from_config`)
- **Runtime**: Python 3.12.10
- **Linter & Formatter**: Ruff 0.8+
- **Test Runner**: Pytest 8.3+ with `pytest-asyncio`

---

## 4. Phase 2 Deliverables Directory

The documentation suite for Phase 2 includes:

1. [README.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-2/README.md) — Phase overview, architecture, and index (this file).
2. [database_schema.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-2/database_schema.md) — Detailed table definitions, data types, constraints, and indexes.
3. [models_and_relationships.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-2/models_and_relationships.md) — SQLAlchemy 2.0 ORM class structures, foreign keys, and relationship mappings.
4. [migration_guide.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-2/migration_guide.md) — Alembic migration workflow, commands, and schema revision details.
5. [testing_report.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-2/testing_report.md) — Pytest suite execution results, constraint validations, and code quality audits.

---

## 5. Scope Boundary Compliance

In strict adherence to Phase 2 guidelines:
- **No Document Upload Endpoints**: Multipart upload processing, file streaming, and storage directory provisioning belong to Phase 3.
- **No OCR Execution**: OCR engine execution (PaddleOCR, Tesseract) and computer vision pipelines belong to Phase 3 & 4.
- **No Preprocessing Code**: OpenCV deskewing, binarization, and image enhancement belong to Phase 3.
- **No Frontend**: User interfaces, web components, and frontend state management belong to later phases.
- **No Database Resets**: Existing schema structures are upgraded through clean, forward-only Alembic migrations.

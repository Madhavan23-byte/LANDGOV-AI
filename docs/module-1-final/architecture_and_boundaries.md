# Module 1: Final Architecture & Module Boundaries

This document provides the definitive architectural specification for **Module 1 (Legacy Land Document Digitization and Preservation)** of LandGov AI, detailing the multi-tier design, processing pipeline state machine, physical storage boundary isolation, and interface contracts for downstream modules (Modules 2–7).

---

## 1. High-Level Architectural Pattern

LandGov AI Module 1 is implemented as a **modular monolith** with clean separation of concerns across presentation, API gateway, domain processing, and persistence layers:

```
[Presentation Tier]        React 18 + TypeScript + Vite + Tailwind CSS
          │
          ▼ (HTTP/REST via JSON + Multi-Part Streaming)
[API Gateway Tier]         FastAPI (v1 Routes, JWT Auth, Login Rate Limiting, RBAC)
          │
          ▼ (Domain Services & Async Ingestion)
[Processing Tier]          PyMuPDF (Decomposition) + OpenCV (Enhancement) + Tesseract (OCR)
          │
          ├──────────────────────────────┐
          ▼                              ▼
[Persistence Tier]             [Storage Tier]
PostgreSQL 16+ (Async SQLAlchemy) Physical File Hierarchy (Immutability / WORM)
```

---

## 2. Processing State Machine

Every statutory land document ingested into LandGov AI progresses through an explicit, auditable state machine:

```mermaid
stateDiagram-v2
    [*] --> UPLOADED: POST /api/v1/documents
    UPLOADED --> DECOMPOSING: Dispatch Decompose Job
    DECOMPOSING --> DECOMPOSED: 300 DPI Render & IQA Passed
    DECOMPOSING --> FAILED: Parse / Decryption Error

    DECOMPOSED --> PREPROCESSING: POST /documents/{id}/pages/{n}/enhance
    PREPROCESSING --> PREPROCESSED: OpenCV Filter & CLAHE Done

    PREPROCESSED --> OCR_PROCESSING: POST /documents/{id}/ocr
    DECOMPOSED --> OCR_PROCESSING: Bypass Enhancement (if recommended)
    OCR_PROCESSING --> OCR_COMPLETED: Spatial Tokens & Bounding Boxes Stored

    OCR_COMPLETED --> EXTRACTING: POST /documents/{id}/extract-fields
    EXTRACTING --> PENDING_REVIEW: Rule-Based Extracted Fields Saved

    PENDING_REVIEW --> IN_REVIEW: Reviewer Inspects Queue / Inline Patch
    IN_REVIEW --> VERIFIED: Revenue Officer ACCEPTED Sign-Off
    IN_REVIEW --> REJECTED: Revenue Officer REJECTED Sign-Off
    IN_REVIEW --> PENDING_REVIEW: Clarification Requested

    VERIFIED --> [*]: Authoritative Lineage Ready for Module 2
    REJECTED --> [*]: Archived in Rejection Audit Register
    FAILED --> [*]: Operator Alerted
```

### State Definitions:
1. `UPLOADED`: Bit-preserved original written to `storage/originals/` and SHA-256 digest computed; database record created.
2. `DECOMPOSED`: Multi-page container separated into 300 DPI PNG rasters under `storage/decomposed/` with Image Quality Assessment (IQA: blur, skew, brightness, contrast) computed.
3. `PREPROCESSED`: OpenCV image enhancement applied (bilateral filter, illumination flattening, CLAHE, Hough deskewing) and saved to `storage/enhanced/`.
4. `OCR_COMPLETED`: OCR engine executed, storing line/word bounding boxes, confidence scores, and raw transcript text in `ocr_results`.
5. `EXTRACTED`: Structured information extraction executed, storing candidate land record entities (Survey Number, Patta, Extent, Owner, District, Taluk, Village) in `extracted_fields`.
6. `PENDING_REVIEW`: Document routed to institutional verification queue. Machine values marked unverified.
7. `VERIFIED`: Revenue Officer formal sign-off executed (`ACCEPTED` or `MODIFIED_AND_ACCEPTED`), generating immutable `verified_fields` and locking document version.
8. `REJECTED`: Document formally rejected due to evidentiary tampering, corrupted scan, or statutory non-compliance.

---

## 3. Physical Storage Hierarchy & Legal Evidence Preservation

To fulfill statutory admissibility requirements under **Section 65B of the Indian Evidence Act, 1872** and **Section 63 of the Bharatiya Sakshya Adhiniyam, 2023**, the physical filesystem strictly enforces isolation across four tiers:

```
storage/
├── originals/          # Permanent Bit-Preserved Master Uploads (WORM)
│   └── {document_id}/
│       └── master_original.pdf
├── decomposed/         # 300 DPI Derived Page Rasters
│   └── {document_id}/
│       ├── page_1.png
│       └── page_2.png
├── enhanced/           # OpenCV Preprocessed & Derived Page Rasters
│   └── {document_id}/
│       ├── page_1_enhanced.png
│       └── page_2_enhanced.png
└── temp/               # Ephemeral Upload Chunk Staging (Auto-Purged)
```

### Statutory Preservation Rules:
1. **Zero Modification to Originals**: Files in `storage/originals/` are write-once, read-many (WORM). They are never opened for modification, deskewing, or in-place overwrite.
2. **Cryptographic Fingerprint**: The SHA-256 digest computed during stream upload is recorded in the `documents` table and validated on demand via `GET /api/v1/documents/{id}/verify-integrity`.
3. **Internal Path Masking**: Storage disk paths are never exposed over API responses; API consumers interact exclusively with abstract UUID endpoints.
4. **Access Restriction**: Direct download of bit-preserved original master files is permitted only to `ADMIN`, `REVENUE_OFFICER`, and `AUDITOR` roles. Operators with the `REVIEWER` role are strictly restricted to decomposed or enhanced imagery.

---

## 4. Downstream Module Contracts (Modules 2–7)

Module 1 serves as the sole data supplier for downstream intelligence modules:

```mermaid
flowchart LR
    M1["Module 1<br>(Digitization & Verification)"]
    M2["Module 2<br>(Title Verification & Lineage)"]
    M3["Module 3<br>(GIS Cadastral Intelligence)"]
    M4["Module 4<br>(Acquisition Workflow)"]
    M5["Module 5<br>(Delay Estimation)"]
    M6["Module 6<br>(Explainable Alerts)"]
    M7["Module 7<br>(Admin & Interoperability)"]

    M1 -- "VerifiedField (is_verified=true)" --> M2
    M1 -- "Survey Coordinates & Extent" --> M3
    M1 -- "Verified Document Packages" --> M4
    M4 -- "Historical Processing Latency" --> M5
    M2 & M3 & M4 -- "Discrepancy Vectors" --> M6
    M1 -- "Audit Logs & Section 65B Certs" --> M7
```

### Interface Contract Specifications:

#### 1. Contract with Module 2 (Title Verification & Reconciliation)
- **Rule**: Module 2 **MUST NEVER** consume raw OCR text or unverified machine extractions (`extracted_fields` where `is_verified: false`).
- **Input Boundary**: Module 2 reads exclusively from the `verified_fields` relational table where `is_altered_by_human` is tracked and the parent document has `processing_status = 'VERIFIED'`.
- **Primary Keys Supplied**: `document_id`, `survey_number`, `subdivision`, `owner_name`, `extent`, `village`, `taluk`, `district`.

#### 2. Contract with Module 3 (GIS Land Parcel Intelligence)
- **Input Boundary**: Module 3 extracts spatial boundary coordinates, metric extents, and survey/subdivision identifiers to cross-reference against GeoJSON shapefiles and Cadastral maps.
- **Evidentiary Constraint**: Overlapping spatial polygons are highlighted against the Revenue Officer's signed extent.

#### 3. Contract with Module 4 (Land Acquisition Project Management)
- **Input Boundary**: Ingested and certified land document packages are bound to Acquisition Projects via statutory Section 11 Preliminary Notifications.

#### 4. Contract with Module 7 (Audit, Security & Reporting)
- **Input Boundary**: Module 7 consumes the immutable `audit_logs` table for compliance reporting and generates Section 65B / Section 63 electronic evidence certificates.

---

## 5. Concurrency Control & Database Integrity

1. **Optimistic Versioning**: All reviews evaluate `expected_version` against `documents.version` to prevent lost updates when two officers review the same record concurrently.
2. **Pessimistic Row Locking**: Document sign-off acquires `SELECT ... FOR UPDATE` row locks on the target `Document` record during transaction execution.
3. **Human Correction Preservation**: When a document is auto-accepted, previously submitted human field patches (`is_altered_by_human: true`) are unconditionally preserved and never overwritten by raw machine values.

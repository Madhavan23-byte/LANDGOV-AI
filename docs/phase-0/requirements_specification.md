# LandGov AI — Requirements Specification
## Module 1: Legacy Land Document Digitization and Preservation
### Functional and Non-Functional Requirements Specification (SRS)

---

## 1. Introduction and Objectives

This document establishes the functional and non-functional requirements for **Module 1: Legacy Land Document Digitization and Preservation** of the LandGov AI platform. 

The primary mission of Module 1 is to provide a reliable, forensically sound, evidence-preserving ingestion and OCR extraction pipeline for historical Indian land records. It converts unstructured or semi-structured paper-derived scans (revenue registers, Patta, Chitta, Adangal, FMB sketches, settlement registers, acquisition notifications) into structured, queryable digital entities while guaranteeing that original archival files remain untouched and verifiable through cryptographic hashing.

---

## 2. Functional Requirements (FR)

| Requirement ID | Name | Description | Priority | Verifiable Acceptance Criteria |
|---|---|---|---|---|
| **FR-001** | Multi-Format Document Ingestion | The system shall accept single and multi-page land documents in PDF, TIFF, JPEG, and PNG formats via multipart HTTP upload. | High | Ingestion succeeds for valid files up to 50 MB; rejects unsupported MIME types with HTTP 415; rejects empty files with HTTP 400. |
| **FR-002** | Cryptographic File Integrity Verification | Upon upload, the system shall compute and persist a SHA-256 hash of the exact raw byte stream prior to any processing or storage relocation. | Critical | SHA-256 hash stored in `documents` table matches `sha256sum` of the raw uploaded file on disk; recalculations during audit match the stored hash. |
| **FR-003** | Immutable Original Storage | The system shall store original files in a dedicated, read-only storage directory. No processing step, enhancement, or user action shall modify or overwrite the original bytes. | Critical | Filesystem permissions on original storage are read-only (`chmod 400` / write-protected volume); raw files remain bit-for-bit identical across all operations. |
| **FR-004** | Document Metadata Management | The system shall record and manage metadata including original filename, MIME type, file size, page count, upload timestamp, uploading user ID, administrative jurisdiction (state, district, taluk, village), and source provenance. | High | Metadata record is persisted immediately in the database upon upload; accessible via `GET /api/v1/documents/{document_id}`. |
| **FR-005** | Lossless Page Decomposition | For multi-page PDFs or multi-layer TIFFs, the system shall decompose the document into discrete, high-resolution individual page images using PyMuPDF without raster distortion. | High | Each decomposed page is stored with page index ($1 \dots N$), dimensions, resolution (DPI), and orientation; page image files match the source page count. |
| **FR-006** | Image Quality Assessment (IQA) | The system shall automatically evaluate each extracted page for blur (Laplacian variance), skew angle, contrast, illumination uniformity, and resolution. | Medium | Each page is assigned an empirical quality score ($0.0 \dots 1.0$); pages with blur below variance threshold $\tau_{blur} < 100$ or DPI $< 150$ are flagged as low quality. |
| **FR-007** | Non-Destructive Image Preprocessing | The system shall generate derived, enhanced page images applying automated deskewing, Otsu/adaptive thresholding, and noise filtering via OpenCV, leaving original page scans untouched. | High | Preprocessed images are saved in a separate `derived/` storage path; original decomposed page remains bit-preserved; preprocessed images yield measurably improved OCR accuracy. |
| **FR-008** | Multi-Lingual OCR Text Extraction | The system shall perform optical character recognition on enhanced pages using an open-source OCR engine (Tesseract OCR / PaddleOCR), supporting English, Tamil, and other state Indic scripts. | Critical | OCR generates raw text, token-level confidence scores ($0 \dots 100$), and bounding boxes ($x, y, w, h$) per token; low confidence tokens ($< 70\%$) are tagged for verification. |
| **FR-009** | Layout and Table Structure Detection | The system shall identify document layout blocks, tabular grid lines, row-column intersections, and tabular data cells typical of revenue registers and Jamabandi schedules. | Medium | Table cells are extracted with spatial coordinates and row/column indices; tabular columns (e.g., Survey No., Extent, Assessment, Pattadar Name) retain relational alignment. |
| **FR-010** | Document Classification | The system shall classify ingested documents into standard revenue categories (e.g., Patta/Chitta, Settlement Register, FMB Sketch, Sale Deed, Section 11 Acquisition Notification, Miscellaneous Revenue Record). | High | Classification predicts document type with confidence score; classifies into predefined schema; allows authorized human override if classification confidence $< 80\%$. |
| **FR-011** | Structured Field Extraction | The system shall extract domain-specific entities (State, District, Taluk, Revenue Village, Survey Number, Subdivision, Extent, Unit of Measure, Owner/Pattadar Names, Father/Husband Names, Patta Number). | High | Extracted fields are stored as discrete key-value pairs linked to exact page number and bounding box coordinates; unreadable or missing values are explicitly recorded as `UNREADABLE` or `NULL`, never fabricated. |
| **FR-012** | Human-in-the-Loop (HITL) Verification | The system shall provide an API and interface for human operators to inspect extracted fields side-by-side with the source document bounding box, confirm values, or supply corrections. | High | System prevents unverified OCR fields from being marked as verified; records original OCR value alongside the corrected value, reviewer user ID, and timestamp. |
| **FR-013** | Correction History & Versioning | The system shall maintain an immutable version history of all field changes, tracking previous values, new values, editor identity, justification, and change timestamps. | Critical | Update operations generate a new version record without overwriting previous entries; complete history queryable via API. |
| **FR-014** | Immutable Audit Trail Logging | The system shall record every administrative and data access event (upload, process, view original, field edit, review approval) in an append-only audit log table. | Critical | Audit log entries cannot be modified or deleted through the API; includes actor ID, IP address, timestamp, event type, and target entity ID. |
| **FR-015** | Full-Text and Metadata Search | The system shall provide search capabilities across document metadata, extracted structured fields (Survey No., Patta No., Owner Name), and full OCR text using PostgreSQL full-text search. | High | Search queries return matching documents within 500 ms for 10,000 indexed records; results highlight matching snippets and cite source document IDs. |
| **FR-016** | Multi-Parameter Archival Filtering | The system shall allow filtering of documents by administrative hierarchy (District, Taluk, Village), document classification type, verification status, date range, and upload batch. | High | Filtered queries return paginated results with total hit counts; support composable multi-criteria filtering. |
| **FR-017** | Searchable Archival PDF Generation | The system shall support generating a standardized archival PDF containing the original page images with an invisible, selectable OCR text layer underneath and embedded metadata. | Medium | Generated PDF conforms to PDF/A-1b or standard searchable PDF; text is selectable and searchable in standard PDF viewers without altering visual appearance of original scan. |
| **FR-018** | Downstream Module Integration Contracts | The system shall expose clean, versioned read-only service contracts and database views for Module 2 (Reconciliation) and Module 3 (GIS Parcel Intelligence). | High | Module 2 can query verified survey numbers and extent fields; Module 3 can query spatial survey numbers and map references with complete document provenance links. |

---

## 3. Non-Functional Requirements (NFR)

| Requirement ID | Category | Description & Specification |
|---|---|---|
| **NFR-001** | **Reliability & Availability** | The backend service shall maintain a mean time between failures (MTBF) exceeding 720 hours in local development and demonstration environments. Background processing jobs shall handle ungraceful worker termination gracefully by marking interrupted jobs as `FAILED_RETRYABLE` upon startup. |
| **NFR-002** | **Performance & Latency** | - Single-page document ingestion and SHA-256 hashing: $\le 1.5$ seconds for files up to 10 MB.<br>- OCR and field extraction processing: $\le 8.0$ seconds per page on standard modern 4-core CPU.<br>- API read response time (`GET /documents`, `GET /documents/{id}`): $\le 200$ ms at 95th percentile ($P_{95}$).<br>- Full-text search queries: $\le 500$ ms for datasets up to 25,000 document pages. |
| **NFR-003** | **Security & Access Control** | The system shall enforce Role-Based Access Control (RBAC). Passwords shall be hashed using bcrypt or Argon2id. API endpoints shall validate JWT bearer tokens. Raw original files shall be served only through authorized, authenticated streaming endpoints, never exposed via unauthenticated public static directory listings. |
| **NFR-004** | **Data Integrity & Immutability** | Database foreign key constraints, unique constraints, and check constraints shall enforce referential integrity at the database engine level. Original file SHA-256 hashes must be verified periodically against disk storage to detect silent bit rot. |
| **NFR-005** | **Auditability & Traceability** | 100% of state-changing operations (file uploads, OCR overrides, status changes, verification sign-offs) must write an immutable audit log entry. Audit tables shall have strict append-only constraints preventing `UPDATE` or `DELETE` operations. |
| **NFR-006** | **Maintainability & Code Quality** | The Python codebase shall adhere strictly to PEP 8, utilize comprehensive static type hinting (`typing` / Pydantic models), maintain modular separation of concerns (API routers, service layer, repository layer, database models), and maintain automated unit test coverage $\ge 85\%$ for core business logic. |
| **NFR-007** | **Scalability & Resource Efficiency** | The document processing pipeline shall be decoupled from HTTP request-response cycles using asynchronous background tasks or task queues. Memory utilization during image processing shall not exceed 1.5 GB per worker thread by employing streaming generators and downscaled thumbnail caching. |
| **NFR-008** | **Interoperability & Standards** | API design shall strictly adhere to REST conventions, OpenAPI 3.0+ specifications, and JSON:API naming standards. Extracted dates shall follow ISO 8601 (`YYYY-MM-DD`). Geospatial parcel identifiers shall conform to India's 14-digit ULPIN standard format. |
| **NFR-009** | **Usability & Explainability** | Every extracted field presented to a user or downstream system must explicitly expose: (1) source document ID, (2) page number, (3) bounding box coordinates, (4) raw extraction confidence score, and (5) verification status. The system shall never present a machine-extracted value as a verified legal fact. |
| **NFR-010** | **Testability & Reproducibility** | The entire backend shall be verifiable via automated `pytest` suites. Test execution must not require access to external cloud networks or paid APIs. Test fixtures must include synthetic and public-domain sample land document scans for end-to-end verification. |

---

## 4. Provisional Performance Targets Summary

| Metric | Target Value | Verification Method |
|---|---|---|
| Document Upload & Ingestion | $< 2$ seconds for 10 MB PDF | Automated HTTP benchmark via HTTPX |
| Decomposed Page Extraction | $< 250$ ms per page | PyMuPDF execution benchmark |
| Preprocessing (Deskew + Threshold) | $< 1.2$ seconds per page | OpenCV execution timer on $300$ DPI scan |
| OCR Execution (Tesseract Engine) | $< 5.0$ seconds per page | Tesseract CPU benchmark on single-core thread |
| API Metadata Retrieval | $< 50$ ms | FastAPI endpoint latency profiling |
| Test Suite Execution | $< 30$ seconds for full test suite | Pytest test runner |

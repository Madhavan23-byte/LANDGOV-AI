# Screens and Workflows Walkthrough

## 1. Revenue Records Operations Dashboard

- **Path / Tab**: `Dashboard`
- **Purpose**: Provides high-level operational visibility into the digitization pipeline.
- **Key Elements**:
  - Four summary KPI tiles: **Documents Ingested**, **Pending Human Review**, **Verified Records**, and **Rejected/Defective**.
  - PostgreSQL 16 connection health pill (`connected`, `checking`, `failed`).
  - **Verification Priority Queue**: Top 5 documents awaiting reviewer sign-off sorted by priority score.
  - **Recent Ingested Scans**: Latest master files archived under SHA-256 integrity.

---

## 2. Document Ingestion (`UploadZone`)

- **Path / Tab**: `Upload Document`
- **Purpose**: Ingest original land document scans into the permanent archive.
- **Features**:
  - Drag-and-drop file target with format validation (.pdf, .tiff, .tif, .png, .jpg, .jpeg) and 50 MB size ceiling check.
  - Revenue classification dropdown (Patta Chitta, Settlement Register, FMB Sketch, Khasra, Unclassified).
  - Optional official file number input.
  - Streaming upload progress bar.
  - Successful ingestion card displaying document ID, calculated SHA-256 cryptographic fingerprint, and direct navigation links.
  - Policy enforcement: Disables upload for `REVIEWER` and `AUDITOR` accounts with explanatory policy alert.

---

## 3. Document Repository & Detailed Master View (`DocumentList`, `DocumentDetail`)

- **Path / Tab**: `Document Repository`
- **Features**:
  - Filterable table with document classification, file metrics, SHA-256 hash preview, and status badges.
  - **Bit-Preserved Master Download**: Streams the original binary file via `GET /api/v1/documents/{id}/original`.
  - **Cryptographic Integrity Verification**: On-demand SHA-256 verification against disk bytes via `GET /api/v1/documents/{id}/verify-integrity`.
  - **Tabbed Inspection**:
    1. **Page Viewer & OpenCV Enhanced**: Displays decomposed page rasters and side-by-side or toggled OpenCV enhancements.
    2. **Extracted Structured Fields**: Lists all machine-extracted properties with confidence scores.
    3. **Human Verified Fields**: Displays reviewer-certified values, previous values, and certified timestamps.
    4. **Raw OCR Text Stream**: Multi-script raw OCR output with one-click clipboard copy.
    5. **Version History & Audit**: Displays immutable version snapshots with change summaries.
    6. **Tag Manager**: Idempotent tag attachment and detachment with RBAC controls.

---

## 4. Multi-Page Viewer & Image Quality Assessment (`PageViewer`)

- **Purpose**: Examine decomposed page rasters, inspect image quality assessment metrics, and compare image enhancements.
- **Features**:
  - Page navigation controls (Page X of N).
  - Dimension and resolution telemetry (e.g., `595 x 842 px @ 300 DPI`).
  - View mode toggle: **Decomposed Raster** vs **OpenCV Enhanced Image**.
  - **IQA Telemetry Drawer**: Displays Laplacian blur score, skew angle (degrees), RMS contrast, brightness, and automated enhancement recommendation.
  - **Interactive Bounding Box Overlay**: Renders color-coded spatial boxes corresponding to extracted land entities. Clicking a bounding box selects the associated field in the review panel.

---

## 5. Human Verification & Review Workspace (`ReviewQueueView`, `ReviewWorkflowView`)

- **Path / Tab**: `Human Review Queue`
- **Purpose**: Empower certified reviewers to confirm, correct, or reject machine-extracted entities.
- **Workflow**:
  1. Reviewer selects a document from the priority queue.
  2. The split-pane workspace renders the document page raster on the left with bounding box highlight; the right pane renders the active entity decision card.
  3. Reviewer chooses an action:
     - **Approve**: Certifies the machine extraction as legally authoritative.
     - **Correct**: Opens input for corrected value with mandatory justification remark.
     - **Reject**: Marks field defective; excluded from verified records.
     - **Flag**: Marks field for supervisor escalation.
     - **Mark Unreadable**: Declares physical scan illegible.
  4. Reviewer clicks "Confirm Decision", which executes `PATCH /api/v1/fields/{id}/verification`.
  5. The progress bar updates automatically.
  6. When all fields are verified, reviewer clicks "Finalize & Sign-Off", executing `POST /api/v1/documents/{id}/reviews` and creating an immutable version snapshot.

---

## 6. Unified Multi-Lingual Search & Collections (`SearchView`, `TagsView`)

- **Path / Tab**: `Full-Text Search`, `Tags & Collections`
- **Features**:
  - Live search bar with debounced prefix autocomplete suggestions across survey numbers, villages, owners, and tags.
  - Advanced multi-parameter archival filters matching Phase 0 Section 5.1 (Survey No, Patta No, Village, Owner, Status, Type, Tag).
  - **Strict Legal Mode Toggle (`is_verified_only`)**: Restricts discovery exclusively to human-certified verified fields.
  - Search hits present distinct evidentiary provenance badges (`HUMAN_VERIFIED`, `MACHINE_EXTRACTED`, `RAW_OCR`, `DOCUMENT_METADATA`, `ORGANIZATIONAL_TAG`).
  - Contextual text snippets highlight matched query terms using case-preserving `<b>term</b>` styling.
  - System tags view aggregates distinct collections with document usage counts.

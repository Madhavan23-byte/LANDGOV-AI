# LandGov AI — Scope Definition
## Module 1: Legacy Land Document Digitization and Preservation
### Scope Boundaries, Non-Goals, and Inter-Module Interface Contracts

---

## 1. Document Scope and Purpose

This document formally demarcates what is **In-Scope** and **Out-of-Scope** for **Module 1 (Legacy Land Document Digitization and Preservation)** of LandGov AI. 

Because LandGov AI is an integrated platform comprising seven distinct subsystems, maintaining strict scope discipline during Module 1 prevents architectural sprawl, avoids premature coupling with downstream modules, protects system integrity, and ensures that the student engineering team stays focused on building a solid, reliable document preservation and extraction foundation.

---

## 2. In-Scope Functional & Technical Boundaries

Module 1 is solely responsible for transforming unstructured legacy documents into structured, verified digital records with complete forensic provenance.

```mermaid
flowchart TD
    subgraph InScope["IN SCOPE (Module 1)"]
        direction TB
        Upload["File Ingestion & SHA-256 Hashing"]
        Preserve["Bit-Preservation & Read-Only Archival"]
        Decomp["PyMuPDF Page Decomposition"]
        IQA["Image Quality Assessment (IQA)"]
        Preprocess["OpenCV Deskewing & Noise Reduction"]
        OCR["Open-Source OCR (Indic & English)"]
        Layout["Table & Layout Detection"]
        Classify["Revenue Document Classification"]
        Extract["Structured Entity Extraction"]
        HITL["Human Verification & Correction UI/API"]
        Search["Full-Text & Metadata Search Engine"]
        Audit["Immutable Audit Logging"]
        PDFGen["Searchable Archival PDF (PDF/A) Generation"]
    end

    subgraph OutOfScope["OUT OF SCOPE (Modules 2 - 7 / Non-Goals)"]
        direction TB
        M2["Module 2: Cross-Record Reconciliation & Dispute Detection"]
        M3["Module 3: GIS Parcel Mapping & Cadastral Boundaries"]
        M4["Module 4: Land Acquisition Workflow & Milestones"]
        M5["Module 5: Delay Prediction & ML Time Forecasting"]
        M6["Module 6: Decision Support & Executive Alerts"]
        M7["Module 7: Enterprise IAM & Interoperability Gateway"]
        LegalAuth["Legal Title Adjudication / Ownership Proclamation"]
        Scraping["Government Portal Automation / CAPTCHA Bypass"]
    end

    InScope -->|Provides Verified Entities & Provenance| M2
    InScope -->|Provides Document Links & Survey Numbers| M3
```

### Detailed In-Scope Items
1. **Document Ingestion & Invariant Archival**:
   - Accepting scanned documents (PDF, TIFF, JPEG, PNG) through multipart HTTP uploads.
   - Immediate SHA-256 cryptographic checksum calculation and storage.
   - Storing original file bytes in a dedicated, read-only evidentiary directory.
2. **Page Decomposition & Preprocessing Pipeline**:
   - Splitting multi-page files into individual high-resolution page images.
   - Performing automated Image Quality Assessment (blur, skew angle, contrast, resolution).
   - Generating separate, derived enhanced images (adaptive thresholding, morphological noise filtering) without altering original scans.
3. **OCR & Entity Extraction**:
   - Running local open-source OCR (Tesseract / PaddleOCR) with Indic script support (English, Tamil, Hindi, etc.).
   - Extracting bounding boxes, token confidence scores, and raw text layout.
   - Identifying tabular layouts (columns, rows, cell values) common in land revenue registers.
   - Extracting domain-specific key-value pairs (Survey Number, Subdivision, Extent, Pattadar/Owner Name, Patta Number, Revenue Village, Taluk, District).
4. **Governance & Verification**:
   - Human-in-the-Loop (HITL) review APIs: displaying original crop side-by-side with extracted values.
   - Full versioning of all corrections: preserving original OCR value, corrected value, reviewer ID, timestamp, and review reason.
   - Complete audit logging of all file access, extraction, and editing events.
5. **Search & Archival Delivery**:
   - PostgreSQL-backed full-text search across document text and structured fields.
   - Generation of downloadable, searchable archival PDFs with invisible text layers.

---

## 3. Explicit Out-of-Scope Demarcations (Non-Goals)

To avoid scope creep and legal liability, the following areas are strictly **Out-of-Scope** for Module 1:

| Non-Goal / Out-of-Scope Area | Detailed Rationale & System Boundary | Responsible Subsystem |
|---|---|---|
| **Legal Title Adjudication** | The system does **not** decide legal ownership, declare property rights, or resolve boundary disputes. Extracted records represent evidentiary claims from specific documents, not conclusive legal titles. | Human Courts & Revenue Authorities |
| **Cross-Document Reconciliation** | Comparing extents or ownership names across multiple distinct records (e.g., comparing Patta vs. Sale Deed vs. Settlement Register) is out of scope for Module 1. | **Module 2** (Reconciliation) |
| **GIS & Cadastral Boundary Intelligence** | Plotting coordinates, polygon boundary generation, FMB vectorization, satellite imagery overlays, and spatial queries are out of scope. | **Module 3** (GIS Intelligence) |
| **Acquisition Project Tracking** | Managing project milestones, Section 4/11/19 notifications, compensation schedules, and public works tracking are out of scope. | **Module 4** (Project Management) |
| **Predictive Delay Modeling** | Machine learning delay forecasting, time-to-event survival models, and completion risk calculations are out of scope. | **Module 5** (Delay Prediction) |
| **Automated Decision Support Alerts** | Synthesizing project risk scores, statutory deadline warnings, and compensation alerts are out of scope. | **Module 6** (Decision Support) |
| **Enterprise IAM & National Interoperability** | Advanced multi-tenant department federations, SAML/SSO integration, and external government gateway sync are out of scope. | **Module 7** (Security & Interoperability) |
| **Government Portal Scraping** | Bypassing CAPTCHAs, automated session hijacking, or scraping live revenue portals (e.g., AnyRoR, Bhoomi, Tamil Nilam) is strictly prohibited. | Prohibited by Design |
| **Handwriting OCR Certainty** | Automated, unassisted transcription of cursive historical handwritten Modi/Urdu/Tamil records is not guaranteed; unreadable text will be flagged for human transcription. | Manual HITL Review |

---

## 4. Downstream Integration Interface Contracts

Module 1 establishes clean, well-defined integration points for subsequent modules:

### Interface 1: Feed to Module 2 (Land Record Validation & Reconciliation)
* **Contract**: Module 1 exposes read-only data models:
  ```json
  {
    "document_id": "uuid",
    "document_type": "PATTA_CHITTA",
    "verification_status": "VERIFIED",
    "state": "TAMIL_NADU",
    "district": "COIMBATORE",
    "taluk": "SULUR",
    "village": "KANGAYAMPALAYAM",
    "survey_number": "142",
    "subdivision": "2B",
    "extent_raw": "1.25",
    "extent_unit": "ACRE",
    "pattadar_names": ["Muthusamy Gounder"],
    "source_page": 1,
    "bounding_box": [120, 340, 250, 45],
    "verified_by_user_id": "uuid",
    "verified_at": "2026-11-29T10:30:00Z"
  }
  ```
* **Responsibility Split**: Module 1 guarantees that the data accurately reflects the source document. Module 2 takes this entity and reconciles it against other records.

### Interface 2: Feed to Module 3 (GIS Land Parcel Intelligence)
* **Contract**: Module 1 provides survey and subdivision identifiers linked to source document citations:
  ```json
  {
    "parcel_reference": {
      "state_code": "TN",
      "district_code": "12",
      "taluk_code": "04",
      "village_code": "008",
      "survey_number": "142",
      "subdivision": "2B"
    },
    "evidentiary_documents": [
      {
        "document_id": "uuid",
        "document_type": "FMB_SKETCH",
        "page_number": 1,
        "sha256_checksum": "a8f3...e91b"
      }
    ]
  }
  ```
* **Responsibility Split**: Module 1 supplies verified survey numbers and sketches. Module 3 matches them against spatial geometries and boundary shapes.

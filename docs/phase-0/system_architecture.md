# LandGov AI — System Architecture
## Module 1: Legacy Land Document Digitization and Preservation
### Modular Monolithic Architecture, Multi-Tier Processing Pipeline, and Storage Boundaries

---

## 1. Architectural Philosophy: The Modular Monolith

For a two-student undergraduate engineering team with a six-month roadmap, distributed microservices introduce catastrophic operational complexity (distributed tracing, network latency, distributed transactions, orchestration overhead). Conversely, an unstructured spaghetti script prevents team collaboration and future integration.

**LandGov AI adopts a Modular Monolith architecture in Python**:
- **Single Process / Unified Deployment**: The entire backend runs as a single FastAPI process backed by a single PostgreSQL database instance.
- **Strict In-Process Domain Decoupling**: Business logic is partitioned into explicit domain boundaries (`document_management`, `processing`, `ocr`, `extraction`, `verification`, `search`).
- **No Direct Cross-Domain Database Mutations**: Each domain manages its own repository and service interfaces. Inter-domain communication occurs through well-typed Python method calls or domain events.
- **Independent Evolution**: When Modules 2 through 7 are implemented, they plug into the existing application as sibling packages sharing the core infrastructure (auth, audit, database engine, storage) without rewriting Module 1.

```mermaid
flowchart TD
    subgraph ClientTier["Presentation Tier (Web UI)"]
        ReactUI["React 18 + Vite + Tailwind CSS"]
        DocViewer["Interactive Document & Bounding Box Viewer"]
        ReviewQueue["Human Verification Review Queue"]
    end

    subgraph APITier["FastAPI Application Boundary"]
        Router["API Gateway / Versioned Routers (/api/v1/*)"]
        AuthMiddleware["JWT Authentication & RBAC Interceptor"]
        AuditMiddleware["Audit Trail Event Interceptor"]
        ExceptionHandler["Global Standardized Exception Handler"]
    end

    subgraph ServiceTier["Modular Service Tier (Python Core)"]
        DocService["Document Management Service"]
        ProcService["Background Job Orchestration Service"]
        IQAService["Image Quality Assessment Engine (cv2)"]
        PreprocService["Image Preprocessing Engine (cv2)"]
        OCRService["OCR Engine Adapter (Tesseract / Paddle)"]
        ExtractService["Structured Entity & Table Extractor"]
        VerifyService["Human Review & Versioning Service"]
        SearchService["Full-Text & Metadata Search Service"]
    end

    subgraph StorageTier["Persistence & Archival Tier"]
        DB[(PostgreSQL 16 Relational Engine)]
        FullTextIdx[(PostgreSQL Full-Text Search tsvector)]
        AuditStore[(Append-Only Audit Log Tables)]
        
        subgraph FileSystem["Dedicated Multi-Tier Storage System"]
            OriginalDir["/storage/originals/ (Read-Only 0400, SHA-256 Intact)"]
            DecomposedDir["/storage/decomposed/ (Lossless Page Images)"]
            DerivedDir["/storage/derived/ (Enhanced & Thresholded Images)"]
            ThumbnailsDir["/storage/thumbnails/ (Fast UI Preview Crops)"]
            ArchivalDir["/storage/archival/ (Searchable PDF/A Deliverables)"]
        end
    end

    ClientTier --> Router
    Router --> AuthMiddleware --> AuditMiddleware --> ServiceTier
    
    DocService --> OriginalDir
    DocService --> DB
    ProcService --> IQAService --> DecomposedDir
    ProcService --> PreprocService --> DerivedDir
    ProcService --> OCRService --> DB
    ProcService --> ExtractService --> DB
    VerifyService --> DB
    SearchService --> FullTextIdx
    AuditMiddleware --> AuditStore
```

---

## 2. End-to-End Processing Lifecycle & Pipeline

Every document uploaded to Module 1 progresses through an explicit, auditable, state-machine-governed lifecycle:

```mermaid
stateDiagram-v2
    [*] --> UPLOADED: Multipart Upload + SHA-256 Computed
    UPLOADED --> VALIDATED: MIME Type & Magic Bytes Verified
    VALIDATED --> STORED_ORIGINAL: Saved to Read-Only Disk Storage
    STORED_ORIGINAL --> DECOMPOSED: Pages Splitted via PyMuPDF
    DECOMPOSED --> QUALITY_ASSESSED: Blur & Skew Evaluated via cv2
    QUALITY_ASSESSED --> PREPROCESSED: Deskewed & Thresholded Derived Copy
    PREPROCESSED --> OCR_COMPLETED: Raw Tokens & Bounding Boxes Generated
    OCR_COMPLETED --> CLASSIFIED: Document Category Identified
    CLASSIFIED --> EXTRACTED: Key-Value Fields & Tables Parsed
    
    EXTRACTED --> PENDING_VERIFICATION: Fields With Confidence < 80% Tagged
    EXTRACTED --> VERIFIED_AUTOMATIC: All Fields Meet High-Confidence Threshold
    
    PENDING_VERIFICATION --> VERIFIED_HUMAN: Officer Inspects & Confirms/Corrects
    VERIFIED_HUMAN --> ARCHIVED: Searchable PDF/A Generated & Indexed
    VERIFIED_AUTOMATIC --> ARCHIVED: Searchable PDF/A Generated & Indexed
    
    ARCHIVED --> [*]
```

### Detailed Stage Breakdown:
1. **Ingestion & Validation**:
   - File is received via `POST /api/v1/documents`.
   - File size is checked against maximum limit (default: 50 MB).
   - Python `python-magic` validates actual file signature (MIME type check: `application/pdf`, `image/tiff`, `image/jpeg`, `image/png`), rejecting disguised executables or malformed payloads.
   - SHA-256 hash is computed in streaming chunks ($64$ KB buffers) to avoid memory spikes.
2. **Evidentiary Invariant Storage**:
   - File is written to `/storage/originals/{document_id}.ext`.
   - System applies write-protection (`chmod 0400` on POSIX systems or read-only attribute on Windows).
   - An initial `documents` row is committed with `status = 'STORED_ORIGINAL'`.
3. **Lossless Decomposition**:
   - PyMuPDF opens the original file.
   - Each page is rendered to high-resolution PNG (default: $300$ DPI) and saved to `/storage/decomposed/{document_id}_p{page}.png`.
   - Page records are inserted into `document_pages` with dimensions, DPI, and page index.
4. **Image Quality Assessment & Preprocessing**:
   - OpenCV computes Laplacian variance to detect optical blur.
   - Radon transform / Hough line transform calculates document skew angle $\theta$.
   - A separate preprocessed image is generated in `/storage/derived/{document_id}_p{page}_enhanced.png` applying deskewing rotation ($-\theta$) and adaptive Gaussian/Otsu thresholding.
5. **OCR & Structured Parsing**:
   - Preprocessed page is passed to Tesseract 5.x / PaddleOCR.
   - Per-token coordinates, text, and confidence scores are ingested into `ocr_results`.
   - Rule-based regex and layout extractors parse key revenue fields (Survey Number, Extent, Pattadar Name) into `extracted_fields`.
6. **Human-in-the-Loop Verification**:
   - Tokens with confidence scores below the threshold $\tau_{conf} < 80\%$ trigger a state change to `PENDING_VERIFICATION`.
   - The user interface loads the extracted fields beside the exact image crop.
   - When a human officer confirms or alters a value, a record is added to `verified_fields` and `review_records` without mutating the original `extracted_fields` row.

---

## 3. Storage Boundaries & Directory Invariants

The filesystem hierarchy strictly segregates mutable derived artifacts from immutable evidentiary masters:

```
storage/
├── originals/          # IMMUTABLE ARCHIVAL ZONE: Raw user uploads, read-only permissions
│   └── {uuid}.pdf      # Bit-preserved master file. SHA-256 matches DB exactly.
├── decomposed/         # Derived loss-less page rasters (300 DPI PNG)
│   └── {uuid}/
│       ├── page_1.png
│       └── page_2.png
├── derived/            # Enhanced working copies (deskewed, filtered, thresholded)
│   └── {uuid}/
│       ├── page_1_enhanced.png
│       └── page_2_enhanced.png
├── thumbnails/         # Low-res web preview images (100 DPI JPEG) for fast UI rendering
│   └── {uuid}/
│       └── page_1_thumb.jpg
└── archival/           # Final generated deliverables
    └── {uuid}_searchable.pdf  # Standardized PDF/A with invisible text layer
```

---

## 4. Error Handling and Fault Tolerance Strategy

1. **Background Job Isolation**: Heavy document processing (OCR, page decomposition) executes asynchronously. A failure during OCR does not crash the HTTP API server.
2. **Granular Failure States**:
   - `FAILED_VALIDATION`: Rejected file format or corrupted PDF header.
   - `FAILED_DECOMPOSITION`: Corrupt page stream in multi-page document.
   - `FAILED_OCR`: OCR engine timeout or missing language dictionary pack.
3. **Idempotent Job Retries**: Each stage can be re-executed independently without re-uploading the original file, because the immutable original file is permanently preserved.
4. **Structured Error Logging**: All errors capture standard Python stack traces in internal application logs while returning sanitised, RFC 7807-compliant problem details to the API client without exposing internal paths or credentials.

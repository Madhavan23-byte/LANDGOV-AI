# LandGov AI — State Transitions & Completion Tracking
## Document Lifecycle, State Flow, and Concurrency Safeguards

---

## 1. Document Lifecycle State Machine

The document `processing_status` attribute tracks lifecycle progression from raw file upload through human verification:

```mermaid
stateDiagram-v2
    [*] --> UPLOADED : Ingestion & SHA-256 Hashing
    UPLOADED --> DECOMPOSED : Lossless Page Splitting (PyMuPDF)
    DECOMPOSED --> PREPROCESSED : Non-Destructive OpenCV Enhancement
    PREPROCESSED --> OCR_COMPLETE : Tesseract / Indic Engine OCR
    OCR_COMPLETE --> PENDING_REVIEW : Field Extraction Pipeline
    
    PENDING_REVIEW --> PARTIALLY_REVIEWED : Reviewer verifies subset of fields
    PARTIALLY_REVIEWED --> PARTIALLY_REVIEWED : Additional field corrections
    PARTIALLY_REVIEWED --> VERIFIED : All required fields verified & signed off
    PENDING_REVIEW --> VERIFIED : Batch document review sign-off (ACCEPTED)
    
    PENDING_REVIEW --> REJECTED : Document rejected (scan unreadable / invalid)
    PARTIALLY_REVIEWED --> REJECTED : Document rejected
    
    VERIFIED --> [*] : Ready for Downstream Modules (Mod 2 & 3)
    REJECTED --> [*] : Archived as Rejected Record
```

### State Definitions

1. **`UPLOADED`**: Raw file ingested, SHA-256 computed, stored in `storage/originals/`.
2. **`DECOMPOSED`**: Document broken down into individual high-resolution PNG page images.
3. **`PREPROCESSED`**: OpenCV preprocessing applied (deskew, denoising, adaptive thresholding).
4. **`OCR_COMPLETE`**: Text tokens and bounding boxes extracted.
5. **`PENDING_REVIEW`**: Machine fields extracted, awaiting human operator verification in review queue.
6. **`PARTIALLY_REVIEWED`**: One or more fields verified or corrected, but unreviewed fields remain.
7. **`VERIFIED`**: All required extracted fields verified/corrected by authorized human officer.
8. **`REJECTED`**: Document scan deemed unreadable, fraudulent, or illegible; all active verified records removed.

---

## 2. Safe Concurrency Handling

In high-throughput government digitization centers, multiple revenue officers may review documents simultaneously. LandGov AI enforces two levels of concurrency protection:

### Level 1: Pessimistic Row Locking (`SELECT ... FOR UPDATE`)
When processing any document-level review or inline correction:
```python
doc = await self.doc_repo.get_for_update(document_id)
```
This PostgreSQL transaction-level lock serializes concurrent write operations on the document, preventing race conditions.

### Level 2: Optimistic Version Checking (`expected_version`)
Clients can supply an `expected_version` integer in the `DocumentReviewRequest`:
```python
latest_version = await self.version_repo.get_latest_version(document_id)
current_version_num = latest_version.version_number if latest_version else 0

if request.expected_version is not None and request.expected_version != current_version_num:
    raise ConcurrencyConflictError(
        message=f"Document version mismatch: expected {request.expected_version}, but actual is {current_version_num}.",
        document_id=str(document_id),
        expected_version=request.expected_version,
        actual_version=current_version_num,
    )
```
If another reviewer committed changes in the interim, the API aborts with `HTTP 409 Conflict`, prompting the operator to reload and inspect the latest state.

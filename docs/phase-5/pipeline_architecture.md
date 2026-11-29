# LandGov AI — Module 1 | Phase 5
## Image Enhancement Pipeline Architecture & Preservation Invariants

---

## 1. Architectural Principles & Storage Separation

LandGov AI enforces a strict multi-tier storage architecture designed to preserve the evidentiary chain of custody for Indian land records:

```
storage/
├── originals/                                 # Protected read-only original documents (Phase 3)
│   └── 9b2d3c14-22b7-4c3d-b4f7-e23a4b910123.pdf
├── decomposed/                                # Raw lossless rendered rasters (Phase 4)
│   └── 9b2d3c14-22b7-4c3d-b4f7-e23a4b910123/
│       ├── 9b2d3c14-22b7-4c3d-b4f7-e23a4b910123_p1.png
│       └── 9b2d3c14-22b7-4c3d-b4f7-e23a4b910123_p2.png
└── derived/                                   # Preprocessed and enhanced rasters (Phase 5)
    ├── 9b2d3c14-22b7-4c3d-b4f7-e23a4b910123_p1_enhanced.png
    └── 9b2d3c14-22b7-4c3d-b4f7-e23a4b910123_p2_enhanced.png
```

### Invariants Maintained
1. **Evidentiary Master Untouchability**: Files in `storage/originals/` are set to `chmod 0444` and never touched by enhancement processes.
2. **Decomposed Master Untouchability**: Files in `storage/decomposed/` are the ground truth digital representation of the physical page; they are read into memory but never overwritten.
3. **Derived Tier Confinement**: Enhanced rasters are saved strictly in `storage/derived/` with filename suffix `_enhanced.png`.
4. **Zero-Orphan Cleanup**: Any failure during enhancement purges partial derived files without affecting decomposed or original files.

---

## 2. Pre- and Post-Processing Cryptographic Integrity Checks

To guarantee that enhancement operations remain 100% non-destructive:

```python
# 1. Pre-enhancement check
is_intact_pre, pre_hash, _ = storage.verify_file_integrity(
    file_path=original_path,
    expected_sha256=doc.sha256_hash,
)
raw_hash_before = hashlib.sha256(raw_page_path.read_bytes()).hexdigest()

# ... execute OpenCV enhancement pipeline ...

# 2. Post-enhancement check
is_intact_post, post_hash, _ = storage.verify_file_integrity(
    file_path=original_path,
    expected_sha256=doc.sha256_hash,
)
raw_hash_after = hashlib.sha256(raw_page_path.read_bytes()).hexdigest()

if not is_intact_post or raw_hash_before != raw_hash_after:
    storage.cleanup_file(derived_path)
    raise IntegrityCompromisedError(...)
```

If even a single bit of either the original PDF or the raw decomposed page image shifts during enhancement, the transaction is immediately rolled back and an `IntegrityCompromisedError` is raised.

---

## 3. Database & Entity Traceability

Enhancement results are fully linked into the relational database:

1. `document_pages.enhanced_image_path`: Records the relative storage key (e.g. `derived/{uuid}_p1_enhanced.png`).
2. `document_files`: A new record is inserted with:
   - `file_category = "DERIVED_ENHANCED"`
   - `sha256_hash = {checksum of enhanced PNG}`
   - `file_size_bytes = {size in bytes}`
   - `is_read_only = True`
3. `processing_jobs`: Tracks execution lifecycle under `job_type = "IMAGE_ENHANCEMENT"`, logging elapsed runtime, applied profile, and quality recommendations.
4. `documents.processing_status`: Promoted to `"PREPROCESSED"` upon successful completion of all pages.

---

## 4. RESTful API Specification

### 4.1 Enhance Single Page
`POST /api/v1/documents/{document_id}/pages/{page_number}/enhance`

#### Request Body
```json
{
  "profile": "STANDARD",
  "preserve_color": false,
  "binarize": false,
  "custom_params": {
    "clahe_clip_limit": 2.5
  }
}
```

#### Success Response (`200 OK`)
```json
{
  "page_id": "3fa85f64-5717-4562-b3fc-2c963f66afa6",
  "document_id": "9b2d3c14-22b7-4c3d-b4f7-e23a4b910123",
  "page_number": 1,
  "profile": "STANDARD",
  "operations_applied": [
    "deskew(0.50 deg)",
    "grayscale_conversion",
    "denoise(bilateral)",
    "illumination_flattening",
    "clahe(clip=2.0)"
  ],
  "skew_angle_corrected": 0.5,
  "enhanced_image_url": "http://localhost:8000/api/v1/documents/9b2d3c14-22b7-4c3d-b4f7-e23a4b910123/pages/1/enhanced-image",
  "raw_image_url": "http://localhost:8000/api/v1/documents/9b2d3c14-22b7-4c3d-b4f7-e23a4b910123/pages/1/image",
  "before_metrics": {
    "blur_score": 1420.5,
    "contrast": 28.4,
    "brightness": 210.2,
    "skew_angle": 0.5,
    "noise_metric": 4.2,
    "width": 2480,
    "height": 3508,
    "dpi": 300
  },
  "after_metrics": {
    "blur_score": 1560.1,
    "contrast": 58.6,
    "brightness": 242.1,
    "skew_angle": 0.0,
    "noise_metric": 1.8,
    "width": 2510,
    "height": 3540,
    "dpi": 300
  },
  "is_improved": true,
  "recommendation": "USE_ENHANCED",
  "created_at": "2026-11-29T13:00:00.123456Z"
}
```

---

### 4.2 Document-Wide Batch Enhancement
`POST /api/v1/documents/{document_id}/enhance`

- Dispatches asynchronous or sequential page processing across all decomposed pages.
- Updates `processing_jobs` progress incrementally from 10% to 90%.
- Returns `DocumentEnhancementResponse` summarizing all pages and final status.

---

### 4.3 Stream Enhanced Page Image
`GET /api/v1/documents/{document_id}/pages/{page_number}/enhanced-image`

- Response: `image/png` stream of the preprocessed raster.
- Path traversal protection: Path resolved through `storage.resolve_file_path()`.

---

### 4.4 Metric Comparison
`GET /api/v1/documents/{document_id}/pages/{page_number}/comparison`

- Returns side-by-side metrics between raw decomposed raster and enhanced raster.
- Provides `recommendation` (`USE_ENHANCED` or `KEEP_ORIGINAL`) to guide downstream OCR routing.

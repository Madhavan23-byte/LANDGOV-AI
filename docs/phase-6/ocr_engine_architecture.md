# LandGov AI — OCR Engine Architecture & Pipeline

### Overview

The Phase 6 OCR subsystem is engineered with an extensible adapter pattern, decoupling high-level document orchestration from specific OCR engine binaries. This architecture allows LandGov AI to leverage industrial-grade Tesseract 5.x in production, support potential secondary engines (such as PaddleOCR or cloud models) in future iterations, and execute deterministic simulated pipelines for continuous integration and unit testing.

---

### Core Components

```
                   +------------------------+
                   |     BaseOCREngine      | (Abstract Base Class)
                   +------------------------+
                               |
            +------------------+------------------+
            |                                     |
            v                                     v
+------------------------+           +------------------------+
|    TesseractEngine     |           |   SimulatedOCREngine   |
| (pytesseract wrapper)  |           | (Test / CI Mock Engine)|
+------------------------+           +------------------------+
            |                                     |
            +------------------+------------------+
                               |
                               v
                     +-------------------+
                     |    OCRService     | (Orchestration & Persistence)
                     +-------------------+
                               |
         +---------------------+---------------------+
         |                     |                     |
         v                     v                     v
+-----------------+   +-----------------+   +-----------------+
|  DocumentRepo   |   | OCRResultRepo   |   |  AuditLogRepo   |
+-----------------+   +-----------------+   +-----------------+
```

#### 1. `BaseOCREngine` Adapter Interface

Defined in `backend/app/ocr/engine.py`, the `BaseOCREngine` requires concrete implementations to provide:
- `name -> str`: Canonical engine identifier (e.g. `TESSERACT`, `TESSERACT_SIMULATED`).
- `version -> str`: Active engine binary version.
- `is_available() -> bool`: Pre-flight check validating executable presence on the host.
- `get_available_languages() -> List[str]`: Inspection of installed language models.
- `extract_page_text(image_np, lang, psm, timeout_seconds) -> OCRPageResult`: Full text and token extraction.

#### 2. `TesseractEngine`

Wraps Google Tesseract 5.x via `pytesseract`:
- **Timeout Protection**: Enforces `OCR_TIMEOUT_SECONDS` (default: 60s) via `concurrent.futures` to guard against processing hangs on complex, high-DPI scans.
- **PSM Configuration**: Defaults to Page Segmentation Mode 3 (*Fully automatic page segmentation without OSD*), configurable between 1 and 13.
- **TSV Data Parsing**: Employs `image_to_data(output_type=Output.DATAFRAME/DICT)` to extract spatial bounding boxes and word confidence directly from Tesseract's internal layout engine.
- **Dimensionality Safety Guard**: Enforces `MAX_OCR_DIMENSION` (8000px) to prevent memory allocation faults.

#### 3. `SimulatedOCREngine`

A lightweight, fully deterministic engine adapter used when Tesseract is not installed on the host:
- Detects solid blank scans via grayscale standard deviation ($\sigma < 3.0$) and marks `is_empty_or_unreadable = True`.
- Emits realistic revenue document tokens with valid bounding boxes and confidence metrics for English, Tamil, and Hindi.
- Automatically generates phonetic ISO 15919 transliteration.
- Guarantees 100% test reproducibility across all operating systems without requiring native binaries.

---

### Quality-Aware Source Raster Selection

Phase 6 implements intelligent source raster resolution to guarantee optimal OCR accuracy:

```python
# Pseudo-logic implemented in OCRService._resolve_page_raster
if page.enhanced_image_path and storage.file_exists(page.enhanced_image_path):
    if req.source_image_mode == "ENHANCED" or req.source_image_mode == "AUTO":
        source_tier = "ENHANCED"
        raster_path = page.enhanced_image_path
else:
    source_tier = "RAW_DECOMPOSED"
    raster_path = page.raw_page_image_path
```

1. **Phase 5 Recommendation Integration**: If Phase 5 enhancement evaluated the page and produced an enhanced raster in `storage/derived/`, Phase 6 automatically ingests this enhanced raster.
2. **Graceful Fallback**: If enhancement was skipped or failed quality thresholds (`KEEP_ORIGINAL`), the system automatically ingests the uncompressed raw decomposed page from `storage/decomposed/`.
3. **Audit Tracking**: Every OCR record records `source_image_used: "ENHANCED" | "RAW_DECOMPOSED"` for forensic reproducibility.

---

### Spatial Token Structure

Every word token recognized by the engine is captured with layout coordinates:

| Field | Type | Description |
| :--- | :--- | :--- |
| `token` | `str` | Recognized word string |
| `bbox` | `List[int]` | `[x, y, width, height]` in pixel coordinates relative to the page raster |
| `confidence` | `float` | Engine confidence score (0.0 to 100.0) |
| `line_num` | `int` | Line index on the page (1-based) |
| `block_num` | `int` | Layout block index |
| `par_num` | `int` | Paragraph index |
| `word_num` | `int` | Word index within the line |

Tokens with confidence below `settings.OCR_CONFIDENCE_THRESHOLD` (70.0%) are retained with their raw scores, allowing Phase 7 verification workflows to highlight low-confidence words for human review.

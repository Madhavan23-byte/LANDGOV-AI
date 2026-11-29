# LandGov AI — Module 1 | Phase 4
## Document Processing Pipeline & Decomposition Engine

---

## 1. Overview & Purpose

The document processing pipeline is responsible for taking validated legal land documents from the original storage tier and breaking them down into discrete, high-resolution raster images suitable for optical quality assessment and downstream optical character recognition (OCR).

### Functional Requirements Addressed
- **FR-004**: Multi-tier storage segregation (Originals vs Derived Rasters).
- **FR-005**: Lossless multi-page document decomposition.
- **RSK-002**: Rejection of password-protected and encrypted archives.
- **RSK-003**: Defense against resource exhaustion and decompression bombs.

---

## 2. Multi-Format Decomposition Architecture

The decomposition engine (`DocumentDecomposer`) encapsulates format-specific parsers behind a unified programmatic interface:

```
DocumentDecomposer.decompose(file_path: Path, mime_type: str, dpi: Optional[int] = None) -> List[DecomposedPageData]
```

### Supported Ingestion Formats

| Format | MIME Type | Parser Engine | Decomposition Strategy |
| :--- | :--- | :--- | :--- |
| **PDF** | `application/pdf` | `PyMuPDF` (`fitz`) | Coordinate-space matrix rasterization at target DPI |
| **TIFF** | `image/tiff` | `Pillow` (`PIL.Image`) | Multi-frame sequence iteration (`img.seek(frame)`) |
| **PNG** | `image/png` | `Pillow` (`PIL.Image`) | Direct pixel extraction and single-frame normalization |
| **JPEG** | `image/jpeg` | `Pillow` (`PIL.Image`) | Direct pixel extraction and color space normalization |

---

## 3. PDF Vector-to-Raster Rendering Mechanics

Standard PDF documents specify page layouts in PostScript point units (72 points per inch). To achieve high-fidelity rendering for Indic script OCR without aliasing artifacts:

### Resolution Matrix Calculation

$$\text{zoom} = \frac{\text{DPI}}{72.0}$$

For the standard target of 300 DPI:

$$\text{zoom} = \frac{300}{72.0} \approx 4.1667$$

```python
zoom = dpi / 72.0
matrix = fitz.Matrix(zoom, zoom)
pix = page.get_pixmap(matrix=matrix, alpha=False)
```

- `alpha=False`: Eliminates the transparency channel, generating clean 24-bit RGB pixel matrices on a solid background, matching document scanner characteristics.
- Memory management: Following raster generation, `pix` buffer handles are explicitly released to prevent native heap fragmentation during batch runs.

---

## 4. Multi-Frame Image Processing

Legacy land records frequently arrive as multi-page TIFF bundles:

```python
with Image.open(str(file_path)) as img:
    frame_idx = 0
    while True:
        try:
            img.seek(frame_idx)
            frame = img.copy()
            if frame.mode not in ("RGB", "L"):
                frame = frame.convert("RGB")
            # ... process frame ...
            frame_idx += 1
        except EOFError:
            break
```

- Mode Normalization: Paletted (`P`), CMYK, or transparent (`RGBA`) frames are losslessly converted to standard 24-bit RGB.
- Frame Preservation: Each frame maps 1:1 to a `DocumentPage` database record with sequential 1-indexed numbering.

---

## 5. Security & Resource Safeguards

Land record ingestion pipelines are subject to adversarial and operational risks. The decomposition pipeline enforces strict bounds:

### 1. Decompression Bomb & Pixel Ceiling Defense (RSK-003)
A maliciously crafted PDF or image file can declare modest byte sizes on disk while expanding into gigabytes of memory upon rasterization.
- Hard safety limit: Maximum dimension along any axis is capped at **10,000 pixels**.
- If `width > 10000 or height > 10000`: Execution is immediately aborted, raising `FileProcessingError` before allocating large system buffers.

### 2. Maximum Page Count Limit
- Hard safety limit: Maximum allowable pages per document is capped at **500 pages**.
- Documents exceeding this limit fail fast with informative diagnostic metadata.

### 3. Encrypted PDF Rejection (RSK-002)
- Password-protected or encrypted PDFs cannot be reliably preserved or indexed.
- The pipeline inspects `doc.is_encrypted` and `doc.needs_pass` before loading pages, immediately raising `DocumentEncryptedError` (HTTP 400).

### 4. Non-Destructive Original Integrity Verification
- Physical SHA-256 is computed before decomposition starts and compared against the stored hash in `documents.sha256_hash`.
- After all pages are decomposed, SHA-256 is recomputed from the physical original file on disk.
- Any mismatch indicates unexpected file tampering or unintended mutation, triggering an immediate transaction rollback and alert.

---

## 6. Physical Storage Layout

Rendered page rasters are stored exclusively under the derived tier in PNG format:

```
storage/
├── originals/                                 # Protected read-only original documents
│   └── 9b2d3c14-22b7-4c3d-b4f7-e23a4b910123.pdf
└── decomposed/                                # Derived page rasters (Phase 4)
    └── 9b2d3c14-22b7-4c3d-b4f7-e23a4b910123/
        ├── page_1.png
        ├── page_2.png
        └── page_3.png
```

- Storage key convention: `decomposed/{document_id}/page_{page_number}.png`
- Each decomposed page is also registered in `document_files` under `file_category = "DECOMPOSED_PAGE"`.

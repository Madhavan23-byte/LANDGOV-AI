# LandGov AI — OCR Engine Comparison and Technical Evaluation
## Module 1: Legacy Land Document Digitization and Preservation
### Comparative Benchmarking, Indic Script Analysis, and Proposed Pipeline Architecture

---

## 1. Architectural Positioning of Document AI Libraries

Before comparing OCR engines, it is essential to distinguish between **OCR engines** and **supporting document/image processing libraries**:

* **Standalone OCR Engines**: Systems that take raw pixel rasters and predict character sequences, word tokens, and bounding box coordinates (e.g., Tesseract OCR, PaddleOCR, EasyOCR).
* **PDF Processing Libraries**: Tools that parse PDF object trees, rasterize pages to pixel buffers, and extract existing embedded digital vector text streams (e.g., **PyMuPDF / fitz**). *PyMuPDF is not an OCR engine; it is our primary PDF decomposition and metadata extraction engine.*
* **Computer Vision & Image Processing Libraries**: Tools that perform mathematical transformations on pixel matrices—such as deskewing, binarization, morphological opening/closing, and edge detection (e.g., **OpenCV**). *OpenCV is not an OCR engine; it is our preprocessing and image quality assessment engine.*

```mermaid
flowchart LR
    Doc["Input Document (PDF/TIFF)"] --> PyMuPDF["PyMuPDF (fitz)<br>PDF Parsing & Page Decomposition"]
    PyMuPDF --> RawRaster["Raw Page Raster (PNG/Buffer)"]
    RawRaster --> OpenCV["OpenCV (cv2)<br>IQA & Adaptive Preprocessing"]
    OpenCV --> CleanRaster["Enhanced Raster Image"]
    CleanRaster --> OCR["Selected OCR Engine<br>(Tesseract / PaddleOCR)"]
    OCR --> Output["Text Tokens + Bounding Boxes + Confidence"]
```

---

## 2. Comparative Evaluation Matrix of Open-Source OCR Engines

The following evaluation assesses candidate open-source OCR engines under the strict constraint of **zero financial cost (INR 0.00)**, **local CPU execution** (supportable on student laptops without dedicated GPUs), and **Indic language requirements**:

| Evaluation Criterion | **Tesseract OCR (v5.3+)** | **PaddleOCR (v2.7+)** | **EasyOCR (v1.7+)** |
|---|---|---|---|
| **Underlying Architecture** | LSTM neural network + legacy line finding, optimized via Leptonica. | PP-OCRv4 (DBNet detection + SVTR/CRNN recognition). | CRAFT (text detection) + ResNet/CRNN/LSTM recognition. |
| **Printed English Accuracy** | **High** ($> 95\%$ on clean scans, $> 88\%$ on $300$ DPI historical prints). | **Very High** ($> 96\%$ on standard documents). | **High** ($> 93\%$). |
| **Tamil & Indic Script Support** | **Mature support** (`tam`, `hin`, `tel`, `kan`, `mal` traineddata packs available from official Debian/Google repos). | **Moderate**. Strong in Chinese/English; PP-OCR has multi-lingual models including Tamil/Hindi, but requires specialized language dictionary setup. | **Supported** (covers 80+ languages including Tamil, Hindi, Kannada, Telugu). |
| **Historical & Faded Scans** | **Moderate to Good** when preceded by OpenCV adaptive thresholding; struggles if ink bleed is severe. | **Good**. DBNet text detector is resilient to low contrast and uneven illumination. | **Moderate**. Struggles with broken stroke fonts in historical revenue registers. |
| **Skewed / Rotated Pages** | Requires external deskewing or OSD (Orientation and Script Detection) module; best paired with OpenCV radon/Hough transform. | **Built-in angle classification** module detects $0^\circ, 90^\circ, 180^\circ, 270^\circ$ rotation automatically. | Built-in basic rotation handling, but slower execution. |
| **Tabular Layout Extraction** | Outputs hOCR and TSV with bounding boxes; requires custom geometric heuristics to reconstruct rows/columns reliably. | **PP-Structure** provides an exceptional built-in table recognition module (TableMaster) outputting HTML/Excel tables. | Basic bounding box grouping; no native table structure parser. |
| **Handwritten Text Extraction** | **Poor to Very Poor** on historical cursive Indic cursive/shorthand. Not viable without fine-tuning. | **Limited**. Detects modern handwritten digits/forms reasonably well; unverified on historical Indian revenue handwriting. | **Limited**. Can detect isolated handwritten letters, but error rate $> 60\%$ on running script. |
| **Local CPU Efficiency & Footprint** | **Exceptional**. Written in C++; very low memory footprint ($< 250$ MB RAM per worker); runs comfortably on low-end dual/quad-core CPUs. | **Moderate**. Python + ONNX/Paddle inference engine; consumes $\approx 600\text{--}900$ MB RAM on CPU. | **Heavy**. PyTorch dependency; CPU execution is significantly slower ($3\times\text{--}5\times$ slower than Tesseract on CPU). |
| **Installation & Packaging** | Trivial on Linux (`apt-get install tesseract-ocr tesseract-ocr-tam`); Windows installer available (`UB-Mannheim`). Python wrapper via `pytesseract`. | Requires `paddlepaddle` / `paddleocr` wheel; occasional dependency conflicts on Windows with newer Python versions (e.g., Python 3.14). | Requires `torch` and `torchvision`; large download size ($> 800$ MB); wheel dependencies frequently break on unpinned environments. |
| **Open-Source License** | **Apache 2.0** (Completely permissive, fully open-source). | **Apache 2.0** (Permissive, fully open-source). | **Apache 2.0** (Permissive, fully open-source). |
| **Offline Execution** | **100% Offline**. Zero network calls required after downloading `traineddata` files. | **100% Offline** after initial model weight download. | **100% Offline** after initial model weight download. |

---

## 3. Strict Scientific Position on Handwritten Indian Land Documents

A critical finding of this research is: **No open-source OCR engine currently achieves legally reliable or production-grade transcription on historical, cursive, handwritten Indian land documents out of the box.**

Historical revenue documents in India (such as pre-1970 Patta registers, village 'A' registers, settlement records, and mutation diaries) present extreme challenges:
1. **Non-Standardized Orthography**: Cursive vernacular shorthand, archaic ligatures (e.g., Tamil Grantha characters, Modi script in Maharashtra, Shikasta Urdu in Northern India).
2. **Physical Degradation**: Ink bleeding across porous handmade paper, acidic ink corrosion, wormholes, moisture stains, and faded carbon copies.
3. **Overlapping Annotations**: Marginal scribbles, official stamps, round revenue seals, and signatures cutting across survey numbers and landowner names.

**Architectural Rule**: LandGov AI shall **not claim** automated handwriting transcription without extensive empirical fine-tuning. Any word token with low confidence ($< 70\%$) or identified as handwritten by the layout analyzer will be explicitly flagged as `UNREADABLE_REQUIRES_HUMAN_VERIFICATION`. The system relies on human-in-the-loop (HITL) transcription for such sections.

---

## 4. Recommended Multi-Stage OCR Architecture

Based on student hardware constraints, CPU execution, and Indic script maturity, the recommended architecture is a **Hybrid Two-Tier Pipeline**:

```mermaid
flowchart TD
    Input["Decomposed Page Image (300 DPI)"] --> Pre["OpenCV Preprocessing Pipeline"]
    Pre --> CheckLayout{"Table / Complex Grid?"}
    
    CheckLayout -- "Standard Text / Patta Header" --> Tess["Primary Engine: Tesseract 5.x<br>(Fast, Lightweight, Proven Tamil/Indic LSTM)"]
    CheckLayout -- "Multi-Column Tabular Register" --> TableMod["Secondary Engine: PaddleOCR PP-Structure<br>(Specialized Table Recognition Engine)"]
    
    Tess --> Consolidate["Confidence Scoring & Token Bounding Box Normalization"]
    TableMod --> Consolidate
    
    Consolidate --> ThresholdCheck{"Token Confidence >= 75%?"}
    ThresholdCheck -- "Yes" --> FieldExtractor["Regex & Layout-based Field Extraction"]
    ThresholdCheck -- "No / Ambiguous" --> FlagHITL["Tag for Human Verification Crop Review"]
```

### Justification for the Hybrid Strategy:
1. **Baseline / Phase 1–6 Primary Engine: Tesseract 5.x**:
   - Tesseract provides the absolute lowest barrier to entry for the student development team.
   - It runs reliably in under 4 seconds per page on standard dual-core laptop CPUs without heating or crashing.
   - The `tesseract-ocr-tam` (Tamil) and `tesseract-ocr-hin` (Hindi) language packs are battle-tested for printed revenue typography.
2. **Tabular Extension Engine: PaddleOCR (PP-Structure)**:
   - For village settlement registers and 'A' registers where data is structured strictly in multi-column tables (Survey No., Sub-division, Wet/Dry, Extent, Tax), Tesseract's simple line-finding can merge adjacent columns.
   - In Phase 6/7, PaddleOCR's table module can be evaluated as an optional specialized plugin for table boundary extraction without altering the primary Tesseract baseline.

---

## 5. Benchmarking Roadmap for Phase 6 Implementation

When Phase 6 (OCR Engine Integration) begins, the team must execute controlled empirical benchmarks across a standardized test dataset of 25 representative public gazette and sample land document pages:

1. **Character Error Rate (CER)**: $\text{CER} = \frac{S + D + I}{N}$ across printed English and Tamil segments.
2. **Word Error Rate (WER)**: $\text{WER} = \frac{S_w + D_w + I_w}{N_w}$.
3. **Table Cell Accuracy**: Percentage of correctly identified column-row cells in revenue schedules.
4. **Latency Profile**: Processing time per page at $150$ DPI, $300$ DPI, and $600$ DPI.
5. **Memory Footprint**: Peak RAM consumption during parallel processing of a 10-page document.

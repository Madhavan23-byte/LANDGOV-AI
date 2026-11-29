# LandGov AI — Module 1 | Phase 6
## OCR Engine Integration & Multilingual Text Extraction

### Executive Summary

Phase 6 implements the **Optical Character Recognition (OCR) Engine Integration** for Module 1 (*Legacy Land Document Digitization and Preservation*). This subsystem transforms decomposed and enhanced document raster pages into machine-readable text streams with token-level spatial coordinates, confidence metrics, and Indic transliteration, establishing the evidentiary foundation for downstream structured field extraction in Phase 7.

---

### Core Objectives & Deliverables

| Requirement | Implementation Detail | Status |
| :--- | :--- | :--- |
| **Engine Adapter Interface** | `BaseOCREngine` abstract base class defining `extract_page_text`, `is_available`, and telemetry | **Completed** |
| **Tesseract 5.x Adapter** | `TesseractEngine` wrapping `pytesseract` with timeout controls, PSM modes, and bounding box parsing | **Completed** |
| **Simulated Adapter Fallback** | `SimulatedOCREngine` deterministic provider guaranteeing CI/test repeatability without external binaries | **Completed** |
| **Multilingual Support** | English (`eng`), Tamil (`tam`), and Hindi (`hin`) script handling justified by Phase 0 requirements | **Completed** |
| **ISO 15919 Transliteration** | `IndicTransliterationService` producing Romanized phonetic search representations strictly isolated from raw text | **Completed** |
| **Quality-Aware Ingestion** | Dynamic raster selection: automatically chooses `ENHANCED` derived images when recommended, falling back to `RAW_DECOMPOSED` | **Completed** |
| **Spatial Bounding Boxes** | Full token extraction: `[x, y, w, h]` coordinates, confidence scores (0-100), line/block/paragraph numbering | **Completed** |
| **Evidentiary Data Isolation** | Raw OCR persisted in `ocr_results` with mandatory disclaimer `is_verified = False`, strictly separated from verified records | **Completed** |
| **Idempotency Controls** | Repeat-request handling via `force_reprocess: bool` flag with audit log updates and job tracking | **Completed** |
| **REST API Endpoints** | Document batch and page-level OCR endpoints, result queries, and engine telemetry | **Completed** |
| **Strict Immutability** | Physical files in `storage/originals/`, `storage/decomposed/`, and `storage/derived/` remain 100% bit-identical | **Completed** |

---

### Architectural Position within Module 1

```
+---------------------------------------------------------------------------------------------+
|                                    MODULE 1 PIPELINE                                        |
+---------------------------------------------------------------------------------------------+
|                                                                                             |
|   [Upload Tier]        Phase 3: Secure Ingestion (Original PDF / TIFF / PNG / JPEG)         |
|                                |                                                            |
|                                v                                                            |
|   [Decomposition]      Phase 4: Raster Decomposition & Initial Image Quality Assessment     |
|                                |                                                            |
|                                v                                                            |
|   [Preprocessing]      Phase 5: OpenCV Non-Destructive Image Enhancement                    |
|                                |                                                            |
|                                +----------------------+                                     |
|                                |                      |                                     |
|                                v                      v                                     |
|                        Enhanced Raster         Raw Decomposed                               |
|                     (USE_ENHANCED profile)    (KEEP_ORIGINAL fallback)                      |
|                                |                      |                                     |
|                                +----------+-----------+                                     |
|                                           |                                                 |
|                                           v                                                 |
|   [OCR Extraction]     Phase 6: Engine Integration (Tesseract 5.x / Simulated Fallback)    |
|                                |                                                            |
|                                +---> Spatial Bounding Boxes [x, y, w, h]                    |
|                                +---> Token-Level Confidence Metrics                         |
|                                +---> ISO 15919 Indic Transliteration                        |
|                                +---> Database Persistence (ocr_results table)               |
|                                |                                                            |
|                                v                                                            |
|   [Field Extraction]   Phase 7: Structured Field Extraction & Human Verification (Next)     |
|                                                                                             |
+---------------------------------------------------------------------------------------------+
```

---

### Phase 6 Documentation Index

1. [OCR Engine Architecture](ocr_engine_architecture.md): Adapter design, spatial parsing, and quality-aware routing.
2. [Supported Languages & Setup](supported_languages_and_setup.md): Indic language support, Tesseract host prerequisites, and ISO 15919 transliteration.
3. [API & Data Persistence](api_and_data_persistence.md): Endpoints, database schema, isolation disclaimers, and audit logs.
4. [Testing Report](testing_report.md): Test execution metrics, 111 passing regression tests, and verification evidence.

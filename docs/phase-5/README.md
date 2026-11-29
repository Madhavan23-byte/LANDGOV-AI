# LandGov AI — Module 1 | Phase 5
## Image Enhancement & Preprocessing

---

## 1. Executive Summary

Phase 5 implements the configurable, non-destructive computer vision preprocessing and image enhancement engine for **LandGov AI** — Python-First Integrated Land Record Digitization and Acquisition Intelligence Platform for India.

Historical Indian land records (e.g., centuries-old Patta/Chitta settlement registers, cyclostyled land ceiling notifications, and FMB sketches) suffer from diverse physical degradations: paper yellowing, uneven ink fading, scanner bed rotation, optical noise, and uneven illumination.

Phase 5 addresses these real-world challenges through an OpenCV-driven enhancement pipeline that prepares documents for optimal downstream OCR (Phase 6), while strictly enforcing statutory evidence preservation standards.

### Core Architectural Mandates Enforced

1. **Absolute Immutability of Evidentiary Masters (FR-001, FR-003)**:
   - Original user uploads in `storage/originals/` and decomposed page rasters in `storage/decomposed/` are strictly read-only.
   - Pre- and post-processing cryptographic SHA-256 checks guarantee zero byte modification across previous tiers.
2. **Derived Storage Tier Isolation (FR-004)**:
   - All enhanced rasters are saved exclusively in the derived tier: `storage/derived/{document_id}_p{page_number}_enhanced.png`.
   - Tracked in `document_files` under `file_category = "DERIVED_ENHANCED"`.
3. **Comprehensive Optical Processing Suite (FR-007)**:
   - Rotation deskewing with boundary expansion and paper-matched white border padding.
   - Resolution-aware noise reduction (Bilateral filtering, Fast Non-Local Means, Median filtering).
   - Morphological background illumination flattening to eliminate paper shading and vignetting.
   - Contrast Limited Adaptive Histogram Equalization (CLAHE) for faded handwritten and cyclostyled text.
   - Resolution-aware binarization (Global Otsu, Adaptive Gaussian, and Sauvola thresholding).
   - High-saturation stamp, seal, and annotation color preservation via HSV saturation masking.
4. **Tailored Preprocessing Profiles**:
   - `STANDARD`: General balanced enhancement for typical land records.
   - `FADED`: Aggressive CLAHE and unsharp masking for faint, low-contrast ink.
   - `NOISY`: Non-local means and median filtering for salt-and-pepper grain and scanner dust.
   - `SKEWED`: High-precision rotation correction without corner clipping.
   - `LOW_CONTRAST`: Illumination flattening and dynamic range stretching.
   - `STAMP_PRESERVING`: Preserves official stamps and seals in full color while enhancing text.
   - `BINARIZED`: Clean black-and-white 8-bit rasters for optimal OCR symbol recognition.
5. **Quality Evaluation & Recommendation Engine**:
   - Compares quantitative metrics (blur, contrast, brightness, skew, noise) before and after enhancement.
   - Guard against destructive overprocessing: never assumes enhancement always improves quality; recommends `KEEP_ORIGINAL` if degradation occurs.

---

## 2. Architecture Overview

```mermaid
flowchart TD
    DecompPage["Decomposed Page (storage/decomposed/)"] --> Service["ProcessingService.enhance_page()"]
    
    subgraph "Integrity & Pre-checks"
        Service --> HashCheckPre["Verify Original & Decomposed SHA-256 (Pre-run)"]
        HashCheckPre --> Decode["Decode to NumPy Matrix (cv2.imdecode)"]
    end

    subgraph "Enhancement Engine (ImageEnhancer)"
        Decode --> Deskew["1. Deskew (Affine Warp + Boundary Expansion)"]
        Deskew --> StampSep["Extract Color Stamp Mask (HSV Saturation > 55)"]
        Deskew --> Gray["2. Grayscale Conversion"]
        Gray --> Denoise["3. Denoising (Bilateral / Fast NL / Median)"]
        Denoise --> Illum["4. Background Illumination Flattening (Morphological Dilation)"]
        Illum --> CLAHE["5. Dynamic Range & Contrast (CLAHE clip=2.0..3.5)"]
        CLAHE --> Sharpen["6. Edge Sharpening (Unsharp Masking)"]
        Sharpen --> Binarize{"Binarization Requested?"}
        Binarize -->|Yes| BinOp["Otsu / Adaptive / Sauvola Thresholding"]
        Binarize -->|No| EnhancedGray["Enhanced Grayscale Raster"]
        BinOp --> Composite
        EnhancedGray --> Composite["7. Composite Stamp & Seal Color Channels"]
        StampSep --> Composite
    end

    subgraph "Evaluation & Derived Persistence"
        Composite --> MetricsCalc["Compute Optical Metrics (Blur, Contrast, Skew, Noise)"]
        MetricsCalc --> Evaluator{"Improved Quality & Within Safety Bounds?"}
        Evaluator -->|Yes| RecEnhanced["Recommendation: USE_ENHANCED"]
        Evaluator -->|No| RecOriginal["Recommendation: KEEP_ORIGINAL"]
        RecEnhanced --> SaveDerived["Save storage/derived/{doc_id}_p{n}_enhanced.png"]
        RecOriginal --> SaveDerived
        SaveDerived --> HashCheckPost["Verify Original & Decomposed SHA-256 (Post-run)"]
        HashCheckPost --> CommitDB["Update DocumentPage + DocumentFile + ProcessingJob"]
    end
```

---

## 3. Technology Stack & Environment

- **Web Framework**: FastAPI 0.115.6 + Starlette
- **Computer Vision & Processing**: `opencv-python-headless` 4.10.0.84 + `numpy` 2.2.5
- **Image Encoding**: `Pillow` 11.0.0
- **Database Engine**: PostgreSQL 16 (`postgresql+asyncpg`)
- **ORM & Models**: SQLAlchemy 2.0.36 (`Document`, `DocumentFile`, `DocumentPage`, `ProcessingJob`)
- **Runtime**: Python 3.12.10
- **Test Suite**: Pytest 8.3.4 (93 passed tests) + `pytest-asyncio`
- **Code Linter**: Ruff 0.8+ (Zero lint errors, 100% formatted)

---

## 4. Phase 5 Documentation Suite

The complete Phase 5 technical documentation suite consists of:

1. [README.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-5/README.md) — Phase overview, architecture diagram, and index (this document).
2. [pipeline_architecture.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-5/pipeline_architecture.md) — Processing pipeline mechanics, storage isolation, and immutability guarantees.
3. [preprocessing_methods_and_profiles.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-5/preprocessing_methods_and_profiles.md) — Mathematical definitions, OpenCV algorithms, profiles, and color stamp preservation.
4. [quality_comparison_and_recommendation.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-5/quality_comparison_and_recommendation.md) — Before/after optical metrics, noise estimation, and decision rationale.
5. [testing_report.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/phase-5/testing_report.md) — Pytest test coverage report, unit tests, integration tests, and verification matrix.

---

## 5. Scope Boundary Compliance

In strict compliance with project boundaries:
- **No OCR Execution (Phase 6)**: Tesseract, PaddleOCR, text extraction, token confidence scoring, and Indic script transliteration remain deferred to Phase 6.
- **No Structured Extraction or Web UI (Phase 7+)**: Revenue field extraction, confidence scoring, reconciliation, and frontend UI remain scheduled for later phases.
- **All Previous Work Preserved**: Phase 0 blueprints, Phase 1 backend foundations, Phase 2 data models, Phase 3 upload pipelines, and Phase 4 decomposition engines remain completely intact.

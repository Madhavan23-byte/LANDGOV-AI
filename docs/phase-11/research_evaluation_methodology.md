# Phase 11: Research Evaluation Methodology

This document details the scientific evaluation framework, ground-truth corpus composition, mathematical error formulations, and annotation protocol for empirical benchmarking of Module 1 (Legacy Land Document Digitization and Preservation).

---

## 1. Ground-Truth Benchmark Dataset

The evaluation dataset consists of 5 canonical Indian land record typologies representing the three official scripts supported by LandGov AI (Latin/English, Tamil Unicode, and Devanagari/Hindi Unicode), as well as challenging archival degradation conditions:

| Sample ID | Title / Typology | Primary Script / Languages | Classification Category | Distinct Words | Characters | Ground Truth Source Standard |
| :--- | :--- | :--- | :--- | :---: | :---: | :--- |
| `EN_GAZETTE_001` | Central Gazette Land Acquisition (Sec 11) | Latin (`eng`) | Printed Legal Statutory | 52 | 443 | The Gazette of India (eGazette), RFCTLARR Act 2013 |
| `TN_PATTA_002` | Tamil Nadu Patta Passbook Extract | Tamil & Latin (`tam+eng`) | Printed Revenue Record | 37 | 288 | Tamil Nadu Patta Pass Book Act, 1983 (AnyTamil / AnyData) |
| `HI_KHATAUNI_003` | Uttar Pradesh Khatauni (Record of Rights) | Devanagari & Latin (`hin+eng`) | Printed Revenue Record | 34 | 268 | Uttar Pradesh Revenue Code 2006 / Bhulekh ROR |
| `DEGRADED_SKEW_004`| Historical Settlement Register (1982) | Latin (`eng`) | Degraded Archival Scan | 33 | 265 | District Collectorate Archives (Historical Revenue Survey) |
| `HANDWRITTEN_005` | Field Surveyor Endorsement Notes | Latin (`eng`) | Handwritten Field Notes | 30 | 207 | Field Measurement Book (FMB) Surveyor Endorsement |
| **Total Corpus** | **5 Canonical Test Scenarios** | **3 Scripts (Eng, Tam, Hin)**| **Multimodal Typologies** | **206** | **1,531** | **Authoritative Statutory Standards** |

### Synthetic Generation & Provenance Architecture
- **Synthetic Vector Documents**: To guarantee deterministic, hermetic CI test execution without requiring multi-gigabyte scanned archives or leaking confidential landholder PII, all 5 test scenarios are generated programmatically via `app.evaluation.dataset.generate_benchmark_dataset` using PyMuPDF (`fitz`).
- **Real-World Degradation Simulation**:
  - `DEGRADED_SKEW_004` synthetically introduces paper yellowing (`#f4ecd8`), Gaussian contrast dampening, and historical scan artifacts.
  - `HANDWRITTEN_005` synthetically models skewed survey marginalia with rotated coordinates and unconstrained cursive text simulation.
- **Engine Baseline Distinction**:
  - In CI/testing environments without system-level Tesseract binaries or Indic language packs (`tam.traineddata`, `hin.traineddata`), the suite executes against `SimulatedOCREngine`.
  - Native multi-lingual OCR on physical scans with native Tesseract is classified as **NOT EVALUATED (Missing Host Tesseract Engine and Indic Traineddata Language Packs in Test Environment)**.

---

## 2. Evaluation Metrics & Mathematical Formulations

### A. Character Error Rate (CER)
Character Error Rate evaluates optical character recognition fidelity at the individual character glyph level based on Levenshtein edit distance:

$$\text{CER} = \frac{S_c + D_c + I_c}{N_c}$$

Where:
- $S_c$: Count of character substitutions
- $D_c$: Count of character deletions
- $I_c$: Count of character insertions
- $N_c$: Total character count in authoritative ground truth reference string

### B. Word Error Rate (WER)
Word Error Rate evaluates token-level transcription accuracy across whitespace-delimited words:

$$\text{WER} = \frac{S_w + D_w + I_w}{N_w}$$

Where $N_w$ is the total count of word tokens in the reference string.

### C. Structured Field Extraction (Precision, Recall, F1)
For structured revenue fields ($\text{Survey Number}$, $\text{Subdivision}$, $\text{Patta Number}$, $\text{Village}$, $\text{Taluk}$, $\text{District}$, $\text{Owner Name}$, $\text{Extent}$):

$$\text{Precision} = \frac{\text{True Positives}}{\text{True Positives} + \text{False Positives}}$$

$$\text{Recall} = \frac{\text{True Positives}}{\text{True Positives} + \text{False Negatives}}$$

$$\text{F}_1\text{-score} = 2 \times \frac{\text{Precision} \times \text{Recall}}{\text{Precision} + \text{Recall}}$$

**Scoring Criteria**:
- **True Positive (TP)**: The extracted key exists in ground truth and the normalized extracted value matches or contains the authoritative target value.
- **False Positive (FP)**: The extracted key is invalid, or the extracted value contradicts the ground truth value.
- **False Negative (FN)**: An authoritative field defined in the ground truth was completely missed or extracted as `None`.

---

## 3. Latency & Throughput Measurement Protocol

To ensure rigorous benchmarking, LandGov AI distinguishes between three distinct timing metrics:

1. **Total Benchmark Suite Wall-Clock Duration**:
   $$T_{\text{wall}} = t_{\text{end}} - t_{\text{start}}$$
   Measures the complete benchmark runner lifecycle from invocation to completion, including synthetic PDF generation, disk writes, image loading, evaluation of all 5 documents, and JSON report persistence. Recorded as **6.04 seconds**.
2. **Wall-Clock Processing Throughput**:
   $$\text{Throughput}_{\text{wall}} = \frac{N_{\text{samples}}}{T_{\text{wall}}} = \frac{5\text{ pages}}{6.04\text{ s}} \approx \mathbf{0.83\text{ pages / second}}$$
3. **End-to-End Pipeline Latency Per Page**:
   $$T_{\text{pipeline}} = t_{\text{decomp}} + t_{\text{enhancement}} + t_{\text{ocr}} + t_{\text{extraction}}$$
   The cumulative execution latency for a single document page traversing all four pipeline stages sequentially. Mean corpus pipeline latency is **1,138.48 ms (~1.14 s)**, yielding an algorithmic pipeline throughput of **0.878 pages / second**.

---

## 4. Preprocessing Comparison Protocol

To evaluate the efficacy of OpenCV enhancement, each document is evaluated under two distinct pipelines:
1. **Raw OCR Pipeline**:
   - PDF is rendered directly to 300 DPI PNG raster.
   - Image is fed directly into OCR without preprocessing.
   - Raw CER, WER, and confidence are recorded.
2. **Enhanced OCR Pipeline**:
   - 300 DPI PNG raster undergoes non-destructive OpenCV preprocessing:
     - Grayscale conversion
     - Bilateral filter denoising ($d=9, \sigma_{\text{color}}=75, \sigma_{\text{space}}=75$)
     - Background illumination normalization via morphological opening
     - Contrast Limited Adaptive Histogram Equalization (CLAHE, clip limit = 2.0, grid = $8 \times 8$)
     - Hough-based deskewing ($\pm 15^\circ$ range)
   - Preprocessed image is fed into OCR.
   - Delta is calculated: $\Delta \text{CER} = \text{CER}_{\text{raw}} - \text{CER}_{\text{enh}}$.

---

## 5. Human Review Telemetry Protocol

Human review efficiency is evaluated through simulated verification decisions:

$$\text{Correction Rate} = \frac{\text{Fields Modified by Reviewer}}{\text{Total Ground Truth Fields}} = \frac{\text{FP} + \text{FN}}{\text{Total Fields}}$$

$$\text{Unresolved Rate} = \frac{\text{Fields Flagged as Unreadable / Ambiguous}}{\text{Total Fields}}$$

$$\text{Simulated Review Latency} = \text{Count of Corrections} \times 4,500\,\text{ms (Empirical Human Inspection Benchmark)}$$

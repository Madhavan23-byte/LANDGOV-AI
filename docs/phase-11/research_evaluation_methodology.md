# Phase 11: Research Evaluation Methodology

This document details the scientific evaluation framework, ground-truth corpus composition, mathematical error formulas, and annotation protocol for empirical benchmarking of Module 1.

---

## 1. Ground-Truth Benchmark Dataset

The evaluation dataset consists of 5 canonical Indian land record typologies representing the three official scripts supported by LandGov AI (Latin/English, Tamil Unicode, and Devanagari/Hindi Unicode), as well as challenging archival degradation conditions:

| Sample ID | Title / Typology | Primary Script / Languages | Classification Category | Distinct Words | Characters |
| :--- | :--- | :--- | :--- | :---: | :---: |
| `EN_GAZETTE_001` | Central Gazette Land Acquisition (Sec 11) | Latin (`eng`) | Printed Legal Statutory | 52 | 443 |
| `TN_PATTA_002` | Tamil Nadu Patta Passbook Extract | Tamil & Latin (`tam+eng`) | Printed Revenue Record | 37 | 288 |
| `HI_KHATAUNI_003` | Uttar Pradesh Khatauni (Record of Rights) | Devanagari & Latin (`hin+eng`) | Printed Revenue Record | 34 | 268 |
| `DEGRADED_SKEW_004`| Historical Settlement Register (1982) | Latin (`eng`) | Degraded Archival Scan | 33 | 265 |
| `HANDWRITTEN_005` | Field Surveyor Endorsement Notes | Latin (`eng`) | Handwritten Field Notes | 30 | 207 |
| **Total Corpus** | **5 Canonical Test Scenarios** | **3 Scripts (Eng, Tam, Hin)**| **Multimodal Typologies** | **206** | **1,531** |

---

## 2. Evaluation Metrics & Mathematical Formulations

### A. Character Error Rate (CER)
Character Error Rate evaluates optical character recognition fidelity at the individual character glyph level based on Levenshtein edit distance:

$$\text{CER} = \frac{S_c + D_c + I_c}{N_c}$$

Where:
- $S_c$: Count of character substitutions
- $D_c$: Count of character deletions
- $I_c$: Count of character insertions
- $N_c$: Total character count in authoritative ground truth reference

### B. Word Error Rate (WER)
Word Error Rate evaluates token-level transcription accuracy:

$$\text{WER} = \frac{S_w + D_w + I_w}{N_w}$$

Where $N_w$ is the total count of whitespace-delimited word tokens in the reference string.

### C. Structured Field Extraction (Precision, Recall, F1)
For structured revenue fields ($\text{Survey Number}$, $\text{Subdivision}$, $\text{Patta Number}$, $\text{Village}$, $\text{Taluk}$, $\text{District}$, $\text{Owner Name}$, $\text{Extent}$):

$$\text{Precision} = \frac{\text{True Positives}}{\text{True Positives} + \text{False Positives}}$$

$$\text{Recall} = \frac{\text{True Positives}}{\text{True Positives} + \text{False Negatives}}$$

$$\text{F}_1\text{-score} = 2 \times \frac{\text{Precision} \times \text{Recall}}{\text{Precision} + \text{Recall}}$$

A field is scored as **True Positive** when the extracted key exists in ground truth and the extracted value matches or contains the authoritative target value without ambiguity.

---

## 3. Preprocessing Comparison Protocol

To evaluate the efficacy of OpenCV enhancement, each document is evaluated under two distinct pipelines:
1. **Raw OCR Pipeline**:
   - PDF is rendered directly to 300 DPI PNG raster.
   - Image is fed directly into Tesseract OCR without preprocessing.
   - CER, WER, and confidence are recorded.
2. **Enhanced OCR Pipeline**:
   - 300 DPI PNG raster undergoes non-destructive OpenCV preprocessing:
     - Grayscale conversion
     - Bilateral filter denoising
     - Background illumination normalization
     - Contrast Limited Adaptive Histogram Equalization (CLAHE, clip limit = 2.0)
     - Deskewing (Hough transform / minimum area bounding box)
   - Preprocessed image is fed into Tesseract OCR.
   - Metrics are recorded and delta ($\Delta \text{CER} = \text{CER}_{\text{raw}} - \text{CER}_{\text{enh}}$) is calculated.

---

## 4. Human Review Telemetry Simulation

Human review efficiency is evaluated through simulated verification decisions:

$$\text{Correction Rate} = \frac{\text{Fields Modified by Reviewer}}{\text{Total Fields Evaluated}}$$

$$\text{Unresolved Rate} = \frac{\text{Fields Flagged as Unreadable or Ambiguous}}{\text{Total Fields Evaluated}}$$

$$\text{Simulated Latency} = \text{Count of Corrections} \times 4,500\,\text{ms (Empirical Human Inspection Benchmark)}$$

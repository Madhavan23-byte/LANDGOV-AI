# LandGov AI — Confidence Scoring & Explainability

### Mathematical Confidence Formulation

Phase 7 calculates an empirical confidence score ($0.0 \dots 100.0$) for every extracted entity. Rather than relying on black-box heuristics, the confidence score blends two distinct signals:
1. **Rule Specificity ($C_{\text{pattern}}$)**: Structural reliability of the regex or keyword anchor.
2. **OCR Token Confidence ($C_{\text{ocr}}$)**: Mean recognition accuracy assigned by the underlying OCR engine to the localized word tokens.

$$\text{Confidence Score} = w_p \cdot C_{\text{pattern}} + w_t \cdot C_{\text{ocr}}$$

Where:
- $w_p = 0.40$ (Pattern anchor weight)
- $w_t = 0.60$ (OCR recognition weight)

#### Rule Specificity Baseline Table

| Extraction Technique | Base Pattern Score ($C_{\text{pattern}}$) | Rationale |
| :--- | :--- | :--- |
| **ULPIN 14-Char Check** | $98.0$ | Strict alphanumeric checksum and length constraint |
| **State Name Match** | $96.0$ | Exact dictionary match against official State registry |
| **Composite Survey/Subdiv** | $95.0$ | Dual-token anchor with delimiter (`/`) |
| **Composite Acre/Cent** | $94.0$ | Paired numerical anchors with explicit unit keywords |
| **Registration Date** | $94.0$ | Explicit keyword anchor + date format validation |
| **Patta Number Anchor** | $92.0$ | Explicit Patta keyword followed by numeric sequence |
| **Revenue Dot Extent** | $92.0$ | Characteristic three-component numerical dot format |
| **District / Taluk / Village**| $90.0$ | Standard administrative delimiter match |
| **Pattadar / Owner Name** | $88.0$ | Proper noun matched after formal title anchor |
| **Standalone Survey No** | $90.0$ | Single survey anchor without subdivision context |
| **Standalone Subdivision** | $88.0$ | Single subdivision anchor without primary survey |
| **Four-Sided Boundaries** | $85.0$ | Spatial cardinal direction description |

---

### Spatial Bounding Box Derivation

Every extracted field is physically localized on the source document page raster.

#### Spatial Bounding Algorithm
1. The extractor extracts target text tokens from the evidence string:
   $$\mathcal{T}_{\text{match}} = \{ t_1, t_2, \dots, t_k \}$$
2. The page's spatial token index is searched for matching tokens.
3. The minimum bounding rectangle enclosing all matching tokens is calculated:
   $$x_{\min} = \min_{t \in \mathcal{T}} (t.x)$$
   $$y_{\min} = \min_{t \in \mathcal{T}} (t.y)$$
   $$x_{\max} = \max_{t \in \mathcal{T}} (t.x + t.w)$$
   $$y_{\max} = \max_{t \in \mathcal{T}} (t.y + t.h)$$
4. Final spatial coordinates:
   $$\text{Bounding Box} = [x_{\min}, y_{\min}, x_{\max} - x_{\min}, y_{\max} - y_{\min}]$$

These pixel coordinates enable downstream UI viewers to draw interactive bounding highlights over original scans when human reviewers inspect extracted records in Phase 8.

---

### Forensic Provenance Window

To ensure judicial validity, every extracted field records:
- `evidence_text`: The surrounding sentence, line, or phrase containing the match.
- `extraction_method`: The exact parser rule applied (e.g. `COMPOSITE_SPLIT`, `UNIT_PATTERN_MATCH`, `DOT_NOTATION_HECTARES`).
- `extractor_version`: Semantic version of the parser suite (`"1.0.0"`).
- `extracted_at`: UTC timestamp of extraction execution.
- `source_ocr_result_id`: Cryptographic foreign-key linkage back to the raw OCR record.

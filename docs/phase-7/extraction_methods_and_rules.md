# LandGov AI — Extraction Methods & Rule-Based Logic

### Methodology & Philosophy

In accordance with Phase 0 architectural directives, information extraction for land governance documents must prioritize **deterministic explainability**, **forensic auditability**, and **jurisprudential defensibility**. Unconstrained generative LLM extraction introduces hallucination risks, non-deterministic outputs, and opaque reasoning that are unacceptable in judicial land dispute proceedings.

Therefore, Phase 7 implements a **modular, pattern-based, and context-aware extraction pipeline** with strict mathematical token localization and explainable scoring.

---

### Pipeline Architecture

```
                             +------------------------+
                             |   ExtractionContext    |
                             |  (Raw Text + Tokens)   |
                             +------------------------+
                                          |
        +------------------+--------------+------------------+------------------+
        |                  |                                 |                  |
        v                  v                                 v                  v
+---------------+  +---------------+                 +---------------+  +---------------+
|SurveyExtractor|  |JurisdictionExt|                 |ExtentExtractor|  |DateExtractor  |
+---------------+  +---------------+                 +---------------+  +---------------+
        |                  |                                 |                  |
        +------------------+--------------+------------------+------------------+
                                          |
                                          v
                             +------------------------+
                             | Pipeline Deduplication | (Highest Confidence Selected)
                             +------------------------+
                                          |
                                          v
                             +------------------------+
                             |   Database & Schemas   | (is_verified = False)
                             +------------------------+
```

---

### Extractor Mechanics

#### 1. Survey & Subdivision Parsing
- **Composite Regex Anchor**: Identifies composite structures such as `Survey No: 142/5`, `புல எண்: 198/4A`, or `खसरा संख्या १२४/२`.
- **Composite Splitting**: Generates three distinct records:
  1. `SURVEY_SUBDIVISION`: Complete notation (`"142/5A"`)
  2. `SURVEY_NUMBER`: Numerical parcel identifier (`"142"`)
  3. `SUBDIVISION`: Sub-parcel division (`"5A"`)
- **Devanagari Numeral Conversion**: Automatically converts Devanagari digits (`०, १, २, ३, ४, ५, ६, ७, ८, ९`) to standard Arabic numerals (`0-9`) while preserving original script characters in the raw value.
- **Standalone Fallbacks**: Executes standalone survey or subdivision patterns only if composite anchors are absent on the page.

#### 2. Administrative Jurisdiction Normalization
- **Negative Lookbehind Guards**: Employs negative lookbehind assertions in vernacular regex patterns to prevent false sub-string matches. For example, in Tamil, `(?<!மா)வட்டம்` prevents `மாவட்டம்` (District) from matching the pattern for `வட்டம்` (Taluk).
- **Line-Boundary Isolation**: Value capture groups use horizontal whitespace `[ \t]` rather than multi-line `\s`, preventing expressions from greedily consuming subsequent lines.
- **Unicode Fidelity**: Personal and administrative names extracted in Tamil (`காஞ்சிபுரம்`) and Hindi (`लखनऊ`) remain strictly in their native Unicode script, preventing lossy machine translation.

#### 3. Land Extent & Unit Canonicalization
- **Composite Acre-Cent Extraction**: Evaluates phrases such as `"2 Acres 40 Cents"` or `"1 ஏக்கர் 25 சென்ட்"`. Converts cents to hundredths of an acre ($1 \text{ Acre} = 100 \text{ Cents}$) to produce normalized decimal values:
  $$\text{Normalized Extent} = \text{Acres} + \frac{\text{Cents}}{100}$$
- **Revenue Dot Notation**: Parses Tamil Nadu revenue register format: `0.45.0` (Hectares . Ares . Square Meters):
  $$\text{Normalized Hectares} = \text{Hectares} + \frac{\text{Ares}}{100} + \frac{\text{Sq.M}}{10,000}$$
- **Traditional Unit Catalog**: Explicitly identifies regional units including Guntha (Maharashtra/Karnataka: 1/40th acre), Bigha/Biswa (North India), and Grounds (Tamil Nadu: 2,400 sq.ft).

#### 4. ISO 8601 Date Parsing & Range Boundaries
- Supports `DD/MM/YYYY`, `DD-MM-YYYY`, `DD.MM.YYYY`, and `YYYY-MM-DD`.
- Emits standardized ISO 8601 strings: `YYYY-MM-DD`.
- **Validation Constraints**:
  - $1 \le \text{Month} \le 12$
  - $1 \le \text{Day} \le 31$
  - $1850 \le \text{Year} \le 2030$
- Malformed dates (e.g. `35/14/2023`) are rejected, guaranteeing zero hallucinated date values.

---

### Pipeline Deduplication & Ranking

When multiple patterns or extractors match overlapping spans or produce duplicate field keys:
1. Candidate entities are grouped by `field_key`.
2. The entity with the highest `confidence_score` is retained.
3. If candidate scores are identical, the entity with greater evidence specificity is selected.
4. Extracted fields are sorted deterministically by semantic category and field key.

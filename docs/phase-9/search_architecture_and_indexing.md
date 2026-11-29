# Search Architecture and Indexing Strategy

## 1. Architectural Overview

The LandGov AI search engine leverages PostgreSQL 16's native inverted indexing capabilities to achieve sub-50ms query latencies over multi-million-character land document corpora without incurring the operational overhead or eventual-consistency drift of an external search cluster (e.g., Elasticsearch).

```
                      +-----------------------------+
                      |   Client Search Query       |
                      |   (q, survey_no, tag, etc.) |
                      +--------------+--------------+
                                     |
                                     v
                      +-----------------------------+
                      |    FastAPI Search Endpoint  |
                      |    (RBAC & Param Validation)|
                      +--------------+--------------+
                                     |
                                     v
                      +-----------------------------+
                      |       SearchService         |
                      | (Pagination, Scoring, Audit)|
                      +--------------+--------------+
                                     |
                                     v
                      +-----------------------------+
                      |      SearchRepository       |
                      | (Multi-tier candidate match)|
                      +--------------+--------------+
                                     |
        +----------------------------+----------------------------+
        |                            |                            |
        v                            v                            v
+---------------+            +---------------+            +---------------+
| VerifiedField |            |ExtractedField |            |   OCRResult   |
|   (Tier 1)    |            |   (Tier 2)    |            |   (Tier 3)    |
| Score: 140-150|            | Score: 75-80  |            | Score: 60-80  |
+---------------+            +---------------+            +---------------+
```

---

## 2. PostgreSQL `pg_trgm` GIN Indexing

Land records in India present distinct search challenges:
- Composite alphanumeric survey numbers (e.g., `142/2B`, `88/1क`, `142/2A1`).
- Multi-lingual text in Tamil, Hindi, and English with inflectional suffixes.
- Standard English full-text search stemmers (like Porter) corrupt Indic character tokens and non-standard alphanumeric land designations.

To solve this, Phase 9 utilizes the PostgreSQL `pg_trgm` extension with Generalized Inverted Index (GIN) trigram operator classes (`gin_trgm_ops`). Trigram indexing breaks strings into 3-character sequences, enabling fast substring (`ILIKE '%query%'`) and regular expression matches with zero loss of Indic morphemes.

### Applied Indexes in Migration `e7b3910c5a21`:

```sql
-- 1. Full OCR Text Trigram Index
CREATE INDEX idx_ocr_results_raw_text_trgm 
ON ocr_results 
USING gin (extracted_raw_text gin_trgm_ops);

-- 2. Verified Field Value Trigram Index
CREATE INDEX idx_verified_fields_val_trgm 
ON verified_fields 
USING gin (verified_value gin_trgm_ops);

-- 3. Machine Extracted Field Value Trigram Index
CREATE INDEX idx_extracted_fields_val_trgm 
ON extracted_fields 
USING gin (raw_field_value gin_trgm_ops);

-- 4. Document Tags Trigram Index
CREATE INDEX idx_document_tags_tag_name_trgm 
ON document_tags 
USING gin (tag_name gin_trgm_ops);

-- 5. Document Tag Foreign Key and Unique Constraints
CREATE INDEX idx_document_tags_doc_id 
ON document_tags (document_id);

CREATE UNIQUE INDEX uq_document_tags_doc_tag 
ON document_tags (document_id, tag_name);
```

---

## 3. Evidentiary Provenance Tiering & Scoring Model

Land records carry significant legal weight. Search hits are scored and prioritized according to evidentiary certainty:

| Tier | Source Entity | Priority / Score | Description |
| :--- | :--- | :--- | :--- |
| **HUMAN_VERIFIED** | `VerifiedField` | **140.0 - 150.0** | Certified by a human reviewer; legally authoritative. `is_verified=True`. |
| **DOCUMENT_METADATA** | `Document` | **90.0 - 95.0** | Matched against official file number or original filename. |
| **MACHINE_EXTRACTED**| `ExtractedField`| **75.0 - 80.0** | Extracted by regex/ML model; pending review. `is_verified=False`. |
| **RAW_OCR** | `OCRResult` | **60.0 - 80.0** | Found in raw OCR text stream; baseline score + `0.2 * confidence`. `is_verified=False`. |
| **ORGANIZATIONAL_TAG**| `DocumentTag` | **70.0** | Matched via assigned administrative tag. |

### Strict Legal Mode (`is_verified_only=True`)
When a revenue officer or legal auditor requires certified evidence, passing `is_verified_only=true` disables fallbacks to `ExtractedField` and `OCRResult`, ensuring that only documents with human-signed `VerifiedField` records appear in the search response.

---

## 4. Snippet Generation & Highlighting

The `generate_snippet` function generates localized context windows with case-preserving `<b>query</b>` tags:

```python
def generate_snippet(full_text: str, query: str, window_chars: int = 50) -> str:
    # Unicode-aware case-insensitive boundary search
    pattern = re.compile(re.escape(query), re.IGNORECASE)
    match = pattern.search(full_text)
    if not match:
        return full_text[: window_chars * 2] + "..."

    start, end = match.span()
    prefix = full_text[max(0, start - window_chars):start]
    suffix = full_text[end:min(len(full_text), end + window_chars)]
    
    return f"...{prefix}<b>{match.group(0)}</b>{suffix}..."
```

This guarantees accurate visual emphasis across English words, Tamil ligatures (`செந்தில்`), and Hindi conjuncts (`रामकुमार`).

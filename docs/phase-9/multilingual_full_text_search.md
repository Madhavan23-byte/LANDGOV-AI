# Multi-Lingual Full-Text Search in LandGov AI

## 1. Challenge of Multi-Script Land Records in India

Indian land records originate from diverse revenue jurisdictions and administrative traditions:
- **Tamil Nadu**: Documents written in Tamil script (`தமிழ்`), featuring specific revenue terminology such as பட்டா (Patta), சிட்டா (Chitta), புல எண் (Survey No), நஞ்சை (Wetland), புஞ்சை (Dryland).
- **Uttar Pradesh / Northern India**: Documents written in Devanagari script (`हिन्दी`), featuring terms like खसरा (Khasra), खतौनी (Khatauni), खातेदार (Khatedar), रकबा (Rakba).
- **Central Registries**: English language records or bilingual documents containing composite alphanumeric designations (e.g., `142/2B`, `88/1क`).

Traditional PostgreSQL `tsvector` full-text search requires dictionary configuration (`english`, `simple`) that fails to index Indic agglutinative morphology accurately and often strips Indic vowels or diacritics.

---

## 2. Trigram-Based Unicode Matching

By adopting PostgreSQL's `pg_trgm` GIN indexing and Python Unicode regex matching:
1. **Preservation of Original Unicode**: Text is stored and indexed in pristine Unicode UTF-8 format without transliteration or lossy phonetic transformation.
2. **Sub-string and Partial Root Matching**:
   - Querying `சேலை` matches `சேலையூர்` (Selaiyur).
   - Querying `राम` matches `रामकुमार सिंह` (Ramkumar Singh).
   - Querying `142` matches `142/2B`, `142/1`, and `142`.
3. **Case-Insensitive Context Snippets**:
   Highlighting markers (`<b>...</b>`) are injected directly around the matched tokens while preserving the original casing of the underlying document text.

---

## 3. Fallback Hierarchy Across Multi-Lingual Layers

When a user submits a query `q`:
```
Step 1: Check Document Metadata
   |---> Match in `original_filename` or `file_number` (Tier: DOCUMENT_METADATA)
Step 2: Check Human Verified Fields
   |---> Match in `verified_value` (Tier: HUMAN_VERIFIED, is_verified: True)
Step 3: Check Machine Extracted Fields (if not is_verified_only)
   |---> Match in `raw_field_value` (Tier: MACHINE_EXTRACTED, is_verified: False)
Step 4: Check Raw OCR Streams (if not is_verified_only)
   |---> Match in `extracted_raw_text` (Tier: RAW_OCR, is_verified: False)
```

This guarantees that unindexed terms or miscellaneous marginal notes (e.g., `घाटमपुर`, canal descriptions, court stay references) that were not extracted into structured key-value pairs are still 100% discoverable through the raw OCR text layer.

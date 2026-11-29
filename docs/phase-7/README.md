# LandGov AI — Module 1 | Phase 7
## Structured Information Extraction

### Executive Summary

Phase 7 implements the **Structured Information Extraction Subsystem** for Module 1 (*Legacy Land Document Digitization and Preservation*). Building directly upon the multi-lingual OCR engine integration established in Phase 6, Phase 7 converts unstructured and semi-structured OCR text streams and spatial token coordinates into discrete, typed, explainable land record entities.

All extracted data is stored with rigorous cryptographic provenance, spatial bounding boxes, and evidence text windows, while maintaining complete legal segregation between automated machine observations and authoritative human-verified records.

---

### Core Objectives & Deliverables

| Requirement | Implementation Detail | Status |
| :--- | :--- | :--- |
| **Modular Extractor Framework** | `BaseFieldExtractor` abstract base class with `ExtractionContext` and spatial token mapping | **Completed** |
| **Parcel Identifiers** | `SurveyIdentifierExtractor` parsing survey numbers, subdivisions, composite notation, patta numbers, and 14-digit ULPINs | **Completed** |
| **Administrative Jurisdictions** | `AdministrativeJurisdictionExtractor` identifying State, District, Taluk (Tehsil), and Revenue Village | **Completed** |
| **Party & Landholder Details** | `PartyDetailsExtractor` extracting Pattadar/Owner names, parent/spouse names, and relationship types | **Completed** |
| **Land Extent & Unit Normalization** | `LandExtentExtractor` standardizing metric (Hectares, Ares, Sq.M) and traditional units (Acres, Cents, Grounds, Bigha, Guntha, Sq.Ft) | **Completed** |
| **Document Dates & Metadata** | `DocumentDateExtractor` parsing registration and issue dates, normalizing to ISO 8601 (`YYYY-MM-DD`) with range validation | **Completed** |
| **Boundary Descriptions** | `BoundaryDetailsExtractor` capturing four-boundary descriptions (North, South, East, West) | **Completed** |
| **Multilingual Script Preservation** | Preserves original Unicode text in English, Tamil, and Hindi without silent translation or transliteration of names | **Completed** |
| **Explainability & Provenance** | Every field includes spatial bounding box `[x, y, w, h]`, confidence score ($0.0 \dots 100.0$), extraction method, and evidence context | **Completed** |
| **Evidentiary Legal Segregation** | Persisted in `ExtractedField` with `is_verified = False` strictly enforced; separated from `verified_fields` | **Completed** |
| **REST API & Phase 0 Alignment** | Endpoints for document and page extraction; `GET /api/v1/documents/{id}/fields` strictly matches Phase 0 Section 4.1 | **Completed** |
| **Strict Immutability** | Physical files in `storage/originals/`, `storage/decomposed/`, and `storage/derived/` remain 100% bit-identical | **Completed** |

---

### Architectural Position within Module 1

```
+---------------------------------------------------------------------------------------------+
|                                    MODULE 1 PIPELINE                                        |
+---------------------------------------------------------------------------------------------+
|                                                                                             |
|   [Phase 3: Ingestion]    Immutable Document Upload & Original Archival                     |
|                                |                                                            |
|   [Phase 4: Decompose]    PyMuPDF Rasterization & Image Quality Assessment (IQA)            |
|                                |                                                            |
|   [Phase 5: Preprocess]   OpenCV Non-Destructive Image Enhancement (Deskew, CLAHE, Denoise) |
|                                |                                                            |
|   [Phase 6: OCR Engine]   Tesseract 5.x / Simulated Engine + ISO 15919 Transliteration      |
|                                |                                                            |
|                                v                                                            |
|   [Phase 7: Extraction]   Structured Information Extraction (Current Phase)                 |
|                                |                                                            |
|                                +---> SurveyIdentifierExtractor (Survey, Subdiv, Patta, ULPIN) |
|                                +---> AdministrativeJurisdictionExtractor (State, Dist, Taluk) |
|                                +---> PartyDetailsExtractor (Pattadar, S/o, W/o, D/o)        |
|                                +---> LandExtentExtractor (Acres, Cents, Ha, Sq.Ft Normalization) |
|                                +---> DocumentDateExtractor (ISO 8601 YYYY-MM-DD)            |
|                                +---> BoundaryDetailsExtractor (Four-Sided Legal Boundaries) |
|                                |                                                            |
|                                +---> Database Persistence (extracted_fields table)          |
|                                +---> Audit Trail & ProcessingJob (PENDING_REVIEW)            |
|                                |                                                            |
|                                v                                                            |
|   [Phase 8: Verification] Human Review, Override & Legal Sign-Off (Next Phase)              |
|                                                                                             |
+---------------------------------------------------------------------------------------------+
```

---

### Phase 7 Documentation Index

1. [Supported Fields & Schemas](supported_fields_and_schemas.md): Comprehensive catalog of extracted entity keys, Pydantic schemas, and database mappings.
2. [Extraction Methods & Rules](extraction_methods_and_rules.md): Rule-based extraction patterns, regex definitions, and multilingual script handling.
3. [Confidence Scoring & Explainability](confidence_scoring_and_explainability.md): Mathematical formulation of confidence scores, token bounding boxes, and provenance windows.
4. [API & Data Persistence](api_and_data_persistence.md): REST endpoint contracts, Phase 0 Section 4.1 alignment, idempotency, and audit trails.
5. [Testing Report](testing_report.md): Execution results across 136 passing tests, ground-truth evaluations, and storage immutability verification.

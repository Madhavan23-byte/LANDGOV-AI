# LandGov AI — Module 2 Phase 0: Database Design & Schema Specification

**Module Title**: Title Verification, Encumbrance Analysis and Ownership Lineage Reconciliation  
**Document Reference**: `LANDGOV/M2/P0/DATA-001`  
**Status**: Authoritative Database Design (Phase 1.2 Final Audited)  
**Version**: 1.3.0  
**Date**: November 2026  

---

## 1. Overview and Design Principles

The Module 2 database layer extends LandGov AI's relational schema in PostgreSQL 16 using SQLAlchemy 2.0. It bridges primary documentary evidence stored in Module 1 tables with high-level legal constructs: property parcels, legal instruments, party roles, substantive recorded transactions, proposed vs. reviewed lineage relationships, encumbrances, and multi-record reconciliation findings.

### 1.1 Core Architectural Principles
1. **Strict Additive Integration**: Module 2 introduces new tables in the database. It alters zero Module 1 tables and deletes zero existing columns.
2. **Read-Only Evidentiary Links & Evidence Retention**:
   - References to Module 1 entities (`documents.id`, `verified_fields.id`) enforce `ON DELETE RESTRICT` to guarantee that primary evidentiary scans and certified extractions cannot be deleted while legal inferences depend upon them.
   - Within Module 2, deleting a registered property parcel is strictly blocked with `ON DELETE RESTRICT` at both database foreign-key and ORM levels if substantive legal evidence (`recorded_transactions`, `lineage_relationships`, `encumbrance_records`, `reconciliation_records`, `title_examination_reports`) references it.
3. **Decoupled Legal Constructs & Multi-Property / Multi-Schedule Modeling**:
   - Parties, Properties, Legal Instruments, Recorded Transactions, Proposed vs. Reviewed Relationships, and Encumbrances are modeled as **distinct entities**.
   - Multi-property conveyances are modeled via junction table `instrument_properties`, decoupling legal deeds from a single property without violating registered document uniqueness constraints.
   - Multi-schedule boundary tracking is supported via `property_schedules.schedule_designation` (e.g., `'A'`, `'B'`, `'ITEM_1'`).
4. **Canonical Identity, Provenance Audit & Human Authorization**:
   - `instrument_parties` captures verbatim deed text, spellings, aliases, and recitals as recorded in each individual document, while linking to `canonical_parties`.
   - Match provenance is tracked with `canonical_match_status`, `canonical_match_basis`, `canonical_confidence_score`, and `canonical_reviewed_by_user_id` to prevent false identity merges.
   - Merging two canonical party entities requires explicit provenance tracking and human authorization via `canonical_party_merges`.
5. **Cadastral Lineage, Splits, Resurveys & Multi-Parent Mergers**:
   - While `properties.parent_property_id` provides an indexed shortcut for simple 1:N subdivisions, full cadastral restructuring—including multi-parent parcel mergers (amalgamations), resurvey renumbering, and statutory split proceedings—is modeled via `property_lineage_transitions`.
6. **Multi-Property Mortgages & Database-Enforced Financial Consistency**:
   - Multi-property financial encumbrances (e.g., a single loan encumbering multiple parcels) and parcel-specific release tracking are modeled via `encumbrance_properties`.
   - Database-level check constraints enforce non-negative values, released amounts not exceeding total debt, and exact mathematical balance ($encumbered = released + remaining$).
7. **Lineage Concurrency & Alternative Branches**:
   - Unique constraints on `lineage_relationships` edges prevent duplicate concurrent creation of relationship hypotheses while supporting alternative interpretation branches.
8. **Data Privacy**: PII numbers (PAN, Aadhaar) are stored exclusively in redacted/masked form (`XXXX-XXXX-1234`).

---

## 2. Entity-Relationship Diagram (ERD)

```mermaid
erDiagram
    DOCUMENTS ||--o{ LEGAL_INSTRUMENTS : "evidenced_by (M1)"
    DOCUMENTS ||--o{ ENCUMBRANCE_RECORDS : "ec_source (M1)"
    DOCUMENTS ||--o{ RECONCILIATION_RECORDS : "revenue_evidence (M1)"
    DOCUMENTS ||--o{ PROPERTY_IDENTIFIERS : "source_doc (M1)"
    DOCUMENTS ||--o{ PROPERTY_LINEAGE_TRANSITIONS : "order_doc (M1)"
    
    PROPERTIES ||--o{ PROPERTIES : "parent_of_subdivision"
    PROPERTIES ||--o{ PROPERTY_IDENTIFIERS : "has_aliases"
    PROPERTIES ||--o{ PROPERTY_LINEAGE_TRANSITIONS : "parent_in_transition"
    PROPERTIES ||--o{ PROPERTY_LINEAGE_TRANSITIONS : "child_in_transition"
    PROPERTIES ||--o{ INSTRUMENT_PROPERTIES : "conveyed_in (M:N)"
    PROPERTIES ||--o{ RECORDED_TRANSACTIONS : "events_on"
    PROPERTIES ||--o{ LINEAGE_RELATIONSHIPS : "relationships_in"
    PROPERTIES ||--o{ ENCUMBRANCE_RECORDS : "charges_against"
    PROPERTIES ||--o{ ENCUMBRANCE_PROPERTIES : "encumbered_parcel"
    PROPERTIES ||--o{ RECONCILIATION_RECORDS : "discrepancies_in"
    PROPERTIES ||--o{ TITLE_EXAMINATION_REPORTS : "evaluations_for"
    PROPERTIES ||--o{ PROPERTY_SCHEDULES : "schedule_for"

    CANONICAL_PARTIES ||--o{ INSTRUMENT_PARTIES : "resolves_identity"
    CANONICAL_PARTIES ||--o{ CANONICAL_PARTY_MERGES : "surviving_identity"
    CANONICAL_PARTIES ||--o{ CANONICAL_PARTY_MERGES : "absorbed_identity"

    LEGAL_INSTRUMENTS ||--|{ INSTRUMENT_PARTIES : "names"
    LEGAL_INSTRUMENTS ||--o{ INSTRUMENT_PROPERTIES : "covers_parcels (M:N)"
    LEGAL_INSTRUMENTS ||--o{ PROPERTY_SCHEDULES : "has_schedules (1:N)"
    LEGAL_INSTRUMENTS ||--o{ RECORDED_TRANSACTIONS : "evidences"

    RECORDED_TRANSACTIONS ||--o{ LINEAGE_RELATIONSHIPS : "legal_basis_for"
    RECORDED_TRANSACTIONS ||--o{ ENCUMBRANCE_RECORDS : "originates_or_discharges"
    RECORDED_TRANSACTIONS ||--o{ ENCUMBRANCE_PROPERTIES : "releases_parcel"

    ENCUMBRANCE_RECORDS ||--o{ ENCUMBRANCE_PROPERTIES : "allocates_charges"

    INSTRUMENT_PARTIES ||--o{ LINEAGE_RELATIONSHIPS : "source_party"
    INSTRUMENT_PARTIES ||--o{ LINEAGE_RELATIONSHIPS : "target_party"

    USERS ||--o{ LINEAGE_RELATIONSHIPS : "adjudicated_by (M1 User)"
    USERS ||--o{ RECONCILIATION_RECORDS : "resolved_by (M1 User)"
    USERS ||--o{ TITLE_EXAMINATION_REPORTS : "prepared_and_approved_by (M1 User)"
    USERS ||--o{ INSTRUMENT_PARTIES : "canonical_reviewed_by (M1 User)"
    USERS ||--o{ CANONICAL_PARTY_MERGES : "approved_by (M1 User)"
```

---

## 3. Entity Duplication & Module 1 Re-Inspection Audit

Before defining new tables, we audited existing Module 1 models:

| Entity Need | Existing Module 1 Model? | Status / Justification |
| :--- | :--- | :--- |
| **Document Scans & Files** | `documents`, `document_files`, `document_pages` | **Reused**. Module 2 links to `documents.id`. Zero duplication. |
| **Field-Level OCR Extractions** | `extracted_fields`, `verified_fields` | **Reused**. Module 2 consumes verified extractions as inputs. Zero duplication. |
| **Document Verification Audit** | `review_records` | **Reused**. Module 1 tracks document sign-off. Module 2 tracks parcel-level legal adjudication. |
| **Property Parcel Identity** | *None* (M1 only has unstructured doc metadata) | **Justified New Entity** (`properties`, `property_identifiers`). |
| **Cadastral Splits, Mergers & Resurveys** | *None* | **Justified New Entity** (`property_lineage_transitions`). |
| **Cross-Document Canonical Parties** | *None* (M1 has text strings in verified fields) | **Justified New Entity** (`canonical_parties`). |
| **Canonical Party Merger Audit** | *None* | **Justified New Entity** (`canonical_party_merges`). |
| **Legal Instrument Record** | *None* (M1 has generic document types) | **Justified New Entity** (`legal_instruments`). |
| **Multi-Property Deed Association**| *None* | **Justified New Entity** (`instrument_properties`). |
| **Instrument Parties & Provenance**| *None* (M1 has text strings in verified fields) | **Justified New Entity** (`instrument_parties`). |
| **Boundaries & Schedules** | *None* (M1 has text strings in verified fields) | **Justified New Entity** (`property_schedules`). |
| **Recorded Legal Transactions** | *None* | **Justified New Entity** (`recorded_transactions`). |
| **Lineage Relationships** | *None* | **Justified New Entity** (`lineage_relationships`). |
| **Encumbrance Charges** | *None* | **Justified New Entity** (`encumbrance_records`). |
| **Multi-Property Encumbrance Allocation**| *None* | **Justified New Entity** (`encumbrance_properties`). |
| **Multi-Record Discrepancies** | *None* | **Justified New Entity** (`reconciliation_records`). |
| **Title Examination Reports** | *None* | **Justified New Entity** (`title_examination_reports`). |

---

## 4. Detailed Table Specifications (15 Entities)

### 4.1 `properties`
Represents a physical or cadastrally recognized parcel of land, supporting parent-child subdivision lineage.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Unique parcel identifier |
| `parent_property_id` | `UUID` | `NULL, FK -> properties(id) ON DELETE RESTRICT` | Parent parcel for subdivision shortcut |
| `state_code` | `VARCHAR(10)` | `NOT NULL` | ISO/LGD State code (e.g. `IN-TN`, `IN-UP`) |
| `district_name` | `VARCHAR(100)` | `NOT NULL` | Revenue district name |
| `taluk_name` | `VARCHAR(100)` | `NOT NULL` | Taluk / Tehsil / Mandal name |
| `village_code` | `VARCHAR(50)` | `NOT NULL` | Revenue village census/LGD code |
| `village_name` | `VARCHAR(100)` | `NOT NULL` | Revenue village name |
| `survey_number` | `VARCHAR(50)` | `NOT NULL` | Primary survey / Khasra / Gat number |
| `subdivision_number`| `VARCHAR(50)` | `NULL` | Subdivision / Hissa / Poti number |
| `normalized_parcel_id`| `VARCHAR(120)`| `UNIQUE, NOT NULL` | Standard composite key: `STATE:DIST:TALUK:VILL:SURVEY:SUBDIV` |
| `total_extent_sq_meters`| `NUMERIC(14, 4)` | `NULL, CHECK (total_extent_sq_meters > 0)` | Standardized area in square meters |
| `current_land_use`| `VARCHAR(50)` | `DEFAULT 'AGRICULTURAL'` | `AGRICULTURAL`, `RESIDENTIAL`, `COMMERCIAL`, `INDUSTRIAL` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Last update timestamp |

**Indexes & Constraints**:
- `uq_properties_normalized_parcel_id UNIQUE (normalized_parcel_id)`
- `idx_properties_location_survey (state_code, district_name, taluk_name, village_code, survey_number)`
- `idx_properties_parent_id (parent_property_id)`
- `ck_properties_extent_positive CHECK (total_extent_sq_meters IS NULL OR total_extent_sq_meters > 0)`

---

### 4.2 `property_identifiers`
Captures historical, re-survey, and alias identifiers for a parcel to maintain continuity across resurvey operations.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Record UUID |
| `property_id` | `UUID` | `NOT NULL, FK -> properties(id) ON DELETE CASCADE` | Parent property |
| `identifier_type` | `VARCHAR(50)` | `NOT NULL` | `OLD_SURVEY_NO`, `RESURVEY_NO`, `TOWN_SURVEY_NO`, `KHASRA_NO` |
| `identifier_value`| `VARCHAR(100)`| `NOT NULL` | The alias / historical identifier string |
| `effective_from_year`| `INTEGER` | `NULL` | Start year of validity (if known) |
| `effective_to_year` | `INTEGER` | `NULL` | End year of validity / transition year |
| `source_document_id`| `UUID` | `NULL, FK -> documents(id) ON DELETE RESTRICT` | Evidentiary document in Module 1 |
| `notes` | `TEXT` | `NULL` | Contextual notes |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |

**Indexes & Constraints**:
- `idx_prop_identifiers_property_id (property_id)`
- `idx_prop_identifiers_value (identifier_type, identifier_value)`
- `ck_prop_id_years CHECK (effective_from_year IS NULL OR effective_to_year IS NULL OR effective_from_year <= effective_to_year)`

---

### 4.3 `property_lineage_transitions`
Cadastral lineage transition tracking parcel splits, multi-parent mergers, and resurveys.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Transition UUID |
| `parent_property_id` | `UUID` | `NOT NULL, FK -> properties(id) ON DELETE RESTRICT` | Preceding / parent parcel |
| `child_property_id` | `UUID` | `NOT NULL, FK -> properties(id) ON DELETE RESTRICT` | Succeeding / child parcel |
| `transition_type` | `VARCHAR(50)` | `NOT NULL` | `SUBDIVISION_SPLIT`, `MERGER_AMALGAMATION`, `RESURVEY_RENUMBERING`, `PARTITION_ALLOTMENT` |
| `effective_date` | `DATE` | `NULL` | Effective statutory transition date |
| `order_reference_number`| `VARCHAR(100)`| `NULL` | Revenue divisional officer / Tahsildar proceeding order |
| `source_document_id`| `UUID` | `NULL, FK -> documents(id) ON DELETE RESTRICT` | Evidentiary mutation or sketch document in Module 1 |
| `notes` | `TEXT` | `NULL` | Technical or legal remarks |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |

**Indexes & Constraints**:
- `uq_prop_lineage_transition UNIQUE (parent_property_id, child_property_id, transition_type)`
- `ck_lineage_no_self_parent CHECK (parent_property_id != child_property_id)`
- `idx_lineage_trans_parent (parent_property_id)`
- `idx_lineage_trans_child (child_property_id)`

---

### 4.4 `canonical_parties`
Unifies individuals, institutions, and state entities across multiple historical deeds for cross-instrument identity resolution.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Canonical party UUID |
| `canonical_name` | `VARCHAR(255)`| `NOT NULL` | Standardized canonical name |
| `entity_type` | `VARCHAR(50)` | `NOT NULL, DEFAULT 'INDIVIDUAL'` | `INDIVIDUAL`, `COMPANY`, `TRUST`, `GOVERNMENT_BODY` |
| `pan_masked` | `VARCHAR(50)` | `NULL` | Masked PAN (`XXXXX1234K`) |
| `aadhaar_masked` | `VARCHAR(50)` | `NULL` | Masked Aadhaar (`XXXX-XXXX-1234`) |
| `primary_address` | `TEXT` | `NULL` | Standardized address |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Last update timestamp |

**Indexes & Constraints**:
- `idx_canonical_parties_name (canonical_name)`

---

### 4.5 `canonical_party_merges`
Audit and provenance record for merging two canonical party identities with human authorization.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Merge audit UUID |
| `surviving_party_id` | `UUID` | `NOT NULL, FK -> canonical_parties(id) ON DELETE RESTRICT` | Surviving canonical identity |
| `absorbed_party_id` | `UUID` | `NOT NULL, FK -> canonical_parties(id) ON DELETE RESTRICT` | Retired / absorbed identity |
| `merger_reason` | `TEXT` | `NOT NULL` | Plain-language justification |
| `evidence_summary` | `TEXT` | `NOT NULL` | Supporting cross-deed evidence |
| `status` | `VARCHAR(30)` | `NOT NULL, DEFAULT 'PROPOSED'` | `PROPOSED`, `APPROVED`, `REJECTED`, `REVERTED` |
| `proposed_by_user_id`| `UUID` | `NULL, FK -> users(id) ON DELETE SET NULL` | Proposing officer |
| `approved_by_user_id`| `UUID` | `NULL, FK -> users(id) ON DELETE SET NULL` | Authorizing supervisor |
| `approved_at` | `TIMESTAMPTZ` | `NULL` | Authorization timestamp |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |

**Indexes & Constraints**:
- `ck_party_merge_distinct CHECK (surviving_party_id != absorbed_party_id)`
- `idx_party_merge_parties (surviving_party_id, absorbed_party_id)`
- `idx_party_merge_status (status)`

---

### 4.6 `legal_instruments`
Structured representation of a registered instrument or statutory document affecting property title.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Instrument UUID |
| `property_id` | `UUID` | `NULL, FK -> properties(id) ON DELETE SET NULL` | Primary associated parcel (optional) |
| `document_id` | `UUID` | `NOT NULL, FK -> documents(id) ON DELETE RESTRICT` | Module 1 evidentiary document scan |
| `instrument_type` | `VARCHAR(50)` | `NOT NULL` | `SALE_DEED`, `PARTITION_DEED`, `GIFT_DEED`, `SETTLEMENT_DEED`, `MORTGAGE_DEED`, etc. |
| `registration_status`| `VARCHAR(40)`| `NOT NULL, DEFAULT 'REGISTERED'` | `REGISTERED`, `UNREGISTERED_CONTRACT`, `STATUTORY_EXEMPT_SEC17_2` |
| `document_number` | `VARCHAR(100)`| `NOT NULL` | SRO registered number or court ref |
| `book_number` | `VARCHAR(20)` | `DEFAULT '1'` | SRO Book (`1` for immovable property, `3` for wills) |
| `sro_name` | `VARCHAR(100)`| `NOT NULL` | Sub-Registrar Office name |
| `sro_code` | `VARCHAR(50)` | `NULL` | Official SRO identifier code |
| `execution_date` | `DATE` | `NOT NULL` | Date executed |
| `registration_date`| `DATE` | `NULL` | Date registered (NULL if unregistered) |
| `consideration_amount`| `NUMERIC(14, 2)`| `NULL` | Stated consideration in INR |
| `market_value` | `NUMERIC(14, 2)`| `NULL` | Stated guideline / market value |
| `stamp_duty_paid`| `NUMERIC(14, 2)`| `NULL` | Stamp duty paid |
| `recitals_summary`| `TEXT` | `NULL` | Extracted prior root of title recitals |
| `is_verified` | `BOOLEAN` | `NOT NULL, DEFAULT FALSE` | Reviewer confirmation status |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Last update timestamp |

**Indexes & Constraints**:
- `uq_legal_instruments_doc_sro UNIQUE (document_number, sro_name, execution_date)`
- `idx_legal_instruments_property (property_id, execution_date)`
- `idx_legal_instruments_document_id (document_id)`
- `ck_legal_instruments_dates CHECK (registration_date IS NULL OR registration_date >= execution_date)`
- `ck_legal_instruments_consideration CHECK (consideration_amount IS NULL OR consideration_amount >= 0)`

---

### 4.7 `instrument_properties`
Junction table enabling a single legal instrument to convey or affect multiple property parcels (M:N mapping).

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Junction UUID |
| `legal_instrument_id`| `UUID` | `NOT NULL, FK -> legal_instruments(id) ON DELETE CASCADE` | Conveying instrument |
| `property_id` | `UUID` | `NOT NULL, FK -> properties(id) ON DELETE RESTRICT` | Conveyed parcel |
| `notes` | `TEXT` | `NULL` | Specific portion or schedule remarks |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |

**Indexes & Constraints**:
- `uq_instrument_properties_inst_prop UNIQUE (legal_instrument_id, property_id)`
- `idx_instrument_properties_pair (legal_instrument_id, property_id)`

---

### 4.8 `instrument_parties`
All named executing, receiving, and claiming parties in the legal instrument, linked to canonical identity with match provenance.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Party UUID |
| `legal_instrument_id`| `UUID` | `NOT NULL, FK -> legal_instruments(id) ON DELETE CASCADE` | Parent instrument |
| `canonical_party_id` | `UUID` | `NULL, FK -> canonical_parties(id) ON DELETE SET NULL` | Resolved canonical entity |
| `canonical_match_status`| `VARCHAR(30)`| `NOT NULL, DEFAULT 'UNLINKED'` | `UNLINKED`, `PROPOSED`, `CONFIRMED`, `REJECTED`, `DISPUTED` |
| `canonical_match_basis` | `VARCHAR(100)`| `NULL` | `GOVERNMENT_ID_MATCH`, `RECITAL_ROOT_MATCH`, `PARENTAGE_GEO_CLUSTER`, `MANUAL_REVIEW`, `NAME_ALIAS_MATCH` |
| `canonical_confidence_score`| `NUMERIC(3, 2)`| `NULL` | Match confidence score (0.00 to 1.00) |
| `canonical_reviewed_by_user_id`| `UUID`| `NULL, FK -> users(id) ON DELETE SET NULL` | Authorizing reviewer |
| `canonical_reviewed_at`| `TIMESTAMPTZ`| `NULL` | Adjudication timestamp |
| `canonical_review_notes`| `TEXT` | `NULL` | Reviewer commentary |
| `party_role` | `VARCHAR(50)` | `NOT NULL` | `VENDOR`, `VENDEE`, `DONOR`, `DONEE`, `MORTGAGOR`, etc. |
| `party_order` | `INTEGER` | `NOT NULL, DEFAULT 1` | Sequence order in document |
| `full_name` | `VARCHAR(255)`| `NOT NULL` | Legal full name in deed |
| `alias_names` | `JSON` | `DEFAULT '[]'` | Alternate spellings / aliases in deed |
| `relation_type` | `VARCHAR(20)` | `NULL` | `S/O`, `D/O`, `W/O`, `C/O` |
| `relative_name` | `VARCHAR(255)`| `NULL` | Father / Husband / Guardian name |
| `address` | `TEXT` | `NULL` | Residential address |
| `id_proof_type` | `VARCHAR(50)` | `NULL` | `PAN`, `AADHAAR_MASKED`, `VOTER_ID` |
| `id_proof_masked`| `VARCHAR(100)`| `NULL` | Redacted identity (`XXXX-XXXX-1234`) |
| `is_minor` | `BOOLEAN` | `NOT NULL, DEFAULT FALSE` | Flag for minor party |
| `guardian_name` | `VARCHAR(255)`| `NULL` | Guardian name if minor |
| `share_fraction` | `NUMERIC(5, 4)` | `DEFAULT 1.0000` | Share involved (0.0001 to 1.0000) |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |

**Indexes & Constraints**:
- `ck_party_share_fraction CHECK (share_fraction > 0 AND share_fraction <= 1.0)`
- `ck_party_canonical_confidence CHECK (canonical_confidence_score IS NULL OR (canonical_confidence_score >= 0.0 AND canonical_confidence_score <= 1.0))`
- `idx_instrument_parties_role (legal_instrument_id, party_role)`
- `idx_instrument_parties_name (full_name)`
- `idx_instrument_parties_canonical (canonical_party_id)`
- `idx_instrument_parties_canonical_match (canonical_party_id, canonical_match_status)`

---

### 4.9 `property_schedules`
Physical boundaries and measurements stated in the instrument. Supports multiple schedules per deed.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Schedule UUID |
| `legal_instrument_id`| `UUID` | `NOT NULL, FK -> legal_instruments(id) ON DELETE CASCADE` | Parent instrument |
| `schedule_designation`| `VARCHAR(50)`| `NOT NULL, DEFAULT 'A'` | Schedule label (`'A'`, `'B'`, `'ITEM_1'`, etc.) |
| `property_id` | `UUID` | `NULL, FK -> properties(id) ON DELETE SET NULL` | Linked property parcel |
| `extent_stated` | `NUMERIC(14, 4)`| `NOT NULL` | Stated land extent |
| `unit_of_measure` | `VARCHAR(50)` | `NOT NULL` | `ACRES_CENTS`, `SQ_FT`, `HECTARES_ARES`, `GUNTHAS`, `BIGHAS` |
| `extent_sq_meters`| `NUMERIC(14, 4)`| `NOT NULL` | Standard converted area in $m^2$ |
| `north_boundary` | `TEXT` | `NOT NULL` | Description of Northern boundary |
| `south_boundary` | `TEXT` | `NOT NULL` | Description of Southern boundary |
| `east_boundary` | `TEXT` | `NOT NULL` | Description of Eastern boundary |
| `west_boundary` | `TEXT` | `NOT NULL` | Description of Western boundary |
| `linear_measurements`| `JSONB` | `DEFAULT '{}'` | Optional boundary dimensions |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |

**Indexes & Constraints**:
- `uq_schedule_instrument_designation UNIQUE (legal_instrument_id, schedule_designation)`
- `idx_property_schedules_property_id (property_id)`
- `ck_schedule_extent_sqm_positive CHECK (extent_sq_meters > 0)`

---

### 4.10 `recorded_transactions`
The substantive legal act evidenced by the instrument. Distinct from ownership transfer. Foreign key to `properties` enforces `ON DELETE RESTRICT` for historical evidence retention.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Transaction UUID |
| `property_id` | `UUID` | `NOT NULL, FK -> properties(id) ON DELETE RESTRICT` | Subject property |
| `legal_instrument_id`| `UUID` | `NOT NULL, FK -> legal_instruments(id) ON DELETE RESTRICT` | Evidentiary instrument |
| `transaction_type`| `VARCHAR(50)` | `NOT NULL` | `CONVEYANCE_SALE`, `GIFT_TRANSFER`, `PARTITION_ALLOCATION`, `FAMILY_SETTLEMENT`, `MORTGAGE_CREATION`, `MORTGAGE_DISCHARGE_RELEASE`, `LEASE_GRANT`, `TESTAMENTARY_DEVISE`, `INTESTATE_SUCCESSION`, `COURT_ATTACHMENT`, `LIS_PENDENS_NOTICE`, `REVENUE_MUTATION` |
| `transaction_date`| `DATE` | `NOT NULL` | Effective transaction date |
| `primary_executant_ids`| `JSON`| `NOT NULL, DEFAULT '[]'` | Array of transferor/mortgagor party UUID strings |
| `primary_claimant_ids` | `JSON`| `NOT NULL, DEFAULT '[]'` | Array of transferee/mortgagee party UUID strings |
| `share_affected` | `NUMERIC(5, 4)` | `DEFAULT 1.0000` | Share involved in transaction |
| `consideration_amount`| `NUMERIC(14, 2)`| `NULL` | Transaction consideration |
| `transaction_status`| `VARCHAR(30)`| `NOT NULL, DEFAULT 'EFFECTIVE'` | `EFFECTIVE`, `DISCHARGED`, `DISPUTED`, `VOID_OR_UNREGISTERED` |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |

**Indexes & Constraints**:
- `idx_recorded_tx_property_date (property_id, transaction_date)`
- `idx_recorded_tx_type (transaction_type)`
- `ck_tx_share_affected CHECK (share_affected > 0 AND share_affected <= 1.0)`
- `ck_tx_consideration_positive CHECK (consideration_amount IS NULL OR consideration_amount >= 0)`

---

### 4.11 `lineage_relationships`
Captures proposed and reviewed relationships between parties, tenures, and transactions. Supports alternative interpretations, disputed links, and co-ownership branching. Foreign key to `properties` enforces `ON DELETE RESTRICT`.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Relationship UUID |
| `property_id` | `UUID` | `NOT NULL, FK -> properties(id) ON DELETE RESTRICT` | Subject property |
| `source_party_id` | `UUID` | `NOT NULL, FK -> instrument_parties(id) ON DELETE RESTRICT` | Preceding owner / transferor party |
| `target_party_id` | `UUID` | `NOT NULL, FK -> instrument_parties(id) ON DELETE RESTRICT` | Succeeding owner / transferee party |
| `transaction_id` | `UUID` | `NOT NULL, FK -> recorded_transactions(id) ON DELETE RESTRICT` | Underlying transaction |
| `relationship_type`| `VARCHAR(50)` | `NOT NULL` | `TITLE_TRANSFER`, `CO_OWNERSHIP_SHARE`, `INTESTATE_DEVOLUTION`, `TESTAMENTARY_DEVISE`, `MORTGAGE_CHARGE`, `MORTGAGE_RELEASE`, `COMPETING_CLAIM` |
| `hypothesis_status`| `VARCHAR(30)` | `NOT NULL, DEFAULT 'PROPOSED'` | `PROPOSED`, `ACCEPTED`, `REJECTED`, `DISPUTED`, `ALTERNATIVE` |
| `interpretation_branch_id`| `VARCHAR(50)`| `DEFAULT 'MAIN'` | Identifier for branch / alternative chain |
| `confidence_score`| `NUMERIC(3, 2)` | `DEFAULT 1.00` | Automated link confidence (0.00 to 1.00) |
| `is_gap_bridge` | `BOOLEAN` | `NOT NULL, DEFAULT FALSE` | Flagged if bridging an undocumented period |
| `reviewer_user_id`| `UUID` | `NULL, FK -> users(id) ON DELETE SET NULL` | Reviewing legal officer |
| `reviewed_at` | `TIMESTAMPTZ` | `NULL` | Adjudication timestamp |
| `reviewer_notes` | `TEXT` | `NULL` | Reviewer justification or findings |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |

**Indexes & Constraints**:
- `uq_lineage_rel_edge UNIQUE (property_id, source_party_id, target_party_id, transaction_id, relationship_type, interpretation_branch_id)`
- `ck_rel_confidence_score CHECK (confidence_score >= 0.0 AND confidence_score <= 1.0)`
- `idx_lineage_rel_parties (source_party_id, target_party_id)`
- `idx_lineage_rel_property_status (property_id, hypothesis_status)`
- `idx_lineage_rel_branch (property_id, interpretation_branch_id)`

---

### 4.12 `encumbrance_records`
Financial, statutory, or judicial burdens affecting the property. Correlates charges with discharge transactions, supporting partial discharges and remaining balances. Foreign key to `properties` enforces `ON DELETE RESTRICT`.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Encumbrance UUID |
| `property_id` | `UUID` | `NULL, FK -> properties(id) ON DELETE RESTRICT` | Associated parcel (optional primary parcel) |
| `ec_source_document_id`| `UUID` | `NOT NULL, FK -> documents(id) ON DELETE RESTRICT` | Source EC document in Module 1 |
| `ec_type` | `VARCHAR(20)` | `NOT NULL` | `FORM_15` (statement) or `FORM_16` (Nil EC) |
| `search_period_start`| `DATE` | `NOT NULL` | Start of search window |
| `search_period_end` | `DATE` | `NOT NULL` | End of search window |
| `originating_transaction_id`| `UUID`| `NOT NULL, FK -> recorded_transactions(id) ON DELETE RESTRICT` | Transaction creating charge |
| `charge_nature` | `VARCHAR(50)` | `NOT NULL` | `MORTGAGE_SIMPLE`, `MODTD`, `LEASEHOLD_BURDEN`, `LIS_PENDENS`, `COURT_ATTACHMENT`, `STATUTORY_CHARGE` |
| `charge_status` | `VARCHAR(30)` | `NOT NULL, DEFAULT 'ACTIVE'` | `ACTIVE`, `PARTIALLY_DISCHARGED`, `DISCHARGED`, `DISPUTED`, `UNMATCHED` |
| `claimant_name` | `VARCHAR(255)`| `NOT NULL` | Bank / Mortgagee / Decree Holder |
| `encumbered_amount` | `NUMERIC(14, 2)`| `NULL` | Original mortgage loan or attachment amount |
| `released_amount` | `NUMERIC(14, 2)`| `NULL` | Cumulative discharged/released principal |
| `remaining_amount`| `NUMERIC(14, 2)`| `NULL` | Outstanding encumbered balance |
| `discharge_transaction_id`| `UUID`| `NULL, FK -> recorded_transactions(id) ON DELETE SET NULL` | Final or latest transaction releasing charge |
| `discharge_date` | `DATE` | `NULL` | Date of discharge |
| `notes` | `TEXT` | `NULL` | Reviewer commentary |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Last update timestamp |

**Indexes & Constraints**:
- `idx_encumbrance_prop_status (property_id, charge_status)`
- `idx_encumbrance_period (property_id, search_period_start, search_period_end)`
- `ck_ec_search_period CHECK (search_period_start <= search_period_end)`
- `ck_ec_amount_positive CHECK (encumbered_amount IS NULL OR encumbered_amount >= 0)`
- `ck_ec_amounts_positive CHECK ((released_amount IS NULL OR released_amount >= 0) AND (remaining_amount IS NULL OR remaining_amount >= 0))`
- `ck_ec_released_le_total CHECK (released_amount IS NULL OR encumbered_amount IS NULL OR released_amount <= encumbered_amount)`
- `ck_ec_amount_balance CHECK (encumbered_amount IS NULL OR released_amount IS NULL OR remaining_amount IS NULL OR (encumbered_amount = released_amount + remaining_amount))`

---

### 4.13 `encumbrance_properties`
Junction mapping multi-property mortgages and tracking parcel-specific releases.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Junction UUID |
| `encumbrance_record_id`| `UUID` | `NOT NULL, FK -> encumbrance_records(id) ON DELETE CASCADE` | Parent encumbrance charge |
| `property_id` | `UUID` | `NOT NULL, FK -> properties(id) ON DELETE RESTRICT` | Encumbered parcel |
| `parcel_charge_status`| `VARCHAR(30)` | `NOT NULL, DEFAULT 'ENCUMBERED'` | `ENCUMBERED`, `PARTIALLY_RELEASED`, `RELEASED` |
| `allocated_amount` | `NUMERIC(14, 2)`| `NULL` | Stated portion allocated to this parcel |
| `release_transaction_id`| `UUID` | `NULL, FK -> recorded_transactions(id) ON DELETE SET NULL` | Transaction releasing this parcel |
| `release_date` | `DATE` | `NULL` | Date of parcel release |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |

**Indexes & Constraints**:
- `uq_encumbrance_properties_enc_prop UNIQUE (encumbrance_record_id, property_id)`
- `ck_enc_prop_allocated_amount CHECK (allocated_amount IS NULL OR allocated_amount >= 0)`
- `idx_enc_prop_encumbrance (encumbrance_record_id)`
- `idx_enc_prop_property (property_id)`
- `idx_enc_prop_status (property_id, parcel_charge_status)`

---

### 4.14 `reconciliation_records`
Cross-verification findings between registered instruments, revenue records (Patta/Khatauni), and field survey maps. Foreign key to `properties` enforces `ON DELETE RESTRICT`.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Record UUID |
| `property_id` | `UUID` | `NOT NULL, FK -> properties(id) ON DELETE RESTRICT` | Associated parcel |
| `reconciliation_type`| `VARCHAR(50)` | `NOT NULL` | `DEED_VS_REVENUE_PATTA`, `DEED_VS_SURVEY_EXTENT`, `BOUNDARY_DRIFT`, `UNMUTATED_TRANSFER`, `LINEAGE_GAP` |
| `discrepancy_category`| `VARCHAR(50)` | `NOT NULL` | `OWNER_MISMATCH`, `EXTENT_VARIANCE`, `SURVEY_NO_DISPARITY`, `MISSING_MUTATION`, `RIVAL_CLAIM` |
| `severity` | `VARCHAR(20)` | `NOT NULL` | `CRITICAL`, `HIGH`, `MEDIUM`, `LOW` |
| `status` | `VARCHAR(30)` | `NOT NULL, DEFAULT 'UNRESOLVED'` | `UNRESOLVED`, `EXPLAINED`, `RESOLVED`, `WAIVED` |
| `legal_instrument_id`| `UUID` | `NULL, FK -> legal_instruments(id) ON DELETE RESTRICT` | Registered instrument |
| `revenue_document_id`| `UUID` | `NULL, FK -> documents(id) ON DELETE RESTRICT` | Revenue record in Module 1 |
| `registered_value` | `TEXT` | `NULL` | Stated in deed |
| `revenue_value` | `TEXT` | `NULL` | Stated in revenue / survey |
| `variance_percentage`| `NUMERIC(5, 2)` | `NULL` | Percentage variance |
| `legal_implication` | `TEXT` | `NOT NULL` | Plain-language legal significance |
| `explanation` | `TEXT` | `NULL` | Reviewer justification |
| `resolved_by_user_id`| `UUID` | `NULL, FK -> users(id) ON DELETE SET NULL` | Adjudicating user in Module 1 |
| `resolved_at` | `TIMESTAMPTZ` | `NULL` | Adjudication timestamp |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |

**Indexes & Constraints**:
- `idx_reconciliation_records_prop_status (property_id, status)`

---

### 4.15 `title_examination_reports`
Comprehensive legal title examination audit report communicating examined records coverage, findings, and disclaimers.

| Column | Type | Constraints | Description |
| :--- | :--- | :--- | :--- |
| `id` | `UUID` | `PRIMARY KEY, DEFAULT gen_random_uuid()` | Report UUID |
| `property_id` | `UUID` | `NOT NULL, FK -> properties(id) ON DELETE RESTRICT` | Examined parcel |
| `report_reference_no`| `VARCHAR(100)`| `UNIQUE, NOT NULL` | Audit reference: `TSR-YYYY-MM-XXXXX` |
| `search_period_years`| `INTEGER` | `NOT NULL, DEFAULT 30` | Duration of search window |
| `search_start_date` | `DATE` | `NOT NULL` | Inception date of examined records |
| `search_end_date` | `DATE` | `NOT NULL` | Terminal date of examined records |
| `analytical_classification`| `VARCHAR(60)`| `NOT NULL` | `NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS`, `POTENTIAL_ISSUES_REQUIRING_REVIEW`, `SIGNIFICANT_DOCUMENTARY_DISCREPANCIES`, `INSUFFICIENT_EVIDENCE`, `UNRESOLVED_CONFLICTS` |
| `title_integrity_index`| `INTEGER` | `NOT NULL` | Heuristic index (0 - 100) |
| `examined_records_coverage`| `JSON` | `NOT NULL` | Coverage metadata: doc counts, types, search span, unexamined gaps |
| `examination_limitations` | `TEXT` | `NOT NULL` | Explicit scope boundaries and unexamined areas |
| `red_flags` | `JSON` | `DEFAULT '[]'` | Specific defect records |
| `current_presumptive_owners`| `JSON`| `NOT NULL` | Presumptive owners and root of title |
| `active_encumbrances_summary`| `JSON`| `NOT NULL` | Summary of active vs discharged charges |
| `reconciliation_summary`| `JSON` | `NOT NULL` | Revenue vs deed discrepancy summary |
| `statutory_disclaimers`| `TEXT` | `NOT NULL` | Mandatory limitation & non-guarantee text |
| `prepared_by_user_id`| `UUID` | `NOT NULL, FK -> users(id) ON DELETE RESTRICT` | Authoring officer |
| `approved_by_user_id`| `UUID` | `NULL, FK -> users(id) ON DELETE RESTRICT` | Approving legal supervisor |
| `approved_at` | `TIMESTAMPTZ` | `NULL` | Approval timestamp |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL, DEFAULT NOW()` | Creation timestamp |

**Indexes & Constraints**:
- `uq_title_examination_reports_ref UNIQUE (report_reference_no)`
- `idx_title_reports_prop (property_id)`
- `ck_title_reports_integrity_range CHECK (title_integrity_index >= 0 AND title_integrity_index <= 100)`
- `ck_title_reports_dates CHECK (search_end_date >= search_start_date)`

---

## 5. Referential Integrity, Migrations & Evidence Retention

1. **Evidentiary Immutability**: All foreign keys to Module 1 tables (`documents.id`, `verified_fields.id`, `users.id`) use `ON DELETE RESTRICT`. A primary scan or verified field can never be deleted while legal constructs rely upon it.
2. **Substantive Evidence Retention**:
   - `recorded_transactions.property_id` $\rightarrow$ `ON DELETE RESTRICT`
   - `lineage_relationships.property_id` $\rightarrow$ `ON DELETE RESTRICT`
   - `encumbrance_records.property_id` $\rightarrow$ `ON DELETE RESTRICT`
   - `reconciliation_records.property_id` $\rightarrow$ `ON DELETE RESTRICT`
   - `title_examination_reports.property_id` $\rightarrow$ `ON DELETE RESTRICT`
   - `property_lineage_transitions.parent_property_id` / `child_property_id` $\rightarrow$ `ON DELETE RESTRICT`
   - `encumbrance_properties.property_id` $\rightarrow$ `ON DELETE RESTRICT`
   - Both the database foreign key and the SQLAlchemy ORM relationship configuration strictly disallow cascade-deletions of recorded transactions, encumbrances, or discrepancies when deleting a property parcel. Historical legal evidence remains permanently preserved.
3. **Cascading Child Records**:
   - Direct dependent child records belonging strictly to a single parent (`instrument_parties` and `property_schedules` belonging to a `legal_instrument`; `property_identifiers` belonging to a `property`; `encumbrance_properties` belonging to an `encumbrance_record`) cascade on parent deletion.
4. **Additive Alembic Migrations**:
   - `f363323f43e5_create_module_2_title_and_lineage_tables.py`: Base Phase 1 migration introducing initial 10 Module 2 tables.
   - `c569cd023521_reconcile_multi_property_and_canonical_.py`: Phase 1.1 validation migration introducing `canonical_parties`, `instrument_properties`, multi-schedule support (`schedule_designation`), cadastral lineage (`parent_property_id`), partial mortgage release tracking, and evidence retention constraints (`RESTRICT`).
   - `e8a931c4b270_reconcile_phase_1_2_integrity_enhancements.py`: Phase 1.2 final integrity migration introducing `property_lineage_transitions`, `canonical_party_merges`, party match provenance, `encumbrance_properties`, database financial consistency constraints, and lineage edge uniqueness.
   - Verified via automated disposable database audit (`verify_disposable_migrations.py`) confirming 100% clean bidirectional upgrade/downgrade behavior, data-loss protection, and clean rollback to base.

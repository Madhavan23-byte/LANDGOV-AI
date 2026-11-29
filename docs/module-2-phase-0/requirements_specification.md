# LandGov AI — Module 2 Phase 0: Requirements Specification

**Module Title**: Title Verification, Encumbrance Analysis and Ownership Lineage Reconciliation  
**Document Reference**: `LANDGOV/M2/P0/REQ-001`  
**Status**: Authoritative Requirements (Post-Review Corrected)  
**Version**: 1.1.0  
**Date**: November 2026  

---

## 1. Document Context & Taxonomy

This specification defines the functional and non-functional requirements for **Module 2 (Title Verification, Encumbrance Analysis and Ownership Lineage Reconciliation)** of LandGov AI.

Module 2 analyzes historical documentary evidence—including registered conveyance deeds, partition and settlement deeds, revenue registers (Patta/Chitta, Khatauni), and Encumbrance Certificates (ECs)—to reconstruct property transaction lineages, identify encumbrances, and highlight documentary risk indicators.

### Requirement Identification Scheme
- **`FR-M2-xxx`**: Functional Requirements (`FR-M2-001` through `FR-M2-017`).
- **`NFR-M2-xxx`**: Non-Functional Requirements (`NFR-M2-001` through `NFR-M2-006`).

### Requirement Priority Classification (MoSCoW)
- **MUST HAVE (P0)**: Mandatory statutory or operational core requirements necessary for evidence-linked title intelligence.
- **SHOULD HAVE (P1)**: Highly desirable capabilities providing substantial analytical automation and validation.
- **COULD HAVE (P2)**: Desirable auxiliary enhancements.
- **WON'T HAVE (Out of Scope for Module 2)**: Explicit boundaries (e.g., judicial title guarantees, state title insurance, conclusive declarations).

---

## 2. Functional Requirements (FR-M2-xxx)

### A. Title Document & Legal Instrument Analysis

#### `FR-M2-001`: Legal Instrument Typology & Registration Status Recognition
- **Description**: The system must classify title documents into standardized statutory typologies and distinguish registration status under Section 17 and Section 49 of the *Registration Act, 1908*.
- **Supported Typologies**:
  1. `SALE_DEED` (Absolute Conveyance under Section 54, Transfer of Property Act, 1882)
  2. `GIFT_DEED` (Voluntary transfer without consideration under Section 122, TPA, 1882)
  3. `PARTITION_DEED` (Division of joint family/co-owned estate)
  4. `SETTLEMENT_DEED` (Family settlement / trust disposition)
  5. `RELEASE_DEED` / `RELINQUISHMENT_DEED` (Extinguishment of undivided share among co-sharers)
  6. `MORTGAGE_DEED` (Simple, English, Usufructuary, Conditional Sale, or MODTD; Section 58 TPA)
  7. `DISCHARGE_RECEIPT` / `RECONVEYANCE_DEED` (Extinguishment of mortgage charge)
  8. `EXCHANGE_DEED` (Mutual conveyance under Section 118, TPA, 1882)
  9. `INHERITANCE_RECORD` / `LEGAL_HEIR_CERTIFICATE` / `DEATH_CERTIFICATE`
  10. `COURT_DECREE` / `EXECUTION_ORDER` / `AUCTION_SALE_CERTIFICATE` (Exempt under Section 17(2) unless creating rights outside suit scope)
  11. `REVENUE_RECORD` (Patta Passbook, Chitta, Khatauni, Jamabandi)
- **Registration Status**: `REGISTERED`, `UNREGISTERED_CONTRACT` (subject to Section 49 proviso for collateral purposes or specific performance), `STATUTORY_EXEMPT_SEC17_2`.
- **Priority**: **MUST HAVE (P0)**
- **Dependencies**: Module 1 Ingestion (`Document`), Module 1 Verified Extraction (`VerifiedField`).
- **Acceptance Criteria**:
  1. Identifies instrument typology with $\ge 90\%$ accuracy across standardized test corpus.
  2. Retains unclassified or ambiguous instruments as `UNCLASSIFIED_INSTRUMENT` with human-review flag.
  3. Never treats an unregistered transfer as legally void for all purposes, recognizing the Section 49 collateral purpose proviso.

#### `FR-M2-002`: Transaction Party & Role Disambiguation
- **Description**: The system must extract, normalize, and associate transaction parties with their distinct legal roles, separating physical persons from corporate/state entities.
- **Roles Extracted**:
  - `TRANSFEROR` (Vendor, Settlor, Donor, Releasor, Mortgagor, Deceased)
  - `TRANSFEREE` (Vendee, Settlee, Donee, Releasee, Mortgagee, Legal Heir)
  - `CONSENTING_PARTY` / `CONFIRMING_PARTY` (Coparceners, adult legal heirs)
  - `POWER_OF_ATTORNEY_HOLDER` (Acting agent with registration reference)
  - `ATTESTING_WITNESS` (Name, father's name, residential address)
- **Priority**: **MUST HAVE (P0)**
- **Acceptance Criteria**:
  1. Disambiguates multiple transferors and transferees into discrete entity records.
  2. Extracts party metadata: Full legal name, alias / AKA names, parentage / spouse name, PAN / Aadhaar mask (last 4 digits only), and stated domicile.
  3. Preserves party relationships (e.g., "S/o", "D/o", "W/o", "Represented by POA").

#### `FR-M2-003`: Registration Metadata Extraction & SRO Identification
- **Description**: The system must extract authoritative registration credentials issued by the Sub-Registrar Office (SRO) under the Registration Act, 1908.
- **Attributes**: Document Number, Book Number (Book 1 for immovable property, Book 3 for wills), Volume Number, Page Range, Registration Year, Sub-District / SRO Jurisdiction Name, Date of Execution, and Date of Registration.
- **Priority**: **MUST HAVE (P0)**
- **Acceptance Criteria**:
  1. Captures both Date of Execution and Date of Registration, flagging delays $> 120$ days (statutory limit under Section 23, Registration Act, 1908).
  2. Normalizes SRO registration references into standardized string keys: `{SRO_CODE}/{DOC_NUMBER}/{YEAR}`.

#### `FR-M2-004`: Financial Consideration & Valuation Parsing
- **Description**: The system must extract financial recitals including stated consideration, market guideline valuation, stamp duty paid, and registration fees.
- **Priority**: **SHOULD HAVE (P1)**
- **Acceptance Criteria**:
  1. Extracts numerical consideration amounts and converts verbal denominations into standardized INR currency figures.
  2. Flags zero-consideration deeds that are not labeled as Gift or Settlement deeds.

---

### B. Ownership Lineage & Transaction Relationship Engine

#### `FR-M2-005`: Multi-Relational Lineage Engine (Decoupled Transactions & Graph)
- **Description**: The system must construct a multi-relational graph separating **Parties**, **Properties**, **Legal Instruments**, **Recorded Transactions**, **Proposed Relationships**, **Reviewed Relationships**, and **Encumbrance Relationships**.
- **Core Modeling Invariants**:
  1. Not every transaction is an ownership transfer (mortgages are charges; leases are possessory rights; court attachments are judicial burdens).
  2. Lineage supports proposed relationships (`status = 'PROPOSED'`, with confidence scores) versus reviewed/confirmed relationships (`status = 'ACCEPTED'`).
  3. Lineage supports alternative interpretations (`interpretation_branch_id = 'BRANCH_A' | 'BRANCH_B'`) and disputed claims.
  4. Lineage does **not** assume a single acyclic chain: it supports cycles (reconveyances, buy-backs), branching (partitions, co-ownership), and disconnected historical fragments.
- **Priority**: **MUST HAVE (P0)**
- **Dependencies**: `FR-M2-001`, `FR-M2-002`, `FR-M2-003`.
- **Acceptance Criteria**:
  1. Distinctly stores `recorded_transactions` and `lineage_relationships`.
  2. Supports branching lineages (e.g., Partition Deed splitting 1 parent parcel into 3 child parcels with 3 distinct owners).
  3. Supports valid legal cycles without infinite recursion or crashes.

#### `FR-M2-006`: Lineage Gap & Search Period Coverage Evaluation
- **Description**: The system must evaluate the completeness of documentary evidence across a configurable search window.
- **Legal Foundations of Search Windows**:
  - *Limitation Act, 1963 Article 65*: 12-year limitation period for title-based possession suits running from when possession becomes adverse to plaintiff (not a universal 13-year statutory search command).
  - *Indian Evidence Act Section 90 / BSA 2023 Section 92*: Rebuttable presumption as to documents 30 years old produced from proper custody (an evidentiary rule of convenience in court, not a statutory title search requirement).
  - *Conveyancing Standards*: 30-year and 44-year search windows are institutional conveyancing and banking customs, not universal legislative mandates.
- **Priority**: **MUST HAVE (P0)**
- **Dependencies**: `FR-M2-005`.
- **Acceptance Criteria**:
  1. Evaluates continuity over requested search window (default 30 years, configurable from 1 to 100 years).
  2. Identifies undocumented temporal gaps between successive tenures as `GAP_IN_EXAMINED_CHAIN`.
  3. Explicitly reports unexamined intervals in coverage summaries.

#### `FR-M2-007`: Chronological Anachronism & Date Conflict Detection
- **Description**: The system must cross-check execution and registration timestamps across sequential conveyances to identify impossible or conflicting dates.
- **Priority**: **MUST HAVE (P0)**
- **Acceptance Criteria**:
  1. Flags any transaction where $\text{Date}(\text{Deed}_{n}) < \text{Date}(\text{Deed}_{n-1})$ for the same parcel chain.
  2. Flags transactions executed after the documented date of death of a transferor.

#### `FR-M2-008`: Fractional Share & Extent Overconveyance Analysis
- **Description**: The system must track cumulative land extents and undivided fractional shares across parent and child conveyances to identify over-conveyance.
- **Priority**: **MUST HAVE (P0)**
- **Acceptance Criteria**:
  1. Computes cumulative transferred shares: $\sum \text{Share} \le 1.0$ (or parent extent).
  2. Flags extent inflation ($\Delta > 0.01\text{ Hectare}$) as `EXTENT_OVERCONVEYANCE_RISK`.

---

### C. Encumbrance Certificate (EC) & Charge Analysis

#### `FR-M2-009`: Tabular Encumbrance Certificate Ingestion & Parsing
- **Description**: The system must ingest and parse official state Encumbrance Certificates (Form 15 statements and Form 16 Nil ECs) issued by Registration and Stamps Departments.
- **Priority**: **MUST HAVE (P0)**
- **Acceptance Criteria**:
  1. Maps tabular entries into structured `encumbrance_records`.
  2. Distinguishes Form 15 (transaction list) from Form 16 (Nil Encumbrance Certificate), verifying search parameters.

#### `FR-M2-010`: Mortgage & Release Matching Engine
- **Description**: The system must correlate registered mortgages and charges with subsequent discharge deeds, reconveyances, or bank release receipts.
- **Priority**: **MUST HAVE (P0)**
- **Acceptance Criteria**:
  1. Correlates a `MORTGAGE_DISCHARGE_RELEASE` with an active `MORTGAGE_CREATION` using loan ref, document number, property schedule, and party matching.
  2. Updates charge status to `DISCHARGED` with linked evidence.
  3. Retains unmatched charges as `ACTIVE` with claimant name and originating registration reference.

#### `FR-M2-011`: Statutory Attachment & Lis Pendens Identification
- **Description**: The system must identify court attachment orders, revenue recovery charges, insolvency proceedings, or registered *lis pendens* notices affecting the property schedule.
- **Priority**: **MUST HAVE (P0)**
- **Acceptance Criteria**:
  1. Classifies judicial attachments, revenue recovery notices, and Section 52 TPA *lis pendens* notices as `POTENTIAL_ISSUES_REQUIRING_REVIEW` or `UNRESOLVED_CONFLICTS`.
  2. Flags active court attachments as encumbrances affecting title transferability.

---

### D. Property Identity Reconciliation & Schedule Normalization

#### `FR-M2-012`: Multi-Era Survey & Subdivision Number Matching
- **Description**: The system must compare and reconcile property parcel identifiers across historical eras, survey revisions, and subdivisions.
- **Priority**: **MUST HAVE (P0)**
- **Acceptance Criteria**:
  1. Identifies parent-to-subdivision mappings (e.g., Parent Survey `142` subdivided into `142/1`, `142/2A`).
  2. Resolves old survey numbers (Paimash / Resurvey / Old Survey Number) against modern Survey Numbers when recitals cite cross-references.

#### `FR-M2-013`: Land Extent Measurement Unit Standardization
- **Description**: The system must convert all regional and customary Indian land measurement units into standard Metric units ($m^2$, Hectares) and Imperial units (Acres, Cents).
- **Supported Regional Units**: Kuzhi, Ground, Cent, Acre, Hectare, Are, Guntha, Bigha (Pucca/Kaccha), Biswa, Kanal, Marla, Ankanam.
- **Priority**: **MUST HAVE (P0)**
- **Acceptance Criteria**:
  1. Converts any supported input unit into canonical square meters ($m^2$) with precision up to 4 decimal places.
  2. Flags unit conversion ambiguities where state-level definitions vary.

#### `FR-M2-014`: Boundary Schedule Comparison
- **Description**: The system must extract and compare four-boundary schedules (North, South, East, West) across successive deeds to detect parcel drift or shifting descriptions.
- **Priority**: **SHOULD HAVE (P1)**
- **Acceptance Criteria**:
  1. Compares cardinal boundary descriptions across sequential transactions.
  2. Generates an `ALTERED_BOUNDARY_SCHEDULE` notice when boundaries shift significantly.

---

### E. Multi-Record Reconciliation (SRO Deeds vs. Revenue Records)

#### `FR-M2-015`: Registered Deed vs. Revenue Mutation (Patta/Khatauni) Cross-Check
- **Description**: The system must cross-reference registered deed parties and extents against statutory revenue registers (Patta Passbook, Chitta, Khatauni).
- **Legal Principles Enforced**:
  - In accordance with *Suraj Lamp (2012)* and *Sawarni v. Inder Kaur (1996)*, mutation in revenue records is strictly for fiscal collection and does not confer or extinguish title.
- **Priority**: **MUST HAVE (P0)**
- **Acceptance Criteria**:
  1. Checks whether the registered transferee has obtained a corresponding revenue mutation entry (Patta/Khatauni).
  2. Flags discrepancies where the registered deed owner does not match the Pattadar / Khatedar in revenue records as `UNMUTATED_REVENUE_RECORD`.
  3. Never treats a revenue mutation as conclusive proof of ownership.

---

### F. Human Review Console & Title Examination Reporting

#### `FR-M2-016`: Interactive Lineage & Discrepancy Adjudication Console
- **Description**: Authorized Officers and Reviewers must be able to inspect proposed lineage relationships, accept/reject inferred edges, adjudicate multi-record discrepancies, and record written rationales.
- **Priority**: **MUST HAVE (P0)**
- **Acceptance Criteria**:
  1. Permits reviewer to transition proposed relationships from `PROPOSED` to `ACCEPTED`, `REJECTED`, or `DISPUTED`.
  2. Mandates reviewer remark and records timestamp and reviewer UUID in the immutable audit trail.

#### `FR-M2-017`: Evidence-Based Title Examination Report Generation
- **Description**: The system must synthesize all findings into a structured Title Examination & Risk Report communicating examined-document coverage, findings, and statutory limitations.
- **Analytical Classifications (Mandatory)**:
  - `NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS`
  - `POTENTIAL_ISSUES_REQUIRING_REVIEW`
  - `SIGNIFICANT_DOCUMENTARY_DISCREPANCIES`
  - `INSUFFICIENT_EVIDENCE`
  - `UNRESOLVED_CONFLICTS`
- **Mandatory Report Content**:
  1. Property Schedule & Normalized Identifiers.
  2. Examined Records Coverage: Document count, date span, examined record types, and explicit unexamined gaps.
  3. Chronological Chain of Title (Root to Current Presumptive Owners).
  4. Encumbrance & Mortgage Status (Discharged vs. Active).
  5. SRO Deeds vs. Revenue Mutation Reconciliation Matrix.
  6. Discrepancy & Red-Flag Register.
  7. Mandatory Statutory Notice and Limitations of Examination (Registration Act Sec 17, *Suraj Lamp*, *Sawarni*, BSA 2023 Sec 92 / IEA Sec 90).
- **Priority**: **MUST HAVE (P0)**
- **Acceptance Criteria**:
  1. Classifies reports exclusively using the 5 evidence-based analytical classifications (never "CLEAR_TITLE" or "FATAL_DEFECT").
  2. Explicitly communicates coverage and limitations of examined records.
  3. Embeds mandatory statutory legal disclaimers.

---

## 3. Non-Functional Requirements (NFR-M2-xxx)

### `NFR-M2-001`: Evidence Traceability & Immutability
- **Description**: Every party, transaction, encumbrance, and discrepancy generated by Module 2 must link back to a specific `document_id`, `verified_field_id`, or `page_number`.
- **Target**: **100% evidence provenance**.

### `NFR-M2-002`: Algorithmic Performance & Graph Processing Latency
- **Description**: Lineage relationship construction, gap detection, and encumbrance matching for a standard property chain (up to 20 documents across 30 years) must execute within acceptable interactive latency.
- **Target**: Mean execution latency $\le 1,500\text{ ms}$.

### `NFR-M2-003`: Multi-Lingual Regional Character Support
- **Description**: Party names, village names, and boundary descriptions must support full Unicode UTF-8 encoding across Latin, Tamil (`U+0B80–U+0BFF`), and Devanagari (`U+0900–U+097F`).
- **Target**: Zero transliteration data loss or encoding corruption.

### `NFR-M2-004`: Security & Role-Based Access Control
- **Description**: Access to property title analysis, review actions, and reports must be gated by the existing Module 1 RBAC infrastructure (`VIEWER`, `REVIEWER`, `OFFICER`, `SUPERVISOR`, `ADMIN`).

### `NFR-M2-005`: Database Schema Additivity & Zero Regression
- **Description**: All database schema extensions must be strictly additive. Existing Module 1 tables (`documents`, `users`, `verified_fields`, `audit_logs`) must not be destructively modified.
- **Target**: **Zero breaking schema regressions** on Module 1 test suite.

### `NFR-M2-006`: Auditability & Anti-Repudiation
- **Description**: All reviewer manual overrides must generate an immutable audit log entry recording actor UUID, IP address, previous value, new value, and stated justification.

---

## 4. Scope Boundaries & Explicit Non-Goals

| In Scope for Module 2 | Explicit Non-Goals (Out of Scope for Module 2) |
| :--- | :--- |
| Chronological instrument and transaction reconciliation. | Issuing automated judicial title certificates or title guarantees. |
| Gap detection, date conflict detection, and extent checks. | Replacing formal advocate or judicial examination of original paper records. |
| Matching registered mortgages with recorded discharge deeds. | Guaranteeing off-record unwritten family partitions or oral tenancy claims. |
| Cross-referencing registered deeds against revenue records. | Conclusive adjudication of civil disputes or court litigation. |
| Converting regional measurement units to metric hectares. | Physical cadastral boundary surveying (handled in Module 3 GIS). |
| Producing structured analytical Title Examination Reports. | Generating conclusive ratings such as "100% Clear Title" or "Fatal Defect". |

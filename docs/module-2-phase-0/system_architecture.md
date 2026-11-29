# LandGov AI — Module 2 Phase 0: System Architecture Specification

**Module Title**: Title Verification, Encumbrance Analysis and Ownership Lineage Reconciliation  
**Document Reference**: `LANDGOV/M2/P0/ARCH-001`  
**Status**: Authoritative Architecture Specification (Phase 1.1 Validated)  
**Version**: 1.2.0  
**Date**: November 2026  

---

## 1. Executive Architectural Summary

Module 2 represents the **Title Intelligence and Legal Lineage Core** of LandGov AI. Where Module 1 operates at the **document digitization layer** (extracting raw OCR, running NLP field extraction, and enforcing human verification over individual land documents), Module 2 operates at the **semantic, cross-document, and legal relationship layer**.

Module 2 transforms disparate verified documentary records—registered sale deeds, partition deeds, gift deeds, settlement deeds, inheritance records, encumbrance certificates (Form 15 / Form 16), revenue patta/khatauni passbooks, and field measurement sketches—into a coherent, multi-relational, and auditable **Property Title Knowledge Graph**.

```mermaid
flowchart TD
    subgraph Module1["Module 1: Document Preservation & Extraction (Read-Only)"]
        M1_Docs["documents & document_pages"]
        M1_OCR["ocr_results"]
        M1_Ext["extracted_fields"]
        M1_Ver["verified_fields (is_verified = true)"]
    end

    subgraph Module2Core["Module 2: Title Verification & Lineage Core"]
        M2_PropNorm["Property Identity Normalizer"]
        M2_DeedProc["Legal Instrument & Recital Analyzer"]
        M2_TxEng["Recorded Transaction Synthesizer"]
        M2_GraphEng["Lineage Relationship Engine (Proposed & Reviewed)"]
        M2_EncEng["Encumbrance & Charge Matcher"]
        M2_ReconEng["Multi-Record Reconciler"]
        M2_RiskEng["Title Risk & Evidence Evaluator"]
        M2_ReportGen["Title Examination Report Generator"]
    end

    subgraph Downstream["Future Modules (Modules 3-7)"]
        M3["Module 3: Cadastral GIS & Spatial Overlays"]
        M4["Module 4: Valuation & Stamp Duty Analysis"]
        M5["Module 5: Dispute & Litigation Tracking"]
        M6["Module 6: Land Acquisition & Compensation"]
        M7["Module 7: Public Portal & Decision Support"]
    end

    M1_Ver -->|Certified Extractions| M2_PropNorm
    M1_Ver -->|Instrument Text & Recitals| M2_DeedProc
    M1_Docs -->|Evidentiary Source| M2_DeedProc

    M2_PropNorm --> M2_TxEng
    M2_DeedProc --> M2_TxEng
    M2_TxEng --> M2_GraphEng
    M2_TxEng --> M2_EncEng

    M2_GraphEng --> M2_ReconEng
    M2_PropNorm --> M2_ReconEng
    M1_Ver -->|Revenue Records & Pattas| M2_ReconEng

    M2_ReconEng --> M2_RiskEng
    M2_GraphEng --> M2_RiskEng
    M2_EncEng --> M2_RiskEng

    M2_RiskEng --> M2_ReportGen

    M2_PropNorm -.->|Normalized Parcel UUIDs| M3
    M2_GraphEng -.->|Reconciled Ownership Chains| M4
    M2_RiskEng -.->|Discrepancy & Lis Pendens Flags| M5
    M2_ReportGen -.->|Title Summaries & Coverage| M6
    M2_ReportGen -.->|Verified Search Summaries| M7
```

---

## 2. Architectural Boundaries & Data Flow Constraints

### 2.1 Separation of Evidence vs. Analytical Inference

A foundational architectural invariant of LandGov AI is the strict separation between:
1. **Primary Documentary Evidence** (Module 1): Immutable scan files, hash-verified page images, raw OCR outputs, machine extraction candidates, and certified human-verified fields.
2. **Derived Title Knowledge & Inferences** (Module 2): Property identity clusters, legal instruments, named parties, substantive recorded transactions, proposed vs. reviewed lineage relationships, encumbrance correlations, reconciliation discrepancies, and analytical classifications.

Module 2 **never mutates** Module 1 tables:
- `documents`, `document_pages`, `document_files`, `ocr_results`, `extracted_fields`, `verified_fields`, and `review_records` are accessed **read-only**.
- Module 2 references Module 1 entities strictly via foreign keys with `ON DELETE RESTRICT`.
- When a reviewer verifies or corrects an extracted deed party or survey number in Module 1, Module 2 consumes the updated `verified_fields` snapshot without altering Module 1 audit trails.
- Within Module 2, historical evidence retention is strictly enforced: deletion of a registered property parcel is blocked (`ON DELETE RESTRICT`) at both database foreign-key and ORM levels if substantive legal evidence (`recorded_transactions`, `encumbrance_records`, `reconciliation_records`) references it.

### 2.2 Re-indexing & Invalidation Flow

When human verification modifies a field in Module 1 (e.g., correcting a survey number from `142/1` to `142/1A`):
1. An internal domain event (`VerifiedFieldUpdatedEvent`) triggers the Module 2 **Reconciliation Worker**.
2. Affected property clusters, recorded transactions, and lineage relationships are marked `NEEDS_REVALIDATION`.
3. Graph traversals, encumbrance correlations, and title examination reports are recalculated incrementally, maintaining complete version history.

---

## 3. Subsystem Architecture

Module 2 is organized into decoupled domain services designed to separate distinct legal concepts:

```mermaid
flowchart LR
    subgraph S1["Subsystem 1: Property Identity Normalizer"]
        S1_Parse["Survey & Subdivision Parser"]
        S1_Geo["LGD Geo-Hierarchy Resolver"]
        S1_Cluster["Parcel Identity Matcher & Alias Table"]
    end

    subgraph S2["Subsystem 2: Instrument & Party Analyzer"]
        S2_Class["Instrument Classifier (Sale, Partition, Gift, etc.)"]
        S2_Parties["Party Extractor (Vendor, Vendee, Mortgagor, Heirs)"]
        S2_Recital["Recital Clause & Prior Title Parser"]
        S2_Sched["Schedule of Property Extractor"]
    end

    subgraph S3["Subsystem 3: Transaction & Lineage Engine"]
        S3_Tx["Recorded Transaction Classifier"]
        S3_Rel["Proposed vs. Reviewed Relationship Builder"]
        S3_Branch["Alternative Interpretations & Branch Manager"]
        S3_Gap["Coverage & Search Period Evaluator"]
    end

    subgraph S4["Subsystem 4: Encumbrance Matcher"]
        S4_EC15["EC Form 15 Transaction Parser"]
        S4_EC16["EC Form 16 Nil EC Validator"]
        S4_Charge["Mortgage vs Discharge Correlator"]
        S4_Lis["Lis Pendens & Attachment Tracker"]
    end

    subgraph S5["Subsystem 5: Multi-Record Reconciler"]
        S5_DeedVsRev["Deed vs Revenue Record (Patta) Matcher"]
        S5_Extent["Land Extent & Unit Reconciler"]
        S5_Boundary["Four-Boundary Consistency Checker"]
        S5_Discrepancy["Discrepancy Categorization Engine"]
    end

    subgraph S6["Subsystem 6: Title Risk & Report Generator"]
        S6_Rules["Heuristic Defect Evaluator"]
        S6_Classify["Evidence-Based Analytical Classifier"]
        S6_Report["Title Examination Report Generator"]
    end

    S1 --> S3
    S2 --> S3
    S2 --> S4
    S3 --> S5
    S4 --> S5
    S5 --> S6
```

---

### 3.1 Subsystem 1: Property Identity Normalization Subsystem
- Standardizes multi-format land parcel identifiers across varying state formats (Tamil Nadu Survey/Subdivision, UP Khasra/Khatauni, Karnataka Survey/Surnoc/Hissa, Maharashtra Gat/Hissa).
- Resolves administrative hierarchy using Local Government Directory (LGD) codes (State $\rightarrow$ District $\rightarrow$ Taluk $\rightarrow$ Village).
- Clusters historical document references to the physical parcel despite spelling variations, re-survey renumbering, or survey-to-khasra conversions via `property_identifiers`.
- Tracks cadastral parent-child parcel lineage via `parent_property_id`, capturing subdivision splits (e.g. Survey 142 $\rightarrow$ 142/1, 142/2) and amalgamations/mergers across generations.

---

### 3.2 Subsystem 2: Legal Instrument & Recital Analyzer Subsystem
- Classifies legal instruments under the *Transfer of Property Act, 1882* and *Registration Act, 1908*:
  - **Conveyance / Absolute Transfer**: Sale Deed, Gift Deed, Exchange Deed.
  - **Devolution / Family Arrangement**: Partition Deed, Settlement Deed, Release Deed, Will, Succession Certificate.
  - **Security / Financial Charge**: Simple Mortgage, English Mortgage, Mortgage by Conditional Sale, Memorandum of Deposit of Title Deeds (MODTD).
  - **Charge Discharge**: Deed of Reconveyance, Receipt of Discharge / Redemption.
  - **Leasehold & Rights**: Perpetual Lease, Long-Term Lease, Power of Attorney (GPA/SPA).
  - **Administrative / Fiscal**: Patta Passbook, Town Survey Land Register (TSLR) Extract.
- Supports multi-parcel conveyances under a single deed via `instrument_properties` M:N junction table, allowing one instrument to affect multiple distinct survey numbers without violating registered document uniqueness constraints.
- Extracts and structures party roles (`instrument_parties`):
  - Transferors, Transferees, Donors, Donees, Mortgagors, Mortgagees, Settlors, Settlees, Releasors, Releasees, Lessors, Lessees, Testators, Legal Heirs, Pattadars, GPA Holders.
- Resolves cross-document party identities via `canonical_parties`, linking deed-specific spelling variants, aliases, and honorific forms to standardized canonical entities for reliable cross-instrument provenance tracking.
- Parses recital clauses (`RecitalParser`): extracts prior title declarations (e.g. *"Vendor acquired vide Sale Deed Doc No. 1234/1995"*).
- Parses Schedule of Property: supports multiple distinct schedules per instrument (`property_schedules.schedule_designation` e.g., `'A'`, `'B'`, `'ITEM_1'`), each recording parcel link, stated extents, measurement units, converted square meters, and four boundaries (N, S, E, W).

---

### 3.3 Subsystem 3: Transaction & Lineage Relationship Engine

#### Fundamental Concept: Decoupling Transactions from Ownership Transfers
- **Transactions Are Not Uniformly Ownership Transfers**:
  - A mortgage creates a security encumbrance, not an ownership transfer.
  - A lease creates a leasehold interest, not title alienation.
  - A release deed among co-sharers rearranges undivided shares, whereas a release to a stranger is ineffective under Indian law (*Kuppuswami Chettiar*, 1967).
  - An agreement of sale / GPA does not convey title (*Suraj Lamp*, 2012).
- **Recorded Transactions Entity (`recorded_transactions`)**:
  - Represents the legal event evidenced by the instrument (e.g. `MORTGAGE_CREATION`, `CONVEYANCE_SALE`, `PARTITION_ALLOCATION`).
- **Proposed vs. Reviewed Relationships (`lineage_relationships`)**:
  - The engine generates candidate relationships marked with `hypothesis_status`:
    - `PROPOSED`: Algorithmic link based on recitals, party names, and dates.
    - `ACCEPTED`: Reviewer confirmed link.
    - `REJECTED`: Reviewer discarded link.
    - `DISPUTED`: Conflicting claims between rival parties.
    - `ALTERNATIVE`: Competing valid legal interpretations of title devolution.
- **Support for Multi-Branching, Disconnected, and Non-Acyclic Graphs**:
  - The lineage engine does **not** assume title is a single, clean acyclic chain.
  - It supports:
    - *Multi-party co-ownership branching* (1 ancestor $\rightarrow$ 5 legal heirs $\rightarrow$ fractional conveyances).
    - *Cycles* (A mortgages by conditional sale to B; B reconveys to A; A re-acquires).
    - *Disconnected fragments* (Deed 1 in 1960; Deed 2 in 1995 with an unproved intervening link).
    - *Alternative interpretation branches* (`interpretation_branch_id = 'BRANCH_A'` vs `'BRANCH_B'`).
- **Search Period & Coverage Evaluation**:
  - Evaluates search span based on requested window (e.g., 30 years).
  - Explicitly states:
    - Limitation Act Article 65 provides a **12-year** limitation period for possession suits based on title, running from when possession becomes adverse to plaintiff.
    - Section 90 of IEA / Section 92 of BSA provides a **rebuttable evidentiary presumption** for 30-year-old documents produced from proper custody.
    - 30-year and 44-year search periods are institutional conveyancing standards, not universal statutory mandates.
    - Identifies any undocumented temporal gaps within the examined search period.

---

### 3.4 Subsystem 4: Encumbrance & Charge Matching Engine
- Ingests Encumbrance Certificates (Form 15 transactions and Form 16 Nil ECs).
- Correlates originating financial charges (simple mortgages, MODTDs, bank hypothecations) with subsequent satisfaction instruments (Deeds of Reconveyance, registered Receipts of Discharge).
- Supports partial mortgage release and discharge tracking (`released_amount`, `remaining_amount`, `PARTIALLY_DISCHARGED` status) alongside full satisfaction.
- Flags un-discharged mortgages as `ACTIVE` charges.
- Detects *Lis Pendens* notices (Section 52 TPA) and civil court attachments.

---

### 3.5 Subsystem 5: Multi-Record Reconciliation Subsystem
- Cross-references registered deeds against administrative and fiscal revenue records:
  - **Deed vs. Patta/Khatauni**: Under Supreme Court doctrine (*Sawarni v. Inder Kaur*, 1996; *Bhimabai*, 2019), a Patta is a fiscal record of revenue liability, not a document of title. Discrepancies are flagged as un-mutated transfers.
  - **Extent Reconciliation**: Calculates variance between deed extent, revenue record extent, and FMB survey map extent.
  - **Boundary Consistency**: Compares North, South, East, West boundaries across successive instruments to detect boundary drift.

---

### 3.6 Subsystem 6: Title Risk Assessment & Report Engine
- Evaluates deterministic, explainable heuristic rules across transactions, lineage relationships, encumbrance states, and multi-record discrepancies.
- Computes Title Integrity Index (0–100) based strictly on documentary completeness and absence of unresolved conflicts.
- Classifies title findings into **Evidence-Based Analytical Classifications**:
  1. `NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS`
  2. `POTENTIAL_ISSUES_REQUIRING_REVIEW`
  3. `SIGNIFICANT_DOCUMENTARY_DISCREPANCIES`
  4. `INSUFFICIENT_EVIDENCE`
  5. `UNRESOLVED_CONFLICTS`
- Generates structured Title Examination Reports detailing:
  - Examined records coverage (dates, document numbers, search duration).
  - Explicit scope boundaries and unexamined gaps.
  - Presumptive current owners and root of title.
  - Active vs discharged encumbrances.
  - Discrepancy reconciliation table.
  - Mandatory statutory notice and legal disclaimers.

---

## 4. End-to-End Processing Workflow

```mermaid
sequenceDiagram
    autonumber
    participant Client as User / API Client
    participant M2API as Module 2 FastAPI Router
    participant PropNorm as Property Normalizer
    participant InstProc as Instrument & Party Processor
    participant TxEng as Transaction Synthesizer
    participant LineageEng as Lineage Relationship Engine
    participant EncEng as Encumbrance Matcher
    participant ReconEng as Multi-Record Reconciler
    participant RiskEng as Risk & Evidence Evaluator
    participant M1DB as Module 1 DB (Read-Only)
    participant M2DB as Module 2 DB (Read-Write)

    Client->>M2API: POST /api/v1/properties/register-parcel
    M2API->>PropNorm: Normalize Survey & LGD Hierarchy
    PropNorm->>M2DB: Persist Property & Identifier Aliases
    M2API-->>Client: 201 Created (Property UUID)

    Client->>M2API: POST /api/v1/instruments/link (Property UUID, Document UUID)
    M2API->>M1DB: Fetch Verified Fields (is_verified = true)
    M1DB-->>M2API: Parties, Boundaries, Extent, SRO, Date
    M2API->>InstProc: Parse Instrument Nature, Parties, Schedule
    InstProc->>M2DB: Persist LegalInstrument, InstrumentParties, PropertySchedule

    M2API->>TxEng: Synthesize Recorded Transactions
    TxEng->>M2DB: Persist RecordedTransactions (Sale, Mortgage, Partition, etc.)

    M2API->>LineageEng: Build Candidate Relationships
    LineageEng->>M2DB: Persist LineageRelationships (PROPOSED, ALTERNATIVE)

    M2API->>EncEng: Ingest & Correlate EC (Form 15/16)
    EncEng->>M2DB: Match Charges with Discharges (ACTIVE vs DISCHARGED)

    M2API->>ReconEng: Execute Multi-Record Cross-Verification
    ReconEng->>M2DB: Persist ReconciliationRecords (Deed vs Patta vs Survey)

    M2API->>RiskEng: Evaluate Evidence & Generate Report
    RiskEng->>M2DB: Persist TitleExaminationReport with Analytical Classification
    M2API-->>Client: 200 OK (Report with Examined Coverage & Disclaimers)
```

---

## 5. Downstream Integration Boundaries (Modules 3–7)

| Downstream Module | Integration Interface | Data Consumed from Module 2 |
| :--- | :--- | :--- |
| **Module 3: Cadastral Mapping & GIS** | Normalized Parcel Link | `normalized_parcel_id`, boundary descriptions, and standardized square-meter extent to correlate with spatial polygons. |
| **Module 4: Valuation & Stamp Duty Analysis** | Transaction & Lineage Data | Historical consideration amounts, transaction types, and land use to evaluate guideline values and stamp duty deficits. |
| **Module 5: Dispute & Litigation Tracking** | Party & Title Defect Match | Owner and party names, survey numbers, and *lis pendens* flags to match against e-Courts case registries. |
| **Module 6: Land Acquisition & Compensation** | Reconciled Presumptive Owners | Identified co-owners, share fractions, and verified root deeds for establishing awardee eligibility under RFCTLARR Act 2013. |
| **Module 7: Public Portal & Decision Support** | Title Search Summary | Redacted Title Examination Reports with analytical classifications and statutory limitation notices. |

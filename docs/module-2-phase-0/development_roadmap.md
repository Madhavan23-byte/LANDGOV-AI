# LandGov AI — Module 2 Phase 0: Development Roadmap & Phase Plan

**Module Title**: Title Verification, Encumbrance Analysis and Ownership Lineage Reconciliation  
**Document Reference**: `LANDGOV/M2/P0/ROADMAP-001`  
**Status**: Authoritative Development Plan (Post-Review Corrected)  
**Version**: 1.1.0  
**Date**: November 2026  

---

## 1. Executive Roadmap Overview

The development of Module 2 will proceed across **10 structured, verifiable, and strictly sequenced phases**, adhering to the proven engineering methodology established in Module 1:
- Zero breaking changes to Module 1 tables, models, or APIs.
- Comprehensive automated test suites (unit, integration, and security) for every phase before advancement.
- Strict Git branch workflow: verification of clean working tree, deterministic commits, and thorough documentation.
- Dual-layer validation: backend Python test suites ($\ge 95\%$ coverage target) and frontend UI component test suites.

```mermaid
flowchart TD
    P1["Phase 1: Data Modeling & Schema Implementation"] --> P2["Phase 2: Property Identity Normalization"]
    P2 --> P3["Phase 3: Instrument & Party Analyzer"]
    P3 --> P4["Phase 4: Transaction & Lineage Engine"]
    P4 --> P5["Phase 5: Encumbrance & Charge Matcher"]
    P5 --> P6["Phase 6: Multi-Record Reconciler"]
    P6 --> P7["Phase 7: Evidence-Based Report Generator"]
    P7 --> P8["Phase 8: REST API & RBAC Enforcement"]
    P8 --> P9["Phase 9: Frontend Title Intelligence UI"]
    P9 --> P10["Phase 10: Integration, Hardening & Demo"]
```

---

## 2. Phase-by-Phase Implementation Specifications

### Phase 1: Data Modeling & Schema Implementation (including Phase 1.1 Validation)
- **Goal**: Implement the complete Module 2 relational schema via Alembic migrations and SQLAlchemy 2.0 async models, validated against real-world Indian conveyancing scenarios.
- **Prerequisites**: Module 1 database head `8f2c3a1b4d5e`.
- **Key Tasks**:
  1. Author Alembic migrations:
     - `versions/f363323f43e5_create_module_2_title_and_lineage_tables.py` creating base Module 2 tables (`properties`, `property_identifiers`, `legal_instruments`, `instrument_parties`, `property_schedules`, `recorded_transactions`, `lineage_relationships`, `encumbrance_records`, `reconciliation_records`, `title_examination_reports`).
     - `versions/c569cd023521_reconcile_multi_property_and_canonical_.py` adding `canonical_parties`, `instrument_properties`, multi-schedule support (`schedule_designation`), cadastral lineage (`parent_property_id`), partial mortgage release tracking, and evidence retention constraints (`RESTRICT`).
  2. Implement SQLAlchemy models in `backend/app/models/module2/`:
     - `property.py`, `instrument.py`, `party.py`, `transaction.py`, `lineage.py`, `encumbrance.py`, `reconciliation.py`, `title_report.py`.
  3. Enforce `ON DELETE RESTRICT` foreign key relationships pointing to Module 1 `documents.id`, `verified_fields.id`, and `users.id`, as well as on `properties.id` from substantive legal evidence tables (`recorded_transactions`, `encumbrance_records`, `reconciliation_records`).
- **Deliverables**: Alembic migration scripts, SQLAlchemy models, 24 unit/integration tests (`backend/tests/test_module2_models.py`), migration rollback verification.
- **Acceptance Criteria**: `alembic upgrade head` and `alembic downgrade -1` execute cleanly with zero database integrity violations or Module 1 data mutation; all 24 model tests pass.

---

### Phase 2: Property Identity Normalization & Registration Service
- **Goal**: Build service to parse, normalize, and cluster land parcel identifiers across diverse Indian state formats.
- **Key Tasks**:
  1. Implement `SurveyIdentifierNormalizer`: parse composite survey/subdivision strings (e.g. `142/1A`, `142-1-B`, `Khasra 45/2`).
  2. Implement Local Government Directory (LGD) geo-hierarchy validator (State $\rightarrow$ District $\rightarrow$ Taluk $\rightarrow$ Village).
  3. Implement `PropertyResolutionService`: match incoming instrument parcels against existing property records; identify aliases or resurvey renumbering.
  4. Implement `PropertyRepository` for CRUD and spatial/text lookup.
- **Deliverables**: Normalization service, parser regexes, unit tests with edge-case survey formats.
- **Acceptance Criteria**: Accurately standardizes diverse survey numbering conventions and groups historical aliases without duplicating parcels.

---

### Phase 3: Legal Instrument & Party Analysis Service
- **Goal**: Classify registered and statutory instruments, extract party roles, and parse prior root of title recitals.
- **Key Tasks**:
  1. Ingest Module 1 verified extractions for instruments (`SALE_DEED`, `PARTITION_DEED`, `GIFT_DEED`, `MORTGAGE_DEED`, `WILL`, `RELEASE_DEED`).
  2. Implement `PartyExtractor`: parse transferors, transferees, mortgagors, claimants, shares, and mask PII (PAN/Aadhaar).
  3. Implement `RecitalClauseParser`: extract prior title declarations (e.g. "Vendor purchased vide Doc No. 450/1980").
  4. Implement `PropertyScheduleParser`: extract four boundaries (N, S, E, W) and standardize area extents (Acres, Cents, Gunthas $\rightarrow m^2$).
- **Deliverables**: Instrument analysis service, regex/NLP extractors, unit tests on synthetic deed recitals.
- **Acceptance Criteria**: $\ge 90\%$ extraction precision on prior title doc numbers and boundaries from verified instrument text.

---

### Phase 4: Transaction & Lineage Relationship Engine
- **Goal**: Build a multi-relational graph engine separating parties, legal instruments, recorded transactions, proposed relationships, and reviewed relationships.
- **Key Tasks**:
  1. Implement `RecordedTransactionSynthesizer`:
     - Distinguish transaction types: Conveyance, Partition, Gift, Settlement, Devolution, Mortgage Creation, Mortgage Release, Lease, Court Attachment.
     - Never treat mortgages or leases as ownership transfers.
  2. Implement `LineageRelationshipEngine`:
     - Synthesize candidate relationships marked `status = 'PROPOSED'` with confidence scores.
     - Support reviewer adjudication (`ACCEPTED`, `REJECTED`, `DISPUTED`).
     - Support alternative interpretation branches (`interpretation_branch_id = 'BRANCH_A' | 'BRANCH_B'`).
     - Support cycles (reconveyances, buy-backs) and multi-party branches (partitions, co-owners).
     - Support disconnected historical fragments.
  3. Implement Search Period & Coverage Evaluator:
     - Evaluate continuity over requested search window (default 30 years).
     - Incorporate legal foundations: Limitation Act Article 65 (12-year title-based possession suit); IEA Section 90 / BSA 2023 Section 92 (rebuttable 30-year ancient document presumption); 30/44-year institutional conveyancing standards.
     - Identify and report undocumented gaps.
- **Deliverables**: Transaction engine, lineage relationship graph, cycle handling tests, branch resolution tests.
- **Acceptance Criteria**: Reconstructs complex lineages with branches and cycles without assuming a single acyclic chain.

---

### Phase 5: Encumbrance & Charge Matching Engine
- **Goal**: Ingest Encumbrance Certificates (Form 15 / Form 16) and match active charges to discharge transactions.
- **Key Tasks**:
  1. Ingest Form 15 transaction rows and validate Form 16 Nil EC parameters.
  2. Implement `ChargeCorrelationEngine`:
     - Correlate simple mortgages and MODTDs against registered Deeds of Reconveyance or Receipts of Discharge.
     - Detect unmatched, outstanding active charges.
  3. Implement *Lis Pendens* and court attachment tracking under Section 52 Transfer of Property Act.
- **Deliverables**: Encumbrance matching service, correlation logic, test suites for full and partial loan discharge scenarios.
- **Acceptance Criteria**: Accurately correlates registered discharges to parent mortgages and marks unredeemed charges as `ACTIVE`.

---

### Phase 6: Multi-Record Reconciliation Subsystem
- **Goal**: Reconcile registered instruments against administrative revenue records (Patta/Khatauni) and cadastral survey extents.
- **Key Tasks**:
  1. Implement `DeedRevenueMatcher`: compare registered owner in deed vs. Pattadar/Khatauni record (enforcing *Suraj Lamp* and *Sawarni* principles).
  2. Implement `ExtentReconciler`: calculate percentage variance between deed extent, revenue extent, and FMB survey extent.
  3. Implement `BoundaryConsistencyChecker`: detect boundary drift across successive title deeds.
  4. Classify discrepancies by severity (`CRITICAL`, `HIGH`, `MEDIUM`, `LOW`) and generate `reconciliation_records`.
- **Deliverables**: Reconciliation service, discrepancy evaluator, unit tests on mismatch scenarios.
- **Acceptance Criteria**: Identifies un-mutated transfers, extent variances $>5\%$, and conflicting ownership claims across record types.

---

### Phase 7: Evidence-Based Title Risk Assessment & Report Engine
- **Goal**: Evaluate deterministic title risk rules, compute Title Integrity Index (0–100), and generate formal Title Examination Reports using evidence-based analytical classifications.
- **Key Tasks**:
  1. Implement `TitleRiskEvaluator`: rule-based heuristic scoring across lineage gaps, active encumbrances, and revenue discrepancies.
  2. Enforce **Evidence-Based Analytical Classifications**:
     - `NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS`
     - `POTENTIAL_ISSUES_REQUIRING_REVIEW`
     - `SIGNIFICANT_DOCUMENTARY_DISCREPANCIES`
     - `INSUFFICIENT_EVIDENCE`
     - `UNRESOLVED_CONFLICTS`
  3. Format structured Title Examination Reports:
     - Document examined records coverage (counts, dates, types, gaps).
     - Explicit scope limitations.
     - Statutory legal notices (Registration Act Sec 17/49, *Suraj Lamp*, *Sawarni*, BSA 2023 Sec 92 / IEA Sec 90).
- **Deliverables**: Risk evaluation engine, report generator, export formatting templates, tests.
- **Acceptance Criteria**: Transparent, explainable risk score breakdown with statutory legal notices on every generated report; zero conclusive declarations.

---

### Phase 8: Module 2 REST API & RBAC Enforcement
- **Goal**: Expose all Module 2 capabilities via secure, documented FastAPI endpoints with granular RBAC.
- **Key Tasks**:
  1. Implement API routers: `/properties`, `/instruments`, `/lineage`, `/encumbrances`, `/reconciliation`, `/title-reports`.
  2. Enforce RBAC permission matrix (`VIEWER`, `REVIEWER`, `OFFICER`, `SUPERVISOR`, `ADMIN`).
  3. Add input validation, pagination, query filtering, and RFC 7807 error responses.
  4. Implement report sign-off and approval workflow with dual-custody verification.
- **Deliverables**: FastAPI routers, dependency injection guards, OpenAPI documentation, API integration test suite.
- **Acceptance Criteria**: All endpoints authenticated; unauthorized or IDOR attempts rejected with 401/403; 100% test pass rate.

---

### Phase 9: Frontend Title Intelligence Workspace
- **Goal**: Build an intuitive, accessible frontend interface for title examination, lineage visualization, and discrepancy reconciliation.
- **Key Tasks**:
  1. Interactive Lineage Graph component (visualizing parties, transactions, proposed vs reviewed edges, cycles, and alternative branches).
  2. Encumbrance Timeline & Charge Reconciler component.
  3. Multi-Record Discrepancy Adjudication Workbench (side-by-side deed vs patta comparison).
  4. Title Examination Report viewer displaying analytical classifications, coverage summaries, and supervisor approval trigger.
- **Deliverables**: Frontend components, state management, Vitest unit tests, clean production build.
- **Acceptance Criteria**: Responsive UI, visual graph rendering, accessibility compliance, clean Vite production bundle.

---

### Phase 10: End-to-End System Testing, Security Hardening & Demonstration
- **Goal**: Conduct complete integration testing across Module 1 and Module 2, audit security, and demonstrate realistic title examination scenarios.
- **Key Tasks**:
  1. Author end-to-end integration test suites simulating 30-year multi-generational property lineages:
     - No Material Issues Scenario (clean ancestral sale $\rightarrow$ mutation $\rightarrow$ partition).
     - Encumbered Title Scenario (active mortgage without discharge).
     - Documentary Discrepancy Scenario (un-mutated revenue record, extent variance, GPA-only transfer).
  2. Conduct comprehensive security audit (IDOR, SQL injection, PII leakage, privilege escalation).
  3. Author executable demonstration script: `scripts/run_module_2_demo.py`.
  4. Compile final Module 2 verification report.
- **Deliverables**: E2E test suite, security report, demo script, updated root documentation.
- **Acceptance Criteria**: All unit, integration, and security tests pass; demo script executes end-to-end flawlessly; zero regressions in Module 1.

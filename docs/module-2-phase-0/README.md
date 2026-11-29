# LandGov AI — Module 2 Phase 0: Planning & Specification Suite

**Module Title**: Title Verification, Encumbrance Analysis and Ownership Lineage Reconciliation  
**Document Reference**: `LANDGOV/M2/P0/README-001`  
**Phase**: Module 2 Phase 0 — Documentation & Architecture Generation  
**Status**: Authoritative Planning Suite (Post-Review Corrected)  
**Version**: 1.1.0  
**Date**: November 2026  

---

## 1. Overview

This directory (`docs/module-2-phase-0/`) contains the complete, authoritative architectural, legal, database, and engineering specifications for **Module 2: Title Verification, Encumbrance Analysis and Ownership Lineage Reconciliation** of the LandGov AI platform.

Module 2 builds directly upon the digitized documents, hash-verified pages, and certified extractions produced by Module 1, establishing a multi-relational, legal-grade **Property Title Knowledge Graph** for Indian land parcels.

---

## 2. Documentation Suite Navigation Index

The suite consists of nine comprehensive, cross-referenced specifications:

| # | Document | File Reference | Primary Focus & Summary |
| :-: | :--- | :--- | :--- |
| **1** | **Requirements Specification** | [requirements_specification.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/module-2-phase-0/requirements_specification.md) | 17 Functional Requirements (`FR-M2-001` to `017`) and 6 Non-Functional Requirements (`NFR-M2-001` to `006`) with unique IDs, MoSCoW prioritization, and measurable acceptance criteria. |
| **2** | **Repository Inspection Report** | [repository_inspection_report.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/module-2-phase-0/repository_inspection_report.md) | Baseline verification of commit `0a221222`, test execution results (190 backend, 7 frontend passed), inventory of reusable Module 1 components, and non-destructive integration rules. |
| **3** | **System Architecture** | [system_architecture.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/module-2-phase-0/system_architecture.md) | Separation of evidence vs. inference; decoupled modeling of Parties, Properties, Legal Instruments, Recorded Transactions, Proposed vs. Reviewed Relationships, and Encumbrances; and downstream integration boundaries (Modules 3–7). |
| **4** | **Database Design** | [database_design.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/module-2-phase-0/database_design.md) | Relational schema in PostgreSQL 16 defining 15 tables, entity-relationship diagrams, foreign keys (`ON DELETE RESTRICT` to Module 1 and on substantive evidence), B-tree/GIN indexes, canonical party identity resolution and merger audit, M:N multi-property conveyances and encumbrances, and additive Alembic migration plan. |
| **5** | **REST API Specification** | [api_specification.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/module-2-phase-0/api_specification.md) | FastAPI endpoint contracts under `/api/v1/` for properties, instruments, lineage relationships, encumbrances, reconciliation, and title reports; RBAC permissions, and OpenAPI schemas. |
| **6** | **Legal & Data Source Registry** | [legal_and_data_source_registry.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/module-2-phase-0/legal_and_data_source_registry.md) | Central statutory framework (Registration Act 1908 Sec 17/49, TPA 1882, Limitation Act 1963 Art 65, BSA 2023 Sec 92 / IEA Sec 90), Supreme Court precedents (*Suraj Lamp*, *Sawarni*, *Bhimabai*, *Kuppuswami*), and statutory notice standards. |
| **7** | **Security & Risk Assessment** | [security_and_risk_assessment.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/module-2-phase-0/security_and_risk_assessment.md) | STRIDE threat model for title intelligence, AI hallucination / homonym confusion mitigations, PII redaction policy (Aadhaar/PAN), graph cycle guardrails, and non-repudiation audit trails. |
| **8** | **Development Roadmap** | [development_roadmap.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/module-2-phase-0/development_roadmap.md) | 10-phase sequential execution plan (Phase 1 Data Modeling $\rightarrow$ Phase 10 Final Integration & Demo) with tasks, deliverables, and acceptance criteria. |
| **9** | **Suite Overview & README** | [README.md](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/docs/module-2-phase-0/README.md) | *This document* — executive directory summary, navigation table, and architectural governance principles. |

---

## 3. Core Architectural & Legal Commitments

All specifications in this suite strictly enforce the following governance invariants:

1. **Read-Only Ingestion of Module 1**:
   - Module 2 reads verified data from `documents`, `ocr_results`, and `verified_fields` (`is_verified = true`).
   - Module 2 creates new additive tables in PostgreSQL and **never modifies or drops Module 1 tables**.
2. **Decoupled Legal Modeling (Beyond Ownership Transfers)**:
   - Distinctly models **Parties**, **Properties**, **Legal Instruments**, **Recorded Transactions**, **Proposed Relationships**, **Reviewed Relationships**, and **Encumbrance Relationships**.
   - Mortgages, leases, and court attachments are modeled as encumbrances/burdens, not ownership transfers.
   - The graph engine supports alternative interpretations, disputed relationships, branching lineages, and cycles (reconveyances, buy-backs), without assuming a single acyclic chain.
3. **Evidence-Based Analytical Classifications**:
   - Conclusive labels such as `CLEAR_TITLE` or `FATAL_DEFECT` are strictly prohibited.
   - Reports output evidence-based analytical classifications:
     - `NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS`
     - `POTENTIAL_ISSUES_REQUIRING_REVIEW`
     - `SIGNIFICANT_DOCUMENTARY_DISCREPANCIES`
     - `INSUFFICIENT_EVIDENCE`
     - `UNRESOLVED_CONFLICTS`
   - Every report programmatically communicates **examined-document coverage** (counts, search span, record types) and **explicit scope limitations**.
4. **Adherence to Authoritative Indian Land Law**:
   - **Registration Act, 1908**: Compulsory registration under Section 17(1) with statutory exceptions under Section 17(2); Section 49 effect of non-registration, including the proviso for specific performance contracts and collateral transactions.
   - **Revenue Records Are Not Title**: Following *Suraj Lamp & Industries (2012)* and *Sawarni v. Inder Kaur (1996)*, Patta/Khatauni entries are recognized as fiscal accounts of revenue liability, not documents conferring or extinguishing ownership.
   - **Search Window Legal Foundations**: Limitation Act Article 65 provides a 12-year limitation period for title-based possession suits running from adverse possession (not a universal 13-year statutory search command). Section 90 IEA / Section 92 BSA provides a rebuttable evidentiary presumption for 30-year-old documents from proper custody in court (not a statutory title investigation mandate). 30-year and 44-year searches represent institutional conveyancing standards, not universal legislative commands.

---

## 4. Phase 0 Completion & Handover

With the completion of this final review and correction:
- **Phase 0 Documentation Suite is complete and rigorously verified**.
- The repository remains on clean branch `main`.
- Zero application code, migrations, or database changes have been created.
- Implementation of **Module 2 Phase 1 (Data Modeling & Schema Implementation)** awaits formal user review and explicit authorization.

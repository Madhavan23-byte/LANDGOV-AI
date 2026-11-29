# LandGov AI — Module 2 Phase 0: Security & Risk Assessment

**Module Title**: Title Verification, Encumbrance Analysis and Ownership Lineage Reconciliation  
**Document Reference**: `LANDGOV/M2/P0/SEC-001`  
**Status**: Authoritative Security & Risk Analysis (Post-Review Corrected)  
**Version**: 1.1.0  
**Date**: November 2026  

---

## 1. Executive Summary

Module 2 deals with high-stakes legal inferences, financial encumbrance liabilities, property ownership provenance, and multi-record reconciliation. Malicious tampering, unauthorized elevation of privilege, or algorithmic hallucination in this module can lead to severe real-world consequences: fraudulent property clearances, unrecorded mortgages, unauthorized land alienation, and institutional liability.

This document conducts a rigorous **STRIDE Threat Modeling** analysis for Module 2, evaluates **AI/ML inference and legal risk vectors**, and defines strict **security controls, data protection policies, and mitigation architectures**.

---

## 2. STRIDE Threat Model

```mermaid
flowchart TD
    subgraph STRIDE["Module 2 Threat Vectors"]
        S["Spoofing: Reviewer / Officer Impersonation"]
        T["Tampering: Relationship & Encumbrance Status Alteration"]
        R["Repudiation: Denial of Report Approval or Defect Waiver"]
        I["Information Disclosure: PII & Financial Consideration Leakage"]
        D["Denial of Service: Graph Cycle Infinite Loops & Deep Recursion"]
        E["Elevation of Privilege: Unauthorized Title Report Sign-Off & IDOR"]
    end

    subgraph Controls["Architecture Controls & Mitigations"]
        C_Auth["OAuth2 JWT + Live DB Account/Role Verification"]
        C_Audit["Immutable Audit Records & Strict Foreign Key Constraints"]
        C_NonRep["Dual-Signoff Workflow & Cryptographic Logging"]
        C_Mask["PII Masking (PAN/Aadhaar) & Field-Level Access Control"]
        C_Graph["NetworkX Cycle Handling & CTE MAX_DEPTH Guardrails"]
        C_RBAC["Backend Fast-API Depends Role Enforcement & IDOR Scoping"]
    end

    S --> C_Auth
    T --> C_Audit
    R --> C_NonRep
    I --> C_Mask
    D --> C_Graph
    E --> C_RBAC
```

---

### 2.1 Spoofing (Identity & Authority)

| Threat Scenario | Risk Level | Architectural Mitigation |
| :--- | :---: | :--- |
| **Impersonation of Approving Legal Officer**: A rogue user approves a Title Examination Report under an executive officer's identity. | **CRITICAL** | Every report approval (`POST /api/v1/title-reports/{id}/approve`) verifies the authenticated user's token against the database, checks `is_active == true`, and mandates role `SUPERVISOR` or `ADMIN`. The `approved_by_user_id` is stamped directly from the validated JWT claims. |
| **Fabricated Registration References**: An attacker manually submits arbitrary registration document numbers to create fake lineage links. | **HIGH** | Legal instrument links require an existing, verified Module 1 `document_id` (`ON DELETE RESTRICT`). Unverified documents cannot create accepted lineage relationships without explicit reviewer adjudication (`hypothesis_status = 'ACCEPTED'`). |

---

### 2.2 Tampering (Data Integrity)

| Threat Scenario | Risk Level | Architectural Mitigation |
| :--- | :---: | :--- |
| **Falsification of Encumbrance Discharge**: Modifying an active bank mortgage status from `ACTIVE` to `DISCHARGED` without a registered discharge transaction. | **CRITICAL** | The encumbrance matcher rejects state transitions to `DISCHARGED` unless paired with a valid `discharge_transaction_id` or an explicit reviewer justification with user UUID, timestamp, and audit trail entry. |
| **Tampering with Schedule Boundaries**: Modifying North/South/East/West boundaries in `property_schedules` to encompass adjacent government land. | **HIGH** | Schedule data is immutable once verified. Any modification triggers a new version in `property_schedules` and marks downstream reconciliation as `NEEDS_REVALIDATION`. |
| **Direct Database Manipulation of Lineage Relationships**: Modifying relationships directly in SQL. | **HIGH** | Lineage relationships require valid source and target party foreign keys and transaction foreign keys. Multi-record reconciliation checks identify dangling links. |

---

### 2.3 Repudiation (Accountability & Audit)

| Threat Scenario | Risk Level | Architectural Mitigation |
| :--- | :---: | :--- |
| **Repudiation of Discrepancy Waiver**: An officer waives a significant documentary discrepancy (e.g., un-mutated Patta or boundary dispute) and later denies having authorized the waiver. | **CRITICAL** | Discrepancy resolutions require mandatory written justification, user ID, client IP, and timestamp. Audit logs are append-only. Reports embed the exact user ID and timestamp of the approver. |

---

### 2.4 Information Disclosure (Privacy & PII Protection)

| Threat Scenario | Risk Level | Architectural Mitigation |
| :--- | :---: | :--- |
| **Aadhaar / PAN Leakage**: Raw Indian national identity numbers (Aadhaar 12-digit UID, PAN 10-character alphanumeric) extracted from deeds exposed via API responses. | **CRITICAL** | Strict PII Redaction Policy: PII numbers are masked at the extraction stage (`id_proof_masked`). The system stores only `XXXX-XXXX-1234` or `XXXXX1234X`. Raw identity numbers are never returned in public or standard API payloads. |
| **Commercial Consideration Exposure**: Sensitive sale consideration amounts leaked to unauthorized viewers. | **MEDIUM** | Role-based field filtering: Consideration amounts are suppressed in general viewer views where restricted by organizational policy. |

---

### 2.5 Denial of Service (Availability & Algorithmic Complexity)

| Threat Scenario | Risk Level | Architectural Mitigation |
| :--- | :---: | :--- |
| **Graph Traversal Infinite Loops (Cyclic Lineages)**: Buy-back deeds or reconveyance deeds create cycles in the transaction graph, causing unbounded recursive CTE execution and database CPU exhaustion. | **HIGH** | 1. NetworkX graph engine runs cycle detection before executing deep traversals.<br>2. SQL recursive queries enforce strict `depth < 50` termination conditions and maintain a `visited_nodes` array to abort cyclic paths. |
| **Unbounded Title Search Range**: Requesting a 500-year search window to induce database timeouts. | **LOW** | Input validation on `search_period_years`: Min: 1 year, Max: 100 years, Default: 30 years. |

---

### 2.6 Elevation of Privilege & IDOR

| Threat Scenario | Risk Level | Architectural Mitigation |
| :--- | :---: | :--- |
| **Insecure Direct Object Reference (IDOR) on Title Reports**: A user with `VIEWER` role on Property A accesses the confidential Title Examination Report of Property B by guessing the UUID. | **HIGH** | All endpoints enforce tenancy/organization scoping and role-based permission checks before returning report or property details. |
| **Frontend Persona Switcher Exploitation**: An attacker modifies client-side JavaScript or local storage to claim `SUPERVISOR` role. | **CRITICAL** | All RBAC checks are strictly enforced in the FastAPI backend (`current_active_user`, `require_role(UserRole.SUPERVISOR)`). Frontend UI role states are purely cosmetic. |

---

## 3. AI/ML Inference & Legal Risk Vectors

Module 2 relies on rule-based heuristics, pattern extractors, and NLP entity extractors. Automated inference introduces specific legal risks:

```mermaid
flowchart LR
    subgraph Inferences["Automated AI Inferences"]
        Inf1["Entity Resolution (Matching Names)"]
        Inf2["Recital Prior Title Parsing"]
        Inf3["Automated Relationship Synthesis"]
    end

    subgraph Risks["Legal Failure Modes"]
        Risk1["Homonym Confusion (Common Names)"]
        Risk2["Spurious Root Identification"]
        Risk3["Conflating Encumbrance with Transfer"]
    end

    subgraph Safeguards["System Safeguards"]
        Safe1["Father's Name & SRO Verification"]
        Safe2["OCR Evidence Snippet Verification"]
        Safe3["Decoupled Transactions & Human Review"]
    end

    Inf1 --> Risk1 --> Safe1
    Inf2 --> Risk2 --> Safe2
    Inf3 --> Risk3 --> Safe3
```

1. **Homonym Confusion (Party Identity Misattribution)**:
   - *Risk*: Matching a vendor named "Ramasamy" in 1995 to an unrelated owner named "Ramasamy" in 1970 within the same village.
   - *Safeguard*: Multi-attribute entity matching. Name alone is insufficient; father's/husband's name, age, survey number, and relative share must corroborate before a relationship is proposed. Candidate relationships with $< 0.85$ confidence are marked `PROPOSED` and require human adjudication.

2. **Conflating Encumbrances with Title Transfers**:
   - *Risk*: Mistaking a simple mortgage deed for an ownership transfer, corrupting the chain of title.
   - *Safeguard*: Substantive legal classification under Section 58 TPA. Mortgages are routed strictly to the Encumbrance Engine and cannot create an ownership transfer relationship without a court foreclosure decree.

3. **Prohibition of Conclusive Declarations ("Clear Title" Prohibition)**:
   - *Risk*: Declaring a property completely free of defects when un-digitized manual SRO records or pending litigation exist.
   - *Safeguard*: System architecture **forbids** outputting "CLEAR_TITLE" or "FATAL_DEFECT". Findings are classified into **Evidence-Based Analytical Classifications**:
     - `NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS`
     - `POTENTIAL_ISSUES_REQUIRING_REVIEW`
     - `SIGNIFICANT_DOCUMENTARY_DISCREPANCIES`
     - `INSUFFICIENT_EVIDENCE`
     - `UNRESOLVED_CONFLICTS`
   - Every report programmatically communicates **Examined Records Coverage** (document counts, search period, missing periods) and embeds mandatory **Statutory Legal Disclaimers**.

---

## 4. Cryptographic Integrity & Audit Logging

1. **Hash Verification**: All Module 1 scans linked to legal instruments retain their SHA-256 hashes (`document_files.sha256_hash`). Any file corruption or substitution invalidates the instrument link.
2. **Audit Trail**: Any change to property identifiers, instrument links, relationships, encumbrances, or discrepancies records:
   - `user_id` (UUID)
   - `action` (`CREATE`, `UPDATE`, `RESOLVE`, `APPROVE`)
   - `timestamp` (UTC ISO 8601)
   - `previous_state` & `new_state` (JSONB)
   - `client_ip` & `user_agent`.
3. **Database Constraints**: `ON DELETE RESTRICT` on Module 1 foreign keys prevents evidentiary destruction.

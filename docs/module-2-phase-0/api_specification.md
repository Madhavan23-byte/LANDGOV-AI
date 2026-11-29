# LandGov AI — Module 2 Phase 0: REST API Specification

**Module Title**: Title Verification, Encumbrance Analysis and Ownership Lineage Reconciliation  
**Document Reference**: `LANDGOV/M2/P0/API-001`  
**Status**: Authoritative API Specification (Post-Review Corrected)  
**Version**: 1.1.0  
**Date**: November 2026  

---

## 1. Overview & Protocol Standards

The Module 2 API extends the LandGov AI REST service under `/api/v1/`. It provides endpoints for property parcel normalization, legal instrument ingestion, recorded transaction synthesis, lineage relationship adjudication (proposed vs. accepted), encumbrance correlation, multi-record reconciliation, and evidence-based title examination reporting.

### 1.1 Technical Conventions
- **Base URL Prefix**: `/api/v1`
- **Protocol**: HTTPS (Production) / HTTP (Local Development)
- **Data Format**: `application/json` (UTF-8 encoding)
- **Authentication**: Bearer Token (JWT via `Authorization: Bearer <access_token>`)
- **Error Format**: RFC 7807 problem details / standard FastAPI error format:
  ```json
  {
    "detail": "Description of error",
    "error_code": "ERR_SPECIFIC_CODE",
    "timestamp": "2026-11-30T00:30:00Z"
  }
  ```

---

## 2. Role-Based Access Control (RBAC) Matrix

| Endpoint Group | `VIEWER` | `REVIEWER` | `OFFICER` | `SUPERVISOR` | `ADMIN` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Properties** (Read) | Yes | Yes | Yes | Yes | Yes |
| **Properties** (Create / Alias) | No | No | Yes | Yes | Yes |
| **Legal Instruments** (Read) | Yes | Yes | Yes | Yes | Yes |
| **Legal Instruments** (Link / Ingest) | No | Yes | Yes | Yes | Yes |
| **Lineage Relationships** (View) | Yes | Yes | Yes | Yes | Yes |
| **Lineage Relationships** (Propose / Adjudicate) | No | Yes | Yes | Yes | Yes |
| **Encumbrance** (View) | Yes | Yes | Yes | Yes | Yes |
| **Encumbrance** (Link / Correlate) | No | Yes | Yes | Yes | Yes |
| **Reconciliation** (View) | Yes | Yes | Yes | Yes | Yes |
| **Reconciliation** (Resolve / Waive) | No | No | Yes | Yes | Yes |
| **Title Reports** (View / Export) | Yes | Yes | Yes | Yes | Yes |
| **Title Reports** (Generate) | No | No | Yes | Yes | Yes |
| **Title Reports** (Approve / Sign) | No | No | No | Yes | Yes |

---

## 3. Detailed Endpoint Specifications

### 3.1 Property Management (`/api/v1/properties`)

#### 3.1.1 Register / Normalize Property Parcel
- **Route**: `POST /api/v1/properties/`
- **Permissions**: `OFFICER`, `SUPERVISOR`, `ADMIN`
- **Request Body**:
  ```json
  {
    "state_code": "IN-TN",
    "district_name": "Tiruvallur",
    "taluk_name": "Poonamallee",
    "village_code": "629123",
    "village_name": "Perumalpattu",
    "survey_number": "142",
    "subdivision_number": "1A",
    "total_extent_sq_meters": 4046.86,
    "current_land_use": "AGRICULTURAL"
  }
  ```
- **Response**: `201 Created`
  ```json
  {
    "id": "7f8c2b5d-9a3e-4f1b-8c2d-3e4f5a6b7c8d",
    "normalized_parcel_id": "IN-TN:TIRUVALLUR:POONAMALLEE:629123:142:1A",
    "state_code": "IN-TN",
    "district_name": "Tiruvallur",
    "taluk_name": "Poonamallee",
    "village_name": "Perumalpattu",
    "survey_number": "142",
    "subdivision_number": "1A",
    "total_extent_sq_meters": 4046.86,
    "created_at": "2026-11-30T00:30:00Z"
  }
  ```

#### 3.1.2 List Properties
- **Route**: `GET /api/v1/properties/`
- **Query Parameters**: `district`, `village`, `survey_no`, `limit` (default: 20), `offset` (default: 0).
- **Response**: `200 OK` (Paginated list of properties).

#### 3.1.3 Add Property Resurvey / Alias Identifier
- **Route**: `POST /api/v1/properties/{property_id}/aliases`
- **Permissions**: `OFFICER`, `SUPERVISOR`, `ADMIN`
- **Request Body**:
  ```json
  {
    "identifier_type": "OLD_SURVEY_NO",
    "identifier_value": "120",
    "effective_to_year": 1985,
    "source_document_id": "3a1c2d3e-4b5f-6a7b-8c9d-0e1f2a3b4c5d",
    "notes": "Renumbered to 142 during 1985 UDR Resurvey"
  }
  ```
- **Response**: `201 Created`

---

### 3.2 Legal Instrument Ingestion (`/api/v1/instruments`)

#### 3.2.1 Link Verified Module 1 Document as Legal Instrument
- **Route**: `POST /api/v1/instruments/link`
- **Permissions**: `REVIEWER`, `OFFICER`, `SUPERVISOR`, `ADMIN`
- **Description**: Consumes verified extractions from Module 1 (`documents.id`) and creates structured `legal_instruments`, `instrument_parties`, `property_schedules`, and candidate `recorded_transactions`.
- **Request Body**:
  ```json
  {
    "property_id": "7f8c2b5d-9a3e-4f1b-8c2d-3e4f5a6b7c8d",
    "document_id": "3a1c2d3e-4b5f-6a7b-8c9d-0e1f2a3b4c5d",
    "instrument_type": "SALE_DEED",
    "registration_status": "REGISTERED",
    "document_number": "1234/1995",
    "sro_name": "Poonamallee",
    "execution_date": "1995-04-12",
    "registration_date": "1995-04-15",
    "consideration_amount": 150000.00,
    "parties": [
      {
        "party_role": "VENDOR",
        "party_order": 1,
        "full_name": "Ramasamy Gounder",
        "relative_name": "Muthusamy Gounder",
        "relation_type": "S/O",
        "is_minor": false,
        "share_fraction": 1.0
      },
      {
        "party_role": "VENDEE",
        "party_order": 2,
        "full_name": "Kandasamy",
        "relative_name": "Ramasamy Gounder",
        "relation_type": "S/O",
        "is_minor": false,
        "share_fraction": 1.0
      }
    ],
    "schedule": {
      "extent_stated": 1.0,
      "unit_of_measure": "ACRES_CENTS",
      "extent_sq_meters": 4046.86,
      "north_boundary": "Survey No 141 Road",
      "south_boundary": "Land of Palanisamy",
      "east_boundary": "Cart track",
      "west_boundary": "Channel"
    }
  }
  ```
- **Response**: `201 Created`

---

### 3.3 Lineage Relationships Engine (`/api/v1/lineage`)

#### 3.3.1 Synthesize Candidate Lineage Relationships
- **Route**: `POST /api/v1/lineage/{property_id}/synthesize`
- **Permissions**: `REVIEWER`, `OFFICER`, `SUPERVISOR`, `ADMIN`
- **Query Parameters**:
  - `search_window_years` (integer, default: 30)
- **Response**: `200 OK`
  ```json
  {
    "property_id": "7f8c2b5d-9a3e-4f1b-8c2d-3e4f5a6b7c8d",
    "search_window_years": 30,
    "relationships_synthesized": 3,
    "status": "COMPLETED",
    "branches": ["MAIN"],
    "cycles_detected": false,
    "undocumented_gaps": []
  }
  ```

#### 3.3.2 Get Lineage Graph (Proposed & Reviewed)
- **Route**: `GET /api/v1/lineage/{property_id}`
- **Permissions**: `VIEWER` and above
- **Query Parameters**:
  - `branch_id` (string, optional, default: "ALL")
  - `include_rejected` (boolean, default: false)
- **Response**: `200 OK`
  ```json
  {
    "property_id": "7f8c2b5d-9a3e-4f1b-8c2d-3e4f5a6b7c8d",
    "search_window_years": 30,
    "parties": [
      {
        "id": "11111111-1111-1111-1111-111111111111",
        "full_name": "Ramasamy Gounder",
        "party_role": "VENDOR"
      },
      {
        "id": "22222222-2222-2222-2222-222222222222",
        "full_name": "Kandasamy",
        "party_role": "VENDEE"
      }
    ],
    "relationships": [
      {
        "id": "33333333-3333-3333-3333-333333333333",
        "source_party_id": "11111111-1111-1111-1111-111111111111",
        "target_party_id": "22222222-2222-2222-2222-222222222222",
        "relationship_type": "TITLE_TRANSFER",
        "hypothesis_status": "ACCEPTED",
        "interpretation_branch_id": "MAIN",
        "confidence_score": 1.0,
        "is_gap_bridge": false,
        "reviewed_by_user_id": "55555555-5555-5555-5555-555555555555",
        "reviewed_at": "2026-11-30T00:30:00Z"
      }
    ],
    "presumptive_current_owners": [
      {
        "party_name": "Kandasamy",
        "share": 1.0,
        "basis_transaction": "Sale Deed Doc No. 1234/1995"
      }
    ]
  }
  ```

#### 3.3.3 Adjudicate Lineage Relationship
- **Route**: `POST /api/v1/lineage/{property_id}/adjudicate-relationship`
- **Permissions**: `REVIEWER`, `OFFICER`, `SUPERVISOR`, `ADMIN`
- **Request Body**:
  ```json
  {
    "relationship_id": "33333333-3333-3333-3333-333333333333",
    "decision": "ACCEPTED",
    "interpretation_branch_id": "MAIN",
    "reviewer_notes": "Recitals in Doc No 1234/1995 confirm transmission of title from Ramasamy Gounder."
  }
  ```
- **Response**: `200 OK`

---

### 3.4 Encumbrance Matching (`/api/v1/encumbrances`)

#### 3.4.1 Ingest Encumbrance Certificate
- **Route**: `POST /api/v1/encumbrances/link-ec`
- **Permissions**: `REVIEWER`, `OFFICER`, `SUPERVISOR`, `ADMIN`
- **Request Body**:
  ```json
  {
    "property_id": "7f8c2b5d-9a3e-4f1b-8c2d-3e4f5a6b7c8d",
    "ec_source_document_id": "5a1c2d3e-4b5f-6a7b-8c9d-0e1f2a3b4c5d",
    "ec_type": "FORM_15",
    "search_period_start": "1994-01-01",
    "search_period_end": "2024-12-31",
    "entries": [
      {
        "entry_date": "2010-06-20",
        "charge_nature": "MORTGAGE_SIMPLE",
        "claimant_name": "State Bank of India",
        "encumbered_amount": 500000.00,
        "originating_doc_ref": "Doc No 890/2010"
      }
    ]
  }
  ```
- **Response**: `201 Created`

#### 3.4.2 Correlate Active Charge with Discharge Transaction
- **Route**: `POST /api/v1/encumbrances/{charge_id}/correlate-discharge`
- **Permissions**: `REVIEWER`, `OFFICER`, `SUPERVISOR`, `ADMIN`
- **Request Body**:
  ```json
  {
    "discharge_transaction_id": "88888888-8888-8888-8888-888888888888",
    "discharge_date": "2015-08-14",
    "notes": "Verified registered Receipt of Discharge Doc No 1120/2015"
  }
  ```
- **Response**: `200 OK` (Updates `charge_status` to `DISCHARGED`)

---

### 3.5 Multi-Record Reconciliation (`/api/v1/reconciliation`)

#### 3.5.1 Execute Multi-Record Cross-Verification
- **Route**: `POST /api/v1/reconciliation/{property_id}/cross-verify`
- **Permissions**: `OFFICER`, `SUPERVISOR`, `ADMIN`
- **Response**: `200 OK`
  ```json
  {
    "property_id": "7f8c2b5d-9a3e-4f1b-8c2d-3e4f5a6b7c8d",
    "total_discrepancies": 1,
    "discrepancies": [
      {
        "id": "77777777-7777-7777-7777-777777777777",
        "reconciliation_type": "DEED_VS_REVENUE_PATTA",
        "discrepancy_category": "OWNER_MISMATCH",
        "severity": "HIGH",
        "status": "UNRESOLVED",
        "registered_value": "Kandasamy",
        "revenue_value": "Ramasamy Gounder",
        "legal_implication": "Sale Deed registered in 1995 but Patta stands in name of prior owner. Mutation pending in revenue records."
      }
    ]
  }
  ```

#### 3.5.2 Resolve / Waive Discrepancy
- **Route**: `POST /api/v1/reconciliation/{discrepancy_id}/resolve`
- **Permissions**: `OFFICER`, `SUPERVISOR`, `ADMIN`
- **Request Body**:
  ```json
  {
    "status": "EXPLAINED",
    "explanation": "Revenue mutation application pending vide Ref No. MUT/2026/891."
  }
  ```
- **Response**: `200 OK`

---

### 3.6 Title Examination Reports (`/api/v1/title-reports`)

#### 3.6.1 Generate Title Examination Report
- **Route**: `POST /api/v1/title-reports/generate`
- **Permissions**: `OFFICER`, `SUPERVISOR`, `ADMIN`
- **Request Body**:
  ```json
  {
    "property_id": "7f8c2b5d-9a3e-4f1b-8c2d-3e4f5a6b7c8d",
    "search_period_years": 30
  }
  ```
- **Response**: `201 Created`
  ```json
  {
    "id": "99999999-9999-9999-9999-999999999999",
    "report_reference_no": "TSR-2026-11-00142",
    "property_id": "7f8c2b5d-9a3e-4f1b-8c2d-3e4f5a6b7c8d",
    "search_period_years": 30,
    "search_start_date": "1994-01-01",
    "search_end_date": "2024-12-31",
    "analytical_classification": "POTENTIAL_ISSUES_REQUIRING_REVIEW",
    "title_integrity_index": 78,
    "examined_records_coverage": {
      "total_documents_examined": 4,
      "date_range": "1995-04-15 to 2024-12-31",
      "examined_record_types": ["SALE_DEED", "MORTGAGE_DEED", "RECONVEYANCE_DEED", "ENCUMBRANCE_CERTIFICATE_FORM_15", "PATTA_CHITTA"],
      "unexamined_gaps": []
    },
    "examination_limitations": "Title examination is strictly limited to the 4 digitized records provided. Prior root documents prior to 1995 were not examined. Physical possession and oral family partitions have not been investigated.",
    "current_presumptive_owners": [
      {
        "name": "Kandasamy",
        "share": 1.0,
        "root_deed": "Sale Deed Doc No. 1234/1995"
      }
    ],
    "red_flags": [
      {
        "severity": "HIGH",
        "code": "UNMUTATED_PATTA",
        "description": "Patta stands in the name of prior owner Ramasamy Gounder."
      }
    ],
    "statutory_disclaimers": "This Title Examination Report is generated based strictly upon digitized records examined. Under Section 17 of the Registration Act, 1908 and Supreme Court precedent (Suraj Lamp & Industries, 2012; Sawarni v. Inder Kaur, 1996), this report does not constitute a judicial certificate of ownership or title guarantee...",
    "created_at": "2026-11-30T00:30:00Z"
  }
  ```

#### 3.6.2 Approve Title Report
- **Route**: `POST /api/v1/title-reports/{report_id}/approve`
- **Permissions**: `SUPERVISOR`, `ADMIN`
- **Request Body**:
  ```json
  {
    "notes": "Reviewed lineage graph, SRO EC records, and pending mutation status. Approved title examination report."
  }
  ```
- **Response**: `200 OK`

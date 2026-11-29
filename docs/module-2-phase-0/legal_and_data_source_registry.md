# LandGov AI — Module 2 Phase 0: Legal Framework & Data Source Registry

**Module Title**: Title Verification, Encumbrance Analysis and Ownership Lineage Reconciliation  
**Document Reference**: `LANDGOV/M2/P0/LEGAL-001`  
**Status**: Authoritative Legal Registry (Post-Review Corrected)  
**Version**: 1.1.0  
**Date**: November 2026  

---

## 1. Executive Summary & Foundational Legal Premise

In the Indian legal ecosystem, property title is governed by a **presumptive title registration system** rather than a Torrens title registration system. The state registers instruments of transfer (deeds) under the *Registration Act, 1908*, but does not certify, guarantee, or indemnify the underlying legal validity of the title conveyed.

Consequently:
1. Title is established through an evidentiary evaluation of a chain of registered conveyances, valid devolution, uninterrupted possession, absence of prior subsisting encumbrances or adverse claims, and consistency across public registries.
2. Revenue records (Patta, Chitta, Khatauni, Jamabandi, 7/12 extracts) are maintained primarily for fiscal purposes (liability to pay land revenue) and do **not** confer, establish, or extinguish legal ownership.
3. Automated software systems must **never** issue legally conclusive or judicial declarations such as *"100% Clear Title"*, *"Fatal Title Defect"*, or *"Government Title Guarantee"*. All analytical outputs must be categorized using **Evidence-Based Analytical Classifications** that explicitly communicate examined-document coverage, scope, and statutory limitations.

---

## 2. Central Statutory Framework & Verification Analysis

### 2.1 The Registration Act, 1908

#### Section 17: Documents Compulsorily Registrable & Statutory Exceptions
- **Section 17(1) — Mandatory Registration**:
  - Instruments of gift of immovable property (Section 17(1)(a)).
  - Other non-testamentary instruments which purport or operate to create, declare, assign, limit, or extinguish any right, title, or interest of the value of Rs. 100 and upwards to or in immovable property (Section 17(1)(b)).
  - Non-testamentary instruments acknowledging the receipt or payment of any consideration on account of the creation, declaration, assignment, limitation, or extinguishment of any such right, title, or interest (Section 17(1)(c)).
  - Leases of immovable property from year to year, or for any term exceeding one year, or reserving a yearly rent (Section 17(1)(d)).
  - Contracts to transfer for consideration any immovable property for the purpose of Section 53A of the Transfer of Property Act, 1882 (Section 17(1A), inserted by Act 48 of 2001).
- **Section 17(2) — Statutory Exceptions**:
  - Section 17(1)(b) and 17(1)(c) do **not** apply to:
    - Any composition deed (Section 17(2)(i)).
    - Any instrument relating to shares in a joint-stock company (Section 17(2)(ii)).
    - Any debenture issued by such company (Section 17(2)(iii)).
    - Any grant of immovable property by the Government (Section 17(2)(vii)).
    - Any decree or order of a court (except a decree or order expressed to be made on a compromise and comprising immovable property other than that which is the subject-matter of the suit or proceeding) (Section 17(2)(vi)).
    - Any order made under the Charitable Endowments Act, 1890 (Section 17(2)(ixa)).
    - Any certificate of sale granted to the purchaser of any property sold by public auction by a civil or revenue officer (Section 17(2)(xii)).

#### Section 49: Effect of Non-Registration & The Collateral Purpose Proviso
- **General Rule**:
  - No document required by Section 17 or by any provision of the Transfer of Property Act, 1882 to be registered shall:
    - (a) Affect any immovable property comprised therein, or
    - (b) Confer any power to adopt, or
    - (c) Be received as evidence of any transaction affecting such property or conferring such power, unless it has been registered.
- **The Critical Proviso to Section 49**:
  - *Statutory Exception*: An unregistered document affecting immovable property and required by the Registration Act or the Transfer of Property Act to be registered may be received as evidence:
    1. Of a contract in a suit for specific performance under Chapter II of the Specific Relief Act, 1877 / 1963; or
    2. As evidence of any collateral transaction not required to be effected by registered instrument.
- **System Analytical Implication**:
  - The system must distinguish between **registration requirements** and the **legal effects of unregistered instruments**. An unregistered instrument does not legally transfer title, but it is not non-existent; it may evidence collateral transactions, possession nature, or personal contracts. The system flags unregistered instruments as `POTENTIAL_ISSUES_REQUIRING_REVIEW` or `UNRESOLVED_CONFLICTS` rather than declaring them void *ab initio* for all purposes.

---

### 2.2 The Transfer of Property Act, 1882 (TPA)

| Section | Statutory Doctrine | Analytical Meaning in Title Examination |
| :--- | :--- | :--- |
| **Section 5** | **Transfer of Property Defined**: Act by which a living person conveys property to one or more living persons. | Distinguishes *inter vivos* transactions from testamentary succession (Wills) or statutory devolution. |
| **Section 52** | **Doctrine of *Lis Pendens***: Property cannot be transferred or dealt with during the pendency of any contentious suit/proceeding in court so as to affect the rights of any party under any decree or order. | Identifies transfers executed during recorded, pending civil litigation; flagged as requiring judicial clarification. |
| **Section 54** | **Sale Defined**: Transfer of ownership in exchange for a price paid or promised. For tangible immovable property $\ge$ Rs. 100, transfer can be made **only by registered instrument**. | Requisite fields: Vendor, Vendee, Stated Consideration, SRO Registration. |
| **Section 58** | **Mortgages Defined**: Transfer of an interest in specific immovable property for securing payment of money advanced. | Mortgages are **encumbrances**, NOT ownership transfers. They must be tracked until correlated with a registered release or discharge. |
| **Section 105** | **Lease Defined**: Transfer of a right to enjoy property for a certain time or in perpetuity. | Leases create leasehold interests and possessory encumbrances, not outright title alienations. |
| **Section 122** | **Gift Defined**: Transfer of property made voluntarily and without consideration. | Must be effected by registered instrument attested by at least two witnesses (Section 123 TPA). |

---

### 2.3 The Limitation Act, 1963: Adverse Possession & Search Periods

#### Article 65: Title-Based Possession Suits (12-Year Period)
- **Statutory Provision**: Article 65 of the Schedule to the Limitation Act, 1963 provides a limitation period of **12 years** for a suit for possession of immovable property or any interest therein based on title.
- **Accrual of Cause of Action**: The 12-year clock begins to run **when the possession of the defendant becomes adverse to the plaintiff**.
- **Article 64 Comparison**: Article 64 governs suits for possession based on previous possession and not on title (dispossession within 12 years).
- **Government Land Limitation**: Under Article 112, the limitation period for any suit by or on behalf of the Central Government or any State Government is **30 years**.
- **Redemption of Mortgages**: Under Article 61(a), a suit by a mortgagor to redeem or recover possession of mortgaged immovable property has a limitation period of **30 years**.

#### Clarification on Title Search Windows (No Universal Statutory Requirement)
- **There is NO universal statutory requirement commanding a 13-year, 30-year, or 44-year title search.**
- **The "13-Year" Operational Practice**: In commercial banking and conveyancing practice, advocates frequently adopt a "13-year" search window. This is simply an operational buffer (12 years under Article 65 plus 1 year administrative margin) to confirm that no adverse possession claim has matured, **not** a statutory title-search requirement.
- **The "30-Year" Institutional Practice**: The 30-year search window standard originates from English conveyancing custom (matching historical limitation periods) and is mandated by **institutional lending policies** (e.g., State Bank of India Legal Audit Manual, National Housing Bank guidelines), rather than an express statutory mandate.
- **The "44-Year" Devolution Search**: Extended searches (30 to 44+ years) are customary for tracing ancestral root of title across two generations under the Hindu Succession Act, 1956, not statutory mandates.

---

### 2.4 Ancient Document Presumption: IEA Section 90 vs. BSA Section 92

#### Historical Provision: Section 90 of the Indian Evidence Act, 1872
- Section 90 of the Indian Evidence Act, 1872 provided that where any document purporting or proved to be **thirty years old** is produced from any custody which the court in the particular case considers proper, the court may presume that the signature and every other part of such document, which purports to be in the handwriting of any particular person, is in that person's handwriting, and, in the case of a document executed or attested, that it was duly executed and attested by the persons by whom it purports to be executed and attested.

#### Current Provision: Section 92 of the Bharatiya Sakshya Adhiniyam, 2023 (BSA)
- Under the **Bharatiya Sakshya Adhiniyam, 2023** (effective July 1, 2024), **Section 92** is the corresponding current provision establishing the rebuttable presumption for documents thirty years old produced from proper custody.
- *(Note: Section 79 of BSA governs presumptions as to certified copies, not ancient documents).*

#### Evidentiary Presumption vs. Title Investigation Mandate
- **Critical Distinction**: Section 90 of IEA (and Section 92 of BSA) is a **rebuttable evidentiary rule of convenience in judicial proceedings**. It permits a court to dispense with formal proof of execution for 30-year-old documents produced from proper custody.
- **It is NOT a statutory mandate commanding title investigations to span thirty years.** Conflating this judicial presumption of proof with a statutory conveyancing search mandate is legally incorrect.

#### Transitional Provisions
- Under Section 170 of the Bharatiya Sakshya Adhiniyam, 2023 (Repeal and Savings), any legal proceeding, investigation, or trial commenced prior to July 1, 2024 continues to be governed by the Indian Evidence Act, 1872. Proceedings and evidentiary assessments initiated on or after July 1, 2024 are governed by BSA 2023.

---

### 2.5 Authoritative Supreme Court Precedents

```mermaid
flowchart TD
    subgraph Precedents["Landmark Supreme Court Decisions"]
        SC_Suraj["Suraj Lamp & Industries (2012) 1 SCC 656"]
        SC_Sawarni["Sawarni v. Inder Kaur (1996) 6 SCC 223"]
        SC_Bhimabai["Bhimabai Mahadeo Kambekar (2019) 3 SCC 191"]
        SC_Kuppuswami["Kuppuswami Chettiar (1967) 1 SCR 275"]
    end

    subgraph LegalRules["Authoritative Legal Rules Applied by System"]
        R1["GPA/SA/Will transfers DO NOT convey legal title.<br/>Conveyance requires registered deed."]
        R2["Revenue mutations (Patta/Khatauni) are fiscal records,<br/>NOT documents of title."]
        R3["Mutation neither creates nor extinguishes title.<br/>Mismatch is an un-mutated fiscal record."]
        R4["Release/Partition among co-owners requires<br/>examination of preexisting title share."]
    end

    SC_Suraj --> R1
    SC_Sawarni --> R2
    SC_Bhimabai --> R3
    SC_Kuppuswami --> R4
```

1. **Suraj Lamp & Industries Pvt. Ltd. v. State of Haryana (2012) 1 SCC 656**:
   - *Authoritative Finding*: An agreement to sell (SA), General Power of Attorney (GPA), or living Will does not convey title and does not amount to a transfer of immovable property. Immovable property can be legally transferred or conveyed only by a registered deed of conveyance.
   - *System Application*: Transactions evidenced solely by GPA, Agreement of Sale, or unregistered affidavits cannot be represented as ownership transfers; they are classified as `POTENTIAL_ISSUES_REQUIRING_REVIEW`.

2. **Sawarni v. Inder Kaur (1996) 6 SCC 223**:
   - *Authoritative Finding*: Mutation of a property in the revenue record does not create or extinguish title nor has it any presumptive value on title. It only enables the person in whose favour mutation is entered to pay the land revenue.
   - *System Application*: The multi-record reconciler recognizes that a Patta or Khatauni standing in a different name does not invalidate a registered deed, but represents a discrepancy in public fiscal records.

3. **Bhimabai Mahadeo Kambekar v. Arthur Import & Export Co. (2019) 3 SCC 191**:
   - *Authoritative Finding*: Mutation entries in revenue records do not confer title or ownership rights. They are maintained solely for fiscal collection purposes.

4. **Kuppuswami Chettiar v. A.S.P.A. Arumugam Chettiar (1967) 1 SCR 275**:
   - *Authoritative Finding*: A release deed can validly convey title only if the releasee already possesses a pre-existing interest or share in the property (e.g. as a co-sharer or coparcener). A release executed in favour of a stranger is ineffective to convey title.

---

## 3. Evidence-Based Analytical Classifications

All conclusive or judgmental labels (such as `CLEAR_TITLE` or `FATAL_DEFECT`) are strictly eliminated. LandGov AI adopts the following **five evidence-based analytical classifications**:

```mermaid
flowchart TD
    Class1["NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS<br/>All examined registered deeds chain unbroken; EC matches discharges; revenue records aligned."]
    Class2["POTENTIAL_ISSUES_REQUIRING_REVIEW<br/>Gaps in search period, minor extent variance (<5%), un-mutated revenue record, or ambiguous recitals."]
    Class3["SIGNIFICANT_DOCUMENTARY_DISCREPANCIES<br/>Active unsatisfied mortgages on EC, substantial area mismatch (>5%), conflicting boundary descriptions."]
    Class4["INSUFFICIENT_EVIDENCE<br/>Missing parent deeds, incomplete search period, unreadable scans, or unverified extracted fields."]
    Class5["UNRESOLVED_CONFLICTS<br/>Multiple competing registered deeds for same parcel, pending lis pendens, or rival succession claims."]
```

1. **`NO_MATERIAL_ISSUES_DETECTED_IN_EXAMINED_RECORDS`**:
   - Applies when the examined documentary records show an unbroken chain of registered conveyances, no active unreleased financial encumbrances in the examined EC window, and consistent revenue alignment, within the specific boundaries of the records searched.
2. **`POTENTIAL_ISSUES_REQUIRING_REVIEW`**:
   - Applies when non-fatal discrepancies exist, such as an un-mutated revenue record (Patta in vendor's ancestor's name), minor area variances between deed and survey ($\le 5\%$), or customary gaps between execution and registration.
3. **`SIGNIFICANT_DOCUMENTARY_DISCREPANCIES`**:
   - Applies when serious documentary discrepancies appear in the record: an active bank mortgage without recorded discharge, substantial area variance ($> 5\%$), or conflicting boundary descriptions across successive deeds.
4. **`INSUFFICIENT_EVIDENCE`**:
   - Applies when primary root documents are missing from the bundle, historical EC coverage does not span the requested period, or key pages are unreadable.
5. **`UNRESOLVED_CONFLICTS`**:
   - Applies when the records present irreconcilable competing claims: two registered sale deeds executed by the same vendor to different purchasers, an active court attachment, or an unadjudicated partition dispute.

---

## 4. State Registration & Revenue Data Source Registry

| State | Registration Authority & System | Revenue & Land Record System | Cadastral / Spatial System | Core Instruments & Certificates |
| :--- | :--- | :--- | :--- | :--- |
| **Tamil Nadu** | **TNREGINET** (Inspector General of Registration) | **AnyTamilNaduLandRecords** / e-Services | **Collabland / FMB** | Form 15 (Encumbrance Statement), Form 16 (Nil EC), Patta/Chitta, Town Survey Land Register (TSLR), Field Measurement Book (FMB). |
| **Uttar Pradesh** | **IGRSUP** (Stamp & Registration Dept) | **Bhulekh UP** | **Bhu-Naksha UP** | Khasra, Khatauni RoR, Bhu-Naksha Cadastral Map, Index-II Registered Deeds. |
| **Karnataka** | **Kaveri 2.0** (Department of Stamps & Registration) | **Bhoomi** | **Mojini v3** | Record of Rights, Tenancy and Crops (RTC / Pahani), Mutation Register Extract, Tippan, Akarband, Form 15/16 EC. |
| **Andhra Pradesh** | **IGRS AP** | **Meebhoomi** | **Bhudaar / FMB** | Adangal, 1-B Namuna (RoR), e-EC, Grama Sachivalayam Mutation Extract. |
| **Maharashtra** | **IGR Maharashtra** (iSARITA) | **Mahabhulekh** | **Bhumakasha** | 7/12 Extract (Saat-Baara), Form 8A (Holding details), Ferfar (Mutation register entry), Index-II search. |

---

## 5. Mandatory Statutory Limitations & Non-Certification Notice

Every Title Examination Report and automated summary must incorporate the following statutory notice:

> **IMPORTANT STATUTORY NOTICE AND LIMITATIONS OF EXAMINATION**:  
> 1. *This Title Examination Report is an analytical summary generated by LandGov AI based strictly on the specific documentary records digitized, ingested, and examined as of the timestamp of generation.*  
> 2. *Under the Registration Act, 1908 and established Supreme Court jurisprudence (Suraj Lamp & Industries, 2012; Sawarni v. Inder Kaur, 1996; Bhimabai Mahadeo Kambekar, 2019), India maintains a presumptive deed-registration system rather than a guaranteed Torrens title system. Registration does not confer an indefeasible or state-guaranteed title.*  
> 3. *This report does NOT constitute a judicial certificate of title, a guarantee of ownership, or title insurance. It does not warrant against undisclosed unregistered equitable mortgages by deposit of title deeds, oral family partitions, unnotified statutory land acquisitions, rights of coparceners or minors under personal law, or pending un-indexed litigation in civil courts.*  
> 4. *This analytical document must be reviewed by an enrolled advocate or qualified legal practitioner in conjunction with physical inspection of original title deeds and site verification prior to entering into any commercial, legal, or financial transaction.*

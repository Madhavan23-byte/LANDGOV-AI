# Module 1: Reproducible Demonstration Guide
## End-to-End System Walkthrough & Execution Transcript

This guide provides instructions and expected outputs for executing the automated, reproducible demonstration of **LandGov AI Module 1** via `scripts/run_module_1_demo.py`.

---

## 1. Safety, Privacy & Governance Disclosures

1. **Synthetic Statutory Data Only**: The demonstration operates exclusively on synthetic land records modeled on public-domain statutory templates (Tamil Nadu Patta Pass Book Act, 1983). **Zero private land records or personal information are involved.**
2. **Credential Safety**: Passwords and JWT secrets are generated dynamically in memory; no default credentials are leaked or logged.
3. **Engine Disclosure**: When native C++ Tesseract binaries or Indic language packs are absent from the host OS PATH, the demonstration operates against the hermetic `SimulatedOCREngine` baseline.
4. **Legal Admissibility Advisory**: Outputs are administrative decision-support aids only; primary legal evidentiary primacy resides in the unaltered master original.

---

## 2. How to Execute the Demonstration

Ensure PostgreSQL is running and virtual environment is active:

```bash
# From the repository root
python scripts/run_module_1_demo.py
```

Execution takes approximately **10 to 15 seconds** and evaluates all 10 stages sequentially.

---

## 3. The 10 Lifecycle Stages Demonstrated

```mermaid
flowchart TD
    S1["1. Multi-Role Authentication (Admin, Officer, Reviewer, Auditor)"]
    S2["2. Negative RBAC Checks (Deny Reviewer/Auditor Ingestion)"]
    S3["3. Master Document Ingestion & SHA-256 Preservation"]
    S4["4. 300 DPI Decomposition & Image Quality Assessment (IQA)"]
    S5["5. OpenCV Image Enhancement (CLAHE, Denoise, Deskew)"]
    S6["6. Multi-Script OCR Engine Transcription"]
    S7["7. Rule-Based Structured Field Extraction"]
    S8["8. Human Review: Inline Patch & Revenue Officer Sign-Off"]
    S9["9. Multi-Lingual Verified Search (Verified Only & Tamil Text)"]
    S10["10. Cryptographic Bit-Preservation & Section 65B Audit"]

    S1 --> S2 --> S3 --> S4 --> S5 --> S6 --> S7 --> S8 --> S9 --> S10
```

---

## 4. Empirical Demonstration Output Transcript

The following unedited terminal transcript illustrates a complete, successful demonstration run:

```
==============================================================================
  LandGov AI — Module 1 End-to-End System Demonstration
==============================================================================
  ℹ [DISCLOSURE] This demonstration operates strictly on synthetic public-domain statutory land records.
  ℹ [DISCLOSURE] Host environment lacks physical Tesseract 5.x C++ binaries; hermetic SimulatedOCREngine active.
  ℹ [DISCLOSURE] Legal disclaimer: Non-binding administrative decision support; primary legal artifact is bit-preserved master.

[Step 1] Authentication & Institutional Role-Based Access Control
  ✓ Authenticated role ADMIN as System Administrator (demo_admin_2c48ab)
  ✓ Authenticated role REVENUE_OFFICER as Tahsildar (Revenue Officer) (demo_officer_2c48ab)
  ✓ Authenticated role REVIEWER as Document Reviewer (demo_reviewer_2c48ab)
  ✓ Authenticated role AUDITOR as Statutory Auditor (demo_auditor_2c48ab)

[Step 2] Verifying Institutional RBAC Boundaries (Negative Checks)
  ✓ Denied REVIEWER document ingestion: HTTP 403 (PERMISSION_DENIED)
  ✓ Denied AUDITOR document ingestion: HTTP 403 (PERMISSION_DENIED)

[Step 3] Authorized Document Ingestion & Master Bit-Preservation
  ✓ Document Ingested: ID=8339f45c-bdbb-4d3e-8bef-805d0fbbe992
  • Document Type: PATTA_CHITTA
  • Status: UPLOADED
  • Cryptographic Digest (SHA-256): 79b4b1282060059a3bdda9917c8ccc6be248b76acd89ace235e0e52190e53ddd
  • Uploader Bound Actor: User ab4f9403-ee8a-446a-ad82-be9ea81b363b
  ✓ Verified: REVIEWER blocked from downloading raw master original (HTTP 403)

[Step 4] High-Fidelity 300 DPI Decomposition & Image Quality Assessment
  ✓ Decomposition status: COMPLETED
  ✓ Generated 2 raster pages at 300 DPI
  • Page 1: 2480x3509px @ 300 DPI | Blur: 442.0 | Skew: 0.00° | Quality Flag: ACCEPTABLE
  • Page 2: 2480x3509px @ 300 DPI | Blur: 435.5 | Skew: 0.00° | Quality Flag: ACCEPTABLE

[Step 5] OpenCV Preprocessing & Adaptive Contrast Enhancement
  ✓ Enhanced Page 1 via OpenCV Pipeline
  • Operations Applied: grayscale_conversion, denoise(bilateral), illumination_flattening, clahe(clip=2.0)
  • CLAHE Contrast Enhancement: 25.3 → 24.6
  • Deskew Correction Angle: 0.00°
  • Algorithm Recommendation: KEEP_ORIGINAL

[Step 6] Multi-Script OCR Engine Execution
  ✓ OCR Execution Completed: 2 pages transcribed
  • Configured Language: eng
  • Average Confidence: 89.5%

[Step 7] Rule-Based Structured Information Extraction
  ✓ Extracted statutory land fields across document
  • Field [DISTRICT]: 'Chengalpattu' (Confidence: 89.5%) [Verified: False]
  • Field [STATE]: 'GOVERNMENT OF TAMIL NADU' (Confidence: 94.1%) [Verified: False]
  • Field [TALUK]: 'Tambaram' (Confidence: 89.0%) [Verified: False]
  • Field [VILLAGE]: 'Sholinganallur' (Confidence: 89.2%) [Verified: False]
  • Field [BOUNDARY_NORTH]: 'Public Road' (Confidence: 85.4%) [Verified: False]
  • Field [REGISTRATION_DATE]: '15/08/2023' (Confidence: 92.0%) [Verified: False]

[Step 8] Statutory Human Verification Workflow
  • Reviewer Inspection Target: Field 'SURVEY_NUMBER' = '142'
  ✓ Reviewer submitted inline correction:
  • Original Machine Extraction: 142
  • Human Verified Value: 142/2B
  • Altered By Human: True
  ✓ Revenue Officer completed statutory sign-off:
  • Document Status: VERIFIED
  • Review Decision: ACCEPTED
  • Statutory Sign-Off Actor: User ab4f9403-ee8a-446a-ad82-be9ea81b363b
  • Total Verified Fields: 32

[Step 9] Multi-Lingual Verified Document Search
  ✓ Verified-Only Search for '142/2B' returned 2 hits:
  • Hit [tamil_nadu_patta_passbook_142.pdf]: Matched: '142/2B' | Tier: HUMAN_VERIFIED | Verified: True
  • Hit [tamil_nadu_patta_passbook_142.pdf]: Matched: '142/2B' | Tier: HUMAN_VERIFIED | Verified: True
  ✓ Full-Text Search for 'Chengalpattu' returned 2 hits.

[Step 10] Legal Admissibility: Cryptographic SHA-256 Bit Preservation
  ✓ Cryptographic Bit-Preservation Audit Confirmed:
  • Master Stored Digest: 79b4b1282060059a3bdda9917c8ccc6be248b76acd89ace235e0e52190e53ddd
  • Live Computed Digest: 79b4b1282060059a3bdda9917c8ccc6be248b76acd89ace235e0e52190e53ddd
  • File Bit-Level Intact: True
  • Legal Admissibility: Section 65B Indian Evidence Act / Section 63 Bharatiya Sakshya Adhiniyam COMPLIANT

==============================================================================
  Module 1 Demonstration Completed Successfully
==============================================================================
All 10 lifecycle stages validated with 100% compliance.
```

---

## 5. Verification Checklist for Evaluators

When observing or evaluating this demonstration:
1. Verify that `REVIEWER` and `AUDITOR` attempts to upload a document return HTTP 403 `PERMISSION_DENIED`.
2. Verify that `REVIEWER` attempts to download the bit-preserved original master file return HTTP 403 `PERMISSION_DENIED`.
3. Note that the SHA-256 digest computed at ingestion exactly matches the digest recomputed at Step 10.
4. Verify that the inline field correction (`142` -> `142/2B`) is persisted with `is_altered_by_human: true`.
5. Verify that verified-only search (`is_verified_only: true`) returns the human-verified survey number tagged with `Tier: HUMAN_VERIFIED`.

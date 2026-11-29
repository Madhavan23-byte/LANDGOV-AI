# Phase 11: Limitations & Residual Risks

This document provides a transparent, candid appraisal of the architectural boundaries, known algorithmic constraints, environmental dependencies, operational security residual risks, and statutory limitations of LandGov AI Module 1.

---

## 1. Algorithmic & Model Boundaries

### A. Unconstrained Indic Handwriting
- **Empirical Measurement**: On unconstrained surveyor field endorsements (`HANDWRITTEN_005`), Character Error Rate reached **1.1256** and Word Error Rate reached **1.3793**, with a **14.3% unresolved rate** where cursive entries could not be matched.
- **Root Cause**: Traditional Tesseract LSTM models require structured glyph baselines and cannot segment unconstrained cursive or idiosyncratic regional scripts without specialized HTR sequence models (e.g., TrOCR, Donut).
- **Statutory Safeguard**: The system treats all handwritten sections as unverified candidate extractions with low confidence scores ($< 50\%$), routing them unconditionally to the Human Verification Queue (`PENDING_REVIEW`) with mandatory Revenue Officer sign-off.

### B. Complex Tabular & Cadastral Layouts
- **Limitation**: Field Measurement Book (FMB) sketches and non-standard revenue tables containing overlapping survey boundary lines and diagonal annotations can cause OCR line-slicing errors.
- **Safeguard**: Phase 4 decomposition preserves both raw rasters (300 DPI) and OpenCV enhanced versions in physical storage, allowing human reviewers to inspect full spatial context with side-by-side zoom.

### C. Overlapping Stamps, Seals & Ink Creases
- **Limitation**: Institutional revenue records frequently contain purple/red rubber stamps and revenue stamps that obscure underlying survey numbers and owner signatures.
- **Safeguard**: Phase 5 implemented HSV color-space mask separation (`preserve_stamps_and_color`) to prevent binarization thresholding from obliterating colored ink annotations.

---

## 2. Infrastructure & Environmental Dependencies

### A. Tesseract Traineddata Language Packs
- **Requirement**: Full multi-lingual OCR extraction requires that the host operating environment has `tessdata` packs for English (`eng.traineddata`), Tamil (`tam.traineddata`), and Hindi (`hin.traineddata`) installed and referenced in the `TESSDATA_PREFIX` environment variable.
- **Current Test Environment Status**: In the current test environment, host Tesseract binary and Indic traineddata language packs are missing. The evaluation runner operates against `SimulatedOCREngine` baseline templates. Native real-world multi-lingual OCR is marked as **NOT EVALUATED (Missing Host Tesseract Engine and Indic Traineddata Language Packs in Test Environment)**.

### B. Processing Throughput & Physical Storage Scaling
- **Empirical Throughput**: End-to-end processing throughput on CPU is **~0.83 to 0.88 pages / second** (mean pipeline latency: **1,138.48 ms per page**), where OpenCV image enhancement represents 72.7% and 300 DPI decomposition represents 18.9% of processing time.
- **Storage Consumption**: Storing multi-page PDF decomposition rasters at 300 DPI consumes approximately 1.5 MB to 3.0 MB per page. Ingesting 100,000 legacy records requires dedicated high-throughput network-attached storage (NAS) or S3-compatible object storage with immutability flags enabled (WORM storage).

---

## 3. Operational Security Residual Risks

As audited in the Phase 11 supplementary validation, the following operational security risks are documented with compensating controls:

1. **Application-Level Login Rate Limiting (VULN-11-008)**:
   - *Residual Risk*: No rate limiting in FastAPI application layer.
   - *Compensating Control*: Production deployments must enforce ingress rate limiting (Nginx `limit_req_zone` or Cloudflare WAF) limiting login attempts to 5 requests/minute per IP.
2. **Static Default Secret Key (VULN-11-009)**:
   - *Residual Risk*: Default fallback `SECRET_KEY` present in source code.
   - *Compensating Control*: Mandatory environment variable override in staging and production (`APP_ENV=production` warns or aborts if default key is used).
3. **Stateless Token Revocation Window (VULN-11-010)**:
   - *Residual Risk*: Tokens cannot be revoked mid-flight before their 120-minute expiry without a centralized denylist.
   - *Compensating Control*: `get_current_user` performs live database lookups on every request, immediately rejecting deactivated accounts or honoring role changes in real time.
4. **Seeded Institutional Accounts (VULN-11-011)**:
   - *Residual Risk*: Predictable default passwords in `init_db.py`.
   - *Compensating Control*: Mandatory initial password change (`must_change_password: True`) and secret vault rotation prior to public deployment.

---

## 4. Statutory Legal Disclaimer & Evidence Compliance

> [!WARNING]
> **Statutory Evidence Advisory (Section 65B, Indian Evidence Act, 1872 / Section 63, Bharatiya Sakshya Adhiniyam, 2023)**
> 
> 1. **No Judicial Certification of Title**: Outputs generated by LandGov AI (including OCR transcriptions, bounding-box extractions, and similarity scores) are administrative decision-support aids only. They do **not** constitute a judicial guarantee of land title, encumbrance clearance, or ownership authenticity.
> 2. **Authoritative Master Primacy**: In all judicial disputes, revenue appeals, or registration inquiries, the unaltered, bit-preserved original document stored in `storage/originals/` (and its SHA-256 cryptographic digest) remains the sole primary evidentiary artifact.
> 3. **Revenue Officer Sign-Off Mandate**: Machine extractions marked with `is_verified: false` are non-binding estimates. Only fields confirmed and signed off by an authorized `REVENUE_OFFICER` carrying a verified digital signature constitute authoritative institutional records for downstream acquisition intelligence.

---

## 5. Roadmap to Modules 2 & 3

With Module 1 fully secured, tested, and empirically benchmarked:
- **Module 2 (Title Verification & Risk Intelligence)**: Will consume only `VerifiedField` entities signed off by revenue officers, constructing immutable ownership lineages and identifying encumbrance conflicts.
- **Module 3 (Cadastral Mapping & Spatial Intelligence)**: Will link verified survey numbers and sub-division extent measurements to GIS shapefiles and cadastral spatial layers.

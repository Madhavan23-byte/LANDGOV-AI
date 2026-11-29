# Module 1: Operator & User Manual
## Step-by-Step Institutional Workflow Guide

This user manual guides revenue officials, reviewers, and system auditors through the core operational workflows of **LandGov AI Module 1**.

---

## 1. Authentication & Mandatory First-Time Password Rotation

### Step 1: Institutional Sign-In
1. Navigate to the LandGov AI web portal at `http://localhost:5173`.
2. Enter your institutional username (e.g. `revenue_officer`, `reviewer`, `auditor`, or `admin`) and temporary credentials.
3. Click **Sign In**.

### Step 2: Forced Password Rotation (New Accounts)
- If your account was provisioned with temporary credentials, the system requires immediate password rotation before accessing any records.
- Enter your temporary password, then enter a new strong password (at least 8 characters, combining uppercase, lowercase, numbers, and symbols).
- Click **Update Password**. Once updated, your session is fully authenticated and unlocked.

---

## 2. Document Upload & Master Ingestion

> **Authorized Roles**: `ADMIN`, `REVENUE_OFFICER`

1. On the main navigation bar, click **Upload Document**.
2. Select or drag-and-drop the statutory document file:
   - Supported formats: PDF (`.pdf`), TIFF (`.tif`, `.tiff`), PNG (`.png`), JPEG (`.jpg`).
   - Maximum upload size: **50 MB**.
3. Select the **Document Type**:
   - `PATTA_CHITTA` (Tamil Nadu Patta Passbook / Chitta Extract)
   - `KHATAUNI` (UP / North India Record of Rights)
   - `SALE_DEED` (Registered Conveyance Deed)
   - `GAZETTE_NOTIFICATION` (Section 11 / 19 RFCTLARR Acquisition Notification)
   - `FIELD_MEASUREMENT_BOOK` (Cadastral Survey Sketch & FMB Map)
4. Click **Ingest Document**.
5. The portal computes an SHA-256 cryptographic digest in real time, commits the bit-preserved master to `storage/originals/`, and displays the confirmation card with document UUID.

---

## 3. High-Fidelity 300 DPI Decomposition & Image Quality Assessment

1. From the Document Details view, click **Run Decomposition**.
2. PyMuPDF renders every page of the container file as an uncompressed 300 DPI raster.
3. The Image Quality Assessment (IQA) engine automatically evaluates:
   - **Sharpness / Blur**: Evaluated via Laplacian variance.
   - **Orientation / Skew**: Evaluated via Hough transform line analysis.
   - **Contrast & Brightness**: Intensity standard deviation and luminance histogram.
4. Each page is assigned an empirical quality classification:
   - `EXCELLENT` / `ACCEPTABLE`: Ready for direct OCR.
   - `DEGRADED` / `POOR`: Routed for mandatory OpenCV image enhancement.

---

## 4. Side-by-Side Image Enhancement Comparison

1. Select any page and click **Enhance Page**.
2. Choose an enhancement profile:
   - `STANDARD`: Balanced edge-preserving bilateral denoising and CLAHE.
   - `FADED`: Aggressive CLAHE contrast expansion with illumination flattening.
   - `SKEWED`: Automatic Hough deskewing and horizontal alignment.
   - `STAMP_PRESERVING`: HSV color-mask separation preserving purple/red revenue seals.
3. Use the interactive slider in the Dual-Pane Viewer to compare the raw decomposed image against the OpenCV enhanced raster.
4. The system provides an algorithmic recommendation (`USE_ENHANCED` or `KEEP_ORIGINAL`).

---

## 5. Multi-Script OCR & Spatial Token Inspection

1. Click **Run Multi-Script OCR**.
2. The engine executes multi-lingual transcription across Latin, Tamil (`tam`), or Devanagari (`hin`) scripts.
3. In the OCR Results tab:
   - View the full plain text transcript.
   - Toggle **Highlight Bounding Boxes** to visually inspect words overlaid directly onto the page raster.
   - Hover over individual word boxes to inspect the character string and confidence score. Tokens with confidence `< 60%` are highlighted in amber.

---

## 6. Structured Field Extraction & Alternative Candidates

1. Click **Extract Structured Fields**.
2. The rule-based extraction engine extracts statutory land record entities:
   - **Survey Number** & **Subdivision Number**
   - **Patta Number** / **Khata Number**
   - **District**, **Taluk**, and **Village**
   - **Land Extent** (converted to metric Hectares / Ares)
   - **Pattadar / Owner Name** & Parentage
3. Click on any field to view its spatial bounding box on the page and inspect any **Alternative Candidates** detected by competing regex patterns.

---

## 7. Human Verification Queue & Revenue Officer Sign-Off

### Step A: Reviewer Field Verification
> **Authorized Roles**: `REVIEWER`, `REVENUE_OFFICER`, `ADMIN`
1. Navigate to **Review Queue** (`/reviews/queue`).
2. Select a pending document to open the Verification Console.
3. If an extracted field requires correction (e.g. OCR misread `142` instead of `142/2B`):
   - Click the pencil icon next to the field.
   - Enter the corrected statutory value.
   - Provide a brief justification (e.g. *"Reconciled against FMB boundary record"*).
   - Click **Save Field**. The field is updated, flagged with `is_altered_by_human: true`, and the previous value is permanently retained in the audit history.

### Step B: Formal Revenue Officer Sign-Off
> **Authorized Roles**: `REVENUE_OFFICER`, `ADMIN`
1. Once all critical fields are confirmed, the Revenue Officer selects the final decision:
   - `ACCEPTED`: All fields certified as authoritative.
   - `MODIFIED_AND_ACCEPTED`: Certified with reviewer-corrected values.
   - `REJECTED`: Rejected due to fraudulent, altered, or unreadable source evidence.
2. Enter official administrative remarks and click **Submit Statutory Sign-Off**.
3. The document status transitions to `VERIFIED`, locking the version and making the record available to downstream Module 2 title verification.

---

## 8. Multi-Lingual Verified Search & Evidence Admissibility Audit

### Search & Discovery:
1. Navigate to **Search** (`/search`).
2. Enter search criteria in English, Tamil Unicode (e.g. `"செங்கல்பட்டு"`), or Hindi Unicode.
3. Toggle the **"Verified Records Only"** checkbox:
   - When checked, only human-certified values from `verified_fields` are returned.
   - Every search hit displays its evidentiary tier: `HUMAN_VERIFIED`, `MACHINE_EXTRACTED`, or `RAW_OCR`.

### Cryptographic Evidence Integrity Audit:
1. Open any document and click **Verify Bit Integrity**.
2. The server re-computes the live SHA-256 digest of the physical file in `storage/originals/` and compares it to the digest recorded at ingestion.
3. Confirms **100% Bit-Level Preservation**, satisfying **Section 65B of the Indian Evidence Act** and **Section 63 of the Bharatiya Sakshya Adhiniyam**.

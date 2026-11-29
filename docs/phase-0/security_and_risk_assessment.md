# LandGov AI — Security and Risk Assessment
## Module 1: Legacy Land Document Digitization and Preservation
### Threat Modeling, Vulnerability Defenses, Risk Mitigation Matrix, and Data Protection

---

## 1. Security Architecture and Threat Model

Land records constitute sensitive legal, fiscal, and civil evidence. While historical land records may be public registers under revenue laws, modern digitized representations require stringent information security protections against tampering, unauthorized alteration, data corruption, and malicious exploitation.

### Core Security Objectives:
1. **Confidentiality & Access Control**: Enforcing least-privilege role boundaries (Least Privilege Principle).
2. **Integrity & Non-Repudiation**: Guaranteeing that once an original file is uploaded, its bytes cannot be mutated without immediate cryptographic detection.
3. **Availability & Resource Protection**: Defending the local server from denial-of-service (DoS) via malicious decompression bombs, oversized uploads, or OCR CPU starvation.
4. **Data Privacy (DPDP Act Compliance)**: Ensuring sensitive personal identifiers (PII) are not leaked or exposed through unauthenticated endpoints.

---

## 2. Comprehensive Security Risk Matrix

The following matrix documents identified security, operational, and data risks along with concrete technical mitigations:

| Risk ID | Risk Name & Description | Probability | Impact | Mitigation Strategy | Residual Risk |
|---|---|---|---|---|---|
| **RSK-001** | **Malicious File Uploads / Disguised Binaries**<br>Attacker uploads an executable or script disguised with a `.pdf` or `.png` extension to achieve Remote Code Execution (RCE). | Medium | Critical | - Do not trust client-supplied MIME headers or filename extensions.<br>- Validate file magic bytes using `python-magic` (`libmagic`).<br>- Reject files not matching `application/pdf`, `image/tiff`, `image/jpeg`, or `image/png`.<br>- Store files outside the web root on dedicated unexecutable partitions. | Low |
| **RSK-002** | **Malformed PDF / PDF Parser Exploit**<br>Attacker uploads a crafted PDF containing malicious JavaScript, embedded streams, or parser exploits targeting PyMuPDF/MuPDF. | Medium | High | - Strip JavaScript and embedded executable objects during parsing.<br>- Run PyMuPDF page rendering in isolated worker sub-processes with memory and CPU bounds.<br>- Enforce library version pinning and regular CVE patching. | Low |
| **RSK-003** | **Oversized Uploads / Decompression Bombs**<br>Uploading multi-gigabyte files or "zip-bombed" TIFFs designed to exhaust disk storage or RAM during rasterization. | High | High | - Enforce strict 50 MB payload limits at FastAPI/Uvicorn server level.<br>- Stream uploads in chunks; abort stream if byte counter exceeds limit.<br>- Enforce maximum pixel dimensions during decomposition ($W \times H \le 10,000 \times 10,000$ pixels). | Low |
| **RSK-004** | **Path Traversal / Arbitrary File Overwrite**<br>Malicious filename containing `../../` or Windows alternate data streams designed to overwrite system files or escape storage root. | High | Critical | - Discard original client filename for disk storage paths.<br>- Store files strictly named by sanitized internal UUIDv4: `/storage/originals/{document_id}.pdf`.<br>- Store original filename purely as a sanitized UTF-8 text attribute in PostgreSQL database. | Negligible |
| **RSK-005** | **Unauthorized Access to Sensitive Records**<br>Unauthenticated actors accessing private land records or administrative documents through insecure direct object references (IDOR). | Medium | High | - Strict JWT bearer token authentication on all `/api/v1/*` endpoints.<br>- Enforce RBAC middleware: verify user role before returning document metadata or file streams.<br>- Prohibit public directory listings or unauthenticated static asset serving. | Low |
| **RSK-006** | **Silent Mutation of Archival Evidence**<br>Accidental or malicious modification of original document scans during image preprocessing or OCR operations. | Medium | Critical | - Original files are placed in `/storage/originals/` and immediately set to read-only (`chmod 0400` / read-only attribute).<br>- SHA-256 hash computed upon initial upload and checked before serving.<br>- Preprocessing pipeline strictly outputs to a completely distinct `/storage/derived/` folder. | Negligible |
| **RSK-007** | **Exposure of Personally Identifiable Information (PII)**<br>Exposing citizen Aadhaar numbers, PAN, or phone numbers found on newer acquisition notices to unauthorized public viewers. | Medium | High | - Implement regex-based masking for standard Indian PII (Aadhaar: $\text{XXXX-XXXX-1234}$, PAN: $\text{XXXXX1234X}$).<br>- Redact PII in preview thumbnails and public API responses; restrict full view to authorized Revenue Officers. | Low |
| **RSK-008** | **Hallucinated or Flawed OCR Inaccuracies**<br>Low-confidence OCR text being mistaken for legally authoritative land records, leading to false boundaries or extents. | High | High | - Every extracted field retains its raw confidence score ($0 \dots 100$).<br>- No OCR field is marked `VERIFIED` automatically if confidence $< 80\%$.<br>- User interface displays low-confidence values in amber/red with mandatory human verification. | Low |
| **RSK-009** | **Erroneous Human Review / Fraudulent Alteration**<br>A reviewer intentionally or mistakenly inputs an incorrect owner name or alters land extent during verification. | Medium | Critical | - `verified_fields` records both the `verified_value` and the `previous_value` and links to the specific `review_record_id`.<br>- All manual changes require an explicit justification remark.<br>- Immutable audit log captures reviewer ID, IP address, exact diff, and timestamp. | Low |
| **RSK-010** | **Audit Log Tampering / Repudiation**<br>An administrator modifies or deletes audit log entries to conceal unauthorized record alterations. | Low | Critical | - PostgreSQL database trigger rejects `UPDATE` and `DELETE` commands on the `audit_logs` table (`BEFORE UPDATE OR DELETE DO INSTEAD NOTHING` or raise exception).<br>- Periodic cryptographic hash chaining of audit logs for demonstration integrity. | Low |
| **RSK-011** | **Database Failure / Data Loss**<br>Storage corruption or local disk failure destroying document metadata and verification records. | Medium | High | - Alembic migration scripts version-controlled in Git.<br>- Automated backup shell scripts utilizing `pg_dump` with compressed tar outputs.<br>- Document files and database backups synchronized to external backup media. | Low |
| **RSK-012** | **Denial of Service via OCR CPU Exhaustion**<br>Submitting numerous multi-page PDFs simultaneously, locking up all CPU cores and rendering the FastAPI backend unresponsive. | High | Medium | - Decouple upload from processing: uploads return `202 Accepted` immediately.<br>- Concurrency limiter on local CPU workers (max 2 parallel Tesseract processes on a quad-core machine).<br>- Graceful queue management via internal task queue. | Low |

---

## 3. Data Protection and Legal Compliance (DPDP Act, 2023)

In accordance with India's *Digital Personal Data Protection Act, 2023*:
1. **Notice & Lawful Purpose**: LandGov AI operates as an institutional research and administrative decision-support platform under public interest and legitimate revenue administration.
2. **Data Minimization**: The system extracts only fields relevant to land tenure, survey identification, and parcel boundaries. Extraneous personal information (e.g., telephone numbers, private bank details on compensation receipts) is ignored or redacted.
3. **Audit Trail Accountability**: In the event of a dispute or inquiry, the immutable audit log provides an unalterable forensic record of every officer who accessed, inspected, or modified a record.

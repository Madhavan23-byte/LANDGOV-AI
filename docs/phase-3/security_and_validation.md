# LandGov AI — Security & Input Validation Architecture
## Module 1 | Phase 3: Threat Mitigation & Input Hardening

---

## 1. Threat Mitigation Matrix (RSK-001 to RSK-006)

Phase 3 operationalizes the mitigations planned in Phase 0 (`docs/phase-0/security_and_risk_assessment.md`):

| Risk ID | Threat Description | Inherent Risk | Technical Mitigation Implemented | Residual Risk |
|---|---|---|---|---|
| **RSK-001** | **Malicious File Uploads / Disguised Binaries**<br>Attacker uploads an executable disguised with a `.pdf` extension to achieve Remote Code Execution. | Critical | Inspect file header magic bytes (`%PDF`, `\x89PNG`, `\xff\xd8\xff`, `II*` / `MM*`). Discard client-reported MIME types if signature does not align. | Negligible |
| **RSK-003** | **Oversized Uploads / Decompression Denial of Service**<br>Uploading multi-gigabyte files designed to exhaust storage or RAM. | High | Chunked streaming ingestion with hard 50 MB threshold. Abort stream and delete temp file immediately upon breach. | Low |
| **RSK-004** | **Path Traversal / Arbitrary File Overwrite**<br>Malicious filename containing `../../` or null bytes designed to overwrite system files. | Critical | Sanitization via `sanitize_filename()` stripping separators and null bytes. Physical files named strictly by UUIDv4 (`{document_id}.ext`). | Negligible |
| **RSK-005** | **Unauthorized Direct Object Access (IDOR)**<br>Unauthorized actors enumerating sequential document IDs. | High | All documents use random RFC 4122 UUIDv4 identifiers. Download endpoints enforce audit logging (`ORIGINAL_ACCESSED`). | Low |
| **RSK-006** | **Silent Mutation of Archival Evidence**<br>Modification of original document scans during processing. | Critical | Originals placed in `/storage/originals/` and set to read-only (`stat.S_IREAD`). Dedicated `verify-integrity` endpoint for tamper detection. | Negligible |

---

## 2. Magic Byte Signature Validation

The validation engine inspects the first 16 bytes of every file stream to determine genuine file types regardless of user-supplied MIME headers:

```python
MAGIC_SIGNATURES = (
    (b"%PDF-", "application/pdf", "PDF"),
    (b"%PDF", "application/pdf", "PDF"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "PNG"),
    (b"\xff\xd8\xff", "image/jpeg", "JPEG"),
    (b"II*\x00", "image/tiff", "TIFF"),   # Intel little-endian
    (b"MM\x00*", "image/tiff", "TIFF"),   # Motorola big-endian
)
```

### Validation Rules:
1. **Signature Match**: If header bytes do not match any entry, reject with `HTTP 415 Unsupported Media Type`.
2. **Cross-Validation**: If header indicates `PNG` but filename extension is `.pdf`, reject with `HTTP 400 Bad Request` (`File extension does not match detected file content`).
3. **Empty Check**: If stream contains 0 bytes, reject with `HTTP 400 Bad Request` (`Uploaded file is empty`).

---

## 3. Filename Sanitization Standard

The `sanitize_filename` routine ensures that legal land record titles (which often contain spaces, district names, or Tamil revenue tokens) are safely preserved while stripping path escape vectors:

- Strips `../` and `..\` directory traversal sequences.
- Replaces `:`, `*`, `?`, `"`, `<`, `>`, `|`, `/`, `\` with underscores.
- Strips ASCII control characters and null bytes (`\x00`).
- Truncates base name to 255 characters while preserving the valid extension.
- Fallbacks to `"unnamed_document"` if string evaluates to empty or dots.

---

## 4. Digital Personal Data Protection (DPDP) Compliance

In accordance with India's *Digital Personal Data Protection Act, 2023*:
1. **Storage Isolation**: Raw citizen land records are kept off public web roots, inaccessible without authorized API routing.
2. **Access Tracking**: Every read or download of an original record is tracked in `audit_logs` with actor UUID, IP address, and User-Agent.
3. **Internal Path Masking**: Physical server paths, local disk drives, and internal folder trees are never exposed to clients, mitigating infrastructure reconnaissance.

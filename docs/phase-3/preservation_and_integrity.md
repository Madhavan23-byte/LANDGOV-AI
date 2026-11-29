# LandGov AI — Document Preservation & Integrity Protocols
## Module 1 | Phase 3: Cryptographic Integrity & Evidence Preservation

---

## 1. Principles of Legal Evidence Preservation

Under Indian legal procedure (e.g., *Indian Evidence Act* / *Bharatiya Sakshya Adhiniyam, 2023*), electronic records must maintain demonstrable integrity and an unbroken chain of custody to serve as admissible legal evidence in revenue tribunals and acquisition proceedings.

LandGov AI enforces this statutory requirement through five integrated mechanisms:
1. **Immutable Ingestion**: Once written to `storage/originals/`, files are locked against write operations (`stat.S_IREAD`).
2. **On-the-Fly SHA-256 Hashing**: Hash computation occurs in kernel/memory buffers as bytes arrive over the socket, eliminating time-of-check to time-of-use (TOCTOU) discrepancies.
3. **Dual Record Mapping**: An `ORIGINAL_ARCHIVE` tier entry in `document_files` anchors the physical storage key to the master `Document` row.
4. **Permanent Audit Trail**: Ingestion and access events are recorded immutably in `audit_logs` with actor UUID, timestamp, client IP, and User-Agent.
5. **On-Demand Bit Verification**: Cryptographic validation recalculates the file hash on demand, detecting silent storage corruption, hardware bit-rot, or unauthorized tampering.

---

## 2. Duplicate Detection Architecture

To conserve institutional storage and prevent ambiguous duplicate records, every upload is checked against existing SHA-256 digests in $O(1)$ time:

- The `sha256_hash` column on `documents` is indexed with a `UNIQUE` B-tree index.
- If a client uploads a document whose SHA-256 matches an existing record:
  1. The temporary upload buffer is immediately unlinked.
  2. The server responds with `HTTP 409 Conflict`.
  3. The response payload returns the existing `document_id` and registered filename, directing the client to the canonical record.

```json
{
  "error": {
    "code": "DUPLICATE_DOCUMENT",
    "message": "A document with identical SHA-256 checksum already exists in the registry.",
    "details": {
      "sha256_hash": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
      "existing_document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
      "original_filename": "patta_survey_142.pdf"
    },
    "timestamp": "2026-11-29T12:00:00Z"
  }
}
```

---

## 3. Cryptographic Integrity Verification Endpoint

The system provides an endpoint (`GET /api/v1/documents/{document_id}/verify-integrity`) to verify that the physical disk artifact has not degraded or been tampered with:

### Operational Workflow:
1. The server loads the expected `sha256_hash` from the `documents` table.
2. The server resolves the physical file path from `document_files` (`file_category == 'ORIGINAL_ARCHIVE'`).
3. The server streams the physical file from disk in 64 KB chunks through `hashlib.sha256()`.
4. If computed hash equals stored hash:
   - Status: `VERIFIED_INTACT` (`is_intact: true`).
5. If computed hash differs (even by a single bit):
   - Status: `INTEGRITY_COMPROMISED` (`is_intact: false`).

### Verification Response Schema:
```json
{
  "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "is_intact": true,
  "stored_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "computed_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "file_size_bytes": 482910,
  "verification_status": "VERIFIED_INTACT",
  "verified_at": "2026-11-29T12:00:00Z"
}
```

---

## 4. Preservation Chain of Custody

| Event | Trigger | Table | Logged Metadata |
|---|---|---|---|
| `DOCUMENT_UPLOADED` | Ingestion complete | `audit_logs` | Actor, IP, user-agent, original filename, SHA-256, byte size, document type |
| `ORIGINAL_ACCESSED` | Streaming download | `audit_logs` | Actor, IP, user-agent, document ID, filename, SHA-256 |
| `INTEGRITY_VERIFIED` | Integrity check | System check | Comparison of disk hash vs database record |

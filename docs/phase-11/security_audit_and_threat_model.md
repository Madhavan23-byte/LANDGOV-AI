# Phase 11: Security Audit & Threat Model

This document outlines the security architecture, threat model, STRIDE analysis, and cryptographic authentication implementation for LandGov AI.

---

## 1. Threat Landscape & Institutional Assets

LandGov AI processes high-stakes statutory land records, ownership registers, revenue survey numbers, and acquisition notifications. The critical institutional assets protected include:

1. **Bit-Preserved Master Documents**: Unaltered originals stored under `storage/originals/` supporting Indian Evidence Act Section 65B legal admissibility.
2. **Authoritative Ownership & Extent Data**: Extracted survey numbers, sub-division coordinates, pattadar identities, and hectare measurements.
3. **Statutory Human Review Records**: Legally binding verification decisions and digital sign-offs executed by authorized Revenue Officers.
4. **Audit Log Trail**: Cryptographic event log tracking ingestion, access, field overrides, and statutory sign-offs.

---

## 2. STRIDE Threat Analysis

| Threat Category | Potential Attack Vector | System Vulnerability Before Phase 11 | Phase 11 Hardening & Safeguard |
| :--- | :--- | :--- | :--- |
| **Spoofing Identity** | Attacker injects arbitrary `X-User-Id` header or omits auth header. | Unauthenticated requests defaulted to `admin` user; `X-User-Id` was unauthenticated. | Cryptographic HS256 JWT validation required (`Authorization: Bearer <token>`); fallback eliminated in production; PBKDF2 password hashing. |
| **Tampering with Data** | Unprivileged reviewer signs off on entire document or overwrites verified field. | Field verification overwrote already altered human values during document auto-accept. | Pessimistic database row locks (`SELECT FOR UPDATE`), optimistic version checks (`expected_version`), and preserving human-altered flags. |
| **Repudiation** | Operator denies modifying land record value or downloading original master. | Upload uploader ID could be spoofed via `uploaded_by_user_id` form field. | Uploader identity is strictly bound to verified JWT subject `current_user.id`. Audit events record actor UUID, client IP, and user-agent. |
| **Information Disclosure** | Reviewer accesses raw bit-preserved original master file. | `GET /documents/{id}/original` had no role guard. | Restricted to `ADMIN`, `REVENUE_OFFICER`, `AUDITOR`. Denied to `REVIEWER` (HTTP 403). Internal disk paths redacted from responses. |
| **Denial of Service** | Attacker uploads decompression bomb or gigabyte-scale payload. | Large file uploads could exhaust server memory. | Strict streaming chunk validation (64 KB chunks) enforcing 50 MB hard ceiling on-the-fly (`FileSizeExceededError`). |
| **Elevation of Privilege** | Frontend user selects "ADMIN" in dropdown to bypass restrictions. | Frontend persona switcher set client-asserted header directly. | Frontend persona switcher cannot grant privileges; backend enforces cryptographic JWT signature and database role check on every protected endpoint. |

---

## 3. Cryptographic Authentication & Token Lifecycle

### Password Hashing (PBKDF2-HMAC-SHA256)
Passwords stored in `users.hashed_password` use NIST SP 800-132 compliant PBKDF2 with SHA-256:
- **Salt**: 16 cryptographically secure random bytes generated via `secrets.token_bytes(16)`.
- **Iteration Count**: 100,000 iterations.
- **Storage Format**: `pbkdf2_sha256$100000$<salt_hex>$<derived_key_hex>`
- **Constant-Time Verification**: Uses `hmac.compare_digest` to prevent timing attacks.

### Access Token Generation (HS256 JWT)
Upon valid authentication via `POST /api/v1/auth/login`:
1. Server generates an HS256 signed JSON Web Token containing:
   - `sub`: Subject user UUID string
   - `username`: Operator username
   - `role`: Institutional RBAC role (`ADMIN`, `REVENUE_OFFICER`, `REVIEWER`, `AUDITOR`)
   - `iat`: Issued at UNIX epoch timestamp
   - `exp`: Expiration UNIX epoch timestamp (default 120 minutes)
2. Signature is generated using HMAC-SHA256 over `${base64_header}.${base64_payload}` with `settings.SECRET_KEY`.
3. Verification is performed in `app.core.security.decode_access_token` using constant-time digest comparison.

---

## 4. Institutional Role-Based Access Control (RBAC) Matrix

| Endpoint / Operation | Allowed Roles | Forbidden Roles (HTTP 403) |
| :--- | :--- | :--- |
| `POST /api/v1/documents` (Ingestion) | `ADMIN`, `REVENUE_OFFICER` | `REVIEWER`, `AUDITOR` |
| `GET /api/v1/documents/{id}/original` (Master Download) | `ADMIN`, `REVENUE_OFFICER`, `AUDITOR` | `REVIEWER` |
| `GET /api/v1/reviews/queue` (Review Backlog) | `ADMIN`, `REVENUE_OFFICER`, `REVIEWER` | `AUDITOR` |
| `PATCH /api/v1/fields/{id}/verification` (Field Patch) | `ADMIN`, `REVENUE_OFFICER`, `REVIEWER` | `AUDITOR` |
| `POST /api/v1/documents/{id}/reviews` (Review Submission) | `ADMIN`, `REVENUE_OFFICER`, `REVIEWER` | `AUDITOR` |
| `POST /api/v1/documents/{id}/tags` (Tag Attachment) | `ADMIN`, `REVENUE_OFFICER`, `REVIEWER` | `AUDITOR` |
| `DELETE /api/v1/documents/{id}/tags/{name}` (Tag Removal) | `ADMIN`, `REVENUE_OFFICER`, `REVIEWER` | `AUDITOR` |

---

## 5. Storage Boundary & Path Traversal Guards

### Filename Sanitization (`sanitize_filename`)
1. Strips directory traversal tokens (`../`, `..\`) and null bytes (`\x00`).
2. Enforces basename isolation using `os.path.basename`.
3. Replaces reserved shell and filesystem control characters (`:`, `*`, `?`, `"`, `<`, `>`, `|`) with underscores.
4. Truncates length to 255 characters while preserving valid file extensions.

### Physical Storage Confinement (`resolve_file_path`)
All internal storage access is mediated by `StorageService.resolve_file_path(key)`. The method resolves the path to an absolute path and verifies that it is strictly relative to the storage root using `path.relative_to(self.root)`. If a path traversal escape is detected, `FileStorageError` is raised immediately.

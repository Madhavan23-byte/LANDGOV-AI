# Phase 11: Security Audit & Threat Model

This document outlines the security architecture, threat model, STRIDE analysis, cryptographic authentication implementation, and supplementary security control verifications for LandGov AI Module 1.

---

## 1. Threat Landscape & Institutional Assets

LandGov AI processes high-stakes statutory land records, ownership registers, revenue survey numbers, and acquisition notifications. The critical institutional assets protected include:

1. **Bit-Preserved Master Documents**: Unaltered originals stored under `storage/originals/` supporting Indian Evidence Act Section 65B and Bharatiya Sakshya Adhiniyam Section 63 legal admissibility.
2. **Authoritative Ownership & Extent Data**: Extracted survey numbers, sub-division coordinates, pattadar identities, and hectare measurements.
3. **Statutory Human Review Records**: Legally binding verification decisions and digital sign-offs executed by authorized Revenue Officers.
4. **Audit Log Trail**: Immutable cryptographic event log tracking ingestion, access, field overrides, and statutory sign-offs.

---

## 2. STRIDE Threat Analysis

| Threat Category | Potential Attack Vector | System Vulnerability Before Phase 11 | Phase 11 Hardening & Safeguard |
| :--- | :--- | :--- | :--- |
| **Spoofing Identity** | Attacker injects arbitrary `X-User-Id` header or omits auth header. | Unauthenticated requests defaulted to `admin` user; `X-User-Id` was unauthenticated. | Cryptographic HS256 JWT validation required (`Authorization: Bearer <token>`); fallback eliminated in production; PBKDF2 password hashing. |
| **Tampering with Data** | Unprivileged reviewer signs off on entire document or overwrites verified field. | Field verification overwrote already altered human values during document auto-accept. | Pessimistic database row locks (`SELECT FOR UPDATE`), optimistic version checks (`expected_version`), and preserving human-altered flags (`is_altered_by_human`). |
| **Repudiation** | Operator denies modifying land record value or downloading original master. | Upload uploader ID could be spoofed via `uploaded_by_user_id` form field. | Uploader identity is strictly bound to verified JWT subject `current_user.id`. Audit events record actor UUID, client IP, and user-agent. |
| **Information Disclosure** | Reviewer accesses raw bit-preserved original master file. | `GET /documents/{id}/original` had no role guard. | Restricted to `ADMIN`, `REVENUE_OFFICER`, `AUDITOR`. Denied to `REVIEWER` (HTTP 403). Internal disk paths redacted from responses. |
| **Denial of Service** | Attacker uploads decompression bomb or gigabyte-scale payload. | Large file uploads could exhaust server memory. | Strict streaming chunk validation (64 KB chunks) enforcing 50 MB hard ceiling on-the-fly (`FileSizeExceededError`). |
| **Elevation of Privilege** | Frontend user selects "ADMIN" in dropdown to bypass restrictions. | Frontend persona switcher set client-asserted header directly. | Frontend persona switcher cannot grant privileges; backend enforces cryptographic JWT signature and database role check on every protected endpoint. |

---

## 3. Cryptographic Authentication & Token Lifecycle

### A. Password Hashing (PBKDF2-HMAC-SHA256)
Passwords stored in `users.hashed_password` use NIST SP 800-132 compliant PBKDF2 with SHA-256:
- **Salt**: 16 cryptographically secure random bytes generated via `secrets.token_bytes(16)`.
- **Iteration Count**: 100,000 iterations (`PBKDF2_ITERATIONS = 100_000`).
- **Storage Format**: `pbkdf2_sha256$100000$<salt_hex>$<derived_key_hex>`
- **Constant-Time Verification**: Uses `hmac.compare_digest` to prevent timing attacks.

### B. Access Token Generation & Lifecycle (HS256 JWT)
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

## 4. Supplementary Security Controls Inspection

As part of the Phase 11 supplementary validation, an in-depth audit was performed on six core operational security mechanisms:

### 1. Login Rate Limiting (Credential Brute-Force Defense)
- **Current State**: The FastAPI application does not currently implement an in-memory or Redis-based rate limiter (such as `slowapi`) directly on `POST /api/v1/auth/login`.
- **Risk Assessment**: **Medium Residual Risk**. An attacker with network access to the API could perform automated dictionary attacks against known operator usernames.
- **Remediation & Production Mandate**:
  - In staging and production environments, rate limiting must be enforced at the reverse proxy / API gateway layer (e.g. Nginx `limit_req_zone $binary_remote_addr zone=login_limit:10m rate=5r/m;` or Cloudflare WAF rate-limiting rules).
  - For enterprise container deployments, application middleware using Redis token buckets will be introduced in Module 2.

### 2. JWT Secret Configuration & Key Management
- **Current State**: `Settings.SECRET_KEY` in `app/core/config.py` defaults to `"landgov_ai_secure_super_secret_key_change_in_production_2026_jwt_signing"`.
- **Risk Assessment**: **Medium Residual Risk** if deployed with default configuration.
- **Remediation & Hardening**:
  - `app/api/deps.py` enforces `ALLOW_INSECURE_TEST_FALLBACK = False` in production.
  - Production deployments must inject a high-entropy 256-bit secret via the `SECRET_KEY` environment variable or external secrets manager (AWS Secrets Manager, HashiCorp Vault).
  - `app.core.config` raises a warning if the default key is detected outside the `testing` environment.

### 3. Token Expiration & Refresh Protocol
- **Current State**: `ACCESS_TOKEN_EXPIRE_MINUTES` is configured to 120 minutes (2 hours). `decode_access_token` validates the `exp` claim against current UTC epoch and strictly rejects expired tokens (`AuthenticationRequiredError`).
- **Refresh Mechanism**: Active sessions can obtain a refreshed token via `POST /api/v1/auth/refresh` before expiration.
- **Verification**: Verified via `test_auth_expired_token_rejected` in `test_security_audit.py`.

### 4. Token Revocation & Stateless Session Handling
- **Current State**: Standard HS256 tokens are stateless. There is currently no active token revocation denylist (e.g. Redis bloom filter or blacklist) for immediate mid-session invalidation prior to the 120-minute expiry.
- **Mitigating Architecture**:
  - Unlike purely stateless JWT systems, `app.api.deps.get_current_user` **always queries the database (`UserRepository.get_by_id`) on every incoming request**.
  - If a user's account is deactivated (`is_active = False`) or deleted, the token is **immediately rendered invalid on the very next request**, regardless of remaining token lifespan.
- **Production Recommendation**: For zero-trust environments requiring instantaneous single-token revocation upon logout, a Redis-backed token denylist will be implemented.

### 5. Role Changes & Account Deactivation Efficacy
- **Current State**: Because `get_current_user` re-resolves the user from the live database on every request:
  - **Account Deactivation**: When `user.is_active` is toggled to `False`, the dependency immediately raises `AuthenticationRequiredError("User account not found or deactivated.")`.
  - **Role Downgrades**: When an administrator changes an operator's role (e.g., from `REVENUE_OFFICER` to `REVIEWER`), subsequent requests immediately evaluate against the updated role in `require_role`, terminating elevated privileges instantly.
- **Verification**: Verified via `test_auth_login_deactivated_user` in `test_security_audit.py`.

### 6. Seeded-Account Initial Credential Safety
- **Current State**: `app/database/init_db.py` provisions four institutional accounts (`admin`, `revenue_officer`, `reviewer`, `auditor`) with predictable development credentials (`Admin@LandGov2026!`, etc.).
- **Risk Assessment**: **High Risk if unmanaged in production**. Known default credentials present an immediate compromise vector if left active in publicly accessible deployments.
- **Mandatory Production Onboarding Protocol**:
  1. The database initialization script must run only once during bootstrap.
  2. In production deployments, initial credentials must be randomly generated and injected into secure administrator key vaults.
  3. System deployment SOP mandates an immediate initial password change (`must_change_password: True`) upon first operator login prior to system go-live.

---

## 5. Institutional Role-Based Access Control (RBAC) Matrix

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

## 6. Storage Boundary & Path Traversal Guards

### Filename Sanitization (`sanitize_filename`)
1. Strips directory traversal tokens (`../`, `..\`) and null bytes (`\x00`).
2. Enforces basename isolation using `os.path.basename`.
3. Replaces reserved shell and filesystem control characters (`:`, `*`, `?`, `"`, `<`, `>`, `|`) with underscores.
4. Truncates length to 255 characters while preserving valid file extensions.

### Physical Storage Confinement (`resolve_file_path`)
All internal storage access is mediated by `StorageService.resolve_file_path(key)`. The method resolves the path to an absolute path and verifies that it is strictly relative to the storage root using `path.relative_to(self.root)`. If a path traversal escape is detected, `FileStorageError` is raised immediately. Verified via `test_sanitize_filename_traversal_attempts` and `test_storage_boundary_escape_prevention`.

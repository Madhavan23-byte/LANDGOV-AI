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

## 4. Supplementary Security Controls Implementation & Verification

As part of the Phase 11 hardening and final remediation, an in-depth audit and implementation was performed across six core operational security mechanisms:

### 1. Login Rate Limiting (Credential Brute-Force Defense)
- **Implementation**: The application implements an in-memory, thread-safe rate limiter (`LoginRateLimiter` in `app/core/rate_limiter.py`) directly integrated into `POST /api/v1/auth/login`.
- **Dual-Key Enforcement**: Tracks failed attempts by both client IP address (`ip:<ip>`) and attempted username (`user:<username>`), preventing distributed attacks against single accounts as well as single-host dictionary sweeps across accounts.
- **Configurable Parameters**:
  - `LOGIN_RATE_LIMIT_MAX_ATTEMPTS = 5` (lockout on 5th failure)
  - `LOGIN_RATE_LIMIT_LOCKOUT_SECONDS = 300` (5-minute sliding lockout window)
- **Response Protocol**: Raises `RateLimitExceededError` (HTTP 429) returning standardized error response with `Retry-After: <seconds>` HTTP header.
- **Auto-Reset**: Successful authentication immediately clears failure counts for that IP and username.
- **Verification**: Verified via `test_security_audit.py::test_login_rate_limiting_lockout_and_reset`.

### 2. JWT Secret Configuration & Production Startup Guard
- **Implementation**: `Settings` in `app/core/config.py` enforces strict cryptographic secret validation via Pydantic `@model_validator(mode="after")` (`validate_production_security`).
- **Production Rules**:
  - In `production` and `staging` environments, the application **fails to start up** (`ValueError`) if `SECRET_KEY` is missing, shorter than 32 characters, or matches any documented development fallback string (e.g. `landgov_ai_secure_super_secret_key...`).
  - Staging and production unconditionally reject `ALLOW_INSECURE_TEST_FALLBACK = True`.
- **Development Safety**: Development and test modes require minimum 16-character keys.
- **Verification**: Verified via `test_config.py` (8 passing test cases covering production rejection, weak secret blocking, and insecure fallback prevention).

### 3. Token Expiration & Refresh Protocol
- **Implementation**: `ACCESS_TOKEN_EXPIRE_MINUTES` is configured to 120 minutes (2 hours). `decode_access_token` validates the `exp` claim against current UTC epoch and strictly rejects expired tokens (`AuthenticationRequiredError`).
- **Refresh Mechanism**: Active sessions can obtain a refreshed token via `POST /api/v1/auth/refresh` before expiration.
- **Verification**: Verified via `test_auth_expired_token_rejected` in `test_security_audit.py`.

### 4. Token Revocation Limitations & Live Database Authorization Guard
- **Stateless Token Limitations**: Standard HS256 tokens are mathematically self-contained. In a purely stateless JWT architecture, an individual token cannot be revoked independently of the user account without a centralized denylist (such as Redis or a DB revocation table).
- **Compensating Controls**:
  - Rather than trusting token claims unconditionally, `app.api.deps.get_current_user` **always queries the database (`UserRepository.get_by_id`) on every incoming request** and calls `_check_user_access`.
  - **Account Deactivation**: If an account is deactivated (`is_active = False`), all active tokens issued to that account are immediately rejected on the very next request with HTTP 403 `PermissionDeniedError`, instantly closing the vulnerability window.
  - **Forced Password Rotation Guard**: Accounts flagged with `must_change_password = True` are blocked from calling all business endpoints (HTTP 403 `PERMISSION_DENIED`), restricted exclusively to `/auth/change-password` and `/auth/me`.
  - **Short Token Lifetime**: Upper-bound risk for individual un-deactivated tokens is strictly capped at 120 minutes.
- **Verification**: Verified via `test_token_revocation_via_account_deactivation` in `test_security_audit.py`.

### 5. Immediate Role Changes & Privilege Downgrade Efficacy
- **Implementation**: `require_role` and `get_current_user` evaluate RBAC against the fresh database entity retrieved during the request lifecycle.
- **Role Downgrades**: When an administrator modifies an operator's role (e.g. downgrading from `REVENUE_OFFICER` to `REVIEWER`), privileges are terminated immediately on subsequent requests even if the operator's JWT claims reflect the prior role.
- **Verification**: Verified via `test_immediate_role_change_enforcement` in `test_security_audit.py`.

### 6. Seeded Institutional Accounts & Forced Password Rotation
- **Implementation**:
  - Removed all hardcoded or predictable default passwords from `init_db.py`, test runners, frontend defaults, and documentation.
  - Institutional accounts (`admin`, `revenue_officer`, `reviewer`, `auditor`) are provisioned with independent, cryptographically secure 20-character strings generated via `secrets.token_urlsafe(20)` (or environment overrides `INITIAL_<ROLE>_PASSWORD`).
  - Passwords are never logged in plaintext.
  - Added `must_change_password: Mapped[bool]` to `User` model and PostgreSQL schema via Alembic migration `8f2c3a1b4d5e`.
  - Initial accounts have `must_change_password = True` set at bootstrap.
  - Attempting to access normal endpoints with an initial account returns HTTP 403 `PERMISSION_DENIED` with `"Password change required before accessing this resource."`.
  - Calling `POST /api/v1/auth/change-password` with valid current credentials updates `hashed_password` to PBKDF2 hash of new password, clears `must_change_password = False`, and unlocks normal system operations.
- **Verification**: Verified via `test_seeded_accounts_independent_passwords_and_forced_rotation` and `test_forced_password_change_lifecycle` in `test_security_audit.py`.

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

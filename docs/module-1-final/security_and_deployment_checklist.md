# Module 1: Security Configuration & Production Deployment Checklist

This document provides a hardening guide and pre-deployment verification checklist for deploying **LandGov AI Module 1** in government institutional or enterprise production environments.

---

## 1. Security Architecture & Threat Mitigations Summary

| Threat / Vulnerability Vector | Severity | Hardened Implementation / Compensating Control | Verified Test Case |
| :--- | :---: | :--- | :--- |
| **Unauthenticated Ingestion / Elevation** | **CRITICAL** | Strict HS256 JWT cryptographic signature verification; development fallback eliminated in production. | `test_auth_forged_token_rejected` |
| **Identity Spoofing via Headers** | **HIGH** | Header-based identity removed; actor bound to cryptographically verified JWT subject (`sub`). | `test_auth_me_with_valid_bearer_token` |
| **Ingestion RBAC Bypass** | **HIGH** | Upload restricted strictly to `ADMIN` and `REVENUE_OFFICER`; denied to `REVIEWER` / `AUDITOR` (HTTP 403). | `test_rbac_document_upload_permissions` |
| **Master Original File Extraction** | **HIGH** | Master download denied to `REVIEWER` (HTTP 403); internal filesystem paths redacted from all JSON responses. | `test_rbac_master_download_denies_reviewer` |
| **Predictable Default Passwords** | **HIGH** | All hardcoded credentials removed; independent `token_urlsafe(20)` credentials generated; `must_change_password: True` enforced. | `test_seeded_accounts_independent_passwords_and_forced_rotation` |
| **Weak / Default Secret Key** | **MEDIUM** | Pydantic startup validator halts server startup if `SECRET_KEY` is default, missing, or < 32 characters in production. | `test_production_rejects_default_or_weak_secret_key` |
| **Credential Brute-Force Attacks** | **MEDIUM** | In-memory dual-key `LoginRateLimiter` (IP + username); 5 failures within 300s triggers HTTP 429 lockout. | `test_login_rate_limiting_lockout_and_reset` |
| **Stateless Token Window** | **LOW** | Every request validates live DB user record (`_check_user_access`); account deactivation immediately rejects tokens. | `test_token_revocation_via_account_deactivation` |
| **Directory Traversal Attacks** | **HIGH** | Strict sanitization of filenames (`sanitize_filename`) and storage boundary containment check (`resolve_file_path`). | `test_sanitize_filename_traversal_attempts` |

---

## 2. Production Environment Variable Standards

In staging and production (`APP_ENV=production`), the following environment variables **MUST** be supplied:

```bash
# Set application environment to production
APP_ENV=production
DEBUG=false

# Generate a high-entropy 256-bit cryptographic key (run in bash/powershell)
# python -c "import secrets; print(secrets.token_urlsafe(40))"
SECRET_KEY="<insert-at-least-32-characters-cryptographically-secure-key>"

# Strictly disable test fallback bypasses
ALLOW_INSECURE_TEST_FALLBACK=false

# Configure token lifespan
ACCESS_TOKEN_EXPIRE_MINUTES=120

# Configure dual-key login rate limits
LOGIN_RATE_LIMIT_MAX_ATTEMPTS=5
LOGIN_RATE_LIMIT_LOCKOUT_SECONDS=300

# High-availability PostgreSQL connection string (with SSL mode)
DATABASE_URL=postgresql+asyncpg://<app_user>:<strong_password>@<db_host>:5432/<db_name>?ssl=require
DATABASE_ECHO=false

# Enforce strict domain whitelisting (never use "*" in production)
CORS_ORIGINS=["https://landgov.state.gov.in"]

# Maximum upload size ceiling
MAX_UPLOAD_SIZE_MB=50

# Storage path isolation
STORAGE_ROOT=/var/lib/landgov/storage
```

---

## 3. Physical Storage Hardening (WORM / Preservation)

To preserve digital evidence integrity for judicial scrutiny:
1. **Directory Isolation**: Mount `/var/lib/landgov/storage/originals/` on an immutable filesystem or dedicated network-attached volume with WORM (Write Once, Read Many) policies enabled.
2. **POSIX File Permissions**: Ensure the application user (e.g. `landgov:landgov`) has write permissions only during ingestion, after which file permissions are set to read-only (`chmod 440`).
3. **No Symbolic Links**: Storage paths are validated to ensure no symbolic link manipulation can escape `STORAGE_ROOT`.

---

## 4. Production Deployment Checklist

### Pre-Deployment Verification
- [ ] Run full test suite: `pytest -v` (Must achieve 100% pass rate across 190 tests).
- [ ] Run code quality linter: `ruff check app tests` (Must report 0 errors).
- [ ] Run frontend production build: `npm run build` (Must compile with zero errors).
- [ ] Verify database migration head: `alembic current` matches `8f2c3a1b4d5e`.
- [ ] Ensure `APP_ENV=production` is set in production environment variables.
- [ ] Confirm `SECRET_KEY` is unique, randomly generated, and at least 32 characters.
- [ ] Confirm `ALLOW_INSECURE_TEST_FALLBACK=false`.

### Deployment Execution
- [ ] Execute database migrations: `alembic upgrade head`.
- [ ] Provision initial administrator credentials via environment variables (`INITIAL_ADMIN_PASSWORD`).
- [ ] Verify physical storage directories exist with appropriate user permissions.
- [ ] Configure reverse proxy (Nginx / Cloudflare) with HTTPS TLS 1.3, rate limiting, and 50 MB request body ceiling.
- [ ] Launch application daemon under Gunicorn/Uvicorn with monitoring/restart policy (e.g. Systemd or Kubernetes).

### Post-Deployment Verification
- [ ] Probe liveness endpoint: `curl -f https://landgov.domain/api/v1/health` (HTTP 200).
- [ ] Probe readiness endpoint: `curl -f https://landgov.domain/api/v1/health/db` (HTTP 200).
- [ ] Log in as administrator, confirm forced initial password change prompt, and complete password rotation.
- [ ] Test negative check: Attempt unauthenticated request to `/api/v1/documents` and verify HTTP 401 Unauthorized.
- [ ] Execute end-to-end synthetic verification run via `python scripts/run_module_1_demo.py`.

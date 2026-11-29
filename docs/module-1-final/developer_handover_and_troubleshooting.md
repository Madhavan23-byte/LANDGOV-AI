# Module 1: Developer Handover & Troubleshooting Guide

This guide is designed for developers, maintainers, and onboarding engineers taking over development, maintenance, and integration for **LandGov AI Module 1**.

---

## 1. Codebase Architecture & Key Entry Points

```
backend/
├── app/
│   ├── main.py                     # FastAPI application factory & lifespan hooks
│   ├── api/
│   │   ├── deps.py                 # Dependency injection: DB session, auth, storage, RBAC
│   │   └── v1/
│   │       ├── router.py           # v1 API aggregator
│   │       └── endpoints/          # Route handlers (auth, documents, ocr, review, search)
│   ├── core/
│   │   ├── config.py               # Pydantic v2 Settings & startup validation
│   │   ├── security.py             # PBKDF2 hashing & HS256 JWT encoding/decoding
│   │   ├── rate_limiter.py         # In-memory dual-key LoginRateLimiter
│   │   └── exceptions.py           # Domain exceptions & sanitised error envelopes
│   ├── database/
│   │   ├── session.py              # Async SQLAlchemy engine & session factory
│   │   └── init_db.py              # Initial institutional account & data source seeding
│   ├── models/                     # SQLAlchemy 2.0 mapped entities (Document, User, etc.)
│   ├── repositories/               # Repository pattern async database CRUD operations
│   ├── processing/                 # PyMuPDF decomposition & OpenCV image enhancer
│   ├── ocr/                        # Tesseract C++ wrapper & SimulatedOCREngine baseline
│   ├── extraction/                 # Rule-based land record entity extractors & regex
│   └── services/                   # High-level domain services (ReviewService, SearchService)
├── migrations/                     # Alembic database schema migration versions
└── tests/                          # 22 pytest modules (190 passing test cases)

frontend/
├── src/
│   ├── App.tsx                     # Main routing & application shell
│   ├── context/AuthContext.tsx     # JWT session state, login flow, token storage
│   ├── services/api.ts             # Axios/Fetch API client with Bearer token interceptor
│   ├── components/                 # Reusable UI components (Navbar, LegalBanner, etc.)
│   └── views/                      # Primary workflow views (Upload, Viewer, Review, Search)
```

---

## 2. Common Operational Errors & Troubleshooting Runbooks

### Issue 1: Database Authentication Failure (`asyncpg.exceptions.InvalidPasswordError`)
- **Symptom**: Application fails to start or tests abort with `password authentication failed for user "postgres"`.
- **Root Cause**: The PostgreSQL connection string in `backend/.env` has a different password than your local PostgreSQL server installation.
- **Fix**:
  1. Open `backend/.env`.
  2. Verify the `DATABASE_URL` matches your local credentials:
     ```ini
     DATABASE_URL=postgresql+asyncpg://postgres:<your_password>@localhost:5432/landgov_ai
     ```
  3. Ensure PostgreSQL is running and port 5432 is open.

---

### Issue 2: HTTP 403 `PERMISSION_DENIED` — "Password change required before accessing this resource"
- **Symptom**: Calling API endpoints with a freshly seeded account returns HTTP 403.
- **Root Cause**: Provisioned accounts (`admin`, `revenue_officer`, `reviewer`, `auditor`) are flagged with `must_change_password = True` to prevent unrotated default credentials.
- **Fix**:
  Execute the forced password change endpoint before invoking business operations:
  ```bash
  curl -X POST http://localhost:8000/api/v1/auth/change-password \
    -H "Authorization: Bearer <token>" \
    -H "Content-Type: application/json" \
    -d '{"current_password": "<initial_pw>", "new_password": "<new_strong_pw>"}'
  ```

---

### Issue 3: HTTP 429 `RATE_LIMIT_EXCEEDED` — Login Lockout
- **Symptom**: Login endpoint returns HTTP 429 with `Retry-After: 300`.
- **Root Cause**: 5 consecutive failed login attempts were recorded for that IP address or username within 300 seconds.
- **Fix**:
  1. Wait for the `Retry-After` seconds duration to elapse.
  2. In development/testing, reset the limiter by restarting the Uvicorn process (in-memory state resets on reload).

---

### Issue 4: HTTP 413 `FILE_SIZE_EXCEEDED` — Document Upload Rejected
- **Symptom**: Ingestion fails with `Payload Too Large` or `FileSizeExceededError`.
- **Root Cause**: Uploaded file exceeds the configured 50 MB ceiling (`MAX_UPLOAD_SIZE_MB = 50`).
- **Fix**:
  Compress large scanned PDFs, or increase `MAX_UPLOAD_SIZE_MB` in `backend/.env` if high-page-count statutory gazettes must be ingested.

---

### Issue 5: Tesseract Warning — "Tesseract binary not detected in PATH. Using SimulatedOCREngine"
- **Symptom**: Console logs show `Tesseract binary not detected in PATH. Using SimulatedOCREngine for test/CI reliability.`
- **Explanation**: This is a non-fatal, designed fallback. The system automatically switches to the hermetic `SimulatedOCREngine` baseline so the entire pipeline and test suite can run deterministically without requiring native C++ binaries.
- **Fix (for Native OCR)**: Install Tesseract 5.3+ and configure `TESSDATA_PREFIX` as detailed in [installation_and_setup.md](./installation_and_setup.md).

---

## 3. Developer Maintenance Commands

### Running Backend Tests:
```bash
cd backend
..\.venv\Scripts\python.exe -m pytest -v
```

### Running Specific Test Module:
```bash
cd backend
..\.venv\Scripts\python.exe -m pytest tests/test_security_audit.py -v
```

### Running Code Quality Linter:
```bash
cd backend
..\.venv\Scripts\python.exe -m ruff check app tests
```

### Running Frontend Tests:
```bash
cd frontend
npm test -- --run
```

### Running Frontend Production Build:
```bash
cd frontend
npm run build
```

### Executing Full End-to-End System Demonstration:
```bash
# From repository root
.\.venv\Scripts\python.exe scripts/run_module_1_demo.py
```

# Module 1: API Reference & Authentication / RBAC Guide

This document provides the authoritative API specification for **LandGov AI Module 1**, detailing the cryptographic authentication workflow, login rate limiter, institutional Role-Based Access Control (RBAC) matrix, and all versioned endpoints under `/api/v1/`.

---

## 1. Authentication Architecture

LandGov AI implements cryptographically signed JSON Web Tokens (JWT) adhering to RFC 7519:
- **Algorithm**: HMAC-SHA256 (`HS256`).
- **Signature Secret**: High-entropy 256-bit key (`settings.SECRET_KEY`).
- **Token Lifetime**: 120 minutes (`ACCESS_TOKEN_EXPIRE_MINUTES`).
- **Authorization Header**: `Authorization: Bearer <token>`.

### Authentication Endpoints:

#### 1. Operator Login (`POST /api/v1/auth/login`)
- **Request Payload**:
  ```json
  {
    "username": "revenue_officer",
    "password": "SecurePassword123!"
  }
  ```
- **Response**:
  ```json
  {
    "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
    "token_type": "bearer",
    "expires_in_minutes": 120,
    "user_id": "ab4f9403-ee8a-446a-ad82-be9ea81b363b",
    "username": "revenue_officer",
    "role": "REVENUE_OFFICER",
    "must_change_password": false
  }
  ```

#### 2. Forced Initial Password Change (`POST /api/v1/auth/change-password`)
- **Authentication**: Requires valid Bearer token of an account with `must_change_password = true`.
- **Request Payload**:
  ```json
  {
    "current_password": "InitialGeneratedPassword2026!",
    "new_password": "NewPermanentSecurePassword2026!"
  }
  ```
- **Response**: HTTP 200 OK with `must_change_password: false`. Clears the rotation block and unlocks all normal business endpoints.

#### 3. Session User Profile (`GET /api/v1/auth/me`)
- Returns the authenticated user's live profile, institutional role, and active permissions.

---

## 2. Login Rate Limiting & Brute-Force Safeguard

To safeguard against credential stuffing and automated dictionary attacks:
- **Dual-Key In-Memory Limiter**: Tracks failure attempts keyed by both client IP address (`ip:<ip>`) and attempted username (`user:<username>`).
- **Threshold**: 5 failed login attempts within 300 seconds (`LOGIN_RATE_LIMIT_MAX_ATTEMPTS = 5`, `LOGIN_RATE_LIMIT_LOCKOUT_SECONDS = 300`).
- **Response**: HTTP 429 `RateLimitExceededError` with standardized error envelope and `Retry-After: <seconds>` HTTP header.
- **Reset**: Successful authentication immediately clears recorded failures for both the IP and username.

---

## 3. Institutional Role-Based Access Control (RBAC) Matrix

Every protected endpoint validates the actor's live database record via `_check_user_access` and `require_role`:

| Endpoint / Operation | Minimum Role Required | ADMIN | REVENUE_OFFICER | REVIEWER | AUDITOR |
| :--- | :--- | :---: | :---: | :---: | :---: |
| `POST /api/v1/documents` (Ingestion) | `REVENUE_OFFICER` | **ALLOW** | **ALLOW** | **DENY (403)** | **DENY (403)** |
| `GET /api/v1/documents/{id}/original` (Master Download) | `AUDITOR` | **ALLOW** | **ALLOW** | **DENY (403)** | **ALLOW** |
| `POST /api/v1/documents/{id}/decompose` (Page Render) | `REVENUE_OFFICER` | **ALLOW** | **ALLOW** | **DENY (403)** | **DENY (403)** |
| `POST /api/v1/documents/{id}/pages/{n}/enhance` | `REVENUE_OFFICER` | **ALLOW** | **ALLOW** | **DENY (403)** | **DENY (403)** |
| `POST /api/v1/documents/{id}/ocr` (OCR Transcription) | `REVENUE_OFFICER` | **ALLOW** | **ALLOW** | **DENY (403)** | **DENY (403)** |
| `POST /api/v1/documents/{id}/extract-fields` | `REVENUE_OFFICER` | **ALLOW** | **ALLOW** | **DENY (403)** | **DENY (403)** |
| `GET /api/v1/reviews/queue` (Inspect Review Queue) | `REVIEWER` | **ALLOW** | **ALLOW** | **ALLOW** | **DENY (403)** |
| `PATCH /api/v1/fields/{id}/verification` (Inline Patch) | `REVIEWER` | **ALLOW** | **ALLOW** | **ALLOW** | **DENY (403)** |
| `POST /api/v1/documents/{id}/reviews` (Statutory Sign-Off) | `REVENUE_OFFICER` | **ALLOW** | **ALLOW** | **DENY (403)** | **DENY (403)** |
| `GET /api/v1/search` (Multi-Lingual Full-Text Search) | `REVIEWER` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** |
| `POST /api/v1/tags` / `POST /documents/{id}/tags` | `REVIEWER` | **ALLOW** | **ALLOW** | **ALLOW** | **DENY (403)** |
| `GET /api/v1/documents/{id}/verify-integrity` | `AUDITOR` | **ALLOW** | **ALLOW** | **ALLOW** | **ALLOW** |

---

## 4. Complete OpenAPI v1 Endpoints Inventory

### Document Management & Ingestion (`/api/v1/documents`)
- `POST /api/v1/documents`: Stream-upload multi-page PDF or TIFF (enforces 50 MB limit, SHA-256 digest, MIME signature).
- `GET /api/v1/documents`: Paginated listing with filtering by document type, processing status, and date range.
- `GET /api/v1/documents/{id}`: Detailed metadata, page count, and pipeline execution status.
- `GET /api/v1/documents/{id}/original`: Stream unaltered bit-preserved master file.
- `GET /api/v1/documents/{id}/verify-integrity`: Real-time cryptographic SHA-256 check.

### Page Processing & Image Quality (`/api/v1/documents/{id}/decompose`, `/pages`)
- `POST /api/v1/documents/{id}/decompose`: Trigger 300 DPI rasterization and IQA analysis.
- `GET /api/v1/documents/{id}/pages`: Retrieve all decomposed pages with optical blur, skew, and brightness metrics.
- `GET /api/v1/documents/{id}/pages/{page_number}/raw`: Stream raw 300 DPI decomposed PNG raster.

### OpenCV Image Enhancement (`/api/v1/documents/{id}/pages/{page_number}/enhance`)
- `POST /api/v1/documents/{id}/pages/{page_number}/enhance`: Apply CLAHE, bilateral filtering, illumination flattening, and deskewing.
- `POST /api/v1/documents/{id}/enhance`: Batch-enhance all pages of a document.
- `GET /api/v1/documents/{id}/pages/{page_number}/enhanced`: Stream OpenCV enhanced PNG raster.
- `GET /api/v1/documents/{id}/pages/{page_number}/comparison`: Side-by-side metric comparison (raw vs. enhanced).

### OCR Engine & Text Transcription (`/api/v1/documents/{id}/ocr`)
- `POST /api/v1/documents/{id}/ocr`: Execute multi-script OCR across document pages.
- `GET /api/v1/documents/{id}/ocr`: Retrieve transcribed text, bounding boxes, and word confidence scores.
- `GET /api/v1/ocr/engine-status`: Query host OCR engine binary and language pack availability.

### Structured Field Extraction (`/api/v1/documents/{id}/extract-fields`)
- `POST /api/v1/documents/{id}/extract-fields`: Execute rule-based entity extractors.
- `GET /api/v1/documents/{id}/fields`: Retrieve candidate land record fields with bounding box coordinates.

### Human Verification & Review Workflow (`/api/v1/reviews`, `/fields`)
- `GET /api/v1/reviews/queue`: List documents awaiting statutory human review.
- `PATCH /api/v1/fields/{id}/verification`: Submit reviewer inline correction or approval for a discrete field.
- `POST /api/v1/documents/{id}/reviews`: Formal statutory document sign-off (`ACCEPTED`, `MODIFIED_AND_ACCEPTED`, `REJECTED`).
- `GET /api/v1/documents/{id}/reviews`: Review history, version snapshots, and decision audit logs.
- `GET /api/v1/documents/{id}/verified-fields`: Export authoritative certified fields for Module 2.

### Search & Document Organization (`/api/v1/search`, `/tags`)
- `GET /api/v1/search`: Multi-lingual full-text and verified search across English, Tamil Unicode, and Hindi Unicode.
- `GET /api/v1/search/suggestions`: Fast prefix autocomplete search suggestions.
- `GET /api/v1/tags`: Retrieve organizational tag taxonomy.
- `POST /api/v1/documents/{id}/tags`: Assign institutional category tag to a document.

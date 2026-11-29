# Phase 10: API Integration & Institutional Authentication

This document details the frontend-to-backend API integration architecture, client configuration, role-based access control (RBAC), error handling, and concurrency management for the LandGov AI system.

---

## 1. API Architecture & Client Configuration

The frontend communicates with the FastAPI backend through a typed API client implemented in [`frontend/src/services/api.ts`](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/frontend/src/services/api.ts).

### Base Configuration & Reverse Proxy
- **Development Environment**: Vite dev server proxies all `/api` requests to `http://localhost:8000`.
- **CORS Configuration**: The backend FastAPI server configures CORS middleware explicitly allowing `http://localhost:5173` (Vite) and `http://localhost:3000`.
- **Base URL**: `/api/v1`

### Universal Request Interception & Header Injection
Every HTTP request initiated by `api.ts` automatically attaches:
1. `Content-Type: application/json` (except `multipart/form-data` uploads where the boundary is automatically set by the browser).
2. `X-User-Id: <current-user-id>`: Used by backend middleware to identify the operating user for audit logging and verification records.
3. `X-User-Role: <current-role>`: Carries the client-asserted role for institutional permission checks.

```typescript
// Centralized fetch wrapper in frontend/src/services/api.ts
async function request<T>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const currentUserId = getStoredUserId() || 'usr_officer_default';
  const headers = new Headers(options.headers);
  if (!headers.has('Content-Type') && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json');
  }
  headers.set('X-User-Id', currentUserId);

  const response = await fetch(`${API_BASE}${endpoint}`, {
    ...options,
    headers,
  });

  if (!response.ok) {
    const errorBody = await response.json().catch(() => ({}));
    throw new ApiError(response.status, errorBody.detail || 'An unexpected error occurred', errorBody);
  }
  return response.json();
}
```

---

## 2. Institutional Role-Based Access Control (RBAC)

The platform enforces strict institutional separation of duties in compliance with Indian revenue administration protocols. The roles and UI permissions are managed via [`frontend/src/context/AuthContext.tsx`](file:///C:/Users/madha/.gemini/antigravity/scratch/LandGov-AI/frontend/src/context/AuthContext.tsx).

### Role Matrix

| Capability / Action | System Administrator (`ADMIN`) | Revenue Officer (`REVENUE_OFFICER`) | Human Reviewer (`REVIEWER`) | Statutory Auditor (`AUDITOR`) |
| :--- | :---: | :---: | :---: | :---: |
| **View Dashboard & Metrics** | Yes | Yes | Yes | Yes |
| **Search Records & OCR** | Yes | Yes | Yes | Yes |
| **Download Master File (Section 65B)** | Yes | Yes | No | Yes |
| **Upload New Documents** | Yes | Yes | No | No |
| **Perform Field Reviews & Overrides**| No | Yes | Yes | No |
| **Sign-Off Document Verification** | No | Yes | No | No |
| **Manage Organizational Tags** | Yes | Yes | No | No |
| **Audit Log Inspection** | Yes | Yes | No | Yes |

### UI Permission Enforcement
Components conditionally render interactive elements using the `useAuth()` hook:

```tsx
const { role, canUpload, canReview, canManageTags } = useAuth();

// Example in UploadZone:
if (!canUpload) {
  return (
    <div className="bg-amber-50 border border-amber-200 text-amber-800 p-4 rounded-md">
      Document ingestion restricted to REVENUE_OFFICER or ADMIN roles.
    </div>
  );
}
```

---

## 3. Core API Endpoint Mapping

The frontend interacts with the following backend modules implemented across Phases 1–9:

### Document Management (`/api/v1/documents`)
- `POST /documents/upload`: Uploads raster image or PDF with SHA-256 calculation (`multipart/form-data`).
- `GET /documents`: Paginated document repository listing with status, type, and date filters.
- `GET /documents/{id}`: Detailed document metadata, original file info, and processing jobs.
- `GET /documents/{id}/original`: Secure master file download endpoint.
- `GET /documents/{id}/verify-integrity`: Recalculates and verifies SHA-256 against stored digest.

### Page Decomposition & Image Enhancement (`/api/v1/documents/{id}/pages`)
- `GET /documents/{id}/pages`: Decomposed page list with 300 DPI dimensions and quality classification.
- `GET /documents/{id}/pages/{page_num}/image`: Serves original 300 DPI raster page.
- `GET /documents/{id}/pages/{page_num}/enhanced`: Serves OpenCV-processed contrast/deskewed image.
- `GET /documents/{id}/pages/{page_num}/iqa`: Image Quality Assessment telemetry (blur, skew, contrast, resolution).

### OCR Extraction & Structured Data (`/api/v1/documents/{id}/ocr`)
- `GET /documents/{id}/ocr`: Multi-script OCR text stream, engine metrics (Tesseract), word bounding boxes.
- `GET /documents/{id}/extractions`: Machine-extracted land record fields (survey numbers, patta, extent, owners) with bounding box geometry and confidence scores.

### Verification & Human Review (`/api/v1/review`)
- `GET /review/queue`: Priority-ranked human verification queue sorted by urgency score.
- `GET /review/documents/{id}`: Full review workspace context (fields, evidence, OCR references).
- `PATCH /review/fields/{field_id}/verification`: Submit field-level decision (`APPROVE`, `CORRECT`, `REJECT`, `FLAGGED`, `UNREADABLE`).
- `POST /review/documents/{id}/sign-off`: Complete document verification with reviewer remarks.
- `GET /review/documents/{id}/verified-fields`: Fetch approved/verified fields with audit trail.
- `GET /review/documents/{id}/history`: Immutable verification version history.

### Search & Discovery (`/api/v1/search`)
- `GET /search`: Unified full-text and structured parameter search with Tamil, Hindi, English support.
- `GET /search/suggest`: Autocomplete suggestions for survey numbers, villages, owners, and districts.
- `GET /tags`: System-wide document tag catalog.
- `POST /documents/{id}/tags`: Attach organizational tag.
- `DELETE /documents/{id}/tags/{tag_id}`: Remove tag.

---

## 4. Concurrency & Evidentiary Safeguards

### Optimistic Concurrency Control
When updating fields during human review, the frontend sends the known `version` or previous state of the field. If another reviewer has updated the record concurrently, the backend returns HTTP 409 Conflict. The frontend detects this and prompts the user to reload the latest state before reapplying edits.

### Visual Provenance Safeguards
To comply with legal evidentiary guidelines:
1. Unverified machine extractions (`is_verified: false`) are visually framed in warning/amber tones with clear tags indicating they are machine estimates.
2. Verified values (`is_verified: true`) display verified badges, reviewer identity, timestamp, and verification record IDs.
3. Raw OCR text is explicitly labeled as non-authoritative machine transcription.

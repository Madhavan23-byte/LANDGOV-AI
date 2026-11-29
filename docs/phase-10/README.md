# LandGov AI — Module 1 | Phase 10: Frontend Development & Integration

## 1. Executive Summary

Phase 10 delivers the complete presentation and operational frontend for **Module 1 (Legacy Land Document Digitization and Preservation)** of LandGov AI. Built with **React 18, TypeScript, Vite, and Tailwind CSS**, the application provides a modern, responsive, and accessible web interface integrating directly with the versioned REST APIs established in Phases 1 through 9.

The interface prioritizes **statutory compliance, evidentiary rigor, and operational speed** for government revenue officers, certified land reviewers, and vigilance auditors.

---

## 2. Technology Stack

- **Framework**: React 18 (`react`, `react-dom`)
- **Language**: TypeScript 5.6 (`strict: true`)
- **Build & Bundler**: Vite 5.4 with `@vitejs/plugin-react`
- **Styling**: Tailwind CSS 3.4 with custom institutional color palette (`gov-blue`, `gov-navy`, `brand-green`)
- **Iconography**: Lucide React (`lucide-react`)
- **Test Runner**: Vitest 2.1 + `@testing-library/react` + `@testing-library/jest-dom` in `jsdom` environment
- **Backend API Integration**: Typed `fetch` client proxying `/api/v1` to FastAPI on `http://localhost:8000`

---

## 3. Core Implemented Workflows

1. **Revenue Operations Dashboard**:
   - Status KPI cards (Total Ingested, Pending Review, Verified Records, Excluded/Defective).
   - Real-time PostgreSQL database health status pill (`connected`, `failed`, `checking`).
   - Priority review queue preview and recent ingestion audit stream.

2. **Secure Document Ingestion**:
   - Drag-and-drop file target supporting PDF, TIFF, PNG, and JPEG up to 50 MB (Phase 0 FR-001).
   - Client-side validation for unsupported extensions and oversized files.
   - Revenue classification selector (Patta Chitta, Settlement Register, FMB Sketch, Khasra).
   - Ingestion progress feedback and cryptographic SHA-256 anchoring.

3. **Document Repository & Master File Access**:
   - Searchable, filterable document list with status badges and pagination.
   - Master document metadata view (SHA-256 hash, size, pages, upload date).
   - Bit-preserved master download link (`GET /api/v1/documents/{id}/original`).
   - On-demand cryptographic integrity verification button (`GET /api/v1/documents/{id}/verify-integrity`).

4. **Multi-Page Viewer & Image Quality Telemetry**:
   - Page raster viewer with instant toggle between **Original Decomposed Raster** (300 DPI) and **OpenCV Enhanced Image** (deskewed, denoised, illumination-corrected).
   - Interactive SVG Bounding Box overlay color-coded by confidence (Green $\ge 85\%$, Amber $70-84\%$, Red $< 70\%$).
   - Image Quality Assessment (IQA) telemetry drawer displaying blur score, skew angle, contrast, brightness, and profile recommendation.

5. **Human Review & Verification Workspace**:
   - Review priority queue ranked by unreviewed field volume and confidence scores.
   - Split-pane review screen: document image on left with active field bounding-box zoom; decision card on right.
   - Field-level review actions: **Approve**, **Correct** (with mandatory remark), **Reject**, **Flag**, and **Mark Unreadable**.
   - Alternative candidate comparison panel retaining conflicting extraction values.
   - Document-level batch sign-off and optimistic concurrency conflict detection (HTTP 409).

6. **Unified Multi-Lingual Search & Collections**:
   - Real-time prefix autocomplete suggestions across survey numbers, villages, owners, and tags.
   - Multi-parameter archival filters (Survey No, Patta No, Village, Owner, Status, Type, Tag).
   - Evidentiary tier badges (`HUMAN_VERIFIED`, `MACHINE_EXTRACTED`, `RAW_OCR`, `DOCUMENT_METADATA`, `ORGANIZATIONAL_TAG`).
   - Case-preserving snippet highlighting with `<b>matched term</b>`.
   - Strict legal mode toggle (`is_verified_only=true`).

---

## 4. Statutory Compliance & Legal Disclaimer

As mandated by project specifications and Indian legal standards (including the Indian Evidence Act Section 65B and the Transfer of Property Act), the UI maintains a persistent statutory banner across all views:

> **STATUTORY DISCLAIMER:** Verification within LandGov AI denotes internal human review of digitized legacy revenue documents. It does **NOT** constitute judicial certification of ownership or indefeasible title guarantee under Indian Registration, Transfer of Property, or State Revenue Acts.

Furthermore, machine extractions and unverified OCR streams are visually demarcated from human-certified fields throughout the interface.

---

## 5. Directory Layout

```
LandGov-AI/frontend/
├── index.html                   # HTML5 template with Inter typography
├── package.json                 # Dependency definitions and build scripts
├── postcss.config.js            # PostCSS configuration
├── tailwind.config.js           # Institutional government color theme
├── tsconfig.json                # TypeScript compiler configuration
├── vite.config.ts               # Vite bundler, proxy, and Vitest test config
└── src/
    ├── App.tsx                  # Main application orchestrator and view routing
    ├── main.tsx                 # React entrypoint
    ├── index.css                # Tailwind directives and custom scrollbars
    ├── setupTests.ts            # Test environment configuration
    ├── context/
    │   └── AuthContext.tsx      # Role switcher & RBAC context (Admin, Officer, Reviewer, Auditor)
    ├── services/
    │   └── api.ts               # Centralized typed fetch client with X-User-Id injection
    ├── types/
    │   └── api.ts               # TypeScript interfaces mirroring backend schemas
    ├── components/
    │   ├── layout/              # Navbar, LegalBanner, Sidebar
    │   ├── dashboard/           # Dashboard KPI cards and activity tables
    │   ├── upload/              # UploadZone with drag-and-drop and validation
    │   ├── documents/           # DocumentList, DocumentDetail, TagManager
    │   ├── viewer/              # PageViewer, BboxOverlay, OCRStream
    │   ├── review/              # ReviewQueueView, ReviewWorkflowView
    │   ├── search/              # SearchView with autocomplete and filters
    │   └── tags/                # TagsView for collections
    └── __tests__/               # Vitest + Testing Library integration tests
```

---

## 6. Verification and Quality Gates

| Check | Target / Command | Result |
| :--- | :--- | :--- |
| **Frontend Production Build** | `npm run build` | **Success** (4.16s, 255 kB bundle) |
| **Frontend Test Suite** | `npm run test` (Vitest) | **6 / 6 Test Files Passed (7 / 7 Tests, 4.88s)** |
| **Full Backend Regression Suite** | `pytest -v` | **164 / 164 Tests Passed (55.05s)** |
| **Backend Linter** | `ruff check app tests` | **All checks passed! (0 errors)** |
| **Working Tree** | `git status` | Clean, 0 uncommitted changes |

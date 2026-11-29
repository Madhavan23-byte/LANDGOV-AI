# LandGov AI
## Python-First Integrated Land Record Digitization and Acquisition Intelligence Platform for India

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL 16](https://img.shields.io/badge/PostgreSQL-16-336791?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![React 18](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)](https://react.dev/)
[![Tests Passing](https://img.shields.io/badge/Backend%20Tests-190%20%2F%20190%20Passed-success)](./backend/tests/)
[![Frontend Tests](https://img.shields.io/badge/Frontend%20Tests-7%20%2F%207%20Passed-success)](./frontend/src/__tests__/)

---

## 1. Project Overview

**LandGov AI** is an integrated, evidence-preserving, modular land governance platform tailored for the diverse land-record ecosystem of India. It unifies historical land document digitization, multi-record reconciliation, cadastral GIS intelligence, infrastructure acquisition workflow management (RFCTLARR Act, 2013), predictive delay estimation, and explainable decision support.

The project is developed by two undergraduate engineering students (Computer Science & Engineering and Artificial Intelligence & Data Science) over a six-month roadmap under a zero-cost open-source mandate.

### The Seven-Module Architecture
1. **Module 1**: Legacy Land Document Digitization and Preservation *(Completed)*
2. **Module 2**: Land Record Validation and Reconciliation *(Next Milestone)*
3. **Module 3**: GIS Land Parcel Intelligence
4. **Module 4**: Land Acquisition Project Management
5. **Module 5**: Acquisition Delay Prediction and Project Time Estimation
6. **Module 6**: Explainable Decision Support and Alerts
7. **Module 7**: Security, Administration, Reporting, and Interoperability

---

## 2. Module 1: Core Capabilities & Completed Architecture

Module 1 establishes the statutory evidence-preservation, optical digitization, OpenCV image enhancement, multi-script OCR, rule-based structured extraction, human-in-the-loop verification, and multi-lingual discovery tier of LandGov AI:

- **Evidence-Preserving Master Ingestion**: Bit-level physical preservation under `storage/originals/` (WORM policy) with automated streaming SHA-256 cryptographic digest calculation, fulfilling **Section 65B of the Indian Evidence Act, 1872** and **Section 63 of the Bharatiya Sakshya Adhiniyam, 2023**.
- **High-Fidelity 300 DPI Decomposition**: PyMuPDF-based raster extraction from multi-page PDFs and multipage TIFFs with automated Image Quality Assessment (IQA: blur variance, skew angle, contrast, and brightness).
- **OpenCV Adaptive Image Enhancement**: Edge-preserving bilateral denoising, Contrast Limited Adaptive Histogram Equalization (CLAHE), background illumination flattening, and Hough transform deskewing with HSV color-mask separation preserving purple/red revenue stamps and seals.
- **Multi-Script OCR Engine**: Tesseract 5.x integration supporting Latin (`eng`), Tamil Unicode (`tam`), and Devanagari (`hin`) scripts, with spatial token bounding boxes `[x, y, w, h]` and confidence scoring. Features hermetic `SimulatedOCREngine` fallback for deterministic CI/CD environments.
- **Explainable Structured Extraction**: Rule-based regex extraction of domain entities: Survey Numbers, Subdivision Numbers, Patta/Khata Numbers, Village, Taluk, District, Extent (metric hectares/ares), and Pattadar/Owner Names. Preserves alternative candidates for reviewer inspection.
- **Statutory Human Review Workflow**: Verification console allowing field-level inspection (`APPROVE`, `CORRECT`, `REJECT`), inline field patching (`PATCH /api/v1/fields/{id}/verification`), optimistic version locking, and formal Revenue Officer sign-off (`ACCEPTED`, `MODIFIED_AND_ACCEPTED`).
- **Multi-Lingual Verified Search**: PostgreSQL GIN indexed full-text search supporting English, Tamil Unicode (e.g. `"பட்டா"`), and Hindi Unicode, with strict `is_verified_only` filtering. Search hits explicitly distinguish `HUMAN_VERIFIED`, `MACHINE_EXTRACTED`, and `RAW_OCR` tiers.
- **Cryptographic Security & Institutional RBAC**: PBKDF2-HMAC-SHA256 password hashing (100,000 iterations), HS256 JWT access tokens, dual-key application-level login rate limiting (IP + username), forced initial password change on first login, live database lookup on every request, and 4-tier institutional RBAC (`ADMIN`, `REVENUE_OFFICER`, `REVIEWER`, `AUDITOR`).

---

## 3. Technology Stack

```
Frontend:          React 18, Vite 5, TypeScript 5, Tailwind CSS, Lucide Icons
Backend:           Python 3.12, FastAPI 0.115, Pydantic v2
Database:          PostgreSQL 16+, SQLAlchemy 2.0 (Asyncio via asyncpg), Alembic
Imaging & OCR:     PyMuPDF (fitz), OpenCV (cv2), Tesseract OCR 5.x C++
Testing & Quality: pytest 8.3, pytest-asyncio, HTTPX, Vitest, Ruff
```

---

## 4. Quick Start & Setup

### Prerequisites
- Python 3.12+
- Node.js 20+ LTS & npm
- PostgreSQL 16+ running on port 5432
- Poppler & Tesseract OCR (Optional for native OCR; simulated engine active if absent)

### 1. Clone & Set Up Backend
```bash
git clone https://github.com/Madhavan23-byte/LANDGOV-AI.git
cd LANDGOV-AI

# Create virtual environment
python -m venv .venv

# Windows (PowerShell)
.\.venv\Scripts\Activate.ps1
# Linux / macOS (Bash)
# source .venv/bin/activate

# Install dependencies
pip install -r backend/requirements.txt
pip install -r backend/requirements-dev.txt

# Configure environment
cp backend/.env.example backend/.env
# (Update DATABASE_URL in backend/.env with your local PostgreSQL password)

# Apply database migrations
cd backend
alembic upgrade head
```

### 2. Set Up Frontend
```bash
cd ../frontend
npm install
npm run build
```

### 3. Launch Development Servers
```bash
# Terminal 1: Backend API (from backend/)
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

# Terminal 2: Frontend SPA (from frontend/)
npm run dev
```

* **Frontend Web Portal**: [http://localhost:5173](http://localhost:5173)
* **Backend API Documentation**: [http://localhost:8000/docs](http://localhost:8000/docs)

---

## 5. Automated Reproducible Demonstration

Execute the complete 10-stage end-to-end statutory digitization and verification lifecycle in a single command using only synthetic public-domain land records:

```bash
# From the repository root (with .venv active)
python scripts/run_module_1_demo.py
```

### 10 Lifecycle Stages Validated:
1. Multi-role authentication & JWT token generation (`ADMIN`, `REVENUE_OFFICER`, `REVIEWER`, `AUDITOR`).
2. Negative RBAC enforcement (reviewer & auditor upload attempts rejected with HTTP 403).
3. Authorized master document ingestion & SHA-256 bit preservation (reviewer original download blocked).
4. High-fidelity 300 DPI decomposition and Image Quality Assessment (IQA: blur, skew, quality classification).
5. OpenCV preprocessing & adaptive contrast enhancement (CLAHE, bilateral filter, deskewing).
6. Multi-script OCR execution across transcribed pages.
7. Rule-based structured land record field extraction.
8. Human verification workflow: reviewer inline patch on Survey Number (`142` $\rightarrow$ `142/2B`) and formal Revenue Officer sign-off (`ACCEPTED`).
9. Multi-lingual verified search querying English and Tamil Unicode with `is_verified_only=true`.
10. Legal admissibility check: Live SHA-256 verification against master stored digest (Section 65B/63 compliant).

---

## 6. Quality Gates & Test Verification

```bash
# Run full backend test suite (190 tests across 22 modules)
cd backend
python -m pytest -v

# Run code quality linter (0 errors)
python -m ruff check app tests

# Run frontend tests (6 test suites, 7 tests)
cd ../frontend
npm test -- --run

# Run frontend production build
npm run build
```

### Empirical Test Metrics:
- **Backend Test Suite**: **190 / 190 passed** in 73.17s (100% pass rate).
- **Frontend Test Suite**: **7 / 7 passed** in 14.70s.
- **Frontend Build**: Vite compiled 1,592 modules in 4.59s (`dist/assets/index-CxxUfbK9.js` 256.28 kB).
- **Code Linter**: All checks passed cleanly with `ruff`.
- **Database Migrations**: Verified at head `8f2c3a1b4d5e`.

---

## 7. Repository Structure

```
LANDGOV-AI/
├── backend/
│   ├── app/
│   │   ├── api/                    # Versioned endpoints (auth, documents, ocr, review, search)
│   │   ├── core/                   # Security (JWT, PBKDF2), rate limiter, config, exceptions
│   │   ├── database/               # Async session management & initial institutional seeding
│   │   ├── evaluation/             # Empirical benchmark runner, dataset generator, metrics
│   │   ├── extraction/             # Rule-based structured field extractors & regex patterns
│   │   ├── models/                 # SQLAlchemy 2.0 mapped models (14 entities)
│   │   ├── ocr/                    # Tesseract engine wrapper & SimulatedOCREngine
│   │   ├── processing/             # PyMuPDF decomposition & OpenCV image enhancer
│   │   ├── repositories/           # Async database repositories (CRUD)
│   │   ├── schemas/                # Pydantic v2 request/response schemas
│   │   ├── services/               # High-level domain services (ReviewService, SearchService)
│   │   └── main.py                 # FastAPI application factory & lifespan hooks
│   ├── migrations/                 # Alembic version transformations
│   ├── tests/                      # 22 pytest test suites (190 test cases)
│   └── requirements.txt            # Python dependencies
├── frontend/
│   ├── src/
│   │   ├── components/             # Reusable UI components (Navbar, LegalBanner, etc.)
│   │   ├── context/                # AuthContext (JWT session state, login flow)
│   │   ├── services/               # Axios/Fetch API client with Bearer auth interceptor
│   │   ├── views/                  # Primary workflow views (Upload, Viewer, Review, Search)
│   │   └── App.tsx                 # Root application routing
│   ├── package.json                # Frontend dependencies
│   └── vite.config.ts              # Vite configuration & dev proxy
├── docs/
│   ├── module-1-final/             # Definitive Module 1 documentation suite (12 guides)
│   ├── phase-0/                    # Requirements, database design, API specs, threat model
│   ├── phase-1/ .. phase-11/       # Historical phase implementation and research reports
├── scripts/
│   └── run_module_1_demo.py        # Automated 10-stage reproducible demonstration script
└── storage/                        # Physical preservation storage (auto-created on startup)
    ├── originals/                  # Bit-preserved master uploads (WORM)
    ├── decomposed/                 # 300 DPI derived page rasters
    ├── enhanced/                   # OpenCV preprocessed rasters
    └── temp/                       # Ephemeral upload staging
```

---

## 8. Complete Documentation Suite

All detailed architectural, operational, and research documents are maintained under [`docs/module-1-final/`](./docs/module-1-final/):

| Guide | Description |
| :--- | :--- |
| [**System Architecture & Boundaries**](./docs/module-1-final/architecture_and_boundaries.md) | Multi-tier monolith, pipeline state machine, storage isolation, and downstream contracts. |
| [**Installation & Environment Setup**](./docs/module-1-final/installation_and_setup.md) | Step-by-step setup guide for Windows, Ubuntu Linux, and macOS. |
| [**Database Schema & Migrations**](./docs/module-1-final/database_and_migrations.md) | 12-table ER diagram, UUIDv4 keys, Alembic migration tree, seeding, and rollback. |
| [**Startup & Operations Guide**](./docs/module-1-final/startup_and_operations.md) | Uvicorn development/production startup, Vite build, health probes, and process management. |
| [**API Reference & RBAC Guide**](./docs/module-1-final/api_and_rbac_reference.md) | RESTful API v1 specification, JWT auth flow, rate limiting, and 4-role institutional RBAC. |
| [**User & Operator Manual**](./docs/module-1-final/user_manual.md) | Complete visual walkthrough of all 8 primary administrative and verification workflows. |
| [**Security & Deployment Checklist**](./docs/module-1-final/security_and_deployment_checklist.md) | Hardening standards, secret configuration, forced password rotation, WAF, and WORM storage. |
| [**Evaluation & Metrics Summary**](./docs/module-1-final/evaluation_and_metrics_summary.md) | Empirical benchmarks, Levenshtein distance, CER/WER, precision/recall, and latency reconciliation. |
| [**Known Limitations & Roadmap**](./docs/module-1-final/limitations_and_future_roadmap.md) | Unconstrained Indic handwriting, physical OCR dependencies, and Module 2 transition. |
| [**Developer Handover & Troubleshooting**](./docs/module-1-final/developer_handover_and_troubleshooting.md) | Developer onboarding, debugging runbooks, common error resolutions, and test commands. |
| [**Reproducible Demonstration Guide**](./docs/module-1-final/reproducible_demonstration.md) | Demonstration instructions, sample payloads, expected outputs, and evaluator checklist. |

---

## 9. Statutory Legal Disclaimer & Governance

> [!WARNING]
> **Statutory Evidence Notice (Section 65B, Indian Evidence Act, 1872 / Section 63, Bharatiya Sakshya Adhiniyam, 2023)**
> 
> LandGov AI is an administrative decision-support platform. Machine-extracted transcriptions and similarity scores marked with `is_verified: false` do **not** constitute a judicial guarantee of land title, encumbrance clearance, or ownership authenticity.
> 
> In all legal inquiries, dispute adjudications, or revenue proceedings, the unaltered, bit-preserved original document stored in `storage/originals/` (and its cryptographically verified SHA-256 digest) serves as the primary legal evidence. Only fields confirmed by an authorized `REVENUE_OFFICER` carrying a verified digital audit signature constitute binding institutional records.

---

## 10. Repository & Contribution Governance

- **Repository**: [https://github.com/Madhavan23-byte/LANDGOV-AI.git](https://github.com/Madhavan23-byte/LANDGOV-AI.git)
- **Primary Branch**: `main`
- **Module Status**: **Module 1 Complete** (Phases 0 through 12).
- **Authors**: Undergraduate Engineering Students (CSE & AI-DS).
- **License**: MIT Open-Source / Academic Research.

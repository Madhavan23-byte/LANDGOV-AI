# LandGov AI
## Python-First Integrated Land Record Digitization and Acquisition Intelligence Platform for India

---

## 1. Project Overview

**LandGov AI** is an integrated, evidence-preserving, modular land governance platform tailored for the diverse land-record ecosystem of India. It unifies historical land document digitization, multi-record reconciliation, cadastral GIS intelligence, infrastructure acquisition workflow management, predictive delay estimation, and explainable decision support.

The project is developed by two undergraduate engineering students (Computer Science & Engineering and Artificial Intelligence & Data Science) over a six-month roadmap under a zero-cost open-source mandate.

### The Seven-Module Architecture
1. **Module 1**: Legacy Land Document Digitization and Preservation
2. **Module 2**: Land Record Validation and Reconciliation
3. **Module 3**: GIS Land Parcel Intelligence
4. **Module 4**: Land Acquisition Project Management
5. **Module 5**: Acquisition Delay Prediction and Project Time Estimation
6. **Module 6**: Explainable Decision Support and Alerts
7. **Module 7**: Security, Administration, Reporting, and Interoperability

---

## 2. Current Implementation Status

* **Active Phase**: **Phase 0 Complete** (Module 1 Architecture, Requirements, and Research Blueprint).
* **Next Phase**: **Phase 1** (Project Environment & Backend Foundation).

Complete architectural specifications, schemas, API designs, and risk models are available in the [`docs/phase-0/`](./docs/phase-0/) directory:
- [`docs/phase-0/README.md`](./docs/phase-0/README.md) — Documentation index and master guide.
- [`docs/phase-0/requirements_specification.md`](./docs/phase-0/requirements_specification.md) — Functional (FR-001–FR-018) & Non-Functional (NFR-001–NFR-010) requirements.
- [`docs/phase-0/scope_definition.md`](./docs/phase-0/scope_definition.md) — In-scope boundaries, non-goals, and downstream module contracts.
- [`docs/phase-0/data_source_registry.md`](./docs/phase-0/data_source_registry.md) — Official Indian land data portal research and licensing analysis.
- [`docs/phase-0/ocr_engine_comparison.md`](./docs/phase-0/ocr_engine_comparison.md) — Comparative benchmark of Tesseract 5.x, PaddleOCR, PyMuPDF, and OpenCV.
- [`docs/phase-0/system_architecture.md`](./docs/phase-0/system_architecture.md) — Modular monolith architecture, pipeline state machine, and storage boundaries.
- [`docs/phase-0/database_design.md`](./docs/phase-0/database_design.md) — 12-table normalized PostgreSQL relational schema and Mermaid ER diagram.
- [`docs/phase-0/api_specification.md`](./docs/phase-0/api_specification.md) — RESTful OpenAPI 3.0 endpoint specifications under `/api/v1/`.
- [`docs/phase-0/security_and_risk_assessment.md`](./docs/phase-0/security_and_risk_assessment.md) — Threat model and mitigation matrix (RSK-001–RSK-012).
- [`docs/phase-0/project_structure.md`](./docs/phase-0/project_structure.md) — Python-first directory layout and packaging standards.
- [`docs/phase-0/development_roadmap.md`](./docs/phase-0/development_roadmap.md) — 13-phase implementation roadmap and student effort breakdown.

---

## 3. Technology Stack

- **Backend**: Python 3.11/3.12, FastAPI, Pydantic v2
- **Database & ORM**: PostgreSQL 16, SQLAlchemy 2.0 (Async), Alembic
- **Document & Image Processing**: PyMuPDF (`fitz`), OpenCV (`cv2`)
- **OCR Engine**: Tesseract OCR 5.x (with Tamil/Hindi traineddata), PaddleOCR (PP-Structure)
- **Frontend (Phase 10)**: React 18, Vite, TypeScript, Tailwind CSS, Leaflet
- **Testing & Quality**: pytest, HTTPX, ruff

---

## 4. Repository & Contribution Governance

- **Repository**: [https://github.com/Madhavan23-byte/LANDGOV-AI.git](https://github.com/Madhavan23-byte/LANDGOV-AI.git)
- **Default Branch**: `main`
- **License**: Open-Source / Academic Research

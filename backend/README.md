# LandGov AI — Backend Foundation
## Module 1: Legacy Land Document Digitization and Preservation

---

## 1. Quickstart

### Prerequisites
- Python 3.12.10
- PostgreSQL 16 (running on `localhost:5432`)
- Git

### Setup & Activation
```powershell
# From project root: C:\Users\madha\.gemini\antigravity\scratch\LandGov-AI
.\.venv\Scripts\Activate.ps1

# Navigate to backend directory
cd backend

# Copy configuration
copy .env.example .env
```

### Running the Backend
```powershell
uvicorn app.main:app --reload --port 8000
```

### API Documentation
- Interactive Swagger UI: [http://localhost:8000/docs](http://localhost:8000/docs)
- Interactive ReDoc: [http://localhost:8000/redoc](http://localhost:8000/redoc)
- Health Check: [http://localhost:8000/api/v1/health](http://localhost:8000/api/v1/health)
- Database Check: [http://localhost:8000/api/v1/health/database](http://localhost:8000/api/v1/health/database)

---

## 2. Running Automated Tests

```powershell
# Run full test suite
python -m pytest

# Run with verbose output
python -m pytest -v

# Run linter checks
python -m ruff check app tests
```

---

## 3. Database Migrations (Alembic)

```powershell
# Check current migration revision
alembic current

# Generate new migration (Phase 2+)
alembic revision --autogenerate -m "create domain tables"

# Apply migrations
alembic upgrade head
```

# LandGov AI — Alembic Database Migration Guide
## Module 1 | Phase 2: Schema Migrations & Database Version Control

---

## 1. Migration Architecture & Asynchronous Driver Setup

LandGov AI manages database schema migrations using **Alembic** configured for asynchronous execution with SQLAlchemy 2.0 and `asyncpg`.

### Key Migration Components
- **`backend/alembic.ini`**: Main Alembic configuration file specifying script directory (`migrations`), template path, and logging parameters.
- **`backend/migrations/env.py`**: Custom async migration environment runner that dynamically loads application settings from `app.core.config.get_settings()`, assigns `target_metadata = Base.metadata`, and executes schema diffs via `async_engine_from_config` and `asyncio.run()`.
- **`backend/migrations/versions/`**: Version-controlled migration script directory containing sequential schema upgrade/downgrade instructions.

---

## 2. Active Phase 2 Revision

The initial database revision establishing all Module 1 domain entities is:

- **Revision ID**: `26d4a09cc7d0`
- **Revision Slug**: `create_module_1_land_document_tables`
- **File**: `backend/migrations/versions/26d4a09cc7d0_create_module_1_land_document_tables.py`
- **Parent Revision**: `None` (Base revision)
- **Status**: Applied and verified on PostgreSQL 16 database (`landgov_ai`).

### Tables Created in Revision `26d4a09cc7d0`:
1. `users`
2. `document_sources`
3. `documents`
4. `document_files`
5. `document_pages`
6. `processing_jobs`
7. `ocr_results`
8. `extracted_fields`
9. `review_records`
10. `verified_fields`
11. `document_versions`
12. `audit_logs`

---

## 3. Operational Migration Commands

All commands should be executed from the `backend/` directory with the virtual environment activated.

### 3.1 Check Current Revision Status
To inspect the current schema version applied against the active database:
```powershell
Set-Location "C:\Users\madha\.gemini\antigravity\scratch\LandGov-AI\backend"
& "..\.venv\Scripts\python.exe" -m alembic current
```
*Expected Output*:
```
26d4a09cc7d0 (head)
```

### 3.2 View Migration History
```powershell
& "..\.venv\Scripts\python.exe" -m alembic history --verbose
```

### 3.3 Apply Upgrades to Head
To apply any outstanding migrations:
```powershell
& "..\.venv\Scripts\python.exe" -m alembic upgrade head
```

### 3.4 Rollback Migrations
To step back by one revision:
```powershell
& "..\.venv\Scripts\python.exe" -m alembic downgrade -1
```
To step back to base:
```powershell
& "..\.venv\Scripts\python.exe" -m alembic downgrade base
```

### 3.5 Generate a New Migration Revision (Autogenerate)
When modifying or extending ORM models in future phases:
```powershell
& "..\.venv\Scripts\python.exe" -m alembic revision --autogenerate -m "describe_changes_here"
```

---

## 4. Environment and Secret Safety Rules

1. **No Hardcoded Credentials in `alembic.ini`**: The `sqlalchemy.url` line in `alembic.ini` is an empty placeholder. At runtime, `migrations/env.py` overrides the connection URL by reading `DATABASE_URL` from the active environment or `.env` file via `get_settings()`.
2. **Never Commit `.env`**: Migration credentials remain strictly local to developers and deployment environments. `.env` is permanently excluded via `.gitignore`.
3. **No Schema Truncation or Table Dropping**: Migrations must always preserve existing data through non-destructive alterations and backwards-compatible defaults.

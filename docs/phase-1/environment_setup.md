# LandGov AI — Environment Setup Guide
## Module 1: Legacy Land Document Digitization and Preservation
### Phase 1: Python 3.12 Virtual Environment, Pinned Dependencies, and Configuration

---

## 1. Verified Host Environment

The development host environment was verified with the following components:
- **Operating System**: Windows (AMD64)
- **Active Python Interpreter**: **Python 3.12.10 (64-bit)**
- **Package Manager**: **pip 25.0.1** (under Python 3.12)
- **Database Engine**: **PostgreSQL 16** (Service running on `localhost:5432`)
- **Version Control**: **git version 2.54.0.windows.1**
- **Repository**: `https://github.com/Madhavan23-byte/LANDGOV-AI.git`

---

## 2. Virtual Environment Setup

The application strictly utilizes an isolated virtual environment (`.venv`) created at the project root using Python 3.12.

### Creation Command:
```powershell
# From project root: C:\Users\madha\.gemini\antigravity\scratch\LandGov-AI
py -3.12 -m venv .venv
```

### Activation Commands:
- **Windows (PowerShell)**:
  ```powershell
  .\.venv\Scripts\Activate.ps1
  ```
- **Windows (Command Prompt)**:
  ```cmd
  .\.venv\Scripts\activate.bat
  ```
- **Linux / macOS**:
  ```bash
  source .venv/bin/activate
  ```

### Verification:
```powershell
python --version
# Expected Output: Python 3.12.10

python -m pip --version
# Expected Output: pip 25.0.1 from ...\.venv\Lib\site-packages\pip (python 3.12)
```

---

## 3. Pinned Dependencies

All dependencies are pinned to exact versions in `backend/requirements.txt` and `backend/requirements-dev.txt` to guarantee reproducibility across team members:

### Production Dependencies (`backend/requirements.txt`):
| Package | Version | Purpose |
|---|---|---|
| `fastapi` | `0.115.6` | Asynchronous web framework |
| `uvicorn[standard]` | `0.34.0` | ASGI server with native uvloop/httptools |
| `pydantic` | `2.10.4` | Data validation and serialization |
| `pydantic-settings` | `2.7.1` | Environment variable and configuration parsing |
| `sqlalchemy[asyncio]` | `2.0.36` | Asynchronous ORM and SQL toolkit |
| `asyncpg` | `0.30.0` | High-performance asynchronous PostgreSQL driver |
| `alembic` | `1.14.1` | Database migration framework |
| `greenlet` | `3.1.1` | Coroutine concurrency support for SQLAlchemy async |
| `python-dotenv` | `1.0.1` | `.env` file parsing |

### Development & Testing Dependencies (`backend/requirements-dev.txt`):
| Package | Version | Purpose |
|---|---|---|
| `pytest` | `8.3.4` | Automated test runner |
| `pytest-asyncio` | `0.24.0` | Asynchronous test execution plugin |
| `httpx` | `0.28.1` | Asynchronous HTTP client for API testing |
| `ruff` | `0.8.6` | High-performance Python linter and code formatter |

### Installation Command:
```powershell
pip install -r backend\requirements-dev.txt
```

---

## 4. Environment Configuration (`.env`)

A configuration template is provided at [`backend/.env.example`](../../backend/.env.example). 

### Setup:
1. Copy `backend/.env.example` to `backend/.env` (or project root `.env`).
2. Update `DATABASE_URL` with your local PostgreSQL password.
3. Verify that `DEBUG=true` for local development.

```ini
APP_NAME=LandGov AI
APP_VERSION=0.1.0
APP_ENV=development
DEBUG=true
API_V1_PREFIX=/api/v1
DATABASE_URL=postgresql+asyncpg://postgres:your_password@localhost:5432/landgov_ai
LOG_LEVEL=INFO
CORS_ORIGINS=["http://localhost:3000","http://localhost:5173"]
MAX_UPLOAD_SIZE_MB=50
```

> [!WARNING]
> `.env` contains local secrets and is excluded from version control via `.gitignore`. Never commit a real `.env` file to Git.

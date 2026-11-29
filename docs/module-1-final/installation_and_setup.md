# Module 1: Complete Installation & Environment Setup Guide

This guide provides exhaustive, end-to-end instructions for installing and configuring the runtime environment for **LandGov AI Module 1** on Windows 11, Ubuntu 22.04 LTS, and macOS.

---

## 1. System Prerequisites & Dependencies

Before beginning installation, ensure the following core dependencies are available:

| Component | Minimum Version | Recommended Version | Purpose |
| :--- | :--- | :--- | :--- |
| **Python** | 3.12.0 | 3.12.x | Backend application runtime & async API engine |
| **Node.js** | 20.0.0 LTS | 20.x or 22.x LTS | Frontend build environment (Vite, TypeScript, React) |
| **npm** | 10.0.0 | Latest with Node.js | Frontend package management |
| **PostgreSQL** | 15.0 | 16.2+ | Primary relational database with UUID & full-text extensions |
| **Poppler** | 22.0 | Latest | Native PDF rendering utility (`pdftoppm`) used by PyMuPDF |
| **Tesseract OCR** | 5.3.0 | 5.3.4+ | C++ OCR engine with multi-script traineddata (`eng`, `tam`, `hin`) |

> [!NOTE]
> If physical Tesseract binaries or Indic language packs (`tam.traineddata`, `hin.traineddata`) are not installed on the host, the system automatically falls back to the hermetic `SimulatedOCREngine` for testing and development, allowing complete pipeline execution without crashing.

---

## 2. Operating System Specific Prerequisites

### A. Windows 11 (Host Setup)

1. **Python 3.12**:
   - Download from [python.org](https://www.python.org/downloads/). Ensure **"Add python.exe to PATH"** is checked during setup.
2. **PostgreSQL 16**:
   - Download the interactive installer from [enterprisedb.com](https://www.enterprisedb.com/downloads/postgres-postgresql-downloads).
   - Set superuser password (e.g. `root` or `postgres`) and default port `5432`.
   - Ensure the PostgreSQL `bin` directory (e.g. `C:\Program Files\PostgreSQL\16\bin`) is in System PATH.
3. **Node.js 20+**:
   - Download the LTS Windows Installer (`.msi`) from [nodejs.org](https://nodejs.org/).
4. **Tesseract OCR 5.x (Optional for Native Multi-Script OCR)**:
   - Download the Windows installer from [UB-Mannheim Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki).
   - During component selection, expand **"Additional script data (download)"** and select:
     - `Tamil` script (`tam.traineddata`)
     - `Devanagari` script (`hin.traineddata`)
   - Add `C:\Program Files\Tesseract-OCR` to System PATH.
   - Set environment variable `TESSDATA_PREFIX=C:\Program Files\Tesseract-OCR\tessdata`.

### B. Ubuntu 22.04 LTS / Debian Linux

```bash
# Update package lists
sudo apt update && sudo apt upgrade -y

# Install Python 3.12 & development headers
sudo apt install -y python3.12 python3.12-venv python3.12-dev build-essential

# Install PostgreSQL 16
sudo apt install -y postgresql postgresql-contrib libpq-dev

# Install Poppler & OpenCV system libraries
sudo apt install -y poppler-utils libgl1-mesa-glx libglib2.0-0

# Install Tesseract 5 and Indic language packs
sudo apt install -y tesseract-ocr tesseract-ocr-eng tesseract-ocr-tam tesseract-ocr-hin

# Install Node.js 20.x LTS via NodeSource
curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
sudo apt install -y nodejs
```

### C. macOS (Apple Silicon & Intel)

```bash
# Install Homebrew if not already installed
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"

# Install dependencies via Homebrew
brew install python@3.12 postgresql@16 node poppler tesseract tesseract-lang
brew services start postgresql@16
```

---

## 3. Repository Cloning & Directory Layout

```bash
git clone https://github.com/Madhavan23-byte/LANDGOV-AI.git
cd LANDGOV-AI
```

Verify directory structure:
```
LANDGOV-AI/
├── backend/            # FastAPI async application, migrations, tests
├── frontend/           # React 18, Vite, Tailwind CSS SPA
├── docs/               # Technical specifications & phase reports
├── scripts/            # Demonstration & maintenance automation
└── storage/            # Physical document preservation directories (auto-created)
```

---

## 4. Backend Environment Setup

### 1. Create and Activate Python Virtual Environment

```powershell
# Windows (PowerShell)
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

```bash
# Linux / macOS (Bash)
python3.12 -m venv .venv
source .venv/bin/activate
```

### 2. Install Python Dependencies

```bash
# Upgrade pip, setuptools, wheel
python -m pip install --upgrade pip setuptools wheel

# Install core runtime dependencies
pip install -r backend/requirements.txt

# Install testing and development dependencies
pip install -r backend/requirements-dev.txt
```

### 3. Configure Backend Environment (`.env`)

Copy the sample environment file in `backend/`:

```bash
cp backend/.env.example backend/.env
```

Edit `backend/.env` with your local configuration:

```ini
# Application Configuration
APP_NAME=LandGov AI
APP_VERSION=0.1.0
APP_ENV=development
DEBUG=true
API_V1_PREFIX=/api/v1

# Security & Cryptographic Signing
# In production, must be at least 32 characters generated via secrets.token_urlsafe(32)
SECRET_KEY=development_secure_jwt_signing_key_landgov_2026_min32chars!
ACCESS_TOKEN_EXPIRE_MINUTES=120
ALLOW_INSECURE_TEST_FALLBACK=false

# Login Rate Limiting
LOGIN_RATE_LIMIT_MAX_ATTEMPTS=5
LOGIN_RATE_LIMIT_LOCKOUT_SECONDS=300

# Database Configuration (PostgreSQL Async)
DATABASE_URL=postgresql+asyncpg://postgres:root@localhost:5432/landgov_ai
DATABASE_ECHO=false

# Ingestion Limits
MAX_UPLOAD_SIZE_MB=50

# CORS Allowed Origins
CORS_ORIGINS=["http://localhost:3000","http://localhost:5173"]

# Logging
LOG_LEVEL=INFO
```

---

## 5. Database Initialization & Migration

Ensure PostgreSQL is running, then create the application database:

```bash
# Using psql CLI
psql -U postgres -h localhost -c "CREATE DATABASE landgov_ai;"
```

Apply database migrations to the latest revision:

```bash
cd backend
alembic upgrade head
```

Verify migration status:
```bash
alembic current
# Expected Output: 8f2c3a1b4d5e (head)
```

---

## 6. Frontend Environment Setup

```bash
cd ../frontend

# Install npm packages
npm install

# Run TypeScript compiler check
npm run build
```

---

## 7. Verification Checklist

Run this quick command to verify all components:

```bash
# From repository root (with .venv active)
python scripts/run_module_1_demo.py
```

If all 10 stages execute with green checkmarks (`✓`), your environment is 100% operational!

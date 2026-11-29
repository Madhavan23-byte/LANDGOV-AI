# Module 1: Backend & Frontend Startup and Operations Guide

This guide covers operational instructions for running, serving, monitoring, and maintaining **LandGov AI Module 1** in development, staging, and production environments.

---

## 1. Development Mode Startup

### A. Start the Backend API (FastAPI + Uvicorn)

1. Activate your virtual environment:
   ```powershell
   # Windows
   .\.venv\Scripts\Activate.ps1
   ```
   ```bash
   # Linux / macOS
   source .venv/bin/activate
   ```
2. Navigate to the `backend/` directory:
   ```bash
   cd backend
   ```
3. Start the Uvicorn ASGI server with hot-reload enabled:
   ```bash
   uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
   ```
   * **API Base URL**: `http://localhost:8000/api/v1`
   * **Swagger Interactive UI**: `http://localhost:8000/docs`
   * **ReDoc Specification**: `http://localhost:8000/redoc`

### B. Start the Frontend Application (Vite + React 18)

1. In a separate terminal, navigate to `frontend/`:
   ```bash
   cd frontend
   ```
2. Start the Vite development server:
   ```bash
   npm run dev
   ```
   * **Frontend Application URL**: `http://localhost:5173`
   * The frontend dev server includes a reverse proxy configured in `vite.config.ts` forwarding `/api/` requests directly to `http://localhost:8000`.

---

## 2. Production Deployment & Process Management

### A. Backend ASGI Multi-Worker Deployment (Gunicorn + Uvicorn)

For high-concurrency production deployments on Linux/Unix:

```bash
# Recommended: 2-4 workers per CPU core
gunicorn app.main:app \
    --workers 4 \
    --worker-class uvicorn.workers.UvicornWorker \
    --bind 0.0.0.0:8000 \
    --timeout 120 \
    --access-logfile - \
    --error-logfile - \
    --forwarded-allow-ips "*"
```

### B. Frontend Production Build & Static Asset Serving

1. Compile TypeScript and bundle frontend assets:
   ```bash
   cd frontend
   npm run build
   ```
   This generates static distribution files under `frontend/dist/` (`index.html`, JavaScript chunks, CSS bundles).

2. Production Nginx Configuration Example:
   ```nginx
   server {
       listen 80;
       server_name landgov.internal;

       # Frontend Single-Page App
       location / {
           root /var/www/landgov/frontend/dist;
           try_files $uri $uri/ /index.html;
           expires 1d;
       }

       # Backend API Reverse Proxy
       location /api/ {
           proxy_pass http://127.0.0.1:8000/api/;
           proxy_set_header Host $host;
           proxy_set_header X-Real-IP $remote_addr;
           proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
           proxy_set_header X-Forwarded-Proto $scheme;

           # Enforce 50 MB client body limit for document uploads
           client_max_body_size 50M;

           # Rate limiting for auth endpoint
           location /api/v1/auth/login {
               limit_req zone=login_limit burst=5 nodelay;
               proxy_pass http://127.0.0.1:8000/api/v1/auth/login;
           }
       }
   }
   ```

---

## 3. Health Checks & Readiness Probes

LandGov AI provides dedicated observability and Kubernetes health check endpoints under `/api/v1/health`:

| Endpoint | HTTP Method | Expected Output | Purpose |
| :--- | :---: | :--- | :--- |
| `/api/v1/health` | `GET` | `{"status": "UP", "version": "0.1.0"}` | Kubernetes Liveness Probe |
| `/api/v1/health/db` | `GET` | `{"database": "CONNECTED", "latency_ms": 1.2}` | Kubernetes Readiness Probe |
| `/api/v1/health/storage` | `GET` | `{"storage": "WRITABLE", "paths": {...}}` | Disk storage availability check |
| `/api/v1/ocr/engine-status` | `GET` | `{"engine_name": "TESSERACT", "is_available": true}` | OCR subsystem telemetry |

---

## 4. Application Lifecycle & Graceful Shutdown

1. **Startup Lifecycle (`@asynccontextmanager lifespan`)**:
   - Initializes structured logging with configured log level (`settings.LOG_LEVEL`).
   - Ensures all physical storage directories (`originals/`, `decomposed/`, `enhanced/`, `temp/`) exist.
   - Executes database seeding (`seed_initial_data`) provisioning default document sources and institutional roles.
2. **Shutdown Lifecycle**:
   - Intercepts `SIGINT` / `SIGTERM` signals.
   - Drains pending request connections.
   - Calls `dispose_engine()` in `app/database/session.py` to gracefully close PostgreSQL connection pools and release socket descriptors.

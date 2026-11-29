# LandGov AI — Backend Architecture
## Module 1: Legacy Land Document Digitization and Preservation
### Phase 1: Modular Monolithic Foundation, Configuration Flow, and Database Lifecycle

---

## 1. Directory Structure

The backend foundation is implemented in `backend/` strictly adhering to the **Phase 0 Project Structure** specification:

```
backend/
├── app/
│   ├── __init__.py                 # Package marker (version 0.1.0)
│   ├── main.py                     # FastAPI application factory, lifespan, CORS, middleware
│   │
│   ├── api/
│   │   ├── __init__.py
│   │   └── v1/
│   │       ├── __init__.py
│   │       ├── router.py           # Master v1 router aggregating endpoint sub-routers
│   │       └── endpoints/
│   │           ├── __init__.py
│   │           └── health.py       # Health and database connectivity endpoints
│   │
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py               # Pydantic Settings (singleton with LRU cache)
│   │   ├── logging.py              # Centralized structured logging setup
│   │   └── exceptions.py           # Domain exceptions and standardized HTTP error handlers
│   │
│   ├── database/
│   │   ├── __init__.py
│   │   ├── base.py                 # SQLAlchemy DeclarativeBase
│   │   ├── session.py              # Async engine, session factory, get_db_session dependency
│   │   └── init_db.py              # Database connectivity verification helper
│   │
│   ├── models/                     # SQLAlchemy models package (Phase 2 domain models)
│   ├── schemas/                    # Pydantic schemas package
│   ├── services/                   # Business service layer package
│   ├── repositories/               # Data access repository layer package
│   └── utils/                      # Shared utility functions package
│
├── migrations/                     # Alembic migration environment
│   ├── env.py                      # Configured for SQLAlchemy Base.metadata & asyncpg->sync URL
│   ├── script.py.mako              # Migration file template
│   └── versions/                   # Migration versions directory
│
├── tests/                          # Automated test suite
│   ├── __init__.py
│   ├── conftest.py                 # Pytest fixtures, mock sessions, HTTPX async client
│   ├── test_config.py              # 6 unit tests for configuration validation
│   └── test_health.py              # 6 integration tests for health endpoints and errors
│
├── alembic.ini                     # Alembic configuration
├── requirements.txt                # Production dependencies
├── requirements-dev.txt            # Development & test dependencies
├── .env.example                    # Configuration template
├── pytest.ini                      # Pytest runner configuration
└── README.md                       # Backend quickstart guide
```

---

## 2. Application Factory and Lifespan Lifecycle

The application is initialized via `create_application()` in `backend/app/main.py`:

```mermaid
flowchart TD
    Start["FastAPI Startup"] --> Lifespan["lifespan() Context Manager"]
    Lifespan --> LoadConfig["Load Settings from .env via get_settings()"]
    LoadConfig --> InitLogging["setup_logging(log_level, app_name)"]
    InitLogging --> MountMiddleware["Mount CORSMiddleware (allow_origins)"]
    MountMiddleware --> RegExceptions["register_exception_handlers(app)"]
    RegExceptions --> MountRouters["Include api_v1_router under /api/v1"]
    MountRouters --> Ready["Application Ready (Serving Requests)"]
    
    Ready --> Shutdown["FastAPI Shutdown"]
    Shutdown --> DisposeDB["dispose_engine() — Graceful Connection Pool Cleanup"]
    DisposeDB --> End["Process Terminated"]
```

### Key Architectural Invariants:
1. **Lifespan Management**: Modern `lifespan` context manager handles startup initialization and graceful connection pool disposal (`dispose_engine()`) upon shutdown.
2. **Versioned Route Prefixing**: All operational endpoints reside under `/api/v1/`.
3. **CORS Enforcement**: Allowed origins are loaded dynamically from environment settings (`CORS_ORIGINS`).
4. **Interactive Documentation**: Swagger UI is accessible at `/docs` and ReDoc at `/redoc`.

---

## 3. Asynchronous Database Session Management

The database layer utilizes **SQLAlchemy 2.0** with **asyncpg**:

```mermaid
sequenceDiagram
    autonumber
    participant Client as HTTP Client
    participant Endpoint as Route Handler (/api/v1/*)
    participant Dep as get_db_session Dependency
    participant Factory as async_sessionmaker
    participant Engine as AsyncEngine (pool_pre_ping=True)
    participant DB as PostgreSQL 16 Server

    Client->>Endpoint: HTTP Request
    Endpoint->>Dep: Request DB Session
    Dep->>Factory: Create AsyncSession
    Factory->>Engine: Acquire Connection from Pool
    Engine->>DB: Handshake (if needed)
    Dep-->>Endpoint: Yield session
    
    Endpoint->>DB: Execute Query (e.g. SELECT 1)
    DB-->>Endpoint: Query Result
    
    alt Request Successful
        Dep->>session: commit()
    else Exception Raised
        Dep->>session: rollback()
    end
    Dep->>session: close() (Connection returned to pool)
    Endpoint-->>Client: HTTP Response
```

### Key Implementation Details:
- **`pool_pre_ping=True`**: Prevents stale connection errors by testing liveness before handing connections to endpoints.
- **`expire_on_commit=False`**: Prevents lazy-loading attributes from expiring after commit in async contexts.
- **Automatic Scoping**: Sessions are automatically committed on clean exit, rolled back on error, and closed in the `finally` block.

---

## 4. Alembic Migration Architecture

Alembic was initialized with `alembic init migrations` and customized in `migrations/env.py`:
- **Dynamic URL Resolution**: Rather than hardcoding database credentials in `alembic.ini`, `env.py` loads `DATABASE_URL` dynamically from `app.core.config.get_settings()`.
- **Driver Translation**: The asyncpg URL (`postgresql+asyncpg://...`) is automatically translated to standard `postgresql://...` for Alembic CLI execution.
- **Model Discovery**: `target_metadata = Base.metadata` binds Alembic to the SQLAlchemy DeclarativeBase in `app.database.base`, ensuring automatic detection of all domain tables added in Phase 2.

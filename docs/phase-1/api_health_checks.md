# LandGov AI — API Health Checks Specification
## Module 1: Legacy Land Document Digitization and Preservation
### Phase 1: Operational Health and Readiness Probes

---

## 1. Overview of Health Endpoints

Module 1 implements two distinct health check endpoints designed for deployment monitoring, container readiness/liveness probes, and operational diagnostics:

1. **`GET /api/v1/health`** — Application Liveness Probe. Confirms that the FastAPI process is running and accepting HTTP requests. It does **not** test database connectivity.
2. **`GET /api/v1/health/database`** — Database Readiness Probe. Actively verifies end-to-end connectivity to the PostgreSQL instance via a lightweight `SELECT 1` query.

---

## 2. Endpoint Specifications

### 2.1. Application Health Check

* **Path**: `/api/v1/health`
* **HTTP Method**: `GET`
* **Authentication**: None (Public liveness probe)
* **Tags**: `Health`
* **Success Status Code**: `200 OK`

#### Response Schema (`HealthResponse`):
```json
{
  "status": "healthy",
  "application": "LandGov AI",
  "version": "0.1.0",
  "environment": "development",
  "timestamp": "2026-11-29T05:44:39.258254+00:00"
}
```

#### Field Descriptions:
- `status` (string): Always `"healthy"` when the application process is operational.
- `application` (string): Configured application name (`APP_NAME`).
- `version` (string): Application semantic version (`APP_VERSION`).
- `environment` (string): Active deployment environment (`APP_ENV`: `development`, `staging`, `production`, `testing`).
- `timestamp` (string): UTC timestamp of the probe in ISO-8601 format.

---

### 2.2. Database Health Check

* **Path**: `/api/v1/health/database`
* **HTTP Method**: `GET`
* **Authentication**: None (Operational diagnostic probe)
* **Tags**: `Health`
* **Success Status Code**: `200 OK`
* **Failure Status Code**: `503 Service Unavailable`

#### Success Response (`DatabaseHealthResponse` — HTTP 200 OK):
Returned when PostgreSQL is reachable and successfully executes `SELECT 1`:
```json
{
  "status": "connected",
  "database": "postgresql",
  "timestamp": "2026-11-29T05:44:39.258254+00:00"
}
```

#### Failure Response (`StandardErrorResponse` — HTTP 503 Service Unavailable):
Returned when PostgreSQL cannot be reached (e.g., service stopped, incorrect credentials, connection refused):
```json
{
  "error": {
    "code": "DATABASE_UNAVAILABLE",
    "message": "Database is not reachable.",
    "details": {},
    "timestamp": "2026-11-29T05:44:39.645505+00:00"
  }
}
```

---

## 3. Security & Anti-Leakage Invariants (RSK-005 Compliance)

In strict accordance with Phase 0 Security & Risk Assessment:
1. **No Credentials in Responses**: The database health endpoint never discloses connection strings, usernames, passwords, hosts, or port numbers.
2. **No Stack Traces**: Exceptions during database connection attempts are logged internally on the server but are completely sanitized from HTTP responses.
3. **No False Positives**: A `200 OK` on `/api/v1/health` never falsely implies that the database is healthy. The probes are strictly separated.

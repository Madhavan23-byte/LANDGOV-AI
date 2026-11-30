"""
LandGov AI — Shared Audit Trail Helper for Module 2 State Transitions.

Provides a single DRY utility wrapping Module 1's immutable AuditLogRepository
to record actor UUID, sanitized client IP (Postgres INET-safe), User-Agent,
before/after state snapshots, and human justifications across all Module 2
write, synthesis, adjudication, resolution, and supervisory approval endpoints.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/requirements_specification.md (NFR-M2-006)
    - Module 2 Phase 0: docs/module-2-phase-0/security_and_risk_assessment.md (Section 2.3, 4)
"""

import ipaddress
import uuid
from typing import Any, Dict, Optional

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories.audit_repo import AuditLogRepository


def extract_client_ip(request: Optional[Request]) -> Optional[str]:
    """Extract a PostgreSQL INET-compatible client IP address from the HTTP request."""
    if request is None:
        return None
    forwarded = request.headers.get("X-Forwarded-For")
    candidate = (
        forwarded.split(",")[0].strip()
        if forwarded
        else (request.client.host if request.client else None)
    )
    if not candidate:
        return None
    try:
        return str(ipaddress.ip_address(candidate))
    except ValueError:
        # e.g. ASGI test transport hostnames such as "testclient"
        return None


async def record_module2_audit_event(
    db: AsyncSession,
    *,
    action: str,
    target_entity: str,
    target_entity_id: uuid.UUID,
    actor_user_id: uuid.UUID,
    http_request: Optional[Request] = None,
    payload_before: Optional[Dict[str, Any]] = None,
    payload_after: Optional[Dict[str, Any]] = None,
) -> None:
    """Persist an append-only audit log entry within the caller's DB transaction."""
    audit_repo = AuditLogRepository(db)
    await audit_repo.log_event(
        action=action,
        target_entity=target_entity,
        target_entity_id=target_entity_id,
        actor_user_id=actor_user_id,
        ip_address=extract_client_ip(http_request),
        user_agent=http_request.headers.get("user-agent") if http_request else None,
        payload_before=payload_before,
        payload_after=payload_after,
    )

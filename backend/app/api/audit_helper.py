"""
LandGov AI — Shared Audit Trail Helper for Module 2 State Transitions.

Provides a single DRY utility wrapping Module 1's immutable AuditLogRepository
to record actor UUID, trusted-proxy-validated client IP (PostgreSQL INET-safe),
bounded User-Agent, sanitized before/after state snapshots, and human
justifications across all Module 2 write, synthesis, adjudication, resolution,
and supervisory approval endpoints.

References:
    - Module 2 Phase 0: docs/module-2-phase-0/requirements_specification.md (NFR-M2-006)
    - Module 2 Phase 0: docs/module-2-phase-0/security_and_risk_assessment.md (Section 2.3, 4)
"""

import ipaddress
import json
import uuid
from typing import Any, Dict, Iterable, List, Optional, Union

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.repositories.audit_repo import AuditLogRepository

MAX_AUDIT_ACTION_LEN = 64
MAX_AUDIT_TARGET_ENTITY_LEN = 64
MAX_AUDIT_USER_AGENT_LEN = 255
MAX_AUDIT_STRING_FIELD_LEN = 1000
MAX_AUDIT_PAYLOAD_BYTES = 16 * 1024  # 16 KB cap per before/after snapshot

SENSITIVE_AUDIT_KEYS = {
    "password",
    "hashed_password",
    "new_password",
    "current_password",
    "token",
    "access_token",
    "refresh_token",
    "secret",
    "secret_key",
    "authorization",
    "id_proof_value",
    "raw_id",
    "pan",
    "raw_pan",
    "pan_number",
    "aadhaar",
    "raw_aadhaar",
    "aadhaar_number",
}

IPAddressObj = Union[ipaddress.IPv4Address, ipaddress.IPv6Address]
IPNetworkObj = Union[ipaddress.IPv4Network, ipaddress.IPv6Network]


def _parse_ip(candidate: Optional[str]) -> Optional[IPAddressObj]:
    if not candidate:
        return None
    try:
        return ipaddress.ip_address(candidate.strip())
    except ValueError:
        return None


def _parse_trusted_networks(cidrs: Iterable[str]) -> List[IPNetworkObj]:
    networks: List[IPNetworkObj] = []
    for raw in cidrs:
        try:
            networks.append(ipaddress.ip_network(raw.strip(), strict=False))
        except ValueError:
            continue
    return networks


def _is_trusted_proxy(ip_obj: IPAddressObj, trusted_nets: List[IPNetworkObj]) -> bool:
    return any(ip_obj in net for net in trusted_nets)


def extract_client_ip(
    request: Optional[Request],
    *,
    trusted_proxy_cidrs: Optional[Iterable[str]] = None,
) -> Optional[str]:
    """
    Extract a PostgreSQL INET-compatible client IP under a strict trusted-proxy policy.

    X-Forwarded-For is honored ONLY when the immediate transport peer (request.client.host)
    belongs to TRUSTED_PROXY_CIDRS. When trusted, hops in X-Forwarded-For are walked
    right-to-left skipping trusted proxies to return the rightmost untrusted valid IP.
    Any malformed hop in X-Forwarded-For causes fallback to the direct peer IP so
    spoofed headers can never inject arbitrary values into forensic audit logs.
    """
    if request is None:
        return None

    peer_raw = request.client.host if request.client else None
    peer_ip = _parse_ip(peer_raw)
    if peer_ip is None:
        # Non-IP transport peer (e.g. unconfigured socket or raw "testclient") cannot act
        # as a trusted proxy and cannot be persisted into PostgreSQL INET.
        return None

    cidrs = (
        list(trusted_proxy_cidrs)
        if trusted_proxy_cidrs is not None
        else get_settings().TRUSTED_PROXY_CIDRS
    )
    trusted_nets = _parse_trusted_networks(cidrs)

    if not trusted_nets or not _is_trusted_proxy(peer_ip, trusted_nets):
        # Direct/untrusted connection: ignore client-supplied X-Forwarded-For completely
        return str(peer_ip)

    forwarded = request.headers.get("X-Forwarded-For") if request.headers else None
    if not forwarded:
        return str(peer_ip)

    hops = [h.strip() for h in forwarded.split(",") if h.strip()]
    if not hops:
        return str(peer_ip)

    parsed_hops: List[IPAddressObj] = []
    for hop in hops:
        hop_ip = _parse_ip(hop)
        if hop_ip is None:
            # Malformed/spoofed X-Forwarded-For entry -> refuse header and log peer IP
            return str(peer_ip)
        parsed_hops.append(hop_ip)

    # Walk right-to-left across proxy chain until we reach the first non-proxy client hop
    for hop_ip in reversed(parsed_hops):
        if not _is_trusted_proxy(hop_ip, trusted_nets):
            return str(hop_ip)

    # Every hop was a trusted proxy; return leftmost parsed hop
    return str(parsed_hops[0])


def sanitize_user_agent(user_agent: Optional[str]) -> Optional[str]:
    """Strip control characters and bound User-Agent to AuditLog.user_agent (255 chars)."""
    if not user_agent:
        return None
    cleaned = "".join(ch for ch in user_agent if ch.isprintable() and ch not in "\r\n\t")
    cleaned = cleaned.strip()
    if not cleaned:
        return None
    return cleaned[:MAX_AUDIT_USER_AGENT_LEN]


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, dict):
        sanitized: Dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if key_str.lower() in SENSITIVE_AUDIT_KEYS:
                sanitized[key_str] = "[REDACTED]"
            else:
                sanitized[key_str] = _sanitize_value(v)
        return sanitized
    if isinstance(value, list):
        return [_sanitize_value(item) for item in value[:100]]
    if isinstance(value, str):
        if len(value) > MAX_AUDIT_STRING_FIELD_LEN:
            return value[: MAX_AUDIT_STRING_FIELD_LEN - 13] + "...[TRUNCATED]"
        return value
    return value


def sanitize_audit_payload(
    payload: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Redact sensitive keys and enforce string/byte bounds on stored audit JSON."""
    if payload is None:
        return None
    sanitized = _sanitize_value(payload)
    encoded = json.dumps(sanitized, default=str, ensure_ascii=False).encode("utf-8")
    if len(encoded) <= MAX_AUDIT_PAYLOAD_BYTES:
        return sanitized
    return {
        "_truncated": True,
        "_reason": "payload_exceeded_max_audit_bytes",
        "_max_bytes": MAX_AUDIT_PAYLOAD_BYTES,
        "_original_bytes": len(encoded),
        "_keys": [str(k) for k in list(sanitized.keys())[:25]],
    }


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
    raw_ua = http_request.headers.get("user-agent") if http_request and http_request.headers else None
    await audit_repo.log_event(
        action=action.strip()[:MAX_AUDIT_ACTION_LEN],
        target_entity=target_entity.strip()[:MAX_AUDIT_TARGET_ENTITY_LEN],
        target_entity_id=target_entity_id,
        actor_user_id=actor_user_id,
        ip_address=extract_client_ip(http_request),
        user_agent=sanitize_user_agent(raw_ua),
        payload_before=sanitize_audit_payload(payload_before),
        payload_after=sanitize_audit_payload(payload_after),
    )

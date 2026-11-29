# LandGov AI — Reviewer Permissions & Role-Based Access Control
## Authorization Matrix, Attribution, and Security Safeguards

---

## 1. Role-Based Access Control (RBAC) Matrix

Access to review operations is restricted to authorized personnel in revenue governance:

| Role Identifier | Description | View Queue (`GET /reviews/queue`) | View Status (`GET /documents/{id}/review-status`) | Single Field Review (`POST .../review`) | Batch Review (`POST /reviews`) | Inline Patch (`PATCH .../verification`) |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| **ADMIN** | System administrator with full operational privileges. | Allowed | Allowed | Allowed | Allowed | Allowed |
| **REVENUE_OFFICER** | Tahsildar / Revenue Inspector authorized to certify and sign off land records. | Allowed | Allowed | Allowed | Allowed | Allowed |
| **REVIEWER** | Trained digitization operator verifying OCR extractions against scans. | Allowed | Allowed | Allowed | Allowed | Allowed |
| **AUDITOR** | Oversight / compliance auditor. | Denied (403) | Denied (403) | Denied (403) | Denied (403) | Denied (403) |
| **CITIZEN / OTHER** | General public or read-only users. | Denied (403) | Denied (403) | Denied (403) | Denied (403) | Denied (403) |

---

## 2. Enforcement Mechanism

Role validation is enforced at the domain service level (`ReviewService.verify_reviewer_permission`):

```python
AUTHORIZED_REVIEW_ROLES: Set[str] = {"ADMIN", "REVIEWER", "REVENUE_OFFICER"}

def verify_reviewer_permission(self, user: User, action: str = "review") -> None:
    role = (user.role or "").upper()
    if role not in AUTHORIZED_REVIEW_ROLES:
        logger.warning("Unauthorized review attempt: user '%s' with role '%s' denied action '%s'", user.username, role, action)
        raise PermissionDeniedError(
            role=role,
            action=action,
            message=f"User role '{role}' is not authorized to perform '{action}'. Required roles: REVIEWER, REVENUE_OFFICER, ADMIN.",
        )
```

When an unauthorized role attempts to access review endpoints, the system responds with `HTTP 403 Forbidden`:

```json
{
  "error": {
    "code": "PERMISSION_DENIED",
    "message": "User role 'AUDITOR' is not authorized to perform 'review'. Required roles: REVIEWER, REVENUE_OFFICER, ADMIN.",
    "details": {
      "role": "AUDITOR",
      "action": "review"
    },
    "timestamp": "2026-11-29T17:55:00.000000Z"
  }
}
```

---

## 3. Reviewer Attribution & Forensic Chain of Custody

For every review decision:
1. **Direct Attribution**: `ReviewRecord.reviewer_user_id` records the foreign key pointing to `users.id`.
2. **Reviewer Profile**: `ReviewRecord.reviewer` eagerly joins the user's `full_name`, `username`, and `department`.
3. **Forensic Audit Log**: Every review sign-off emits an immutable `AuditLog` entry recording `actor_user_id`, `ip_address`, `user_agent`, `payload_before`, and `payload_after`.

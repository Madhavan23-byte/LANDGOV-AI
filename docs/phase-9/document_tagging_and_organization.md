# Document Tagging and Organization Subsystem

## 1. Domain Model and Architectural Principles

The tagging subsystem enables administrative and revenue officers to organize documents into ad-hoc and institutional collections (e.g., `high_court_stay`, `disputed_boundary`, `urgent_acquisition`, `special_economic_zone`) without modifying original document files, OCR streams, or historical version snapshots.

### ORM Model: `DocumentTag` (`document_tags` table)

```python
class DocumentTag(Base):
    __tablename__ = "document_tags"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False
    )
    tag_name: Mapped[str] = mapped_column(String(64), nullable=False)
    created_by_user_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        Index("idx_document_tags_doc_id", "document_id"),
        Index("idx_document_tags_tag_name", "tag_name"),
        UniqueConstraint("document_id", "tag_name", name="uq_document_tags_doc_tag"),
    )
```

---

## 2. Tag Normalization & Idempotency Rules

1. **Case-Insensitive Lowercase Normalization**:
   All tags are stripped of leading/trailing whitespace and converted to lower case (`"Urgent "` -> `"urgent"`).
2. **Character Set Restrictions**:
   Tags must conform to Unicode-compliant alphanumeric characters, dashes, and underscores (`^[\w\s-]+$`) and must not exceed 50 characters.
3. **Idempotent Addition**:
   Attempting to add a tag that already exists on a document returns the existing tag without error or duplication (enforced by the `uq_document_tags_doc_tag` constraint).

---

## 3. Role-Based Access Control (RBAC)

Tagging operations enforce institutional accountability:

| Action | Allowed Roles | Disallowed Roles |
| :--- | :--- | :--- |
| **View Tags** (`GET /tags`, `GET /documents/{id}/tags`) | `ADMIN`, `REVENUE_OFFICER`, `REVIEWER`, `AUDITOR` | Deactivated Users (403) |
| **Add Tags** (`POST /documents/{id}/tags`) | `ADMIN`, `REVENUE_OFFICER`, `REVIEWER` | `AUDITOR` (403), Deactivated Users (403) |
| **Remove Tags** (`DELETE /documents/{id}/tags/{tag}`) | `ADMIN`, `REVENUE_OFFICER`, `REVIEWER` | `AUDITOR` (403), Deactivated Users (403) |

Compliance auditors are strictly read-only observers to prevent tampering with legal audit tags during investigations.

---

## 4. Immutable Audit Trail Integration

Every tag assignment and detachment creates an immutable entry in the `audit_logs` table:
- **`DOCUMENT_TAGGED`**: Records the actor user ID, document ID, timestamp, and the list of tags attached.
- **`DOCUMENT_UNTAGGED`**: Records the actor user ID, document ID, timestamp, and the specific tag detached.

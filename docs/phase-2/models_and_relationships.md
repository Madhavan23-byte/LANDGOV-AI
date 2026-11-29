# LandGov AI — SQLAlchemy 2.0 ORM Models & Relationships
## Module 1 | Phase 2: Object-Relational Mapping Architecture

---

## 1. Architectural Design of ORM Layer

The LandGov AI persistence tier is built using **SQLAlchemy 2.0 Declarative Mapping** with strict Python type annotations (`typing.Optional`, `typing.List`, `sqlalchemy.orm.Mapped`, and `sqlalchemy.orm.mapped_column`).

### Core Implementation Principles
1. **Fully Asynchronous Execution**: Configured for `asyncpg`. All relationship loaders avoid synchronous blocking queries by adopting `lazy="selectin"` for collections and related entities.
2. **Explicit UUID Keys**: UUID columns utilize `sqlalchemy.dialects.postgresql.UUID(as_uuid=True)` mapped to Python's standard `uuid.UUID` objects, defaulting to `uuid.uuid4`.
3. **Cascading Deletion Controls**:
   - `Document -> DocumentFile`: `cascade="all, delete-orphan"` (deleting a document purges child file artifact references).
   - `Document -> DocumentPage`: `cascade="all, delete-orphan"` (pages cannot exist without parent documents).
   - `DocumentPage -> OCRResult`: `cascade="all, delete-orphan"` (raw OCR output is page-bound).
   - `Document -> ReviewRecord`: `cascade="all, delete-orphan"`.
   - `Document -> VerifiedField`: `cascade="all, delete-orphan"`.
   - `User -> Document`: `ondelete="RESTRICT"` (a user with authored records cannot be accidentally purged).
   - `User -> AuditLog`: `ondelete="SET NULL"` (preserving the integrity of the audit trail even if user accounts are deregistered).

---

## 2. Entity-Relationship Overview

```mermaid
erDiagram
    users ||--o{ documents : uploads
    users ||--o{ review_records : reviews
    users ||--o{ document_versions : certifies
    users ||--o{ audit_logs : triggers
    document_sources ||--o{ documents : provides
    documents ||--o{ document_files : contains
    documents ||--o{ document_pages : decomposed_into
    documents ||--o{ processing_jobs : executes
    documents ||--o{ extracted_fields : extracts
    documents ||--o{ verified_fields : establishes
    documents ||--o{ review_records : verified_in
    documents ||--o{ document_versions : snapshots
    document_pages ||--o{ ocr_results : generates
    document_pages ||--o{ extracted_fields : sources
    review_records ||--o{ verified_fields : validates
    extracted_fields ||--o| verified_fields : corrects
```

---

## 3. ORM Model Directory Structure

The models are organized cleanly inside `backend/app/models/` and re-exported uniformly via `backend/app/models/__init__.py`:

```
backend/app/models/
├── __init__.py       # Consolidated domain entity exports
├── user.py           # User entity and RBAC roles
├── document.py       # Document, DocumentSource, and DocumentFile entities
├── page.py           # DocumentPage entity with IQA metrics
├── job.py            # ProcessingJob asynchronous lifecycle entity
├── ocr.py            # OCRResult entity with JSON token bounding boxes
├── field.py          # ExtractedField (machine) and VerifiedField (human) entities
├── review.py         # ReviewRecord and DocumentVersion snapshot entities
└── audit.py          # AuditLog append-only security entity
```

---

## 4. Key Entity Model Implementations

### 4.1 Strict Dual Field Architecture (`app/models/field.py`)

A cornerstone of LandGov AI is the absolute separation between raw machine extraction and human verification:

```python
class ExtractedField(Base):
    """Machine-extracted land record field with spatial coordinates and confidence."""
    __tablename__ = "extracted_fields"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    page_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("document_pages.id", ondelete="CASCADE"), nullable=False)
    field_key: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_field_value: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_score: Mapped[float] = mapped_column(Float, nullable=False)
    bounding_box: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    extractor_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")

class VerifiedField(Base):
    """Human-verified field reflecting authoritative administrative consensus."""
    __tablename__ = "verified_fields"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    extracted_field_id: Mapped[Optional[uuid.UUID]] = mapped_column(UUID(as_uuid=True), ForeignKey("extracted_fields.id", ondelete="SET NULL"), nullable=True)
    review_record_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("review_records.id", ondelete="CASCADE"), nullable=False)
    field_key: Mapped[str] = mapped_column(String(64), nullable=False)
    verified_value: Mapped[str] = mapped_column(Text, nullable=False)
    previous_value: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    is_altered_by_human: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
```

### 4.2 Document and Multi-Tier Files (`app/models/document.py`)

Distinguishes between original legal evidence and derived artifacts:

```python
class DocumentFile(Base):
    """Storage tracking for original archive and derived image artifacts."""
    __tablename__ = "document_files"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    document_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("documents.id", ondelete="CASCADE"), nullable=False)
    file_category: Mapped[str] = mapped_column(String(64), nullable=False)
    storage_path: Mapped[str] = mapped_column(String(512), nullable=False)
    sha256_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    file_size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    is_read_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
```

---

## 5. Repository Layer Architecture

To decouple raw database queries from business services, data access is encapsulated in asynchronous repository classes:

- **`BaseRepository[ModelType]`**: Provides generic async CRUD methods (`get_by_id`, `get_all`, `create`, `delete`).
- **`UserRepository`**: Extends base with `get_by_username` and `get_by_email`.
- **`DocumentSourceRepository`**: Provides `get_by_name` and `get_active_sources`.
- **`DocumentRepository`**: Implements `get_by_sha256` for instant duplicate detection and `filter_documents(document_type, processing_status, district, taluk, village)`.
- **`DocumentPageRepository`**: Lookups by document ID and sequential page number (`get_by_doc_and_number`, `get_pages_for_document`).
- **`ExtractedFieldRepository` & `VerifiedFieldRepository`**: Grouped and keyed field lookups (`get_by_document`, `get_by_key`).
- **`AuditLogRepository`**: Append-only event logging (`log_event`) and audit trail inspection (`get_by_target`, `get_by_actor`).

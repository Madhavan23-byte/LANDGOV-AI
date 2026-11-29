# LandGov AI — Storage Subsystem Architecture
## Module 1 | Phase 3: Physical Storage & Preservation Mechanics

---

## 1. Physical Storage Hierarchy

To prevent contamination of archival evidence by image enhancement, deskewing, or OCR caches, the filesystem is partitioned into strict functional tiers under `storage/`:

```
LandGov-AI/
├── storage/
│   ├── originals/      # Read-only archival vault (strictly untouched original files)
│   ├── temp/           # Ephemeral streaming buffers (cleaned up on finish or failure)
│   ├── derived/        # Preprocessed, deskewed, binarized images (Phase 4)
│   ├── thumbnails/     # Scaled down preview images for review interfaces (Phase 4)
│   └── archival/       # Historical zip/tar exports for institutional backup
```

### Git Exclusion
The entire content of `storage/` is strictly excluded from Git tracking via `.gitignore`:
```gitignore
storage/originals/*
storage/decomposed/*
storage/derived/*
storage/thumbnails/*
storage/archival/*
storage/temp/*
!storage/**/.gitkeep
```
This guarantees that confidential citizen land records and large binaries are never committed to version control.

---

## 2. Streaming Ingestion Pipeline

To defend against memory exhaustion (RSK-003) and partial uploads, ingestion operates via a chunked streaming pipeline:

```mermaid
sequenceDiagram
    autonumber
    actor Client
    participant FastAPI as API Layer (/api/v1/documents)
    participant Storage as StorageService
    participant Temp as storage/temp/
    participant DB as PostgreSQL
    participant Originals as storage/originals/

    Client->>FastAPI: POST multipart/form-data (file stream)
    FastAPI->>Storage: stream_upload_to_temp(file)
    Storage->>Temp: Open upload_{uuid}.tmp
    loop 64 KB Chunks
        Storage->>Storage: Verify magic bytes (chunk 1)
        Storage->>Storage: Update SHA-256 hasher
        Storage->>Storage: Check total_bytes <= 50 MB
        Storage->>Temp: Write chunk & fsync
    end
    Storage-->>FastAPI: Return temp_path, sha256, size, mime, ext
    FastAPI->>DB: Check SHA-256 duplicate
    alt Duplicate Detected
        FastAPI->>Temp: Delete upload_{uuid}.tmp
        FastAPI-->>Client: 409 Conflict
    else Unique Document
        FastAPI->>Storage: finalize_original_file(temp_path, doc_id, ext)
        Storage->>Originals: Move temp -> originals/{doc_id}.ext (Atomic)
        Storage->>Originals: Set Read-Only (chmod 0444)
        FastAPI->>DB: Insert Document + DocumentFile + AuditLog
        alt DB Insert Success
            FastAPI-->>Client: 201 Created (with download_url)
        else DB Insert Failure
            FastAPI->>Originals: Delete originals/{doc_id}.ext (Atomic Cleanup)
            FastAPI-->>Client: 500 Internal Error (Zero Orphans)
        end
    end
```

---

## 3. Atomic Promotion & Orphan Prevention

1. **Temporary File Isolation**: While data transfers across the network, bytes are staged at `storage/temp/upload_{temp_id}.tmp`.
2. **Atomic Move**: Once the SHA-256 digest is confirmed unique, `shutil.move` (or `os.replace`) promotes the file in a single atomic filesystem operation to `storage/originals/{document_id}.ext`.
3. **Rollback Resilience**: If a database connection drops, transaction fails, or server error occurs prior to transaction commit, the `upload_document` exception handler calls `storage.cleanup_file(final_path)`. This guarantees that partial or unindexed files never accumulate as orphaned storage waste.

---

## 4. Path Traversal & Internal Path Redaction

- **Path Traversal Guard**: Filenames received from multipart uploads are stripped of all directory delimiters and `..` tokens using `sanitize_filename()`.
- **Internal Storage Keys**: Physical files are keyed on disk strictly by generated UUIDv4: `storage/originals/{document_id}.ext`.
- **Boundary Verification**: The method `resolve_file_path(key)` resolves relative paths against `self.root` and raises `FileStorageError` if the resolved path escapes the storage root directory.
- **Redaction from API**: Client responses only receive the document UUID, sanitized `original_filename`, and an API endpoint URL (`/api/v1/documents/{id}/original`). The physical server path (e.g. `C:\Users\...\storage\originals\...`) is never serialized in API outputs.

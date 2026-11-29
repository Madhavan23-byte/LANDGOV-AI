# LandGov AI — Module 1 | Phase 9: Search & Document Organization

## 1. Executive Summary

Phase 9 establishes the unified search, discovery, and document organization layer for LandGov AI. Designed to fulfill **FR-015** (Full-Text and Metadata Search) and **FR-016** (Multi-Parameter Archival Filtering) from Phase 0, this module enables rapid, multi-lingual discovery across document metadata, raw OCR text streams, machine-extracted entities, and authoritative human-verified land records.

Crucially, Phase 9 enforces strict evidentiary tiering under Section 65B of the Indian Evidence Act: search results explicitly distinguish between certified human facts (`HUMAN_VERIFIED`), unreviewed machine extractions (`MACHINE_EXTRACTED`), raw OCR streams (`RAW_OCR`), and administrative metadata (`DOCUMENT_METADATA`). An unverified machine extraction is **never** presented as an authoritative legal fact.

---

## 2. Key Capabilities Implemented

1. **Multi-Lingual Full-Text Search**:
   - High-performance text search across English, Tamil (`தமிழ்`), and Hindi (`हिन्दी`) Unicode scripts.
   - Powered by PostgreSQL 16's `pg_trgm` GIN (Generalized Inverted Index) trigram indexes.
   - Eliminates language-specific stemmer degradation for Indic agglutinative inflections.

2. **Multi-Parameter Archival Filtering**:
   - Filter by administrative jurisdiction: Village (`கிராமம்`/`ग्राम`), Taluk, District, State.
   - Filter by land record identifiers: Survey/Subdivision Number (`142/2B`), Patta Number (`4521`).
   - Filter by parties: Pattadar / Landowner Name (`கே. செந்தில் நாதன்` / `रामकुमार सिंह`).
   - Filter by document properties: Revenue classification (`PATTA_CHITTA`), status (`VERIFIED`, `PENDING_REVIEW`), upload date ranges (`date_from`, `date_to`).

3. **Contextual Snippet Generation & Highlighting**:
   - In-database/service-layer extraction of matched terms with surrounding context window.
   - Case-preserving `<b>query</b>` highlighting across ASCII and Indic Unicode strings.

4. **Evidentiary Provenance Tiering & Strict Legal Mode**:
   - Every search hit delivers `matched_field_tier`, `is_verified` (boolean), `verified_value`, and confidence telemetry.
   - Optional `is_verified_only=true` query parameter strictly limits search discovery to human-certified verified fields.

5. **Prefix Autocomplete Search Suggestions (`/api/v1/search/suggestions`)**:
   - Real-time prefix suggestions for search bar typing across survey numbers, villages, owners, and tags.

6. **Organizational Document Collections & Tagging (`DocumentTag`)**:
   - Non-destructive tagging allowing dynamic grouping (e.g., `disputed`, `urgent`, `court_stay`, `high_priority`) without altering original files or version history.
   - System-wide tag registry and frequency count aggregation.

7. **Role-Based Access Control (RBAC) & Auditability**:
   - Tag creation and deletion restricted to `ADMIN`, `REVENUE_OFFICER`, and `REVIEWER` roles.
   - `AUDITOR` accounts have read-only access (403 Forbidden on tag mutation).
   - Inactive accounts are blocked across all search and discovery endpoints.
   - Every tag creation and deletion emits an immutable audit event (`DOCUMENT_TAGGED`, `DOCUMENT_UNTAGGED`) to `audit_logs`.

---

## 3. Directory Structure

```
LandGov-AI/
├── backend/
│   ├── app/
│   │   ├── api/
│   │   │   ├── deps.py                          # get_search_service dependency provider
│   │   │   └── v1/
│   │   │       ├── endpoints/
│   │   │       │   ├── search.py                # GET /search, GET /search/suggestions
│   │   │       │   └── tags.py                  # GET /tags, GET/POST/DELETE /documents/{id}/tags
│   │   │       └── router.py                    # Aggregated router mounting search & tags
│   │   ├── models/
│   │   │   ├── tag.py                           # DocumentTag ORM entity
│   │   │   └── document.py                      # Document with tags relationship
│   │   ├── repositories/
│   │   │   └── search_repo.py                   # SearchRepository, TagRepository, generate_snippet
│   │   ├── schemas/
│   │   │   └── search.py                        # Pydantic v2 SearchHit, SearchResponse, etc.
│   │   └── services/
│   │       └── search_service.py                # SearchService business orchestration & RBAC
│   ├── migrations/
│   │   └── versions/
│   │       └── e7b3910c5a21_create_document_tags_and_search_indexes.py
│   └── tests/
│       └── test_search_api.py                   # 14 integration tests covering search & tagging
└── docs/
    └── phase-9/
        ├── README.md                            # This overview
        ├── search_architecture_and_indexing.md  # Trigram indexes and query execution
        ├── multilingual_full_text_search.md     # Indic script handling & snippets
        ├── api_specification_and_examples.md    # REST contracts & request/response samples
        ├── document_tagging_and_organization.md # Tag models, lifecycles, and audit trail
        └── testing_and_performance_report.md    # Test matrix, benchmarks, and Ruff checks
```

---

## 4. Verification & Quality Gates

| Check | Tool / Command | Result |
| :--- | :--- | :--- |
| Database Migration | `alembic upgrade head` | **Success** (Revision `e7b3910c5a21`) |
| Phase 9 Tests | `pytest tests/test_search_api.py -v` | **14 / 14 Passed** (3.66s) |
| Full Test Suite | `pytest -v` | **164 / 164 Passed** (54.52s) |
| Linter Checks | `ruff check app tests` | **All checks passed!** (0 errors) |
| Formatter Checks | `ruff format --check app tests` | **88 files formatted cleanly** |
| Response Benchmark | `test_search_performance_benchmark` | **< 30 ms** (Sub-500ms FR-015 target) |

---

## 5. Next Steps

Phase 9 completes the Search and Document Organization subsystem. The repository is ready for Phase 10 review or deployment as directed by project leadership.

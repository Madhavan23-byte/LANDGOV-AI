# Frontend Architecture & Design Specification

## 1. Architectural Principles

The LandGov AI frontend is engineered around four core tenets:
1. **Evidentiary Integrity**: Separation of machine extractions from verified records is maintained visually across every component. Unverified data is styled in distinct amber/blue badges with explicit "(Unverified)" labels.
2. **Deterministic Role-Based State**: Client-side authentication uses institutional user profiles matching backend seeds (`ADMIN`, `REVENUE_OFFICER`, `REVIEWER`, `AUDITOR`). While the UI conditionally hides or disables restricted actions, the backend FastAPI interceptors remain strictly authoritative.
3. **Multi-Script Unicode Fidelity**: English, Tamil (`தமிழ்`), and Hindi (`हिन्दी`) text strings are rendered natively using modern font stacks (`Inter`, `Noto Sans Tamil`, `Noto Sans Devanagari`) without transliteration distortion or character escaping.
4. **Resilient Error Boundaries & Concurrency Handling**: Detects optimistic version conflicts (HTTP 409) during concurrent field reviews, prompting the reviewer to refresh without corrupting document state.

---

## 2. Component Hierarchy

```
App
├── LegalBanner (Statutory Disclaimer)
├── Navbar (Emblem, Database Health, User & Role Switcher)
└── Container (Responsive Flex Layout)
    ├── Sidebar (Navigation & Section 65B Info Box)
    └── Main Content Area
        ├── Dashboard
        │   ├── StatCard (Ingested, Pending, Verified, Rejected)
        │   ├── ReviewQueueSnapshot
        │   └── RecentScansSnapshot
        ├── UploadZone
        │   ├── DropTarget (File validation & Size check)
        │   ├── MetadataForm (Classification & File number)
        │   └── ProgressIndicator & SHA-256 Feedback
        ├── DocumentList
        │   ├── FilterBar (Type, Status, Quick Search)
        │   └── DocumentTable (Badges, Actions, Download)
        ├── DocumentDetail
        │   ├── HeroCard (Metadata, SHA-256, Integrity Check, TagManager)
        │   └── Tabs:
        │       ├── PageViewer (Decomposed vs Enhanced, Bboxes, IQA Telemetry)
        │       ├── ExtractedFields (Entity Cards, Conf Score)
        │       ├── VerifiedFields (Certified Human Values, Section 65B)
        │       ├── OCRStream (Raw Multi-lingual text stream, Copy button)
        │       └── VersionHistory (DocumentVersion & ReviewHistory snapshots)
        ├── ReviewQueueView
        │   ├── QueueFilterBar (Status, Type, Priority)
        │   └── QueueCards (Document title, unreviewed count, avg conf)
        ├── ReviewWorkflowView (Split-Pane Interface)
        │   ├── Left Pane: PageViewer with Active Bbox Zoom
        │   └── Right Pane:
        │       ├── CompletionProgressBar
        │       ├── FieldDecisionCard (Approve, Correct, Reject, Flag, Unreadable)
        │       └── EntitiesChecklist (Checkmark tracking)
        ├── SearchView
        │   ├── AutocompleteSearchBar (Prefix suggestions)
        │   ├── AdvancedFilterDrawer (Survey, Patta, Village, Owner, Strict Mode)
        │   └── SearchResultsList (Evidentiary tier badges, <b>highlighted</b> snippets)
        └── TagsView
            └── SystemTagsGrid (Usage counts & click-to-filter)
```

---

## 3. Design System & Theme Configuration

The styling system uses Tailwind CSS extended with custom institutional color ramps:
- **`gov-navy` (`#0f172a`)**: Primary navigation headers, dark elevation surfaces.
- **`gov-blue` (`#1e3a8a`)**: Institutional links, primary document classification badges.
- **`brand-green` (`#16a34a`)**: Verified status indicators, successful cryptographic integrity checks.
- **`amber` (`#b45309`)**: Pending reviews, low-confidence warning indicators, statutory disclaimer banner.
- **`rose` (`#e11d48`)**: Rejected records, defective scans, deletion triggers.

Typography relies on `Inter` with fallbacks to system fonts, ensuring crisp legibility for complex alphanumeric land designations (e.g., `142/2B1`, `0.45.0 Hectares`).

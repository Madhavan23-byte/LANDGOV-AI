# Search and Document Organization API Specification

## 1. `GET /api/v1/search`

Multi-criteria discovery across document metadata, structured entities, and OCR full-text matching Phase 0 Section 5.1.

### Query Parameters

| Parameter | Type | Required | Default | Description |
| :--- | :--- | :--- | :--- | :--- |
| `q` | `string` | No | `None` | Full-text query string (English, Tamil, Hindi) |
| `survey_no` | `string` | No | `None` | Filter by survey/subdivision number |
| `patta_no` | `string` | No | `None` | Filter by revenue patta number |
| `village` | `string` | No | `None` | Filter by revenue village name |
| `taluk` | `string` | No | `None` | Filter by revenue taluk name |
| `district` | `string` | No | `None` | Filter by revenue district name |
| `state` | `string` | No | `None` | Filter by state jurisdiction |
| `owner_name` | `string` | No | `None` | Filter by Pattadar or landowner name |
| `status` | `string` | No | `None` | Document status (e.g., `VERIFIED`, `PENDING_REVIEW`) |
| `document_type` | `string` | No | `None` | Record classification (e.g., `PATTA_CHITTA`) |
| `source_id` | `UUID` | No | `None` | Institutional document source UUID |
| `date_from` | `datetime`| No | `None` | Uploaded on or after ISO-8601 timestamp |
| `date_to` | `datetime`| No | `None` | Uploaded on or before ISO-8601 timestamp |
| `tag` | `string` | No | `None` | Filter by organizational tag (e.g., `disputed`) |
| `is_verified_only`| `bool` | No | `false`| Strict legal mode: restrict to human-verified facts |
| `sort_by` | `string` | No | `relevance`| `relevance`, `created_at_desc`, `created_at_asc`, `filename_asc`, `filename_desc` |
| `page` | `int` | No | `1` | 1-indexed page number |
| `page_size` | `int` | No | `20` | Items per page (min 1, max 100) |

### Example Request
```http
GET /api/v1/search?q=142/2B&village=சேலையூர் HTTP/1.1
Host: api.landgov.internal
X-User-Id: 58e390c5-555e-4bca-8608-8e68449cfa3d
```

### Example Response (`200 OK`)
```json
{
  "query": "142/2B",
  "total_hits": 1,
  "page": 1,
  "page_size": 20,
  "total_pages": 1,
  "hits": [
    {
      "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
      "file_number": "TN-REV-2023-0091",
      "original_filename": "patta_chitta_selaiyur_142.pdf",
      "document_type": "PATTA_CHITTA",
      "processing_status": "VERIFIED",
      "matched_field": "SURVEY_NUMBER",
      "matched_value": "142/2B",
      "matched_field_tier": "HUMAN_VERIFIED",
      "is_verified": true,
      "verified_value": "142/2B",
      "source_page": 1,
      "confidence_score": 100.0,
      "text_snippet": "...கிராமம் சேலையூர் புல எண் <b>142/2B</b> நில உடைமையாளர்...",
      "score": 150.0,
      "created_at": "2026-11-29T10:00:00Z",
      "tags": ["disputed", "priority"]
    }
  ],
  "filters_applied": {
    "q": "142/2B",
    "village": "சேலையூர்",
    "sort_by": "relevance"
  }
}
```

---

## 2. `GET /api/v1/search/suggestions`

Prefix autocomplete for real-time search suggestions.

### Query Parameters
- `q` or `prefix`: Search prefix string (min length 1).
- `limit`: Maximum suggestions to return (default: 10, max: 50).

### Example Response (`200 OK`)
```json
{
  "query": "14",
  "suggestions": [
    {
      "text": "142/2B",
      "category": "SURVEY_NUMBER",
      "document_count": 3
    },
    {
      "text": "141",
      "category": "SURVEY_NUMBER",
      "document_count": 1
    }
  ]
}
```

---

## 3. Document Tagging Endpoints

### 3.1. `GET /api/v1/tags`
Retrieve all distinct tags in the system with document frequency tallies.

```json
{
  "total_distinct_tags": 3,
  "tags": [
    { "tag_name": "priority", "usage_count": 14 },
    { "tag_name": "disputed", "usage_count": 5 },
    { "tag_name": "court_stay", "usage_count": 2 }
  ]
}
```

### 3.2. `GET /api/v1/documents/{document_id}/tags`
Retrieve all tags assigned to a specific document.

```json
{
  "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "total_tags": 2,
  "tags": ["disputed", "priority"]
}
```

### 3.3. `POST /api/v1/documents/{document_id}/tags`
Attach one or more tags to a document idempotently. Requires `ADMIN`, `REVENUE_OFFICER`, or `REVIEWER` role.

#### Request Body
```json
{
  "tags": ["high_court_stay", "verified_2026"]
}
```

#### Response (`201 Created`)
```json
{
  "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "total_tags": 4,
  "tags": ["disputed", "high_court_stay", "priority", "verified_2026"]
}
```

### 3.4. `DELETE /api/v1/documents/{document_id}/tags/{tag_name}`
Detach an organizational tag from a document.

#### Response (`200 OK`)
```json
{
  "document_id": "7c9e6679-7425-40de-944b-e07fc1f90ae7",
  "total_tags": 3,
  "tags": ["disputed", "priority", "verified_2026"]
}
```

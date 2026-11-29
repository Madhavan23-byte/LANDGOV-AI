# LandGov AI — OCR API Specification & Data Persistence

### Overview

Module 1 Phase 6 exposes REST endpoints for single-page and document-level OCR execution, status inspection, and result retrieval. All raw OCR records are persisted in PostgreSQL with strict evidentiary controls, maintaining complete separation between raw machine readings and verified legal data.

---

### REST API Endpoints

#### 1. Engine Telemetry
`GET /api/v1/ocr/status`

Returns active engine metadata, host availability, installed language packs, and threshold settings.

**Response (HTTP 200)**:
```json
{
  "engine_name": "TESSERACT_SIMULATED",
  "is_available": true,
  "version": "5.3.4-simulated",
  "available_languages": ["eng", "tam", "hin", "eng+tam", "eng+hin"],
  "confidence_threshold": 70.0
}
```

---

#### 2. Single-Page OCR Extraction
`POST /api/v1/documents/{document_id}/pages/{page_number}/ocr`

Triggers OCR extraction on a single decomposed or enhanced page.

**Request Body**:
```json
{
  "language": "tam",
  "psm": 3,
  "source_image_mode": "AUTO",
  "force_reprocess": false
}
```

**Response (HTTP 200)**:
```json
{
  "id": "e47d2f9b-6b83-4a6c-9473-b731e847c130",
  "page_id": "71384042-32eb-4c74-9ae3-f14d8ff2bc18",
  "document_id": "9592f6b7-a3a2-4a0b-9df0-7d12f386d39e",
  "page_number": 1,
  "ocr_engine": "TESSERACT_SIMULATED",
  "ocr_engine_version": "5.3.4-simulated",
  "language": "tam",
  "extracted_raw_text": "தமிழ்நாடு அரசு வருவாய்த்துறை\nபட்டா எண்: 142/5\nநில உரிமைப் பதிவு\nசர்வே எண் 123/4B",
  "transliterated_text": "tamiḻnāṭu aracu varuvāyttuṟai paṭṭā eṇ: 142/5 nila urimaip pativu carvē eṇ 123/4B",
  "average_confidence": 89.6,
  "token_count": 9,
  "token_bounding_boxes": [
    {
      "token": "தமிழ்நாடு",
      "bbox": [50, 60, 95, 30],
      "confidence": 92.5,
      "line_num": 1,
      "block_num": 1,
      "par_num": 1,
      "word_num": 1
    }
  ],
  "is_empty_or_unreadable": false,
  "source_image_used": "ENHANCED",
  "is_verified": false,
  "processed_at": "2026-11-29T13:28:10.124581Z"
}
```

---

#### 3. Batch Document OCR Extraction
`POST /api/v1/documents/{document_id}/ocr`

Processes all decomposed pages of the document in sequence, updates `ProcessingJob` status, and marks `Document.processing_status = OCR_COMPLETED`.

**Request Body**:
```json
{
  "language": "eng",
  "psm": 3,
  "source_image_mode": "AUTO",
  "force_reprocess": false
}
```

**Response (HTTP 200)**:
```json
{
  "document_id": "9592f6b7-a3a2-4a0b-9df0-7d12f386d39e",
  "job_id": "8431e7c5-2371-4770-b74c-47db6a4be862",
  "total_pages_processed": 2,
  "average_confidence": 91.2,
  "language": "eng",
  "pages": [...]
}
```

---

#### 4. Document OCR Results Retrieval
`GET /api/v1/documents/{document_id}/ocr`

Returns all stored OCR page results for the specified document ordered by `page_number` ascending.

---

#### 5. Page OCR Result Retrieval
`GET /api/v1/documents/{document_id}/pages/{page_number}/ocr`

Returns the latest OCR extraction outcome for a specific page.

---

### Database Persistence & Schema Isolation

```
                               +----------------------------+
                               |         documents          |
                               +----------------------------+
                                             |
                                             | 1:N
                                             v
                               +----------------------------+
                               |       document_pages       |
                               +----------------------------+
                                             |
               +-----------------------------+-----------------------------+
               | 1:1                                                       | 1:N
               v                                                           v
+----------------------------+                               +----------------------------+
|        ocr_results         |                               |      extracted_fields      |
|----------------------------|                               |----------------------------|
| id: UUID (PK)              |                               | id: UUID (PK)              |
| page_id: UUID (FK)         |                               | document_id: UUID (FK)     |
| ocr_engine: VARCHAR(32)    |                               | field_name: VARCHAR(64)    |
| ocr_engine_version: VARCHAR|                               | field_value: TEXT          |
| extracted_raw_text: TEXT   |                               | confidence_score: FLOAT    |
| token_bounding_boxes: JSONB|                               | is_verified: BOOLEAN       |
| average_confidence: FLOAT  |                               +----------------------------+
| is_empty_or_unreadable: BOOL                                             |
| source_image_used: VARCHAR |                                             | (Review / Verify)
| is_verified: FALSE (FIXED) |                                             v
| transliterated_text: TEXT  |                               +----------------------------+
+----------------------------+                               |      verified_fields       |
                                                             |----------------------------|
                                                             | verified_value: TEXT       |
                                                             | verified_by_user_id: UUID  |
                                                             +----------------------------+
```

#### Evidentiary Principles
1. **Mandatory Disclaimer (`is_verified = False`)**: Machine OCR output is strictly classified as unverified raw observations. It can never be treated as legal truth without downstream validation.
2. **Isolation from Fields**: `ocr_results` are persisted in their dedicated table. Phase 7 field extraction copies selected data to `extracted_fields`, leaving `ocr_results` immutable.
3. **Forensic Audit Logging**: Every OCR run creates an immutable entry in `audit_logs`:
   - `action: "OCR_PROCESSED"`
   - `target_entity: "documents"`
   - `target_entity_id: document_id`
   - `payload_after: { page_number, engine, language, confidence, source_image_used, token_count }`
4. **Repeat Request Idempotency**:
   - When `force_reprocess = False`, repeat requests return the existing record immediately without re-running engine operations.
   - When `force_reprocess = True`, previous OCR results for that page are cleanly deleted and re-generated, and the audit log records the replacement event.

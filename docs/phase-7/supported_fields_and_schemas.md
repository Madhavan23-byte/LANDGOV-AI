# LandGov AI — Supported Fields & Schemas

### Overview

Module 1 Phase 7 extracts domain-specific land governance entities defined in the Phase 0 architecture. Each extracted field is assigned a standardized uppercase `field_key`, raw character sequence, normalized representation, empirical confidence score, spatial bounding box coordinates, and extraction provenance.

---

### Field Dictionary & Categorization

#### 1. Parcel Identifiers (`category: PARCEL_IDENTIFIER`)

| Field Key | Type | Description | Sample Raw Value | Sample Normalized Value |
| :--- | :--- | :--- | :--- | :--- |
| `SURVEY_SUBDIVISION` | String | Full composite survey and subdivision notation | `"142/5A"`, `"198/4"`, `"१२४/२"` | `"142/5A"`, `"124/2"` |
| `SURVEY_NUMBER` | String / Int | Primary cadastral survey number | `"142"`, `"198"`, `"१२४"` | `"142"`, `"124"` |
| `SUBDIVISION` | String | Land parcel subdivision letter/number | `"5A"`, `"4"`, `"2B"` | `"5A"`, `"4"`, `"2B"` |
| `PATTA_NUMBER` | String | Revenue revenue passbook / khata number | `"142/5"`, `"784"`, `"४५"` | `"142/5"`, `"784"`, `"45"` |
| `ULPIN` | String | Unique Land Parcel Identification Number (14-char) | `"27A1B2C3D4E5F6"` | `"27A1B2C3D4E5F6"` |

---

#### 2. Administrative Jurisdictions (`category: ADMINISTRATIVE_JURISDICTION`)

| Field Key | Type | Description | Supported Scripts | Sample Normalized Value |
| :--- | :--- | :--- | :--- | :--- |
| `STATE` | String | Indian State or Union Territory | English, Tamil, Hindi | `"Tamil Nadu"`, `"தமிழ்நாடு"`, `"उत्तर प्रदेश"` |
| `DISTRICT` | String | Revenue administrative district | English, Tamil, Hindi | `"Chengalpattu"`, `"காஞ்சிபுரம்"`, `"लखनऊ"` |
| `TALUK` | String | Taluk or Tehsil subdivision | English, Tamil, Hindi | `"Tambaram"`, `"செங்கல்பட்டு"`, `"सदर"` |
| `VILLAGE` | String | Revenue village or Gram Panchayat | English, Tamil, Hindi | `"Sholinganallur"`, `"சிறுசேரி"`, `"रामपुर"` |

---

#### 3. Landholder & Party Details (`category: PARTY_DETAILS`)

| Field Key | Type | Description | Sample Raw Value | Sample Normalized Value |
| :--- | :--- | :--- | :--- | :--- |
| `PATTADAR_NAME` | String | Primary registered landowner / pattadar | `"Sundaram K"`, `"முனுசாமி"`, `"रमेश कुमार"` | `"Sundaram K"`, `"முனுசாமி"`, `"रमेश कुमार"` |
| `FATHER_HUSBAND_NAME`| String | Father, husband, or parent name | `"Muthusamy"`, `"கந்தசாமி"`, `"श्याम लाल"` | `"Muthusamy"`, `"கந்தசாமி"`, `"श्याम लाल"` |
| `RELATIONSHIP_TYPE` | String | Legal relationship indicator | `"S/o"`, `"த/பெ"`, `"க/பெ"`, `"पिता"` | `"SON_OF"`, `"FATHER"`, `"HUSBAND"` |

---

#### 4. Land Measurement & Extent (`category: LAND_MEASUREMENT`)

| Field Key | Type | Description | Sample Raw Value | Sample Normalized Value |
| :--- | :--- | :--- | :--- | :--- |
| `LAND_EXTENT` | Float | Calculated decimal area value | `"2.4"`, `"0.45"`, `"2400.0"` | `2.40`, `0.45`, `2400.0` |
| `MEASUREMENT_UNIT` | Enum | Standardized measurement unit | `"Acres"`, `"Hectares"`, `"Sq.Ft"` | `"ACRES"`, `"HECTARES"`, `"SQUARE_FEET"` |
| `EXTENT_RAW` | String | Unmodified textual area statement | `"2 Acres 40 Cents"`, `"0.45.0 ஹெக்"` | `"2 Acres 40 Cents"` |

**Supported Canonical Units**:
- **Metric**: `HECTARES`, `ARES`, `SQUARE_METERS`
- **Imperial / Traditional Indian**: `ACRES`, `CENTS`, `GROUNDS`, `GUNTHA`, `BIGHA`, `BISWA`, `SQUARE_FEET`

---

#### 5. Document Dates & Metadata (`category: DOCUMENT_METADATA`)

| Field Key | Type | Description | Sample Raw Value | Sample Normalized Value |
| :--- | :--- | :--- | :--- | :--- |
| `REGISTRATION_DATE` | Date | Sub-Registrar Office deed execution date | `"15/08/2023"`, `"12-04-2022"` | `"2023-08-15"`, `"2022-04-12"` |
| `ISSUE_DATE` | Date | Revenue official certificate issue date | `"15/08/2023"` | `"2023-08-15"` |
| `DOCUMENT_DATE` | Date | Fallback generic document date | `"2023-08-15"` | `"2023-08-15"` |

All dates are normalized to ISO 8601 (`YYYY-MM-DD`). Invalid dates (such as month > 12, day > 31, or year < 1850) are rejected without hallucinating fallback values.

---

#### 6. Boundary Descriptions (`category: BOUNDARY_DESCRIPTION`)

| Field Key | Type | Description | Sample Evidence Snippet |
| :--- | :--- | :--- | :--- |
| `BOUNDARY_NORTH` | String | Northern parcel boundary | `"North by: Public Road"` |
| `BOUNDARY_SOUTH` | String | Southern parcel boundary | `"South by: Survey No. 199"` |
| `BOUNDARY_EAST` | String | Eastern parcel boundary | `"East by: Land belonging to Raman"` |
| `BOUNDARY_WEST` | String | Western parcel boundary | `"West by: Drainage Channel"` |

---

### Pydantic v2 Schema Representations

#### `ExtractedFieldResponse`
```json
{
  "id": "8c799437-71a6-43a8-9eb5-e0a4001613a4",
  "document_id": "7fdae1a6-400a-47fd-bd4c-da616fc483f0",
  "page_id": "9d12f3f6-1573-41b1-b025-9a27f5aa5c86",
  "page_number": 1,
  "field_key": "SURVEY_NUMBER",
  "raw_value": "142",
  "normalized_value": "142",
  "confidence_score": 93.8,
  "bounding_box": [50, 230, 260, 26],
  "evidence_text": "Survey Number: 142/5A",
  "extraction_method": "COMPOSITE_SPLIT",
  "extractor_version": "1.0.0",
  "is_verified": false,
  "verified_value": null,
  "extracted_at": "2026-11-29T13:58:00.123456Z"
}
```

#### `DocumentFieldsResponse` (Phase 0 Section 4.1 Specification)
```json
{
  "document_id": "7fdae1a6-400a-47fd-bd4c-da616fc483f0",
  "total_fields": 12,
  "fields": [...]
}
```

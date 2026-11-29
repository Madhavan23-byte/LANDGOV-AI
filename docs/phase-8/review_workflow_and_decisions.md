# LandGov AI — Human Review Decisions & Candidate Comparison
## Field-Level Decision Model and Extraction Conflict Preservation

---

## 1. Field-Level Review Decisions

During verification, reviewers inspect machine-extracted fields alongside high-resolution page rasters and bounding-box coordinates. Reviewers can submit five discrete decisions per field:

| Decision | Enum Identifier | Action on `VerifiedField` | `is_altered_by_human` | Evidentiary Description |
| :--- | :--- | :--- | :--- | :--- |
| **Approve** | `APPROVE` / `ACCEPTED` | Created / Updated | `False` | Reviewer confirms that the machine-extracted raw value is 100% accurate. `verified_value` is set to raw value. |
| **Correct** | `CORRECT` / `MODIFIED` | Created / Updated | `True` | Reviewer supplies a corrected string (e.g. correcting OCR character misreads like 'B' misread as '8'). `previous_value` stores the original raw value. |
| **Reject** | `REJECT` / `REJECTED` | Deleted / Omitted | N/A | Reviewer rejects the field as hallucinated or non-existent. **Never appears as verified.** |
| **Flag for Clarification** | `FLAG_FOR_CLARIFICATION` / `FLAGGED` | Deleted / Omitted | N/A | Reviewer flags the field for senior revenue officer review or physical record retrieval. Not verified. |
| **Mark as Unreadable** | `MARK_AS_UNREADABLE` / `UNREADABLE` | Deleted / Omitted | N/A | Field text is physically illegible, torn, stained, or obliterated on the source document. Not verified. |

---

## 2. Preserving Conflicting Extraction Candidates

A critical requirement in land record digitization is avoiding premature information loss through naive confidence deduplication. 

In Phase 7, when multiple extractors or multiple pattern matches extract conflicting candidate values for the same field key (for instance, a composite survey split yielding `142/2A` vs. an alternate pattern extracting `142`), the system:

1. Designates the candidate with the highest empirical confidence score as the primary candidate.
2. Captures all competing candidate entities with differing values into `alternative_candidates`.
3. Persists the alternative candidates in the `ExtractedField.bounding_box` JSON dictionary under `"alternative_candidates"`.
4. Exposes all alternative candidates in the `FieldReviewDetail` schema:

```json
{
  "extracted_field_id": "e2a05051-93fc-4e60-82c7-8676e254ba52",
  "field_key": "SURVEY_NUMBER",
  "raw_value": "142/2A",
  "confidence_score": 96.5,
  "bounding_box": [420, 810, 50, 32],
  "alternative_candidates": [
    {
      "raw_value": "142",
      "normalized_value": "142",
      "confidence_score": 82.0,
      "bounding_box": [420, 810, 30, 32],
      "extraction_method": "STANDALONE_SURVEY_REGEX",
      "evidence_text": "Survey No: 142"
    }
  ]
}
```

Reviewers in the verification UI can compare alternative candidates with a single click, selecting an alternate candidate or typing a custom correction.

---

## 3. Preserving Raw Data Immutability

Under Section 65B of the Indian Evidence Act (admissibility of electronic records), digital reproductions must prove that source electronic records were not tampered with.

```
+-----------------------------------------------------------------------------------+
|                            EVIDENTIARY SEGREGATION                                 |
+-----------------------------------------------------------------------------------+
|  Original Physical Document  -> storage/originals/{doc_id}.pdf   (SHA-256 Locked)|
|  Decomposed Raster Page      -> storage/decomposed/{doc_id}_p1.png (Read-Only)    |
|  Raw Machine OCR Output      -> ocr_results table                (Raw text & bboxes)
|  Raw Machine Extractions     -> extracted_fields table           (is_verified=False)|
|                                                                                   |
|                                [ HUMAN REVIEW GATE ]                              |
|                                                                                   |
|  Formal Human Review Record  -> review_records table             (Attribution)    |
|  Authoritative Title Record  -> verified_fields table            (is_verified=True)|
|  Immutable State Snapshot    -> document_versions table          (Version history)|
|  Append-Only Audit Trail     -> audit_logs table                 (Forensic log)   |
+-----------------------------------------------------------------------------------+
```

Neither human correction, rejection, nor approval ever modifies `ExtractedField.raw_field_value`, `OCRResult`, or the stored file bytes.

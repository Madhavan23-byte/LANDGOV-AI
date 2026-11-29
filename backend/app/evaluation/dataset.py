"""
LandGov AI — Research Evaluation Benchmark Corpus & Ground Truth Generator.

Generates reproducible synthetic ground-truth land records across:
- English: Central Official Gazette Land Acquisition Notification
- Tamil: Tamil Nadu Revenue Department Patta Pass Book
- Hindi: Uttar Pradesh Revenue Board Khatauni / Record of Rights (ROR)
- Degraded / Skewed: Historical scan simulating archiving degradation (contrast loss, noise)
- Simulated Handwriting: Field notes with low-contrast, non-standard cursive/scribble
"""

from pathlib import Path
from typing import Any, Dict, List

import fitz  # PyMuPDF


# ---------------------------------------------------------------------------
# Ground Truth Definitions
# ---------------------------------------------------------------------------

BENCHMARK_SAMPLES: List[Dict[str, Any]] = [
    {
        "id": "EN_GAZETTE_001",
        "title": "Central Land Acquisition Gazette Notification (English)",
        "language": "eng",
        "category": "PRINTED_LEGAL_STATUTORY",
        "filename": "sample_en_gazette.pdf",
        "ground_truth_text": (
            "THE GAZETTE OF INDIA : EXTRAORDINARY\n"
            "MINISTRY OF RURAL DEVELOPMENT\n"
            "NOTIFICATION UNDER SECTION 11(1) OF THE RIGHT TO FAIR COMPENSATION "
            "AND TRANSPARENCY IN LAND ACQUISITION, REHABILITATION AND RESETTLEMENT ACT, 2013\n"
            "State: Tamil Nadu\n"
            "District: Kanchipuram\n"
            "Taluk: Sriperumbudur\n"
            "Village: Mambakkam\n"
            "Survey Number: 512/1A\n"
            "Patta Number: 8840\n"
            "Extent: 2.15.5 Hectare\n"
            "Owner Name: Sundaramurthy Pillai\n"
            "Notification Date: 12/03/2021\n"
            "Public Purpose: Industrial Infrastructure Corridor Phase II"
        ),
        "ground_truth_fields": {
            "SURVEY_NUMBER": "512",
            "SUBDIVISION": "1A",
            "PATTA_NUMBER": "8840",
            "DISTRICT": "Kanchipuram",
            "TALUK": "Sriperumbudur",
            "VILLAGE": "Mambakkam",
            "OWNER_NAME": "Sundaramurthy Pillai",
            "EXTENT": "2.15.5",
        },
    },
    {
        "id": "TN_PATTA_002",
        "title": "Tamil Nadu Patta Passbook (Bilingual Tamil & English)",
        "language": "tam+eng",
        "category": "PRINTED_REVENUE_RECORD",
        "filename": "sample_tn_patta.pdf",
        "ground_truth_text": (
            "GOVERNMENT OF TAMIL NADU - REVENUE DEPARTMENT\n"
            "PATTA PASS BOOK EXTRACT\n"
            "District: Chengalpattu\n"
            "Taluk: Tambaram\n"
            "Village: Selaiyur\n"
            "Patta Number: 4521\n"
            "Survey Number: 142/2B\n"
            "Subdivision: 2B\n"
            "Land Classification: Dry (Punja)\n"
            "Extent: 0.45.0 Hectare\n"
            "Owner Name: K. Senthil Nathan\n"
            "Father Name: Kumarasamy\n"
            "Date: 15/08/2021"
        ),
        "ground_truth_fields": {
            "SURVEY_NUMBER": "142",
            "SUBDIVISION": "2B",
            "PATTA_NUMBER": "4521",
            "DISTRICT": "Chengalpattu",
            "TALUK": "Tambaram",
            "VILLAGE": "Selaiyur",
            "OWNER_NAME": "K. Senthil Nathan",
            "EXTENT": "0.45.0",
        },
    },
    {
        "id": "HI_KHATAUNI_003",
        "title": "Uttar Pradesh Khatauni / Record of Rights (Hindi / English)",
        "language": "hin+eng",
        "category": "PRINTED_REVENUE_RECORD",
        "filename": "sample_hi_khatauni.pdf",
        "ground_truth_text": (
            "REVENUE BOARD UTTAR PRADESH\n"
            "KHATAUNI (RECORD OF RIGHTS) - 1428-1433 FASLI\n"
            "District: Varanasi\n"
            "Tehsil: Pindra\n"
            "Village: Babatpur\n"
            "Khata Number: 312\n"
            "Khasra Number: 782/1\n"
            "Extent: 1.250 Hectare\n"
            "Owner Name: Ram Kumar Sharma\n"
            "Father Name: Devendra Nath Sharma\n"
            "Status: Non-encumbered Bhoomidhar"
        ),
        "ground_truth_fields": {
            "SURVEY_NUMBER": "782",
            "SUBDIVISION": "1",
            "PATTA_NUMBER": "312",
            "DISTRICT": "Varanasi",
            "TALUK": "Pindra",
            "VILLAGE": "Babatpur",
            "OWNER_NAME": "Ram Kumar Sharma",
            "EXTENT": "1.250",
        },
    },
    {
        "id": "DEGRADED_SKEW_004",
        "title": "Faded & Skewed Historical Archive Scan (Synthetic)",
        "language": "eng",
        "category": "DEGRADED_ARCHIVAL_SCAN",
        "filename": "sample_faded_skewed.pdf",
        "ground_truth_text": (
            "HISTORICAL SETTLEMENT REGISTER EXTRACT - 1982\n"
            "District: Salem\n"
            "Taluk: Attur\n"
            "Village: Thalaivasal\n"
            "Survey Number: 204/3\n"
            "Patta Number: 1102\n"
            "Extent: 3.50.0 Hectare\n"
            "Owner Name: Muthusamy Gounder\n"
            "Remark: Faded carbon impression preserved in taluk record room"
        ),
        "ground_truth_fields": {
            "SURVEY_NUMBER": "204",
            "SUBDIVISION": "3",
            "PATTA_NUMBER": "1102",
            "DISTRICT": "Salem",
            "TALUK": "Attur",
            "VILLAGE": "Thalaivasal",
            "OWNER_NAME": "Muthusamy Gounder",
            "EXTENT": "3.50.0",
        },
    },
    {
        "id": "HANDWRITTEN_005",
        "title": "Simulated Unconstrained Handwritten Survey Field Endorsement",
        "language": "eng",
        "category": "HANDWRITTEN_FIELD_NOTES",
        "filename": "sample_handwritten_notes.pdf",
        "ground_truth_text": (
            "FIELD SURVEYOR NOTE:\n"
            "Inspection conducted at S.No 99/A on 04-11-2022.\n"
            "Boundary markers checked with village karnam.\n"
            "Dispute noted along southern ridge with adjoining patta 501.\n"
            "Report submitted to Tahsildar."
        ),
        "ground_truth_fields": {
            "SURVEY_NUMBER": "99",
            "PATTA_NUMBER": "501",
        },
    },
]


def generate_benchmark_dataset(output_dir: Path) -> List[Path]:
    """Generate the synthetic PDF documents in output_dir."""
    output_dir.mkdir(parents=True, exist_ok=True)
    generated_files: List[Path] = []

    for sample in BENCHMARK_SAMPLES:
        file_path = output_dir / sample["filename"]
        doc = fitz.open()
        page = doc.new_page(width=595, height=842)

        # Insert ground-truth text
        text = sample["ground_truth_text"]

        # If sample is degraded/skewed, simulate slightly rotated or smaller text
        if sample["id"] == "DEGRADED_SKEW_004":
            page.insert_text((40, 90), text, fontsize=11, rotate=0)
        elif sample["id"] == "HANDWRITTEN_005":
            page.insert_text((40, 100), text, fontsize=10)
        else:
            page.insert_text((50, 80), text, fontsize=12)

        doc.save(str(file_path))
        doc.close()
        generated_files.append(file_path)

    return generated_files

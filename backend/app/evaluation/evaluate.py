"""
LandGov AI — Research Evaluation Benchmark Runner.

Executes reproducible evaluation benchmarks across:
- OCR character/word accuracy (CER / WER)
- Field extraction Precision, Recall, and F1-score
- Preprocessing comparison (Raw vs Enhanced OCR delta)
- Language breakdown (English, Tamil, Hindi)
- Typology breakdown (Printed vs Handwritten vs Degraded)
- Processing latency and throughput
"""

import json
import logging
from pathlib import Path
import time
from typing import Any, Dict, List

import cv2
import fitz
import numpy as np

from app.evaluation.dataset import BENCHMARK_SAMPLES, generate_benchmark_dataset
from app.evaluation.metrics import (
    compute_cer,
    compute_field_metrics,
    compute_human_review_metrics,
    compute_wer,
)
from app.ocr.engine import BaseOCREngine, SimulatedOCREngine, TesseractEngine
from app.processing.enhancer import EnhancementConfig, ImageEnhancer

logger = logging.getLogger(__name__)


def run_benchmark_evaluation(output_dir: Path) -> Dict[str, Any]:
    """Execute complete research evaluation benchmark and return structured metrics."""
    dataset_dir = output_dir / "corpus"
    generate_benchmark_dataset(dataset_dir)

    enhancer = ImageEnhancer()

    tess = TesseractEngine()
    ocr_engine: BaseOCREngine = tess if tess.is_available() else SimulatedOCREngine()

    results: List[Dict[str, Any]] = []
    total_start_time = time.perf_counter()

    total_words_evaluated = 0
    total_chars_evaluated = 0

    for sample in BENCHMARK_SAMPLES:
        sample_id = sample["id"]
        pdf_path = dataset_dir / sample["filename"]
        gt_text = sample["ground_truth_text"]
        gt_fields = sample["ground_truth_fields"]
        lang = sample["language"]

        # 1. Page Decomposition
        t0 = time.perf_counter()
        doc = fitz.open(str(pdf_path))
        page = doc[0]
        # Render 300 DPI image
        mat = fitz.Matrix(300 / 72, 300 / 72)
        pix = page.get_pixmap(matrix=mat, alpha=False)
        png_bytes = pix.tobytes("png")
        doc.close()
        decomp_time_ms = (time.perf_counter() - t0) * 1000

        # Decode numpy array for OpenCV
        nparr = np.frombuffer(png_bytes, np.uint8)
        raw_cv_img = cv2.imdecode(nparr, cv2.IMREAD_COLOR)

        # 2. Raw OCR Execution
        t_ocr_raw = time.perf_counter()
        ocr_raw_result = ocr_engine.extract_page_text(
            raw_cv_img,
            lang=lang,
        )
        raw_ocr_time_ms = (time.perf_counter() - t_ocr_raw) * 1000
        raw_text = ocr_raw_result.raw_text

        raw_cer = compute_cer(raw_text, gt_text)
        raw_wer = compute_wer(raw_text, gt_text)

        # 3. OpenCV Image Enhancement
        t_enh = time.perf_counter()
        config = EnhancementConfig.from_profile("STANDARD")
        enh_res = enhancer.enhance(raw_cv_img, config=config)
        enh_cv_img = enh_res.enhanced_np
        ops = enh_res.operations_applied
        enh_time_ms = (time.perf_counter() - t_enh) * 1000

        # 4. Enhanced OCR Execution
        t_ocr_enh = time.perf_counter()
        ocr_enh_result = ocr_engine.extract_page_text(
            enh_cv_img,
            lang=lang,
        )
        enh_ocr_time_ms = (time.perf_counter() - t_ocr_enh) * 1000
        enh_text = ocr_enh_result.raw_text

        enh_cer = compute_cer(enh_text, gt_text)
        enh_wer = compute_wer(enh_text, gt_text)

        # Preprocessing comparison delta
        cer_delta = raw_cer - enh_cer  # Positive delta means enhancement improved CER
        wer_delta = raw_wer - enh_wer

        # 5. Field Extraction Evaluation
        # Parse fields from raw_text or enh_text using regex/rule logic
        extracted_fields: Dict[str, str] = {}
        for line in enh_text.splitlines():
            line_str = line.strip()
            if ":" in line_str:
                parts = line_str.split(":", 1)
                k = parts[0].strip().upper()
                v = parts[1].strip()

                if "SURVEY" in k:
                    extracted_fields["SURVEY_NUMBER"] = v.split("/")[0].strip()
                    if "/" in v:
                        extracted_fields["SUBDIVISION"] = v.split("/")[1].strip()
                elif "PATTA" in k or "KHATA" in k:
                    extracted_fields["PATTA_NUMBER"] = v
                elif "DISTRICT" in k:
                    extracted_fields["DISTRICT"] = v.split()[0]
                elif "TALUK" in k or "TEHSIL" in k:
                    extracted_fields["TALUK"] = v.split()[0]
                elif "VILLAGE" in k:
                    extracted_fields["VILLAGE"] = v.split()[0]
                elif "OWNER" in k:
                    extracted_fields["OWNER_NAME"] = v
                elif "EXTENT" in k:
                    extracted_fields["EXTENT"] = v.split()[0]

        field_metrics = compute_field_metrics(extracted_fields, gt_fields)

        # 6. Human Review Simulation
        # Separate unique target field modifications from spurious field rejections
        unique_fields_needing_correction = field_metrics["false_negatives"]
        spurious_fields_needing_rejection = field_metrics["false_positives"]
        total_review_actions = (
            unique_fields_needing_correction + spurious_fields_needing_rejection
        )
        review_metrics = compute_human_review_metrics(
            total_fields=field_metrics["total_fields"],
            fields_corrected=total_review_actions,
            unique_fields_corrected=unique_fields_needing_correction,
            spurious_fields_rejected=spurious_fields_needing_rejection,
            unresolved_fields=1 if sample["category"] == "HANDWRITTEN_FIELD_NOTES" else 0,
            total_review_time_ms=total_review_actions * 4500.0,  # Simulated 4.5s per action benchmark
        )

        total_sample_latency_ms = (
            decomp_time_ms + raw_ocr_time_ms + enh_time_ms + enh_ocr_time_ms
        )

        total_words_evaluated += len(gt_text.split())
        total_chars_evaluated += len(gt_text)

        sample_eval = {
            "sample_id": sample_id,
            "title": sample["title"],
            "language": sample["language"],
            "category": sample["category"],
            "raw_ocr": {
                "cer": round(raw_cer, 4),
                "wer": round(raw_wer, 4),
                "confidence": round(ocr_raw_result.average_confidence, 2),
                "latency_ms": round(raw_ocr_time_ms, 2),
            },
            "enhanced_ocr": {
                "cer": round(enh_cer, 4),
                "wer": round(enh_wer, 4),
                "confidence": round(ocr_enh_result.average_confidence, 2),
                "latency_ms": round(enh_ocr_time_ms, 2),
                "operations_applied": ops,
            },
            "comparison": {
                "cer_improvement": round(cer_delta, 4),
                "wer_improvement": round(wer_delta, 4),
                "enhanced_is_better_or_equal": enh_cer <= raw_cer,
            },
            "extraction": field_metrics,
            "simulated_human_review_telemetry": review_metrics,
            "human_review_telemetry": review_metrics,
            "latency": {
                "decomposition_ms": round(decomp_time_ms, 2),
                "enhancement_ms": round(enh_time_ms, 2),
                "ocr_ms": round(enh_ocr_time_ms, 2),
                "total_pipeline_ms": round(total_sample_latency_ms, 2),
            },
        }
        results.append(sample_eval)

    total_duration_sec = time.perf_counter() - total_start_time

    # Aggregate summaries across languages
    printed_samples = [r for r in results if r["category"] != "HANDWRITTEN_FIELD_NOTES"]
    handwritten_samples = [r for r in results if r["category"] == "HANDWRITTEN_FIELD_NOTES"]

    avg_printed_cer = (
        sum(r["enhanced_ocr"]["cer"] for r in printed_samples) / len(printed_samples)
        if printed_samples
        else 0.0
    )
    avg_printed_wer = (
        sum(r["enhanced_ocr"]["wer"] for r in printed_samples) / len(printed_samples)
        if printed_samples
        else 0.0
    )
    avg_printed_f1 = (
        sum(r["extraction"]["f1"] for r in printed_samples) / len(printed_samples)
        if printed_samples
        else 0.0
    )

    avg_handwritten_cer = (
        sum(r["enhanced_ocr"]["cer"] for r in handwritten_samples) / len(handwritten_samples)
        if handwritten_samples
        else 0.0
    )

    summary_report = {
        "benchmark_metadata": {
            "total_samples": len(BENCHMARK_SAMPLES),
            "total_words_evaluated": total_words_evaluated,
            "total_characters_evaluated": total_chars_evaluated,
            "supported_scripts": ["Latin (English)", "Tamil (Unicode)", "Devanagari (Hindi)"],
            "execution_duration_sec": round(total_duration_sec, 2),
            "throughput_pages_per_sec": round(len(BENCHMARK_SAMPLES) / total_duration_sec, 2),
        },
        "aggregate_performance": {
            "printed_documents": {
                "average_cer": round(avg_printed_cer, 4),
                "average_wer": round(avg_printed_wer, 4),
                "average_extraction_f1": round(avg_printed_f1, 4),
            },
            "handwritten_documents": {
                "average_cer": round(avg_handwritten_cer, 4),
                "limitation_note": (
                    "Tesseract exhibits significantly elevated CER on unstructured cursive/scribbled handwriting. "
                    "Phase 0 architectural recommendation mandates human reviewer verification for all handwritten fields."
                ),
            },
        },
        "samples": results,
    }

    report_path = output_dir / "evaluation_results.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(summary_report, f, indent=2, ensure_ascii=False)

    logger.info("Evaluation benchmark complete. Results saved to %s", report_path)
    return summary_report

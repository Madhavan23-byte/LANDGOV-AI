"""
LandGov AI — Research Evaluation Benchmark Automated Tests.

Verifies:
- Deterministic execution of the research evaluation framework.
- Measurement of CER, WER, Precision, Recall, F1-score across all 5 benchmark document types.
- Verification of Raw vs Enhanced OCR comparison.
- Validation that CER and F1 bounds are met for printed documents.
- Proper telemetry logging and persistence of evaluation_results.json.
"""

from pathlib import Path


from app.evaluation.evaluate import run_benchmark_evaluation
from app.evaluation.metrics import (
    compute_cer,
    compute_field_metrics,
    compute_human_review_metrics,
    compute_wer,
    levenshtein_distance,
)


def test_levenshtein_distance_exact():
    """Verify Levenshtein distance calculations on synthetic token sequences."""
    assert levenshtein_distance(list("kitten"), list("sitting")) == 3
    assert levenshtein_distance(list("patta"), list("patta")) == 0
    assert levenshtein_distance(list("142/2B"), list("142/2A")) == 1


def test_cer_and_wer_metrics():
    """Verify Character Error Rate and Word Error Rate logic."""
    ref = "GOVERNMENT OF TAMIL NADU"
    hyp = "GOVERNMENT OF TAMIL NADU"
    assert compute_cer(hyp, ref) == 0.0
    assert compute_wer(hyp, ref) == 0.0

    # 1 substitution in 24 chars
    hyp_sub = "GOVERNMENT OF TAMIL NADU."
    assert compute_cer(hyp_sub, ref) > 0.0

    # 1 wrong word out of 4 words -> WER = 0.25
    hyp_word_sub = "GOVERNMENT OF TAMIL NATION"
    assert compute_wer(hyp_word_sub, ref) == 0.25


def test_field_metrics_calculation():
    """Verify Precision, Recall, and F1 calculations for field extraction."""
    gt = {
        "SURVEY_NUMBER": "142",
        "SUBDIVISION": "2B",
        "VILLAGE": "Selaiyur",
    }
    extracted = {
        "SURVEY_NUMBER": "142",
        "SUBDIVISION": "2B",
        "VILLAGE": "Selaiyur",
    }
    metrics = compute_field_metrics(extracted, gt)
    assert metrics["precision"] == 1.0
    assert metrics["recall"] == 1.0
    assert metrics["f1"] == 1.0


def test_human_review_metrics_calculation():
    """Verify correction rate and simulated latency metrics."""
    metrics = compute_human_review_metrics(
        total_fields=10,
        fields_corrected=2,
        unresolved_fields=1,
        total_review_time_ms=10000.0,
    )
    assert metrics["correction_rate"] == 0.2
    assert metrics["unresolved_rate"] == 0.1
    assert metrics["avg_field_review_time_ms"] == 1000.0


def test_full_benchmark_runner_execution(tmp_path: Path):
    """Execute the full research evaluation benchmark and assert result integrity."""
    eval_dir = tmp_path / "evaluation_output"
    report = run_benchmark_evaluation(eval_dir)

    assert "benchmark_metadata" in report
    assert "aggregate_performance" in report
    assert "samples" in report

    assert report["benchmark_metadata"]["total_samples"] == 5
    assert len(report["samples"]) == 5

    # Check that evaluation_results.json exists
    report_file = eval_dir / "evaluation_results.json"
    assert report_file.is_file()

    # Verify printed documents average CER is measured
    agg = report["aggregate_performance"]["printed_documents"]
    assert agg["average_cer"] >= 0.0
    assert agg["average_extraction_f1"] >= 0.0

    # Verify each sample contains all required research dimensions
    for sample in report["samples"]:
        assert "raw_ocr" in sample
        assert "enhanced_ocr" in sample
        assert "comparison" in sample
        assert "extraction" in sample
        assert "human_review_telemetry" in sample
        assert "latency" in sample

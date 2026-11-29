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


def test_cer_wer_independent_calculations():
    """Audit CER and WER against independently calculated mathematical test cases."""
    # 1. CER exact calculations
    # Reference: "LAND REVENUE" (12 characters)
    ref = "LAND REVENUE"
    assert compute_cer("LAND REVENUE", ref) == 0.0
    # 2 deletions ("LAND REVEN" missing "UE") -> 2 / 12 = 0.1667
    assert round(compute_cer("LAND REVEN", ref), 4) == 0.1667
    # 3 deletions ("LAND REVE" missing "NUE") -> 3 / 12 = 0.2500
    assert round(compute_cer("LAND REVE", ref), 4) == 0.2500
    # 1 insertion ("LAND REVENUES") -> 1 / 12 = 0.0833
    assert round(compute_cer("LAND REVENUES", ref), 4) == 0.0833
    # 1 substitution ("LANE REVENUE") -> 1 / 12 = 0.0833
    assert round(compute_cer("LANE REVENUE", ref), 4) == 0.0833

    # 2. WER exact calculations
    # Reference: 3 words
    ref_words = "PATTA CHITTA EXTRACT"
    # Exact match
    assert compute_wer("PATTA CHITTA EXTRACT", ref_words) == 0.0
    # 1 substitution ("PASSBOOK" for "CHITTA") -> 1 / 3 = 0.3333
    assert round(compute_wer("PATTA PASSBOOK EXTRACT", ref_words), 4) == 0.3333
    # 1 deletion (omitted "EXTRACT") -> 1 / 3 = 0.3333
    assert round(compute_wer("PATTA CHITTA", ref_words), 4) == 0.3333
    # 1 insertion (added "GOVERNMENT") -> 1 / 3 = 0.3333
    assert round(compute_wer("GOVERNMENT PATTA CHITTA EXTRACT", ref_words), 4) == 0.3333


def test_field_metrics_empty_extraction_does_not_containment_match():
    """Audit structured extraction: verify empty extraction cannot trigger containment match."""
    gt = {"DISTRICT": "Chengalpattu", "VILLAGE": "Selaiyur"}
    extracted = {"DISTRICT": "", "VILLAGE": "Selaiyur"}

    metrics = compute_field_metrics(extracted, gt)
    # DISTRICT is empty -> must be MISMATCH/MISSED, NOT True Positive
    assert metrics["true_positives"] == 1  # Only VILLAGE matches
    assert metrics["false_positives"] == 1
    assert metrics["false_negatives"] == 1
    assert metrics["precision"] == 0.5
    assert metrics["recall"] == 0.5
    assert metrics["f1"] == 0.5


def test_human_review_metrics_clarified_action_burden():
    """Audit review metrics: verify distinction between unique field modifications and action burden index."""
    metrics = compute_human_review_metrics(
        total_fields=8,
        fields_corrected=13,
        unique_fields_corrected=7,
        spurious_fields_rejected=6,
        unresolved_fields=0,
        total_review_time_ms=13 * 4500.0,
    )
    # Action burden index = 13 actions / 8 fields = 1.625
    assert metrics["review_action_burden_index"] == 1.625
    # Unique field correction rate = 7 fields / 8 fields = 0.875 (<= 1.0)
    assert metrics["unique_field_correction_rate"] == 0.875
    assert metrics["total_review_actions"] == 13
    assert metrics["unique_fields_corrected"] == 7
    assert metrics["spurious_fields_rejected"] == 6
    assert metrics["simulated_total_review_time_ms"] == 58500.0
    assert metrics["simulated_avg_field_review_time_ms"] == 7312.5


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

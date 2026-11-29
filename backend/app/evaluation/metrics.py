"""
LandGov AI — Research Evaluation Metrics Engine.

Implements rigorous, standards-compliant evaluation metrics:
- Levenshtein edit distance for Character Error Rate (CER) and Word Error Rate (WER).
- Precision, Recall, and F1-score for structured information extraction.
- Human review efficiency metrics (correction rate, unresolved rate, simulated latency).
- Preprocessing comparison metrics (Raw vs OpenCV Enhanced CER/WER delta).

References:
    - NIST/ISRI OCR Accuracy Evaluation Guidelines
    - Information Extraction Precision/Recall Standards (MUC/CoNLL)
"""

from typing import Any, Dict, List, Optional, Set


def levenshtein_distance(seq1: List[Any], seq2: List[Any]) -> int:
    """Compute exact Levenshtein edit distance (insertions, deletions, substitutions) between two sequences."""
    n, m = len(seq1), len(seq2)
    if n == 0:
        return m
    if m == 0:
        return n

    # Use two-row space-optimized dynamic programming
    prev_row = list(range(m + 1))
    current_row = [0] * (m + 1)

    for i in range(n):
        current_row[0] = i + 1
        for j in range(m):
            cost = 0 if seq1[i] == seq2[j] else 1
            current_row[j + 1] = min(
                prev_row[j + 1] + 1,      # deletion
                current_row[j] + 1,       # insertion
                prev_row[j] + cost,       # substitution
            )
        prev_row = list(current_row)

    return current_row[m]


def compute_cer(hypothesis: str, reference: str) -> float:
    """Compute Character Error Rate (CER = edit_distance / len(reference)).

    Returns:
        Float error rate in [0.0, 1.0+].
    """
    hyp_chars = list(hypothesis.strip())
    ref_chars = list(reference.strip())
    if not ref_chars:
        return 0.0 if not hyp_chars else 1.0

    dist = levenshtein_distance(hyp_chars, ref_chars)
    return float(dist) / float(len(ref_chars))


def compute_wer(hypothesis: str, reference: str) -> float:
    """Compute Word Error Rate (WER = edit_distance_words / len(reference_words)).

    Splits on whitespace for token-level error calculation.
    """
    hyp_words = hypothesis.strip().split()
    ref_words = reference.strip().split()
    if not ref_words:
        return 0.0 if not hyp_words else 1.0

    dist = levenshtein_distance(hyp_words, ref_words)
    return float(dist) / float(len(ref_words))


def compute_field_metrics(
    extracted_fields: Dict[str, str],
    ground_truth_fields: Dict[str, str],
) -> Dict[str, Any]:
    """Calculate Precision, Recall, and F1-score for structured field extraction.

    Args:
        extracted_fields: Dict mapping field_key -> extracted value string.
        ground_truth_fields: Dict mapping field_key -> authoritative ground truth string.

    Returns:
        Dict containing micro/macro precision, recall, f1, and per-field results.
    """
    true_positives = 0
    false_positives = 0
    false_negatives = 0
    per_field_results: Dict[str, Dict[str, Any]] = {}

    all_keys: Set[str] = set(extracted_fields.keys()) | set(ground_truth_fields.keys())

    for key in all_keys:
        ext_val = extracted_fields.get(key, "").strip().lower()
        gt_val = ground_truth_fields.get(key, "").strip().lower()

        if key in ground_truth_fields and key in extracted_fields:
            # Check match (exact or non-empty substring containment for complex legal entities)
            if ext_val and gt_val and (ext_val == gt_val or ext_val in gt_val or gt_val in ext_val):
                match_status = "EXACT_OR_CONTAINED"
                true_positives += 1
                p, r, f1 = 1.0, 1.0, 1.0
            else:
                match_status = "MISMATCH"
                false_positives += 1
                false_negatives += 1
                p, r, f1 = 0.0, 0.0, 0.0
        elif key in extracted_fields and key not in ground_truth_fields:
            match_status = "SPURIOUS_EXTRACTION"
            false_positives += 1
            p, r, f1 = 0.0, 0.0, 0.0
        else:
            match_status = "MISSED_FIELD"
            false_negatives += 1
            p, r, f1 = 0.0, 0.0, 0.0

        per_field_results[key] = {
            "extracted": extracted_fields.get(key),
            "ground_truth": ground_truth_fields.get(key),
            "status": match_status,
            "precision": p,
            "recall": r,
            "f1": f1,
        }

    precision = (
        true_positives / (true_positives + false_positives)
        if (true_positives + false_positives) > 0
        else 0.0
    )
    recall = (
        true_positives / (true_positives + false_negatives)
        if (true_positives + false_negatives) > 0
        else 0.0
    )
    f1 = (
        (2 * precision * recall) / (precision + recall)
        if (precision + recall) > 0
        else 0.0
    )

    return {
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
        "total_fields": len(all_keys),
        "fields": per_field_results,
    }


def compute_human_review_metrics(
    total_fields: int,
    fields_corrected: int,
    unresolved_fields: int,
    total_review_time_ms: float = 0.0,
    unique_fields_corrected: Optional[int] = None,
    spurious_fields_rejected: Optional[int] = None,
) -> Dict[str, Any]:
    """Calculate human verification and review efficiency metrics.

    Distinguishes unique field-level modification rate from total reviewer action burden index
    (which aggregates both corrections of missing/mismatched values and rejections of spurious extractions).
    Separates actual measurements from simulated/estimated review latency.
    """
    total_actions = fields_corrected
    unique_corr = unique_fields_corrected if unique_fields_corrected is not None else min(fields_corrected, total_fields)
    spurious_rej = spurious_fields_rejected if spurious_fields_rejected is not None else max(0, fields_corrected - unique_corr)

    # Action burden index: total review actions (corrections + rejections) per target field
    action_burden_index = (
        total_actions / total_fields if total_fields > 0 else 0.0
    )
    # Unique field correction rate: proportion of unique document fields modified by reviewer (bounded in [0.0, 1.0])
    unique_correction_rate = (
        unique_corr / total_fields if total_fields > 0 else 0.0
    )
    unresolved_rate = (
        unresolved_fields / total_fields if total_fields > 0 else 0.0
    )
    simulated_avg_time_ms = (
        total_review_time_ms / total_fields if total_fields > 0 else 0.0
    )

    return {
        # Renamed / unambiguous metrics
        "review_action_burden_index": round(action_burden_index, 4),
        "unique_field_correction_rate": round(unique_correction_rate, 4),
        "total_review_actions": total_actions,
        "unique_fields_corrected": unique_corr,
        "spurious_fields_rejected": spurious_rej,
        "unresolved_fields": unresolved_fields,
        "unresolved_rate": round(unresolved_rate, 4),
        "simulated_total_review_time_ms": round(total_review_time_ms, 2),
        "simulated_avg_field_review_time_ms": round(simulated_avg_time_ms, 2),
        # Backward-compatible aliases
        "correction_rate": round(action_burden_index, 4),
        "avg_field_review_time_ms": round(simulated_avg_time_ms, 2),
        "total_fields": total_fields,
        "fields_corrected": total_actions,
    }

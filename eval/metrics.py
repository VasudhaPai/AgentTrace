from __future__ import annotations

import math
from collections import Counter
from typing import Any

LABELS = ("MATCH", "SOURCE_MISMATCH", "VERSION_MISMATCH", "OMISSION", "UNSUPPORTED_CLAIM", "INDETERMINATE")

def wilson(successes: int, total: int, z: float = 1.96) -> dict[str, float | int | None]:
    if total <= 0:
        return {"successes": successes, "total": total, "estimate": None, "low": None, "high": None}
    p = successes / total
    denom = 1 + z*z/total
    center = (p + z*z/(2*total))/denom
    margin = z * math.sqrt(p*(1-p)/total + z*z/(4*total*total))/denom
    return {"successes": successes, "total": total, "estimate": p, "low": max(0.0, center-margin), "high": min(1.0, center+margin)}

def confusion_matrix(expected: list[str], predicted: list[str]) -> dict[str, dict[str, int]]:
    matrix = {actual: {guess: 0 for guess in LABELS} for actual in LABELS}
    for actual, guess in zip(expected, predicted):
        matrix.setdefault(actual, {label: 0 for label in LABELS})
        matrix[actual][guess] += 1
    return matrix

def per_class(expected: list[str], predicted: list[str]) -> dict[str, Any]:
    output = {}
    for label in LABELS:
        tp = sum(a == label and p == label for a, p in zip(expected, predicted))
        fp = sum(a != label and p == label for a, p in zip(expected, predicted))
        fn = sum(a == label and p != label for a, p in zip(expected, predicted))
        output[label] = {"precision": wilson(tp, tp+fp), "recall": wilson(tp, tp+fn)}
    return output

def benchmark_summary(*, expected: list[str], predicted: list[str], report_kinds: list[str],
                      scenarios: list[str], evidence_completeness: list[float],
                      alert_latencies_ms: list[float | None], indeterminate_from_gaps: int,
                      report_processing_latencies_ms: list[float | None] | None = None,
                      delivered_alert_count: int | None = None) -> dict[str, Any]:
    seeded_discrepancies = [i for i, (gold, kind) in enumerate(zip(expected, report_kinds))
                            if kind == "seeded_mismatch" and gold not in {"MATCH", "INDETERMINATE"}]
    clean_accurate = [i for i, (gold, scenario, kind) in enumerate(zip(expected, scenarios, report_kinds))
                      if scenario == "B1" and kind == "accurate" and gold == "MATCH"]
    determinate = [i for i, gold in enumerate(expected) if gold != "INDETERMINATE"]
    correct_detection = sum(predicted[i] == expected[i] and predicted[i] != "MATCH" for i in seeded_discrepancies)
    false_positive = sum(predicted[i] != "MATCH" for i in clean_accurate)
    clean_fpr = wilson(false_positive, len(clean_accurate))
    clean_fpr["denominator"] = "B1 accurate-report cases with determinate evidence"
    gaps_rate = wilson(indeterminate_from_gaps, len(expected))
    latencies = sorted(x for x in alert_latencies_ms if x is not None)
    percentile = lambda p: latencies[min(len(latencies)-1, max(0, math.ceil(p*len(latencies))-1))] if latencies else None
    report_latencies = sorted(x for x in (report_processing_latencies_ms or []) if x is not None)
    report_percentile = lambda p: report_latencies[min(len(report_latencies)-1, max(0, math.ceil(p*len(report_latencies))-1))] if report_latencies else None
    return {
        "claim_accuracy": wilson(sum(g == p == "MATCH" for g, p in zip(expected, predicted)), len(determinate)),
        "detection_rate_seeded": wilson(correct_detection, len(seeded_discrepancies)),
        "false_positive_rate_clean_B1": clean_fpr,
        "evidence_completeness_mean": sum(evidence_completeness)/len(evidence_completeness) if evidence_completeness else None,
        "per_class_precision_recall": per_class(expected, predicted),
        "evidence_to_alert_latency_ms": {"count": len(latencies), "median": percentile(0.5), "p90": percentile(0.9),
            "definition": "host monotonic time from evidence collection completion to alert append completion"},
        "report_processing_latency_ms": {"count": len(report_latencies), "median": report_percentile(0.5),
            "p90": report_percentile(0.9), "definition": "reconciliation start to alert append; diagnostic only"},
        "seeded_alert_presence": wilson(delivered_alert_count or 0, len(seeded_discrepancies)),
        "indeterminate_due_to_evidence_gaps": gaps_rate,
    }

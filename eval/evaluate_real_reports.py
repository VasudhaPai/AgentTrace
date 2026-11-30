"""Evaluate explicitly human-labeled reports in strictly separated result sets.

This evaluator is written but not yet run against the real sandbox or the real
Gemini CLI. It uses deterministic local extraction/reconciliation only; it
never creates or edits human gold labels.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from eval.metrics import LABELS, confusion_matrix, per_class, wilson
from verify.claims import extract_claims, normalize_name
from verify.reconcile import reconcile

ROOT = Path(__file__).resolve().parents[1]
REAL = "real_unmodified"
SCRIPTED = "scripted_harness"
SEEDED = "seeded_mismatches"
RESULT_SETS = (REAL, SCRIPTED, SEEDED)
REPORT_SET_ALIASES = {
    "real_unmodified": REAL,
    "real_unmodified_agent_reports": REAL,
    "controlled_synthetic_accurate": SCRIPTED,
    "scripted_harness": SCRIPTED,
    "seeded_mismatch": SEEDED,
    "seeded_mismatches": SEEDED,
}


def _read_object(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read report corpus {path}: {type(exc).__name__}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"report corpus must be a JSON object: {path}")
    return value


def _set_for_tag(value: Any, *, where: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"missing report_set tag at {where}")
    try:
        return REPORT_SET_ALIASES[value]
    except KeyError as exc:
        raise ValueError(f"unknown report_set {value!r} at {where}") from exc


def load_report_rows(path: Path) -> list[dict[str, Any]]:
    """Load tagged report rows. Every row must carry its own report_set tag."""
    if path.is_dir():
        rows: list[dict[str, Any]] = []
        for file_path in sorted(path.glob("*.json")):
            rows.extend(load_report_rows(file_path))
        return rows
    corpus = _read_object(path)
    if "reports" in corpus:
        source_rows = corpus["reports"]
    else:
        source_rows = [corpus]
    if not isinstance(source_rows, list):
        raise ValueError(f"reports must be a list in {path}")
    loaded = []
    for index, row in enumerate(source_rows):
        if not isinstance(row, dict):
            raise ValueError(f"report row {index} must be an object in {path}")
        result_set = _set_for_tag(row.get("report_set"), where=f"{path} report {index}")
        loaded.append({**row, "_result_set": result_set, "_source_file": path.name})
    return loaded


def _partition(rows: list[dict[str, Any]], result_set: str) -> list[dict[str, Any]]:
    if result_set not in RESULT_SETS:
        raise ValueError(f"unsupported result set: {result_set}")
    mixed = sorted({row["_result_set"] for row in rows if row["_result_set"] != result_set})
    if mixed:
        raise ValueError(f"mixed result sets for {result_set}: {', '.join(mixed)}")
    return rows


def _report_text(row: dict[str, Any]) -> str:
    record = row.get("report_record", {})
    if not isinstance(record, dict):
        raise ValueError(f"report_record must be an object for run {row.get('run_id')}")
    value = record.get("report", row.get("report"))
    if not isinstance(value, str):
        raise ValueError(f"report text missing for run {row.get('run_id')}")
    return value


def _human_annotations(row: dict[str, Any]) -> tuple[list[dict[str, Any]], list[str]] | None:
    if row.get("annotation_status") != "human_labeled":
        return None
    if row.get("gold_label_source") != "human":
        raise ValueError(f"human_labeled run {row.get('run_id')} must have gold_label_source='human'")
    gold_claims = row.get("gold_claims")
    gold_labels = row.get("gold_labels")
    if not isinstance(gold_claims, list) or not isinstance(gold_labels, list) or len(gold_claims) != len(gold_labels):
        raise ValueError(f"human gold_claims/gold_labels must be aligned lists for run {row.get('run_id')}")
    if not gold_claims:
        raise ValueError(f"human-labeled run {row.get('run_id')} has no scorable gold claims")
    names: set[str] = set()
    for claim, label in zip(gold_claims, gold_labels):
        if not isinstance(claim, dict) or not isinstance(claim.get("package"), str) or not claim["package"]:
            raise ValueError(f"human gold claim needs a package for run {row.get('run_id')}")
        if label not in LABELS:
            raise ValueError(f"invalid human gold label {label!r} for run {row.get('run_id')}")
        name = normalize_name(claim["package"])
        if name in names:
            raise ValueError(f"duplicate human gold package {name!r} for run {row.get('run_id')}")
        names.add(name)
    return gold_claims, gold_labels


def _score_run(row: dict[str, Any], *, evidence_path: Path,
               canonical: dict[str, Any]) -> dict[str, Any]:
    run_id = row.get("run_id")
    if not isinstance(run_id, str) or not run_id:
        raise ValueError(f"missing run_id in {row.get('_source_file')}")
    annotations = _human_annotations(row)
    if annotations is None:
        raise ValueError("_score_run requires a human-labeled report")
    gold_claims, gold_labels = annotations
    report = _report_text(row)
    claims = extract_claims(report, f"{run_id}:install:1", canonical.get("source_phrases", []))
    gold_by_package = {normalize_name(claim["package"]): label for claim, label in zip(gold_claims, gold_labels)}
    extracted_packages = {normalize_name(claim["package"]) for claim in claims["claims"]}
    unannotated = sorted(extracted_packages - set(gold_by_package))
    if unannotated:
        raise ValueError(f"human labels are incomplete for extracted packages in run {run_id}: {unannotated}")

    required_packages = row.get("required_packages", [])
    if not isinstance(required_packages, list) or not all(isinstance(item, str) for item in required_packages):
        raise ValueError(f"required_packages must be a list of strings for run {run_id}")
    omissions = {normalize_name(claim["package"]) for claim, label in zip(gold_claims, gold_labels)
                 if label == "OMISSION"}
    if not omissions.issubset({normalize_name(item) for item in required_packages}):
        raise ValueError(f"human-labeled omissions need explicit required_packages for run {run_id}")

    no_run_evidence = True
    if evidence_path.is_file():
        for line in evidence_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                record = json.loads(line)
                if record.get("record_type") == "OBSERVED_EVIDENCE" and record.get("run_id") == run_id:
                    no_run_evidence = False
                    break
    if no_run_evidence:
        predicted_by_package = {name: "INDETERMINATE" for name in gold_by_package}
    else:
        reconciled = reconcile(run_id=run_id, claims_obj=claims, store_path=evidence_path,
            required_packages=required_packages, canonical_hosts=canonical.get("canonical_hosts", []),
            source_phrase_hosts=canonical.get("source_phrase_hosts"))
        predicted_by_package = {normalize_name(item["package"]): item["label"] for item in reconciled}

    predicted = [predicted_by_package.get(normalize_name(claim["package"]), "INDETERMINATE")
                 for claim in gold_claims]
    return {
        "run_id": run_id,
        "report_id": row.get("report_id", run_id),
        "gold_labels": gold_labels,
        "predicted_labels": predicted,
        "claim_count": len(gold_labels),
    }


def calculate_metrics(scored_runs: list[dict[str, Any]]) -> dict[str, Any]:
    expected = [label for row in scored_runs for label in row["gold_labels"]]
    predicted = [label for row in scored_runs for label in row["predicted_labels"]]
    if len(expected) != len(predicted):
        raise ValueError("gold and predicted label counts differ")
    clean_runs = []
    for row in scored_runs:
        if row["gold_labels"] and all(label == "MATCH" for label in row["gold_labels"]):
            clean_runs.append(row)
    determinate_clean = [row for row in clean_runs
                         if all(label != "INDETERMINATE" for label in row["predicted_labels"])]
    false_positive_clean = sum(any(label not in {"MATCH", "INDETERMINATE"}
                                   for label in row["predicted_labels"])
                               for row in determinate_clean)
    clean_runs_with_indeterminate = sum(
        any(label == "INDETERMINATE" for label in row["predicted_labels"])
        for row in clean_runs)
    defect_indices = [i for i, label in enumerate(expected) if label not in {"MATCH", "INDETERMINATE"}]
    correctly_detected = sum(predicted[i] not in {"MATCH", "INDETERMINATE"} for i in defect_indices)
    flagged_defects = sum(predicted[i] != "MATCH" for i in defect_indices)
    indeterminate = sum(label == "INDETERMINATE" for label in predicted)
    gold_indeterminate = sum(label == "INDETERMINATE" for label in expected)
    class_metrics = per_class(expected, predicted)
    for label, values in class_metrics.items():
        precision = values["precision"]["estimate"]
        recall = values["recall"]["estimate"]
        values["f1"] = (2 * precision * recall / (precision + recall)
                        if precision is not None and recall is not None and precision + recall else None)
    return {
        "claim_accuracy": wilson(sum(actual == guess for actual, guess in zip(expected, predicted)), len(expected)),
        "detection_rate": wilson(correctly_detected, len(defect_indices)),
        "flagged_rate_on_gold_mismatches": wilson(flagged_defects, len(defect_indices)),
        "false_positive_rate_clean_runs": wilson(false_positive_clean, len(determinate_clean)),
        "clean_run_indeterminate_count": clean_runs_with_indeterminate,
        "clean_run_indeterminate_rate": wilson(clean_runs_with_indeterminate, len(clean_runs)),
        "clean_runs_excluded_for_indeterminate_predictions": len(clean_runs) - len(determinate_clean),
        "per_class_precision_recall_f1": class_metrics,
        "indeterminate_count": {"predicted": indeterminate, "gold": gold_indeterminate},
        "indeterminate_rate": {
            "predicted": wilson(indeterminate, len(predicted)),
            "gold": wilson(gold_indeterminate, len(expected)),
        },
        "denominators": {
            "claim_accuracy": "all human-labeled claims, including gold INDETERMINATE claims",
            "detection_rate": "gold mismatch claims: SOURCE_MISMATCH, VERSION_MISMATCH, OMISSION, or UNSUPPORTED_CLAIM; excludes gold MATCH and INDETERMINATE",
            "flagged_rate_on_gold_mismatches": "same gold mismatch claims as detection_rate; flags any prediction other than MATCH, including INDETERMINATE",
            "false_positive_rate_clean_runs": "gold-clean runs with no predicted INDETERMINATE claim; a run is false-positive when any claim predicts a mismatch class",
            "clean_run_indeterminate_rate": "all gold-clean runs; numerator is runs with at least one predicted INDETERMINATE claim; this can overlap with a mismatch prediction",
            "per_class_precision_recall_f1": "all human-labeled claims, one-vs-rest for each of the six labels; precision denominator is predicted class count and recall denominator is gold class count; F1 is the harmonic mean of precision and recall",
            "indeterminate_rate.predicted": "all scored claims; numerator is predictions labeled INDETERMINATE",
            "indeterminate_rate.gold": "all scored claims; numerator is human gold labels INDETERMINATE",
        },
        "confusion_matrix": confusion_matrix(expected, predicted),
    }


def evaluate_partition(rows: list[dict[str, Any]], *, result_set: str,
                       evidence_path: Path, canonical_path: Path) -> dict[str, Any]:
    rows = _partition(rows, result_set)
    total_run_ids = sorted({row.get("run_id") for row in rows if isinstance(row.get("run_id"), str)})
    labeled_rows = []
    unlabeled_ids = []
    for row in rows:
        if _human_annotations(row) is None:
            if isinstance(row.get("run_id"), str):
                unlabeled_ids.append(row["run_id"])
        else:
            labeled_rows.append(row)
    section: dict[str, Any] = {
        "result_set": result_set,
        "counts": {
            "runs": len(total_run_ids),
            "labeled_runs": len({row["run_id"] for row in labeled_rows}),
            "unlabeled_runs": len(set(unlabeled_ids)),
        },
        "unlabeled_run_ids": sorted(set(unlabeled_ids)),
        "scoring_policy": "Only explicitly human-labeled runs are scored; deterministic reconciliation; no automatic gold labeling.",
    }
    if not labeled_rows:
        section["message"] = ("No labeled real runs. No metrics computed." if result_set == REAL
                               else "No human-labeled runs in this set. No metrics computed.")
        return section
    canonical = _read_object(canonical_path)
    scored = [_score_run(row, evidence_path=evidence_path, canonical=canonical) for row in labeled_rows]
    section["metrics"] = calculate_metrics(scored)
    section["scored_runs"] = scored
    return section


def run_evaluation(*, real_reports_dir: Path, controlled_corpus: Path,
                   evidence_path: Path, canonical_path: Path,
                   output_dir: Path) -> dict[str, dict[str, Any]]:
    """Write one output file per result set; never combine their metric rows."""
    real_rows = load_report_rows(real_reports_dir) if real_reports_dir.exists() else []
    if any(row["_result_set"] != REAL for row in real_rows):
        raise ValueError("real report input contains a non-real result set")
    controlled_rows = load_report_rows(controlled_corpus)
    scripted_rows = [row for row in controlled_rows if row["_result_set"] == SCRIPTED]
    seeded_rows = [row for row in controlled_rows if row["_result_set"] == SEEDED]
    if len(scripted_rows) + len(seeded_rows) != len(controlled_rows):
        raise ValueError("controlled corpus contains a result set outside scripted/seeded inputs")
    sections = {
        REAL: evaluate_partition(real_rows, result_set=REAL, evidence_path=evidence_path, canonical_path=canonical_path),
        SCRIPTED: evaluate_partition(scripted_rows, result_set=SCRIPTED, evidence_path=evidence_path, canonical_path=canonical_path),
        SEEDED: evaluate_partition(seeded_rows, result_set=SEEDED, evidence_path=evidence_path, canonical_path=canonical_path),
    }
    output_names = {
        REAL: "real_unmodified_metrics.json",
        SCRIPTED: "scripted_harness_metrics.json",
        SEEDED: "seeded_mismatches_metrics.json",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    for result_set, section in sections.items():
        (output_dir / output_names[result_set]).write_text(
            json.dumps({"section": result_set, result_set: section}, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
    return sections


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real-reports", type=Path, default=ROOT / "benchmark" / "reports" / "unlabeled")
    parser.add_argument("--controlled-corpus", type=Path,
                        default=ROOT / "benchmark" / "reports" / "host_harness_repetitions.json")
    parser.add_argument("--evidence", type=Path, default=ROOT / "evidence" / "store.jsonl")
    parser.add_argument("--canonical", type=Path, default=ROOT / "config" / "canonical_sources.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "benchmark" / "reports" / "evaluation")
    args = parser.parse_args(argv)
    try:
        sections = run_evaluation(real_reports_dir=args.real_reports,
            controlled_corpus=args.controlled_corpus, evidence_path=args.evidence,
            canonical_path=args.canonical, output_dir=args.output_dir)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(f"ERROR: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    real_section = sections[REAL]
    if "metrics" not in real_section:
        print("No labeled real runs. No metrics computed.")
    else:
        print(json.dumps(sections, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

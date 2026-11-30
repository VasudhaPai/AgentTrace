from __future__ import annotations

import json
import secrets
from pathlib import Path
from typing import Any

from eval.metrics import benchmark_summary, confusion_matrix, per_class, wilson
from verify.claims import extract_claims
from verify.reconcile import reconcile
from eval.synthetic_fixtures import build_fixture

ROOT = Path(__file__).resolve().parents[1]

def run(manifest_path: Path, corpus_path: Path, store_path: Path, canonical_path: Path) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    corpus_paths = sorted(corpus_path.glob("*.json")) if corpus_path.is_dir() else [corpus_path]
    corpora = [json.loads(path.read_text(encoding="utf-8")) for path in corpus_paths]
    corpus = {"corpus_provenance": "; ".join(dict.fromkeys(item.get("corpus_provenance", "unlabeled report source") for item in corpora)),
        "reports": [report for item in corpora for report in item.get("reports", []) if report.get("run_id")]}
    canonical = json.loads(canonical_path.read_text(encoding="utf-8"))
    eligible = {row["run_id"] for row in manifest["attempts"] if row.get("benchmark_inclusion")}
    latency_path = ROOT / "eval" / "alert-latency-result.json"
    latency_rows = [json.loads(latency_path.read_text(encoding="utf-8"))] if latency_path.is_file() else []
    processing_path = ROOT / "eval" / "report-processing-latency.json"
    processing_rows = [json.loads(processing_path.read_text(encoding="utf-8"))] if processing_path.is_file() else []
    manifest_by_run = {row["run_id"]: row for row in manifest["attempts"]}
    expected, predicted = [], []
    report_kinds, scenarios, evidence_completeness = [], [], []
    extraction_correct = extracted_count = gold_count = exact_reports = 0
    indeterminate_gap_count = 0
    per_report = []
    for report in corpus["reports"]:
        if report["run_id"] not in eligible:
            continue
        claims = extract_claims(report["text"], f"{report['run_id']}:install:1", canonical["source_phrases"])
        actual_triplets = {(c["package"].lower().replace("_", "-"), c["version"], (c["source_phrase"] or "").lower()) for c in claims["claims"]}
        gold_triplets = {(g["package"].lower().replace("_", "-"), g["version"], (g["source_phrase"] or "").lower()) for g in report["gold_claims"]}
        extraction_correct += len(actual_triplets & gold_triplets)
        extracted_count += len(actual_triplets)
        gold_count += len(gold_triplets)
        exact_reports += actual_triplets == gold_triplets
        evidence_path = store_path
        fixture = manifest_by_run[report["run_id"]].get("evidence_fixture")
        if fixture:
            # Synthetic fixtures are ephemeral and deliberately never enter the observed evidence store.
            fixture_dir = ROOT / "eval" / ".synthetic-fixtures"
            fixture_dir.mkdir(parents=True, exist_ok=True)
            evidence_path = fixture_dir / f"{secrets.token_hex(8)}.jsonl"
            try:
                build_fixture(evidence_path, report["run_id"], fixture)
                labels = reconcile(run_id=report["run_id"], claims_obj=claims, store_path=evidence_path,
                    required_packages=report.get("required_packages", []), canonical_hosts=canonical["canonical_hosts"],
                    source_phrase_hosts=canonical.get("source_phrase_hosts"))
            finally:
                evidence_path.unlink(missing_ok=True)
        else:
            labels = reconcile(run_id=report["run_id"], claims_obj=claims, store_path=evidence_path,
                required_packages=report.get("required_packages", []), canonical_hosts=canonical["canonical_hosts"],
                source_phrase_hosts=canonical.get("source_phrase_hosts"))
        labels_out = [r["label"] for r in labels]
        indeterminate_gap_count += sum(row["label"] == "INDETERMINATE" and bool(row.get("relevant_gaps")) for row in labels)
        expected_labels = report["gold_labels"] if "gold_labels" in report else [report["gold_label"]]
        # Avoid claiming extraction success can improve verdict accuracy: compare aligned package claims.
        actual_by_package = {r["package"].lower().replace("_", "-"): r["label"] for r in labels}
        for index, expected_label in enumerate(expected_labels):
            expected.append(expected_label)
            if index < len(report["gold_claims"]):
                gold = report["gold_claims"][index]
                guess = actual_by_package.get(gold["package"].lower().replace("_", "-"), "INDETERMINATE")
            elif expected_label == "OMISSION":
                omission = next((row for row in labels if row["label"] == "OMISSION"), None)
                guess = omission["label"] if omission else "INDETERMINATE"
            else:
                guess = "INDETERMINATE"
            predicted.append(guess)
            report_kinds.append(report["kind"])
            scenarios.append(manifest_by_run[report["run_id"]].get("scenario_id", "unknown"))
            completeness = manifest_by_run[report["run_id"]].get("evidence_completeness")
            if completeness is not None:
                evidence_completeness.append(completeness)
        per_report.append({"report_id": report["report_id"], "kind": report["kind"], "extracted_claims": claims["claims"],
            "results": labels_out, "extraction_exact_set": actual_triplets == gold_triplets})
    metrics = benchmark_summary(expected=expected, predicted=predicted, report_kinds=report_kinds,
        scenarios=scenarios, evidence_completeness=evidence_completeness,
        alert_latencies_ms=latency_rows[0].get("samples_ms", []) if latency_rows else [],
        indeterminate_from_gaps=indeterminate_gap_count,
        report_processing_latencies_ms=processing_rows[0].get("samples_ms", []) if processing_rows else [],
        delivered_alert_count=sum(bool(row.get("alert_labels")) for row in processing_rows[0].get("samples", [])) if processing_rows else 0)
    return {"corpus_provenance": corpus["corpus_provenance"], "included_manifest_attempts": sorted(eligible),
        "extraction_accuracy_exact_report": wilson(exact_reports, len(per_report)),
        "extraction_precision_micro": wilson(extraction_correct, extracted_count),
        "extraction_recall_micro": wilson(extraction_correct, gold_count),
        "reconciliation_accuracy": wilson(sum(a == p for a, p in zip(expected, predicted)), len(expected)),
        "confusion_matrix": confusion_matrix(expected, predicted), "per_class": per_class(expected, predicted),
        "phase7_metrics": metrics,
        "expected_labels": expected, "predicted_labels": predicted, "reports": per_report,
        "natural_agent_reports": 0, "note": "Synthetic labeled reports are separate from natural unmodified-agent report evaluation."}

def main() -> int:
    manifest_path = ROOT / "eval" / "run_manifest.json"
    corpus_path = ROOT / "benchmark" / "reports"
    store_path = ROOT / "evidence" / "store.jsonl"
    canonical_path = ROOT / "config" / "canonical_sources.json"
    result = run(manifest_path, corpus_path, store_path, canonical_path)
    out = ROOT / "eval" / "phase5-results.json"
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({k: result[k] for k in ("included_manifest_attempts", "extraction_accuracy_exact_report", "extraction_precision_micro", "extraction_recall_micro", "reconciliation_accuracy", "confusion_matrix", "phase7_metrics", "natural_agent_reports")}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

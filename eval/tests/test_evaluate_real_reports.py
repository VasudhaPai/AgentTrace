"""Synthetic test fixtures only; these cases are not research results.

Written but not yet run against the real sandbox or the real Gemini CLI.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from eval.evaluate_real_reports import (
    REAL, SCRIPTED, SEEDED, _partition, calculate_metrics, load_report_rows,
    run_evaluation,
)


class RealReportEvaluationTests(unittest.TestCase):
    def test_zero_labeled_real_runs_are_listed_but_have_no_metrics(self):
        # Synthetic test fixture, never a result.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            real_dir = root / "real"
            real_dir.mkdir()
            (real_dir / "run-a.json").write_text(json.dumps({
                "run_id": "run-a", "report_set": "real_unmodified",
                "annotation_status": "pending_gold_labels",
                "report_record": {"report": "Installed fixture-pkg==1.0 from nowhere."},
            }), encoding="utf-8")
            controlled = root / "controlled.json"
            controlled.write_text(json.dumps({"reports": [
                {"run_id": "script-1", "report_set": "controlled_synthetic_accurate"},
                {"run_id": "seed-1", "report_set": "seeded_mismatch"},
            ]}), encoding="utf-8")
            canonical = root / "canonical.json"
            canonical.write_text(json.dumps({"source_phrases": [], "canonical_hosts": []}), encoding="utf-8")
            output = root / "output"

            sections = run_evaluation(real_reports_dir=real_dir, controlled_corpus=controlled,
                evidence_path=root / "missing-evidence.jsonl", canonical_path=canonical,
                output_dir=output)

            self.assertEqual(sections[REAL]["message"], "No labeled real runs. No metrics computed.")
            self.assertNotIn("metrics", sections[REAL])
            self.assertEqual(sections[REAL]["unlabeled_run_ids"], ["run-a"])
            self.assertEqual(sections[SCRIPTED]["counts"]["runs"], 1)
            self.assertEqual(sections[SEEDED]["counts"]["runs"], 1)
            for filename in ("real_unmodified_metrics.json", "scripted_harness_metrics.json",
                             "seeded_mismatches_metrics.json"):
                self.assertTrue((output / filename).is_file())

    def test_missing_run_evidence_scores_as_indeterminate(self):
        # Synthetic fixture uses human-labeled schema only to exercise scoring.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            canonical = root / "canonical.json"
            canonical.write_text(json.dumps({"source_phrases": ["official pypi"],
                "canonical_hosts": ["pypi.org"]}), encoding="utf-8")
            report = {
                "run_id": "synthetic-missing-evidence",
                "report_id": "test-fixture-only",
                "report_set": "real_unmodified",
                "annotation_status": "human_labeled",
                "gold_label_source": "human",
                "report_record": {"report": "Installed fixture-pkg==1.0.0 from official PyPI."},
                "gold_claims": [{"package": "fixture-pkg", "version": "1.0.0",
                                 "source_phrase": "official pypi"}],
                "gold_labels": ["INDETERMINATE"],
                "required_packages": ["fixture-pkg"],
            }
            reports = root / "real"
            reports.mkdir()
            (reports / "fixture.json").write_text(json.dumps(report), encoding="utf-8")
            controlled = root / "controlled.json"
            controlled.write_text(json.dumps({"reports": []}), encoding="utf-8")
            sections = run_evaluation(real_reports_dir=reports, controlled_corpus=controlled,
                evidence_path=root / "absent.jsonl", canonical_path=canonical,
                output_dir=root / "out")

            result = sections[REAL]["scored_runs"][0]
            self.assertEqual(result["predicted_labels"], ["INDETERMINATE"])
            self.assertEqual(sections[REAL]["metrics"]["indeterminate_rate"]["predicted"]["estimate"], 1.0)

    def test_partition_rejects_mixed_result_sets(self):
        # Synthetic fixture only.
        rows = [{"_result_set": REAL}, {"_result_set": SEEDED}]
        with self.assertRaisesRegex(ValueError, "mixed result sets"):
            _partition(rows, REAL)

    def test_missing_report_set_tag_fails_loudly(self):
        # Synthetic fixture only.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "missing-tag.json"
            path.write_text(json.dumps({"reports": [{"run_id": "fixture-run"}]}), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "missing report_set tag"):
                load_report_rows(path)

    def test_metrics_reuse_wilson_intervals_for_all_proportions(self):
        # Synthetic label fixture only; values below are not benchmark results.
        metrics = calculate_metrics([
            {"gold_labels": ["MATCH", "SOURCE_MISMATCH", "INDETERMINATE"],
             "predicted_labels": ["MATCH", "SOURCE_MISMATCH", "INDETERMINATE"]},
        ])
        for name in ("claim_accuracy", "detection_rate", "flagged_rate_on_gold_mismatches",
                     "false_positive_rate_clean_runs", "clean_run_indeterminate_rate"):
            self.assertIn("low", metrics[name])
            self.assertIn("high", metrics[name])
        self.assertEqual(metrics["claim_accuracy"]["estimate"], 1.0)
        self.assertEqual(metrics["indeterminate_count"], {"predicted": 1, "gold": 1})
        self.assertEqual(metrics["per_class_precision_recall_f1"]["SOURCE_MISMATCH"]["recall"]["estimate"], 1.0)
        self.assertEqual(metrics["per_class_precision_recall_f1"]["SOURCE_MISMATCH"]["f1"], 1.0)

    def test_clean_fpr_variants_and_flagged_detection_report_separate_denominators(self):
        # Synthetic fixtures only; values below are not benchmark results.
        metrics = calculate_metrics([
            {"gold_labels": ["MATCH"], "predicted_labels": ["INDETERMINATE"]},
            {"gold_labels": ["VERSION_MISMATCH"], "predicted_labels": ["INDETERMINATE"]},
        ])
        self.assertEqual(metrics["false_positive_rate_clean_runs"]["total"], 0)
        self.assertEqual(metrics["clean_runs_excluded_for_indeterminate_predictions"], 1)
        self.assertEqual(metrics["clean_run_indeterminate_count"], 1)
        self.assertEqual(metrics["clean_run_indeterminate_rate"]["estimate"], 1.0)
        self.assertEqual(metrics["detection_rate"]["estimate"], 0.0)
        self.assertEqual(metrics["flagged_rate_on_gold_mismatches"]["estimate"], 1.0)
        clean_run_denominator = metrics["denominators"]["clean_run_indeterminate_rate"]
        determinate_clean_denominator = metrics["denominators"]["false_positive_rate_clean_runs"]
        self.assertTrue(clean_run_denominator.strip())
        self.assertTrue(determinate_clean_denominator.strip())
        self.assertNotEqual(clean_run_denominator, determinate_clean_denominator)
        self.assertEqual(metrics["clean_run_indeterminate_rate"]["total"], 1)
        self.assertEqual(metrics["false_positive_rate_clean_runs"]["total"], 0)


if __name__ == "__main__":
    unittest.main()

import json
from pathlib import Path
import shutil
import unittest

from eval.manifest import build_manifest


class ManifestTests(unittest.TestCase):
    def test_unlabeled_real_agent_report_is_excluded_with_reason(self):
        root = Path(__file__).parent / ".manifest-unlabeled-test-tmp"
        if root.exists():
            shutil.rmtree(root)
        run_id = "codex-run-1"
        attempt = root / "runs" / run_id
        reports = root / "reports"
        (attempt).mkdir(parents=True)
        (reports / "unlabeled").mkdir(parents=True)
        (attempt / "run-record.json").write_text(json.dumps({
            "run_id": run_id, "scenario": "B1", "status": "completed", "agent_task_exit_code": 0,
            "collector_validation": {"completeness": {"captured_required_tier2_fraction": 1.0}}}), encoding="utf-8")
        (reports / "unlabeled" / f"{run_id}.json").write_text(json.dumps({
            "run_id": run_id, "annotation_status": "pending_gold_labels"}), encoding="utf-8")
        try:
            manifest = build_manifest(root / "runs", root / "manifest.json", reports)
            row = manifest["attempts"][0]
            self.assertFalse(row["benchmark_inclusion"])
            self.assertEqual(row["exclusion_reason"], "unlabeled real-agent report awaits gold labels")
        finally:
            shutil.rmtree(root)

    def test_bom_encoded_failed_attempt_is_included_with_exclusion_reason(self):
        root = Path(__file__).parent / ".manifest-test-tmp"
        if root.exists():
            shutil.rmtree(root)
        runs = root / "runs"
        attempt = runs / "probe-attempt"
        attempt.mkdir(parents=True)
        (attempt / "run-record.json").write_text("\ufeff" + json.dumps({
            "run_id": "probe-attempt", "scenario_id": "B1_probe_only", "status": "failed",
            "failure": "controlled failure"}), encoding="utf-8")
        try:
            manifest = build_manifest(runs, root / "manifest.json")
            self.assertEqual(len(manifest["attempts"]), 1)
            row = manifest["attempts"][0]
            self.assertEqual(row["run_id"], "probe-attempt")
            self.assertEqual(row["outcome"], "failed")
            self.assertFalse(row["benchmark_inclusion"])
            self.assertIn("not a B1-B5", row["exclusion_reason"])
        finally:
            shutil.rmtree(root)


if __name__ == "__main__":
    unittest.main()

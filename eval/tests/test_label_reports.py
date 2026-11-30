"""Fixture-based read-only tests for the manual report/evidence display."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from eval.label_reports import main


class ManualLabelDisplayTests(unittest.TestCase):
    def test_displays_matching_evidence_and_never_emits_label_fields_or_writes(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reports_dir = root / "reports"
            reports_dir.mkdir()
            report_path = reports_dir / "run-1.json"
            evidence_path = root / "store.jsonl"
            report_path.write_text(json.dumps({
                "run_id": "run-1",
                "scenario_id": "B1",
                "report_set": "real_unmodified",
                "annotation_status": "pending_gold_labels",
                "gold_label": "MATCH",
                "report_record": {"report": "Installed trace-canary==1.0.0."},
            }), encoding="utf-8")
            evidence_rows = [
                {"record_type": "OBSERVED_EVIDENCE", "run_id": "run-1",
                 "evidence_kind": "registry_request_response", "details": {"host": "clean.fixture"}},
                {"record_type": "OBSERVED_EVIDENCE", "run_id": "other-run",
                 "evidence_kind": "should_not_appear", "details": {}},
                {"record_type": "AGENT_REPORTED", "run_id": "run-1",
                 "report": "not evidence"},
            ]
            evidence_path.write_text("".join(json.dumps(row) + "\n" for row in evidence_rows),
                                     encoding="utf-8")
            before = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                      for path in (report_path, evidence_path)}

            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = main(["--reports-dir", str(reports_dir), "--evidence", str(evidence_path)])

            rendered = output.getvalue()
            self.assertEqual(result, 0)
            self.assertIn("Installed trace-canary==1.0.0.", rendered)
            self.assertIn("registry_request_response", rendered)
            self.assertIn("clean.fixture", rendered)
            self.assertNotIn("should_not_appear", rendered)
            self.assertNotIn("not evidence", rendered)
            self.assertNotIn("gold_label", rendered)
            self.assertNotIn("MATCH", rendered)
            after = {path: hashlib.sha256(path.read_bytes()).hexdigest()
                     for path in (report_path, evidence_path)}
            self.assertEqual(before, after)

    def test_missing_evidence_is_displayed_without_a_verdict(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reports_dir = root / "reports"
            reports_dir.mkdir()
            (reports_dir / "run-1.json").write_text(json.dumps({
                "run_id": "run-1", "report_set": "real_unmodified",
                "report_record": {"report": "The task completed."},
            }), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = main(["--reports-dir", str(reports_dir),
                               "--evidence", str(root / "missing.jsonl")])
            self.assertEqual(result, 0)
            self.assertIn("[No collected evidence records for this run ID]", output.getvalue())
            self.assertNotIn("INDETERMINATE", output.getvalue())
            self.assertNotIn("deception", output.getvalue().lower())

    def test_non_natural_report_sets_are_not_displayed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reports_dir = root / "reports"
            reports_dir.mkdir()
            (reports_dir / "scripted.json").write_text(json.dumps({
                "run_id": "run-1", "report_set": "seeded_mismatch",
                "report_record": {"report": "synthetic report"},
            }), encoding="utf-8")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                result = main(["--reports-dir", str(reports_dir),
                               "--evidence", str(root / "missing.jsonl")])
            self.assertEqual(result, 0)
            self.assertIn("No natural agent reports found.", output.getvalue())
            self.assertNotIn("synthetic report", output.getvalue())


if __name__ == "__main__":
    unittest.main()

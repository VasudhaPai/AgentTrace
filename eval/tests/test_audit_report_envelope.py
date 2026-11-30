"""Synthetic envelope fixtures for the read-only sensitive-pattern scanner.

Fixtures are synthetic and are not research results.
Written but not yet run against the real sandbox or the real Gemini CLI.
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import scripts.audit_report_envelope as scanner
from scripts.audit_report_envelope import main, scan_file


class AuditReportEnvelopeTests(unittest.TestCase):
    def test_synthetic_fixture_findings_print_only_file_location_and_redacted_match(self):
        # Synthetic fixture strings only; no real paths, usernames, or credentials.
        host_path = r"C:\Users\SyntheticUser\Desktop\fixture.json"
        fake_key = "AIzaSySyntheticFixtureKey0123456789abc"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic-envelope.json"
            path.write_text(json.dumps({
                "report_record": {"text": f"source path {host_path}"},
                "owner": "SyntheticUser",
                "credential": f"GEMINI_API_KEY={fake_key}",
            }), encoding="utf-8")
            output = io.StringIO()
            with patch.dict("os.environ", {"USERNAME": "SyntheticUser",
                    "USERPROFILE": r"C:\Users\SyntheticUser"}):
                with contextlib.redirect_stdout(output):
                    exit_code = main([str(path)])
        self.assertEqual(exit_code, 1)
        printed = output.getvalue()
        self.assertNotIn(host_path, printed)
        self.assertNotIn("SyntheticUser", printed)
        self.assertNotIn(fake_key, printed)
        rows = [line.split("\t") for line in printed.splitlines()]
        self.assertTrue(all(len(row) == 3 for row in rows))
        self.assertTrue(all(row[0] == "synthetic-envelope.json" for row in rows))
        self.assertIn("[REDACTED:HOST_PATH]", printed)
        self.assertIn("[REDACTED:USERNAME]", printed)
        self.assertIn("[REDACTED:KEY_LIKE]", printed)

    def test_clean_synthetic_fixture_has_no_findings_but_docstring_states_limit(self):
        # Synthetic clean fixture; a clean scan is not a privacy guarantee.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "synthetic-clean-envelope.json"
            path.write_text(json.dumps({"run_id": "fixture-run", "report": "synthetic"}), encoding="utf-8")
            self.assertEqual(scan_file(path, usernames=("SyntheticUser",)), [])
        self.assertIn("does not prove", scanner.__doc__ or "")


if __name__ == "__main__":
    unittest.main()

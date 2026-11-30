import json
from pathlib import Path
import shutil
import unittest

from eval.manifest import build_manifest


class ManifestTests(unittest.TestCase):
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

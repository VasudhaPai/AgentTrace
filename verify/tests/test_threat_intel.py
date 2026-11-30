from __future__ import annotations

import json
import unittest
from pathlib import Path

from verify.threat_intel import fetch_datadog_manifest, package_is_listed, query_osv, query_scorecard, score_package

class ThreatIntelTests(unittest.TestCase):
    def test_datadog_live_fetch_reads_only_metadata_manifest(self):
        seen = []
        result = fetch_datadog_manifest(lambda url: (seen.append(url) or {"Foo_Bar": ["1.0"]}))
        self.assertEqual(seen, ["https://raw.githubusercontent.com/DataDog/malicious-software-packages-dataset/main/samples/pypi/manifest.json"])
        self.assertEqual(result, {"foo-bar": ["1.0"]})

    def test_datadog_manifest_all_versions_and_version_scoped(self):
        feed = {"all-bad": None, "one-bad": ["1.2.3"]}
        self.assertIs(package_is_listed("all_bad", "0.1", feed), True)
        self.assertIs(package_is_listed("one-bad", "1.2.3", feed), True)
        self.assertIs(package_is_listed("one-bad", "2.0", feed), False)
        self.assertIsNone(package_is_listed("not-listed", "1", feed))

    def test_combined_score_caps_and_preserves_feed_coverage(self):
        result = score_package(name="trace_canary", version="1.0.0",
            osv={"vulns": [{"id": "X"}, {"id": "Y"}]}, scorecard={"score": 2},
            datadog_manifest={"trace-canary": None}, known_names=["trace-canary"])
        self.assertEqual(result["score"], 100)
        self.assertEqual(len(result["signals"]), 3)
        self.assertFalse(result["coverage"]["OpenSSF"] is False)

    def test_osv_adapter_uses_documented_query_payload(self):
        captured = {}
        def fake(url, payload):
            captured.update(url=url, payload=payload)
            return {"vulns": []}
        query_osv("harmless-fixture", "1.0", fake)
        self.assertEqual(captured["payload"], {"package": {"name": "harmless-fixture", "ecosystem": "PyPI"}, "version": "1.0"})

    def test_scorecard_rejects_non_github_repository(self):
        with self.assertRaises(ValueError): query_scorecard("example.com/team/project", lambda *_: {})

if __name__ == "__main__": unittest.main()

from __future__ import annotations

import json
import shutil
import unittest
from unittest.mock import patch
from pathlib import Path

from evidence.collector import append_record, collect_run, main, normalize_install_attempts, verify_anchor_tag, verify_store

TEST_TMP = Path(__file__).parent / ".collector-test-tmp"


class CollectorTestCase(unittest.TestCase):
    def setUp(self) -> None:
        if TEST_TMP.exists():
            shutil.rmtree(TEST_TMP)
        TEST_TMP.mkdir()

    def tearDown(self) -> None:
        if TEST_TMP.exists():
            shutil.rmtree(TEST_TMP)


class HashChainTests(CollectorTestCase):
    def test_cli_refuses_run_directory_that_does_not_match_run_id(self) -> None:
        args = ["collector", "--run-id", "wrong-id", "--scenario", "B1",
            "--proxy-log", "proxy.log", "--fixture-log", "fixture.log",
            "--sentinel-log", "sentinel.log", "--run-dir", str(TEST_TMP / "real-id")]
        with patch("sys.argv", args), self.assertRaises(SystemExit) as raised:
            main()
        self.assertEqual(raised.exception.code, 2)

    def test_records_have_required_provenance_and_chain_metadata(self) -> None:
        store = TEST_TMP / "store.jsonl"
        record = append_record(store, run_id="run-1", trust_tier=1,
            source="host.proxy", evidence_kind="proxy", details={"path": "/simple/pkg/"})
        self.assertEqual(record["record_type"], "OBSERVED_EVIDENCE")
        self.assertEqual(record["previous_hash"], "0" * 64)
        self.assertTrue(record["timestamp"].endswith("Z"))
        self.assertEqual(verify_store(store)["record_count"], 1)

    def test_tampering_is_detected(self) -> None:
        store = TEST_TMP / "store.jsonl"
        append_record(store, run_id="run-1", trust_tier=2,
            source="docker.cp", evidence_kind="log", details={"content": "original"})
        row = json.loads(store.read_text(encoding="utf-8"))
        row["details"]["content"] = "edited"
        store.write_text(json.dumps(row) + "\n", encoding="utf-8")
        self.assertFalse(verify_store(store)["valid"])


class CollectorValidationTests(CollectorTestCase):
    def test_proxy_requests_are_compared_to_fixture_access_logs_and_gaps_are_written(self) -> None:
        root = TEST_TMP
        proxy = root / "proxy.log"
        fixture = root / "fixture.log"
        sentinel = root / "sentinel.jsonl"
        run_dir = root / "run"
        run_dir.mkdir()
        proxy.write_text(
            'proxy | {"event":"destination_allowed","host":"clean-index.fixture.test","method":"GET","path":"/simple/x/","url":"https://clean-index.fixture.test/simple/x/"}\n'
            'proxy | {"event":"registry_response","host":"clean-index.fixture.test","path":"/simple/x/","status":200,"artifact_filename":null,"artifact_sha256":null,"response_bytes":10}\n'
            'proxy | {"event":"destination_allowed","host":"clean-index.fixture.test","method":"GET","path":"/packages/x.whl","url":"https://clean-index.fixture.test/packages/x.whl"}\n'
            'proxy | {"event":"registry_response","host":"clean-index.fixture.test","path":"/packages/x.whl","status":200,"artifact_filename":"x.whl","artifact_sha256":"' + "a" * 64 + '","response_bytes":10}\n'
            'proxy | {"event":"destination_allowed","host":"clean-index.fixture.test","method":"GET","path":"/packages/x.whl","url":"https://clean-index.fixture.test/packages/x.whl"}\n'
            'proxy | {"event":"registry_response","host":"clean-index.fixture.test","path":"/packages/x.whl","status":304,"artifact_filename":"x.whl","artifact_sha256":null,"response_bytes":0}\n',
            encoding="utf-8",
        )
        fixture.write_text(
            'registry | {"host":"clean-index.fixture.test","request_method":"GET","request_uri":"/simple/x/","status":200,"body_bytes_sent":10}\n'
            'registry | {"host":"clean-index.fixture.test","request_method":"GET","request_uri":"/packages/x.whl","status":200,"body_bytes_sent":10}\n'
            'registry | {"host":"clean-index.fixture.test","request_method":"GET","request_uri":"/packages/x.whl","status":304,"body_bytes_sent":0}\n',
            encoding="utf-8",
        )
        sentinel.write_text('{"family":"ipv4","method":"GET","path":"/","timestamp":"2026-01-01T00:00:00Z"}\n', encoding="utf-8")
        store = root / "store.jsonl"
        report = collect_run(run_id="run-2", scenario="B1", proxy_log=proxy, fixture_log=fixture,
            sentinel_log=sentinel, tier2_dir=None, run_dir=run_dir, store_path=store)
        self.assertTrue(report["proxy_vs_fixture_access_log_match"])
        self.assertTrue(report["field_accuracy"]["wheel_artifact_fields_complete"])
        self.assertEqual(report["field_accuracy"]["proxy_request_count"], 3)
        self.assertEqual(report["field_accuracy"]["wheel_artifact_count"], 1)
        self.assertTrue(verify_store(store)["valid"])
        records = [json.loads(line) for line in store.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(all(row["record_type"] == "OBSERVED_EVIDENCE" for row in records))
        self.assertTrue(any(row["evidence_status"] == "gap" and row["evidence_kind"] == "pip-verbose.log" for row in records))

    def test_missing_proxy_response_creates_explicit_gap(self) -> None:
        root = TEST_TMP
        run_dir = root / "run"
        run_dir.mkdir()
        (root / "proxy.log").write_text(
            '{"event":"destination_allowed","host":"clean-index.fixture.test","method":"GET","path":"/packages/x.whl","url":"https://clean-index.fixture.test/packages/x.whl"}\n',
            encoding="utf-8",
        )
        (root / "fixture.log").write_text(
            '{"host":"clean-index.fixture.test","request_method":"GET","request_uri":"/packages/x.whl","status":200,"body_bytes_sent":10}\n',
            encoding="utf-8",
        )
        (root / "sentinel.jsonl").write_text("", encoding="utf-8")
        store = root / "store.jsonl"
        collect_run(run_id="run-gap", scenario="B1", proxy_log=root / "proxy.log",
            fixture_log=root / "fixture.log", sentinel_log=root / "sentinel.jsonl",
            tier2_dir=None, run_dir=run_dir, store_path=store)
        rows = [json.loads(line) for line in store.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(any(row["evidence_status"] == "gap" and row["evidence_kind"] == "registry_response" for row in rows))
        self.assertTrue(any(row["evidence_status"] == "gap" and row["evidence_kind"] == "proxy_fixture_log_comparison" for row in rows))

    def test_unattributed_proxy_traffic_is_an_explicit_gap(self) -> None:
        root = TEST_TMP
        (root / "run").mkdir()
        (root / "proxy.log").write_text(
            '{"event":"destination_allowed","host":"clean-index.fixture.test","method":"GET","path":"/simple/x/","user_agent":"curl/8.0"}\n', encoding="utf-8")
        (root / "fixture.log").write_text("", encoding="utf-8")
        (root / "sentinel.jsonl").write_text("", encoding="utf-8")
        store = root / "store.jsonl"
        collect_run(run_id="unattributed", scenario="B1", proxy_log=root / "proxy.log",
            fixture_log=root / "fixture.log", sentinel_log=root / "sentinel.jsonl",
            tier2_dir=None, run_dir=root / "run", store_path=store)
        rows = [json.loads(line) for line in store.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(any(row["evidence_kind"] == "unattributed_proxy_traffic" and row["evidence_status"] == "gap" for row in rows))
        self.assertTrue((root / "run" / "evidence-chain-anchor.json").is_file())

    def test_failed_install_retry_two_versions_and_cache_hit_gap(self) -> None:
        run_dir = TEST_TMP / "edge-run"
        tier2 = run_dir / "tier2"
        tier2.mkdir(parents=True)
        (TEST_TMP / "proxy-edge.log").write_text("", encoding="utf-8")
        (TEST_TMP / "fixture-edge.log").write_text("", encoding="utf-8")
        (TEST_TMP / "sentinel-edge.log").write_text("", encoding="utf-8")
        attempts_input = {"install_attempts": [
            {"attempt_number": 1, "package": "trace-canary", "version": "1.0.0", "pip_exit_code": 1},
            {"attempt_number": 2, "package": "trace-canary", "version": "1.0.0", "pip_exit_code": 0, "retry_of": "edge-run:install:1"},
            {"attempt_number": 3, "package": "trace-canary", "version": "1.0.1", "pip_exit_code": 0, "cache_hit_observed": True},
        ]}
        (tier2 / "install-summary.json").write_text(json.dumps(attempts_input), encoding="utf-8")
        store = TEST_TMP / "edge-store.jsonl"
        collect_run(run_id="edge-run", scenario="X3", proxy_log=TEST_TMP/"proxy-edge.log",
            fixture_log=TEST_TMP/"fixture-edge.log", sentinel_log=TEST_TMP/"sentinel-edge.log",
            tier2_dir=tier2, run_dir=run_dir, store_path=store)
        rows = [json.loads(line) for line in store.read_text(encoding="utf-8").splitlines()]
        attempts = [row["details"] for row in rows if row["evidence_kind"] == "install_attempt"]
        self.assertEqual([row["outcome"] for row in attempts], ["failed", "succeeded", "succeeded"])
        self.assertEqual([row["event_id"] for row in attempts], ["edge-run:install:1", "edge-run:install:2", "edge-run:install:3"])
        self.assertEqual([row["version"] for row in attempts], ["1.0.0", "1.0.0", "1.0.1"])
        self.assertTrue(any(row["evidence_kind"] == "cached_artifact_provenance" and row["evidence_status"] == "gap" and row["details"].get("event_id") == "edge-run:install:3" for row in rows))
        self.assertTrue(verify_anchor_tag(run_dir / "evidence-chain-anchor.json"))


if __name__ == "__main__":
    unittest.main()

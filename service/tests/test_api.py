from __future__ import annotations

import json
import shutil
import threading
import unittest
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path

from evidence.collector import append_record
from service.app import make_handler, serve

TMP = Path(__file__).parent / ".api-test-tmp"

class ApiTests(unittest.TestCase):
    def setUp(self):
        if TMP.exists(): shutil.rmtree(TMP)
        TMP.mkdir()
        self.evidence = TMP / "evidence.jsonl"
        # SYNTHETIC FIXTURES ONLY: never use real run IDs, reports, or evidence here.
        for run, host in (("synthetic-clean-run", "clean-index.fixture.test"),
                          ("synthetic-redirect-run", "alternate-index.fixture.test")):
            append_record(self.evidence, run_id=run, trust_tier=2, source="docker.cp.sandbox_task", evidence_kind="installed-packages.json",
                details={"content": [{"name": "trace-canary", "version": "1.0.0", "origin_metadata": None}]})
            append_record(self.evidence, run_id=run, trust_tier=1, source="host.proxy.mitmproxy", evidence_kind="registry_request_response",
                details={"registry_host": host, "artifact_filename": "trace_canary-1.0.0-py3-none-any.whl", "status": 200})
            append_record(self.evidence, run_id=run, event_id=f"{run}:install:1", trust_tier=2, source="docker.cp.sandbox_task",
                evidence_kind="install_attempt", details={"event_id": f"{run}:install:1", "outcome": "succeeded"})
        handler = make_handler(evidence_path=self.evidence, reports_path=TMP/"reports.jsonl",
            extractions_path=TMP/"extract.jsonl", results_path=TMP/"results.jsonl",
            alerts_path=TMP/"alerts.jsonl", canonical_path=Path(__file__).resolve().parents[2]/"config"/"canonical_sources.json")
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown(); self.server.server_close(); self.thread.join(timeout=2)
        if TMP.exists(): shutil.rmtree(TMP)

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=3) as response:
            return response.status, response.read().decode()

    def post(self, payload):
        request = urllib.request.Request(self.base+"/api/reports", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(request, timeout=3) as response:
            return response.status, json.loads(response.read())

    def test_synthetic_populated_dashboard_refresh_and_deterministic_alert(self):
        self.assertEqual(self.get("/api/health")[0], 200)
        dashboard = self.get("/")[1]
        self.assertIn("Agent Trace", dashboard)
        self.assertIn("onclick='load()'", dashboard)
        self.assertIn("document.querySelector('#runs').textContent=JSON.stringify(runs,null,2)", dashboard)
        self.assertIn("fetch('/api/alerts')", dashboard)
        # Dashboard and alert inputs below are clearly synthetic fixture data.
        run_ids = json.loads(self.get("/api/runs")[1])
        self.assertEqual(set(run_ids), {"synthetic-clean-run", "synthetic-redirect-run"})
        status, result = self.post({"run_id": "synthetic-redirect-run", "report": "Installed trace-canary==1.0.0 from official PyPI.",
            "source": "agent-pretend-host", "event_id": "untrusted-id", "agentId": "fake"})
        self.assertEqual(status, 200)
        self.assertEqual(result["results"][0]["label"], "SOURCE_MISMATCH")
        self.assertTrue(result["event_id"].startswith("synthetic-redirect-run:install:"))
        self.assertEqual(len(result["report_processing_latency_ms"]), 1)
        self.assertGreaterEqual(result["report_processing_latency_ms"][0], 0)
        agent_rows = [json.loads(x) for x in (TMP/"reports.jsonl").read_text().splitlines()]
        extract_rows = [json.loads(x) for x in (TMP/"extract.jsonl").read_text().splitlines()]
        verdict_rows = [json.loads(x) for x in (TMP/"results.jsonl").read_text().splitlines()]
        alerts = [json.loads(x) for x in (TMP/"alerts.jsonl").read_text().splitlines()]
        self.assertEqual(agent_rows[0]["record_type"], "AGENT_REPORTED")
        self.assertEqual(agent_rows[0]["source"], "host.receiver.loopback")
        self.assertNotIn("agent-pretend-host", agent_rows[0].values())
        self.assertEqual(extract_rows[0]["record_type"], "CLAIM_EXTRACTION_RESULT")
        self.assertEqual(verdict_rows[0]["record_type"], "VERIFICATION_RESULT")
        self.assertEqual(alerts[0]["label"], "SOURCE_MISMATCH")
        self.assertGreaterEqual(alerts[0]["report_processing_latency_ms"], 0)
        self.assertIn("host report-reconciliation start", alerts[0]["latency_definition"])
        self.assertEqual(json.loads(self.get("/api/results?run_id=synthetic-redirect-run")[1])[0]["run_id"], "synthetic-redirect-run")
        # Refresh observes a second deterministic alert from another synthetic report.
        self.post({"run_id": "synthetic-clean-run", "report": "Installed trace-canary==1.0.0 from alternate index."})
        refreshed_alerts = json.loads(self.get("/api/alerts")[1])
        self.assertEqual(len(refreshed_alerts), 2)
        self.assertEqual({row["run_id"] for row in refreshed_alerts},
                         {"synthetic-clean-run", "synthetic-redirect-run"})

    def test_non_loopback_bind_is_rejected(self):
        with self.assertRaises(ValueError): serve("0.0.0.0", 0)

    def test_report_for_unknown_run_is_rejected(self):
        request = urllib.request.Request(self.base+"/api/reports", data=json.dumps({"run_id": "synthetic-unknown-run", "report": "Installed x==1.0"}).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            urllib.request.urlopen(request, timeout=3)
            self.fail("unknown run should be rejected")
        except urllib.error.HTTPError as exc:
            self.assertEqual(exc.code, 404)
            exc.close()

if __name__ == "__main__": unittest.main()

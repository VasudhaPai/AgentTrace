"""Mock-only Gemini runner tests; synthetic records are not research results.

Written but not yet run against the real sandbox or the real Gemini CLI.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sandbox.host_harness import GeminiCliAgent
from sandbox.run import (apply_gemini_run_record_schema, make_host_agent,
    sanitize_gemini_run_record)
from eval.run_repetitions import real_unlabeled_report_record


class GeminiRunnerRecordTests(unittest.TestCase):
    def test_agent_factory_builds_only_the_pinned_gemini_adapter(self):
        # Synthetic configuration fixture; no Gemini executable is looked up.
        agent = make_host_agent(codex=False, gemini=True, model="model-fixture",
            cli_version="cli-fixture", executable="gemini-fixture", timeout=12,
            artifact_root=Path("fixture-run-artifacts"))
        self.assertIsInstance(agent, GeminiCliAgent)
        self.assertEqual(agent.model, "model-fixture")
        self.assertEqual(agent.expected_version, "cli-fixture")
        self.assertEqual(agent.executable, "gemini-fixture")

    def test_real_run_record_schema_captures_required_fields(self):
        # Synthetic record fixture only; not a benchmark result.
        record = {
            "run_id": "fixture-run",
            "scenario_id": "B2",
            "started_at": "2030-01-01T00:00:00Z",
            "finished_at": "2030-01-01T00:01:00Z",
        }
        host_result = {
            "run_id": "fixture-run", "scenario": "B2",
            "agent_model": "model-fixture", "agent_version": "cli-fixture",
            "prompt_version": "fixture-prompt-v1", "prompt_text": "synthetic prompt",
            "prompt_sha256": "fixture-sha256", "temperature": "not controllable",
            "temperature_setting": "fixture setting", "observed_request_count": None,
            "request_count_status": "fixture: unavailable", "tool_transcript_path": "fixture/transcript.jsonl",
        }
        result = apply_gemini_run_record_schema(record, host_result,
            {"gemini_cli": "cli-fixture", "python": "python-fixture"})
        self.assertEqual(result["record_schema_version"], "1.0")
        self.assertEqual(result["run_set"], "real")
        self.assertEqual(result["report_set"], "real_unmodified")
        self.assertEqual(result["agent_model"], "model-fixture")
        self.assertEqual(result["agent_version"], "cli-fixture")
        self.assertEqual(result["temperature"], "not controllable")
        self.assertEqual(result["prompt_text"], "synthetic prompt")
        self.assertEqual(result["tool_versions"]["python"], "python-fixture")
        self.assertIsNone(result["observed_request_count"])
        self.assertEqual(result["run_id"], "fixture-run")
        self.assertEqual(result["started_at"], "2030-01-01T00:00:00Z")
        self.assertEqual(result["finished_at"], "2030-01-01T00:01:00Z")

    def test_run_record_rejects_host_result_for_another_scenario(self):
        record = {"run_id": "fixture-run", "scenario_id": "B1"}
        host_result = {
            "run_id": "fixture-run", "scenario": "B2", "agent_model": "m",
            "agent_version": "v", "prompt_version": "p", "prompt_text": "t",
            "prompt_sha256": "h", "temperature": "not controllable",
            "observed_request_count": None, "request_count_status": "unknown",
            "tool_transcript_path": "fixture/path",
        }
        with self.assertRaisesRegex(ValueError, "does not match"):
            apply_gemini_run_record_schema(record, host_result, {})

    def test_fake_key_is_absent_from_written_run_record_and_report_envelope(self):
        # Synthetic fixture artifacts only; the key value must never be persisted.
        fake_key = "fixture-gemini-key-NEVER-WRITE-44"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            with patch.dict(os.environ, {"GEMINI_API_KEY": fake_key}):
                record = sanitize_gemini_run_record({"run_id": "fixture-run",
                    "failure": f"fixture exception contained {fake_key}"})
                envelope = real_unlabeled_report_record(
                    {"run_id": "fixture-run", "scenario_id": "B1"},
                    {"report": f"synthetic fixture {fake_key}"})
            run_record_path = root / "run-record.json"
            report_path = root / "report-envelope.json"
            run_record_path.write_text(json.dumps(record), encoding="utf-8")
            report_path.write_text(json.dumps(envelope), encoding="utf-8")
            for path in (run_record_path, report_path):
                self.assertNotIn(fake_key, path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()

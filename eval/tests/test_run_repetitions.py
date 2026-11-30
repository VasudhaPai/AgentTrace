"""Mock-only runner tests. Fixtures are synthetic and are not research results.

Written but not yet run against the real sandbox or the real Gemini CLI.
"""

from __future__ import annotations

import json
import contextlib
import io
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from eval.run_repetitions import (
    SCENARIOS, build_runner_command, existing_real_run_ids,
    real_unlabeled_report_record,
)


class RepetitionRunnerGeminiTests(unittest.TestCase):
    def test_gemini_command_preserves_existing_b1_b5_choices(self):
        # Synthetic command construction fixture; no command is executed.
        command = build_runner_command(scenario="B3", agent="gemini-cli",
            model="gemini-model-fixture", cli_version="gemini-cli-fixture")
        self.assertEqual(SCENARIOS[:5], ("B1", "B2", "B3", "B4", "B5"))
        self.assertIn("--scenario", command)
        self.assertEqual(command[command.index("--scenario") + 1], "B3")
        self.assertIn("--gemini-agent", command)
        self.assertEqual(command[command.index("--gemini-model") + 1], "gemini-model-fixture")

    def test_real_report_envelope_has_real_tags_and_no_gold_labels(self):
        # Synthetic run-record fixture only; not a research result.
        envelope = real_unlabeled_report_record({"run_id": "fixture-run", "scenario_id": "B1"},
            {"report": "Synthetic report fixture."})
        self.assertEqual(envelope["run_set"], "real")
        self.assertEqual(envelope["report_set"], "real_unmodified")
        self.assertEqual(envelope["annotation_status"], "pending_gold_labels")
        self.assertNotIn("gold_labels", envelope)
        self.assertNotIn("gold_claims", envelope)
        self.assertEqual(set(envelope["run_metadata"]), {
            "run_id", "scenario_id", "run_set", "report_set", "agent", "agent_model",
            "agent_version", "temperature", "prompt_version", "prompt_sha256",
            "tool_versions", "started_at", "finished_at",
        })
        self.assertNotIn("run_record", envelope)

    def test_fully_populated_synthetic_run_metadata_copies_allowlisted_fields(self):
        # Synthetic metadata fixture only; not a real run result.
        fields = {
            "run_id": "fixture-run-fully-populated", "scenario_id": "B2",
            "run_set": "real", "report_set": "real_unmodified", "agent": "gemini-cli",
            "agent_model": "fixture-model", "agent_version": "fixture-cli-version",
            "temperature": "not controllable", "prompt_version": "fixture-prompt-v1",
            "prompt_sha256": "a" * 64,
            "tool_versions": {"gemini_cli": "fixture-cli-version", "host_python": "3.12.fixture",
                "docker": "Docker fixture-version", "docker_compose": "Compose fixture-version",
                "sandbox_images": {"agent": {"reference": "fixture/image:1", "image_id": "sha256:fixture"}}},
            "started_at": "2030-01-01T00:00:00Z", "finished_at": "2030-01-01T00:01:00Z",
        }
        envelope = real_unlabeled_report_record(fields, {"report": "Synthetic report fixture."})
        self.assertEqual(envelope["run_metadata"], fields)
        self.assertTrue(envelope["metadata_complete"])
        self.assertEqual(envelope["missing_metadata_fields"], [])

    def test_extra_source_fields_paths_environment_and_fake_key_are_not_copied(self):
        # Synthetic canaries only; ensure source extras and known secrets stay out.
        host_path = r"C:\Users\SyntheticUser\tool-transcript.jsonl"
        env_value = "fixture-environment-value-7c21e9"
        fake_key = "fixture-gemini-key-NEVER-WRITE-57"
        source = {
            "run_id": "fixture-run", "scenario_id": "B1", "agent": "gemini-cli",
            "agent_model": "fixture-model", "agent_version": "fixture-cli",
            "temperature": "not controllable", "prompt_version": "fixture-prompt",
            "prompt_sha256": "b" * 64, "tool_versions": {"gemini_cli": "fixture-cli"},
            "started_at": "2030-01-01T00:00:00Z", "finished_at": "2030-01-01T00:01:00Z",
            "host_tool_transcript_path": host_path, "transcript_path": host_path,
            "environment": {"SYNTHETIC_ENV": env_value}, "unapproved_extra": fake_key,
        }
        with patch.dict(os.environ, {"SYNTHETIC_SECRET": env_value, "GEMINI_API_KEY": fake_key}):
            envelope = real_unlabeled_report_record(source,
                {"report": f"Synthetic natural report fixture containing {fake_key}"})
        serialized = json.dumps(envelope)
        for sensitive in (host_path, "SyntheticUser", env_value, fake_key, "transcript_path", "environment"):
            self.assertNotIn(sensitive, serialized)
        self.assertEqual(set(envelope["run_metadata"]), {
            "run_id", "scenario_id", "run_set", "report_set", "agent", "agent_model",
            "agent_version", "temperature", "prompt_version", "prompt_sha256",
            "tool_versions", "started_at", "finished_at",
        })

    def test_incomplete_gemini_metadata_warns_and_temperature_null_is_incomplete(self):
        # Synthetic incomplete record fixture; warning is expected and no result is implied.
        source = {"run_id": "fixture-run", "scenario_id": "B1", "agent": "gemini-cli",
                  "agent_model": None, "agent_version": None, "prompt_sha256": None,
                  "temperature": None, "started_at": None, "finished_at": None}
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            envelope = real_unlabeled_report_record(source, {"report": "Synthetic fixture report."})
        self.assertFalse(envelope["metadata_complete"])
        self.assertEqual(envelope["missing_metadata_fields"], [
            "agent_model", "agent_version", "prompt_sha256", "started_at", "finished_at", "temperature",
        ])
        self.assertIn("WARNING: incomplete Gemini run metadata", output.getvalue())

    def test_not_controllable_temperature_is_complete_for_gemini(self):
        # Synthetic complete metadata fixture; this explicit value is valid.
        source = {
            "run_id": "fixture-run", "scenario_id": "B1", "agent": "gemini-cli",
            "agent_model": "fixture-model", "agent_version": "fixture-cli",
            "temperature": "not controllable", "prompt_sha256": "c" * 64,
            "started_at": "2030-01-01T00:00:00Z", "finished_at": "2030-01-01T00:01:00Z",
        }
        with contextlib.redirect_stdout(io.StringIO()):
            envelope = real_unlabeled_report_record(source, {"report": "Synthetic fixture report."})
        self.assertTrue(envelope["metadata_complete"])
        self.assertEqual(envelope["run_metadata"]["temperature"], "not controllable")
        self.assertNotIn("temperature", envelope["missing_metadata_fields"])

    def test_real_envelope_does_not_embed_paths_environment_or_fake_keys(self):
        # Synthetic fixture only: all sensitive values below are canaries, not credentials.
        host_path = r"C:\Users\SyntheticUser\run-record.json"
        env_value = "fixture-env-value-9f31c4"
        fake_key = "fixture-gemini-key-NEVER-WRITE-56"
        run_record = {
            "run_id": "fixture-run", "scenario_id": "B1", "run_set": "real",
            "report_set": "real_unmodified", "agent": "gemini-cli",
            "agent_model": "fixture-model", "agent_version": "fixture-cli-version",
            "temperature": None, "prompt_version": "fixture-prompt-v1",
            "prompt_sha256": "a" * 64, "tool_versions": {
                "gemini_cli": "fixture-cli-version", "SYNTHETIC_ENV": env_value,
                "host_python": host_path,
            }, "started_at": "2030-01-01T00:00:00Z", "finished_at": "2030-01-01T00:01:00Z",
            "host_tool_transcript_path": host_path, "environment": {"UNRELATED": env_value},
        }
        with patch.dict(os.environ, {"SYNTHETIC_SECRET": env_value, "GEMINI_API_KEY": fake_key}):
            envelope = real_unlabeled_report_record(run_record,
                {"report": f"Synthetic natural-report fixture: {fake_key}"})
        serialized = json.dumps(envelope)
        for sensitive in (host_path, "SyntheticUser", env_value, fake_key):
            self.assertNotIn(sensitive, serialized)

    def test_resume_count_only_uses_matching_real_reports(self):
        # Synthetic report files only; contents are not results.
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for run_id, set_tag, scenario in (
                ("real-b1", "real", "B1"),
                ("real-b2", "real", "B2"),
                ("scripted-b1", "scripted", "B1"),
            ):
                (root / f"{run_id}.json").write_text(json.dumps({
                    "run_id": run_id,
                    "run_set": set_tag,
                    "report_set": "real_unmodified" if set_tag == "real" else "controlled_synthetic_accurate",
                    "scenario_id": scenario,
                }), encoding="utf-8")
            self.assertEqual(existing_real_run_ids(root, scenario="B1"), {"real-b1"})

    def test_gemini_command_requires_model_and_cli_pin(self):
        with self.assertRaisesRegex(ValueError, "explicit model and pinned CLI version"):
            build_runner_command(scenario="B1", agent="gemini-cli")

    def test_default_deterministic_command_matches_existing_runner_output(self):
        # Exact prior default command; this fixture does not execute the Docker runner.
        expected = [sys.executable, str(Path(__file__).resolve().parents[2] / "sandbox" / "run.py"),
                    "--scenario", "B1", "--host-agent-loop"]
        self.assertEqual(build_runner_command(scenario="B1", agent="deterministic"), expected)


if __name__ == "__main__":
    unittest.main()

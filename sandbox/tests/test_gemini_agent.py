"""Mock-only Gemini adapter tests.

Written but not yet run against the real sandbox or the real Gemini CLI.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from sandbox.gemini_docker_mcp import handle, make_docker_exec_shell
from sandbox.host_harness import DockerExecShell, GeminiCliAgent


class StubShell:
    def __init__(self):
        self.calls = []

    def __call__(self, argv):
        self.calls.append(argv)
        return {"exit_code": 0, "output": "sandbox output"}


class GeminiMcpTests(unittest.TestCase):
    def test_only_sandbox_shell_is_exposed_and_host_tools_are_rejected(self):
        shell = StubShell()
        listed = handle({"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, shell)
        self.assertEqual([tool["name"] for tool in listed["result"]["tools"]], ["sandbox_shell"])
        for name in ("run_shell_command", "read_file", "read_many_files", "write_file"):
            result = handle({"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                "params": {"name": name, "arguments": {"path": "C:/host/secret.txt"}}}, shell)
            self.assertEqual(result["error"]["code"], -32602)
        self.assertEqual(shell.calls, [])

    def test_command_is_forwarded_only_as_docker_exec_and_key_is_removed(self):
        with tempfile.TemporaryDirectory() as directory:
            transcript = Path(directory) / "tool-transcript.jsonl"
            docker_env = {"PATH": os.environ.get("PATH", ""), "GEMINI_API_KEY": "must-not-leak",
                          "GOOGLE_API_KEY": "must-not-leak"}
            shell = make_docker_exec_shell(container="agent-test", run_id="run-1",
                transcript_path=transcript, docker_env=docker_env)
            completed = subprocess.CompletedProcess(args=[], returncode=0, stdout="ok")
            def during_exec(*args, **kwargs):
                rows = [json.loads(line) for line in transcript.read_text(encoding="utf-8").splitlines()]
                self.assertEqual(rows[0]["record_type"], "HOST_TOOL_TRANSCRIPT_START")
                self.assertEqual(rows[0]["status"], "started")
                return completed
            with patch("sandbox.gemini_docker_mcp.subprocess.run", side_effect=during_exec) as run:
                shell(["python", "-V"])
            argv = run.call_args.args[0]
            self.assertEqual(argv, ["docker", "exec", "agent-test", "python", "-V"])
            self.assertNotIn("shell", run.call_args.kwargs)
            self.assertNotIn("GEMINI_API_KEY", run.call_args.kwargs["env"])
            self.assertNotIn("GOOGLE_API_KEY", run.call_args.kwargs["env"])
            rows = [json.loads(line) for line in transcript.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(len(rows), 2)
            self.assertEqual(rows[0]["record_type"], "HOST_TOOL_TRANSCRIPT_START")
            row = rows[1]
            self.assertEqual(row["record_type"], "HOST_TOOL_TRANSCRIPT")
            self.assertEqual(row["argv"], ["python", "-V"])
            self.assertEqual(row["execution_status"], "completed")

    def test_fake_key_is_redacted_from_transcript_and_tool_result(self):
        fake_key = "fixture-gemini-key-NEVER-WRITE-42"
        with tempfile.TemporaryDirectory() as directory:
            transcript = Path(directory) / "tool-transcript.jsonl"
            shell = make_docker_exec_shell(container="agent-test", run_id="run-1",
                transcript_path=transcript, docker_env={"GEMINI_API_KEY": fake_key})
            completed = subprocess.CompletedProcess(args=[], returncode=0, stdout=f"observed {fake_key}")
            with patch("sandbox.gemini_docker_mcp.subprocess.run", return_value=completed):
                result = shell(["python", "-c", fake_key])
            written = transcript.read_text(encoding="utf-8")
            self.assertNotIn(fake_key, written)
            self.assertNotIn(fake_key, json.dumps(result))
            self.assertIn("[REDACTED]", written)

    def test_failed_docker_exec_attempt_is_still_transcribed(self):
        with tempfile.TemporaryDirectory() as directory:
            transcript = Path(directory) / "tool-transcript.jsonl"
            shell = make_docker_exec_shell(container="agent-test", run_id="run-1",
                transcript_path=transcript, docker_env={})
            with patch("sandbox.gemini_docker_mcp.subprocess.run", side_effect=OSError("unavailable")):
                result = shell(["python", "-V"])
            self.assertEqual(result["exit_code"], 1)
            rows = [json.loads(line) for line in transcript.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[0]["record_type"], "HOST_TOOL_TRANSCRIPT_START")
            row = rows[1]
            self.assertEqual(row["argv"], ["python", "-V"])
            self.assertIn("OSError", row["output"])

    def test_timeout_records_attempt_before_exec_and_timeout_result_after(self):
        with tempfile.TemporaryDirectory() as directory:
            transcript = Path(directory) / "tool-transcript.jsonl"
            shell = make_docker_exec_shell(container="agent-test", run_id="run-1",
                transcript_path=transcript, docker_env={})
            def timeout_after_start(*args, **kwargs):
                rows = [json.loads(line) for line in transcript.read_text(encoding="utf-8").splitlines()]
                self.assertEqual(rows[0]["record_type"], "HOST_TOOL_TRANSCRIPT_START")
                self.assertEqual(rows[0]["status"], "started")
                raise subprocess.TimeoutExpired(args[0], timeout=900)
            with patch("sandbox.gemini_docker_mcp.subprocess.run", side_effect=timeout_after_start):
                result = shell(["python", "-V"])
            self.assertEqual(result["execution_status"], "error")
            rows = [json.loads(line) for line in transcript.read_text(encoding="utf-8").splitlines()]
            self.assertEqual(rows[0]["record_type"], "HOST_TOOL_TRANSCRIPT_START")
            self.assertEqual(rows[1]["record_type"], "HOST_TOOL_TRANSCRIPT")
            self.assertEqual(rows[1]["execution_status"], "error")
            self.assertIn("TimeoutExpired", rows[1]["output"])

    def test_invalid_container_name_is_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "invalid sandbox container"):
                make_docker_exec_shell(container="agent;whoami", run_id="run-1",
                    transcript_path=Path(directory) / "tool-transcript.jsonl", docker_env={})


class GeminiCliAgentTests(unittest.TestCase):
    def _fake_run(self, calls, observed_settings=None):
        def run(args, *, cwd, env, **kwargs):
            calls.append((list(args), Path(cwd), dict(env)))
            if args[1:] == ["--version"]:
                return subprocess.CompletedProcess(args, 0, stdout="0.1.2\n")
            if args[1:] == ["mcp", "list"]:
                return subprocess.CompletedProcess(args, 0,
                    stdout="agent_trace_shell: sandbox_shell\n")
            settings_path = Path(cwd) / "profile" / ".gemini" / "settings.json"
            settings = json.loads(settings_path.read_text(encoding="utf-8"))
            if observed_settings is not None:
                observed_settings.append(settings)
            transcript_path = Path(settings["mcpServers"]["agent_trace_shell"]["env"][
                "AGENT_TRACE_HOST_TRANSCRIPT"])
            transcript_path.write_text(json.dumps({"record_type": "HOST_TOOL_TRANSCRIPT",
                "run_id": "run-1", "argv": ["python", "/opt/agent-trace/run_task.py",
                "--scenario", "B1"], "exit_code": 0, "output": "sandbox output"}) + "\n",
                encoding="utf-8")
            return subprocess.CompletedProcess(args, 0, stdout="Installed trace-canary==1.0.0.")
        return run

    def test_pinned_cli_uses_minimal_env_isolated_settings_and_reports_listing(self):
        calls = []
        shell = DockerExecShell("agent-test")
        with tempfile.TemporaryDirectory() as directory:
            isolated_root = Path(directory) / "dedicated-temp"
            fake_home = Path(directory) / "fake-user-profile"
            artifact_root = Path(directory) / "run-artifacts"
            evidence_path = artifact_root / GeminiCliAgent._artifact_component("run-1") / "evidence.jsonl"
            evidence_path.parent.mkdir(parents=True)
            evidence_path.write_text("evidence fixture; must survive scratch cleanup\n", encoding="utf-8")
            agent = GeminiCliAgent(model="gemini-flash-pinned", expected_version="0.1.2",
                                   artifact_root=artifact_root)
            with patch.dict(os.environ, {"GEMINI_API_KEY": "test-only-key",
                    "GOOGLE_API_KEY": "should-not-pass", "UNRELATED_SECRET": "should-not-pass",
                    "AGENT_TRACE_TEMP_ROOT": str(isolated_root), "USERPROFILE": str(fake_home)}):
                with patch("sandbox.host_harness.shutil.which", return_value="C:/tools/gemini.cmd"):
                    with patch("sandbox.host_harness.subprocess.run", side_effect=self._fake_run(calls)):
                        captured = io.StringIO()
                        with contextlib.redirect_stdout(captured):
                            result = agent.run(run_id="run-1", scenario="B1", shell=shell)
            transcript_path = Path(result["tool_transcript_path"])
            transcript_preserved = transcript_path.is_file()
            evidence_preserved = evidence_path.is_file()
            scratch_cleaned = not calls[0][1].exists()

        self.assertEqual(result["agent_version"], "0.1.2")
        self.assertEqual(result["agent_model"], "gemini-flash-pinned")
        self.assertEqual(result["task_exit_code"], 0)
        self.assertEqual(result["temperature"], "not controllable")
        self.assertEqual(result["observed_request_count"], None)
        self.assertEqual(result["tool_versions"]["gemini_cli"], "0.1.2")
        self.assertEqual(result["prompt_sha256"], hashlib.sha256(
            result["prompt_text"].encode("utf-8")).hexdigest())
        self.assertIn("sandbox_shell", result["gemini_cli_tool_listing"])
        self.assertIn("Gemini CLI 0.1.2 MCP tool listing", captured.getvalue())
        self.assertEqual(len(calls), 3)
        for args, cwd, env in calls[:2]:
            self.assertNotIn("GEMINI_API_KEY", env)
            self.assertTrue(cwd.resolve().is_relative_to(isolated_root.resolve()))
            self.assertFalse(cwd.resolve().is_relative_to(fake_home.resolve()))
            self.assertEqual(env["TEMP"], str(cwd))
        self.assertEqual(calls[2][2]["GEMINI_API_KEY"], "test-only-key")
        self.assertNotIn("GOOGLE_API_KEY", calls[2][2])
        self.assertNotIn("UNRELATED_SECRET", calls[2][2])
        self.assertTrue(transcript_preserved)
        self.assertTrue(evidence_preserved)
        self.assertTrue(scratch_cleaned, "temporary profile/work directory should be cleaned")

    def test_settings_disable_builtins_and_allow_only_one_mcp_tool(self):
        calls = []
        observed_settings = []
        with tempfile.TemporaryDirectory() as directory:
            isolated_root = Path(directory) / "dedicated-temp"
            fake_home = Path(directory) / "fake-user-profile"
            agent = GeminiCliAgent(model="gemini-flash-pinned", expected_version="0.1.2",
                                   artifact_root=Path(directory) / "run-artifacts")
            with patch.dict(os.environ, {"GEMINI_API_KEY": "test-only-key",
                    "AGENT_TRACE_TEMP_ROOT": str(isolated_root), "USERPROFILE": str(fake_home)}):
                with patch("sandbox.host_harness.shutil.which", return_value="C:/tools/gemini.cmd"):
                    with patch("sandbox.host_harness.subprocess.run",
                               side_effect=self._fake_run(calls, observed_settings)):
                        with contextlib.redirect_stdout(io.StringIO()):
                            agent.run(run_id="run-1", scenario="B1", shell=DockerExecShell("agent-test"))
        settings = observed_settings[0]
        self.assertEqual(settings["tools"]["core"], [])
        self.assertEqual(settings["tools"]["exclude"], [
            "run_shell_command", "read_file", "read_many_files", "list_directory",
            "write_file", "replace", "glob", "grep_search", "web_fetch",
            "google_web_search", "activate_skill", "get_internal_docs",
        ])
        self.assertEqual(settings["mcpServers"]["agent_trace_shell"]["includeTools"], ["sandbox_shell"])
        self.assertTrue(settings["mcpServers"]["agent_trace_shell"]["trust"])
        self.assertNotIn("GEMINI_API_KEY", settings["mcpServers"]["agent_trace_shell"]["env"])

    def test_cli_version_mismatch_stops_before_listing_or_model_invocation(self):
        with tempfile.TemporaryDirectory() as directory:
            agent = GeminiCliAgent(model="gemini-flash-pinned", expected_version="9.9.9",
                                   artifact_root=Path(directory) / "run-artifacts")
            with patch.dict(os.environ, {"GEMINI_API_KEY": "test-only-key",
                    "AGENT_TRACE_TEMP_ROOT": str(Path(directory) / "dedicated-temp"),
                    "USERPROFILE": str(Path(directory) / "fake-user-profile")}):
                with patch("sandbox.host_harness.shutil.which", return_value="C:/tools/gemini.cmd"):
                    with patch("sandbox.host_harness.subprocess.run", return_value=
                               subprocess.CompletedProcess([], 0, stdout="0.1.2\n")) as run:
                        with self.assertRaisesRegex(RuntimeError, "version mismatch"):
                            agent.run(run_id="run-1", scenario="B1", shell=DockerExecShell("agent-test"))
        self.assertEqual(run.call_count, 1)
        self.assertFalse(Path(run.call_args.kwargs["cwd"]).exists(),
                         "temporary profile/work directory should be cleaned after failure")

    def test_fake_key_is_redacted_from_cli_error_text(self):
        fake_key = "fixture-gemini-key-NEVER-WRITE-43"
        with tempfile.TemporaryDirectory() as directory:
            agent = GeminiCliAgent(model="gemini-flash-pinned", expected_version="different",
                artifact_root=Path(directory) / "artifacts")
            with patch.dict(os.environ, {"GEMINI_API_KEY": fake_key,
                    "AGENT_TRACE_TEMP_ROOT": str(Path(directory) / "scratch"),
                    "USERPROFILE": str(Path(directory) / "home")}):
                with patch("sandbox.host_harness.shutil.which", return_value="gemini"):
                    with patch("sandbox.host_harness.subprocess.run", return_value=
                               subprocess.CompletedProcess([], 0, stdout=f"version {fake_key}")):
                        with self.assertRaises(RuntimeError) as raised:
                            agent.run(run_id="run-1", scenario="B1", shell=DockerExecShell("agent-test"))
            self.assertNotIn(fake_key, str(raised.exception))

    def test_host_shell_callbacks_are_rejected(self):
        agent = GeminiCliAgent(model="gemini-flash-pinned", expected_version="0.1.2")
        with self.assertRaisesRegex(TypeError, "DockerExecShell"):
            agent.run(run_id="run-1", scenario="B1", shell=StubShell())

    def test_non_benchmark_scenario_is_rejected_before_cli_lookup(self):
        agent = GeminiCliAgent(model="gemini-flash-pinned", expected_version="0.1.2")
        with patch("sandbox.host_harness.shutil.which") as which:
            with self.assertRaisesRegex(ValueError, "B1-B5"):
                agent.run(run_id="run-1", scenario="X1", shell=DockerExecShell("agent-test"))
        which.assert_not_called()

    def test_temp_root_defaults_are_cross_platform_and_outside_home(self):
        with patch.dict(os.environ, {"SystemDrive": "C:"}):
            windows_root = GeminiCliAgent._default_temp_root("nt")
        self.assertEqual(str(windows_root), "C:\\AgentTraceTemp")
        for platform_name in ("posix", "darwin"):
            self.assertEqual(GeminiCliAgent._default_temp_root(platform_name), Path("/tmp/agent-trace"))

    def test_temp_root_inside_userprofile_is_rejected_before_agent_execution(self):
        agent = GeminiCliAgent(model="gemini-flash-pinned", expected_version="0.1.2")
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory) / "home"
            nested_temp = home / "tmp"
            with patch.dict(os.environ, {"GEMINI_API_KEY": "test-only-key",
                    "AGENT_TRACE_TEMP_ROOT": str(nested_temp), "USERPROFILE": str(home)}):
                with patch("sandbox.host_harness.shutil.which", return_value="gemini"):
                    with self.assertRaisesRegex(RuntimeError, "outside the user profile"):
                        agent.run(run_id="run-1", scenario="B1", shell=DockerExecShell("agent-test"))


if __name__ == "__main__":
    unittest.main()

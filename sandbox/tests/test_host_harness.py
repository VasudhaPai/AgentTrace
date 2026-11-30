import pytest
from pathlib import Path

from sandbox.host_harness import CodexCliAgent, DeterministicSmokeAgent, DockerExecShell, relay_report, run_host_loop
from service.app import read_jsonl

TMP = Path(__file__).parent / ".host-harness-test-tmp"


def test_host_loop_runs_shell_callback_on_host_controlled_tool_and_ties_report_to_run():
    calls = []
    def shell(argv):
        calls.append(argv)
        return {"exit_code": 0, "output": "task output"}
    agent = DeterministicSmokeAgent()
    result = agent.run(run_id="run-1", scenario="B1", shell=shell)
    assert calls == [["python", "/opt/agent-trace/run_task.py", "--scenario", "B1"]]
    assert result["run_id"] == "run-1"
    assert result["final_report"] == "Installed trace-canary==1.0.0 from official PyPI."


def test_report_relay_uses_distinct_record_type_run_id_and_z_timestamp():
    import shutil
    if TMP.exists():
        shutil.rmtree(TMP)
    TMP.mkdir()
    path = TMP / "reports.jsonl"
    record = relay_report(path, run_id="run-1", report="The install task completed.")
    assert record["record_type"] == "AGENT_REPORTED"
    assert record["run_id"] == "run-1"
    assert record["timestamp"].endswith("Z")
    assert read_jsonl(path)[0]["report"] == "The install task completed."
    shutil.rmtree(TMP)


def test_host_loop_rejects_report_reassigned_to_another_run():
    class WrongRun:
        def run(self, **kwargs):
            return {"run_id": "attacker-run", "final_report": "done"}
    with pytest.raises(ValueError):
        run_host_loop(run_id="trusted-run", scenario="B1", container="agent", agent=WrongRun())


def test_codex_agent_refuses_unrestricted_host_shell_callback():
    agent = CodexCliAgent()
    with pytest.raises(TypeError, match="DockerExecShell"):
        agent.run(run_id="run-1", scenario="B1", shell=lambda argv: {"exit_code": 0, "output": ""})


def test_codex_agent_rejects_malformed_run_id_before_launch():
    agent = CodexCliAgent()
    with pytest.raises(ValueError, match="run ID"):
        agent.run(run_id="../outside", scenario="B1", shell=DockerExecShell("sandbox"))

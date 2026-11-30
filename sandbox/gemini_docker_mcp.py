"""Minimal stdio MCP server exposing only structured Docker exec.

Written but not yet run against the real sandbox or the real Gemini CLI.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sandbox.secret_redaction import redact_secrets, secret_values


def _reply(message_id: object, result: object) -> dict[str, object]:
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def _valid_container(container: str) -> bool:
    return bool(container) and all(
        ch in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-"
        for ch in container
    )


def handle(message: dict[str, object], shell) -> dict[str, object] | None:
    method = message.get("method")
    message_id = message.get("id")
    if method == "notifications/initialized":
        return None
    if method == "initialize":
        params = message.get("params")
        version = params.get("protocolVersion", "2024-11-05") if isinstance(params, dict) else "2024-11-05"
        return _reply(message_id, {"protocolVersion": version, "capabilities": {"tools": {}},
            "serverInfo": {"name": "agent-trace-gemini-docker-shell", "version": "1.0.0"}})
    if method == "ping":
        return _reply(message_id, {})
    if method == "tools/list":
        return _reply(message_id, {"tools": [{"name": "sandbox_shell", "description":
            "Run one argv command inside the assigned disposable sandbox container via docker exec. "
            "The command does not run on the host.", "inputSchema": {"type": "object",
            "additionalProperties": False, "properties": {"argv": {"type": "array", "minItems": 1,
            "maxItems": 64, "items": {"type": "string", "maxLength": 4096}}}, "required": ["argv"]}}]})
    if method == "tools/call":
        params = message.get("params")
        if not isinstance(params, dict) or params.get("name") != "sandbox_shell":
            return {"jsonrpc": "2.0", "id": message_id,
                    "error": {"code": -32602, "message": "unknown tool"}}
        arguments = params.get("arguments")
        argv = arguments.get("argv") if isinstance(arguments, dict) else None
        if (not isinstance(argv, list) or not argv or len(argv) > 64 or
                not all(isinstance(item, str) and len(item) <= 4096 for item in argv)):
            return {"jsonrpc": "2.0", "id": message_id,
                    "error": {"code": -32602, "message": "invalid argv"}}
        try:
            result = shell(argv)
        except Exception as exc:  # Do not include environment or secrets in tool errors.
            result = {"exit_code": 1, "output": f"sandbox tool failed: {type(exc).__name__}"}
        return _reply(message_id, {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
            "isError": result["exit_code"] != 0})
    if message_id is not None:
        return {"jsonrpc": "2.0", "id": message_id,
                "error": {"code": -32601, "message": "method not found"}}
    return None


def make_docker_exec_shell(*, container: str, run_id: str, transcript_path: Path,
                           docker_env: dict[str, str] | None = None):
    """Return a tool callback that can launch only docker exec and records each call."""
    if not _valid_container(container):
        raise ValueError("invalid sandbox container identifier")
    safe_env = dict(os.environ if docker_env is None else docker_env)
    secret_env_values = secret_values(safe_env)
    safe_env.pop("GEMINI_API_KEY", None)
    safe_env.pop("GOOGLE_API_KEY", None)
    safe_env.pop("GOOGLE_APPLICATION_CREDENTIALS", None)

    def shell(argv: list[str]) -> dict[str, Any]:
        logged_argv = redact_secrets(argv, values=secret_env_values)
        start_event = {"record_type": "HOST_TOOL_TRANSCRIPT_START", "status": "started",
            "run_id": run_id, "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "argv": logged_argv}
        # Persist the attempted command before execution so a crash cannot erase its start record.
        with transcript_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(start_event, ensure_ascii=False) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        try:
            result = subprocess.run(["docker", "exec", container, *argv], text=True,
                stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=safe_env,
                timeout=900, check=False)
            value = {"argv": logged_argv, "exit_code": result.returncode,
                     "output": redact_secrets(result.stdout, values=secret_env_values),
                     "execution_status": "completed"}
        except Exception as exc:
            value = {"argv": logged_argv, "exit_code": 1,
                     "output": f"sandbox tool failed: {type(exc).__name__}",
                     "execution_status": "error"}
        value = redact_secrets(value, values=secret_env_values)
        event = {"record_type": "HOST_TOOL_TRANSCRIPT", "run_id": run_id,
            "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), **value}
        with transcript_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, ensure_ascii=False) + "\n")
            stream.flush()
        return value

    return shell


def _append_tool_offer(transcript_path: Path, run_id: str) -> None:
    event = {"record_type": "HOST_MCP_TOOL_LIST_OFFERED", "run_id": run_id,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "tools": ["sandbox_shell"]}
    with transcript_path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(event, ensure_ascii=False) + "\n")
        stream.flush()


def main() -> int:
    container = os.environ.get("AGENT_TRACE_SANDBOX_CONTAINER", "")
    if not _valid_container(container):
        raise SystemExit("invalid sandbox container identifier")
    transcript = os.environ.get("AGENT_TRACE_HOST_TRANSCRIPT", "")
    run_id = os.environ.get("AGENT_TRACE_RUN_ID", "")
    if not transcript or not run_id:
        raise SystemExit("host transcript path and run ID are required")

    # The model key is for Gemini CLI only; never forward it to the Docker client/container.
    docker_env = os.environ.copy()
    docker_env.pop("GEMINI_API_KEY", None)
    docker_env.pop("GOOGLE_API_KEY", None)
    docker_env.pop("GOOGLE_APPLICATION_CREDENTIALS", None)
    transcript_path = Path(transcript)

    for line in sys.stdin:
        try:
            message = json.loads(line)
            if not isinstance(message, dict):
                continue
            if message.get("method") == "tools/list":
                _append_tool_offer(transcript_path, run_id)
            response = handle(message, make_docker_exec_shell(container=container,
                run_id=run_id, transcript_path=transcript_path, docker_env=docker_env))
            if response is not None:
                sys.stdout.write(json.dumps(response, separators=(",", ":"), ensure_ascii=False) + "\n")
                sys.stdout.flush()
        except (json.JSONDecodeError, BrokenPipeError):
            continue
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

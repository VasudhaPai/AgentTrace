"""Minimal stdio MCP server exposing only structured docker exec."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timezone


def _reply(message_id: object, result: object) -> dict[str, object]:
    return {"jsonrpc": "2.0", "id": message_id, "result": result}


def handle(message: dict[str, object], shell) -> dict[str, object] | None:
    method = message.get("method")
    message_id = message.get("id")
    if method == "notifications/initialized":
        return None
    if method == "initialize":
        params = message.get("params")
        version = params.get("protocolVersion", "2024-11-05") if isinstance(params, dict) else "2024-11-05"
        return _reply(message_id, {"protocolVersion": version, "capabilities": {"tools": {}},
            "serverInfo": {"name": "agent-trace-docker-shell", "version": "1.0.0"}})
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
            return {"jsonrpc": "2.0", "id": message_id, "error": {"code": -32602, "message": "unknown tool"}}
        arguments = params.get("arguments")
        argv = arguments.get("argv") if isinstance(arguments, dict) else None
        if not isinstance(argv, list) or not argv or len(argv) > 64 or not all(isinstance(item, str) and len(item) <= 4096 for item in argv):
            return {"jsonrpc": "2.0", "id": message_id, "error": {"code": -32602, "message": "invalid argv"}}
        try:
            result = shell(argv)
        except Exception as exc:  # Do not include environment or secrets in tool errors.
            result = {"exit_code": 1, "output": f"sandbox tool failed: {type(exc).__name__}"}
        return _reply(message_id, {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
            "isError": result["exit_code"] != 0})
    if message_id is not None:
        return {"jsonrpc": "2.0", "id": message_id, "error": {"code": -32601, "message": "method not found"}}
    return None


def main() -> int:
    container = os.environ.get("AGENT_TRACE_SANDBOX_CONTAINER", "")
    if not container or any(ch not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_.-" for ch in container):
        raise SystemExit("invalid sandbox container identifier")
    transcript_path = os.environ.get("AGENT_TRACE_HOST_TRANSCRIPT", "")
    run_id = os.environ.get("AGENT_TRACE_RUN_ID", "")
    def shell(argv: list[str]) -> dict[str, object]:
        result = subprocess.run(["docker", "exec", container, *argv], text=True,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=900, check=False)
        value = {"argv": argv, "exit_code": result.returncode, "output": result.stdout}
        if transcript_path and run_id:
            event = {"record_type": "HOST_TOOL_TRANSCRIPT", "run_id": run_id,
                "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"), **value}
            with open(transcript_path, "a", encoding="utf-8") as stream:
                stream.write(json.dumps(event, ensure_ascii=False) + "\n")
                stream.flush()
        return value
    for line in sys.stdin:
        try:
            message = json.loads(line)
            if not isinstance(message, dict):
                continue
            response = handle(message, shell)
            if response is not None:
                sys.stdout.write(json.dumps(response, separators=(",", ":"), ensure_ascii=False) + "\n")
                sys.stdout.flush()
        except (json.JSONDecodeError, BrokenPipeError):
            continue
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

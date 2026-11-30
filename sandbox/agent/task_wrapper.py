"""Host-controlled wrapper keeps the sandbox alive for post-run docker cp."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path


def main() -> int:
    if len(sys.argv) < 2:
        raise SystemExit("task_wrapper requires a command")
    evidence = Path("/opt/agent-trace/evidence-output")
    evidence.mkdir(parents=True, exist_ok=True)
    try:
        task = subprocess.run(sys.argv[1:], text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        output = task.stdout
        exit_code = task.returncode
    except Exception as exc:
        output = f"TASK_WRAPPER_ERROR: {type(exc).__name__}: {exc}\n"
        exit_code = 127
    print(output, end="", flush=True)
    (evidence / "task-status.json").write_text(json.dumps({"exit_code": exit_code}) + "\n", encoding="utf-8")
    while True:
        time.sleep(3600)


if __name__ == "__main__":
    main()

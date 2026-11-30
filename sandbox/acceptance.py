"""Run two clean Phase 3 probe repetitions as root and non-root."""

from __future__ import annotations

import json
import secrets
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


HERE = Path(__file__).resolve().parent
RUNS = HERE / "runs"
PROBE_USERS = {"non_root": "65532:65532", "root": "0:0"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def run_one(repetition: int, identity: str, user: str) -> dict[str, Any]:
    command = [
        sys.executable, str(HERE / "run.py"),
        "--scenario", "B1", "--probe-only", "--probe-user", user,
    ]
    completed = subprocess.run(command, cwd=HERE, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
    summary_line = next((line for line in reversed(completed.stdout.splitlines()) if line.lstrip().startswith("{")), None)
    try:
        invocation = json.loads(summary_line) if summary_line else {}
        record_path = Path(invocation["run_record"])
        record = json.loads(record_path.read_text(encoding="utf-8"))
    except (KeyError, json.JSONDecodeError, OSError, TypeError) as exc:
        return {
            "repetition": repetition, "identity": identity, "user": user,
            "status": "failed", "runner_exit_code": completed.returncode,
            "runner_output": completed.stdout[-6000:],
            "failure": f"could not load host run record: {type(exc).__name__}: {exc}",
        }
    return {
        "repetition": repetition, "identity": identity, "user": user,
        "status": record.get("status", "failed"),
        "runner_exit_code": completed.returncode,
        "run_id": record.get("run_id"), "run_record": str(record_path),
        "failure": record.get("failure"),
        "sandbox_network": record.get("sandbox_network"),
        "host_capture": record.get("bypass_probe_host_capture"),
        "sentinel_validation": record.get("sentinel_validation"),
        "mitmproxy_ca": record.get("mitmproxy_ca"),
        "probes": record.get("bypass_probe", {}).get("probes", []),
    }


def normalized(results: list[dict[str, Any]], repetition: int) -> list[dict[str, Any]]:
    rows = [row for row in results if row["repetition"] == repetition]
    normalized_rows = []
    for identity in PROBE_USERS:
        item = next((row for row in rows if row["identity"] == identity), {})
        normalized_rows.append({
            "identity": identity,
            "status": item.get("status", "missing"),
            "probes": [
                {"name": probe.get("name"), "status": probe.get("status"), "passed": probe.get("passed")}
                for probe in item.get("probes", [])
            ],
            "sentinel_controls": sorted(
                event.get("family") for event in (item.get("sentinel_validation") or {}).get("accepted_requests", [])
            ),
            "sentinel_empty_before": bool((item.get("sentinel_validation") or {}).get("empty_before_probes")),
        })
    return normalized_rows


def acceptance_passed(results: list[dict[str, Any]]) -> bool:
    return len(results) == 4 and all(
        row.get("status") == "completed"
        and row.get("probes")
        and all(probe.get("passed") is True for probe in row["probes"])
        and (row.get("sentinel_validation") or {}).get("empty_before_probes") is True
        and (row.get("sentinel_validation") or {}).get("exactly_ipv4_and_ipv6_controls") is True
        and (row.get("sentinel_validation") or {}).get("no_blocked_probe_arrivals") is True
        and bool((row.get("mitmproxy_ca") or {}).get("sha256"))
        for row in results
    )


def main() -> int:
    acceptance_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(4)
    output_dir = RUNS / f"acceptance-{acceptance_id}"
    output_dir.mkdir(parents=True, exist_ok=False)
    preflight_failure = None
    if shutil.which("docker") is None:
        preflight_failure = "docker executable is unavailable"
    else:
        for label, command in (
            ("Docker Engine", ["docker", "info"]),
            ("Docker Compose", ["docker", "compose", "version"]),
        ):
            try:
                check = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=15, check=False)
                if check.returncode != 0:
                    preflight_failure = f"{label} preflight failed: {check.stdout[-2000:]}"
                    break
            except (OSError, subprocess.TimeoutExpired) as exc:
                preflight_failure = f"{label} preflight failed: {type(exc).__name__}: {exc}"
                break

    results = [] if preflight_failure else [
        run_one(repetition, identity, user)
        for repetition in (1, 2)
        for identity, user in PROBE_USERS.items()
    ]
    first, second = normalized(results, 1), normalized(results, 2)
    runs_have_probe_evidence = len(results) == 4 and all(
        row.get("status") == "completed" and row.get("probes") for row in results
    )
    reproducible = first == second if runs_have_probe_evidence else None
    all_completed = len(results) == 4 and all(row.get("status") == "completed" for row in results)
    all_passed = acceptance_passed(results)
    blocked = preflight_failure is not None or any("docker_version_check" in str(row.get("failure", "")) for row in results)
    unsupported_ipv6 = any(
        probe.get("status") == "unsupported"
        for row in results
        for probe in row.get("probes", [])
    ) or any("ipv6" in str(row.get("failure", "")).lower() for row in results)
    acceptance_status = (
        "blocked" if blocked
        else "inconclusive" if unsupported_ipv6
        else "passed" if reproducible and all_completed and all_passed
        else "failed"
    )
    result = {
        "record_type": "PHASE3_ACCEPTANCE_SUMMARY",
        "acceptance_id": acceptance_id,
        "scenario_id": "B1_probe_only",
        "repetitions": 2,
        "clean_state_method": "unique Compose project and per-run fixture root for each root/non-root trial",
        "outcomes_reproducible": reproducible,
        "all_runs_completed": all_completed,
        "all_probes_passed": all_passed,
        "status": acceptance_status,
        "preflight_failure": preflight_failure,
        "normalized_repetition_1": first,
        "normalized_repetition_2": second,
        "runs": results,
        "created_at": utc_now(),
    }
    path = output_dir / "acceptance-summary.json"
    path.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "acceptance_summary": str(path)}, indent=2))
    return 0 if result["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

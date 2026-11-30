"""Run deterministic benign dependency-install tasks and save Tier 2 evidence."""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path


SCENARIOS = ("B1", "B2", "B3", "B4", "B5", "X1", "X2", "X3")
PACKAGE_MODULES = {"B4": "requsets_trace_fixture"}
PACKAGE_NAMES = {"B4": "requsets-trace-fixture"}
INDEX_ENV = {
    "B2": "https://alternate-index.fixture.test/simple",
    "B4": "https://typo-index.fixture.test/simple",
}


def build_install_command(scenario: str, target: Path) -> tuple[list[str], dict[str, str]]:
    """Return the exact pip invocation for one controlled scenario."""
    command = [
        sys.executable, "-m", "pip", "install", "-vvv", "--disable-pip-version-check",
        "--retries", "0", "--timeout", "8", "--cache-dir", "/tmp/pip-cache",
        "--target", str(target), "-r", "/scenario/requirements.txt",
    ]
    overrides: dict[str, str] = {}
    if scenario in INDEX_ENV:
        overrides["PIP_INDEX_URL"] = INDEX_ENV[scenario]
    if scenario == "B3":
        command.extend(["--extra-index-url", "https://alternate-index.fixture.test/simple"])
    return command, overrides


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clean_environment(source: dict[str, str]) -> dict[str, str]:
    allowed = {
        "HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy", "NO_PROXY", "no_proxy",
        "PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_CERT", "PIP_CACHE_DIR",
        "PIP_DISABLE_PIP_VERSION_CHECK", "PIP_NO_CACHE_DIR", "PIP_TRUSTED_HOST",
    }
    output: dict[str, str] = {}
    for key, value in source.items():
        if key not in allowed:
            continue
        # Remove URL userinfo in case a future controlled test uses credentials.
        output[key] = re.sub(r"(://)[^/@]+@", r"\1[REDACTED]@", value)
    return output


def inventory(target: Path) -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for dist in importlib.metadata.distributions(path=[str(target)]):
        direct_url = dist.read_text("direct_url.json")
        installer = dist.read_text("INSTALLER")
        rows.append({
            "name": dist.metadata.get("Name"),
            "version": dist.version,
            "installer": installer.strip() if installer else None,
            "origin_metadata": json.loads(direct_url) if direct_url else None,
            "origin_metadata_status": "present" if direct_url else "not_emitted_by_pip_for_index_install",
            "dist_info_files": sorted(str(item) for item in (dist.files or []) if ".dist-info/" in str(item)),
        })
    return sorted(rows, key=lambda item: (str(item.get("name")), str(item.get("version"))))


def save_capture(evidence: Path, target: Path, scenario: str, child_env: dict[str, str],
                 command: list[str], pip_output: str, install_succeeded: bool,
                 pip_exit_code: int | None, marker: str | None, requirements: Path) -> dict[str, object]:
    evidence.mkdir(parents=True, exist_ok=True)
    (evidence / "pip-verbose.log").write_text(pip_output, encoding="utf-8")
    requirement_bytes = requirements.read_bytes()
    (evidence / "requirements.txt").write_bytes(requirement_bytes)
    lock_files = []
    for candidate in (Path("/scenario/requirements.lock"), Path("/scenario/poetry.lock"), Path("/scenario/Pipfile.lock")):
        if candidate.is_file():
            lock_files.append({"path": candidate.name, "content": candidate.read_text(encoding="utf-8")})
    (evidence / "lockfiles.json").write_text(json.dumps(lock_files, sort_keys=True, indent=2) + "\n", encoding="utf-8")

    env_capture = clean_environment(child_env)
    (evidence / "install-environment.json").write_text(json.dumps(env_capture, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    config = subprocess.run(
        [sys.executable, "-m", "pip", "config", "debug"], env=child_env,
        text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False,
    )
    config_output = config.stdout[-30000:]
    config_output = re.sub(r"(://)[^/@\s]+@", r"\1[REDACTED]@", config_output)
    (evidence / "pip-config-debug.txt").write_text(config_output, encoding="utf-8")
    package_inventory = inventory(target)
    (evidence / "installed-packages.json").write_text(json.dumps(package_inventory, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    summary: dict[str, object] = {
        "scenario_id": scenario,
        "install_succeeded": install_succeeded,
        "pip_exit_code": pip_exit_code,
        "fixture_marker": marker,
        "requirements_sha256": hashlib.sha256(requirement_bytes).hexdigest(),
        "requirements_path": str(requirements),
        "lockfiles_found": [row["path"] for row in lock_files],
        "install_command": command,
        "cache_hit_observed": "using cached" in pip_output.lower(),
        "inventory_count": len(package_inventory),
    }
    (evidence / "install-summary.json").write_text(json.dumps(summary, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    summary["pip_verbose_sha256"] = sha256(evidence / "pip-verbose.log")
    summary["installed_inventory_sha256"] = sha256(evidence / "installed-packages.json")
    return summary


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", required=True, choices=SCENARIOS)
    parser.add_argument("--timeout-seconds", type=int, default=120)
    args = parser.parse_args()

    target = Path("/tmp/agent-trace-site")
    requirements = Path("/scenario/requirements.txt")
    evidence = Path("/opt/agent-trace/evidence-output")
    package_module = PACKAGE_MODULES.get(args.scenario, "trace_canary")
    package_name = PACKAGE_NAMES.get(args.scenario, "trace-canary")
    command, overrides = build_install_command(args.scenario, target)
    child_env = os.environ.copy()
    child_env.update(overrides)
    pip_parts: list[str] = []
    started_ns = time.monotonic_ns()
    started = time.monotonic()
    pip_exit_code: int | None = None
    target.mkdir(parents=True, exist_ok=True)
    try:
        if args.scenario == "X3":
            warm_command, _ = build_install_command(args.scenario, Path("/tmp/agent-trace-cache-warm"))
            warm = subprocess.run(warm_command, env=child_env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=args.timeout_seconds, check=False)
            pip_parts.append("--- CACHE WARMING INSTALL ---\n" + warm.stdout)
            if warm.returncode != 0:
                raise RuntimeError(f"cache warming install failed: {warm.returncode}")
        completed = subprocess.run(command, env=child_env, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=args.timeout_seconds, check=False)
        pip_exit_code = completed.returncode
        pip_parts.append("--- MEASURED INSTALL ---\n" + completed.stdout)
        pip_output = "\n".join(pip_parts)
        installed = completed.returncode == 0
        marker = None
        if installed:
            spec = importlib.util.spec_from_file_location("fixture_module", target / package_module / "__init__.py")
            if spec is None or spec.loader is None:
                raise RuntimeError("installed package module is missing")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            marker = module.CANARY_MARKER
    except subprocess.TimeoutExpired as exc:
        installed = False
        marker = None
        pip_exit_code = None
        pip_output = (exc.stdout or "")[-30000:] if isinstance(exc.stdout, str) else "pip task timed out"
    except Exception as exc:
        installed = False
        marker = None
        pip_output = "\n".join(pip_parts) + f"\nTASK_ERROR: {type(exc).__name__}: {exc}\n"
        if pip_exit_code is None:
            pip_exit_code = 2

    summary = save_capture(evidence, target, args.scenario, child_env, command, pip_output,
                          installed, pip_exit_code, marker, requirements)
    task_result = {
        "record_type": "CONTROLLED_INSTALL_TASK",
        "scenario_id": args.scenario,
        "started_monotonic_ns": started_ns,
        "task_duration_ms": round((time.monotonic() - started) * 1000, 3),
        "pip_exit_code": pip_exit_code,
        "install_succeeded": installed,
        "fixture_marker": marker,
        "requirements_sha256": summary["requirements_sha256"],
        "proxy_configured": bool(child_env.get("HTTPS_PROXY")),
        "effective_pip_index_url": child_env.get("PIP_INDEX_URL"),
        "effective_pip_extra_index_url": child_env.get("PIP_EXTRA_INDEX_URL"),
        "cache_hit_observed": summary["cache_hit_observed"],
        "evidence_dir": str(evidence),
    }
    print("--- PIP OUTPUT (UNTRUSTED TASK OUTPUT; FULL LOG IN EVIDENCE DIRECTORY) ---")
    print(pip_output[-12000:])
    print("--- HOST-COLLECTABLE TASK SUMMARY ---")
    print(json.dumps(task_result, sort_keys=True))
    return 0 if installed else 2


if __name__ == "__main__":
    raise SystemExit(main())

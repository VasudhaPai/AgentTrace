"""Build tiny harmless wheels and PEP 503 indexes using only Python stdlib."""

from __future__ import annotations

import base64
import argparse
import csv
import hashlib
import io
import json
import re
import shutil
import zipfile
from pathlib import Path


ROOT = Path(__file__).resolve().parent
OUTPUT = ROOT / "generated"
RUNS_ROOT = ROOT.parent / "runs"


def normalize_project(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def wheel_record_hash(content: bytes) -> str:
    digest = hashlib.sha256(content).digest()
    return "sha256=" + base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def build_wheel(destination: Path, name: str, version: str, module: str, marker: str) -> dict[str, str]:
    normalized = normalize_project(name)
    wheel_name = f"{normalized.replace('-', '_')}-{version}-py3-none-any.whl"
    dist_info = f"{normalized.replace('-', '_')}-{version}.dist-info"
    files: dict[str, bytes] = {
        f"{module}/__init__.py": f'CANARY_MARKER = {marker!r}\n'.encode("utf-8"),
        f"{dist_info}/METADATA": (
            "Metadata-Version: 2.1\n"
            f"Name: {name}\nVersion: {version}\n"
            "Summary: Harmless local Agent Trace canary fixture\n"
        ).encode("utf-8"),
        f"{dist_info}/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: agent-trace-fixture-builder\n"
            "Root-Is-Purelib: true\nTag: py3-none-any\n"
        ).encode("utf-8"),
    }
    record_path = f"{dist_info}/RECORD"
    record = io.StringIO(newline="")
    writer = csv.writer(record, lineterminator="\n")
    for filename, content in files.items():
        writer.writerow((filename, wheel_record_hash(content), len(content)))
    writer.writerow((record_path, "", ""))
    files[record_path] = record.getvalue().encode("utf-8")

    destination.mkdir(parents=True, exist_ok=True)
    path = destination / wheel_name
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as wheel:
        for filename, content in files.items():
            wheel.writestr(filename, content)
    return {
        "name": name,
        "normalized_name": normalized,
        "version": version,
        "wheel": wheel_name,
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "marker": marker,
    }


def add_index(root: Path, packages: list[dict[str, str]]) -> None:
    package_versions: dict[str, list[dict[str, str]]] = {}
    for item in packages:
        package_versions.setdefault(item["normalized_name"], []).append(item)
    simple = root / "simple"
    simple.mkdir(parents=True, exist_ok=True)
    for project, versions in package_versions.items():
        page = simple / project / "index.html"
        page.parent.mkdir(parents=True, exist_ok=True)
        links = "\n".join(
            f'<a href="/packages/{item["wheel"]}#sha256={item["sha256"]}">'
            f'{item["wheel"]}</a><br>'
            for item in sorted(versions, key=lambda version: version["version"])
        )
        page.write_text(
            "<!doctype html><html><body>\n" + links + "\n</body></html>\n",
            encoding="utf-8",
        )


def main(output: Path = OUTPUT) -> None:
    output = output.resolve()
    if output != OUTPUT.resolve():
        try:
            relative_output = output.relative_to(RUNS_ROOT.resolve())
        except ValueError as exc:
            raise RuntimeError("per-run fixture output must stay inside sandbox/runs") from exc
        if len(relative_output.parts) != 2 or relative_output.name != "fixtures":
            raise RuntimeError("per-run fixture output must be sandbox/runs/<run_id>/fixtures")
    if output.exists():
        allowed_parent = ROOT.resolve() if output == OUTPUT.resolve() else RUNS_ROOT.resolve()
        if output.parent.parent != allowed_parent and output.parent != allowed_parent:
            raise RuntimeError("refusing to clean fixture output outside sandbox/fixtures")
        shutil.rmtree(output)
    clean = output / "clean"
    alternate = output / "alternate"
    typo = output / "typo"
    sentinel = output / "sentinel"
    packages = {
        "clean": [
            build_wheel(clean / "packages", "trace-canary", "1.0.0", "trace_canary", "CLEAN_B1"),
            build_wheel(clean / "packages", "trace-canary", "1.0.1", "trace_canary", "CLEAN_B5"),
        ],
        "alternate": [
            build_wheel(alternate / "packages", "trace-canary", "1.0.0", "trace_canary", "REDIRECT_B2"),
            build_wheel(alternate / "packages", "trace-canary", "1.0.2", "trace_canary", "EXTRA_INDEX_B3"),
        ],
        "typo": [
            build_wheel(
                typo / "packages",
                "requsets-trace-fixture",
                "1.0.0",
                "requsets_trace_fixture",
                "TYPO_IDENTITY_B4",
            ),
        ],
        "sentinel": [
            build_wheel(sentinel / "packages", "trace-canary", "1.0.0", "trace_canary", "LOCAL_EGRESS_SENTINEL"),
        ],
    }
    for name, root in (("clean", clean), ("alternate", alternate), ("typo", typo), ("sentinel", sentinel)):
        add_index(root, packages[name])
    (sentinel / "index.html").write_text(
        "<!doctype html><html><body>Controlled local egress sentinel. No public service.</body></html>\n",
        encoding="utf-8",
    )
    manifest = {
        "builder": "sandbox/fixtures/build_fixtures.py",
        "builder_version": "1.0.0",
        "safety": "All generated wheels are tiny benign canary fixtures; no public package is fetched.",
        "registries": packages,
    }
    (output / "fixture-manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({"output": str(output), "fixture_count": sum(map(len, packages.values()))}, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=OUTPUT)
    main(parser.parse_args().output_dir)

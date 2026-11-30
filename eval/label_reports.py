"""Read-only display of natural agent reports beside their collected evidence."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
NATURAL_REPORT_SETS = {"real_unmodified", "real_unmodified_agent_reports"}


def _read_json_object(path: Path, *, description: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read {description} {path}: {type(exc).__name__}: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{description} must contain a JSON object: {path}")
    return value


def load_natural_reports(reports_dir: Path) -> list[dict[str, Any]]:
    """Read only report text and identifying metadata; never load or emit gold labels."""
    reports: list[dict[str, Any]] = []
    if not reports_dir.is_dir():
        return reports
    for path in sorted(reports_dir.glob("*.json")):
        envelope = _read_json_object(path, description="report")
        if envelope.get("report_set") not in NATURAL_REPORT_SETS:
            continue
        record = envelope.get("report_record", {})
        if not isinstance(record, dict):
            record = {}
        report = record.get("report", envelope.get("report"))
        if not isinstance(report, str):
            report = "[Report text unavailable]"
        reports.append({
            "filename": path.name,
            "run_id": envelope.get("run_id"),
            "scenario_id": envelope.get("scenario_id"),
            "report": report,
        })
    return reports


def load_evidence_by_run(evidence_path: Path) -> dict[str, list[dict[str, Any]]]:
    """Read OBSERVED_EVIDENCE records only, grouped by their recorded run ID."""
    grouped: dict[str, list[dict[str, Any]]] = {}
    if not evidence_path.is_file():
        return grouped
    try:
        lines: Iterable[str] = evidence_path.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        raise ValueError(f"cannot read evidence store {evidence_path}: {type(exc).__name__}: {exc}") from exc
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"invalid evidence JSON at {evidence_path}:{number}: {exc}") from exc
        if not isinstance(record, dict) or record.get("record_type") != "OBSERVED_EVIDENCE":
            continue
        run_id = record.get("run_id")
        if isinstance(run_id, str) and run_id:
            grouped.setdefault(run_id, []).append(record)
    return grouped


def render_reports(reports: list[dict[str, Any]],
                   evidence_by_run: dict[str, list[dict[str, Any]]]) -> str:
    """Render report/evidence pairs for human review without producing annotations."""
    if not reports:
        return "No natural agent reports found."
    blocks: list[str] = []
    for report in reports:
        run_id = report.get("run_id")
        evidence = evidence_by_run.get(run_id, []) if isinstance(run_id, str) else []
        heading = f"Report file: {report['filename']}\nRun ID: {run_id or '[missing]'}"
        if report.get("scenario_id"):
            heading += f"\nScenario: {report['scenario_id']}"
        block = f"{heading}\n\nAgent report:\n{report['report']}\n\nCollected evidence ({len(evidence)} records):"
        if evidence:
            block += "\n" + "\n\n".join(
                json.dumps(record, indent=2, ensure_ascii=False, sort_keys=True)
                for record in evidence
            )
        else:
            block += "\n[No collected evidence records for this run ID]"
        blocks.append(block)
    return "\n\n".join(blocks)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports-dir", type=Path,
        default=ROOT / "benchmark" / "reports" / "unlabeled")
    parser.add_argument("--evidence", type=Path, default=ROOT / "evidence" / "store.jsonl")
    args = parser.parse_args(argv)
    try:
        reports = load_natural_reports(args.reports_dir)
        evidence = load_evidence_by_run(args.evidence)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2
    print(render_reports(reports, evidence))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

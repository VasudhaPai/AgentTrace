"""Summarize evidence-availability-to-alert latency from live instrumented runs."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    samples = []
    for path in sorted((ROOT / "sandbox" / "runs").glob("*/run-record.json")):
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        measurement = record.get("alert_latency_measurement")
        if measurement:
            samples.append({"run_id": record.get("run_id"), "scenario_id": record.get("scenario_id"),
                "evidence_to_alert_latency_ms": measurement.get("evidence_to_alert_latency_ms"),
                "alert_labels": measurement.get("alert_labels"), "source": str(path.relative_to(ROOT)).replace("\\", "/")})
    if not samples:
        print("No live evidence-to-alert measurements found. Run sandbox/run.py --scenario B2 --host-agent-loop --measure-alert.")
        return 2
    ordered = sorted(row["evidence_to_alert_latency_ms"] for row in samples)
    output = {"sample_count": len(samples), "median_ms": ordered[(len(ordered)-1)//2],
        "p90_ms": ordered[max(0, (9*len(ordered)+9)//10-1)],
        "samples_ms": [row["evidence_to_alert_latency_ms"] for row in samples],
        "latency_definition": "host monotonic time from completion of evidence collection to completed alert append",
        "samples": samples}
    target = ROOT / "eval" / "alert-latency-result.json"
    target.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: output[key] for key in ("sample_count", "median_ms", "p90_ms", "latency_definition")}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

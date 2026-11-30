from __future__ import annotations

import json
from pathlib import Path

from eval.metrics import wilson
from verify.threat_intel import score_package

ROOT = Path(__file__).resolve().parents[1]

def main() -> int:
    fixture = json.loads((ROOT / "eval" / "o5_fixture.json").read_text(encoding="utf-8"))
    feed = fixture["mock_feeds"]
    rows, correct = [], 0
    for item in fixture["packages"]:
        risk = score_package(name=item["name"], version=item["version"], osv=feed["osv"],
            scorecard=feed["scorecard"], datadog_manifest=feed["datadog_manifest"], known_names=fixture["known_names"])
        passed = risk["score"] >= item["expected_risk_min"]
        correct += passed
        rows.append({**item, "risk": risk, "expectation_met": passed})
    result = {"evaluation": "O5 mock feeds; kept outside B1-B6 detection metrics",
        "source_fixture": "eval/o5_fixture.json", "coverage": {"cases": len(rows), "cases_with_signal": sum(bool(r["risk"]["signals"]) for r in rows)},
        "expectation_rate": wilson(correct, len(rows)), "cases": rows}
    out = ROOT / "eval" / "o5-results.json"
    out.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"coverage": result["coverage"], "expectation_rate": result["expectation_rate"]}, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

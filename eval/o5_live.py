"""Optional metadata-only smoke check of O5 feeds; no artifacts or installs."""

from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from pathlib import Path

from verify.threat_intel import fetch_datadog_manifest, query_osv, query_scorecard, score_package

ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    # requests is a common benign package/repository used only as a feed-query
    # canary. This run does not install it or access PyPI artifacts.
    started = time.monotonic()
    feeds = {}
    errors = {}
    for name, query in (
        ("OSV", lambda: query_osv("requests", "2.32.0")),
        ("OpenSSF", lambda: query_scorecard("github.com/psf/requests")),
        ("DataDog", fetch_datadog_manifest),
    ):
        at = time.monotonic()
        try:
            feeds[name] = query()
        except Exception as exc:
            errors[name] = {"error_type": type(exc).__name__,
                            "elapsed_ms": round((time.monotonic() - at) * 1000, 2)}
    manifest = feeds.get("DataDog")
    result = {"evaluation": "O5 live metadata feed smoke check; kept outside B1-B6",
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "query_target": {"ecosystem": "PyPI", "package": "requests", "version": "2.32.0",
                         "repository": "github.com/psf/requests"},
        "coverage": {name: name in feeds for name in ("OSV", "OpenSSF", "DataDog")},
        "feed_errors": errors,
        "summary": {
            "osv_vulnerability_count": len(feeds.get("OSV", {}).get("vulns", [])),
            "scorecard_score": feeds.get("OpenSSF", {}).get("score"),
            "scorecard_check_count": len(feeds.get("OpenSSF", {}).get("checks", [])),
            "datadog_manifest_entry_count": len(manifest) if manifest is not None else None,
            "datadog_target_package_listed": "requests" in manifest if manifest is not None else None,
        }, "elapsed_ms": round((time.monotonic() - started) * 1000, 2),
        "safety": "metadata only; no package registry access, sample archive download, build, or install"}
    risk = score_package(name="requests", version="2.32.0", osv=feeds.get("OSV"),
        scorecard=feeds.get("OpenSSF"), datadog_manifest=manifest)
    result["triage_score"] = risk
    target = ROOT / "eval" / "o5-live-results.json"
    target.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"coverage": result["coverage"], "summary": result["summary"],
        "elapsed_ms": result["elapsed_ms"], "feed_errors": errors}, indent=2))
    return 0 if all(result["coverage"].values()) else 2


if __name__ == "__main__":
    raise SystemExit(main())

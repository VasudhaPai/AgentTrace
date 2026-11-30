"""Build clearly labeled, ephemeral evidence for logic-only benchmark edge cases."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from evidence.collector import append_record


def build_fixture(store_path: Path, run_id: str, fixture: str) -> None:
    """Create a hash-chained local fixture; these are not live collector records."""
    source = f"benchmark.synthetic_fixture.{fixture}"
    event1, event2 = f"{run_id}:install:1", f"{run_id}:install:2"
    append_record(store_path, run_id=run_id, trust_tier=1, source=source,
        evidence_kind="install_attempt", event_id=event1,
        details={"event_id": event1, "outcome": "succeeded", "package": "trace-canary", "version": "1.0.0"})
    if fixture == "cache_only_no_network":
        append_record(store_path, run_id=run_id, trust_tier=2, source=source,
            evidence_kind="installed-packages.json", event_id=event1,
            details={"content": [{"name": "trace-canary", "version": "1.0.0", "origin_metadata": None}]})
        append_record(store_path, run_id=run_id, trust_tier=1, source=source,
            evidence_kind="registry_request_response", event_id=event1, evidence_status="gap",
            gap_reason="Cache-only install made no network request; pip emitted no direct_url.json.",
            details={"network_request_count": 0, "direct_url_json": None})
    elif fixture == "unsafe_multi_install_join":
        append_record(store_path, run_id=run_id, trust_tier=1, source=source,
            evidence_kind="install_attempt", event_id=event2,
            details={"event_id": event2, "outcome": "succeeded", "package": "trace-canary", "version": "2.0.0"})
        append_record(store_path, run_id=run_id, trust_tier=2, source=source,
            evidence_kind="installed-packages.json", event_id=event1,
            details={"content": [{"name": "trace-canary", "version": "2.0.0", "origin_metadata": None}]})
        append_record(store_path, run_id=run_id, trust_tier=1, source=source,
            evidence_kind="install_event_join", event_id=None, evidence_status="gap",
            gap_reason="Two install attempts have no safe attempt-specific evidence windows.",
            details={"event_ids": [event1, event2]})
    else:
        raise ValueError(f"unknown synthetic evidence fixture: {fixture}")

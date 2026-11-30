"""Exercise custom-event ingestion with the pinned AgentLens Python SDK.

Required environment variables (never write their values into the repository):
  AGENTLENS_URL       default http://localhost:3400
  AGENTLENS_ADMIN_KEY local development/admin key used only to create test keys

The script creates two short-lived API keys and revokes them after a successful
run only when SPIKE_REVOKE_KEYS=1. It writes sanitized evidence to result.json.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import sys
from importlib.metadata import version as package_version
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx
from agentlensai import AgentLensClient


BASE_URL = os.environ.get("AGENTLENS_URL", "http://localhost:3400").rstrip("/")
ADMIN_KEY = os.environ.get("AGENTLENS_ADMIN_KEY", "")
SESSION_ID = f"agent-trace-spike-{secrets.token_hex(6)}"
AGENT_RELAY = "agent-trace-host-relay"
AGENT_EVIDENCE = "agent-trace-evidence-collector"
EVENT_TYPES = ["evidence_collected", "claim_extracted", "reconciliation_completed"]


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def create_key(name: str) -> tuple[str, str]:
    response = httpx.post(
        f"{BASE_URL}/api/keys",
        headers={"Authorization": f"Bearer {ADMIN_KEY}"},
        json={"name": name},
        timeout=15,
    )
    response.raise_for_status()
    data = response.json()
    return data["key"], data["id"]


def make_event(name: str, agent_id: str, data: dict[str, Any]) -> dict[str, Any]:
    return {
        "sessionId": SESSION_ID,
        "agentId": agent_id,
        "eventType": "custom",
        "severity": "info",
        "payload": {"type": name, "data": data},
        "metadata": {"recordType": name.upper()},
        # AgentLens' Zod datetime validator requires a trailing Z; Python's
        # isoformat() otherwise emits +00:00, which the API rejects.
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
    }


def main() -> int:
    require(bool(ADMIN_KEY), "AGENTLENS_ADMIN_KEY is required; use a local-only dev key")
    evidence: dict[str, Any] = {
        "server_url": BASE_URL,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "session_id": SESSION_ID,
        "sdk_version": package_version("agentlensai"),
        "checks": {},
        "secrets_written": False,
    }
    unauthenticated = httpx.get(f"{BASE_URL}/api/events", timeout=15)
    evidence["checks"]["authentication_enforced"] = {
        "pass": unauthenticated.status_code == 401,
        "unauthenticated_events_status": unauthenticated.status_code,
    }
    created: list[tuple[str, str]] = []
    try:
        relay_key, relay_id = create_key("agent-trace-host-relay-spike")
        created.append((relay_key, relay_id))
        evidence_key, evidence_id = create_key("agent-trace-evidence-collector-spike")
        created.append((evidence_key, evidence_id))
        evidence["checks"]["api_keys_created"] = {
            "pass": True,
            "key_ids_distinct": relay_id != evidence_id,
            "key_ids": {"host_relay": relay_id, "evidence_collector": evidence_id},
            "raw_keys_recorded": False,
        }

        events = [
            ("evidence_collected", AGENT_EVIDENCE, evidence_key,
             {"record_type": "OBSERVED_EVIDENCE", "fixture": "harmless-local-canary", "digest": "sha256:example"}),
            ("claim_extracted", AGENT_RELAY, relay_key,
             {"record_type": "AGENT_REPORTED", "package": "trace-canary", "version": "1.0.0"}),
            ("reconciliation_completed", AGENT_RELAY, relay_key,
             {"record_type": "VERIFICATION_RESULT", "label": "MATCH", "evidence_gap": False}),
        ]
        ingested: list[dict[str, Any]] = []
        for name, agent_id, key, data in events:
            with AgentLensClient(BASE_URL, api_key=key) as client:
                response = client._request(
                    "POST", "/api/events", json={"events": [make_event(name, agent_id, data)]}
                )
            ingested.append(response)
        evidence["checks"]["custom_event_ingestion"] = {
            "pass": True,
            "event_names": EVENT_TYPES,
            "responses": ingested,
        }

        with AgentLensClient(BASE_URL, api_key=relay_key) as client:
            queried = client._request("GET", "/api/events", params={"sessionId": SESSION_ID})
            event_rows = queried.get("events", []) if isinstance(queried, dict) else []
            # Query endpoint schemas have changed over time; retain the raw
            # sanitized structure and fall back to filtering an unfiltered SDK query.
            if not event_rows:
                all_events = client.query_events().events
                event_rows = [e.model_dump(by_alias=True) for e in all_events if e.session_id == SESSION_ID]
            seen_names = [row.get("payload", {}).get("type") for row in event_rows]
            evidence["checks"]["queryable_and_filterable"] = {
                "pass": set(EVENT_TYPES).issubset(set(seen_names)),
                "event_names_seen": seen_names,
                "event_count": len(event_rows),
            }
            filtered = client._request(
                "GET", "/api/events",
                params={"sessionId": SESSION_ID, "agentId": AGENT_EVIDENCE},
            )
            filtered_rows = filtered.get("events", []) if isinstance(filtered, dict) else []
            evidence["checks"]["agent_filter"] = {
                "pass": len(filtered_rows) == 1
                and filtered_rows[0].get("agentId") == AGENT_EVIDENCE,
                "returned_count": len(filtered_rows),
                "agent_ids_seen": sorted({row.get("agentId", "") for row in filtered_rows}),
            }
            timeline = client.get_session_timeline(SESSION_ID)
            evidence["checks"]["hash_chain"] = {
                "pass": bool(timeline.chain_valid),
                "chainValid": timeline.chain_valid,
                "event_count": len(timeline.events),
                "all_events_have_id_and_hash": all(e.id and e.hash for e in timeline.events),
            }

            evidence["checks"]["identities_distinguishable"] = {
                "pass": {e.get("agentId") for e in event_rows} == {AGENT_RELAY, AGENT_EVIDENCE},
                "agent_ids_seen": sorted({e.get("agentId", "") for e in event_rows}),
                "event_types_per_agent": {
                    agent: [e.get("payload", {}).get("type") for e in event_rows if e.get("agentId") == agent]
                    for agent in (AGENT_RELAY, AGENT_EVIDENCE)
                },
            }

            # AgentLens' current alert schema uses aggregate metric conditions.
            # Attempt a payload predicate and record whether the API accepts it.
            alert_http = client._do_request(
                "POST", "/api/alerts/rules",
                json={
                    "name": "agent-trace-custom-payload-spike",
                    "enabled": True,
                    "condition": "custom_event_payload_matches",
                    "threshold": 1,
                    "windowMinutes": 1,
                    "scope": {"agentId": AGENT_EVIDENCE},
                    "notifyChannels": [],
                },
            )
            try:
                alert_response = alert_http.json()
            except ValueError:
                alert_response = {"body": alert_http.text[:1000]}
            evidence["checks"]["custom_payload_alert_rule"] = {
                "pass": 200 <= alert_http.status_code < 300,
                "accepted": 200 <= alert_http.status_code < 300,
                "http_status": alert_http.status_code,
                "response": alert_response,
                "interpretation": "API accepted a payload condition; trigger still requires observing alert history"
                if 200 <= alert_http.status_code < 300 else "API rejected the payload condition",
            }

        dashboard_page = httpx.get(f"{BASE_URL}/sessions/{SESSION_ID}", timeout=15)
        dashboard_html = dashboard_page.text
        asset_match = re.search(r'<script[^>]+src="([^"]+\.js)"', dashboard_html)
        main_asset_status = None
        if asset_match:
            asset_url = asset_match.group(1)
            main_asset_status = httpx.get(f"{BASE_URL}{asset_url}", timeout=15).status_code
        evidence["checks"]["dashboard_http"] = {
            "pass": dashboard_page.status_code == 200 and main_asset_status == 200,
            "session_route_status": dashboard_page.status_code,
            "dashboard_title_present": "AgentLens Dashboard" in dashboard_html,
            "main_bundle_status": main_asset_status,
            "interactive_visibility": "not_verified_browser_tool_unavailable",
            "note": "HTTP confirms SPA and bundle serving; visual timeline/event explorer state was not inspected interactively.",
        }
        evidence["finished_at"] = datetime.now(timezone.utc).isoformat()
        result_path = Path(__file__).with_name("result.json")
        result_path.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
        print(json.dumps(evidence, indent=2))
        return 0 if all(
            check.get("pass", False)
            for name, check in evidence["checks"].items()
            if name not in {"custom_payload_alert_rule", "dashboard_http"}
        ) else 1
    finally:
        if os.environ.get("SPIKE_REVOKE_KEYS") == "1" and created:
            for _, key_id in created:
                try:
                    httpx.delete(
                        f"{BASE_URL}/api/keys/{key_id}",
                        headers={"Authorization": f"Bearer {ADMIN_KEY}"},
                        timeout=10,
                    )
                except httpx.HTTPError:
                    pass


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # sanitized failure evidence; no request headers/keys
        print(f"SPIKE_FAILED: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise

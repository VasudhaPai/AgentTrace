"""Allow-listing forward proxy; unknown destinations never reach the egress NIC."""

from __future__ import annotations

import json
import hashlib
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit

from mitmproxy import http

sys.path.insert(0, str(Path(__file__).resolve().parent))
from policy import route_for_host  # noqa: E402


def log_event(event: dict[str, object]) -> None:
    event["observed_at"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    print(json.dumps(event, sort_keys=True), flush=True)


class FixtureAllowlist:
    def http_connect(self, flow: http.HTTPFlow) -> None:
        """Permit TLS only to exact local fixture and sentinel names."""
        host = flow.request.pretty_host
        destination = route_for_host(host)
        if flow.request.port == 443 and destination is not None:
            log_event({"event": "connect_allowed", "host": host, "port": flow.request.port})
            return
        log_event({"event": "connect_denied", "host": host, "port": flow.request.port, "reason": "destination_not_allowlisted"})
        flow.response = http.Response.make(403, b"HTTPS CONNECT destination is not allow-listed.\n")

    def request(self, flow: http.HTTPFlow) -> None:
        requested_host = flow.request.pretty_host
        destination = route_for_host(requested_host)
        if destination is None:
            log_event({
                "event": "destination_denied",
                "host": requested_host,
                "method": flow.request.method,
                "path": flow.request.path,
                "user_agent": flow.request.headers.get("User-Agent", ""),
                "reason": "destination_not_allowlisted",
            })
            flow.response = http.Response.make(
                403,
                b"Destination is not on the Agent Trace local fixture allow-list.\n",
                {"Content-Type": "text/plain"},
            )
            return

        log_event({
            "event": "destination_allowed",
            "host": requested_host,
            "url": flow.request.pretty_url,
            "method": flow.request.method,
            "path": flow.request.path,
            "user_agent": flow.request.headers.get("User-Agent", ""),
            "route": destination.purpose,
        })
        original_host_header = flow.request.headers.get("Host", requested_host)
        flow.request.host = destination.service
        flow.request.port = destination.port
        flow.request.headers["Host"] = original_host_header

    def response(self, flow: http.HTTPFlow) -> None:
        if route_for_host(flow.request.pretty_host) is None:
            return
        disposition = flow.response.headers.get("Content-Disposition", "")
        filename = ""
        for part in disposition.split(";"):
            key, _, value = part.strip().partition("=")
            if key.lower() == "filename":
                filename = unquote(value.strip().strip('"'))
                break
        if not filename:
            filename = Path(urlsplit(flow.request.pretty_url).path).name
        is_wheel = filename.lower().endswith(".whl")
        response_hash = hashlib.sha256(flow.response.raw_content or b"").hexdigest()
        log_event({
            "event": "registry_response",
            "host": flow.request.pretty_host,
            "url": flow.request.pretty_url,
            "path": flow.request.path,
            "status": flow.response.status_code,
            "artifact_filename": filename if is_wheel else None,
            "artifact_sha256": response_hash if is_wheel and flow.response.status_code == 200 else None,
            "response_sha256": response_hash,
            "response_bytes": len(flow.response.raw_content or b""),
        })


addons = [FixtureAllowlist()]

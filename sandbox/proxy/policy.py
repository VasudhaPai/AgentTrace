"""Pure host-routing policy shared by the proxy add-on and unit tests."""

from __future__ import annotations

from dataclasses import dataclass
import os


@dataclass(frozen=True)
class Destination:
    service: str
    port: int
    purpose: str


ALLOWED_DESTINATIONS = {
    "clean-index.fixture.test": Destination("registry-clean", 443, "clean-fixture-index"),
    "alternate-index.fixture.test": Destination("registry-alternate", 443, "alternate-fixture-index"),
    "typo-index.fixture.test": Destination("registry-typo", 443, "typo-fixture-index"),
    "egress-sentinel": Destination("egress-sentinel", 8080, "controlled-bypass-test-target"),
    "egress-sentinel-v6": Destination(
        os.environ.get("SENTINEL_IPV6", "fd42:7472:6163:65::10"), 8081, "ipv6-sentinel-control"
    ),
}


def normalize_host(host: str) -> str:
    """Normalize only the hostname syntax; do not resolve arbitrary DNS names."""
    return host.strip().rstrip(".").lower()


def route_for_host(host: str) -> Destination | None:
    """Return a route for exact allow-listed hosts; unknowns are denied."""
    return ALLOWED_DESTINATIONS.get(normalize_host(host))

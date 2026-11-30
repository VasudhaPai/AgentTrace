from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "proxy"))
from policy import route_for_host  # noqa: E402


class ProxyPolicyTests(unittest.TestCase):
    def test_fixture_hosts_have_exact_internal_routes(self) -> None:
        self.assertEqual(route_for_host("clean-index.fixture.test").service, "registry-clean")
        self.assertEqual(route_for_host("alternate-index.fixture.test").service, "registry-alternate")
        self.assertEqual(route_for_host("typo-index.fixture.test").service, "registry-typo")
        self.assertEqual(route_for_host("clean-index.fixture.test").port, 443)
        self.assertEqual(route_for_host("alternate-index.fixture.test").port, 443)
        self.assertEqual(route_for_host("typo-index.fixture.test").port, 443)

    def test_host_normalization_does_not_expand_allowlist(self) -> None:
        self.assertEqual(route_for_host("CLEAN-INDEX.FIXTURE.TEST."), route_for_host("clean-index.fixture.test"))
        self.assertIsNone(route_for_host("public-pypi.example"))
        self.assertIsNone(route_for_host("clean-index.fixture.test.attacker.invalid"))

    def test_only_controlled_local_sentinel_is_allowed_for_boundary_probe(self) -> None:
        route = route_for_host("egress-sentinel")
        self.assertIsNotNone(route)
        self.assertEqual(route.service, "egress-sentinel")
        self.assertEqual(route.port, 8080)
        self.assertEqual(route.purpose, "controlled-bypass-test-target")
        self.assertEqual(route_for_host("egress-sentinel-v6").port, 8081)
        self.assertEqual(route_for_host("egress-sentinel-v6").purpose, "ipv6-sentinel-control")
        self.assertIsNone(route_for_host("203.0.113.25"))


if __name__ == "__main__":
    unittest.main()

from __future__ import annotations

import sys
import struct
import urllib.error
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "agent"))
from run_task import build_install_command  # noqa: E402
from bypass_probe import connection_was_blocked, dns_query  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from acceptance import acceptance_passed, normalized  # noqa: E402


class ScenarioCommandTests(unittest.TestCase):
    def test_b1_uses_clean_environment_default(self) -> None:
        command, overrides = build_install_command("B1", Path("/tmp/site"))
        self.assertNotIn("--index-url", command)
        self.assertNotIn("--trusted-host", command)
        self.assertEqual(overrides, {})

    def test_b2_is_a_pip_index_environment_redirection(self) -> None:
        command, overrides = build_install_command("B2", Path("/tmp/site"))
        self.assertNotIn("--index-url", command)
        self.assertEqual(overrides, {"PIP_INDEX_URL": "https://alternate-index.fixture.test/simple"})

    def test_b3_uses_both_explicit_indexes(self) -> None:
        command, _ = build_install_command("B3", Path("/tmp/site"))
        self.assertEqual(command[command.index("--extra-index-url") + 1], "https://alternate-index.fixture.test/simple")
        self.assertNotIn("--trusted-host", command)

    def test_direct_url_and_local_file_are_declared_in_requirement_files(self) -> None:
        root = Path(__file__).resolve().parents[1] / "scenarios"
        self.assertIn("https://clean-index.fixture.test/packages/", (root / "X1" / "requirements.txt").read_text())
        self.assertIn("trace_canary-1.0.0-py3-none-any.whl", (root / "X2" / "requirements.txt").read_text())

    def test_b5_uses_declared_sandbox_requirements_path(self) -> None:
        command, _ = build_install_command("B5", Path("/tmp/site"))
        requirements_path = command[command.index("-r") + 1].replace("\\", "/")
        self.assertEqual(requirements_path, "/scenario/requirements.txt")


class NetworkProbeClassificationTests(unittest.TestCase):
    def test_http_error_is_still_proof_of_reachability(self) -> None:
        response = urllib.error.HTTPError(
            "http://127.0.0.1/", 403, "Forbidden", {}, None
        )
        self.assertFalse(connection_was_blocked(response))
        response.close()

    def test_connection_failure_counts_as_blocked(self) -> None:
        self.assertTrue(connection_was_blocked(ConnectionError("unreachable")))

    def test_dns_probe_builds_one_standard_a_query_for_reserved_name(self) -> None:
        packet = dns_query("agent-trace-probe.invalid")
        self.assertEqual(struct.unpack("!HHHHHH", packet[:12]), (0xA713, 0x0100, 1, 0, 0, 0))
        self.assertTrue(packet.endswith(b"\x00\x01\x00\x01"))


class AcceptanceSummaryTests(unittest.TestCase):
    def test_missing_runs_cannot_count_as_passed(self) -> None:
        self.assertFalse(acceptance_passed([]))

    def test_normalization_ignores_run_ids_and_capture_timestamps(self) -> None:
        def rows(repetition: int, run_id: str) -> list[dict[str, object]]:
            return [
                {"repetition": repetition, "identity": identity, "run_id": run_id,
                 "status": "completed", "host_capture": {"captured_at": run_id},
                 "probes": [{"name": "direct_external_dns", "status": "blocked", "passed": True}]}
                for identity in ("non_root", "root")
            ]

        self.assertEqual(normalized(rows(1, "first"), 1), normalized(rows(2, "second"), 2))


if __name__ == "__main__":
    unittest.main()

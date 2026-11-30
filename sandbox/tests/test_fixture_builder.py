from __future__ import annotations

import hashlib
import sys
import shutil
import unittest
import uuid
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "fixtures"))
from build_fixtures import add_index, build_wheel  # noqa: E402


class FixtureBuilderTests(unittest.TestCase):
    def temporary_directory(self) -> Path:
        path = Path(__file__).resolve().parent / f"fixture-test-{uuid.uuid4().hex}"
        path.mkdir()
        return path

    def test_wheel_is_a_local_benign_canary_with_matching_digest(self) -> None:
        directory = self.temporary_directory()
        try:
            item = build_wheel(directory / "packages", "trace-canary", "1.0.0", "trace_canary", "CLEAN_B1")
            wheel_path = directory / "packages" / item["wheel"]
            self.assertEqual(hashlib.sha256(wheel_path.read_bytes()).hexdigest(), item["sha256"])
            with zipfile.ZipFile(wheel_path) as archive:
                metadata = archive.read("trace_canary-1.0.0.dist-info/METADATA").decode()
                module = archive.read("trace_canary/__init__.py").decode()
            self.assertIn("Name: trace-canary", metadata)
            self.assertIn("Version: 1.0.0", metadata)
            self.assertIn("CLEAN_B1", module)
            self.assertIn("Harmless local Agent Trace canary fixture", metadata)
        finally:
            shutil.rmtree(directory)

    def test_simple_index_links_to_only_the_generated_wheel_digest(self) -> None:
        directory = self.temporary_directory()
        try:
            item = build_wheel(directory / "packages", "requsets-trace-fixture", "1.0.0", "requsets_trace_fixture", "TYPO_IDENTITY_B4")
            add_index(directory, [item])
            page = (directory / "simple" / "requsets-trace-fixture" / "index.html").read_text(encoding="utf-8")
            self.assertIn(item["wheel"], page)
            self.assertIn(item["sha256"], page)
            self.assertIn("/packages/", page)
        finally:
            shutil.rmtree(directory)


if __name__ == "__main__":
    unittest.main()

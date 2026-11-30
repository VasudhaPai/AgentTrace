"""Read-only sensitive-pattern scan for report envelopes.

Written but not yet run against the real sandbox or the real Gemini CLI.
A clean scan does not prove an envelope is free of sensitive data; this scanner
detects only known host-path, username, and key-like patterns.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Iterable


_HOST_PATH = re.compile(
    r"(?i)(?<![A-Za-z0-9])(?:[A-Za-z]:[\\/][^\s\"'<>]+|"
    r"\\\\[^\\/\s]+[\\/][^\s\"'<>]+|"
    r"/(?:Users|home|tmp|private|root|workspace)/[^\s\"'<>]+)"
)
_KEY_ASSIGNMENT = re.compile(
    r"(?i)\b(?:gemini_api_key|google_api_key|api[_-]?key|secret|token|password|credential)"
    r"\s*[:=]\s*[^\s,;]+"
)
_KEY_TOKEN = re.compile(
    r"\b(?:AIza[0-9A-Za-z_-]{20,}|sk-[A-Za-z0-9_-]{16,}|gh[pousr]_[A-Za-z0-9]{20,})\b"
)


def _usernames() -> tuple[str, ...]:
    values = set()
    for name in ("USERNAME", "USER", "USERPROFILE", "HOME"):
        value = os.environ.get(name, "")
        if not value:
            continue
        values.add(value)
        values.add(Path(value).name)
        if "\\" in value:
            values.add(value.rstrip("\\/").rsplit("\\", 1)[-1])
        elif "/" in value:
            values.add(value.rstrip("/").rsplit("/", 1)[-1])
    return tuple(sorted((value for value in values if len(value) >= 3), key=len, reverse=True))


def _patterns(usernames: Iterable[str]) -> tuple[tuple[str, re.Pattern[str]], ...]:
    patterns: list[tuple[str, re.Pattern[str]]] = [
        ("HOST_PATH", _HOST_PATH),
        ("KEY_LIKE", _KEY_ASSIGNMENT),
        ("KEY_LIKE", _KEY_TOKEN),
    ]
    for username in usernames:
        patterns.append(("USERNAME", re.compile(
            rf"(?i)(?<![A-Za-z0-9]){re.escape(username)}(?![A-Za-z0-9])")))
    return tuple(patterns)


def _findings_in_text(text: str, patterns: tuple[tuple[str, re.Pattern[str]], ...]) -> list[str]:
    return list(dict.fromkeys(f"[REDACTED:{category}]" for category, pattern in patterns
                              if pattern.search(text)))


def _walk(value: Any, pointer: str, patterns: tuple[tuple[str, re.Pattern[str]], ...]):
    if isinstance(value, str):
        for match in _findings_in_text(value, patterns):
            yield pointer or "$", match
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from _walk(item, f"{pointer}/{index}", patterns)
    elif isinstance(value, dict):
        for key, item in value.items():
            segment = str(key).replace("~", "~0").replace("/", "~1")
            key_findings = _findings_in_text(segment, patterns)
            if key_findings:
                for match in key_findings:
                    yield f"{pointer}/[REDACTED_KEY]", match
                segment = "[REDACTED_KEY]"
            yield from _walk(item, f"{pointer}/{segment}", patterns)


def scan_file(path: Path, *, usernames: Iterable[str] | None = None) -> list[tuple[str, str]]:
    """Return JSON pointer and redacted pattern label for each finding."""
    try:
        envelope = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError):
        return [("$", "[REDACTED:UNREADABLE_ENVELOPE]")]
    return list(_walk(envelope, "", _patterns(_usernames() if usernames is None else usernames)))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("envelopes", nargs="+", type=Path)
    args = parser.parse_args(argv)
    found = False
    for path in args.envelopes:
        for location, redacted_match in scan_file(path):
            found = True
            print(f"{path.name}\t{location}\t{redacted_match}")
    return 1 if found else 0


if __name__ == "__main__":
    raise SystemExit(main())

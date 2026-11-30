"""Redact secret-valued environment entries before writing agent artifacts."""

# Gemini artifact handling is written but not yet run against the real sandbox
# or the real Gemini CLI.

from __future__ import annotations

import os
import re
from typing import Any, Mapping


_SECRET_NAME = re.compile(r"(?:API.?KEY|SECRET|TOKEN|PASSWORD|CREDENTIAL)", re.IGNORECASE)
REDACTED = "[REDACTED]"


def secret_values(environment: Mapping[str, str] | None = None) -> tuple[str, ...]:
    """Return nonempty values from environment variables named as secrets."""
    source = os.environ if environment is None else environment
    values = {value for name, value in source.items()
              if _SECRET_NAME.search(name) and isinstance(value, str) and value}
    return tuple(sorted(values, key=len, reverse=True))


def redact_secrets(value: Any, *, values: tuple[str, ...] | None = None) -> Any:
    """Recursively replace known secret values in strings and JSON-like data."""
    known = secret_values() if values is None else values
    if isinstance(value, str):
        for secret in known:
            value = value.replace(secret, REDACTED)
        return value
    if isinstance(value, dict):
        return {redact_secrets(key, values=known): redact_secrets(item, values=known)
                for key, item in value.items()}
    if isinstance(value, list):
        return [redact_secrets(item, values=known) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_secrets(item, values=known) for item in value)
    return value

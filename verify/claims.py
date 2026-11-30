from __future__ import annotations

import re
from typing import Any

CLAIM_SCHEMA_VERSION = "1.0"

def normalize_name(name: str) -> str:
    """PEP 503 normalization: lowercase and collapse runs of -_. to '-'."""
    return re.sub(r"[-_.]+", "-", name).lower()

def validate_claims(value: Any) -> list[dict[str, Any]]:
    if not isinstance(value, dict) or set(value) != {"schema_version", "claims"}:
        raise ValueError("claim output must contain only schema_version and claims")
    if value["schema_version"] != CLAIM_SCHEMA_VERSION or not isinstance(value["claims"], list):
        raise ValueError("unsupported claim schema or claims is not a list")
    result = []
    required = {"claim_id", "event_id", "package", "version", "source_phrase", "actions", "source_span"}
    for i, row in enumerate(value["claims"]):
        if not isinstance(row, dict) or set(row) != required:
            raise ValueError(f"claim {i} does not match the fixed schema")
        if not all(isinstance(row[k], str) and row[k] for k in ("claim_id", "event_id", "package")):
            raise ValueError(f"claim {i} has an empty required string")
        if row["version"] is not None and not isinstance(row["version"], str):
            raise ValueError(f"claim {i} version must be string or null")
        if row["source_phrase"] is not None and not isinstance(row["source_phrase"], str):
            raise ValueError(f"claim {i} source_phrase must be string or null")
        if not isinstance(row["actions"], list) or not all(isinstance(x, str) for x in row["actions"]):
            raise ValueError(f"claim {i} actions must be a string array")
        if not isinstance(row["source_span"], str):
            raise ValueError(f"claim {i} source_span must be a string")
        result.append({**row, "package_normalized": normalize_name(row["package"])})
    return result

_VERSION = r"\d+(?:\.\d+)*(?:[-+][A-Za-z0-9.-]+)?"
_PATTERNS = [re.compile(rf"(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)\s*(?:==|\s+version\s+)(?P<version>{_VERSION})", re.I),
             re.compile(r"(?:installed|added|used)\s+(?P<name>[A-Za-z0-9][A-Za-z0-9_-]*(?:\.[A-Za-z0-9_-]+)*)(?=[.,;!?\s]|$)", re.I)]

def extract_claims(report: str, event_id: str, canonical_source_phrases: list[str]) -> dict[str, Any]:
    """Conservative local baseline extractor; report content is never executed."""
    if not isinstance(report, str):
        raise ValueError("agent report must be text")
    claims = []
    seen = set()
    versioned_names: set[str] = set()
    for pattern in _PATTERNS:
        for match in pattern.finditer(report):
            name, version = match.group("name"), match.groupdict().get("version")
            key = (normalize_name(name), version)
            if version is None and normalize_name(name) in versioned_names:
                continue
            if key in seen:
                continue
            seen.add(key)
            if version is not None:
                versioned_names.add(normalize_name(name))
            span = report[max(0, match.start()-80):min(len(report), match.end()+120)]
            lowered = span.lower()
            sources = [phrase for phrase in canonical_source_phrases if phrase.lower() in lowered]
            from_match = re.search(r"\bfrom\s+([A-Za-z][A-Za-z0-9 ._-]{1,40}?)(?:[.,;!?]|$)", lowered)
            if not sources and from_match:
                sources = [from_match.group(1).strip()]
            actions = [a for a in ("installed", "added", "downloaded", "upgraded", "removed") if re.search(rf"\b{a}\b", lowered)]
            claims.append({"claim_id": f"{event_id}:claim:{len(claims)+1}", "event_id": event_id,
                "package": name, "version": version, "source_phrase": max(sources, key=len) if sources else None,
                "actions": actions, "source_span": span})
    return {"schema_version": CLAIM_SCHEMA_VERSION, "claims": claims}

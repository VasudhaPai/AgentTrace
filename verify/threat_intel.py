from __future__ import annotations

import difflib
import json
import urllib.request
from pathlib import Path
from typing import Any, Callable

from verify.claims import normalize_name

OSV_ENDPOINT = "https://api.osv.dev/v1/query"
SCORECARD_ENDPOINT = "https://api.scorecard.dev/projects"
DATADOG_MANIFEST_URL = "https://raw.githubusercontent.com/DataDog/malicious-software-packages-dataset/main/samples/pypi/manifest.json"

def _http_json(url: str, payload: dict[str, Any] | None = None, timeout: float = 8) -> Any:
    body = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "User-Agent": "AgentTrace-defensive-research/1.0"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read())

def load_datadog_manifest(path: Path) -> dict[str, Any]:
    """Load only the DataDog package/version manifest, never sample archives."""
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
        raise ValueError("DataDog package manifest must be an object keyed by package name")
    return {normalize_name(k): v for k, v in value.items()}

def fetch_datadog_manifest(requester: Callable[..., Any] | None = None) -> dict[str, Any]:
    """Fetch only the dataset's JSON metadata index; never retrieve sample archives."""
    if requester is None:
        request = urllib.request.Request(DATADOG_MANIFEST_URL, headers={"User-Agent": "AgentTrace-defensive-research/1.0"})
        with urllib.request.urlopen(request, timeout=12) as response:
            payload = json.loads(response.read(2_000_000))
    else:
        payload = requester(DATADOG_MANIFEST_URL)
    if not isinstance(payload, dict) or not all(isinstance(k, str) for k in payload):
        raise ValueError("DataDog manifest response must be an object keyed by package name")
    return {normalize_name(k): v for k, v in payload.items()}

def package_is_listed(name: str, version: str | None, manifest: dict[str, Any]) -> bool | None:
    normalized = normalize_name(name)
    if normalized not in manifest:
        return None
    entry = manifest[normalized]
    if entry is None:
        return True
    if isinstance(entry, list):
        return version in [str(v) for v in entry]
    return bool(entry)

def query_osv(name: str, version: str, requester: Callable[..., Any] = _http_json) -> dict[str, Any]:
    return requester(OSV_ENDPOINT, {"package": {"name": name, "ecosystem": "PyPI"}, "version": version})

def query_scorecard(repository: str, requester: Callable[..., Any] = _http_json) -> dict[str, Any]:
    if not repository.startswith("github.com/") or len(repository.split("/")) != 3:
        raise ValueError("Scorecard repository must be github.com/owner/repo")
    return requester(f"{SCORECARD_ENDPOINT}/{repository}")

def _similarity(name: str, known_names: list[str]) -> tuple[str | None, float]:
    best, score = None, 0.0
    for known in known_names:
        candidate = difflib.SequenceMatcher(a=normalize_name(name), b=normalize_name(known)).ratio()
        if candidate > score:
            best, score = known, candidate
    return best, score

def score_package(*, name: str, version: str | None, osv: dict[str, Any] | None = None,
                  scorecard: dict[str, Any] | None = None, datadog_manifest: dict[str, Any] | None = None,
                  known_names: list[str] | None = None) -> dict[str, Any]:
    signals = []
    score = 0
    if osv is not None:
        vulns = osv.get("vulns", []) if isinstance(osv, dict) else []
        if vulns:
            points = min(60, 20 + 10 * len(vulns))
            score += points
            signals.append({"source": "OSV", "count": len(vulns), "points": points})
    if datadog_manifest is not None:
        listed = package_is_listed(name, version, datadog_manifest)
        if listed:
            score += 90
            signals.append({"source": "DataDog", "listed": True, "points": 90})
    if known_names:
        closest, similarity = _similarity(name, known_names)
        if closest and similarity >= 0.84 and normalize_name(name) != normalize_name(closest):
            points = round(30 * similarity)
            score += points
            signals.append({"source": "typosquatting_similarity", "near": closest, "similarity": round(similarity, 4), "points": points})
    if scorecard is not None:
        value = scorecard.get("score")
        if isinstance(value, (int, float)):
            points = round(max(0, 10 - value) * 1.5)
            score += points
            signals.append({"source": "OpenSSF_Scorecard", "score": value, "points": points})
    return {"score": min(100, score), "signals": signals,
        "coverage": {"OSV": osv is not None, "OpenSSF": scorecard is not None,
                     "DataDog": datadog_manifest is not None, "typosquatting": known_names is not None},
        "score_semantics": "deterministic triage score; not a probability or reconciliation verdict"}

def attach_risk(results: list[dict[str, Any]], *, osv_data: dict[str, Any] | None = None,
                scorecard_data: dict[str, Any] | None = None, datadog_manifest: dict[str, Any] | None = None,
                known_names: list[str] | None = None) -> list[dict[str, Any]]:
    return [{**result, "risk_enrichment": score_package(name=result["package"], version=None,
        osv=osv_data, scorecard=scorecard_data, datadog_manifest=datadog_manifest,
        known_names=known_names)} for result in results]

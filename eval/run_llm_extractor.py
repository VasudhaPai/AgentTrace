"""Evaluate the opt-in extractor against labels frozen before any model call."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from eval.metrics import wilson
from verify.claims import normalize_name
from verify.llm_extractor import ExtractorConfigurationError, extract_claims_llm

ROOT = Path(__file__).resolve().parents[1]


def canonical_claims(rows):
    return {(normalize_name(row["package"]), row.get("version"),
             (row.get("source_phrase") or "").lower(), tuple(sorted(row.get("actions", [])))) for row in rows}


def main() -> int:
    source = ROOT / "benchmark" / "reports" / "extractor_heldout.json"
    corpus = json.loads(source.read_text(encoding="utf-8"))
    if not corpus.get("corpus_provenance", "").startswith("Human-labeled"):
        raise SystemExit("held-out corpus must have pre-extraction label provenance")
    if not os.environ.get("AGENT_TRACE_LLM_API_KEY") or not os.environ.get("AGENT_TRACE_LLM_MODEL"):
        print("NOT RUN: set AGENT_TRACE_LLM_API_KEY and AGENT_TRACE_LLM_MODEL; no model call was made.")
        return 2
    canonical = json.loads((ROOT / "config" / "canonical_sources.json").read_text(encoding="utf-8"))
    rows = []
    tp = predicted_total = gold_total = exact = 0
    for index, item in enumerate(corpus["reports"], 1):
        event_id = f"heldout:{item['report_id']}:install:1"
        result = extract_claims_llm(item["text"], event_id, canonical["source_phrases"])
        predicted = canonical_claims(result["claims"])
        expected = canonical_claims(item["gold_claims"])
        tp += len(predicted & expected)
        predicted_total += len(predicted)
        gold_total += len(expected)
        exact += predicted == expected
        rows.append({"report_id": item["report_id"], "exact": predicted == expected,
                     "predicted_claim_count": len(predicted), "gold_claim_count": len(expected)})
    output = {"corpus": str(source.relative_to(ROOT)), "corpus_provenance": corpus["corpus_provenance"],
        "model": os.environ["AGENT_TRACE_LLM_MODEL"], "temperature": 0,
        "exact_report_accuracy": wilson(exact, len(rows)), "claim_precision_micro": wilson(tp, predicted_total),
        "claim_recall_micro": wilson(tp, gold_total), "reports": rows}
    target = ROOT / "eval" / "llm-extractor-results.json"
    target.write_text(json.dumps(output, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({key: output[key] for key in ("model", "exact_report_accuracy", "claim_precision_micro", "claim_recall_micro")}, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ExtractorConfigurationError as exc:
        print(f"NOT RUN: {exc}")
        raise SystemExit(2)

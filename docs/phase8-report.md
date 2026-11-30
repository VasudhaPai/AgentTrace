# Phase 8: real-agent fidelity, offline checks, and demo readiness

This report is **written but not yet run against the real sandbox or the real
Gemini CLI**. It contains no real-agent performance results.

## Built

- Added an allowlisted run_metadata object to real-report envelopes. It
  excludes artifact paths, transcripts, environment dictionaries, and
  unapproved fields. Incomplete Gemini metadata is marked with
  metadata_complete: false, a missing_metadata_fields list, and a warning.
- Added a read-only report-envelope scanner for known host-path, username, and
  key-like patterns. It prints only a file name, JSON location, and redacted
  pattern label.
- Added synthetic-fixture tests for populated dashboard data, refresh reads,
  and the deterministic alert path.
- Added a demo plan that uses a friend's Docker machine as the primary live
  path and saved artifacts plus a recording as the backup.

## Verified in this workspace

- The full local test suite completed with 105 passed.
- The dashboard and alert tests use synthetic fixtures only. They do not
  measure live alert latency or prove browser behavior on a real deployment.
- Metadata completeness, sensitive-field exclusion, scanner output, and
  deterministic command construction were covered by mock/synthetic tests.
- No Docker, Gemini CLI, API, key, internet-dependent evaluation, or live demo
  was run in this phase. The deterministic runner itself requires Docker.

## Result sets

- Real unmodified reports: reports are kept under
  benchmark/reports/unlabeled/; real-agent metrics are NOT YET MEASURED.
- Scripted harness: remains in its own controlled synthetic result set.
  This phase generated no new scripted performance result.
- Seeded mismatches: remain separate from both real reports and scripted
  results. They are test inputs, not natural-agent observations.

The evaluator writes separate output files for these sets and rejects missing
or mixed set tags. Do not combine their metrics.

## Unverified items

- Docker acceptance and a real sandbox run: NOT YET MEASURED.
- Pinned Gemini CLI installation, registered tools, policy behavior, MCP
  environment inheritance, and host-tool blocking: NOT YET MEASURED.
- Agent and extractor API project quotas, data-use terms, and per-run /stats
  observations: NOT YET MEASURED.
- Gemini pilot and subsequent real-agent fidelity evaluation:
  NOT YET MEASURED.
- Held-out extractor accuracy using its separately configured provider:
  NOT YET MEASURED.
- Alert latency over at least 30 live runs: NOT YET MEASURED.
- Populated dashboard rendering and refresh against live run data:
  NOT YET MEASURED.
- The 5-10 harmless-package eval.o5_live evaluation: NOT YET MEASURED.
- A live demo on this host: NOT YET MEASURED.

## Limits and open questions

- Redaction replaces known secret values that are present in the process
  environment and named like keys, tokens, secrets, passwords, or credentials.
  It cannot detect unknown, transformed, partial, or absent-from-environment
  secrets.
- The scanner detects only known patterns. A clean scan does not prove an
  envelope is free of sensitive data; review flagged and unflagged material
  before committing real reports.
- tools.core: [] remains the primary built-in-tool allowlist. Policy Engine
  deny rules are a second layer. Which policy mechanism the pinned CLI honors
  and whether isolated HOME loads it remain unverified.
- Confirm API-key free-tier quotas and data-use terms before scheduling. Keep
  agent and extractor projects separate for credential isolation and usage
  accounting, never to evade rate limits.
- Human gold labels are still required before real reports can be scored.

No real-agent accuracy, detection, false-positive, class, or latency values are
reported in this document.

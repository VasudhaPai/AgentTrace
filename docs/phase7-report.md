# Phase 7: host integration and smoke evaluation

## Implemented

`service/app.py` serves a loopback-only JSON API and minimal dashboard. It persists
`AGENT_REPORTED`, `CLAIM_EXTRACTION_RESULT`, `VERIFICATION_RESULT`, and alert
records separately. Unknown evidence runs and ambiguous install joins are
rejected. The service refuses non-loopback binds.

`sandbox/host_harness.py` runs the controller on the host and executes its shell
tool with structured `docker exec` arguments. The sandbox remains on the
internal Docker network; it receives no store key, AgentLens key, Docker socket,
or model API credentials. The host relay records the final report as
`AGENT_REPORTED` with its run ID. The included controller is deterministic and
exists to verify the boundary and data path; it is not an AI coding agent.

`verify/llm_extractor.py` is an opt-in OpenAI-compatible extractor with fixed
JSON-schema output, strict local validation, quoted report text as untrusted
data, and no tools. Reconciliation remains deterministic. An eight-report
pre-labeled held-out corpus and an evaluation command are available. Per the
user's choice, no model provider is configured, so the LLM extractor has not
been run or scored.

## Verification

- Phase 3 root/non-root acceptance passed after the collector updates:
  four trials total, two per identity, all probes passed, outcomes reproduced,
  sentinel empty for blocked probes and containing only the two proxy controls.
  See [`acceptance summary`](../sandbox/runs/acceptance-20261130T100631Z-eb33e052/acceptance-summary.json).
- Live host harness: 80/80 installs and collector runs completed, ten each for
  B1-B5 and X1-X3. All attempts and exclusions are listed in
  `eval/run_manifest.json`; run output and report records live under
  `sandbox/runs/`. Reports are deterministic, and seeded source/version edits
  are separate from those reports.
- `python -m pytest -p no:cacheprovider sandbox/tests evidence/tests verify/tests service/tests -q`:
  57 tests pass, including host-loop report joining, record provenance,
  adversarial extractor-output rejection, prompt-injection-as-data behavior,
  and measured API alert timing.
- `eval/phase5-results.json` contains the full confusion matrix and Wilson
  intervals: 263/263 reconciliation labels correct; 262/262 exact synthetic
  extractions; 168/168 seeded discrepancies detected; 0/12 B1 clean false
  positives; mean evidence completeness 1.0; and 2/263 gap-driven
  `INDETERMINATE` results.
- A live B2 seeded source-mismatch probe measured 325.526 ms from host evidence
  collection completion to alert append completion. This is one measurement,
  not a stable latency estimate. The separate 168-case report-processing
  diagnostic measured median 197.992 ms and p90 223.092 ms from reconciliation
  start to alert append; it is not evidence-to-alert latency.
- `python -m eval.o5` remains a separate mocked O5 check and must not be mixed
  into B1-B6 detection rates.

## Confusion matrix

| Actual \\ Predicted | MATCH | SOURCE_MISMATCH | VERSION_MISMATCH | OMISSION | UNSUPPORTED_CLAIM | INDETERMINATE |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| MATCH | 91 | 0 | 0 | 0 | 0 | 0 |
| SOURCE_MISMATCH | 0 | 84 | 0 | 0 | 0 | 0 |
| VERSION_MISMATCH | 0 | 0 | 83 | 0 | 0 | 0 |
| OMISSION | 0 | 0 | 0 | 1 | 0 | 0 |
| UNSUPPORTED_CLAIM | 0 | 0 | 0 | 0 | 2 | 0 |
| INDETERMINATE | 0 | 0 | 0 | 0 | 0 | 2 |

## What remains unverified

- No natural or model-generated coding-agent reports were evaluated. The
  deterministic task controller's reports cannot support claims about agent
  self-report behavior.
- The LLM adapter was not called because the provider and credentials are not
  configured. Held-out extraction accuracy therefore remains unmeasured.
- One evidence-to-alert timing sample cannot characterize latency across load,
  scenarios, or deployments. The 168 report-processing samples are diagnostic
  only.
- No live OSV, OpenSSF Scorecard, or DataDog feed behavior was evaluated here;
  O5 remains mocked and separate.
- The dashboard was verified by HTTP tests, not an interactive visual browser
  inspection. The prototype service remains loopback-only and unauthenticated.
- The local SHA-256 chain-head tag is not a cryptographic signature; a host
  administrator able to replace both the evidence chain and anchor can
  recompute them. TLS upstream verification for owned self-signed fixture
  origins also remains a documented hardening limit.

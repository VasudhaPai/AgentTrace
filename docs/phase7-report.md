# Phase 7: host integration and smoke evaluation

## Implemented

`service/app.py` serves a loopback-only JSON API and minimal dashboard. It persists
`AGENT_REPORTED`, `CLAIM_EXTRACTION_RESULT`, `VERIFICATION_RESULT`, and alert
records separately. Unknown evidence runs and ambiguous install joins are
rejected. The service refuses non-loopback binds.

`sandbox/host_harness.py` now includes both the deterministic smoke controller
and `CodexCliAgent`. The Codex path runs on the host and exposes only a
single-tool MCP server, which executes structured argv through `docker exec`
and records each command in a host transcript. Codex's built-in shell, patch,
browser, image, web, app, plugin and delegation tools are disabled. The sandbox
receives no store key, AgentLens key, Docker socket, Codex process, or model API
credentials. The host relay records the final report as `AGENT_REPORTED` with
its run ID. Natural Codex reports from the repetition runner are stored under
`benchmark/reports/unlabeled/` and excluded from scoring until human gold labels
are supplied.

`verify/llm_extractor.py` supports both the existing OpenAI-compatible endpoint
and a Codex CLI session. The Codex invocation requests fixed-schema JSON,
disables the CLI's built-in tools, JSON-quotes the report as untrusted data, and
passes its output through strict local validation. Reconciliation remains
deterministic. The eight-report held-out corpus was labeled before extraction.
The selected Codex CLI session could not complete inference in this workspace:
`codex exec` exited 1 while starting its app-server (`Access is denied`, OS
error 5). No model response was produced and no held-out metrics were written.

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
- `python -m pytest -p no:cacheprovider sandbox/tests evidence/tests verify/tests service/tests eval/tests -q`:
  66 tests pass, including host-loop report joining, MCP tool boundaries,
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
  into B1-B6 detection rates. `python -m eval.o5_live` reached OSV, Scorecard,
  and DataDog metadata in its elevated retry; details are in `docs/phase6-report.md`.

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

- No natural or model-generated coding-agent reports were evaluated. Codex
  adapter code is present, but Docker is not installed/on PATH in this current
  workspace, so no live Codex task could be run.
- The held-out extractor was attempted using the authenticated Codex CLI
  session, but the CLI failed before inference with a Windows access-denied
  error while starting its app-server. Held-out extraction accuracy remains
  unmeasured.
- One evidence-to-alert timing sample cannot characterize latency across load,
  scenarios, or deployments. The 168 report-processing samples are diagnostic
  only.
- Live OSV, OpenSSF Scorecard, and DataDog metadata requests succeeded on one
  canary query; production feed coverage and triage weights remain unverified.
  See the separate Phase 6 report.
- Visual inspection with isolated headless Edge showed the dashboard and the
  run list loading. Alerts and verification results were empty in this view;
  populated alert/result rendering and interactive refresh were not verified.
  The prototype service remains loopback-only and unauthenticated.
- The local SHA-256 chain-head tag is not a cryptographic signature; a host
  administrator able to replace both the evidence chain and anchor can
  recompute them. TLS upstream verification for owned self-signed fixture
  origins also remains a documented hardening limit.

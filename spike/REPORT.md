# AgentLens integration spike report

**Run date:** 2026-11-28 (UTC)  
**Service:** AgentLens source checkout `agentkitai/agentlens`, commit
`78fe5eb3bbcc84f0f08f645bf4edd60c4ceef5f1`  
**Server package:** `@agentkitai/agentlens-server 0.21.0`  
**SDK:** PyPI `agentlensai==0.12.0`, verified against the checkout's
`packages/python-sdk/pyproject.toml` at the recorded commit before installation.  
**Local mode:** SQLite, port 3400, auth enabled for the final run. No API key
values were written to the repository or result file. Generated test keys were
revoked after the run.

## Results

| Check | Result | Evidence |
|---|---|---|
| Run AgentLens locally | **PASS** | Started source server at `http://localhost:3400` with SQLite. Docker was not installed, so the Docker Compose path was not tested. |
| Create API key and session | **PASS** | Created a bootstrap key, enabled authentication, then created separate relay and evidence keys. Unauthenticated `GET /api/events` returned 401. The first event materialized session `agent-trace-spike-8f078f761f65`; timeline returned all three events. No separate session-create endpoint was used. |
| Send three custom events | **PASS** | `POST /api/events` accepted each with `eventType: "custom"`, names in `payload.type`, and data in `payload.data`. Ingestion returned IDs and SHA-256 hashes (see `result.json`). |
| Query and filter events | **PASS** | `GET /api/events?sessionId=...` returned all 3 named events. Adding `agentId=agent-trace-evidence-collector` returned exactly 1 event. |
| Hash-chain verification | **PASS** | `GET /api/sessions/agent-trace-spike-8f078f761f65/timeline` returned `chainValid: true`; all three timeline events had IDs and hashes. |
| Dashboard timeline and explorer visibility | **FAIL (visual check incomplete)** | `GET /sessions/<session>` returned the dashboard SPA with HTTP 200; the main JS bundle, event explorer chunk, and session detail chunk returned HTTP 200. Interactive rendering and filtering were not inspected because browser automation was unavailable; no screenshot was captured. The API filter check above passed. |
| Alert rule on custom payload | **FAIL** | Live `POST /api/alerts/rules` with `condition: "custom_event_payload_matches"` returned HTTP 400. Validation listed only `error_rate_exceeds`, `cost_exceeds`, `latency_exceeds`, `event_count_exceeds`, and `no_events_for`. |
| Second key and evidence `agentId` | **PASS with limitation** | With auth enabled, separately created relay and evidence API keys both ingested events. Queried events showed distinct IDs: `agent-trace-host-relay` and `agent-trace-evidence-collector`; filtering the latter returned only its event. Key IDs were distinct and raw keys were not retained. |

## Reproduction commands and evidence

The server was launched from the AgentLens checkout after building its core and
auth workspace dependencies and dashboard. The checked-in `dev` script ran
`tsx watch src/index.ts` but did not invoke the exported `startServer()`, so it
never listened on port 3400. The working source command was:

```powershell
node --import tsx/esm --input-type=module -e "import('./packages/server/src/index.ts').then(({startServer}) => startServer())"
```

The runner was executed with `AGENTLENS_URL=http://localhost:3400`, a local
bootstrap key supplied through the process environment, and
`SPIKE_REVOKE_KEYS=1`:

```powershell
python -m pip install -r spike\requirements.txt
python spike\run_spike.py
```

Sanitized machine output, including event IDs, hashes, API results, and check
statuses, is in [`result.json`](result.json). The first probe used Python's
`datetime.isoformat()` value ending in `+00:00` and got HTTP 400 (`Invalid ISO
datetime`). Reformatting the event timestamp to end in `Z` made ingestion pass.
The server's event validator accepts the custom payload shape from the README.

Dashboard HTTP probe (run after building the dashboard):

```powershell
(Invoke-WebRequest -UseBasicParsing 'http://localhost:3400/').StatusCode
(Invoke-WebRequest -UseBasicParsing 'http://localhost:3400/sessions/agent-trace-spike-8f078f761f65').StatusCode
(Invoke-WebRequest -UseBasicParsing 'http://localhost:3400/assets/index-VoudNaWD.js').StatusCode
(Invoke-WebRequest -UseBasicParsing 'http://localhost:3400/assets/EventsExplorer-Ak4IELqU.js').StatusCode
(Invoke-WebRequest -UseBasicParsing 'http://localhost:3400/assets/SessionDetail-YD_vSkyJ.js').StatusCode
```

Output, in order: `200`, `200`, `200`, `200`, `200`. This confirms the SPA
route and assets were served. It does not prove the browser rendered the test
session timeline or event explorer rows.

## Discrepancies and limitations

1. **No public generic event-send method in the pinned SDK.** The SDK exposes
   query helpers and `log_llm_call`, but no public method for sending an
   arbitrary custom event. The spike used the SDK client's private `_request`
   method to submit custom events. This is an integration maintenance risk.
2. **Custom payloads cannot trigger built-in alerts.** Alert conditions are
   limited to aggregate metrics; the tested payload-specific rule was rejected.
3. **API keys are not bound to `agentId` in ingested events.** The API accepted
   two separately authenticated keys and returned the client-supplied
   `agentId`, so they are distinguishable in queries. The event record does not
   expose the API key identity as an authoritative agent binding. Treat
   `agentId` as a caller label, not proof of key-to-service identity.
4. **Timestamp format is stricter than Python's default UTC ISO output.** Use a
   trailing `Z`; `+00:00` was rejected in the live request.
5. **Dashboard visual state remains unverified.** Static HTML and chunks were
   served, and source contains custom-event/timeline rendering paths, but no
   interactive screenshot was possible in this session.
6. **Docker Compose was not tested.** Docker was absent; the API ran locally
   from source using SQLite. The AgentLens hash chain is tamper-evident, not
   tamper-proof; an operator who controls the server can rewrite and recompute
   it.

## Recommendation

**Build Agent Trace's own authoritative store, Python alert service, and minimal
dashboard, retaining the hash-chain concept. Defer AgentLens to an optional
audit mirror.** AgentLens successfully ingests, queries, filters, and
chain-verifies the three custom record types, but the decision rule requires
custom events to be alertable. The live alert API rejected a payload condition.
The SDK also lacks a public custom-event sender, and the server does not bind
caller-supplied `agentId` to API-key identity. Interactive dashboard rendering
was not verified and is not needed to make this decision.

## Integration requirements carried forward

- Assign `agentId` at a trusted host-side receiving boundary from configured
  source identity. Discard agent-supplied identity fields; keep event content
  forwarding opaque.
- Emit Agent Trace alerts from deterministic verification results. Do not rely
  on AgentLens alert rules for payload predicates or place an LLM in the verdict
  path.
- If AgentLens is used as an audit sink later, keep it outside the sandbox,
  retain separate relay and evidence-service keys, and isolate it behind a
  pinned adapter. Its returned `agentId` is a query label, not a key-bound
  identity proof. Use timestamps ending in `Z`.
- Dashboard rendering remains unverified and is not a dependency of the
  selected Agent Trace architecture.

## Not verified

- Interactive dashboard timeline/event explorer rendering or screenshot.
- Docker Compose deployment path.
- Alert delivery latency or any payload-specific trigger (the rule was rejected
  before a trigger could be created).
- Cryptographic binding between a key and an `agentId`; the current event model
  did not provide such a binding.
- Phase 3 sandbox behavior. It was outside the scope of this Phase 2 spike;
  the separate Phase 3 verification record is maintained in `sandbox/README.md`
  and the generated per-run records.

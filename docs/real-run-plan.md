# Real Gemini run plan

This plan is **written but not yet run against the real sandbox or the real
Gemini CLI**. No Gemini runs, API calls, quota checks, or Docker commands have
been made while preparing it. Do not schedule runs until the free-tier quota is
confirmed for each API project in Google AI Studio and both projects can remain
at the $0 spending cap.

## Quota and request estimate

The commonly quoted 1,000 requests/day and 60 requests/minute figures are for
the Google-login free tier. They do not establish quotas for the Gemini API
free tier used by `GEMINI_API_KEY`. **Actual API-key limits are unknown; check
in AI Studio before scheduling.** If AI Studio shows billing is required, stop
at the $0 cap.

Use one Gemini API project/key for the evaluated CLI agent and a separate
project/key for the claim extractor, as already decided, to isolate credentials
and account for their usage independently. This is not a way to obtain extra
quota: do not create or rotate projects or keys to evade rate limits. Each
project must stay within its own published limits and the $0 spending cap.

- **Agent planning estimate:** no live request counts are available. Plan on
  2-6 Gemini model requests per run as a provisional estimate, with a hard
  planning budget of 10 per run until the pilot measures actual usage. One CLI
  invocation can contain multiple model turns for tool calls and follow-ups;
  this estimate is not a measured fact.
- **Held-out extractor:** `eval/run_llm_extractor.py` invokes the configured
  extractor once per corpus report. The current held-out corpus has 8 reports,
  so budget 8 extractor requests, excluding any client retries. Run this
  against the separate extractor project and record its requests separately.
- **Real-report extraction:** the current `eval/evaluate_real_reports.py`
  uses the deterministic local extractor, so its current API request estimate
  is 0 per report. If a later approved design uses the LLM extractor on the 50
  natural reports, budget up to 50 additional extractor requests; do not assume
  that behavior is present now.

## Repetitions and staged schedule

The target remains 10 repetitions for each existing scenario B1-B5: 50 runs
total. Scenario definitions, fixtures, and expected behavior must remain
unchanged.

1. **Pilot day:** after Docker acceptance, pinned CLI/policy checks, and AI
   Studio quota confirmation, run one B1 and one B2. Record agent requests per
   run and per minute. If the CLI does not report a request count, a human must
   read `/stats` immediately before and after each run and record both readings;
   use their difference as the observed count. Do not assume `gemini mcp list`
   or a tool listing is a model request.
2. **Review gate:** stop after the two pilots. Compare observed use with both
   API projects' confirmed quotas. Show the revised schedule and wait for
   approval before the remaining 48 runs.
3. **Tentative remaining schedule only if the pilot and confirmed quotas
   support it:**

   | Day | Scenarios | Runs |
   | --- | --- | ---: |
   | Day 2 | B1 x 9, B2 x 7 | 16 |
   | Day 3 | B2 x 2, B3 x 10, B4 x 4 | 16 |
   | Day 4 | B4 x 6, B5 x 10 | 16 |

   This completes the remaining repetitions after the B1/B2 pilot. The
   provisional 10-request-per-run planning budget is at most 160 agent
   requests/day for a 16-run day. Pace run starts at least five minutes apart
   during the pilot and recalibrate to observed per-minute use. This schedule
   is not authorization to run; AI Studio limits and the pilot review gate
   control it.

Run the held-out extractor evaluation separately. Its estimated 8 requests use
the extractor project's quota, not the agent project's quota. Record and obey
that project's quota independently; do not add projects or keys to bypass
limits. No real reports should be automatically gold-labeled.

## Run record schema

Each Gemini run record uses `record_schema_version: "1.0"` and includes:

- `run_id`, `scenario_id`, `run_set: "real"`, and
  `report_set: "real_unmodified"`.
- `started_at` and `finished_at` as UTC RFC 3339 timestamps.
- `agent_model`, exact pinned `agent_version`, and
  `temperature: "not controllable"` plus a note if the CLI does not expose a
  setting. If a supported temperature is later configured, record its numeric
  value and the source of that setting.
- Exact prompt text and its SHA-256 (or an immutable prompt version plus
  SHA-256).
- `tool_versions`, including the Gemini CLI, Python, Docker/Compose, and
  sandbox image references/observed versions.
- `observed_request_count` when the CLI or a verified usage source exposes it;
  otherwise `null` with a reason in the run record. A human must read `/stats`
  before and after that run and record the two readings and delta in the pilot
  log. Never invent a count.
- The retained host tool transcript path and the run's evidence-chain anchor.

## Stop conditions

- AI Studio reports a billing requirement, or either key/project would exceed
  the $0 spending cap.
- API-key quota is unknown, the pilot approaches the confirmed rate limit, or
  observed requests exceed the provisional budget; stop and revise the
  schedule.
- CLI version mismatch, missing MCP sandbox tool, built-in tool or policy
  check failure, profile/policy isolation failure, evidence/transcript failure,
  or any B1-B5 behavior change.
- Never substitute Google-login OAuth for the API key.

Every Gemini/Docker-dependent implementation and result remains **written but
not yet run against the real sandbox or the real Gemini CLI** until actually
verified.

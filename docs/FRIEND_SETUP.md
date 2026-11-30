# Friend setup (Windows PowerShell)

This guide is **written but not yet run against the real sandbox or the real Gemini CLI**. Preserve the existing B1-B5 scenario definitions and behavior throughout setup.

## 1. Check Docker

From the repository root, confirm Docker Desktop is already running:

```powershell
docker version
docker compose version
```

Continue only if `docker version` shows both Client and Server. If Server is missing or Docker is stopped, stop and resolve Docker Desktop first.

## 2. Create the Python environment

Use Python 3.11 or newer. From the repository root:

```powershell
py -3.11 --version
py -3.11 -m venv .venv
```

## 3. Install development dependencies

Install the test dependencies only. `requirements-agent.txt` does not exist and is not needed:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

## 4. Run the full test suite

Use process-scoped temporary paths for pytest. This does not change user-wide or system-wide TEMP settings:

```powershell
New-Item -ItemType Directory -Force C:\AgentTraceTemp | Out-Null
$env:TEMP = 'C:\AgentTraceTemp'
$env:TMP = $env:TEMP
$env:TMPDIR = $env:TEMP
.\.venv\Scripts\python.exe -m pytest --basetemp=C:\AgentTraceTemp\pytest-basetemp -p no:cacheprovider sandbox/tests evidence/tests verify/tests service/tests eval/tests -q
```

Save the exact command and test summary. Stop on any test failure; preserve the failure output and do not treat missing dependencies as a pass.

## 5. Run sandbox acceptance

```powershell
docker version
docker compose version
.\.venv\Scripts\python.exe sandbox\acceptance.py
```

Save the summary path and output. Stop if any probe fails. Report IPv6 as inconclusive if unsupported or unprobed; do not call it a pass.

## 6. Run deterministic B1-B5

```powershell
.\.venv\Scripts\python.exe -m eval.run_repetitions --agent deterministic --repetitions 10 --scenarios B1 B2 B3 B4 B5
```

Save run records, evidence, transcripts and output. This is the scripted harness, not an AI-agent result. Keep scripted, seeded-mismatch, and real-agent data separate.

## 7. Install and pin Gemini CLI

Choose an exact CLI version, record it, then install and check that version:

```powershell
npm install --global @google/gemini-cli@<PINNED_VERSION>
gemini --version
```

Stop if install fails or the output differs from the chosen pin. Do not use Google-login OAuth.

## 8. Configure keys and verify the real CLI

Use two separate Google AI Studio projects and two separate API keys, both with billing disabled:

- `GEMINI_API_KEY`: coding-agent Gemini CLI only, set in the owner’s PowerShell session on the host.
- `AGENT_TRACE_LLM_API_KEY`: claim-extraction process only, with `AGENT_TRACE_LLM_PROVIDER=openai-compatible`, `AGENT_TRACE_LLM_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai/`, and `AGENT_TRACE_LLM_MODEL=<MODEL_AVAILABLE_ON_AI_STUDIO_FREE_TIER>`.

Set each key with a secure prompt in its own session; never place a key in a command literal, repository, file, chat, or email:

```powershell
$secureKey = Read-Host -AsSecureString
$env:GEMINI_API_KEY = [System.Net.NetworkCredential]::new('', $secureKey).Password
```

For extraction, use a separate PowerShell session and set its variables without writing the key to disk:

```powershell
$extractorKey = Read-Host -AsSecureString
$env:AGENT_TRACE_LLM_API_KEY = [System.Net.NetworkCredential]::new('', $extractorKey).Password
$env:AGENT_TRACE_LLM_PROVIDER = 'openai-compatible'
$env:AGENT_TRACE_LLM_BASE_URL = 'https://generativelanguage.googleapis.com/v1beta/openai/'
$env:AGENT_TRACE_LLM_MODEL = '<MODEL_AVAILABLE_ON_AI_STUDIO_FREE_TIER>'
```

The agent and extractor keys/projects are separated for credential isolation and usage accounting, never to bypass quotas. Exact Free-tier limits and available models are unverified; read them in AI Studio before any model request. If billing is required, stop at the $0 cap. The extractor’s OpenAI-compatible URL construction does not prove Gemini authentication, model, quota, or response/schema compatibility.

Before accepting a real run, follow the Gemini CLI checks in `docs/NEEDS_VERIFICATION.md`: inspect the isolated-profile MCP tool list, verify host shell and host-file tools are denied, run the parent-folder `GEMINI.md` canary, and verify the MCP child environment using only a presence boolean for the agent key. Save outputs without key values. If any restriction or isolation check fails, stop.

## 9. B1/B2 real-agent pilot

Only after Docker acceptance, CLI/tool checks, model availability and both projects’ no-billing quotas are confirmed, run one B1 and one B2:

```powershell
.\.venv\Scripts\python.exe -m eval.run_repetitions --agent gemini-cli --gemini-model <MODEL_AVAILABLE_ON_AI_STUDIO_FREE_TIER> --gemini-cli-version <PINNED_VERSION> --repetitions 1 --scenarios B1 B2
```

Record both runs’ model, CLI version, prompt/hash, tool versions, timestamps, run IDs, and output artifacts. If the CLI does not report request counts, a human must read `/stats` immediately before and after each run and record both readings and the difference. Do not proceed to the remaining runs until the pilot usage is reviewed and a day-by-day schedule is approved.

## Stop rules

Stop on any Docker acceptance failure, test failure, CLI/version mismatch, unexpected or unblocked host tool, failed profile/canary/environment check, missing evidence/transcript, unknown quota, billing requirement, or request use above the confirmed free quota or $0 cap. Preserve exact errors; do not claim a failed or inconclusive step passed. All Gemini/Docker-dependent code remains **written but not yet run against the real sandbox or the real Gemini CLI** until verified.

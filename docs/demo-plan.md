# Agent Trace demo plan

This plan is **written but not yet run against the real sandbox or the real
Gemini CLI**. A live demo has not been verified on this host.

## Primary path

Run the deterministic scripted harness on a friend's machine with Docker
Desktop and Compose installed. The scripted harness needs Docker and does not
need an API key. Do not describe its output as real-agent behavior.

Before the demo, on that machine:

- Confirm Docker Desktop is running and docker version shows Client and
  Server; record Docker and Compose versions.
- Run and save the sandbox acceptance summary.
- Run the deterministic B1-B5 scripted scenarios and save each run record,
  evidence bundle, host transcript, proxy/fixture logs, and synthetic report
  outputs.
- Start the local dashboard with populated saved records; save a screenshot
  showing runs, verification results, alerts, and the Refresh control.
- Save the exact commands, console output, and a short screen recording.
- Keep the scripted-harness, seeded-mismatch, and real-unmodified result sets
  separate. Do not include invented or unlabeled gold results.

## Live walkthrough

Show the Docker acceptance summary, then run one deterministic scenario using
the local fixtures. Show its evidence and deterministic verification result,
open the dashboard, and refresh it after a second fixture report creates a new
alert. Explain that this path uses the scripted harness, not Gemini, and
requires no API key.

## Backup if Docker or the network fails

Use the saved screen recording and saved artifacts. Show the saved run record,
evidence, transcript, logs, dashboard screenshot, and test output as separate
artifacts. Do not claim the failed live step succeeded. If Docker images were
not already available and the network is down, do not start image pulls; switch
to the recording and report the exact blocker.

Do not attempt a real Gemini demo until the pinned CLI, key isolation, MCP
restrictions, Docker sandbox, and real-run checks have been verified. No such
checks have been performed for this plan.

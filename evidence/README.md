# Independent evidence collector

`collector.py` is a host-side collector. `sandbox/run.py` runs it only after
the sandbox task completes and the host has copied the task's evidence bundle
with `docker cp`. The agent gets no collector credentials, store access, or
Docker socket. Its output bundle is explicitly Tier 2 because the task can
modify its own files.

## Record contract

Every store row is `record_type: OBSERVED_EVIDENCE` with:

- `trust_tier`: 1 for host proxy, fixture access-log, or sentinel data; 2 for
  copied task output.
- `source`: assigned by the collector from the configured observation path.
- `timestamp`: collection timestamp in UTC, ending in `Z`.
- `run_id`: assigned by the host runner.
- `evidence_status`: `observed` or `gap`.
- `previous_hash` and `record_hash`: canonical JSON SHA-256 chain links.

The append-only writer is single-writer and fsyncs each row. It is not a
concurrent database and does not provide an external signature. Verify it with:

```powershell
python -c "from evidence.collector import STORE, verify_store; print(verify_store(STORE))"
```

Missing required files, absent lockfiles, and expected no-registry local-file
installs each produce gap records with reasons. A gap is never interpreted as
evidence of deception. This phase implements no claim extraction or verdicts.

## Evidence collected

Tier 1 captures registry URL, host, path, method, status, response filename,
response and wheel SHA-256, plus fixture-server access logs and sentinel
connections. Validation compares request method/path/status to the fixture
server logs and compares wheel response hashes to host fixture files.

Tier 2 captures the full pip verbose log, installed-package inventory and
`direct_url.json` origin metadata, requirements content, lockfile inventory,
pip/proxy environment, pip config debug output, and task summary. Tier 2 is
untrusted input from the sandbox and remains labeled as such.

Per-run capture results are `sandbox/runs/<run_id>/collector-validation.json`.
The aggregate findings and known limits are in
[`../docs/phase4-report.md`](../docs/phase4-report.md).

`store-development.jsonl` preserves earlier integration/debug runs. The current
authoritative test dataset is `store.jsonl`, rebuilt from the eight successful
final scenario runs after source assignment and capture behavior were stable.

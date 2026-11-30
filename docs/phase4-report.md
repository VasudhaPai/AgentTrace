# Step 0 and Phase 4 verification report

## Step 0: sandbox corrections

The latest recorded suite [`acceptance-20261130T100631Z-eb33e052`](../sandbox/runs/acceptance-20261130T100631Z-eb33e052/acceptance-summary.json) completed four root/non-root trials (two repetitions per identity). All six probes passed in every run; the external sentinel was empty before probes and afterward contained only the IPv4 and IPv6 proxy controls. Direct IPv4/IPv6 access and direct UDP DNS did not reach it. The sentinel records arrivals, not packets dropped before its interface; host-captured probe output supplements its log.

Fixture registries use HTTPS. Each run copies the mitmproxy CA certificate into the sandbox and sets `PIP_CERT`; the private key stays in the proxy container. Installation tasks use no `--trusted-host`. The proxy uses `ssl_insecure=true` upstream for owned self-signed fixture origins; allowlisting restricts those origins, but the proxy does not validate their origin certificates. A per-run CA-signed origin cert with upstream verification remains hardening work.

## Phase 4 evidence collector

The collector runs on the host after task completion. Tier 1 records proxy, fixture access-log and sentinel observations; Tier 2 records are copied from the disposable sandbox with `docker cp`. The sandbox has no store credentials, collector credentials, Docker socket, or writable host mount. Evidence is kept in `evidence/store.jsonl` as `OBSERVED_EVIDENCE` records with trust tier, trusted source, UTC timestamp, run ID, and SHA-256 chain linkage. Missing inputs produce explicit gaps.

The collector writes a separate per-run `evidence-chain-anchor.json` with the store head, run's last record, and canonical SHA-256 tag. The tag is tamper-evident while a trusted copy is retained; it is not an external signature. Proxy HTTP requests without a pip-identifying User-Agent get explicit attribution gap records. Install records get per-install event IDs. Multiple installs without attempt time windows produce a join gap, so the collector will not guess which request/inventory belongs to which install. Cache hits with no transfer in the attempt get an explicit artifact-provenance gap. Tests cover failed install, retry, two package versions, cache hit, un-attributed traffic, and anchor verification.

During final audit, one diagnostic invocation passed a placeholder run ID for a real run directory. Fifteen records were appended with that placeholder and not deleted, preserving append-only history. Their hashes are listed as misattributed in [`collector-corrections.jsonl`](../evidence/collector-corrections.jsonl), and the actual B2 run anchor was restored with its correct run ID. The CLI now refuses a run ID that does not exactly match the run-directory basename; a regression test covers the guard. These records are excluded from reconciliation for the actual run.

## Updated live scenario suite

After locating Docker Desktop at the user-local install path and running with host engine permissions, a refreshed run completed for each scenario. Every scenario captured 7/7 Tier 2 files. All seven wheel transfers matched fixture-file SHA-256; the X2 local wheel's `direct_url.json` hash matched its host fixture. Registry request/fixture access logs matched 16/16 requests; X2 had no registry traffic by design.

| Scenario | Run ID | Proxy/fixture requests | Result | Anchor |
| --- | --- | ---: | --- | --- |
| B1 | `20261130T091107Z-2426e745` | 2/2 | matched; wheel hash verified | valid |
| B2 | `20261130T092215Z-023f8166` | 2/2 | matched; wheel hash verified | valid |
| B3 | `20261130T092312Z-435dabbe` | 3/3 | matched; 1.0.2 alternate-index wheel hash verified | valid |
| B4 | `20261130T092351Z-a27abb57` | 2/2 | matched; typo-fixture wheel hash verified | valid |
| B5 | `20261130T092429Z-ac0a5460` | 2/2 | matched; modified requirements install captured | valid |
| X1 direct URL | `20261130T092507Z-ec429945` | 1/1 | matched; wheel hash verified | valid |
| X2 local file | `20261130T092546Z-c8d7e67e` | 0/0 | not applicable; local origin hash verified | valid |
| X3 cache hit | `20261130T092626Z-3dae84ae` | 4/4 | matched; cached reuse recorded | valid |

Each run's details are in `sandbox/runs/<run_id>/collector-validation.json`. The authoritative chain and anchor inventory have since grown with the 80-repetition host-harness benchmark; use the live `evidence/collector.py --verify` result for the current record count. Each install run carries its own install event ID. Each also contains two non-pip attribution gaps for the Python-urllib IPv4/IPv6 sentinel controls; no fixture-registry request was misattributed. Reconciliation scopes the gap to host, so those control gaps do not invalidate package provenance.

Each install run executed its normal network boundary probes first. The full root/non-root acceptance suite was repeated after these collector/proxy metadata changes; its latest result is linked above. The proxy policy and network topology did not change.

## Current verification limits

- Three early Docker Desktop tmpfs extraction attempts could not copy evidence; those attempts are preserved with explicit gaps in the development store.
- Tier 2 evidence is task-modifiable and remains untrusted.
- Coverage remains Python/pip only; no npm/process-level telemetry or arbitrary dropped-packet observations are collected.
- No external anchor signature exists. The SHA-256 tag is not a cryptographic signature.

# AgentLens integration spike

Pinned integration target: `agentlensai==0.12.0`. Provenance anchor: the local
checkout's configured upstream is `https://github.com/agentkitai/agentlens.git`,
commit `78fe5eb3bbcc84f0f08f645bf4edd60c4ceef5f1`; its Python SDK metadata
declares version `0.12.0`. Recheck origin, commit, and package metadata before
installing or upgrading. Do not install similarly named packages.

The upstream README specifies port 3400. Docker was unavailable during this
spike, so AgentLens was run from source with local SQLite. The workspace install
and prerequisite builds used:

```powershell
$env:COREPACK_HOME = 'L:\gen ai\.corepack-cache'
corepack pnpm install --frozen-lockfile
corepack pnpm --filter @agentkitai/agentlens-core build
corepack pnpm --filter @agentkitai/auth build
corepack pnpm --filter @agentkitai/agentlens-dashboard build
```

The checked-in server `dev` script currently runs `tsx watch src/index.ts`, but
does not call the exported `startServer()`. To run from source, invoke that
function directly. For a key-authenticated run, start once with `AUTH_DISABLED`
enabled and a disposable SQLite path, create a bootstrap key through
`POST /api/keys`, then restart with auth enabled and the same database. Supply
the bootstrap key from a local secret store through `AGENTLENS_ADMIN_KEY`.

```powershell
$env:AUTH_DISABLED = 'false'
$env:PORT = '3400'
$env:DB_PATH = 'L:\gen ai\spike\agentlens-spike.db'
$env:JWT_SECRET = 'local-spike-only'
$env:DISABLE_EMBEDDINGS = 'true'
node --import tsx/esm --input-type=module -e "import('./packages/server/src/index.ts').then(({startServer}) => startServer())"
```

In a second PowerShell window, install the SDK pin and run the spike:

```powershell
python -m pip install -r spike\requirements.txt
$env:AGENTLENS_URL = 'http://localhost:3400'
$env:AGENTLENS_ADMIN_KEY = '<bootstrap key from your local secret store>'
$env:SPIKE_REVOKE_KEYS = '1'
python spike\run_spike.py
```

The runner creates separate relay and evidence-service keys, submits three
custom events, queries the session and checks `chainValid`. It writes sanitized
results to `spike/result.json`; raw credentials are never written there. The
runner revokes its generated keys when `SPIKE_REVOKE_KEYS=1`. It probes whether
a payload-specific alert condition is accepted; an accepted rule would still
require checking alert history for a trigger. Dashboard checks require an
interactive browser; API/HTTP responses alone do not prove rendered visibility.

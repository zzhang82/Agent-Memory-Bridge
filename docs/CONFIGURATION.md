# Configuration Guide

Copy [config.example.toml](../config.example.toml) to a local path you control,
then edit only the sections you actually need. Basic bridge usage does not require
profile imports, telemetry, or classifier assistance.

A clean starting point is:

```text
~/.config/agent-memory-bridge/config.toml
```

For client registration examples, see [INTEGRATIONS.md](INTEGRATIONS.md).
Optional HTTP bind, host/origin, token-file and container-volume settings are
documented in [Remote deployment](REMOTE-DEPLOYMENT.md). They do not change the
default local stdio transport or the local SQLite/WAL authority contract.
Security model and vulnerability reporting guidance live in
[SECURITY.md](../SECURITY.md).

## Docker Runtime Defaults

The Docker image sets the bridge home to a neutral container path:

```text
AGENT_MEMORY_BRIDGE_HOME=/data/agent-memory-bridge
```

Mount a host directory at that path to keep the SQLite database and logs across
container restarts. The image does not set a client-specific home by default.

If you use a config file with Docker, mount it read-only and point the bridge at
the container path:

```bash
docker run --rm -i \
  -e AGENT_MEMORY_BRIDGE_HOME=/data/agent-memory-bridge \
  -e AGENT_MEMORY_BRIDGE_CONFIG=/config/config.toml \
  -v /path/to/bridge-home:/data/agent-memory-bridge \
  -v /path/to/agent-memory-bridge-config.toml:/config/config.toml:ro \
  agent-memory-bridge:local
```

## `[bridge]`

Core local runtime settings.

- `home`: root directory for the bridge database and logs
- `db_path`: SQLite database file name or path relative to `home`
- `log_dir`: log directory relative to `home`

The sample config uses neutral defaults under `~/.local/share/agent-memory-bridge`.

v0.36 does not discover an older home at `~/.codex/mem-bridge`. The directory is left where it is, and a new process does not open it.

To keep using that directory, set `AGENT_MEMORY_BRIDGE_HOME` to its path before you start AMB. To move it, stop AMB and copy the directory to `~/.local/share/agent-memory-bridge`. AMB does not copy or delete the old directory for you, and it does not search a coding-client home to find it.

## `[security]` and `[signals]`

The default profile is intended for one trusted local operator:

```toml
[security]
operating_profile = "local-single-user"

[signals]
require_claim_before_ack = false
```

`hardened-local` turns on claim-before-ack and rejects trusted-shell command
providers. It does not add authenticated identity, namespace ACLs, sandboxing,
or multi-user isolation. Set `require_claim_before_ack = true` independently if
you want strict Signal workflow without changing the rest of the profile.

## `[maintenance]`

```toml
[maintenance]
log_max_bytes = 10000000
log_backup_count = 3
db_warn_bytes = 1000000000
wal_warn_bytes = 256000000
```

Managed JSONL logs rotate at `log_max_bytes` and retain at most
`log_backup_count` backups. The database and WAL thresholds are warnings shown
by health checks; they do not delete data automatically.

## `[classifier]`

Optional enrichment layer that adds inferred tags to stored records.

| Mode | Behavior |
|---|---|
| `mode = "off"` | deterministic rule path only |
| `mode = "shadow"` | classifier runs and divergence is recorded, but stored tags are unchanged |
| `mode = "assist"` | classifier tags enrich reflex output while keyword and rule logic remain the fallback |

`minimum_confidence = 0.6` prevents assist mode from merging low-confidence tags
into the final record.

Shadow mode is the safe starting point. Assist mode makes sense after you trust
the classifier on your own corpus.

When `provider = "command"` is configured, use a TOML argv array:

```toml
[classifier]
command = ["python", "/path/to/classifier.py"]
trusted_shell = false
max_input_bytes = 1000000
max_output_bytes = 2000000
max_stderr_bytes = 65536
env_allowlist = []
```

AMB uses `shell=False` by default, sends classification candidates as JSON on
stdin, expects JSON on stdout, and enforces timeout and byte limits. The child
receives a small platform environment plus the named allowlist. Timeout or
overflow terminates the provider process tree. `trusted_shell = true` is an
explicit compatibility escape hatch and is rejected by `hardened-local`.

These controls are resource and quoting boundaries, not a sandbox. The command
can still read files or use the network with the bridge process's privileges.
Only configure code you control. See
[SECURITY.md](../SECURITY.md#classifier-command-trust-boundary).

## `[telemetry]`

Metadata-only observability spans.

| Mode | Behavior |
|---|---|
| `mode = "off"` | lightweight local logs only |
| `mode = "jsonl"` | writes metadata-only spans to `$AGENT_MEMORY_BRIDGE_HOME/telemetry/spans.jsonl` |

Telemetry intentionally excludes raw memory content, recall query text, and export
bodies. It is meant for local proof, benchmark summaries, and runtime diagnostics,
not transcript capture.

## `[retrieval]`

Controls recall ranking mode. The default remains conservative:

```toml
[retrieval]
mode = "lexical"
hybrid_semantic_weight = 18.0
recall_receipt_secret_path = "recall-receipt-secret.json"
embedding_provider = "hash"
embedding_capability = "hashed_lexical"
embedding_command = []
embedding_model = ""
embedding_dim = 64
embedding_timeout_seconds = 10
```

| Mode | Behavior |
|---|---|
| `lexical` | SQLite FTS5 recall |
| `semantic` | exact cosine scoring over eligible rows when a command provider declares `embedding_capability = "semantic"` |
| `hybrid` | lexical recall plus the semantic arm only when that semantic provider contract is present; otherwise lexical order is preserved with diagnostics |

The semantic sidecar is a derived cache. It is not source of truth and can be
rebuilt from the `memories` table.

Retrieval capability is deliberately explicit:

- `lexical` is the SQLite FTS5 path.
- `hashed_lexical` is the bundled deterministic token-hash sidecar. It is useful
  for shadow tests and regression checks, but it is not semantic retrieval.
- `semantic` requires `embedding_provider = "command"` and
  `embedding_capability = "semantic"` for a local command you have validated to
  return semantic vectors.

If `mode = "semantic"` is configured without a declared semantic provider, AMB
fails closed. If `mode = "hybrid"` is configured without that provider, AMB skips
the semantic arm and preserves lexical ordering.

Embedding providers:

| Provider | Behavior |
|---|---|
| `hash` | bundled deterministic hashed-lexical vectorizer; no extra dependencies |
| `command` | trusted local command that receives texts as JSON on stdin and returns vectors as JSON on stdout |

The command provider lets you connect local tools such as an Ollama wrapper,
llama.cpp wrapper, or sentence-transformers script without adding a default
runtime dependency. It is disabled unless you set both:

```toml
[retrieval]
embedding_provider = "command"
embedding_capability = "semantic"
embedding_command = ["python", "/path/to/local_embedding_gateway.py"]
embedding_trusted_shell = false
embedding_model = "local-model-name"
embedding_dim = 768
embedding_max_input_bytes = 1000000
embedding_max_output_bytes = 4000000
embedding_max_stderr_bytes = 65536
embedding_env_allowlist = []
```

AMB sends:

```json
{"texts": ["..."], "dim": 768, "model": "local-model-name"}
```

and expects either:

```json
{"vectors": [[0.1, 0.2]], "model": "local-model-name"}
```

or, for a single text:

```json
{"vector": [0.1, 0.2], "model": "local-model-name"}
```

Command output vectors must match `embedding_dim`. AMB normalizes vectors before
storing them in the derived sidecar. If `embedding_model` is omitted, AMB stores
a command-hash model id so a changed command does not silently satisfy the old
sidecar health check. The raw command string is config only and is not stored in
the `memory_embeddings` table.

Semantic scoring is full-store and exact, so its CPU cost is `O(N)` in the
eligible namespace; recall is never truncated to the newest records. Missing or
stale sidecar rows are filled by the embedding scheduler, whose batch size is
`AGENT_MEMORY_BRIDGE_EMBEDDING_SCHEDULER_BATCH_SIZE`.

Like classifier commands, embedding commands are trusted local code. They use
`shell=False`, sanitized environment variables, bounded I/O, timeout, and
process-tree termination by default, but they are not sandboxed. See
[SECURITY.md](../SECURITY.md#embedding-command-trust-boundary).

Start with `lexical`, run a hybrid shadow benchmark, then decide whether your
local corpus benefits from `hybrid`:

```bash
python ./scripts/run_benchmark.py --include-hybrid
```

The commands below use `<venv-python>` for the derived interpreter from the
[GitHub install guide](../llms-install.md).

Index health can be inspected without mutating durable records:

```bash
<venv-python> -m agent_mem_bridge index-health
<venv-python> -m agent_mem_bridge index-health --strict-embeddings
```

`index-health` requires the FTS5 cache to be healthy by default. Embedding
completeness is only required with `--strict-embeddings`, because embeddings are
optional until you choose semantic or hybrid retrieval.

Derived indexes can be rebuilt safely:

```bash
<venv-python> -m agent_mem_bridge index-rebuild --fts
<venv-python> -m agent_mem_bridge index-rebuild --embeddings
```

These commands rebuild cache tables only. They do not change `memories` rows.

## Recall Receipts And Feedback Binding

Non-empty durable memory text recall can return a `recall_receipt` when
`kind = "memory"` is explicit. AMB does not emit these receipts for filter-only
memory recall, Signal recall, browse, or export.

The receipt is a 15-minute HMAC-signed token. By default the signing secret is
created at `recall-receipt-secret.json` beside the bridge database, or at
`[retrieval].recall_receipt_secret_path` /
`AGENT_MEMORY_BRIDGE_RECALL_RECEIPT_SECRET_PATH` when configured. A relative
config path is resolved from the database directory. The secret file contains a
bridge instance id and HMAC key and is created with private-file checks. Rotate
it by stopping AMB and replacing the file; outstanding receipts from the old
secret will no longer validate.

Receipt tokens are tamper-evident, not encrypted. Treat them as sensitive local
metadata because the signed payload can identify the namespace, retrieval mode,
database epoch, result memory ids and ranks, and hashes of recall inputs.

The `feedback` MCP tool validates the receipt, namespace, memory id, result
rank, expiry, bridge instance id, and database epoch before appending feedback.
Feedback is shadow-only evidence. It does not mutate memory rows, indexes,
belief records, recall results, or ranking behavior.

## `[embedding_scheduler]`

Optional background maintenance for the semantic sidecar cache.

```toml
[embedding_scheduler]
enabled = false
state_path = "embedding-sidecar-state.json"
interval_seconds = 3600
batch_size = 100
max_batches_per_cycle = 5
backlog_delay_seconds = 5
```

When enabled, `agent-memory-bridge service` periodically checks the active
embedding provider/model/dimension and warms missing or stale rows in
`memory_embeddings`. A service cycle drains up to `max_batches_per_cycle`.
When backlog remains, the next batch is due after `backlog_delay_seconds` rather
than the normal interval; a fully drained sidecar returns to `interval_seconds`.

This scheduler:

- writes only the derived `memory_embeddings` cache
- never changes `memories` rows
- does not enable `semantic` or `hybrid` retrieval by itself
- uses the same embedding trust boundary as semantic/hybrid recall
- stores only local scheduler state in `state_path`

Use this when you want the sidecar to be ready before task-time recall, then keep
using `index-health --strict-embeddings` and benchmarks to decide whether
`hybrid` is good enough for your corpus.

## `[service]`

Optional background automation.

- `[service]` controls the lightweight polling wrapper around the four core service lanes:
  `reflex`, `consolidation`, `governance`, and `embeddings`

AMB Core no longer includes a Codex watcher lane. Background automation is limited to the four service lanes above:
- `reflex`: first-pass summary-to-learn/gotcha promotion
- `consolidation`: stronger belief-candidate compression
- `governance`: review-trigger scanning over hidden learning candidates
- `embeddings`: periodic embedding sidecar maintenance

These service lanes are not required for basic MCP usage. The service holds `bridge-home/service.lock` for the lifetime of the process.
The file contains operator metadata, while the OS-level lock is the actual
ownership boundary; a leftover unlocked metadata file does not block restart.
`agent-memory-bridge service --once` returns `1` when an enabled lane fails and
`3` when another service owns the lock. `--allow-multiple-services` bypasses the
lock explicitly and may duplicate classifier calls, signals, or state work.

The service also writes `service-health.json` with its PID, cycle timestamps,
lane status, last success, duration, and consecutive failure count. Lanes remain
sequential; `slow_lane_seconds` marks a completed lane as slow without trying to
cancel Python or SQLite work. `heartbeat_stale_seconds` controls when `doctor`
reports a held lock with stale or missing heartbeat state.

## Database health and maintenance

The SQLite database remains the authority. Use its maintenance commands instead
of copying an active WAL database file directly:

```bash
<venv-python> -m agent_mem_bridge db-health
<venv-python> -m agent_mem_bridge db-health --full
<venv-python> -m agent_mem_bridge db-health --repair-projections
<venv-python> -m agent_mem_bridge backup --output /path/to/bridge-backup.db --full-verify
<venv-python> -m agent_mem_bridge verify-backup --input /path/to/bridge-backup.db
<venv-python> -m agent_mem_bridge restore --input /path/to/bridge-backup.db --force
<venv-python> -m agent_mem_bridge wal-checkpoint --mode passive
<venv-python> -m agent_mem_bridge signal-cleanup --acked-older-than-days 30
```

`db-health` runs SQLite and projection checks. Projection repair rebuilds
content hashes, typed metadata, tags, relations, and FTS from authoritative rows.
Backup and restore use the SQLite backup API; restore verifies the source,
coordinates with the service lock, preserves a recovery backup, and rotates the
database epoch so stale poll and background-state cursors fail or reset clearly.
Restore is deliberately offline maintenance: stop the service and all MCP/client
processes that may write the database before running it. The service lock does
not coordinate arbitrary MCP writers, and a busy target is rejected rather than
presented as an online restore.
The database epoch is a restore-instance guard for cursors and receipt binding.
It is not per-write freshness, identity authentication, or caller provenance.
Signal cleanup is dry-run unless `--apply` is supplied and uses the same governed
deletion path as `forget`.

## Moving or leaving

Two different paths move AMB data, and they are not interchangeable:

1. **`backup` / `verify-backup` / `restore`** is the supported way to move a whole
   AMB home and its SQLite authority to another directory or machine while
   preserving schema v12 rows, relations, and audit history.
2. **The `export` MCP tool** renders one namespace as a derived `markdown`,
   `json`, or `text` view (up to 500 entries per call, excluding hidden learning
   candidates by default) for reading, archiving, or moving notes into external docs/rules.
   Today there is no importer to load `export` output back into AMB.

## `[governance]`

Controls the review-trigger scanner over AMB's own hidden learning-candidate
lane.

```toml
[governance]
trigger_state_path = "governance-trigger-state.json"
trigger_scan_limit = 100
```

Any MCP-compatible client or
runtime can participate by writing policy-gated learning candidates into AMB.
The governance trigger then opens review signals for candidates that need human
or operator attention. It does not approve, promote, rewrite, or delete memory.

## `[reflex]`

Controls the first-pass promotion scanner:

`session -> summary -> learn / gotcha`

```toml
[reflex]
enabled = false
state_path = "reflex-state.json"
scan_limit = 200
```

Keep `enabled = false` for the always-on service unless you are deliberately
reviewing session summaries. Reflex output is intentionally treated as early
evidence. Even when reflex is enabled, it does not feed the stronger
consolidation ladder until a record is explicitly reviewed.

## `[consolidation]`

Controls the stronger compression and belief-candidate scanner:

`reviewed learn / gotcha -> domain-note -> belief-candidate -> belief -> concept-note`

```toml
[consolidation]
enabled = false
state_path = "consolidation-state.json"
scan_limit = 200
allow_reflex_sources = false
```

Keep `enabled = false` for normal always-on local service use unless you are
running a deliberate replay/review pass. Strong compression should not grow
quietly from old session logs.

Keep `allow_reflex_sources = false` even when consolidation is enabled. Set it
to `true` only for tests or deliberate replay experiments where you want
automatic reflex records to feed consolidation directly. Free-form tags such as
`source:reviewed`, `reviewed:true`, or `confidence:human-reviewed` do not bypass
this boundary. A reviewed reflex result must be copied or replaced through an
explicit reviewed workflow before it can feed consolidation while this setting
remains `false`.

## `[upkeep]`

Controls the daily memory report. See [Memory upkeep](MEMORY-UPKEEP.md).

```toml
[upkeep]
nightly = "report"
hour = 3
model_command = []
model_timeout_seconds = 60
model_env_allowlist = []
```

- `nightly`: `report` writes a report and changes nothing. `apply` also archives copies with the same text,
  and moves stale open items one escalation step. `off` turns it off.
- `hour`: the local hour from which the report of the day may run.
- `model_command`: the program that `consolidate --layer 3` asks. Empty means that layer 3 is unavailable.
- `model_env_allowlist`: environment variables to pass to that program, such as the name of an API key variable.

## `[skills]`

```toml
[skills]
catalogs = ["bot-a=/srv/bot-a/skills"]
```

- `catalogs`: skill folders of other agents, each as `name=path`. `skills verify` and the daily report compare them
  with the [skill register](SKILL-REGISTER.md).

## `[profile]`

Names used by the profile-level reflex and consolidation helpers: `namespace`
(default `global`), `reflex_actor`, `consolidation_actor`, and title prefixes.
You can leave this section alone if you only want the basic bridge runtime.

## Runtime Environment Variables

| Variable | Purpose |
|---|---|
| `AGENT_MEMORY_BRIDGE_HOME` | root directory for the bridge database and logs |
| `AGENT_MEMORY_BRIDGE_CONFIG` | path to the active `config.toml` |
| `AGENT_MEMORY_BRIDGE_DEFAULT_SOURCE_CLIENT` | optional provenance default for the launching client |
| `AGENT_MEMORY_BRIDGE_DEFAULT_CLIENT_TRANSPORT` | optional transport default, usually `stdio` |
| `AGENT_MEMORY_BRIDGE_AUTHORITY_URL` | optional remote Streamable HTTP authority URL; when set, the lifecycle hook does not open a local database |
| `AGENT_MEMORY_BRIDGE_RETRIEVAL_MODE` | `lexical`, `semantic`, or `hybrid` |
| `AGENT_MEMORY_BRIDGE_HYBRID_SEMANTIC_WEIGHT` | fusion weight used when hybrid combines semantic sidecar scores with lexical results |
| `AGENT_MEMORY_BRIDGE_RECALL_RECEIPT_SECRET_PATH` | path to the local HMAC secret used for short-lived recall receipts |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_PROVIDER` | `hash` or `command` |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_CAPABILITY` | `hashed_lexical` by default; set `semantic` only for a validated semantic command provider |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_COMMAND` | trusted local command for semantic vectors |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_TRUSTED_SHELL` | opt in to shell execution; default false and forbidden by `hardened-local` |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_MAX_INPUT_BYTES` | maximum JSON stdin bytes per provider call |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_MAX_OUTPUT_BYTES` | maximum provider stdout bytes |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_MAX_STDERR_BYTES` | maximum provider stderr bytes |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_ENV_ALLOWLIST` | comma-separated extra environment variable names |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_MODEL` | logical model id stored with embedding sidecar rows |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_DIM` | expected embedding vector dimension |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_TIMEOUT_SECONDS` | timeout for each embedding command call |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_SCHEDULER_ENABLED` | enable periodic embedding sidecar maintenance in `service` |
| `AGENT_MEMORY_BRIDGE_REFLEX_ENABLED` | enable summary-to-learn/gotcha reflex promotion in `service`; default is false |
| `AGENT_MEMORY_BRIDGE_CONSOLIDATION_ENABLED` | enable strong consolidation in `service`; default is false |
| `AGENT_MEMORY_BRIDGE_SKILL_CATALOGS` | skill folders to verify, as `name=path`, separated by commas |
| `AGENT_MEMORY_BRIDGE_UPKEEP_NIGHTLY` | daily upkeep report: `off`, `report` or `apply`; default is `report` |
| `AGENT_MEMORY_BRIDGE_UPKEEP_HOUR` | local hour from which the daily report may run; default is 3 |
| `AGENT_MEMORY_BRIDGE_UPKEEP_MODEL_COMMAND` | program that `consolidate --layer 3` asks |
| `AGENT_MEMORY_BRIDGE_UPKEEP_MODEL_TIMEOUT_SECONDS` | seconds to wait for that program; default is 60 |
| `AGENT_MEMORY_BRIDGE_UPKEEP_MODEL_ENV_ALLOWLIST` | comma-separated variables to pass to that program |
| `AGENT_MEMORY_BRIDGE_CONSOLIDATION_ALLOW_REFLEX_SOURCES` | allow automatic reflex learn/gotcha rows to feed stronger consolidation; default is false |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_SCHEDULER_STATE_PATH` | local state file for sidecar scheduler timing |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_SCHEDULER_INTERVAL_SECONDS` | minimum seconds between scheduled sidecar batches |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_SCHEDULER_BATCH_SIZE` | maximum memory rows embedded per due scheduler run |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_SCHEDULER_MAX_BATCHES_PER_CYCLE` | bounded number of backlog batches per service cycle |
| `AGENT_MEMORY_BRIDGE_EMBEDDING_SCHEDULER_BACKLOG_DELAY_SECONDS` | short delay before resuming an unfinished backlog |
| `AGENT_MEMORY_BRIDGE_OPERATING_PROFILE` | `local-single-user` or `hardened-local` |
| `AGENT_MEMORY_BRIDGE_RUN_LEDGER` | set `1` to expose the run ledger MCP tools (`begin_run`, `record_run_event`, `get_run`, `complete_run`); default off |
| `AGENT_MEMORY_BRIDGE_REQUIRE_CLAIM_BEFORE_ACK` | require an active Signal claim before acknowledgement |
| `AGENT_MEMORY_BRIDGE_CLASSIFIER_TRUSTED_SHELL` | opt in to shell execution; default false and forbidden by `hardened-local` |
| `AGENT_MEMORY_BRIDGE_CLASSIFIER_MAX_INPUT_BYTES` | maximum classifier stdin bytes |
| `AGENT_MEMORY_BRIDGE_CLASSIFIER_MAX_OUTPUT_BYTES` | maximum classifier stdout bytes |
| `AGENT_MEMORY_BRIDGE_CLASSIFIER_MAX_STDERR_BYTES` | maximum classifier stderr bytes |
| `AGENT_MEMORY_BRIDGE_CLASSIFIER_ENV_ALLOWLIST` | comma-separated extra environment variable names |
| `AGENT_MEMORY_BRIDGE_SERVICE_SLOW_LANE_SECONDS` | duration that marks a completed service lane as slow |
| `AGENT_MEMORY_BRIDGE_SERVICE_HEARTBEAT_STALE_SECONDS` | age after which doctor reports stale service health |
| `AGENT_MEMORY_BRIDGE_LOG_MAX_BYTES` | rotation threshold for managed JSONL logs |
| `AGENT_MEMORY_BRIDGE_LOG_BACKUP_COUNT` | number of rotated log files retained |
| `AGENT_MEMORY_BRIDGE_DB_WARN_BYTES` | database size warning threshold |
| `AGENT_MEMORY_BRIDGE_WAL_WARN_BYTES` | WAL size warning threshold |

## Onboarding Checks

Use the CLI when you want to validate a fresh install instead of inspecting files
by hand:

```bash
<venv-python> -m agent_mem_bridge doctor
<venv-python> -m agent_mem_bridge verify
<venv-python> -m agent_mem_bridge index-health
```

- `doctor` checks Python, SQLite FTS5, config, permissions, Signal state, size thresholds, and service lock/heartbeat health
- `verify` runs an isolated stdio smoke test without touching your live bridge state
- `index-health` checks derived FTS and optional embedding cache health
- `db-health` adds SQLite quick/full integrity, foreign-key, structured-data,
  Signal-state, and typed-projection checks

## Multi-Machine Note

Keep the live SQLite database local on each machine. Shared SQLite can be useful as
a transition or backup path, but it is not a strong multi-writer live backend.
Move to a hosted backend only if you genuinely need concurrent writes from multiple
machines.

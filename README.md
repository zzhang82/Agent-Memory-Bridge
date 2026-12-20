<p align="center">
  <img src="https://raw.githubusercontent.com/zzhang82/Agent-Memory-Bridge/main/assets/amb-hero.png" alt="Change a rule once. Every agent follows the new one. AMB keeps the current decision and its reason, and Claude Code, Cursor, Codex and pull request checks all read it." width="100%" />
</p>

<h1 align="center">Agent Memory Bridge</h1>

<p align="center"><strong>Your coding agent keeps following rules you already changed. AMB makes it stop.</strong></p>

<p align="center">
  AMB is a decision log for coding agents. Each decision keeps its reason. A new decision supersedes the old one.<br />
  Claude Code, Cursor and Codex read the same current log, and the GitHub Action checks every pull request against it.
</p>

<p align="center"><a href="README.zh-CN.md">简体中文</a> · <a href="https://frankzhang.ca/amb">Website</a> · <a href="https://frankzhang.ca/amb/kitchen/">90-second game</a> · <a href="docs/COMPARISON.md">Comparison</a></p>

<p align="center">
  <a href="https://pypi.org/project/agent-memory-bridge/"><img src="https://img.shields.io/pypi/v/agent-memory-bridge?logo=pypi&logoColor=white" alt="PyPI" /></a>
  <a href="https://modelcontextprotocol.io"><img src="https://img.shields.io/badge/MCP_Server-Enabled-4A90E2?logo=protocolsdotio&logoColor=white" alt="MCP Server" /></a>
  <a href="https://github.com/zzhang82/Agent-Memory-Bridge/actions/workflows/ci.yml"><img src="https://github.com/zzhang82/Agent-Memory-Bridge/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="https://github.com/zzhang82/Agent-Memory-Bridge/releases"><img src="https://img.shields.io/github/v/release/zzhang82/Agent-Memory-Bridge?logo=github&color=2ea44f" alt="GitHub Release" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2ea44f.svg" alt="MIT License" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.11%2B-3776AB.svg" alt="Python 3.11+" /></a>
</p>

**Install in Claude Code** (two commands, no account):

```text
/plugin marketplace add zzhang82/Agent-Memory-Bridge
/plugin install amb@agent-memory-bridge
```

Cursor, Codex and other clients: [Quickstart](#quickstart).

**Or check the rules you already have.** No setup; it only reads files:

```bash
uvx agent-memory-bridge scan
```

```text
Scanned 4 rule files: 3 findings.

Points to a file or folder that does not exist (1)
  CLAUDE.md:12  `src/runtime/` does not exist in the repository.
      closest match: src/core/runtime/

Names a package manager the project does not use (1)
  AGENTS.md:31  Says `npm`, but the project is locked with pnpm (`pnpm-lock.yaml`).

Runs a make target that is not defined (1)
  AGENTS.md:40  `make test-py-3.9` is not a target in `Makefile`.
      closest match: test-py-3.12
```

It reads `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, Cursor and Copilot rules. On 12 open-source AI projects it found 16 outdated rules in 4 of them, and we checked each one by hand. See [Scan your agent rules](docs/SCAN.md).

## What it does today

Each of these works in the current release:

- **It records what you decided, and why.** Say *"we use pnpm, not npm, because lockfile drift broke CI"*. The agent saves the decision with your words as the source and tells you in one line. It does not ask you to confirm.
- **It drops the old rule when you change your mind.** The new decision supersedes the old one. The agent asks you once, and only when a new decision contradicts a saved one. The next session gets one answer.
- **It gives every tool the same log.** Claude Code, Cursor, Codex, Cline, VS Code, and OpenCode read one local SQLite store. With the default local setup, nothing leaves your machine.
- **It checks your pull requests.** The GitHub Action comments when a pull request adds a file that a decision forbids, and it quotes the reason.
- **It starts from what you already wrote.** `decisions import` turns the rules in your `CLAUDE.md`, `AGENTS.md`, and ADRs into decisions.

## Benchmarks

- **Changed decisions:** on 24 project decisions that each changed once (48 questions), AMB returned the current decision in its top 3 for 83% of questions and never returned a replaced one. With the same search, storing every version, as add-only memory does, put a replaced decision in the top 3 for 79% of questions.
- **Search quality:** on [LoCoMo](https://github.com/snap-research/locomo), a public benchmark of 10 long conversations and 1,536 questions, AMB's default search puts the turn that answers the question in its top 10 for 71% of questions. Plain BM25 over the same text does it for 60%.

Both run with no LLM and no embeddings, and one command reruns each. See [Benchmarks](docs/BENCHMARKS.md) for the full tables, the method and what they do not measure.

## Why not just CLAUDE.md?

Keep `CLAUDE.md` for how to build and test. Decisions are different, because they change.

When a decision changes, a rules file keeps the old line until you find it and delete it. The reason is rarely written down. Each tool reads its own file, and no one checks a pull request against it.

AMB keeps decisions the way an [architecture decision record](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions) does. A reversed decision is marked superseded, stays in the history, and is no longer returned as current. Your agent reads the log in every tool, and the GitHub Action reads it on every pull request. For a comparison with Claude Code auto memory, mem0, and claude-mem, see [How it compares](#how-it-compares). To run AMB next to Mem0 or another memory layer, see [Use AMB next to Mem0](docs/WITH-OTHER-MEMORY.md).

## See it in 60 seconds

Three separate processes share one throwaway store. Nothing touches your real memory:

```bash
uv run --no-project --with agent-memory-bridge python examples/quickstart/changed_decision.py
```

```text
Session 1: the team decides on an error format
  stored 20261214074930154371-0bf62bf6

Session 2: mobile v1 is retired, so the decision changes
  20261214074930154371-0bf62bf6 replaced by 20261214074931059664-5aa1f7ff

Session 3: a cold session asks in plain words
  records returned: 1
  record_type: decision
  claim: API errors return RFC 9457 problem+json.
  reason: Mobile v1 is retired and every client now parses problem+json.
  supersedes: 20261214074930154371-0bf62bf6
  lineage: intact

Old rule returned: no
```

The cold session asked in plain words and got one answer: the current rule, its reason, and a pointer to the rule it replaced.

<p align="center">
  <a href="https://frankzhang.ca/amb"><img src="https://raw.githubusercontent.com/zzhang82/Agent-Memory-Bridge/main/assets/readme-loop-v2.gif" alt="Replay of a captured AMB MCP session: session 1 stores a decision with its reason and source, the session ends, and a cold session 2 recalls the same record with lineage intact and recheck current." width="880" /></a>
</p>
<p align="center"><a href="https://frankzhang.ca/amb/kitchen/"><strong>Play the 90-second game → frankzhang.ca/amb/kitchen</strong></a> · <a href="https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/assets/readme-loop-v2.mp4">MP4</a></p>

## Quickstart

You need [uv](https://docs.astral.sh/uv/) (or see [other install options](#going-further)). Every client below shares one local store in `~/.local/share/agent-memory-bridge`, so a decision made in Claude Code is there in Cursor and Codex too.

**1. Add the server to your agent**

Claude Code, as a plugin (the server plus hooks that remind the agent when to check):

```text
/plugin marketplace add zzhang82/Agent-Memory-Bridge
/plugin install amb@agent-memory-bridge
```

Or the server alone: `claude mcp add amb -- uvx agent-memory-bridge serve`.

Cursor (`.cursor/mcp.json`), and most other MCP clients:

```json
{
  "mcpServers": {
    "agent-memory-bridge": { "command": "uvx", "args": ["agent-memory-bridge", "serve"] }
  }
}
```

Codex (`~/.codex/config.toml`):

```toml
[mcp_servers.agent-memory-bridge]
command = "uvx"
args = ["agent-memory-bridge", "serve"]
```

More clients, remote setups and the exact command shape: [Integrations](docs/INTEGRATIONS.md).

**2. Tell the agent when to use it**

Skip this step if you installed the Claude Code plugin; its hooks do it. An MCP server on its own only adds tools. Paste this into `CLAUDE.md`, `AGENTS.md` or your Cursor rules so the agent actually checks:

```markdown
## Project decisions (Agent Memory Bridge)
- Before starting a task, call `recall` with namespace `project:<this repo's folder name>` and the task as the query. Follow current decisions; each one includes its reason.
- When I state a decision ("from now on X, because Y"), `recall` the topic first. If nothing conflicts, `store` it right away as `record_type: decision`, `claim: ...`, `reason: ...` with my words as the source; don't ask. If it is about specific files, add `applies_to: <path globs>` or `forbids: <path globs>`.
- If it replaces or contradicts a current decision, ask me once, then call `revise` on the old record instead of storing a second one.
- After a `store` or `revise`, tell me in one line what you saved or replaced.
- Store a gotcha only after you reproduced and fixed it. Never store your own guesses.
```

Want the reminder wired into hooks instead of a rules file? `triggers install <client>` does that; see [Going further](#going-further).

**3. Try it**

In one session: *"We use pnpm, not npm, because lockfile drift broke CI twice. Remember that."*

Open a new session and ask the agent to add a dependency. It should recall the rule and use pnpm. Later, change your mind (*"We're moving to bun; revise the package manager decision"*) and a new session gets only the bun rule.

**4. Bring in the rules you already wrote**

From your project root, `uvx agent-memory-bridge decisions import` lists the rules it finds in `CLAUDE.md`, `AGENTS.md` and ADRs (`docs/adr`, `docs/decisions`), each with its file and line. Nothing is saved until you pick: `--only 1,3,5-7` saves those, `--yes` saves all. Running it again skips what is already saved.

## Check pull requests against your decisions

Give a decision the paths it covers, as `applies_to:` or `forbids:` globs (the pnpm decision above could say `forbids: package-lock.json | yarn.lock`). Export the current decisions into the repo and commit the file:

```bash
uvx agent-memory-bridge decisions export   # writes .amb/decisions.md
```

Then add the GitHub Action. On each pull request it leaves one comment when the PR adds or edits a file a decision forbids, and it reminds reviewers of the decisions that cover the files it changes, each with its reason. It stays silent when nothing applies.

```yaml
# .github/workflows/decisions.yml
on: pull_request
permissions:
  contents: read
  pull-requests: write
jobs:
  decisions:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
      - uses: zzhang82/Agent-Memory-Bridge@v0.43.0
```

Before you push, `agent-memory-bridge decisions check --base origin/main` prints the same report. Matching rules and options: [Decision check](docs/DECISION-CHECK.md).

## How it compares

`CLAUDE.md` is still the right place for how to build and test. AMB is for the decisions that change. Summary of each project's own docs as of December 2026; sources and details are in the [comparison](docs/COMPARISON.md).

| | `CLAUDE.md` / rules files | Claude Code auto memory | mem0 / OpenMemory | claude-mem | **AMB** |
|---|---|---|---|---|---|
| Who decides what is kept | You, by editing a file | Claude | An LLM extracts facts | Automatic capture of every session | **You say it; the agent stores it and asks only on a conflict** |
| When a decision changes | Edit by hand; if two rules conflict the agent may pick either | Claude is asked to merge or drop stale notes | New facts are added; old ones stay | Not documented | **`revise` replaces it; the old rule is no longer recalled, history is kept** |
| Reason kept with the rule | If you write it | Sometimes | No | In summaries | **Always: claim + reason + source** |
| Shared across Claude Code, Cursor, Codex | One file per tool | Claude Code only | Yes, over MCP | Claude Code first | **Yes, one local store over MCP** |
| Where it lives | Your repo | `~/.claude` | Hosted, or self-hosted Docker | Local SQLite | **Local SQLite, no account** |

AMB keeps only what you said and pitfalls that were reproduced, each with its source. The agent does not store its own guesses, and it asks you only when a new decision would replace an old one. That is on purpose: recall stays short and nothing has to be cleaned up later.

## What else it does

1. **Decisions and rules**: one confirmed decision and its reason, so the next session knows *why* the code is written that way.
2. **Replacing outdated decisions**: replaced rules stop surfacing by default but stay in the change history.
3. **Agent handoffs with timeouts**: one worker claims a short-lived handoff item so parallel agents do not step on the same task.
4. **Tracked work runs and receipts** (opt-in with `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1`): multi-step run progress, verified outcomes, and receipts showing which memories surfaced.
5. **Client setup and reminders**: `connect` configures Claude Code, Cursor, Codex, Cline and VS Code and checks the connection; `triggers install` adds per-client reminders.

Reading the Python source or raw MCP JSON? The [Plain-Words to Code Glossary](docs/GLOSSARY.md) maps these names to code and wire terms (`namespace`, `supersedes`, `signal`, `lease_seconds`, `episode`, `attestation`).

## Going further

<details>
<summary>Other install options, project binding, and the original two-process loop</summary>

AMB requires **Python 3.11+** and Git.

Current package/source version: `0.43.0`.

Without uv, install into a virtual environment and point your client at it:

```bash
python3 -m venv .amb-venv
.amb-venv/bin/python -m pip install agent-memory-bridge==0.43.0
.amb-venv/bin/python -m agent_mem_bridge project init . --yes
.amb-venv/bin/python -m agent_mem_bridge doctor
```

In later commands, `<venv-python>` means `.amb-venv/bin/python` on Linux and macOS. `project init` detects the Git repository and proposes a namespace such as `project:my-app`; it accepts `--yes` for non-interactive runs and `--dry-run` to preview without writing. It does not learn decisions from the tree. After that, `project resolve .` returns the namespace.

Run `<venv-python> -m agent_mem_bridge` with one persistent `AGENT_MEMORY_BRIDGE_HOME`. Configure a client with `connect <client> --yes` (and `triggers install <client> --yes`), or write the command shape by hand from [Integrations](docs/INTEGRATIONS.md). Connection is real when the client lists `store` and `recall`.

Store one confirmed decision with `store`:

```text
record_type: decision
claim: Merge pull requests only after CI is green on the target branch.
reason: Broken main blocked two releases this month.
```

Free-form `kind="memory"` notes still recall, while `explore` and `inspect` list records that declare `record_type: decision` or `record_type: constraint`.

The original proof is a local stdio recording: one process stores a decision, a second process on the same AMB home recalls the claim and the reason. Its source is [examples/demo/first-win-demo.cast](examples/demo/first-win-demo.cast), regenerated with `python ./scripts/build_first_win_cast.py`. The animation above is a replay of an MCP session from the installed server, recorded from an earlier version of [frankzhang.ca/amb](https://frankzhang.ca/amb).

```text
# Session A: store one explicit decision
namespace: project:checkout-app
claim: Merge pull requests only after CI is green on the target branch.
reason: Broken main blocked two releases this month.
stored: true

# Session B: a second stdio process, same home, recall at start
query: What is required before we merge a pull request?
claim: Merge pull requests only after CI is green on the target branch.
reason: Broken main blocked two releases this month.
same_record: true
fresh_process: true
```

</details>

<details>
<summary>Clients, triggers, an existing home, and optional review</summary>

Connect a supported client in one command and run the three-tier connection check:

```bash
<venv-python> -m agent_mem_bridge connect claude-code --yes
<venv-python> -m agent_mem_bridge connect cursor --yes
<venv-python> -m agent_mem_bridge connect codex --yes
<venv-python> -m agent_mem_bridge connect cline --config-path ~/.cline/data/settings/cline_mcp_settings.json --yes
<venv-python> -m agent_mem_bridge connect vscode --yes
<venv-python> -m agent_mem_bridge connect cursor --check
```

`connect` writes `.mcp.json` (Claude Code project scope, or VS Code Copilot project format), `.cursor/mcp.json`, `.codex/config.toml`, `.vscode/mcp.json`, or Cline settings (`cline_mcp_settings.json`). Point a client at a remote HTTP authority with `connect <client> --url <url> --token-file <path> --scope user`. Project-scope token writes require `--allow-project-token`, and that config file must stay gitignored and must not be committed.

Install per-client trigger reminders and inspect the honest 6×6 client support matrix (`native_hook`, `deferred_hook`, `trust_gated_hook`, `instruction_rule`):

```bash
<venv-python> -m agent_mem_bridge triggers matrix
<venv-python> -m agent_mem_bridge triggers install claude-code --yes
<venv-python> -m agent_mem_bridge triggers install cursor --yes
<venv-python> -m agent_mem_bridge triggers test claude-code
```

`triggers install` writes `.claude/settings.json`, `.cursor/hooks.json`, `.codex/hooks.json`, `AGENTS.md`, `.github/hooks/amb-triggers.json`, `.github/copilot-instructions.md`, `.clinerules/amb-triggers.md`, `.cline/rules/amb-triggers.md`, and `.opencode/plugins/amb-triggers.js`. New untracked project files from `connect` or `triggers install` mark the Git worktree dirty. `explore` and `inspect` report `dirty_worktree` until those files are committed or gitignored.

If an existing bridge lives at `~/.codex/mem-bridge`, v0.36+ does not open it automatically. Set `AGENT_MEMORY_BRIDGE_HOME` to that directory, or copy it to `~/.local/share/agent-memory-bridge`. The [configuration guide](docs/CONFIGURATION.md) has the cutover.

The companion skills are optional help for discovery and everyday use. They do not replace the startup rule above; see [trigger moments and hook recipes](https://github.com/zzhang82/Agent-Memory-Skills/blob/main/skills/amb-connect/references/lifecycle_and_hooks.md) for additional background. Install them from [Agent-Memory-Skills](https://github.com/zzhang82/Agent-Memory-Skills):

```bash
npx skills add zzhang82/Agent-Memory-Skills --skill amb
npx skills add zzhang82/Agent-Memory-Skills --skill amb-connect
```

- [`amb`](https://github.com/zzhang82/Agent-Memory-Skills/blob/main/skills/amb/SKILL.md) ([raw](https://raw.githubusercontent.com/zzhang82/Agent-Memory-Skills/main/skills/amb/SKILL.md))
- [`amb-connect`](https://github.com/zzhang82/Agent-Memory-Skills/blob/main/skills/amb-connect/SKILL.md) ([raw](https://raw.githubusercontent.com/zzhang82/Agent-Memory-Skills/main/skills/amb-connect/SKILL.md))

For a source checkout, install with `<venv-python> -m pip install -e .` instead of the pinned package.

Human-first Explore answers “What does AMB currently know?” Inspect answers “Why did this information surface?” Both are local and read-only. They are not the success check.

```bash
<venv-python> -m agent_mem_bridge explore --namespace project:my-app
<venv-python> -m agent_mem_bridge inspect \
  --namespace project:my-app \
  --query "What is required before we merge a pull request?"
```

Code tells AMB what the repository contains. A confirmed decision tells it why. Derived repository facts come from a clean Git commit. If HEAD moves or the worktree is dirty, refresh on purpose:

```bash
<venv-python> -m agent_mem_bridge bootstrap-repo . --namespace project:my-app
```

Refreshing repository facts leaves stored decisions unchanged. Explore is CLI-only. It is not an extra MCP tool.

`doctor` and `verify` check server prerequisites. They do not prove that a client loaded its MCP config. `first-run` is optional guided help, not the first-win path.

</details>

## How a decision stays traceable

The useful part is not remembering more. It is knowing where a decision came from, whether it is still current, and how it changed.

| Memory concern | AMB approach |
|---|---|
| Current repository truth | Derived from a clean repository state and refreshed explicitly |
| Human decisions and constraints | Stored explicitly as governed durable memory |
| Changed knowledge | Revised or superseded instead of silently overwritten |
| Why context surfaced | Inspectable through local derived views and evidence paths |
| Cross-session reuse | Shared through the same configured local AMB home |
| Privacy | Local-first; no hosted memory service is required |

Code tells the next session what exists. AMB retains the confirmed reasons the code does not explain.

## What AMB is, and is not

AMB is a governed local project-memory layer for coding agents. Durable knowledge, derived repository facts, provenance, and corrections stay distinguishable.

It is not a transcript archive, a promise that an agent will remember everything, or a system that silently converts every conversation into durable truth. There is no automatic learning.

### Memory hygiene: Structure over prose

Do not treat memory as a prompt trash can for linter errors, directory conventions, or syntax dos and don'ts. If an agent makes the same mechanical mistake twice, harden the repository environment with linter rules, type guards, or pre-commit checks. Reserve AMB durable memory for the *reasons* that code cannot convey: architectural decisions, domain invariants, and third-party library gotchas. See the [Memory Hygiene Guide](docs/MEMORY-HYGIENE.md) for the 3-question ingestion filter.

## Want the details?

| Read | For |
|---|---|
| [Glossary](docs/GLOSSARY.md) | Plain-words feature names mapped to exact code, JSON, and MCP wire terms |
| [First-win demo](examples/demo/README.md) | The local two-process recording, and the older coordination demo |
| [Architecture](docs/ARCHITECTURE.md) | System shape and data flow |
| [Authority model](docs/AUTHORITY-CONTRACT.md) | Durable authority, derived views, correction, and audit rules |
| [Knowledge Explorer](docs/KNOWLEDGE-EXPLORER.md) | Human-first read-only project view |
| [Memory Hygiene](docs/MEMORY-HYGIENE.md) | Anti-pollution rules and the structure-over-prose boundary |
| [Production Status](docs/PRODUCTION-STATUS.md) | Current implementation facts, evidence, and known limits |
| [Integrations](docs/INTEGRATIONS.md) | Generic stdio MCP installer contract |
| [Install for Agents](INSTALL_FOR_AGENTS.md) | Full install-to-first-success workflow |
| [Configuration](docs/CONFIGURATION.md) | Complete configuration reference |
| [Examples](examples/README.md) | Sanitized demos and artifacts |

## Technical model

Internally, AMB keeps code facts read from Git (`derived_repository`) separate from human-confirmed decisions (`governed_durable_memory`) so one cannot silently become the other. See the [Plain-Words to Code Glossary](docs/GLOSSARY.md) for the exact code and wire terms. For maintainers and reviewers, the current authority flow is:

```mermaid
flowchart LR
    A[Decisions & Rules / WHY] --> C[Current-Version Recall]
    B[Code Facts / WHAT] --> C
    C --> E[Task Memory]
    H[Tracked Work Runs] --> I[Verification Receipt]
    I --> J[Verified Outcome]
```

SQLite/WAL rows are durable authority. Repository snapshots, FTS rows, embedding sidecars, reports, and Explorer views are derived.

## Optional HTTP gateway & deployment

AMB runs as a local-first stdio process by default, with an optional official **Streamable HTTP transport** and **Optional HTTP gateway**:

- **Local stdio**: no authentication or gateway configuration; it runs as before for individual agents.
- **Optional HTTP gateway**: per-client Bearer tokens, 4 roles (`admin`, `writer`, `reader`, `orchestrator`), namespace limits (`project:*`, `domain:*`), and structured JSONL audit lines.
- **Audit kept out of SQLite**: audit lines go to stdout, stderr or a file, not the database.

For remote server, NAS, or container setup, see [Remote Deployment](docs/REMOTE-DEPLOYMENT.md).

## Trust and privacy

AMB is local-first. It does not require a hosted memory service. It separates durable memory from coordination Signals and mutable Dynamic State, keeps provenance visible, and rejects raw transcripts, hidden reasoning, and inline artifact bodies from the durable episode path.

Read the [Trust Boundary](docs/TRUST-BOUNDARY.md), [Authority Contract](docs/AUTHORITY-CONTRACT.md), and [Closed-Loop Episode Authority](docs/CLOSED-LOOP-EPISODE.md) for the exact boundaries.

## MCP Tools

AMB exposes **13 public MCP tools**:

- `store`, `recall`, `browse`, and `stats`
- `forget`, `feedback`, `promote`, `annotate`, `revise`, and `export`
- `claim_signal`, `extend_signal_lease`, and `ack_signal`

The run ledger tools (`begin_run`, `record_run_event`, `get_run`, `complete_run`) are off by default, so they don't take up every session's context. Set `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1` to turn them on; stored runs are kept either way.

The public tool surface stays small. Setup, Project Init, Explore, Inspect, context assembly, and review reports remain CLI or internal derived workflows rather than becoming more MCP tools.

The local protocol cache contract is `300000/public` for discovery and `0/private` for the tool list; see [MCP Compatibility](docs/MCP-2026-COMPATIBILITY.md) for details.

## Current maturity

Current package/source version is `0.43.0`. Schema remains v12. The public MCP surface is 13 tools by default, 17 with the opt-in run ledger. There is no automatic learning. `project init` is the preferred first-project path. Default Explore is a Human-first view over existing repository-derived context and governed project knowledge. Current evidence and non-claims live in [Production Status](docs/PRODUCTION-STATUS.md); published artifacts live in [GitHub Releases](https://github.com/zzhang82/Agent-Memory-Bridge/releases).

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) for development and public-surface expectations, and [SECURITY.md](SECURITY.md) for vulnerability reporting.

Licensed under [MIT](LICENSE).

<!-- mcp-name: io.github.zzhang82/agent-memory-bridge -->

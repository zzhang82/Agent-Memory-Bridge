<p align="center">
  <img src="https://raw.githubusercontent.com/zzhang82/Agent-Memory-Bridge/main/assets/amb-hero.png" alt="Your coding agent keeps following rules you already changed. AMB makes it stop. Next to the headline, the .amb/decisions.md file lists current decisions with their reasons, and a new Claude Code session recalls only the current auth decision." width="100%" />
</p>

<h1 align="center">Agent Memory Bridge</h1>

<p align="center"><strong>Your coding agent keeps following rules you already changed. AMB makes it stop.</strong></p>

<p align="center">
  A local decision log for coding agents. Every decision keeps its reason.<br />
  Change your mind once, and Claude Code, Cursor and Codex all get the new answer.
</p>

<p align="center"><a href="README.zh-CN.md">简体中文</a> · <a href="https://frankzhang.ca/amb">Website</a> · <a href="https://frankzhang.ca/amb/kitchen/">90-second game</a> · <a href="docs/COMPARISON.md">Comparison</a></p>

<p align="center">
  <a href="https://pypi.org/project/agent-memory-bridge/"><img src="https://img.shields.io/pypi/v/agent-memory-bridge?label=PyPI&labelColor=0e0f11&color=7b8cff" alt="PyPI" /></a>
  <a href="https://github.com/zzhang82/Agent-Memory-Bridge/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/zzhang82/Agent-Memory-Bridge/ci.yml?branch=main&label=CI&labelColor=0e0f11" alt="CI" /></a>
  <a href="https://github.com/zzhang82/Agent-Memory-Bridge/releases"><img src="https://img.shields.io/github/v/release/zzhang82/Agent-Memory-Bridge?label=release&labelColor=0e0f11&color=7b8cff" alt="GitHub Release" /></a>
  <a href="https://modelcontextprotocol.io"><img src="https://img.shields.io/badge/MCP-server-7b8cff?labelColor=0e0f11" alt="MCP server" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.11%2B-7b8cff?labelColor=0e0f11" alt="Python 3.11+" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-7b8cff?labelColor=0e0f11" alt="MIT License" /></a>
</p>

## Install in Claude Code

Run two commands. You need no account.

```text
/plugin marketplace add zzhang82/Agent-Memory-Bridge
/plugin install amb@agent-memory-bridge
```

For Cursor, Codex and other clients, see the [Quickstart](#quickstart).

## Find the rules that already went stale

`scan` reads `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, Cursor rules and Copilot rules. It checks them against the repository and lists what no longer matches. It only reads files, and it needs no setup and no network. Once you use AMB, it also lists lines that still state a decision you replaced, and the agent hears about them when a session starts.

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

On 12 open-source AI projects, `scan` found 16 outdated rules in 4 of them. Each one was checked by hand. See [Scan your agent rules](docs/SCAN.md).

## What AMB does

- **It records what you decided, and why.** Say it once in chat: *"Use pnpm, not npm, because lockfile drift broke CI."* The agent saves the decision with your words as the source and tells you in one line. It does not ask you to confirm.
- **It drops the old rule when you change your mind.** The new decision supersedes the old one. The old one stays in the history, but recall no longer returns it as current. The agent asks you once, and only when a new decision contradicts a saved one.
- **It gives every tool the same log.** Claude Code, Cursor, Codex, Cline, VS Code and OpenCode read one local SQLite store. With the default setup, nothing leaves your machine.
- **It checks your pull requests.** The GitHub Action comments when a pull request touches a file that a decision forbids, and it quotes the reason.
- **It starts from what you already wrote.** `decisions import` turns the rules in `CLAUDE.md`, `AGENTS.md` and your ADRs into decisions.

## Measured, with the misses published

| Result | Compared with | What it measures |
|---|---|---|
| **0%** replaced decisions in the top 3 | 79% when every version is stored | 48 questions about 24 decisions that each changed once |
| **71%** top-10 hit on [LoCoMo](https://github.com/snap-research/locomo) | 60% for plain BM25 | 1,536 questions over 10 long conversations |
| **16** outdated rules | in 4 of 12 projects | `scan` on open-source AI projects, each finding checked by hand |

On the first set, AMB also returns the current decision in its top 3 for 83% of questions. Both benchmarks run with no LLM and no embeddings, and one command reruns each. See [Benchmarks](docs/BENCHMARKS.md) for the full tables, the method and what they do not measure.

## Why not just CLAUDE.md?

Keep `CLAUDE.md` for how to build and test. Decisions are different, because they change.

| | `CLAUDE.md` and `AGENTS.md` | AMB |
|---|---|---|
| A decision changes | The old line stays until someone finds it and deletes it. | The new decision replaces the old one. The old one stays in the history and is no longer returned as current. |
| Why it was decided | Rarely written down. | Every decision keeps your words, the reason and the source. |
| Who reads it | It depends on the tool. Claude Code reads `AGENTS.md` only when there is no `CLAUDE.md`. | Claude Code, Cursor, Codex, Cline, VS Code and OpenCode read one local store. |
| Pull requests | Nobody checks them against it. | The GitHub Action comments when a pull request breaks a decision, and quotes the reason. |

AMB keeps decisions the way an [architecture decision record](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions) does. To run AMB next to Mem0 or another memory layer, see [Use AMB next to Mem0](docs/WITH-OTHER-MEMORY.md).

## See it in 60 seconds

This example runs three separate processes on one throwaway store. It does not touch your real memory.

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

The cold session gets one answer: the current rule, its reason and a pointer to the rule that it replaced.

<p align="center">
  <a href="https://frankzhang.ca/amb/kitchen/"><img src="https://raw.githubusercontent.com/zzhang82/Agent-Memory-Bridge/main/assets/amb-kitchen.png" alt="AMB Kitchen, a 90-second browser game: recall a saved decision in 0.6 seconds instead of rebuilding it in 7, and catch the one that was replaced." width="880" /></a>
</p>

## Quickstart

You need [uv](https://docs.astral.sh/uv/). For other ways to install, see [Going further](#going-further). Every client below shares one local store in `~/.local/share/agent-memory-bridge`, so a decision that you make in Claude Code is also there in Cursor and Codex.

### 1. Add the server to your agent

For Claude Code, install the plugin. It adds the server, hooks that remind the agent when to check, and the `amb` skill.

```text
/plugin marketplace add zzhang82/Agent-Memory-Bridge
/plugin install amb@agent-memory-bridge
```

To add the server without the hooks, run `claude mcp add amb -- uvx agent-memory-bridge serve`.

For Cursor (`.cursor/mcp.json`) and most other MCP clients, add this entry:

```json
{
	"mcpServers": {
		"agent-memory-bridge": { "command": "uvx", "args": ["agent-memory-bridge", "serve"] }
	}
}
```

For Codex (`~/.codex/config.toml`), add this entry:

```toml
[mcp_servers.agent-memory-bridge]
command = "uvx"
args = ["agent-memory-bridge", "serve"]
```

For more clients, remote setups and the exact command shape, see [Integrations](docs/INTEGRATIONS.md).

### 2. Tell the agent when to use it

If you installed the Claude Code plugin, skip this step. The plugin hooks and skill do it.

An MCP server on its own only adds tools. Paste these rules into `CLAUDE.md`, `AGENTS.md` or your Cursor rules so that the agent checks:

```markdown
## Project decisions (Agent Memory Bridge)
- Before starting a task, call `recall` with namespace `project:<this repo's folder name>` (lowercase, with hyphens; in a Git worktree, the main checkout's folder) and the task as the query. Follow current decisions. Each one includes its reason.
- When I state a decision ("from now on X, because Y"), `recall` the topic first. If nothing conflicts, `store` it right away as `record_type: decision`, `claim: ...`, `reason: ...` with my words as the source. Don't ask. If it is about specific files, add `applies_to: <path globs>` or `forbids: <path globs>`.
- If it replaces or contradicts a current decision, ask me once, then call `revise` on the old record instead of storing a second one.
- After a `store` or `revise`, tell me in one line what you saved or replaced.
- Store a gotcha only after you reproduced and fixed it. Never store your own guesses.
```

To put the reminder in hooks instead of a rules file, run `triggers install <client>`. See [Going further](#going-further).

For the full procedure, also give the agent the `amb` skill. It works in Claude Code, Codex, Cursor and other agents that load skills:

```bash
npx skills add zzhang82/Agent-Memory-Bridge --skill amb
```

### 3. Try it

In one session, say: *"Use pnpm, not npm, because lockfile drift broke CI. Remember that."*

Open a new session and ask the agent to add a dependency. It recalls the rule and uses pnpm. Later, change your mind: *"We're moving to bun. Revise the package manager decision."* A new session then gets only the bun rule.

### 4. See or undo what was saved

Run these in the project folder:

```bash
uvx agent-memory-bridge memory list                   # what is saved for this project
uvx agent-memory-bridge memory show <id>              # one record, with its reason
uvx agent-memory-bridge memory forget <id> --dry-run  # what undoing it would change
uvx agent-memory-bridge memory forget <id>            # undo it
```

There is no `memory store` command on purpose. A decision needs your words as its source, so your agent saves it when you say it. `uvx agent-memory-bridge first-run` shows where the store is and what a sample question gets back from it. It stores no memory.

### 5. Bring in the rules that you already wrote

From your project root, run `uvx agent-memory-bridge decisions import`. It lists the rules that it finds in `CLAUDE.md`, `AGENTS.md` and ADRs (`docs/adr` and `docs/decisions`), each with its file and line. Nothing is saved until you pick. `--only 1,3,5-7` saves those rules, and `--yes` saves all of them. A second run skips what is already saved.

## Check pull requests against your decisions

Give a decision the paths that it covers, as `applies_to:` or `forbids:` globs. For example, the pnpm decision can say `forbids: package-lock.json | yarn.lock`. Export the current decisions into the repository and commit the file:

```bash
uvx agent-memory-bridge decisions export   # writes .amb/decisions.md
```

Then add the GitHub Action. On each pull request, it leaves one comment when the pull request adds or edits a file that a decision forbids. It also reminds reviewers of the decisions that cover the changed files, each with its reason. When nothing applies, it stays silent.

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
      - uses: zzhang82/Agent-Memory-Bridge@v0.44.1
```

Before you push, run `agent-memory-bridge decisions check --base origin/main` to print the same report. For matching rules and options, see [Decision check](docs/DECISION-CHECK.md).

## How it compares

`CLAUDE.md` is still the right place for how to build and test. AMB is for the decisions that change. The table summarizes each project's own docs as of December 2026. Sources and details are in the [comparison](docs/COMPARISON.md).

| | `CLAUDE.md` and rules files | Claude Code auto memory | mem0 and OpenMemory | claude-mem | Trail-Code | **AMB** |
|---|---|---|---|---|---|---|
| Who decides what is kept | You, by editing a file | Claude | An LLM extracts facts | Every session is captured | You ask, and the agent writes it up | **You say it. The agent stores it and asks only on a conflict.** |
| When a decision changes | You edit by hand. If two rules conflict, the agent may pick either. | Claude is asked to merge or drop stale notes | New facts are added and old ones stay | Not documented | `--replaces` retires the old learning. Its file stays. | **`revise` replaces it. The old rule is no longer recalled, and the history is kept.** |
| Reason kept with the rule | If you write it | Sometimes | No | In summaries | Yes: decided, ruled out, watch out | **Always: claim, reason and source** |
| Shared across Claude Code, Cursor and Codex | Partly: Claude Code reads `AGENTS.md` only when there is no `CLAUDE.md` | Claude Code only | Yes, over MCP | Claude Code first | Yes, as files in the repository | **Yes, one local store over MCP** |
| Where it lives | Your repository | `~/.claude` | Hosted, or self-hosted with Docker | Local SQLite | Files in your repository, shared through Git | **Local SQLite, no account** |

Trail-Code is the closest to AMB, and it does more: it also maps your code. Choose it when your team wants learnings reviewed and shared as files in one repository. Choose AMB when you want one store for all your projects and tools, and an agent that saves a stated decision without being told to.

AMB keeps only what you said and pitfalls that were reproduced, each with its source. The agent does not store its own guesses. Recall stays short, and nothing has to be cleaned up later.

## Other features

- **Agent handoffs with timeouts.** One worker claims a short-lived handoff item, so parallel agents do not work on the same task.
- **Tracked work runs.** With `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1`, AMB records multi-step run progress, verified outcomes and receipts that show which memories surfaced.
- **Client setup.** `connect` configures Claude Code, Cursor, Codex, Cline and VS Code and checks the connection. `triggers install` adds reminders for each client.
- **Read-only views.** `explore` shows what AMB knows about a project. `inspect` shows why a record surfaced for a query.

The [glossary](docs/GLOSSARY.md) maps these names to the code and MCP terms, such as `namespace`, `supersedes`, `signal` and `lease_seconds`.

## Going further

<details>
<summary>Install without uv, bind a project, and store a decision by hand</summary>

AMB requires **Python 3.11+** and Git.

Current package/source version: `0.44.1`.

Without uv, install into a virtual environment and point your client at it:

```bash
python3 -m venv .amb-venv
.amb-venv/bin/python -m pip install agent-memory-bridge==0.44.1
.amb-venv/bin/python -m agent_mem_bridge project init . --yes
.amb-venv/bin/python -m agent_mem_bridge doctor
```

In the commands below, `<venv-python>` means `.amb-venv/bin/python` on Linux and macOS. For a source checkout, install with `<venv-python> -m pip install -e .` instead of the pinned package.

`project init` detects the Git repository and proposes a namespace, such as `project:my-app`. Add `--yes` for runs without prompts, or `--dry-run` to preview without writing. It does not learn decisions from the files. After that, `project resolve .` returns the namespace.

Run `<venv-python> -m agent_mem_bridge` with one persistent `AGENT_MEMORY_BRIDGE_HOME`. Configure a client with `connect <client> --yes` and `triggers install <client> --yes`, or write the command by hand from [Integrations](docs/INTEGRATIONS.md). The connection works when the client lists `store` and `recall`.

To store one decision by hand, call `store` with these fields:

```text
record_type: decision
claim: Merge pull requests only after CI is green on the target branch.
reason: Broken main blocked two releases this month.
```

The original two-process recording is in [examples/demo/first-win-demo.cast](examples/demo/first-win-demo.cast). Regenerate it with `python ./scripts/build_first_win_cast.py`.

</details>

<details>
<summary>Connect clients, install triggers, and use an existing home</summary>

Connect a client and check the connection:

```bash
<venv-python> -m agent_mem_bridge connect claude-code --yes
<venv-python> -m agent_mem_bridge connect cursor --yes
<venv-python> -m agent_mem_bridge connect codex --yes
<venv-python> -m agent_mem_bridge connect cline --config-path ~/.cline/data/settings/cline_mcp_settings.json --yes
<venv-python> -m agent_mem_bridge connect vscode --yes
<venv-python> -m agent_mem_bridge connect cursor --check
```

`connect` writes `.mcp.json` for Claude Code or VS Code Copilot, `.cursor/mcp.json`, `.codex/config.toml`, `.vscode/mcp.json`, or the Cline settings file. To point a client at a remote HTTP server, run `connect <client> --url <url> --token-file <path> --scope user`. A token written at project scope needs `--allow-project-token`. Keep that config file in `.gitignore`, and never commit it.

Install trigger reminders and see which client supports which kind of hook:

```bash
<venv-python> -m agent_mem_bridge triggers matrix
<venv-python> -m agent_mem_bridge triggers install claude-code --yes
<venv-python> -m agent_mem_bridge triggers install cursor --yes
<venv-python> -m agent_mem_bridge triggers test claude-code
```

`triggers install` writes hook and rule files for each client, such as `.claude/settings.json`, `.cursor/hooks.json` and `AGENTS.md`. New files from `connect` or `triggers install` make the Git worktree dirty. `explore` and `inspect` report `dirty_worktree` until you commit those files or add them to `.gitignore`.

If you have an existing bridge at `~/.codex/mem-bridge`, v0.36 and later do not open it automatically. Set `AGENT_MEMORY_BRIDGE_HOME` to that folder, or copy it to `~/.local/share/agent-memory-bridge`. The [configuration guide](docs/CONFIGURATION.md) has the steps.

Two skills ship in [plugins/amb/skills](plugins/amb/skills) and follow the same version as the package. `amb` is the everyday procedure. `amb-connect` covers installing, connecting and repairing. The Claude Code plugin includes both. For other agents:

```bash
npx skills add zzhang82/Agent-Memory-Bridge --skill amb
npx skills add zzhang82/Agent-Memory-Bridge --skill amb-connect
```

To see what AMB knows, and why a record surfaced, run the read-only views:

```bash
<venv-python> -m agent_mem_bridge explore --namespace project:my-app
<venv-python> -m agent_mem_bridge inspect \
  --namespace project:my-app \
  --query "What is required before we merge a pull request?"
```

Facts about the repository come from a clean Git commit. If HEAD moves or the worktree is dirty, refresh them. Stored decisions do not change.

```bash
<venv-python> -m agent_mem_bridge bootstrap-repo . --namespace project:my-app
```

`doctor` and `verify` check server prerequisites. They do not prove that a client loaded its MCP config.

</details>

## Remote server

AMB runs as a local stdio process by default. You can also run it over Streamable HTTP with an optional gateway. The gateway gives each client a Bearer token and one of four roles: `admin`, `writer`, `reader` or `orchestrator`. Each token is limited to namespaces such as `project:*`. Audit lines go to stdout, stderr or a file as JSONL, never to the database. For a server, NAS or container, see [Remote Deployment](docs/REMOTE-DEPLOYMENT.md).

## Trust and privacy

AMB does not need a hosted memory service. It keeps decisions apart from handoff signals and from facts read from the repository, and it records where each decision came from. It rejects raw transcripts, hidden reasoning and inline file contents. For the exact rules, read the [Trust Boundary](docs/TRUST-BOUNDARY.md) and the [Authority Contract](docs/AUTHORITY-CONTRACT.md).

Do not use AMB to store linter rules or syntax conventions. If an agent makes the same mechanical mistake twice, add a linter rule, a type check or a pre-commit hook instead. Keep AMB for the reasons that code cannot show. See [Memory Hygiene](docs/MEMORY-HYGIENE.md).

## MCP Tools

AMB exposes **13 public MCP tools**:

- `store`, `recall`, `browse`, and `stats`
- `forget`, `feedback`, `promote`, `annotate`, `revise`, and `export`
- `claim_signal`, `extend_signal_lease`, and `ack_signal`

The run ledger tools (`begin_run`, `record_run_event`, `get_run` and `complete_run`) are off by default, so they do not take up context in every session. Set `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1` to turn them on, for 17 tools in all. Stored runs are kept either way. Setup, `explore`, `inspect` and reports stay in the CLI.

The protocol cache contract is `300000/public` for discovery and `0/private` for the tool list. See [MCP Compatibility](docs/MCP-2026-COMPATIBILITY.md).

## Current status

Version `0.44.1`, database schema v12. AMB has no automatic learning: it stores only what you or your agent tell it to store. For current evidence and known limits, see [Production Status](docs/PRODUCTION-STATUS.md). Published builds are on [GitHub Releases](https://github.com/zzhang82/Agent-Memory-Bridge/releases).

| Read | For |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | How the parts fit and how data flows |
| [Glossary](docs/GLOSSARY.md) | Feature names mapped to code and MCP terms |
| [Configuration](docs/CONFIGURATION.md) | Every setting |
| [Install for Agents](INSTALL_FOR_AGENTS.md) | The full install steps, for an agent to follow |
| [Knowledge Explorer](docs/KNOWLEDGE-EXPLORER.md) | The read-only project view |
| [Examples](examples/README.md) | Demos and sample output |

## Contributing

Read [CONTRIBUTING.md](CONTRIBUTING.md) before you open a pull request. Report security issues as described in [SECURITY.md](SECURITY.md).

Licensed under [MIT](LICENSE).

<!-- mcp-name: io.github.zzhang82/agent-memory-bridge -->

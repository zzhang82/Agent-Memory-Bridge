<p align="center">
  <img src="https://raw.githubusercontent.com/zzhang82/Agent-Memory-Bridge/main/assets/amb-hero.png" alt="You make the decisions. Your agents keep the record. Next to the headline, one decision reads like an ADR: Use pnpm, not npm, with its status, its reason, and the npm decision that it replaced." width="100%" />
</p>

<h1 align="center">Agent Memory Bridge</h1>

<p align="center"><strong>You make the decisions. Your agents keep the record.</strong></p>

<p align="center">
  AMB is an architecture decision record (ADR) log that coding agents write, check and keep current.<br />
  Say a decision once, and Claude Code, Cursor and Codex all read the same record. Saving needs no confirmation; if a new decision conflicts with a saved one, the agent asks you.
</p>

<p align="center"><a href="https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/README.zh-CN.md">简体中文</a> · <a href="https://frankzhang.ca/amb">Website</a> · <a href="https://frankzhang.ca/amb/kitchen/">90-second game</a> · <a href="https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/COMPARISON.md">Comparison</a></p>

<p align="center">
  <a href="https://pypi.org/project/agent-memory-bridge/"><img src="https://img.shields.io/pypi/v/agent-memory-bridge?label=PyPI&labelColor=0e0f11&color=7b8cff" alt="PyPI" /></a>
  <a href="https://github.com/zzhang82/Agent-Memory-Bridge/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/zzhang82/Agent-Memory-Bridge/ci.yml?branch=main&label=CI&labelColor=0e0f11" alt="CI" /></a>
  <a href="https://github.com/zzhang82/Agent-Memory-Bridge/releases"><img src="https://img.shields.io/github/v/release/zzhang82/Agent-Memory-Bridge?label=release&labelColor=0e0f11&color=7b8cff" alt="GitHub Release" /></a>
  <a href="https://modelcontextprotocol.io"><img src="https://img.shields.io/badge/MCP-server-7b8cff?labelColor=0e0f11" alt="MCP server" /></a>
  <a href="https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/pyproject.toml"><img src="https://img.shields.io/badge/python-3.11%2B-7b8cff?labelColor=0e0f11" alt="Python 3.11+" /></a>
  <a href="https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/LICENSE"><img src="https://img.shields.io/badge/license-MIT-7b8cff?labelColor=0e0f11" alt="MIT License" /></a>
</p>

An [architecture decision record](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions) (ADR) says what was decided, why, and what it replaced. The hard part is keeping it up to date. With AMB, your agent writes the record when you state a decision, reads it before it works, and retires the old version when you change your mind.

## Install

You need [uv](https://docs.astral.sh/uv/) and no account. In Claude Code, run:

```text
/plugin marketplace add zzhang82/Agent-Memory-Bridge
/plugin install amb@agent-memory-bridge
```

In Cursor, run these in your project folder, then reload the client. For Codex or VS Code, use `codex` or `vscode` instead of `cursor`. In Codex, approve the new hooks with `/hooks` before you start.

```bash
uvx agent-memory-bridge connect cursor --yes            # adds the server
uvx agent-memory-bridge triggers install cursor --yes   # adds the reminders
```

Then talk to your agent as usual:

1. Say *"From now on, use pnpm, not npm, because lockfile drift broke CI."* The agent saves the decision and tells you in one line.
2. Open a new session, in any connected tool, and ask for a new dependency. The agent uses pnpm.
3. Say *"We've decided to move to bun."* The agent asks once whether bun replaces pnpm. After that, every session gets bun.

Words like "from now on", "always use" or "we've decided" trigger a reminder to save (in Cursor and VS Code, on a later tool call). For other wording, the agent goes by the rules that it gets when a session starts.

For Cline, OpenCode and other MCP clients, see [Integrations](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/INTEGRATIONS.md). AMB tells projects apart by folder name. If two repositories share a name, run a command like `uvx agent-memory-bridge project init --namespace project:api-b` in one of them, before the two commands above. That repository needs at least one commit and a clean worktree.

## What runs without you

| When | What happens | What waits for you |
|---|---|---|
| You state a decision | The agent saves it with your reason and tells you in one line. | Nothing, unless it contradicts a saved decision. Then the agent asks once and replaces the old one. |
| A task starts | The agent is reminded to look up the decisions that apply. | Nothing. |
| An agent changes a file that a saved postmortem covers | A reminder names the postmortem, its cause and what prevents it (before the edit in Claude Code and VS Code, after it in Cursor and OpenCode). | Nothing. |
| `CLAUDE.md` still states a decision that you replaced | The agent is told the file and line, and follows the new decision. | The agent offers to change the line. AMB does not change it on its own. |
| Once a day, while a client is open | AMB checks the whole record for copies, decisions that may disagree, weak entries and late work, and writes a report. | When a task touches two decisions that disagree, the agent asks you which one holds. |
| A pull request opens | The [GitHub Action](#check-pull-requests), once you add it, comments when a file breaks a decision and quotes the reason. | The merge. |

By default, the daily check changes nothing. To let it archive exact copies and escalate late work, set this in `~/.config/agent-memory-bridge/config.toml`:

```toml
[upkeep]
nightly = "apply"   # "report" is the default, "off" stops it
```

Archived copies are not deleted, and `uvx agent-memory-bridge consolidate --undo <run-id>` brings them back. See [Memory upkeep](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/MEMORY-UPKEEP.md).

**Where it stops.** Agents are told to save what you stated and problems that they reproduced and fixed, never their own guesses. AMB never picks a winner between two decisions. The reminders say when to save and when to look, but the agent does the work, so a model can still miss one: `memory list` shows what was saved. Claude Code and OpenCode have a hook for every reminder in the table. Cursor and VS Code deliver some later. Codex has hooks for some and Cline for none; there, the agent goes by written rules. See [Integrations](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/INTEGRATIONS.md).

## A decision, the way AMB keeps it

This demo makes a decision, changes it, and asks about it from a third, separate process. It uses a throwaway store. From a clone of this repository, run:

```bash
uv run --no-project --with agent-memory-bridge python examples/quickstart/changed_decision.py
```

The third process gets only the current rule. The demo ends with the record itself:

```text
# API errors return RFC 9457 problem+json.

- Status: current
- Record: `20261227014909898142-317b5cd4` in project:checkout-app
- Trust: 75 (trusted): stated by the user or reviewed +20, gives a reason +5

## Why

Mobile v1 is retired and every client now parses problem+json.

## How it got here

1. 2026-12-27, sam: API errors use our custom {code, message} JSON shape. Why: Mobile app v1 can only parse that shape.
2. 2026-12-27, sam: API errors return RFC 9457 problem+json. Why: Mobile v1 is retired and every client now parses problem+json. Changed because: Mobile v1 was retired.
```

Nobody wrote that page. AMB builds it from the decision and its history. To read your records or preview a deletion, run these in the project folder:

```bash
uvx agent-memory-bridge memory list                   # what is saved for this project
uvx agent-memory-bridge memory trail <id>             # one record as an ADR, with every version
uvx agent-memory-bridge memory trail                  # the latest 30 changes, oldest first
uvx agent-memory-bridge memory forget <id> --dry-run  # what deleting it would change
uvx agent-memory-bridge consolidate                   # copies, disagreements and trust
```

<p align="center">
  <a href="https://frankzhang.ca/amb/kitchen/"><img src="https://raw.githubusercontent.com/zzhang82/Agent-Memory-Bridge/main/assets/amb-kitchen.png" alt="AMB Kitchen, a 90-second browser game: recall a saved decision in 0.6 seconds instead of rebuilding it in 7, and catch the one that was replaced." width="880" /></a>
</p>

## Start from the rules you already have

`scan` finds rules that went stale. It checks `CLAUDE.md`, `AGENTS.md`, Cursor rules and similar files against the repository. It only reads files, and it works before you set up AMB.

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

`decisions import` lists the rules in `CLAUDE.md`, `AGENTS.md` and your ADRs (`docs/adr` and `docs/decisions`), each with its file and line. It saves only the ones that you pick:

```bash
uvx agent-memory-bridge decisions import               # preview
uvx agent-memory-bridge decisions import --only 1,3,5-7
```

Keep `CLAUDE.md` for how to build and test. Move the decisions that change to AMB. See [Scan your agent rules](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/SCAN.md).

## Check pull requests

A decision can name the files that it covers (`applies_to`) or rules out (`forbids`). The pnpm decision can say `forbids: package-lock.json | yarn.lock`. Export the current decisions and commit the file:

```bash
uvx agent-memory-bridge decisions export   # writes .amb/decisions.md
```

Then add the Action. It leaves one comment when a pull request adds or edits a forbidden file, reminds reviewers of the decisions that cover the changed files, and stays silent when nothing applies.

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
      - uses: zzhang82/Agent-Memory-Bridge@v0.45.2
```

For local checks and options, see [Decision check](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/DECISION-CHECK.md).

## More than decisions

Agents write these with the tools they already have. Each one keeps its history, like a decision.

- **[Postmortems](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/POSTMORTEMS.md):** what failed, why, and which test or gate stops it. Claude Code and VS Code show it before an agent changes the same files, Cursor and OpenCode after. Codex and Cline do not show it. You can import a folder of Markdown files.
- **[Open items](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/OPEN-ITEMS.md):** work that you hand to an agent, with an owner and a date. An item closes only with evidence, and only when someone other than its owner has checked it.
- **[Skill register](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/SKILL-REGISTER.md):** which version of a skill is current, and which agents still have an old one.

Parallel agents can also claim short-lived handoffs, so that two of them do not take the same task.

## How it compares

The table summarizes each project's own docs as of November and December 2026. Sources, and more projects, are in the [comparison](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/COMPARISON.md).

| | Rules files (`CLAUDE.md`) | Claude Code auto memory | mem0 and OpenMemory | Trail-Code | **AMB** |
|---|---|---|---|---|---|
| Who decides what is kept | You, by editing a file | Claude | An LLM extracts facts | You ask, and the agent writes it up | **You state it. The agent saves it.** |
| When a decision changes | You find the old line and edit it | Claude is asked to merge or drop stale notes | New facts are added and old ones stay | `--replaces` retires the old learning. Its file stays. | **The new one replaces it. The old one leaves recall and stays in the history.** |
| Reason kept with the rule | If you write it | Sometimes | No | Yes | **Yes, when you give one** |
| Shared across Claude Code, Cursor and Codex | Partly | Claude Code only | Yes, over MCP | Yes, as files in the repository | **Yes, one local store over MCP** |
| Where it lives | Your repository | `~/.claude` | Hosted, or self-hosted with Docker | Your repository | **Local SQLite, no account** |

Trail-Code is the closest to AMB, and it also maps your code. Choose it when your team wants to review learnings as files in one repository. Choose AMB when you want one record for all your projects and tools, and an agent that saves a decision when you state it.

AMB is not a general memory for preferences and chat history. You can run it [next to Mem0](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/WITH-OTHER-MEMORY.md) or another memory layer.

## Evidence and limits

In a test with 24 decisions that each changed once, AMB returned no replaced decision for any of 48 questions. It missed the current decision in the top 3 for 8 of them. [Benchmarks](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/BENCHMARKS.md) has the method, the LoCoMo results, the misses, and the command that reruns each test.

Version `0.45.2` uses database schema v12. The reminders for old rules, disagreements, late items and postmortems have automated tests, but were not tested in a live agent session. They read the store on your machine, so clients of a remote server do not get them. [Production Status](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/PRODUCTION-STATUS.md) lists what is verified and what is not.

## Reference

<details>
<summary>Install without uv</summary>

AMB requires **Python 3.11+** and Git. Current package/source version: `0.45.2`.

```bash
python3 -m venv .amb-venv
.amb-venv/bin/python -m pip install agent-memory-bridge==0.45.2
.amb-venv/bin/python -m agent_mem_bridge connect cursor --yes
.amb-venv/bin/python -m agent_mem_bridge triggers install cursor --yes
.amb-venv/bin/python -m agent_mem_bridge doctor
```

On this page, read `uvx agent-memory-bridge` as `<venv-python> -m agent_mem_bridge`, where `<venv-python>` is `.amb-venv/bin/python` on Linux and macOS. For a source checkout, install with `<venv-python> -m pip install -e .` instead.

</details>

<details>
<summary>MCP tools</summary>

AMB exposes **13 public MCP tools**:

- `store`, `recall`, `browse`, and `stats`
- `forget`, `feedback`, `promote`, `annotate`, `revise`, and `export`
- `claim_signal`, `extend_signal_lease`, and `ack_signal`

Set `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1` to add four tools that record multi-step runs: `begin_run`, `record_run_event`, `get_run` and `complete_run`. Everything else on this page is a CLI command.

The protocol cache contract is `300000/public` for discovery and `0/private` for the tool list. See [MCP Compatibility](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/MCP-2026-COMPATIBILITY.md).

</details>

**Privacy.** By default, AMB runs as a local process and keeps one SQLite store in `~/.local/share/agent-memory-bridge`. AMB itself sends nothing off your machine unless you configure a remote server or an outside model, but your coding tool may send recalled records to its model. Ordinary records are not screened, so keep transcripts, hidden reasoning and file contents out of them. See the [Trust Boundary](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/TRUST-BOUNDARY.md).

**Remote server.** To share one store between machines, run AMB over HTTP with a token and a role for each client. See [Remote Deployment](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/REMOTE-DEPLOYMENT.md).

| Read | For |
|---|---|
| [Integrations](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/INTEGRATIONS.md) | Every client, manual config, and [rules to paste](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/INTEGRATIONS.md#rules-to-paste) when a client has no hooks |
| [Configuration](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/CONFIGURATION.md) | Every setting |
| [Install for Agents](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/INSTALL_FOR_AGENTS.md) | The full install steps, for an agent to follow |
| [ADR-0003](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/adr/0003-memory-upkeep.md) | Why upkeep, trust and history work the way they do |
| [Memory Hygiene](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/MEMORY-HYGIENE.md) | What belongs in AMB, and what belongs in a linter |
| [Architecture](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/ARCHITECTURE.md) and [Glossary](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/GLOSSARY.md) | How the parts fit, and what the code calls them |
| [Knowledge Explorer](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/docs/KNOWLEDGE-EXPLORER.md) | A read-only view of what AMB knows about a project |
| [Examples](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/examples/README.md) | Demos and sample output |

## Contributing

Read [CONTRIBUTING.md](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/CONTRIBUTING.md) before you open a pull request. Report security issues as described in [SECURITY.md](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/SECURITY.md).

Licensed under [MIT](https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/LICENSE).

<!-- mcp-name: io.github.zzhang82/agent-memory-bridge -->

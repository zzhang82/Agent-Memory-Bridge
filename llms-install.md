# Install Agent Memory Bridge

Use this file when an agent is installing Agent Memory Bridge for a human from
the public project. The normal release install path is PyPI, either through
`uvx` or in a Python environment.

> **Recommended Agent Setup**: AMB ships two skills in [`plugins/amb/skills`](plugins/amb/skills), versioned with the package:
> - **`amb-connect`**: installs and connects AMB, sets tool profiles and reminders, and checks the connection.
> - **`amb`**: the everyday procedure: when to recall, how to store a stated decision, and how to replace it with `revise`.
>
> For duplicate folder names, get approval and run `project init --namespace project:<unique-name>` on a clean checkout with a commit before installing project skills or writing client files. Without uv, create the venv outside the checkout.
>
> The Claude Code plugin includes both. For other agents, once the human has [agreed](#ask-before-you-install), run `npx skills add zzhang82/Agent-Memory-Bridge --skill amb-connect` (and `--skill amb`).

## Requirements

- [uv](https://docs.astral.sh/uv/), or Python 3.11 or newer with `pip`
- network access to PyPI and GitHub
- an MCP client that can launch a local stdio process or connect via Streamable HTTP

## Ask Before You Install

Before the first command, tell the human which files will change (the client's
MCP config, plus the hooks and rules that `triggers install` writes; the Claude
Code plugin adds the server, the hooks and both skills), and that agents will
save the decisions that the human states, without asking each time.

Confirm the client, whether the config is for this project or for the user, and
the store. Every client shares `~/.local/share/agent-memory-bridge` unless the
human wants another folder. Then first set `home = "<folder>"` under `[bridge]`
in `~/.config/agent-memory-bridge/config.toml`, which the server, the hooks and
the commands all read. Wait for a yes before you write anything. Do not paste
secrets or enable automatic tool approval.

## Connect One Client

If another repository with the same folder name already uses AMB, name this one
first, while its worktree is clean and has at least one commit:

```bash
uvx agent-memory-bridge project init --namespace project:<another-name>
```

For Claude Code, install the plugin. It adds the server, the reminder hooks and
both skills:

```text
/plugin marketplace add zzhang82/Agent-Memory-Bridge
/plugin install amb@agent-memory-bridge
```

For Cursor, Codex or VS Code, preview both changes in the project folder.
`<client>` is `cursor`, `codex` or `vscode`:

```bash
uvx agent-memory-bridge connect <client> --dry-run
uvx agent-memory-bridge triggers install <client> --dry-run
```

Once the human agrees, write them:

```bash
uvx agent-memory-bridge connect <client> --yes           # adds the server
uvx agent-memory-bridge triggers install <client> --yes  # adds the reminders
```

`connect <client> --check` does not change the client config, but it starts the
server and may create the store. A preview prints the whole config file, so let
the human read it locally, and keep values that do not belong to AMB out of the
chat.

For Cline, use `connect cline --scope user`. For OpenCode, add the MCP entry from
[docs/INTEGRATIONS.md](docs/INTEGRATIONS.md) by hand, then run
`triggers install opencode`. In Codex, the human approves the new hooks with
`/hooks`.

`connect` writes one of these files, depending on the client and scope: `.mcp.json` (Claude Code project scope, or VS Code Copilot project format), `.cursor/mcp.json`, `.codex/config.toml`, `.vscode/mcp.json`, or Cline settings (`cline_mcp_settings.json` via `--config-path` or the user-level Cline settings path).

To point a client at a remote HTTP authority, pass the URL and a bearer token file, and write the token to the user scope:

```text
uvx agent-memory-bridge connect <client> --url <url> --token-file <path> --scope user
```

Project-scope token writes require `--allow-project-token`. The written config must stay gitignored and uncommitted.

`triggers install <client> --yes` writes per-client hook entries and instruction rules outside `lifecycle-hook`: `.claude/settings.json`, `.cursor/hooks.json`, `.codex/hooks.json`, `AGENTS.md`, `.github/hooks/amb-triggers.json`, `.github/copilot-instructions.md`, `.clinerules/amb-triggers.md`, `.cline/rules/amb-triggers.md`, and `.opencode/plugins/amb-triggers.js`.

New untracked project files from `connect` or `triggers install` mark the Git worktree dirty. `explore` and `inspect` report `dirty_worktree` until those files are committed or gitignored.

Every client that should share project memory must use the same user-chosen
persistent `AGENT_MEMORY_BRIDGE_HOME`. An optional bridge `config.toml` is not
required for this baseline. If no such file exists, `doctor` may warn and the baseline server can
still run. Restart or reload the client, then use its own MCP status/tool view
to confirm the server connects and exposes its 13 public tools (17 with
`AGENT_MEMORY_BRIDGE_RUN_LEDGER=1`). That client registration check is the gate that proves the config was
loaded.

The historical `v0.27.0` release-install route exposed `17` public MCP tools at client registration. The current source/package line is `0.45.2`; for live release availability, consult GitHub Releases.

## Install Without uv

For duplicate folder names, get approval and run `project init --namespace project:<unique-name>` on a clean checkout with a commit before installing project skills or writing client files. Without uv, create the venv outside the checkout.

Create an isolated environment. Use the available Python 3.11+ launcher:
examples use `python`; on many Linux systems use `python3`; on Windows `py -3`
may be appropriate.

```bash
python -m venv .amb-venv
```

Find the environment's interpreter without assuming a Windows or POSIX layout:

```bash
python -c "import os; from pathlib import Path; print((Path('.amb-venv') / ('Scripts/python.exe' if os.name == 'nt' else 'bin/python')).absolute())"
```

Treat the printed value as local configuration data. Do not commit it to this
repository or include it in an issue report. In a POSIX shell, shell-quote the
path when needed. In Windows PowerShell, invoke it as `& "<venv-python>"`.

Current package/source version is `0.45.2`. Install the release package with:

```text
<venv-python> -m pip install agent-memory-bridge==0.45.2
<venv-python> -m agent_mem_bridge doctor
<venv-python> -m agent_mem_bridge verify
```

For development or audit work against an exact checkout, use
`<venv-python> -m pip install -e .` instead. Published source releases remain
listed in GitHub Releases; an older one is the v0.30.0 source archive,
`https://github.com/zzhang82/Agent-Memory-Bridge/archive/refs/tags/v0.30.0.zip`.
The historical `v0.27.0` release-install archive was
`https://github.com/zzhang82/Agent-Memory-Bridge/archive/refs/tags/v0.27.0.zip`.

`doctor` checks local prerequisites and resolved paths. `verify` launches an
isolated AMB stdio runtime; neither command proves that an MCP client loaded
the config.

Then connect a client as above, with `<venv-python> -m agent_mem_bridge` in
place of `uvx agent-memory-bridge`. To write a client's config by hand, set the
stdio command to the derived venv interpreter and the arguments to:

```json
["-m", "agent_mem_bridge"]
```

## After Setup

The human talks to the agent as usual. The namespace is
`project:<repository folder name>`, unless `project init` gave it another one.

When the human states a decision, such as "from now on, use pnpm, because
lockfile drift broke CI", `recall` the topic first. If nothing current
conflicts, `store` the decision right away, without asking, and tell the human
in one line. If it replaces or contradicts a current decision, ask once, then
`revise` the old record. Call the public MCP `store(...)` tool with
`kind="memory"` and content like:

```text
record_type: decision
claim: <the decision>
reason: <why it was made>
```

Use `record_type: constraint` for an explicit constraint. Do not infer a
decision from repository code, store your own guesses, or archive transcripts.

To prove the setup, store one real, non-sensitive decision that the human
stated, then open a fresh session and ask a question that it answers.
`store`, `recall` and `revise` are MCP tools, not terminal subcommands.

For non-empty `kind="memory"` text recall, AMB can return a 15-minute
`recall_receipt`. Treat it as sensitive: the token is HMAC-signed and
tamper-evident, not encrypted, and it does not authenticate caller provenance.
The returned rows, database epoch, complete exposure set, exact content
versions, and signature are assembled from the same SQLite read snapshot.
`recall(...)` can optionally sign bounded SHA-256 digests for caller-declared
`model`, `harness`, and `chat_template` labels; raw labels are not included.

The `feedback(...)` tool can append a vote, correction, or retraction for a
receipt-bound result. One current effective vote is exposed per signed
retrieval subject, and caller-declared client or session labels cannot create
additional votes. Feedback remains shadow-only: it does not mutate memories,
indexes, recall results, or ranking behavior.

For explicit episode evidence in the current `0.45.2` source, use
`begin_run(...)` to obtain server-minted run/work-item handles, then use
`record_run_event(...)`, `get_run(...)`, and `complete_run(...)`. These calls
create durable run, event, and outcome authority. Schema v12 retains
governed-v2 events/CAS, operator verification receipts, and watcher continuity,
and adds an internal exact-key Dynamic State release lane with typed commands,
epoch/version guards, lifecycle idempotency, immutable history, and rebuildable
heads. It adds no MCP tool and does not alter recall, ranking, policy, prompts,
or ordinary memory. Credit and consolidation remain shadow-only.

Agent Memory Bridge is an additional MCP memory store. Do not claim that it
replaces a client's built-in memory, instructions, rules, or project context.

## Report Install Results

Offer the human a draft of the outcome for
[Discussion #4](https://github.com/zzhang82/Agent-Memory-Bridge/discussions/4),
or for the [client integration issue form](https://github.com/zzhang82/Agent-Memory-Bridge/issues/new?template=client_integration_request.yml)
when a setup or documentation defect can be reproduced. Do not post it
yourself: both are public. Include the client and version, operating system,
install source, redacted config shape, and exact validation outcome. Remove
tokens, private paths, bridge contents, and other sensitive data first.

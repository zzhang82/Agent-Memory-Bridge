# Install Agent Memory Bridge For Agents

This guide is written for coding agents that are helping a human install Agent
Memory Bridge into an MCP-compatible client. The normal release install path is
PyPI, through `uvx` or in a Python environment; an exact source checkout is for
development.

> **Recommended Agent Route**: AMB ships two skills in [`plugins/amb/skills`](plugins/amb/skills), versioned with the package:
> - **`amb-connect`**: installs and connects AMB, sets tool profiles and reminders, and checks the connection.
> - **`amb`**: the everyday procedure: when to recall, how to store a stated decision, and how to replace it with `revise`.
>
> For duplicate folder names, get approval and run `project init --namespace project:<unique-name>` on a clean checkout with a commit before installing project skills or writing client files. Without uv, create the venv outside the checkout.
>
> The Claude Code plugin includes both. For other agents, once the human has [agreed](#ask-before-you-install), run `npx skills add zzhang82/Agent-Memory-Bridge --skill amb-connect` (and `--skill amb`).

Use it as an agent-readable setup protocol. Do not treat it as a runtime,
watcher, scheduler, or hosted service.

For the shortest manual procedure, start with [`llms-install.md`](llms-install.md).

## What You Are Installing

Agent Memory Bridge is a local-first stdio MCP server for reusable engineering
memory and lightweight coordination.

Current package/source version is `0.45.2`. The current source exposes 13 public MCP tools by default (17 with `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1`) and includes the read-only Knowledge Explorer CLI. The pinned `v0.27.0` release is a historical published baseline that exposes all 17:

- `store`, `recall`, `browse`, `stats`, `export`
- `forget`, `feedback`, `promote`, `annotate`, `revise`
- `begin_run`, `record_run_event`, `get_run`, `complete_run`
- `claim_signal`, `extend_signal_lease`, `ack_signal`

The historical `v0.27.0` release-install route exposed `17` public MCP tools at client registration. Its historical archive URL was `https://github.com/zzhang82/Agent-Memory-Bridge/archive/refs/tags/v0.27.0.zip`.

The current source/package line is `0.45.2`. Install the release package with
`<venv-python> -m pip install agent-memory-bridge==0.45.2`. Use a source checkout
with `<venv-python> -m pip install -e .` when evaluating an exact checkout.
Published source releases and pinned archives are listed in [GitHub Releases](https://github.com/zzhang82/Agent-Memory-Bridge/releases); an older one is the v0.30.0 source archive, `https://github.com/zzhang82/Agent-Memory-Bridge/archive/refs/tags/v0.30.0.zip`.

Startup and task-time context assembly are derived views over those records.
There are no separate `startup_packet`, `task_packet`, or Task Brief MCP tools.
Receipt-bearing recall binds the complete returned exposure set and exact
content versions from one SQLite snapshot. Retrieval feedback supports
append-only votes, corrections, and retractions while exposing at most one
current effective vote per receipt-bound subject. It remains shadow-only and
does not change memory records, recall results, or ranking behavior.

Run tools create explicit server-minted handles and append bounded episode
evidence. The current 0.45.2 source/package line uses schema v12 with the implemented Knowledge Explorer over existing governed-v2
episode authority plus an internal exact-key Dynamic State lane. Dynamic State
uses typed status/owner/restore commands, version/database-epoch guards,
lifecycle idempotency, immutable mutation/request-outcome history, and a
rebuildable state head; it adds no MCP tools and does not alter memory recall,
ranking, policy, prompts, or ordinary memory. Run rows remain durable authority;
downstream utility and consolidation remain shadow-only.

## Ask Before You Install

Before the first command, tell the human:

- which files will change: the client's MCP config, plus the hooks and rules
  that `triggers install` writes. The Claude Code plugin adds the server, the
  hooks and both skills.
- that agents will save the decisions that the human states, without asking
  each time.

Then ask:

1. Which MCP client should launch the bridge?
2. Should the config be for this project or for the user?
3. Is the default store, `~/.local/share/agent-memory-bridge`, fine? Every
   client that should share decisions uses the same store. For another one, set
   `home = "<folder>"` under `[bridge]` in
   `~/.config/agent-memory-bridge/config.toml` first. The server, the hooks and
   the commands all read it there.

Wait for a yes before you write anything, skills included.

## Safe Install Path

If another repository with the same folder name already uses AMB, name this one
first. See [Two Repositories With One Name](#two-repositories-with-one-name).

1. For Claude Code, install the plugin. It adds the server, the reminder hooks
   and both skills, so skip to step 4:

   ```text
   /plugin marketplace add zzhang82/Agent-Memory-Bridge
   /plugin install amb@agent-memory-bridge
   ```

2. For Cursor, Codex, Cline or VS Code, preview both changes in the project
   folder. For Cline, add `--scope user` to `connect`:

   ```bash
   uvx agent-memory-bridge connect <client> --dry-run
   uvx agent-memory-bridge triggers install <client> --dry-run
   ```

   Once the human agrees, add the server:

   ```bash
   uvx agent-memory-bridge connect <client> --yes
   ```

   `connect <client> --check` does not change the client config, but it starts the
   server and may create the store. A preview prints the whole config file, so let
   the human read it locally, and keep values that do not belong to AMB out of the
   chat.

   `connect` writes `.mcp.json` (Claude Code project scope, or VS Code
   Copilot project format), `.cursor/mcp.json`, `.codex/config.toml`,
   `.vscode/mcp.json`, or Cline settings (`cline_mcp_settings.json`). For
   OpenCode and other clients, copy the matching shape in
   [`docs/INTEGRATIONS.md`](docs/INTEGRATIONS.md) by hand.
   Remote HTTP clients use
   `connect <client> --url <url> --token-file <path> --scope user`.
   Project-scope token writes require `--allow-project-token`, and that config
   file must stay gitignored and uncommitted.
3. Add the reminders, which tell the agent when to use the tools:

   ```bash
   uvx agent-memory-bridge triggers install <client> --yes
   ```

   This writes per-client hook entries and instruction rules:
   `.claude/settings.json`, `.cursor/hooks.json`, `.codex/hooks.json`,
   `AGENTS.md`, `.github/hooks/amb-triggers.json`,
   `.github/copilot-instructions.md`, `.clinerules/amb-triggers.md`,
   `.cline/rules/amb-triggers.md`, and `.opencode/plugins/amb-triggers.js`.
   In Codex, the human approves the new hooks with `/hooks`.
   New untracked project files mark the Git worktree dirty. `explore` and
   `inspect` report `dirty_worktree` until those files are committed or
   gitignored.
4. Run local checks:

   ```bash
   uvx agent-memory-bridge doctor
   uvx agent-memory-bridge verify
   ```

   `doctor` checks local prerequisites and paths. `verify` launches an isolated
   AMB stdio runtime. Neither proves the client loaded its config.
5. Ask the human to restart or reload the client, then use its MCP status/tool
   view to confirm the server registration and its 13 public tools (17 with
   `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1`).

An optional bridge `config.toml` is not required. If its default path has no
file, `doctor` may warn and the server can still run.

Without `uv`, create a venv and derive its interpreter as described in
[`llms-install.md`](llms-install.md#install-without-uv), install the current
release with `<venv-python> -m pip install agent-memory-bridge==0.45.2`, and
read `uvx agent-memory-bridge` in this guide as
`<venv-python> -m agent_mem_bridge`.

## After Setup

The human talks to the agent as usual. When they state a decision:

1. `recall` the topic.
2. If nothing current conflicts, `store` the decision right away, without
   asking, and tell the human in one line.
3. If it replaces or contradicts a current decision, ask once, then `revise`
   the old record.

Store content like this, with `kind="memory"` and `namespace="project:<name>"`:

```text
record_type: decision
claim: <the decision>
reason: <why it was made>
```

For an explicit constraint, use `record_type: constraint` with the same claim
and reason fields. Do not infer a decision from repository code, store your own
guesses, or archive transcripts. The `amb` skill has the full procedure.

Most projects need no setup: the namespace is
`project:<repository folder name>`, in lowercase with hyphens.

`inspect` explains why a decision surfaced for a question, and `explore` shows
what AMB knows about the project. Both only read.

## Two Repositories With One Name

Name one of them before you run `connect` and `triggers install` in it:

```bash
uvx agent-memory-bridge project init --namespace project:<another-name>
uvx agent-memory-bridge project resolve .   # prints the binding, changes nothing
```

`project init` needs at least one commit and a clean worktree, and the files
from the install make the worktree dirty. `project init` also lets `explore`
show facts from the code next to the decisions. See
[Project Initialization](docs/INTEGRATIONS.md#project-initialization).

## Optional First Run Guide

After the client is connected, use
`first-run` as a product guide that is read-only with respect to user memory and client configuration:

```text
uvx agent-memory-bridge first-run --namespace project:demo --query "What should I check before submitting changes?"
uvx agent-memory-bridge first-run --namespace project:demo --query "What should I check before submitting changes?" --format json
```

The report names the home folder and the database it reads. It guides a human and connected coding agent through:

- remembering one or two concise project facts with the existing `store` tool
- asking a realistic task question
- seeing what AMB remembered and why it appeared
- recording bounded feedback with the existing `feedback` tool
- reopening the agent against the same durable database and asking again

It is state-aware: if suitable memory already surfaces, it shows it; otherwise
it asks the user to remember one useful fact first. `first-run` never silently
seeds user memory, writes client config, submits feedback, adds MCP tools, or
proves client connection.
Run `doctor` or `verify` when connection health is unresolved.

## Inspect Why a Memory Surfaced

After asking a task question, inspect the existing governed result without changing user memory, state, or configuration:

```text
uvx agent-memory-bridge inspect --namespace project:demo --query "What should I check before submitting changes?"
uvx agent-memory-bridge inspect --namespace project:demo --query "What should I check before submitting changes?" --format json
```

`inspect` shows selected task memory, evidence-backed reasons, relevant governed exclusions, and review-required items. It does not browse every record, submit feedback, prove that a memory was applied, or claim that memory caused an outcome.

## Prove It Across Two Sessions

Store one real, non-secret decision that the human stated. Then open a fresh
session on the same store and ask a question that it answers:

```text
# In the configured MCP client, call these MCP tools; they are not terminal commands.
store(
  namespace="project:demo",
  kind="memory",
  content="record_type: decision\nclaim: Run the code generator after schema edits.\nreason: Stale clients broke the build."
)

recall(
  namespace="project:demo",
  kind="memory",
  query="what to run after a schema edit",
  evidence_context={
    "model": "<caller-declared model label>",
    "harness": "<caller-declared harness label>",
    "chat_template": "<caller-declared chat-template label>"
  }
)
```

The point is that a later session finds the decision without the human
repeating it.

For non-empty `kind="memory"` text recall, the response can include a 15-minute
`recall_receipt`. The returned rows, database epoch, complete exposure set,
exact content versions, and receipt signature come from the same SQLite read
snapshot. Treat the token as sensitive local metadata. It is HMAC-signed and
tamper-evident, not encrypted, and it does not authenticate the caller, client,
model, workspace, or user.

`evidence_context` is optional and accepts only `model`, `harness`, and
`chat_template`. The signed receipt contains bounded SHA-256 digests, never the
raw labels. These caller-declared values do not affect retrieval order or
feedback identity.

If the human wants retrieval feedback, bind it to that receipt:

```text
feedback(
  namespace="project:demo",
  recall_receipt="<token from recall>",
  memory_id="<recalled memory id>",
  result_rank=1,
  outcome="helpful"
)
```

Feedback is append-only shadow evidence. It does not promote records, rewrite
memories, update indexes, or change future ranking. A recorded feedback receipt
proves that the feedback event was stored for review/evaluation; it does not
prove that feedback caused a later recall or that AMB learned automatically.

The default `feedback_type` is `vote`. To change or withdraw the current vote,
append a `correction` or `retraction` with the current
`supersedes_feedback_id`; existing rows are never rewritten. Caller-declared
client or session labels cannot create additional votes for the same signed
retrieval subject.

## What Not To Do

Do not:

- store secrets, tokens, or private credentials
- create a watcher or scheduler inside the core bridge
- add new MCP tools just to expose startup packets, task packets, or Task Briefs
- claim feedback actively changes ranking, memory, or policy
- write machine-specific paths into public examples
- claim a client is verified unless it has been locally tested
- claim the bridge replaces a client's built-in memory, rules, or instructions
- replace human review with generated summaries

## Helper Boundary

A helper layer can sit around Agent Memory Bridge to guide setup, run checks, or
render a Task Brief.

That helper should depend on the bridge and treat AMB as the durable source of truth. It should not turn the bridge itself into a hosted runtime, autonomous
task runner, scheduler, watcher, or unreviewed writeback path.

## Install Feedback

Offer the human a draft of the outcome for
[Discussion #4](https://github.com/zzhang82/Agent-Memory-Bridge/discussions/4),
or for the [client integration issue form](https://github.com/zzhang82/Agent-Memory-Bridge/issues/new?template=client_integration_request.yml)
when a setup or client-doc defect can be reproduced. Leave secrets, private
paths and memory contents out of it. Do not post it yourself: both are public.

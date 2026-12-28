---
name: amb-connect
description: >-
  Install Agent Memory Bridge (AMB) and connect it to a coding agent: the
  Claude Code plugin, `connect` for Claude Code, Cursor, Codex, Cline and
  VS Code, plain stdio or Streamable HTTP for other hosts, the Docker server,
  trigger reminders, tool profiles, and checking or repairing a connection.
  Use when AMB is not connected yet, a client lists the wrong tools, or memory
  seems missing. Not for everyday storing and recalling once AMB is connected
  (use amb).
metadata:
  amb-version: 0.45.1
  public-mcp-tools: 13
  transports:
    - stdio
    - streamable-http
---

# amb-connect

Connect one coding agent to one AMB store, show it only the tools it needs, add reminders if the host supports them, and prove that a decision stored in one session comes back in the next.

This skill connects a host. The `amb` skill uses AMB once it is connected.

## Before you install

Tell the operator which files will change and that agents will save stated decisions without asking each time. Confirm the store and the scope. Preview both writes, `connect` and `triggers install`, with `--dry-run`, and wait for a yes. The Claude Code plugin has no preview: say that it adds the server, the hooks and both skills.

If another repository with the same folder name already uses AMB, [name this one](references/local_stdio_recipe.md#two-repositories-with-one-name) before you connect it.

## Pick the path

| Host | Path |
|---|---|
| Claude Code | Install the plugin. It adds the MCP server, the reminder hooks and both AMB skills. |
| Cursor, Codex, Cline, VS Code | `connect <client>`, then optionally `triggers install <client>`. Cline also needs `--scope user`. |
| OpenCode | Add [its own MCP entry](references/local_stdio_recipe.md#opencode) by hand, then optionally `triggers install opencode`. |
| Any other MCP host | Add a stdio or Streamable HTTP entry by hand. |

The commands below run through [uv](https://docs.astral.sh/uv/). In a virtualenv install, write `<venv-python> -m agent_mem_bridge` instead of `uvx agent-memory-bridge`.

### Claude Code plugin

```text
/plugin marketplace add zzhang82/Agent-Memory-Bridge
/plugin install amb@agent-memory-bridge
```

The plugin runs `uvx agent-memory-bridge@0.45.1`. To add only the server, without hooks or skills: `claude mcp add amb -- uvx agent-memory-bridge serve`.

### `connect` for the five supported clients

```bash
uvx agent-memory-bridge connect <client> --dry-run   # preview the change
uvx agent-memory-bridge connect <client>             # write it
uvx agent-memory-bridge connect <client> --check     # start the server and test it
```

`<client>` is `claude-code`, `cursor`, `codex`, `cline` or `vscode`. A bare `connect <client>` writes at once and keeps a backup. `--yes` is accepted for scripts and is not a confirmation gate, so always run `--dry-run` first. `connect <client> --check` does not change the client config, but it starts the server and may create the store. A preview prints the whole config file, so let the operator read it locally, and keep values that do not belong to AMB out of the chat. `connect --bridge-check --from-client <A> --to-client <B>` writes only inside a temporary workspace.

Details: [local stdio](references/local_stdio_recipe.md).

### Other hosts

Use the generic stdio entry in [local stdio](references/local_stdio_recipe.md), or the Streamable HTTP entry in [remote HTTP](references/remote_http_recipe.md). For a shared server, see [Docker](references/docker_deployment.md).

## Five stages

### 1. Find out what the host can do

Can it launch a local command? Can it reach a Streamable HTTP endpoint with a bearer header? Can it run hooks? Can it filter tools? Is the project checkout on the same machine? For the supported clients, `connect <client> --dry-run` and `triggers matrix` answer most of this.

Details: [capability discovery](references/capability_discovery.md).

### 2. Pick one store

Check for an existing store before creating one:

1. An existing local home (default `~/.local/share/agent-memory-bridge`, or `AGENT_MEMORY_BRIDGE_HOME`).
2. An existing remote Streamable HTTP endpoint.
3. A new local install.
4. A new Docker server.

Every client that should share decisions uses the same store. Do not open the database over NFS or SMB.

Details: [transports and auth](references/transports_and_auth.md).

### 3. Pick a tool profile

AMB serves 13 MCP tools. Everyday work needs six: `recall`, `browse`, `stats`, `store`, `revise`, `annotate`. The four run ledger tools appear only when the server sets `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1`.

A client allowlist is not server authorization. A bearer token can call every tool the server exposes.

Details: [tool profiles](references/tool_profiles.md).

### 4. Add reminders, if the host can run them

An MCP server on its own only adds tools. Reminders tell the agent when to use them: at the start of a task, on why or bug questions, before the first file change, after two failed fixes, before a handoff, and when the user states a decision.

```bash
uvx agent-memory-bridge triggers matrix
uvx agent-memory-bridge triggers install <client> --dry-run
uvx agent-memory-bridge triggers install <client>
uvx agent-memory-bridge triggers test <client>
```

`<client>` is `claude-code`, `cursor`, `codex`, `cline`, `vscode` or `opencode`. The Claude Code plugin already includes these hooks. For a host with no hooks, put the same six rules in the file it always loads, such as `AGENTS.md`.

Details and the host mapping: [lifecycle and hooks](references/lifecycle_and_hooks.md).

### 5. Check, then prove it across two sessions

1. Server and config: run `doctor` and `verify`. For supported clients run `connect <client> --check`. It reports `tier1_config_valid`, `tier2_server_spawn_verified` and `tier3_host_registration_status`, which is `not_checked`, `host_reload_required` or `host_cli_verified`.
2. Host: restart or reload when the status is `host_reload_required`, then confirm the host lists `store` and `recall`.
3. Two sessions: in session A, store one real, non-secret decision. Open a fresh session B on the same store, ask a question it answers, and show that `recall` returned it.

`doctor`, `verify` and `tier2_server_spawn_verified` do not prove that a GUI editor reloaded its config. Only `host_cli_verified`, or the reloaded host's own tool list, proves that.

Details: [verification and repair](references/verification_and_repair.md).

## Redlines

- Fail closed. When a remote store fails, never fall back to a local database. Say AMB was unavailable. An error is not an empty recall.
- Never invent REST endpoints such as `POST /store`. AMB speaks MCP over stdio, or MCP Streamable HTTP at `/mcp`. `/healthz` and `/readyz` are process checks only.
- Never present a client allowlist, an instruction or an approval prompt as a server-side security boundary.
- Never delete or replace an existing database, run `docker compose down --volumes`, copy over a live home, or unbind a project without the operator's explicit yes.
- Never store secrets, bearer tokens or credentials in AMB.
- Never present `tier2_server_spawn_verified` as `host_cli_verified`, and never claim native hooks for an `instruction_rule` cell, such as every Cline cell.

## References

- [Capability discovery](references/capability_discovery.md)
- [Transports and auth](references/transports_and_auth.md)
- [Local stdio recipe](references/local_stdio_recipe.md)
- [Remote HTTP recipe](references/remote_http_recipe.md)
- [Docker deployment](references/docker_deployment.md)
- [Tool profiles](references/tool_profiles.md)
- [Lifecycle and hooks](references/lifecycle_and_hooks.md)
- [Verification and repair](references/verification_and_repair.md)

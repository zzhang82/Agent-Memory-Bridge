# Lifecycle and hooks

Reminders are optional. A connected MCP client works without them, but the agent then has to remember on its own when to use AMB. AMB ships two layers:

1. **Per-client trigger reminders** (`triggers` and `trigger-hook`) for `claude-code`, `cursor`, `codex`, `cline`, `vscode` and `opencode`. `trigger-hook --client <client>` reads the host's own hook JSON and answers in that host's format. `cline` installs managed instruction files only and has no `trigger-hook` runtime envelope.
2. **A host-neutral lifecycle hook** (`lifecycle-hook`) for custom harnesses that send generic JSON.

The Claude Code plugin already includes the Claude Code hooks. Do not run `triggers install claude-code` on top of the plugin.

```bash
uvx agent-memory-bridge triggers matrix
uvx agent-memory-bridge triggers install <client> --dry-run
uvx agent-memory-bridge triggers install <client>
uvx agent-memory-bridge triggers test <client>
```

A bare `triggers install <client>` writes at once. `--yes` is accepted for scripts and is not a confirmation gate. Always run `--dry-run` first.

## The six moments

Every reminder, hook and managed rule file says the same thing as the `amb` skill:

| Moment | Matrix name | What the agent does |
|---|---|---|
| Start of a task | `session_start` | `recall` on the project namespace, `limit` 5 or less. |
| Why, earlier work or bug question | `prompt_intent` | `recall` decisions and gotchas before answering or editing. |
| First file change, if nothing was recalled yet | `first_write` | `recall` on the files being changed. |
| Two failed attempts at the same fix | `repeated_failure` | Stop and `recall` gotchas. Store the cause and fix once it is fixed. |
| Handoff to a subagent | `subagent_handoff` | Pass the namespace and recalled record ids. |
| The user states a lasting decision | `decision_stated` | `recall` the topic. If nothing current conflicts, `store` it as `record_type: decision` with `claim` and `reason`, without asking. If it conflicts, ask once, then `revise`. |

## Capability matrix

`uvx agent-memory-bridge triggers matrix` reports each of the 36 cells (6 moments × 6 clients) as `native_hook`, `deferred_hook`, `trust_gated_hook` or `instruction_rule`.

| Client | What `triggers install <client>` writes | How the six moments are served |
|---|---|---|
| `claude-code` | `.claude/settings.json` command hooks that run `trigger-hook --client claude-code` | All 6 moments are `native_hook`: `SessionStart`, `UserPromptSubmit`, `PreToolUse` (`Edit\|Write\|MultiEdit\|NotebookEdit\|Bash` and `Task\|Agent`), `PostToolUse` (only AMB's own `recall`, `browse` and `stats`, so that a recall that worked counts) and `PostToolUseFailure` (a counter of two executed errors). Context returns as `hookSpecificOutput.additionalContext`. |
| `cursor` | `.cursor/hooks.json` (`"version": 1`) that runs `trigger-hook --client cursor`; writes only `.cursor/hooks.json` (no markdown file) | `session_start`, `first_write` and `repeated_failure` are `native_hook`. `prompt_intent` is `deferred_hook`, and so is `decision_stated`: `beforeSubmitPrompt` records the intent and the next `postToolUse` injects `additional_context`. `subagent_handoff` is labeled `instruction_rule`, because `subagentStart` can only allow or deny; the handoff rule travels inside the `sessionStart` context. |
| `codex` | `.codex/hooks.json` plus a managed block in `AGENTS.md` | `session_start`, `prompt_intent` and `decision_stated` are `trust_gated_hook`: they need `[features].hooks != false` in `config.toml` and interactive `/hooks` trust. `first_write`, `repeated_failure` and `subagent_handoff` are `instruction_rule` in `AGENTS.md`. |
| `vscode` | `.github/hooks/amb-triggers.json` plus `.github/copilot-instructions.md` | `session_start`, `first_write`, `repeated_failure` and `subagent_handoff` are `native_hook`, returning `additionalContext`. `prompt_intent` is `deferred_hook`, and so is `decision_stated`: `userPromptSubmitted` ignores stdout, so the note arrives on the next tool event. |
| `opencode` | `.opencode/plugins/amb-triggers.js` plus a managed block in `AGENTS.md` (user scope: both under `~/.config/opencode/`) | All 6 moments are `native_hook`. The session rules and prompt notes go in with the user's message, only in the agent's own requests (`chat.message`, `experimental.chat.messages.transform`). First-write and failure notes go in with the tool result (`tool.execute.before`/`after`). A subagent gets the rules at the start of its own session. |
| `cline` | `.clinerules/amb-triggers.md` and `.cline/rules/amb-triggers.md` | All 6 moments are `instruction_rule`. No native command hooks are claimed. |
| Any other host | The instruction file the host always loads, such as `AGENTS.md` | Copy the six moments from the `amb` skill. The agent has to remember them unaided. |

Older AMB versions installed a stop hook that asked the agent to list candidates at the end of work. `triggers install` now removes it, because decisions are stored when the user states them.

Prove a wiring with `uvx agent-memory-bridge triggers test <client>`, which fails when nothing is installed, then a fresh live session: start a session in the project, make one change, and check that the reminder reached the agent.

## Reminder rules

- **Remind, do not act.** A reminder never calls `store`, `revise` or `forget`. The agent decides.
- **Once per session.** The first-write reminder fires at most once. Repeated reminders teach the agent to ignore them.
- **Fail open.** An error in a hook allows the prompt and the tool call, also when the command that starts AMB ends with an error, for example because `uvx` cannot reach PyPI. The hook command ends in `; exit 0` for that. A memory reminder must never trap a session.
- **Skip scratch paths.** Writes under temporary folders are not project changes.
- **Shell writes count.** Agents often write files through the shell. Matching shell writes is a heuristic, so treat write counts as approximate.
- **Say when AMB is down.** A failed recall is "AMB unavailable", not "no matching memory".
- **Turn off per project.** A `.amb-triggers-disable` file in the project stops the reminders there.

## Host-neutral `lifecycle-hook`

For a custom host that can run a command and pipe JSON:

```bash
uvx agent-memory-bridge lifecycle-hook
```

It reads one JSON object on stdin and writes one JSON object to stdout. Empty, invalid or non-object input returns `{"decision":"ignore","context":""}`.

```json
{
  "kind": "task_prompt",
  "cwd": "/absolute/path/to/project",
  "session_id": "session-123",
  "prompt": "How do we run tests in this repo?"
}
```

| Field | Required | Meaning |
|---|---|---|
| `kind` | yes | `session_start`, `task_prompt`, `compaction` or `ignore`. Anything else is `ignore`. |
| `cwd` | for project scope | Checkout used to resolve the bound project. The caller does not choose the namespace. |
| `session_id` | for repeat suppression | Bounded session identity. |
| `prompt` | for `task_prompt` | Current task text. It is not archived. |
| `source` | no | `compact` on `session_start` asks for continuity instead of a memory dump. |

| `kind` | Result |
|---|---|
| `session_start` | Resolve the project. Do not dump memory. With `source="compact"`, return continuity context. |
| `task_prompt` | Recall at most once when the prompt needs project memory. An exact repeated prompt in the same session is suppressed. |
| `compaction` | Keep continuity without a fresh recall. |
| `ignore` | No memory action. |

Vendor keys make `lifecycle-hook` return `ignore`: `hook_event_name`, `event`, `host`, `last_assistant_message`, `transcript_path` and `hookSpecificOutput`. Never pipe raw Claude Code, Cursor or Codex hook payloads into it. Use `trigger-hook --client <client>` for those hosts.

Recall can use the local database or, when `AGENT_MEMORY_BRIDGE_AUTHORITY_URL` is set, one remote `recall` over Streamable HTTP. Remote errors propagate: the hook must say AMB was unavailable. An unbound or ambiguous checkout fails closed and does not guess a namespace from the folder name.

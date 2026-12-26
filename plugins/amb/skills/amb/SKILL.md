---
name: amb
description: >-
  Keep a project's current decisions, their reasons and checked gotchas in
  Agent Memory Bridge (AMB), and recall them at the right moments in any
  coding agent. Use at the start of a task in a project, when a request asks
  why, refers to earlier work or reports a bug, before the first file change,
  after two failed fixes, before handing work to another agent, and whenever
  the user states a lasting project decision. Also use when the user asks to
  remember, recall, change or inspect project decisions. Not for one-off
  questions with no project context, or for installing and connecting AMB
  (use amb-connect).
metadata:
  amb-version: 0.44.1
  public-mcp-tools: 13
---

# AMB

AMB keeps one current version of each project decision, with its reason. When a decision changes, `revise` replaces it: the old one is no longer recalled, and its history is kept. Memory explains **why**. The live code, config and tests show **what** is true now.

This skill is the full procedure. If your host already injects `[amb-trigger]` reminders, or the project's `CLAUDE.md` or `AGENTS.md` already says how to use AMB, follow those. This skill adds the details and does not override them.

## When to use AMB

Make one targeted call at each of these moments.

| Moment | What to do |
|---|---|
| Start of a task in a project | `recall` on the project namespace with the task's nouns, `limit` 5 or less. |
| The request asks why, refers to earlier work, or reports a bug | `recall` decisions and gotchas for that area before you answer or edit. |
| First file change of the session, if nothing was recalled yet | `recall` on the files or module you are about to change. |
| Two failed attempts at the same fix | Stop. `recall` gotchas for the symptom before a third attempt. |
| Handing work to another agent | Put the namespace and the recalled record ids in the handoff. If the result has to come back, open an item: [work_records.md](references/work_records.md). |
| The user states a lasting project decision | `recall` the topic. If nothing current conflicts, `store` it right away as `record_type: decision` with `claim` and `reason`, with the user's words as the source. Do not ask. If it replaces or contradicts a current decision, ask once, then `revise`. Tell the user in one line what you saved or replaced. |

AMB's hooks and managed rule files use the same six moments. If a recall comes back empty or unrelated, say so in one line and carry on. Do not query the same terms again in the same task.

Some hosts load MCP tool schemas only on first use. Load the AMB tools at the first moment instead of skipping memory.

## What counts as a decision

Store it:

- A choice the user states that should outlast the session: "Use pnpm, not npm, because lockfile drift broke CI."
- A gotcha you reproduced and fixed: the symptom, the cause and the fix you checked.

Do not store it:

- Your own guesses, or lessons that nobody stated or checked.
- One-off edit instructions ("rename this variable").
- Rules that a linter, a type checker or a test can enforce. Configure the tool instead.
- Transcripts, chat history, hidden reasoning, raw diffs or secrets.

## The loop

### 1. Resolve the namespace

Use one namespace per project. Take the first of these that applies:

1. The scope the user names: `project:<name>`, `domain:<name>` or `global`.
2. The namespace that the project's rules or an `[amb-trigger]` reminder names.
3. `namespace` from `uvx agent-memory-bridge project resolve .`, when `status` is `bound`.
4. `project:<repository folder name>`, in lowercase with hyphens: `My_App` becomes `project:my-app`. In a Git worktree, use the main checkout's folder name. The reminders and the `decisions` commands use the same default.

If `status` is `ambiguous_binding`, tell the user instead of picking one.

Details: [scope_and_namespaces.md](references/scope_and_namespaces.md).

### 2. Recall

```text
recall(namespace="project:demo-app", query="package manager dependency", kind="memory", limit=5)
```

- Use the task's nouns, not the whole prompt.
- Use `browse` only when you have no query yet, and `stats` for counts.
- Each current decision comes back with its reason. Follow it. When it changes what you do, say so in one line.
- A replaced decision does not come back from `recall` or `browse`, so you do not need to filter it.

### 3. Check the code

- If the record and the code agree, apply the record.
- If they disagree, the code wins for current behaviour. Say so, and ask whether the decision should be revised. Do not change code to match a stale record. Do not rewrite the record to match the code without asking.

### 4. Store a stated decision

Write the decision in this shape, so that `decisions export` and the pull request check can read it:

```text
store(
  namespace="project:demo-app",
  kind="memory",
  title="Use pnpm, not npm",
  content="record_type: decision\nclaim: Use pnpm, not npm.\nreason: Lockfile drift broke CI twice.\napplies_to: package.json | pnpm-lock.yaml\nforbids: package-lock.json\nscope: project:demo-app\nconfidence: validated\nsource: user-direction"
)
```

- `record_type` and `claim` are required. Write the `reason` the user gave. If they gave none, leave `reason` out. Do not make one up.
- `applies_to` and `forbids` are optional path globs, separated by `|`. The pull request check reminds a change that touches `applies_to`, and flags a change that adds or edits a file in `forbids`.
- Write `confidence:` as a bare label, `observed` or `validated`. Extra words after it are rejected.
- Leave out `ttl_seconds`, `expires_at` and `signal_status`. They are for signals only.
- If the response says `duplicate_with_new_metadata`, use `annotate` for the new title or tags instead of storing a second copy.

More shapes: [record_templates.md](references/record_templates.md).

### 5. Replace a decision with `revise`

When a decision changes, call `revise` with the old record's id, a new title and the full new content. Without a title, the new record keeps the old one's. The old record stays for history and is no longer recalled.

- A second `store` with a different claim creates a parallel record. Use `revise`.
- Look for the old rule in `CLAUDE.md`, `AGENTS.md` and other rule files. If one still states it, tell the user the file and line, and offer to change it. Clients load those files in every session.
- Use `annotate` only for a title, tags or provenance. It does not change the content.
- `forget` deletes. It is not how you change a decision.

Details: [revision_and_correction.md](references/revision_and_correction.md).

## Tools

AMB exposes 13 public MCP tools. Six cover everyday work: `recall`, `browse`, `stats`, `store`, `revise`, `annotate`.

The other seven are for maintenance and coordination:

- `forget` deletes one record. `export` copies a namespace out.
- `feedback` records whether a recall helped. It does not change ranking.
- `promote` reclassifies an existing record in place.
- `claim_signal`, `extend_signal_lease` and `ack_signal` coordinate work between agents. Signals are not decisions.

Four run ledger tools (`begin_run`, `record_run_event`, `get_run`, `complete_run`) exist only when the server sets `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1`. Do not call them unless your tool list shows them.

Full reference: [tool_matrix.md](references/tool_matrix.md). Runs and signals: [advanced_modes.md](references/advanced_modes.md).

## Rules files and pull requests

These are CLI commands, not MCP tools. Run them in the repository when the user asks. They need [uv](https://docs.astral.sh/uv/). In a virtualenv install, write `<venv-python> -m agent_mem_bridge` instead of `uvx agent-memory-bridge`.

| Command | What it does |
|---|---|
| `uvx agent-memory-bridge scan` | Lists rules in `CLAUDE.md`, `AGENTS.md`, Cursor rules and similar files that no longer match the repository: missing paths, scripts or make targets, the wrong package manager, two files that disagree, or a decision that was replaced. |
| `uvx agent-memory-bridge decisions import` | Turns rules from those files and ADRs into decisions. It previews first and saves only what the user picks. |
| `uvx agent-memory-bridge decisions export` | Writes the current decisions to `.amb/decisions.md` to commit. |
| `uvx agent-memory-bridge decisions check --base origin/main` | Reports changed files that a decision forbids or applies to. The GitHub Action runs the same check on pull requests. |
| `uvx agent-memory-bridge consolidate` | Shows copies, records that may disagree, and how far each record can be trusted. It changes nothing unless the user adds `--apply`. |
| `uvx agent-memory-bridge items digest` | Lists open items that are late, or returned and not checked. |
| `uvx agent-memory-bridge postmortem import <folder>` | Reads a folder of Markdown postmortems, so that they come back before the same files change. |
| `uvx agent-memory-bridge skills verify` | Compares the skill folders on this machine with the skill register. |
| `uvx agent-memory-bridge memory trail <id>` | Shows every version of a record, who changed it and why. |

## Redlines

- Never store your own guesses as decisions. Store what the user stated, and gotchas you checked.
- Never dump transcripts, chat history, hidden reasoning or secrets into memory.
- Never leave two conflicting decisions side by side. `revise` the old one.
- Never send signal-only parameters (`ttl_seconds`, `expires_at`, `signal_status`) on `kind="memory"` calls.
- Never treat a client's tool list as permission. A visible tool does not authorize deleting records, writing `global` rules or minting verification receipts.
- Never report a failed recall as "no memory". Say AMB was unavailable.

## References

- [tool_matrix.md](references/tool_matrix.md): every tool, its inputs and when to call it.
- [everyday_workflows.md](references/everyday_workflows.md): starting a task, storing a decision or a gotcha, inspecting memory.
- [record_templates.md](references/record_templates.md): decision, gotcha, constraint, procedure, domain note and handoff.
- [work_records.md](references/work_records.md): open items, which someone else has to check before they close, postmortems, and which skill version you applied.
- [revision_and_correction.md](references/revision_and_correction.md): `revise`, `annotate` and the narrow cases for `forget`.
- [scope_and_namespaces.md](references/scope_and_namespaces.md): project, domain and global namespaces.
- [advanced_modes.md](references/advanced_modes.md): tracked runs and coordination signals.

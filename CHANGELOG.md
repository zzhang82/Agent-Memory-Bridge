# Capability History

The v0.28.0 tagged archive route, when using that tag, is:

```bash
<venv-python> -m pip install "https://github.com/zzhang82/Agent-Memory-Bridge/archive/refs/tags/v0.28.0.zip"
```

This document records the durable capability milestones in Agent Memory Bridge (AMB). It is **not** a release-by-release ledger, a current-status page, or a substitute for detailed proof artifacts. Current implementation facts belong in [Production Status](docs/PRODUCTION-STATUS.md); future work belongs in the [Roadmap](docs/ROADMAP.md); detailed development chronology remains in Git history and published GitHub Releases where available.

## v0.45.2 — Supersedes and Contradicts Inside One Namespace

- **Changed:** `supersedes` and `contradicts` relations now take effect only inside one namespace. The upgrade is recommended for shared or gateway stores. A record that was hidden solely by such a link from another namespace is current again; a valid replacement in its own namespace still applies. `store`, `revise` and imports accept such a line and keep it as text, also when it names an open item or a postmortem elsewhere, which was refused before. `export` still lists every record. One exception is left: `memory show <id> --url`, asked in the namespace of the linking record, still shows the id as replaced.
- `memory trail` shows only versions from the namespace of the record you ask for.
- `db-health` counts the distinct pairs of source and target that such relations link across namespaces, and names the first 20, under a new `warnings` key. They do not change `ok`.
- In Claude Code, a `recall`, `browse` or `stats` of AMB that worked now counts. After it, the first-write reminder no longer says "no AMB recall yet", and the count of failed attempts starts again (#194). One that failed counts as a failed attempt, as before.
- A reminder hook no longer blocks the prompt or the edit when the command that starts AMB ends with an error, for example because `uvx` cannot reach PyPI. On Windows this covers Claude Code only (#194). Run `triggers install <client>` again to replace installed hooks.
- `triggers install` keeps your own commands also when they stand in one hook group with an older AMB command, in Claude Code and Codex. A command that contains `trigger-hook --client <client>`, such as your own wrapper around it, counts as AMB's and is replaced.
- The install guides say what to do first when two projects have the same folder name.
- Leaves schema v12, the 13 default tools and the tool-schema digest unchanged. Existing stores need no step.

See [v0.45.2 announcement](docs/v0.45.2-announcement.md).

## v0.45.1 — New README and Install Guides

- Rewrites the README in both languages around what AMB does now: agents write the record, check it and keep it current, and ask you when decisions conflict. The hero images are new (#191).
- The links in the README work on the PyPI page. They were relative, so PyPI answered 404.
- `INSTALL_FOR_AGENTS.md` and `llms-install.md` start with the plugin or `uvx`, add the reminders, and say to save a stated decision without asking. They used to start with a virtual environment and `project init`. They and the `amb-connect` skill now tell the human what will change, and wait for a yes, before the first write.
- The postmortem guide, the `amb` skill and the `postmortem` help say when each client shows the reminder, and which clients do not (#192).
- The quickstart demo ignores the caller's `AGENT_MEMORY_BRIDGE_*` settings, so it cannot write to a real store, and it ends with the decision printed as an ADR (#191).
- Leaves behavior, schema v12, the 13 default tools and the tool-schema digest unchanged.

See the v0.45.1 GitHub Release.

## v0.45.0 — Memory Upkeep, Open Items and Postmortems

- Adds `consolidate`: a report of copies, expired records, records that may disagree, and a trust score with its reasons for each record. `--apply` archives copies without deleting them, `--undo <run-id>` reverses a run, also one that stopped partway, and runs can be undone in any order (#172). `--layer 3` asks a model you configure (#162). Records that differ only in case, punctuation or the form of a character are listed and stay, because they can name two files (#171, #181).
- Adds `memory trail`: how a record got to what it says now, or every change in a project (#162).
- A running server writes the consolidation report once a day. Set `[upkeep] nightly` to `apply` or `off` to change that (#162).
- **Changed:** when two current decisions disagree, the session-start reminder adds one line that names them (#162).
- Adds open items: work with a number, an owner and a date, as `record_type: open-item` through `store` and `revise`, or with the new `items` command. Closing one needs evidence and a check by someone who never owned or returned it. `items digest` lists what went stale, and `--escalate` reminds, hands over, then asks for a person (#165). Over the HTTP gateway, only who opened an item may change what it asks for, and a writer without a part in it may only judge returned work (#177).
- **Changed:** when an open item in the project is stale, the session-start reminder adds one line (#165).
- Adds postmortems: numbered records of what went wrong, as `record_type: postmortem` through `store` and `revise`, or with the new `postmortem` command. `recall` lists the postmortems that are linked to a record, and `import` and `export` read and write a folder of Markdown files (#163). The same file name in two folders or two repositories is two incidents (#173), and each gets its own file in an export (#180). An exported folder can be edited and imported again without a second copy of anything (#183). When a file and AMB both changed, import and export stop and name the file; an old file does not undo what is newer in AMB (#185).
- **Changed:** when an agent is about to change a file that a postmortem `applies_to`, the reminder names that postmortem once a session (#163).
- **Changed:** a record with `record_type: postmortem` gets a number, needs a `claim`, and can be closed only with a `cause` and a `prevention` (#163).
- Adds a skill register with the new `skills` command: `register` keeps the current version and digest of a skill, `verify` finds skill folders with another one, also behind linked folders (#174), and changes nothing, `undo` goes back a version, and agents record which version they applied (#164). Those records do not crowd decisions out of the memory index (#175).
- `scan` lists lines in rule files that still state a replaced decision, and what holds now. `decisions import` no longer offers such a rule as a new one.
- **Changed:** when `CLAUDE.md` or another rule file at the top of the project states a replaced decision, the session-start reminder adds one line that names it.
- The new session-start and file reminders read the store on the same machine, so a client of a remote authority does not get them (#176).
- The new records are ordinary memories. The schema stays v12, and the 13 default tools and the tool-schema digest are unchanged, so clients that are still on 0.44.1 can use the same store.

See the v0.45.0 GitHub Release, [Memory upkeep](docs/MEMORY-UPKEEP.md), [Open items](docs/OPEN-ITEMS.md), [Postmortems](docs/POSTMORTEMS.md) and [Skill register](docs/SKILL-REGISTER.md).

## v0.44.1 — First-Run Fixes and Worktrees

- **Changed:** a Git worktree uses the namespace of its main checkout, so decisions saved in one are found in the other (#158).
- **Changed:** in a repository without a `project init` binding, the `memory` commands, `compile-index`, `audit-logs` and `first-run` read `project:<repository folder name>`, where agents store decisions. They used to read `project:demo` and find nothing.
- **Changed:** `triggers test <client>` fails and names the missing file when no triggers are installed. It used to say `ok=true` (#122).
- The README shows how to see and undo a saved record. `memory forget <id> --dry-run` lists what else would be deleted or marked, and changes nothing. `first-run` prints the home folder and the database path, and says that it stores no memory (#121).
- `memory show <id> --url` names the record that replaced an old one instead of `record not found` (#119).
- [Comparison](docs/COMPARISON.md) and the README cover Trail-Code and Claude Code's own memory (#120).
- `memory audit` no longer proposes to revise a replaced record. `memory list --include-superseded` names the successor (#122).
- `serve` says which HTTP option is missing, `doctor --url` says when the token is missing or rejected, and `connect` names the file to add to `.gitignore` when it writes a token (#122).
- `compile-index` writes a private file, prints one line when it cannot write, and says when a namespace has no records (#122).
- Help texts use the command name instead of `__main__.py` (#123).
- OpenCode reminders now reach the agent (#124). OpenCode sends a request for the session title before the agent's first request, and the title model took the session rules and the prompt notes. They now travel with the user's message, which only the agent's requests carry. The plugin was run in OpenCode 1.19.6 and 1.1.4 with a scripted model. Run `triggers install opencode` again to replace an installed plugin; `triggers test opencode` now reports one that is out of date.
- In OpenCode, tools that throw (a missing file, a failed edit) count toward the two-failure reminder, denied tools do not, a folder outside Git uses its own namespace instead of `project:project-e3b0c442`, and a hook command that exits early no longer ends the session.
- The OpenCode plugin starts the hook only for file writes, shell commands and AMB reads, so other tools run without that delay.
- Leaves schema v12, 13 public MCP tools by default and the tool-schema digest unchanged.

See the v0.44.1 GitHub Release.

## v0.44.0 — Bundled Skills and One Default Namespace

- The `amb` and `amb-connect` skills now live in this repository and ship with the Claude Code plugin. Other agents install them with `npx skills add zzhang82/Agent-Memory-Bridge --skill amb`. They replace the retired Agent-Memory-Skills repository, whose last version described 0.39 (#155).
- The MCP server sends short instructions when a client connects: the six moments to use AMB, the shape of a decision, and where the full skill is. `connect` and `triggers install` print a tip when the skill is missing or older than the package (#155, #156).
- **Changed:** in a repository without a `project init` binding, trigger reminders and the `decisions` commands use the same namespace, `project:<repository folder name>` in lowercase with hyphens. A subfolder gives the same name. A folder name without ASCII letters or digits gets its own name instead of `project:project` (#156).
- **Changed:** `browse` leaves out replaced records and other records that `recall` hides. `export` and `explore` still read them (#156).
- User-wide rules files that `triggers install` writes no longer name one project's namespace (#156).
- Leaves schema v12, 13 public MCP tools by default and the tool-schema digest unchanged.

See the v0.44.0 GitHub Release.

## v0.43.0 — Rules Scan, Better Recall, and Public Benchmarks

- Adds a decision-recall benchmark (`scripts/run_decision_recall_benchmark.py`): 24 decisions that each changed once, 48 questions. AMB returns the current decision in the top 3 for 83.3% of questions and never returns a replaced one; storing every version with the same search returns a replaced decision in the top 3 for 79.2%.
- Adds [Use AMB next to Mem0 or another memory layer](docs/WITH-OTHER-MEMORY.md).
- Works with MCP Python SDK 2.4. The tool-schema digest now leaves out the `title` strings Pydantic generates, which SDK 2.4 stopped emitting, so the digest is the same on SDK 2.0 through 2.4. The new default digest is `ebdd210df03076f92628db9ecdb8cb5e8e2f75f9cdb1f7aa56b70498c8870779` (run ledger on: `5e56d0a32d9dcda09d5ee3cc412647af0fd2156413afd31fc9f96579429704c6`). The three copies of the digest code in the server are now one.
- Recall ranks sentence-length questions better. Function words are left out of the full-text query, and the bm25 order is combined with the title rerank by reciprocal rank fusion. Keyword lookups keep the rerank alone.
- The full-text index uses SQLite's Porter stemmer, so a recall for "moved" also finds "move". An existing store rebuilds this derived index once on open; schema v12 and stored memories are unchanged.
- Adds a LoCoMo evidence-retrieval benchmark (`scripts/run_locomo_benchmark.py`, [Benchmarks](docs/BENCHMARKS.md)). Default recall finds the evidence turn in the top 10 for 71.2% of 1,536 questions, up from 53.4% in 0.42.0; plain BM25 scores 59.5%.
- Adds `agent-memory-bridge scan`. It reads `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, Cursor and Copilot rules and lists, with `file:line`, paths that no longer exist, package-manager commands that do not match the lockfile, undefined scripts and make targets, and one rule with two values for the same folder. It needs no store or network. See [Scan your agent rules](docs/SCAN.md).

See the v0.43.0 GitHub Release.

## v0.42.0 — Store Without Asking, Smaller Tool Surface

- The trigger hooks no longer stop each turn to ask you to confirm writeback candidates. When a prompt states a lasting decision, the agent stores it at once with your words as the source and asks once only if it replaces or contradicts a current decision. The Claude Code plugin's Stop hook is removed (#137).
- The run-ledger tools are off by default, so clients see 13 public MCP tools; `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1` brings back all 17 (#139).
- Removes the profile migration and cutover toolkit, 28 old release announcements, lifecycle-hook write-side capture, and unused scripts, demos and docs (#136, #138, #140).
- Leaves schema v12 unchanged; the default tool-schema digest changes with the smaller surface.

See the v0.42.0 GitHub Release.

## v0.41.0 — Decision Import and Pull Request Decision Check

- `decisions import` reads the rules already in `CLAUDE.md`, `AGENTS.md` and ADR files, shows each one with its `file:line`, and saves only the ones you pick as decisions (#132).
- Decisions can name the files they cover with `applies_to:` and `forbids:` globs. `decisions export` writes the current ones to `.amb/decisions.md`, and `decisions check` compares a branch or a list of changed files against them (#133).
- The repository is now a GitHub Action (`uses: zzhang82/Agent-Memory-Bridge@v0.41.0`). On a pull request it leaves one comment when the PR adds or edits a file a decision forbids, and reminds reviewers of the decisions that cover the changed files (#133).
- Removes the Context Compiler (`context_manifest`, `context_evaluation`), which nothing in the CLI, MCP server or HTTP gateway called, and runs Windows and macOS CI on Python 3.11 and 3.14 only (#134).
- Leaves schema v12, exactly 17 public MCP tools, and the tool-schema digest unchanged.

## v0.40.0 — Claude Code Plugin, OpenCode Triggers, and uvx-Safe Connect

- Ships AMB as a Claude Code plugin: `/plugin marketplace add zzhang82/Agent-Memory-Bridge` then `/plugin install amb@agent-memory-bridge` registers the MCP server and the six trigger hooks, both pinned to `uvx agent-memory-bridge@0.40.0` (#128).
- Adds OpenCode to per-client triggers: `triggers install opencode` writes `.opencode/plugins/amb-triggers.js` (or `~/.config/opencode/plugins/` at user scope) plus the `AGENTS.md` managed block, and the matrix grows to 36 cells (6 moments × 6 clients). Contributed by @GuodongH (#125, #130).
- `connect` and `triggers install` no longer write uv's temporary cache Python into client configs when AMB runs under `uvx`; they launch AMB through `uvx agent-memory-bridge@<version>` instead, and refuse with a clear message when `uvx` is not on PATH (#127).
- Rewrites `README.md` and `README.zh-CN.md` around the stale-decision problem with a one-line install and a runnable change-of-mind demo (`examples/quickstart/changed_decision.py`) (#126).
- Removes code nothing called, the internal `failure_report` module, and the `semantic_scan_limit` setting, which was never read; configs that still set it load unchanged (#129).
- Leaves schema v12, exactly 17 public MCP tools, the tool-schema digest, and the published v0.39.1 tag unchanged.

## v0.39.1 — Connector, Trigger, and Operator CLI Fixes

- `memory list` omits superseded records by default, including after a successor is forgotten, and `--include-superseded` annotates them. Remote `memory list --url` uses the same default and refuses `--include-superseded`. `first-run` titles and claim labels break on word boundaries, and the `memory list` TITLE column shows the claim instead of `record_type:` (#115).
- `triggers install` preserves a symlinked virtualenv Python. `triggers test --scope` runs the installed hook command in a subprocess and reports the checked command under `--json` (#116).
- `connect codex` strips only AMB TOML sections, including quoted, spaced, and inline forms, without reading headers inside multiline strings. Unchanged configs keep the previous backup. `--force` protects a differing stdio or HTTP entry (`existing_entry_requires_force`), a failed connection check says the spawn probe failed, and `--url --token-file` refuses a project-scope token write unless `--allow-project-token` is set and redacts the token (#116).
- `compile-index` omits superseded records, labels claims, reports when `--max-lines` or `--max-bytes` is raised to its minimum, and enforces the byte ceiling by dropping body lines instead of slicing encoded text. `lifecycle-hook` truncates reminder text on word boundaries and can report `needs_recheck`. `memory show` reports `Status: superseded` and suppresses `Offer Revise` in `Live Repo Drift`. `triggers install` prints each written `file=` path and notes the dirty worktree. Onboarding, README, and integration docs match this behavior (#117).
- Leaves schema v12, exactly 17 public MCP tools, the tool-schema digest, and the published v0.39.0 tag unchanged.

## v0.39.0 — Plain-Words Pass, Verified Client Connectors, and Per-Client Triggers

- Presents capabilities in `README.md` and `README.zh-CN.md` as plain human features (Decisions and Rules, Replacing Outdated Decisions, Agent Handoffs and Claim Timeouts, Tracked Work Runs and Proof Receipts, Connected Clients and Trigger Reminders) and adds `docs/GLOSSARY.md` mapping plain words to exact code, JSON, and MCP wire terms.
- Adds `agent-memory-bridge connect <claude-code|cursor|codex|cline|vscode>` with safe config merging, backup/rollback, a three-tier connection check (`config_valid`, `server_spawn_verified`, `host_cli_verified` / `host_reload_required`), and a two-client bridge acceptance check (`connect --bridge-check`).
- Ships per-client workflow trigger reminders (`triggers {matrix,install,test}` and `trigger-hook --client <client>`) outside `lifecycle-hook`, backed by an explicit 30-cell (6 moments × 5 clients) capability matrix (`native_hook`, `deferred_hook`, `trust_gated_hook`, `instruction_rule`), fail-open state locking, a 2x failure counter, and cross-platform scratch-path detection.
- Leaves schema v12, exactly 17 public MCP tools, the tool-schema digest, and the published v0.38.10 tag unchanged.

## v0.38.10 — Session Index Compiler and Operator Log Audit

- Implements a size-capped session-start memory index compiler (`compile-index` and `memory compile-index`, <=200 lines / <=25KB) as a pure derived projection to address unknown-unknowns cognitive discovery (#96).
- Adds an operator-provided session log audit command (`audit-logs` and `memory audit-logs`) to extract candidate gotchas and decisions with zero transcript persistence (#97).
- Fixes CI test formatting for long assertions in release candidate test suites.
- Leaves schema v12, exactly 17 public MCP tools, the tool-schema digest, and the published v0.38.9 tag unchanged.

## v0.38.9 — Reviewable Offline Memory Audit and Windows WAL Checkpoint Stability

- Adds a reviewable offline memory audit command (`memory audit` and `audit-memory`) for scanning durable memories against live repository checkouts and staging hidden `revise` candidates for drifted claims into the review queue (#95).
- Fixes cross-platform SQLite WAL checkpoint flakiness in the knowledge explorer test suite on Windows runners.
- Leaves schema v12, exactly 17 public MCP tools, the tool-schema digest, and the published v0.38.8 tag unchanged.

## v0.38.8 — Live Repo Claim Drift, Remote Operator Memory CLI, and Hero Walkthrough

- Surfaces stored claim vs live repository divergence during recall when a record's declared commit or repo path drifts from the live checkout, providing stored claim, live content preview, diff summary, and revise suggestion (#93).
- Extends the `memory` CLI subcommand group (`list`, `show`, `forget`, `revise`) with `--url` and `--token-file` so operators can inspect, view, tombstone-delete, and revise memories on remote HTTP authorities directly from the terminal without an MCP client.
- Adds a silent 17-second hero loop walkthrough GIF and MP4 to the README top banner (#101, #105).
- Leaves schema v12, exactly 17 public MCP tools, the tool-schema digest, and the published v0.38.7 tag unchanged.

## v0.38.7 — Operator Memory CLI

- Adds `python -m agent_mem_bridge memory {list,show,forget,revise}` subcommands so operators can inspect, view, tombstone-forget, and revise durable records directly from the terminal without launching an MCP client (#104).
- Leaves schema v12, exactly 17 public MCP tools, the tool-schema digest, and the published v0.38.6 tag unchanged.

## v0.38.6 — First-Run Bound Namespace Default, Lock File Permissions, and Documentation Polish

- `first-run` without `--namespace` reads the bound repository namespace resolved from the current checkout, and falls back to `project:demo` only when the checkout is unbound. An explicit `--namespace` still wins, and the rendered report names the namespace it read (#107).
- `RepositorySnapshotStore` tightens `bindings.lock` and its atomically written binding and snapshot JSON files to `0600` on POSIX (#107).
- Documents the difference between `backup`/`restore`, the derived `export` view, and `scripts/import_profile_memory.py`, and adds a two-machine, two-harness recipe on one HTTP authority (#94, #99).
- Refreshes the comparison record with basic-memory, Letta Code, the Cursor Memories removal, and Mem0 and Graphiti update semantics, and links companion-skill trigger moments from both READMEs (#92, #98, #100).
- Leaves schema v12, exactly 17 public MCP tools, the tool-schema digest, and the published v0.38.5 tag unchanged.

## v0.38.5 — First-Install Polish, Doctor Summary, and Record-Shape Guidance

- Tightens POSIX permissions (`0700`) on the bridge home and repository snapshot directories when `project init` or `RepositorySnapshotStore` writes snapshots or bindings, while keeping `peek_bindings()` and `plan_project_init()` read-only (#103).
- Updates the bilingual README install blocks to a runnable four-line sequence (`python3 -m venv .amb-venv`, `.amb-venv/bin/python -m pip install agent-memory-bridge==0.38.5`, `project init . --yes`, `doctor`) and documents `--yes` and `--dry-run` (#103).
- Adds `home: ...`, `database: ...`, and `memories stored: ...` to `doctor` human output, counting durable `kind="memory"` rows while excluding signals and hidden learning candidates (#102).
- Updates `first-run` templates and README store guidance to use `record_type: decision` and `record_type: constraint` so stored examples appear in `explore` and `inspect` (#102).
- Adds root `server.json` and the `mcp-name` marker for the Official MCP Registry (`io.github.zzhang82/agent-memory-bridge`).
- Leaves schema v12, exactly 17 public MCP tools, the tool-schema digest, and the published v0.38.4 tag unchanged.

## v0.38.4 — Gateway Memory Ownership

- In gateway RBAC mode, a non-admin principal may `annotate` or `revise` a memory only when its stored actor equals that principal's ID.
- An admin may still `annotate` or `revise` another principal's memory. A memory with an empty stored actor is refused for a non-admin.
- `store`, local stdio, and the static single-token profile remain unrestricted. No proposer role or review-staging path is added.
- Leaves schema v12, exactly 17 public MCP tools, the tool-schema digest, and the published v0.38.3 tag unchanged.

## v0.38.3 — Recall Lifecycle, Recheck Confirmation, and Record-Type Scope

- Default recall suppresses a memory targeted by a current `supersedes` or `contradicts` relation. `eligibility="historical"` still returns it. Ranking is unchanged.
- Repository-dependency recheck reports `unknown` when a declared path has uncommitted changes. An annotation tag `confirmed_against:<commit>` records a confirmation without revising the decision content.
- An optional `allowed_record_types` field on an HTTP gateway principal limits `store`, `annotate`, and `revise`. Omitting it leaves current role and namespace behavior unchanged. Stdio and the static single-token profile stay unrestricted.
- Leaves schema v12, exactly 17 public MCP tools, the tool-schema digest, and the published v0.38.2 tag unchanged.

## v0.38.2 — Gateway Contract Wording

- Qualifies current trust and deployment wording so the static single-token profile and optional gateway/RBAC deployment are not described by one unqualified token statement.
- Documents the serialized audit fields and statuses, including `tool_error` and `unknown_truncated`, and states that omitted content fields are not a general redaction guarantee.
- Adds consistency tests for the documented role allowlists and serialized audit contract.
- Leaves schema v12, exactly 17 public MCP tools, the tool-schema digest, runtime behavior, and the published v0.38.1 tag unchanged.

## v0.38.1 — Documentation Accuracy and Evidence Hygiene

- Aligns descriptions of the optional Streamable HTTP gateway with observed implementation boundaries: per-client tokens, four roles, namespace limits, principal-bound actors, and structured JSONL audit records for completed or handled requests.
- Removes unqualified latency, lock-contention, compatibility, and identity-spoofing claims from maintained documentation without expanding runtime features.
- Generalizes historical NAS-specific upgrade language while preserving approval boundaries and the frozen v0.34 E9 migration acceptance definition.
- Retains the historical v0.34 failed content-validation observation (`invalid_metadata_value_count=339`) as evidence, not as a current production-state claim.
- Leaves schema v12, exactly 17 public MCP tools, the tool-schema digest, and the no-automatic-learning boundary unchanged.

## v0.38.0 — Optional HTTP gateway: per-client tokens, roles and audit logging

- Introduces the optional HTTP gateway (`src/agent_mem_bridge/gateway/`) as an ASGI layer for Streamable HTTP deployments.
- Implements per-client Bearer authentication with SHA-256 token hashing and constant-time matching (`secrets.compare_digest`).
- Implements role-based access control across 4 roles (`admin`, `writer`, `reader`, `orchestrator`) over the 17 frozen public MCP tools.
- Enforces namespace limits with wildcard and literal matching (`project:*`, `domain:*`, `*`, exact), preventing cross-namespace access.
- In gateway RBAC mode, the gateway overrides the top-level `actor` for `store`, `annotate` and `revise`, and `provenance.actor` for `feedback`, with the caller's verified `principal_id`.
- Implements per-principal in-memory rate limiting.
- Implements structured single-line JSONL audit streaming, kept separate from the SQLite database.
- Preserves schema v12, exactly 17 public MCP tools, and the tool-schema digest. Local stdio is unchanged: it does not go through the gateway and needs no token configuration.

## v0.37.0 — Documentation Stabilization & Adoption Simplification

- Re-anchors `docs/PRODUCTION-STATUS.md` as the single canonical source of truth for checked-in current-source facts.
- Unifies the 4-tier data lifecycle architecture in `docs/ARCHITECTURE.md` (Durable Authority, Derived Views, Transient Data, Historical Evidence).
- Adds standardized MCP host configuration recipes in `docs/INTEGRATIONS.md` for Cursor, Claude Code, OpenCode, and uvx serve.
- Documents standardized cross-platform onboarding diagnostics (`doctor` and `verify`) with verified exit codes.
- Keeps schema v12, exactly 17 public MCP tools, and the public tool-schema digest unchanged.

## v0.36.1 — Structure Over Prose & Memory Hygiene

- Establishes the **Structure Over Prose** principle: mechanical errors belong in deterministic AST tooling (linters, type guards, tests), not prompt prose in memory.
- Adds the **3-Question Ingestion Filter** (`docs/MEMORY-HYGIENE.md`) to guide agents on when to configure linters/types vs when to store durable memory in AMB.
- Updates Memory Taxonomy and bilingual READMEs to clarify boundaries between code/environment (the WHAT) and AMB durable memory (the WHY).
- Cleans up legacy framework references in the authority contract and coordinates anti-pollution redlines with the companion `Agent-Memory-Skills` repository.
- Keeps schema v12, exactly 17 public MCP tools, and the public tool-schema digest unchanged.

## v0.36.0 — Core Boundary Cleanup

- Removes Codex, OpenCode, and other named-client adapters from AMB Core. Plain MCP remains the install and use path.
- Removes the `setup` and `config` commands. `lifecycle-hook` keeps a host-neutral input and does not certify a coding client.
- Stops discovering `~/.codex/mem-bridge`. The default home is `~/.local/share/agent-memory-bridge`; an existing directory stays put unless `AGENT_MEMORY_BRIDGE_HOME` points at it or the operator copies it.
- Keeps schema v12, exactly 17 public MCP tools, and the public tool-schema digest. Tag `v0.35.0` retains the historical client notes and Codex Stop trial.

## v0.35.0 — Governed Lifecycle Activation

- Resolves governed project/worktree scope through the existing confirmed namespace binding; hooks do not invent scope or persist a new authority.
- Adds opt-in lifecycle activation with bounded material-history recall, deterministic skip controls, stale/live repository reconciliation, exact-repeat suppression and derived compaction continuity. Plain MCP remains independent of hooks.
- Captures one already structured visible Codex Stop artifact as a hidden `needs_review` candidate in the local authority; no transcript/hidden-reasoning persistence or automatic durable promotion.
- Routes configured remote lifecycle recall exclusively to HTTP authority, distinguishing successful `no_hit` from `error` without local SQLite fallback. Remote write capture remains blocked.
- Freezes live lifecycle measurement, cases, expected decisions and grader. Historical Luna 3/10, rejected pilot and intermediate 8/10 results remain intact.
- Records matched Codex CLI 0.160.0 / `gpt-6-luna` / remote-loopback / invocation-inline activation at **10/10**, followed by canonical source/report/receipt verification. OpenCode prompt activation remains bounded `NOT_RUN`/pending; this is rule-based reference-configuration evidence, not general language/host certification.
- Keeps schema v12, exactly 17 public MCP tools, the public tool-schema digest and existing authority boundaries unchanged.

See the [lifecycle release contract](docs/evidence/v0.35.0-lifecycle/CONTRACT.md).

## v0.34.1 — Filesystem Portability Patch

- Keeps local-filesystem deployment guards fail-closed on Windows and Python 3.13.
- Windows no longer calls missing POSIX `os.major`/`os.minor` helpers; known NFS/CIFS/SMB/SSHFS classifications stay rejected.
- Symlink resolution loops classify as `unknown` instead of walking to a seemingly local ancestor.
- Schema remains v12. The public MCP surface remains exactly 17 tools. There is no automatic learning and no MCP tool #18.

## v0.34.0 — Remote Authority Deployment

- Optional SDK Streamable HTTP deployment reuses the same 17 tools and schema v12; stdio remains the default.
- Adds local-filesystem deployment guards and read-only HTTP doctor/verify probes.
- Container and migration acceptance are release gates, including replacement persistence, explicit epoch handling, and rollback on copies.
- Release workflows bind package and container artifacts to the immutable release source. Upgrading an existing deployment remains a separate operator step.

See the [frozen release contract](docs/evidence/v0.34.0-remote-authority/CONTRACT.md).

## v0.33.0 — Operationalization

- Makes the fresh-session first win explicit: store one real project decision over stdio, close the first process/session, and recall the same decision and reason from a fresh one.
- Makes Python MCP SDK compatibility policy `mcp>=2.0.0,<3`, with floor and latest-supported 2.x jobs feeding the stable `CI success` gate.
- Adds bounded 20-writer/100-cycle MCP reliability proof to the compatibility lanes.
- Preserves legacy Python MCP client and TypeScript MCP client interoperability checks.
- Documents one canonical SQLite/WAL authority host plus a remote adapter; network-shared WAL remains rejected and PostgreSQL remains deferred.
- Distinguishes committed-but-unacknowledged writes from SQLite transaction atomicity in the multi-machine failure model.
- Narrows public validation error handling so unexpected internal `ValueError`s are not blindly exposed as model-correctable `ToolError` text.
- Makes the Windows first-win liveness check non-destructive with `OpenProcess(SYNCHRONIZE)` plus `WaitForSingleObject(handle, 0)`; POSIX retains `os.kill(pid, 0)`.
- Keeps durable schema v12, exactly 17 public MCP tools, the frozen public tool-schema digest, and no automatic learning.

See [MCP compatibility](docs/MCP-2026-COMPATIBILITY.md), and [cross-machine authority ADR](docs/adr/0001-cross-machine-authority.md).

## v0.32.2 — Governed Project Memory

- Repositions the public product story around turning scattered project context into governed memory across sessions, tools, and time.
- Frames AMB as project memory rather than only codebase memory while preserving the repository as the normal software-project baseline.
- Replaces the README hero with a visual story of fragmented session/tool context flowing into governed AMB memory and back into future sessions.
- Makes package installation and MCP client registration explicitly separate onboarding steps.
- Documents safe per-client `setup` preview/apply behavior and the requirement that clients sharing memory point at the same persistent `AGENT_MEMORY_BRIDGE_HOME`.
- Keeps English and Simplified Chinese README positioning aligned.
- Keeps runtime behavior, schema v12, the frozen 17-tool MCP surface, public tool-schema digest, and existing authority boundaries unchanged.

See [Production Status](docs/PRODUCTION-STATUS.md) for current-source facts.

## v0.32.1 — PyPI Distribution

- Makes `pip install agent-memory-bridge==0.32.1` the normal release install route.
- Adds release-triggered, tokenless PyPI publication through GitHub OIDC and PyPI Trusted Publishing.
- Keeps exact source checkout installation available for development and audit work.
- Preserves schema v12, the 17-tool public MCP surface, the frozen public tool-schema digest, Project Learning behavior, and existing authority boundaries.
- Retains v0.32.0 release notes as historical evidence, including its then-correct statement that no PyPI route existed.

See [Production Status](docs/PRODUCTION-STATUS.md) for current-source facts.

## v0.32.0 — Project Learning UX

### Human-first Project Knowledge

- Default Explore presents repository **CODE / WHAT** separately from governed
  **CONVERSATION / WHY**.
- Explicit decisions and constraints include their recorded reasons.
- Default output uses progressive disclosure instead of authority and graph jargon;
  the detailed audit graph remains available through technical mode.
- `knowledge-explorer-v1` JSON remains deterministic and compatible.

### Project Init

- Adds nested `project init [path]` with deterministic local repository detection,
  namespace suggestion, explicit confirmation, optional namespace override,
  `--yes`, and zero-write `--dry-run`.
- Revalidates repository identity, checkout eligibility, and bindings after
  confirmation; dirty and conflicting states fail closed.
- Reuses the existing derived repository WHAT bootstrap and immediately renders
  Human-first Explore.
- Repeat init refreshes repository WHAT without modifying existing project WHY.

### Authority / Safety

- Repository WHAT remains derived and rebuildable; project WHY remains governed
  durable memory.
- Project Init writes no WHY, performs no automatic learning, and never silently
  rebinds a namespace or creates a new authority lane.

### Compatibility

- Durable schema remains v12 and the public MCP surface remains 17 tools.
- Explorer remains CLI-only; the public tool-schema digest is unchanged.

| Historical period | Capability milestone | Material change and trust boundary | Durable references |
|---|---|---|---|
| v0.5–v0.6 | **Persistent Memory, Signals, and Measurable Retrieval** | AMB established local durable engineering memory alongside a distinct signal lifecycle, then added benchmark and calibration discipline. Classifier assistance remained controlled rather than becoming automatic authority. | [Benchmark and proof overview](benchmark/README.md), [Authority Contract](docs/AUTHORITY-CONTRACT.md) |
| v0.9–v0.11 | **Applicable and Governed Task Memory** | Memory evolved from broadly retrievable records to relation-aware task assembly and governed procedures. Superseded, contradicted, expired, unsafe, or inapplicable guidance could be suppressed before task context was assembled. | [Context Assembly](docs/CONTEXT-ASSEMBLY.md), [task-memory and procedure benchmarks](benchmark/README.md#task-memory-packet-benchmark) |
| v0.13–v0.18 | **Controlled Coordination, Learning, and Human Review** | Signal contention semantics became explicit; learning candidates were staged behind policy and review; review queue, workflow, and Task Brief reports remained read-only/operator-facing rather than autonomous writeback. | [Signal contention benchmark](benchmark/README.md#signal-contention-benchmark), [Authority Contract](docs/AUTHORITY-CONTRACT.md) |
| v0.19–v0.20 | **Reproducible Adoption Proofs** | AMB added fixed-denominator adoption evidence and a clean-room local stdio proof while keeping configuration writes manual and product surface stable. | [v0.20 clean-room proof](docs/v0.20-clean-room-proof.md), [adoption proof artifacts](benchmark/README.md#planning-manifests) |
| v0.21–v0.22 | **Governed Memory Evolution and Cross-Client Evidence** | AMB made stored guidance more conservative under deletion, supersession, premise, and domain changes, then added a sanitized declared-provenance cross-client activation receipt. Neither capability asserted authenticated identity or automatic memory mutation. | [Governed-change report](benchmark/latest-v0.21-governed-change-report.json), [Client Provenance](docs/CLIENT-PROVENANCE.md), [Trust Boundary](docs/TRUST-BOUNDARY.md) |
| v0.23–v0.25 | **Reliability, Retrieval Integrity, and Shadow Feedback** | The local store and derived retrieval path gained stronger migration, service, exact-identity, receipt, and feedback integrity. Feedback became auditable shadow evidence, not a ranking, policy, or memory-mutation control channel. | [Trust Boundary](docs/TRUST-BOUNDARY.md), [Architecture](docs/ARCHITECTURE.md), [retrieval and feedback tests](tests/test_v0250_retrieval_capabilities.py) |
| v0.26 | **Dual-Era Local Stdio Compatibility** | Modern `server/discover` and legacy `initialize` interoperability were proven over local stdio with explicit cache and declared-provenance boundaries. | [MCP 2026 compatibility](docs/MCP-2026-COMPATIBILITY.md) |
| v0.27.0–v0.27.2 | **Episode Authority, Verification, and Continuity** | AMB introduced durable run/work-item/event/artifact/outcome authority, governed-v2 verification receipts, and watcher continuity. Projections and downstream learning/consolidation effects remained shadow-only. | [Closed-Loop Episode Authority](docs/CLOSED-LOOP-EPISODE.md),  |
| v0.27.3–v0.27.4 | **Authority Closure and Dynamic State** | Credit/consolidation evidence was constrained by current outcome and feedback heads; Dynamic State introduced a separate exact-key mutable state authority with version, database-epoch, idempotency, and rebuild boundaries. | [Run Consolidation](docs/RUN-CONSOLIDATION.md),  |
| v0.28.0 source/release line | **Governed Memory, Safe Setup, and Inspectable Evidence** | The v0.28.0 product line includes lifecycle-governed recall/context linkage, safe setup preview/apply/rollback, the first useful memory loop, runtime/evidence package separation, and the read-only task-centric `inspect` evidence surface. It keeps feedback shadow-only and makes no claim of autonomous learning, ranking adaptation, productivity improvement, causal success, or external adoption. | [Architecture](docs/ARCHITECTURE.md), [Context Assembly](docs/CONTEXT-ASSEMBLY.md), [Closed-Loop Episode Authority](docs/CLOSED-LOOP-EPISODE.md) |
| v0.29.0 source/release line | **Deterministic Repository Bootstrap** | The v0.29.0 source/release line adds `bootstrap-repo <path>`: local deterministic bounded extraction with clean-Git exact commit binding, fail-closed dirty/status-unavailable behavior, source-path provenance, and explicit secret/binary/oversized/symlink boundaries. Derived repository knowledge remains separate from durable memory, with no automatic promotion. | [Architecture](docs/ARCHITECTURE.md), [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.30.0 source/release line | **Project Knowledge Activation** | Persistent derived repository snapshots, explicit namespace binding, clone/worktree-isolated local source identity, clean-HEAD eligibility and stale fail-closed semantics, bounded repository WHAT in existing MCP recall, structural separation from governed durable WHY, inspect provenance, and real DSH/OpenCode session-level evidence. | [Project Knowledge Activation](docs/PROJECT-KNOWLEDGE-ACTIVATION.md), [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.31.0 source/release line | **Knowledge Explorer / Derived Project Graph** | A local read-only project projection with explicit authority labels, namespace-to-repository binding, eligible durable decision/constraint projection, and bounded direct relation-target resolution. It creates no new durable authority. | [Knowledge Explorer](docs/KNOWLEDGE-EXPLORER.md), [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.31.1 source/release line | **Project WHY Alignment** | Explicit `record_type: decision` and `record_type: constraint` records are first-class governed task-memory lanes consumed by Inspect and the Context Compiler. Project Learning onboarding is connect → bootstrap WHAT → teach WHY → fresh session → Inspect + Explore. No automatic learning, no new MCP tools, and no schema migration. | [Production Status](docs/PRODUCTION-STATUS.md), [Knowledge Explorer](docs/KNOWLEDGE-EXPLORER.md) |
| v0.32.0 source/release line | **Project Learning UX** | Human-first Explore separates CODE / WHAT from CONVERSATION / WHY, while `project init` provides explicit, fail-closed onboarding and refreshes derived WHAT without modifying governed WHY. | [Production Status](docs/PRODUCTION-STATUS.md), [Knowledge Explorer](docs/KNOWLEDGE-EXPLORER.md) |
| v0.32.1 source/release line | **PyPI Distribution** | The release line adds a PyPI install path and release-triggered Trusted Publishing without changing runtime behavior, schema, public MCP surface, or authority boundaries. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.32.2 source/release line | **Governed Project Memory** | Repositions AMB around governed project memory, synchronizes the new hero and bilingual README story, and makes install-versus-client-registration boundaries explicit without changing runtime behavior or authority. | [Production Status](docs/PRODUCTION-STATUS.md), [Integrations](docs/INTEGRATIONS.md) |
| v0.33.0 source/release line | **Operationalization** | Fresh-session first-win evidence, MCP 2.x floor/latest gates, cross-platform liveness semantics, public/internal error separation, and single-authority multi-machine guidance strengthen release and operational confidence without expanding durable authority. | [MCP compatibility](docs/MCP-2026-COMPATIBILITY.md) |
| v0.45.2 source/release line | **Supersedes and Contradicts Inside One Namespace** | `supersedes` and `contradicts` take effect only inside one namespace, except in `memory show <id> --url`, and `db-health` counts the distinct pairs of source and target across namespaces. Schema v12, 13 default tools and the tool-schema digest stay unchanged. | [v0.45.2 announcement](docs/v0.45.2-announcement.md) |
| v0.45.1 source/release line | **New README and Install Guides** | A README around the decision record that agents keep (#191), links that work on PyPI, install guides for agents that match how decisions are saved, and when each client shows the postmortem reminder (#192). No change in behavior. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.45.0 source/release line | **Memory Upkeep, Open Items and Postmortems** | `consolidate` and `memory trail` (#162), postmortems (#163), a skill register (#164) and open items (#165), with a daily report; `scan`, `decisions import` and the session-start reminder name rule files that still state a replaced decision (#179). Schema v12, 13 default tools and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.44.1 source/release line | **First-Run Fixes and Worktrees** | A worktree shares its main checkout's namespace (#158); OpenCode reminders reach the agent (#159); `memory` commands read the namespace agents store in, `triggers test` fails when nothing is installed, `memory forget --dry-run`, and a comparison with Trail-Code and Claude Code's own memory (#160). Schema v12, 13 default tools and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.44.0 source/release line | **Bundled Skills and One Default Namespace** | The `amb` and `amb-connect` skills ship with the plugin, with server instructions and an update tip (#155); reminders, skills and `decisions` commands share one default namespace, and `browse` leaves out replaced records (#156). Schema v12, 13 default tools and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.43.0 source/release line | **Rules Scan, Better Recall, and Public Benchmarks** | `agent-memory-bridge scan` checks agent rules files against the repo (#148); sentence-query ranking and Porter stemming raise LoCoMo evidence hit@10 from 53.4% to 71.2% (#146, #149); decision-recall benchmark and the Mem0 side-by-side guide (#151); MCP SDK 2.4 digest compatibility (#147). Schema v12 and 13 default tools stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.42.0 source/release line | **Store Without Asking, Smaller Tool Surface** | Trigger hooks store stated decisions at once and ask only on a conflict, and the plugin's Stop hook is removed (#137); run-ledger tools are opt-in, 13 tools by default (#139); removal of migration tooling, old announcements, write-side capture and unused files (#136, #138, #140). Schema v12 stays unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.41.0 source/release line | **Decision Import and Pull Request Decision Check** | `decisions import` from rules files and ADRs (#132), `applies_to` / `forbids` paths with `decisions export` and `decisions check` plus a GitHub Action that comments on pull requests (#133), and removal of the uncalled Context Compiler (#134). Schema v12, exactly 17 tools, and the tool-schema digest stay unchanged. | [Decision check](docs/DECISION-CHECK.md) |
| v0.40.0 source/release line | **Claude Code Plugin, OpenCode Triggers, and uvx-Safe Connect** | Claude Code plugin install (#128), OpenCode trigger plugin and a 6×6 trigger matrix (#125, #130), `uvx`-safe `connect` and `triggers install` (#127), README rewrite (#126), and dead-code removal (#129). Schema v12, exactly 17 tools, and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.39.1 source/release line | **Connector, Trigger, and Operator CLI Fixes** | Operator `memory list` hides superseded records by default, `--include-superseded` annotates them, and `first-run` titles plus the TITLE column use claim text (#115). `triggers install` keeps a venv symlink and `triggers test --scope` reports the checked command under `--json`; `connect` guards `--token-file` and `--force` and rewrites Codex TOML safely (#116). `compile-index`, `lifecycle-hook`, `memory show`, `triggers install` path output, and the onboarding docs match the operator behavior (#117). Schema v12, exactly 17 tools, and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.39.0 source/release line | **Plain-Words Pass, Verified Client Connectors, and Per-Client Triggers** | Human-first feature framing in README, code-reader glossary (`docs/GLOSSARY.md`), 5 verified client connectors (`connect`) with 3-tier checks and cross-client bridge proof, and packaged per-client triggers (`triggers`, `trigger-hook`) with an honest 6×5 capability matrix. Schema v12, exactly 17 tools, and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md), [Glossary](docs/GLOSSARY.md) |
| v0.38.10 source/release line | **Session Index Compiler and Operator Log Audit** | Adds session index compiler (`compile-index`, #96), operator log audit (`audit-logs`, #97), and CI test formatting fixes. Schema v12, exactly 17 tools, and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.38.9 source/release line | **Reviewable Offline Memory Audit and Windows WAL Checkpoint Stability** | Adds offline memory audit (`memory audit`/`audit-memory`, #95) and fixes Windows WAL checkpoint CI test stability. Schema v12, exactly 17 tools, and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.38.8 source/release line | **Live Repo Claim Drift, Remote Operator Memory CLI, and Hero Walkthrough** | Surfaces stored claim vs live repo divergence with revise suggestion during recall (#93), adds `--url`/`--token-file` remote support to operator memory CLI subcommands, and adds README hero loop walkthrough (#101, #105). Schema v12, exactly 17 tools, and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.38.7 source/release line | **Operator Memory CLI** | `memory {list,show,forget,revise}` subcommands allow terminal-level inspection, display, tombstone-forgetting, and revision without an active MCP agent. Schema v12, exactly 17 tools, and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.38.6 source/release line | **First-Run Bound Namespace Default, Lock File Permissions, and Documentation Polish** | `first-run` defaults to the bound repository namespace, repository binding files tighten to `0600` on POSIX, and the public docs cover portability, a two-machine HTTP recipe, and a refreshed comparison record. Schema v12, exactly 17 tools, and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.38.5 source/release line | **First-Install Polish, Doctor Summary, and Record-Shape Guidance** | Tightens POSIX bridge-home and repository directory permissions during `project init`, adds home/database/memories-stored summary lines to `doctor`, aligns `first-run` and README store examples with `record_type: decision` / `constraint`, and adds Official MCP Registry `server.json` metadata. Schema v12, exactly 17 tools, and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.38.4 source/release line | **Gateway Memory Ownership** | Gateway RBAC limits non-admin annotate and revise operations to the stored actor, while admin corrections remain allowed. Schema v12, exactly 17 tools, and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.38.3 source/release line | **Recall Lifecycle, Recheck Confirmation, and Record-Type Scope** | Default recall hides current supersession and contradiction targets, repository recheck records confirmation and dirty state, and gateway principals can optionally limit record types. Schema v12, exactly 17 tools, and the tool-schema digest stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.38.2 source/release line | **Gateway Contract Wording** | Documentation, consistency tests, and release-identity metadata that separate the static bearer profile from gateway/RBAC limits and document the serialized audit contract. No runtime, schema, or public MCP tool change. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.38.1 source/release line | **Documentation Accuracy and Evidence Hygiene** | Documentation-only refinement of the HTTP gateway's supported claims and historical migration wording, retaining the frozen v0.34 E9 criterion and failed validation observation. No memory/gateway behavior, schema, or public MCP tool change. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.38.0 source/release line | **Optional HTTP gateway: per-client tokens, roles and audit logging** | Optional gateway on Streamable HTTP transport: per-client Bearer tokens, 4 roles, namespace limits, actor binding to the verified principal, and structured JSONL audit lines. Schema v12 and exactly 17 tools stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md), [Integrations](docs/INTEGRATIONS.md) |
| v0.37.0 source/release line | **Documentation Stabilization & Adoption Simplification** | Formalizes documentation convergence with PRODUCTION-STATUS.md as single source of truth and standardizes host integration recipes. Schema v12 and exactly 17 tools stay unchanged. | [Production Status](docs/PRODUCTION-STATUS.md), [Integrations](docs/INTEGRATIONS.md) |
| v0.36.1 source/release line | **Structure Over Prose & Memory Hygiene** | Formalizes anti-pollution memory hygiene, the Structure Over Prose principle, and the 3-question ingestion filter. Schema v12 and exactly 17 tools stay unchanged. | [Memory Hygiene](docs/MEMORY-HYGIENE.md), [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.36.0 source/release line | **Core Boundary Cleanup** | Named-client adapters, `setup`, and `config` leave AMB Core. Default home discovery no longer uses `~/.codex/mem-bridge`. Schema v12 and exactly 17 tools stay unchanged. Upgrading an existing deployment remains a separate step. | [Production Status](docs/PRODUCTION-STATUS.md) |
| v0.35.0 source/release line | **Governed Lifecycle Activation** | Governed scope, optional lifecycle recall, bounded Stop review-candidate capture, exclusive remote recall authority and matched Codex Luna 10/10 evidence; plain MCP, schema v12 and 17 tools remain unchanged. | [Lifecycle release contract](docs/evidence/v0.35.0-lifecycle/CONTRACT.md) |
| v0.34.1 source/release line | **Filesystem Portability Patch** | Fail-closed Windows and symlink-loop filesystem classification on the v0.34 remote-authority line, preserving schema v12 and exactly 17 tools. | [Remote deployment](docs/REMOTE-DEPLOYMENT.md) |
| v0.34.0 source/release line | **Remote Authority Deployment** | Optional SDK Streamable HTTP, local-filesystem deployment guards, official container path, and HTTP doctor/verify preserve schema v12 and exactly 17 tools. Upgrading an existing deployment remains a separate operator step. | [Remote deployment](docs/REMOTE-DEPLOYMENT.md), [Remote migration](docs/REMOTE-MIGRATION.md) |

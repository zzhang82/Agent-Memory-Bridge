# Production Status

This page is the canonical reference for **checked-in current-source facts**: implementation version, public surface, capability boundaries, and validated source evidence. It deliberately does not snapshot the moving `main` commit, latest live CI result, latest published GitHub Release, or live PyPI availability. Consult [GitHub Actions](https://github.com/zzhang82/Agent-Memory-Bridge/actions), [GitHub Releases](https://github.com/zzhang82/Agent-Memory-Bridge/releases), and PyPI for those live repository and distribution states. Proof artifacts remain evidence, but they are not the current-source status record.

## Current Source Status

| Field | Current fact |
|---|---|
| Package/source version | `0.45.2` |
| Durable schema | v12 |
| Public MCP surface | 13 public MCP tools by default; 17 with the opt-in run ledger (`AGENT_MEMORY_BRIDGE_RUN_LEDGER=1`) |
| Public tool-schema digest | `ebdd210df03076f92628db9ecdb8cb5e8e2f75f9cdb1f7aa56b70498c8870779` (run ledger on: `5e56d0a32d9dcda09d5ee3cc412647af0fd2156413afd31fc9f96579429704c6`) |
| Runtime model | Default local stdio and optional standard Streamable HTTP over one host-local SQLite/WAL authority; FTS5 and optional embeddings are derived indexes |

Current source test collection: `1635 tests`

Default local home is `~/.local/share/agent-memory-bridge`. Current source does not discover `~/.codex/mem-bridge`. Set `AGENT_MEMORY_BRIDGE_HOME` to keep the old directory, or copy it to the neutral home. AMB does not migrate or delete it.

> A tag is not a GitHub Release, and live CI or package-index state is not host certification, a distribution guarantee, or a productivity result. Installation guidance retains explicit publication and source-checkout gates.

## Distribution Status

The `0.32.1` source line introduced the release-side contract for PyPI distribution. Current source `0.45.2` uses the same publication route: a published GitHub Release whose tag matches `v<project.version>` can build and verify distributions, then publish through PyPI Trusted Publishing with GitHub OIDC. No PyPI API token is stored in the repository workflow. The container workflow builds and tests the immutable release-event SHA before GHCR publication. Live package/image availability is external state and is not asserted by this checked-in document.

The `0.45.2` source line applies `supersedes` and `contradicts` only inside one namespace. Such a line that names a record elsewhere is kept as text, and `db-health` counts the distinct pairs of source and target across namespaces and names the first 20. `memory show <id> --url`, asked in the namespace of the linking record, still shows the id as replaced. In Claude Code, AMB's own reads count for the reminders when they worked. A hook whose start command ends with an error no longer blocks the prompt or the edit, on Windows for Claude Code only (#194). `triggers install` keeps your own commands in a hook group that also has an older AMB command. A command that contains `trigger-hook --client <client>`, such as your own wrapper around it, counts as AMB's and is replaced. Schema remains v12, the public MCP surface remains 13 tools by default, and the tool-schema digest is unchanged. Existing data is not migrated or deleted.

The `0.45.1` source line changes documentation: a new README in both languages (#191), when each client shows the postmortem reminder (#192), and install guides for agents that match how decisions are saved. Two help texts of `postmortem` change, and nothing else in the package does. Schema remains v12, the public MCP surface remains 13 tools by default, and the tool-schema digest is unchanged. Existing data is not migrated or deleted.

The `0.45.0` source line adds `consolidate`, a report of copies, disagreements and trust that archives copies only when asked, and `memory trail` (#162); numbered postmortems with a Markdown import and export (#163); a skill register (#164); and open items that close only with evidence and a check by someone else (#165). A running server writes the consolidation report once a day. `scan`, `decisions import` and the session-start reminder name rule files that still state a replaced decision (#179). Schema remains v12, the public MCP surface remains 13 tools by default, and the tool-schema digest is unchanged. Existing data is not migrated or deleted.

The `0.44.1` source line gives a Git worktree the namespace of its main checkout (#158); makes the OpenCode reminders reach the agent and count thrown tool errors (#159); reads the same default namespace in the `memory` commands, `compile-index`, `audit-logs` and `first-run` as the reminders do, fails `triggers test` when nothing is installed, adds `memory forget --dry-run`, names the successor of a replaced record over `--url`, and compares AMB with Trail-Code and Claude Code's own memory (#160). Schema remains v12, the public MCP surface remains 13 tools by default, and the tool-schema digest is unchanged. Existing data is not migrated or deleted.

The `0.44.0` source line moves the `amb` and `amb-connect` skills into the Claude Code plugin (`plugins/amb/skills`), adds MCP server instructions and an install or update tip for the skills after `connect` and `triggers install` (#155); gives trigger reminders, the skills, the server instructions and the `decisions` commands one default namespace, `project:<repository folder name>` as a slug; and leaves replaced records out of `browse`, as `recall` does (#156). Schema remains v12, the public MCP surface remains 13 tools by default, and the tool-schema digest is unchanged. Existing data is not migrated or deleted.

The `0.43.0` source line adds `agent-memory-bridge scan`, a read-only check of `CLAUDE.md`, `AGENTS.md`, Cursor and Copilot rules against the repository (#148); ranks sentence-length recall queries by fusing the bm25 order with the title rerank and drops function words from the full-text query (#146); switches the derived full-text index to SQLite's Porter stemmer, rebuilt once on open (#149); adds the LoCoMo evidence-retrieval and decision-recall benchmarks (#146, #151); and computes the tool-schema digest without Pydantic `title` strings so it is the same on MCP Python SDK 2.0 through 2.4 (#147). Schema remains v12 and the public MCP surface stays 13 tools by default. Existing data is not migrated or deleted.

The `0.42.0` source line replaces the trigger hooks' end-of-turn confirmation with storing a stated decision at once and asking once only when it replaces or contradicts a current decision, and removes the Claude Code plugin's Stop hook (#137); makes the run-ledger tools opt-in through `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1`, so the default public MCP surface is 13 tools (#139); and removes the profile migration toolkit, old release announcements, lifecycle-hook write-side capture, and unused scripts and docs (#136, #138, #140). Schema remains v12. Existing data is not migrated or deleted.

The `0.41.0` source line adds `decisions import`, which previews rules from `CLAUDE.md`, `AGENTS.md` and ADRs with their `file:line` and saves only the picked ones (#132); `applies_to` and `forbids` path globs on decisions, `decisions export` to `.amb/decisions.md`, `decisions check`, and a composite GitHub Action at the repository root that reports forbidden or covered paths on pull requests (#133); and removes the uncalled Context Compiler modules (#134). Schema remains v12 and the public MCP surface remains exactly 17 tools. Existing data is not migrated or deleted.

The `0.40.0` source line ships AMB as a Claude Code plugin pinned to `uvx agent-memory-bridge@0.40.0` (#128), adds OpenCode to per-client triggers with `.opencode/plugins/amb-triggers.js` and a 6 moments × 6 clients matrix (#125, #130), makes `connect` and `triggers install` launch through `uvx` instead of writing uv's temporary cache Python when AMB runs under `uvx` (#127), rewrites the bilingual README around the stale-decision problem (#126), and removes uncalled code including the unused `semantic_scan_limit` setting (#129). Schema remains v12 and the public MCP surface remains exactly 17 tools. Existing data is not migrated or deleted. Upgrading an existing deployment remains a separate operator step.

The `0.39.1` source line changes `memory list` to omit superseded records by default, including after a successor is forgotten, adds `--include-superseded`, aligns remote `--url` listing with that default, breaks `first-run` titles and claim labels on word boundaries, and shows the claim instead of `record_type:` in the `memory list` TITLE column (#115). It also preserves a venv symlink in `triggers install`, checks the installed command with `triggers test --scope` and reports the checked command under `--json`, merges `connect codex` TOML while keeping backups and unchanged files, protects differing stdio and HTTP entries with `--force` (`existing_entry_requires_force`), notes a failed connection check, and guards `--url --token-file` with `--allow-project-token` plus redaction (#116). `compile-index` omits superseded records, labels claims, and enforces `--max-lines` and `--max-bytes` minimums and the byte ceiling; `lifecycle-hook` truncates on word boundaries and flags `needs_recheck`; `memory show` reports `Status: superseded` and suppresses `Offer Revise` in `Live Repo Drift`; `triggers install` path output lists each `file=` path and notes a dirty worktree; onboarding, README, and integration docs match (#117). Schema remains v12 and the public MCP surface remains exactly 17 tools.

The `0.39.0` source line delivers the plain-words pass across `README.md`, `README.zh-CN.md`, `Inspect`, and CLI `--help` with a code-reader glossary (`docs/GLOSSARY.md`), adds verified one-command client connectors (`connect`) with a three-tier connection check (`config_valid`, `server_spawn_verified`, `host_cli_verified` / `host_reload_required`) and cross-client bridge check (`connect --bridge-check`) for Claude Code, Cursor, Codex, Cline, and VS Code, and ships per-client workflow trigger reminders (`triggers` and `trigger-hook`) with an explicit 6×5 capability matrix. Schema remains v12 and the public MCP surface remains exactly 17 tools.

The `0.38.10` source line implements a size-capped session-start memory index compiler (`compile-index`, <=200 lines / <=25KB) as a pure derived projection (#96), adds an offline operator log audit command (`audit-logs`) to extract candidate gotchas into the review queue with zero transcript storage (#97), and strengthens test formatting for CI stability. Schema remains v12 and the public MCP surface remains exactly 17 tools.

The `0.38.9` source line adds a reviewable offline memory audit command (`memory audit` and `audit-memory`) for scanning durable memories against live repository checkouts and staging hidden `revise` candidates for drifted claims (#95), and fixes cross-platform Windows WAL checkpoint flakiness in the knowledge explorer test suite. Schema remains v12 and the public MCP surface remains exactly 17 tools.

The `0.38.8` source line surfaces stored claims alongside live repository state during recall when a record's declared commit or repo path drifts, providing stored claim, live content preview, diff summary, and revise suggestion (#93), and adds `--url` and `--token-file` remote support to the operator `memory` CLI subcommand group (`list`, `show`, `forget`, `revise`). Schema remains v12 and the public MCP surface remains exactly 17 tools.

The `0.38.7` source line adds the `memory` CLI subcommand group (`list`, `show`, `forget`, `revise`) for operator-driven terminal inspection, viewing, tombstone deletion, and revision of durable records without requiring an active MCP agent. Schema remains v12 and the public MCP surface remains exactly 17 tools.

The `0.38.6` source line makes `first-run` read the bound repository namespace by default, with `project:demo` only as the unbound fallback, tightens the repository binding lock and atomically written binding files to `0600` on POSIX, and refreshes the public documentation for portability, a two-machine two-harness HTTP recipe, and the comparison record. Schema remains v12 and the public MCP surface remains exactly 17 tools.

The `0.38.5` source line tightens POSIX bridge-home and repository directory permissions (`0700`) during `project init` and `RepositorySnapshotStore` writes while keeping `peek_bindings()` and `plan_project_init()` read-only, adds `home`, `database`, and `memories stored` summary lines to `doctor`, aligns `first-run` and README store examples with `record_type: decision` and `record_type: constraint`, and adds Official MCP Registry `server.json` metadata. Schema remains v12 and the public MCP surface remains exactly 17 tools.

The `0.38.4` source line adds a gateway ownership check. In gateway RBAC mode, a non-admin principal may `annotate` or `revise` a memory only when its stored actor equals that principal. An admin may change another principal's memory. A memory with an empty stored actor is refused for a non-admin. `store`, local stdio, and the static single-token profile remain unrestricted. Schema remains v12 and the public MCP surface remains exactly 17 tools.

The `0.38.3` source line adds three compatible behavior refinements. Default recall suppresses a memory that is the target of a current `supersedes` or `contradicts` relation; `eligibility="historical"` still returns it. Repository-dependency recheck treats a dirty declared path as `unknown`, and an annotation tag `confirmed_against:<commit>` can record a later confirmation without rewriting the decision. An optional gateway principal field, `allowed_record_types`, limits `store`, `annotate`, and `revise`; omitting it preserves the existing role and namespace behavior. Schema remains v12 and the public MCP surface remains exactly 17 tools.

The `0.38.2` source line qualifies the current trust wording for the static single-token profile and the optional gateway/RBAC deployment. It documents the serialized audit contract and role allowlists without changing gateway behavior.

The `0.38.1` source line publishes the documentation and evidence wording refinements merged in PR #82. It replaces absolute claims about gateway performance, authentication, and audit coverage with implementation-specific descriptions, retains a historical v0.34 migration validation failure without presenting it as current state, and keeps the frozen v0.34 E9 acceptance criterion intact. The release preparation changes version and distribution metadata only; it does not change memory or gateway request handling, schema v12, or the 17 public MCP tools. Existing deployment upgrades remain separate operator actions.

The `0.38.0` source line adds an optional gateway in front of Streamable HTTP: per-client tokens, four roles, namespace limits, actor binding to the verified principal, and structured JSONL audit lines. Schema remains v12 and the public MCP surface remains exactly 17 tools. Existing data is not migrated or deleted. Upgrading an existing deployment remains a separate operator step.

The `0.37.0` source line delivers repository documentation stabilization and adoption simplification: `docs/PRODUCTION-STATUS.md` is re-anchored as the sole canonical reference for checked-in source facts; the 4-tier data lifecycle architecture (Durable Authority, Derived Views, Transient Data, Historical Evidence) is unified; standardized MCP integration recipes are documented for Cursor, Claude Code, OpenCode, and uvx serve; cross-platform onboarding and remote diagnostics are documented. Schema remains v12 and the public MCP surface remains exactly 17 tools. Existing data is not migrated or deleted. Upgrading an existing deployment remains a separate operator step.

The `0.36.1` source line formalizes the Structure Over Prose principle, anti-pollution memory hygiene, and the 3-question ingestion filter. Schema remains v12 and the public MCP surface remains exactly 17 tools. Existing data is not migrated or deleted. Upgrading an existing deployment remains a separate operator step.

The `0.36.0` source line removes named-client harness adoption from AMB Core. It does not ship Codex or OpenCode adapters, the `setup` and `config` commands, or automatic discovery of `~/.codex/mem-bridge`. Schema remains v12 and the public MCP surface remains exactly 17 tools. Existing data is not migrated or deleted. Upgrading an existing deployment remains a separate operator step.

The historical `0.35.0` source line packaged Governed Lifecycle Activation: resolver-owned scope, optional host recall, bounded Stop review-candidate capture, configured remote recall authority, and a frozen live measurement contract. The [lifecycle release contract](evidence/v0.35.0-lifecycle/CONTRACT.md) binds completed evidence and its tested boundaries. The release identity/documentation changes do not add runtime behavior, schema, public tools, or automatic durable promotion.

The `0.34.1` release is a portability/reliability patch on that remote-authority line. It keeps filesystem classification fail-closed on Windows and symlink-resolution loops, without changing durable schema v12, the 17-tool public MCP surface, or the no-automatic-learning boundary.

The `0.34.0` release adds an optional official Streamable HTTP deployment surface, local-filesystem deployment guards, HTTP-aware doctor/verify, and a gated container publication path. It keeps durable schema v12, exactly 17 public MCP tools, and the no-automatic-learning boundary. Live package/image availability and upgrades of existing deployments remain external operator steps. The [frozen deployment contract](evidence/v0.34.0-remote-authority/CONTRACT.md) records the evaluation obligations for this line.

The `0.33.0` release operationalizes the existing product boundary: fresh-session first-win evidence, MCP 2.x floor/latest compatibility gates, cross-platform process-liveness validation, clearer public error semantics, and a documented single-authority multi-machine topology. It keeps durable schema v12, exactly 17 public MCP tools, and the no-automatic-learning boundary.

## Historical Tag Reference

The `v0.27.4` tag identifies the historical source snapshot `e8210cb204e501650a59876502a2028c7aae9afe`. This is a stable tag fact, not a claim about the checked-out `main` commit, current publication state, or live CI status.

The `v0.28.0` tag identifies the historical release merge snapshot `c6e3568a59852c5b589d6aba00b89ab580c228e6`. This is a stable historical release fact, not a claim about the current source head or current publication state.

## Implemented Capability Summary

### Optional host lifecycle activation

Current source includes an optional host hook, `lifecycle-hook`. It resolves the checkout through `project resolve` and may recall once from the selected local SQLite or configured Streamable HTTP authority. It is not loaded by plain MCP use, does not add a public tool, and does not write ordinary durable memory. An exact repeated prompt is suppressed; a reworded prompt can recall again. `AGENT_MEMORY_BRIDGE_AUTHORITY_URL` or `[deployment].authority_url` selects remote recall without opening or falling back to local SQLite. HTTP failures produce `error`, separately from successful `no_hit`; skipped events do not contact the authority. A missing local database is `unknown`, not an empty recall and not a claim that AMB is down. The old Codex Stop trial is historical: it used the historical host event shape and does not constitute acceptance of the current generic lifecycle-hook input, nor does it claim a new host trial.

The historical `plain_mcp_baseline` / `known-project-gotcha` FAIL remains separate from adapter evidence. The [2026-10-03 Codex live evaluation](../benchmark/lifecycle-activation-live-evaluation.md) completed all ten frozen v2 cases with invocation-inline hooks and an isolated loopback HTTP authority: 3 PASS, 7 FAIL, 0 INCONCLUSIVE. In that historical pre-repair run, required-recall coverage was 1/5 and false activation was 0/2. The opt-in `codex-repo-read-v1` measurement revision recognizes the stale-conflict trace's `rg` read and removes only its false `repo_evidence_missing` reason; the full-cohort re-score preserves the original verdicts and unchanged decision grader. The [sanitized evidence anchor](../benchmark/lifecycle-activation-codex-2026-10-03.anchor.json) preserves the full collection identity, all 40 private input digests and paired results in Git; re-scoring can pin those inputs with `--expected-anchor`. #50's measurement contract merged and closed with this honest product-failure baseline retained. Remote lifecycle HTTP integration tests alone are not live-host benchmark acceptance.

The #51 repair uses bounded rule-based activation, not general natural-language history detection. Its repaired Codex collector lived at `scripts/run_codex_lifecycle_activation_benchmark.py` on tag `v0.35.0`. Current Core does not ship that collector, render a Codex config, or certify a host. The original #50 measurement instrument remains byte-for-byte at `scripts/run_lifecycle_activation_benchmark.py` and `tools/evidence/lifecycle_activation.py` so the published result can still be checked. That instrument is historical evidence, not a current install path or CI gate. The earlier Sol/local/project-hook 10/10 remains historical supporting evidence on its own source bytes; it does not establish the matched Luna result or issue closure.

The [matched #51 evidence](evidence/issue-51-codex-matched/README.md) on repaired source `483c755e7299b96990b0a75f4363027c21138c47` records 10 PASS / 0 FAIL under Codex CLI 0.160.0 / `gpt-6-luna` / `adapter_enabled` / `remote_loopback` / `invocation_inline` / frozen v2. It uses the same `codex-repo-read-v1`, expected decisions, grader and timeout/isolation contract as the historical baseline. Required recall is 5/5, false activation 0/2, actual no-hit 1/1, unavailable discrimination 1/1, stale misuse 0 and unnecessary recall 0. Source-bound receipts preserve native callbacks, live stale reconciliation and unchanged durable-memory rows. The intermediate 8 PASS / 2 FAIL is retained; historical values absent from repository files are distinguished from independently verified current-state claims.

#51 merged as `db9923508cde457c4b3181d8861a4785fd5cc065` after exact-head review and 18 passing CI/package checks. [Canonical post-merge verification](https://github.com/zzhang82/Agent-Memory-Bridge/issues/51#issuecomment-5972120034) checked all 99 source hashes plus report/receipt identities and reproduced the published 10/10 report with the canonical grader and retained observations, without new model calls. #50 and #51 are closed/completed, and the canonical merge's [main CI](https://github.com/zzhang82/Agent-Memory-Bridge/actions/runs/37143745256) passed. Those product/canonical gates are complete; release-PR validation, release-merge tag binding, PyPI/GHCR publication and clean-install verification remain separate distribution gates.

### v0.34 remote authority deployment

V0.34 productizes optional remote deployment in the official package without expanding durable memory authority. Local stdio remains the default. The same 17-tool MCP server can serve standard Streamable HTTP. One host keeps SQLite/WAL on a verified local filesystem; remote clients call that authority instead of opening a network-mounted database. Official Docker/Compose artifacts use a non-root process, a host-local volume, and a readiness check that does not expose memory contents. `doctor`/`verify` can probe HTTP reachability without creating a local fallback writer. Replacing an existing deployment remains a separate operator step.

### v0.33 operationalization

V0.33 makes the existing AMB product easier to validate and operate without expanding its durable authority. The primary first-win proof is now a decision stored through one stdio process and recalled from a fresh stdio process against the same isolated home. The Python MCP SDK policy is `mcp>=2.0.0,<3`; floor and latest supported 2.x compatibility jobs feed the stable `CI success` aggregate gate. Windows process-liveness checks use `OpenProcess(SYNCHRONIZE)` plus `WaitForSingleObject(handle, 0)` rather than treating an open handle as liveness. Expected public validation failures remain model-correctable while unexpected internal `ValueError`s are kept off the public `ToolError` path. Multi-machine guidance keeps one canonical SQLite/WAL host and reaches it through an adapter rather than a network-shared WAL database; committed-but-unacknowledged writes are explicitly possible when a response is lost after commit.

### Governed Project Memory positioning and onboarding

V0.32.2 makes the existing product boundary easier to understand without changing runtime authority. Public positioning now describes AMB as governed project memory that carries useful context across sessions, tools, and time. The README and hero show fragmented project context converging into governed memory and being reused by future coding-agent sessions. Installation is explicitly separate from MCP client registration: each client must be connected, safe setup remains preview-first, and clients that should share memory must use the same persistent `AGENT_MEMORY_BRIDGE_HOME`.

### Project Knowledge Activation

V0.30 adds a persistent, bounded, rebuildable derived repository snapshot. Explicit namespace binding and canonical local Git roots isolate independent clones and worktrees; a clean HEAD is required for commit-bound eligibility, while dirty, stale, moved, or unavailable sources fail closed. The existing MCP `recall` response keeps selected repository WHAT in `repository_knowledge` and governed durable WHY in normal `items`; repository facts are never promoted into durable memory.

### Project Learning UX

V0.32.0 introduced the current Project Learning UX. Default Explore presents repository CODE / WHAT separately from governed CONVERSATION / WHY. `project init` is the preferred first-project path: it detects a local Git checkout, proposes a namespace, requires explicit confirmation, revalidates after confirmation, bootstraps derived repository WHAT, and shows Human-first Explore. Repeat init refreshes repository WHAT and leaves existing project WHY unchanged. This is not automatic learning and does not add an MCP tool.

Current source can also read that binding back. `project resolve [path]` returns the governed namespace for the current worktree when exactly one binding matches. It writes nothing: an unbound checkout stays `no_binding`, and conflicting or unreadable bindings fail closed as `ambiguous_binding`. A dirty or stale checkout can still be identified, while stored repository WHAT stays ineligible. Windows local origin paths that differ only by slash, drive-letter case, or a trailing `.git` share one logical remote identity; distinct local clones and linked worktrees stay distinct. This command is not an MCP tool.

### Project WHY Alignment

V0.31.1 made explicit project decisions and constraints first-class governed task-memory lanes. The same active WHY that recall can see reaches Task Memory, Inspect, and Knowledge Explorer. Revision, supersession, validity, lineage, and structured-metadata governance remain in force.

### Knowledge Explorer

V0.31 implements a local, read-only, bounded, deterministic, namespace-bound, rebuildable, provenance-bearing projection over existing project knowledge. Repository WHAT remains `derived_repository`; governed durable decision/constraint WHY remains `governed_durable_memory`; the namespace connector is `derived_projection`. Stale repository snapshots fail closed. The primary durable-memory raw scan is bounded at 500 rows, and relation targets use at most 100 unique IDs through direct same-namespace query-only lookup. Missing, existing-but-ineligible, and budget-exhausted targets are distinct diagnostics. Explorer adds no ranking, learning, writeback, graph database, or new MCP tool.

### Durable memory and governed recall

AMB stores local engineering memory, revisions, lifecycle state, relations, and coordination signals. Lifecycle-aware recall and governed task-memory assembly suppress ineligible, stale, superseded, unsafe, or otherwise governed-out guidance before it becomes task context. Memory records remain correctable through existing governed mutation paths.

### Dynamic State authority

Dynamic State is an internal exact-key release-state authority lane. It provides typed status transition, owner assignment, and restore commands; optimistic version and database-epoch guards; lifecycle idempotency; immutable accepted mutation and terminal request-outcome history; and a deterministically rebuildable state-head projection.

Dynamic State is separate from semantic memory, retrieval, ranking, embeddings, FTS, ordinary memory writes, and the MCP public tool surface.

### Context and episode evidence

Repository WHAT remains separate from durable WHY.

Run, event, outcome, artifact, and link rows are **durable episode authority**; projections and **downstream learning/consolidation effects are shadow-only**. Strong verification continues to depend on the existing governed episode and verification-receipt authority.

## Runtime and Data Boundaries

| Boundary | Current behavior |
|---|---|
| Durable authority | SQLite/WAL holds memory, state, run, work-item, event, artifact, outcome, and receipt authority under their existing contracts. |
| Derived views | Repository knowledge snapshots, FTS5, optional embedding sidecars, task-memory assembly, projections, and reports are rebuildable and non-authoritative. |
| Artifact privacy | Episode artifact metadata rejects inline body fields including `body`, `file_body`, and `fileBody`; receipt-shaped values are rejected before durable persistence. |
| Memory improvement | Feedback, utility, consolidation, and candidate evidence do not automatically change ranking, policy, prompts, durable memory, or procedures. |
| Public interface | The MCP tool surface (13 by default, 17 with the run ledger on) remains the public boundary; Dynamic State is an internal layer. |

## Validation Status

The checked-in validation contracts verify the source facts on this page. For the current remote workflow state, use [GitHub Actions](https://github.com/zzhang82/Agent-Memory-Bridge/actions); the repository also checks formatting and linting in its normal validation path.

<details>
<summary>Current source facts validated against checked-in snapshot reports</summary>

```text
question_count = 11
memory_expected_top1_accuracy = 1.0
memory_mrr = 1.0
file_scan_expected_top1_accuracy = 0.636
file_scan_mrr = 0.909

sample_count = 16
classifier_exact_match_rate = 0.875
fallback_exact_match_rate = 0.062
classifier_better_count = 13
fallback_better_count = 2
classifier_filtered_low_confidence_count = 2

case_count = 7
flat_case_pass_rate = 0.429
governed_case_pass_rate = 1.0
flat_blocked_procedure_leak_rate = 1.0
governed_blocked_procedure_leak_rate = 0.0
governed_governance_field_completeness = 1.0

signal_contention_case_count = 5
signal_contention_case_pass_rate = 1.0
unique_active_claim_rate = 1.0
duplicate_active_claim_count = 0
active_reclaim_block_rate = 1.0
stale_ack_blocked_rate = 1.0
stale_reclaim_success_rate = 1.0
pending_under_pressure_claim_rate = 1.0
initial_hard_expiry_cap_rate = 1.0

adversarial_case_count = 6
adversarial_task_count = 7
adversarial_governed_task_pass_rate = 1.0
adversarial_governed_blocked_record_leak_rate = 0.0

memory_evolution_case_count = 6
memory_evolution_task_count = 7
memory_evolution_governed_task_pass_rate = 1.0
memory_evolution_governed_blocked_record_leak_rate = 0.0
memory_evolution_governed_disposition_reason_hit_rate = 1.0

review_queue_item_count = 6
review_queue_actionable_count = 6
review_queue_hidden_lane_count = 2
review_queue_writeback_plan_count = 6
review_queue_no_auto_mutation = true
review_queue_public_mcp_surface_change = false
review_queue_item_type_count = 6

review_workflow_source_queue_item_count = 6
review_workflow_item_count = 6
review_workflow_manual_step_count = 27
review_workflow_requires_human_count = 6
review_workflow_auto_write_count = 0
review_workflow_no_auto_writeback = true
review_workflow_public_mcp_surface_change = false
review_workflow_item_type_count = 6

task_brief_used_count = 2
task_brief_ignored_count = 1
task_brief_needs_review_count = 4
task_brief_review_queue_item_count = 2
task_brief_active_signal_count = 1
task_brief_no_auto_writeback = true
task_brief_public_mcp_surface_change = false
task_brief_needs_review_source_type_count = 3

The v0.19 and v0.20 rows below are frozen historical report facts. Current source no longer runs those proof commands.

v019_case_count = 12
v019_pass_count = 12
v019_pass_rate = 1.0
v019_retrieval_case_count = 4
v019_retrieval_pass_rate = 1.0
v019_task_brief_case_count = 4
v019_task_brief_pass_rate = 1.0
v019_first_run_adoption_case_count = 4
v019_first_run_adoption_pass_rate = 1.0
v019_public_mcp_tool_count = 10
v019_public_mcp_surface_change = false
v019_client_config_write_count = 0
v019_durable_writeback_count = 0
v019_amh_required = false
v019_native_memory_comparison_required = true

v020_case_count = 6
v020_pass_count = 6
v020_pass_rate = 1.0
v020_import_sanity_pass = true
v020_stdio_round_trip_pass = true
v020_first_run_pass = true
v020_task_brief_pass = true
v020_public_mcp_tool_count = 10
v020_public_mcp_surface_change = false
v020_client_config_write_count = 0
v020_explicit_demo_memory_write_count = 1
v020_explicit_demo_signal_write_count = 0
v020_non_demo_durable_writeback_count = 0
v020_amh_required = false
v020_external_vendor_adoption_claim = false

v021_case_count = 20
v021_category_count = 4
v021_flat_baseline_hazards = 17
v021_governed_case_pass_count = 20
v021_governed_failures = 0
v021_governed_checkpoint_passes = 40
v021_governed_checkpoint_result_count = 40
v021_useful_current_retention_pass = true
v021_suppress_all_can_pass = false
v021_public_mcp_tool_count = 10
v021_public_mcp_surface_change = false
v021_auto_writeback_count = 0
v021_config_write_count = 0
v021_durable_live_writeback_count = 0
```

</details>

## Known Boundaries and Non-Claims

AMB does not provide hosted execution, a scheduler, a queue, MCP Tasks, Apps, OAuth, hosted identity, authenticated human or model identity, a general ACL system, an ANN/graph database, automatic reranking, automatic prompt or policy mutation, online training, automatic durable writeback, or autonomous skill acquisition. It does provide an optional Streamable HTTP deployment. Its optional gateway/RBAC mode limits configured principals by role and namespace; a `principal_id` is not human or model identity, and local stdio remains outside that mode.

Caller-declared client, session, model, harness, and evaluator labels are provenance metadata, not authenticated identity. Local benchmark and proof artifacts are implementation evidence, not a vendor certification, external adoption proof, or general productivity result.

## Historical Evidence and Detailed References

| Need | Reference |
|---|---|
| Current high-level architecture | [Architecture](ARCHITECTURE.md) |
| Durable versus derived authority | [Authority Contract](AUTHORITY-CONTRACT.md) |
| Trust, privacy, and non-goals | [Trust Boundary](TRUST-BOUNDARY.md) |
| Run, artifact, receipt, and outcome contract | [Closed-Loop Episode Authority](CLOSED-LOOP-EPISODE.md) |
| Task-time assembly detail | [Context Assembly](CONTEXT-ASSEMBLY.md) |
| Historical proof and benchmark material | [Benchmark README](../benchmark/README.md) and [GitHub Releases](https://github.com/zzhang82/Agent-Memory-Bridge/releases) |
| Published releases | [GitHub Releases](https://github.com/zzhang82/Agent-Memory-Bridge/releases) |

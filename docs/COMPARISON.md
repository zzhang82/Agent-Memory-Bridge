# Choosing a Memory Architecture for Coding Agents

This document compares **decision categories**, not benchmark scores or vendor rankings. Agent Memory Bridge (AMB), broad memory layers, packaged coding-agent memory, managed Context Graph platforms, temporal graph frameworks, and memory operating systems can all be described as “agent memory,” but they make materially different choices about authority, deployment, context construction, automation, and review.

**Externally reviewed:** 2026-11-13; Claude Code and Trail-Code on 2026-12-24. External product facts below are limited to the primary sources listed in [Sources reviewed](#sources-reviewed). Product capabilities and release information can change after that review date.

> **Comparison discipline:** a documented feature is not proof of feature parity, production fitness, adoption, security certification, or superior outcomes. Architectural fit is an interpretation stated as such; it is not a vendor ranking.

## Start With the Operating Model

AMB is a **local-first, governed engineering-memory bridge for coding agents**. Its default public boundary is a small local stdio MCP surface, with an optional Streamable HTTP deployment and optional gateway/RBAC limits. SQLite/WAL holds durable memory, exact-key Dynamic State, and episode authority; repository knowledge, lifecycle-aware recall, and governed task-memory assembly are rebuildable derived views. See the [Architecture](ARCHITECTURE.md), [Production Status](PRODUCTION-STATUS.md), [Authority Contract](AUTHORITY-CONTRACT.md), [Trust Boundary](TRUST-BOUNDARY.md), and [Closed-Loop Episode Authority](CLOSED-LOOP-EPISODE.md) for the current implementation and limits.

This means AMB is not a hosted multi-tenant platform, graph database, universal cognitive-memory layer, agent runtime, task queue, automatic-learning system, or general authentication/ACL service. Its optional gateway identifies configured principals only. It keeps a deliberately narrow distinction between durable authority, derived selection, transient prompt context, historical evidence, and human-reviewed improvement.

## Comparison at a Glance

The entries below are intentionally adjacent but **not treated as interchangeable categories**. The table records documented facts; the final column gives a stated architectural-fit interpretation.

| Target | Documented primary shape | Documented operating model | Decision-oriented interpretation |
|---|---|---|---|
| **AMB** | Local-first governed engineering memory exposed through a 13-tool MCP surface (17 with the opt-in run ledger), local stdio by default and optional Streamable HTTP. | SQLite/WAL durable authority; lifecycle-aware governed selection; verification receipts for tracked runs. | Choose when local engineering memory, explicit authority boundaries, and reviewable evidence matter more than platform breadth. |
| **Mem0** | A long-term memory layer for AI agents, with a managed platform, open-source/self-hosted option, API, framework integrations, and coding-agent plugins. [1] | Managed API-key path or self-hosted library/Docker path. [1] | Consider when an application or agent needs a broader memory layer and deployment/integration choice beyond a narrow local bridge. |
| **OpenMemory** | A persistent MCP memory layer for coding agents that documents automatic capture, project/repository-scoped memory retrieval, automatic context delivery, and memory management controls. [2] | Packaged coding-agent workflow in the Mem0 ecosystem. [2] | Consider when automatic coding-preference capture and delivery are the desired control boundary. |
| **Zep** | A managed enterprise agent-memory platform built on Context Graphs, describing context assembly, access control, retention, provenance, and audit. [3] | Managed graph-oriented platform with enterprise deployment options. [3] | Consider when a managed, enterprise-scale Context Graph service is the primary architectural need. |
| **Graphiti** | Zep’s open-source temporal Context Graph framework, with real-time incremental updates, episodes, hybrid semantic/keyword/graph search, and a documented MCP server. [4] | Framework and graph-backed integration model, distinct from Zep’s managed platform. [4] | Consider when temporal graph modeling and graph-native retrieval are foundational requirements. |
| **MemOS** | A memory operating-system project with unified memory APIs, MemCubes, multiple memory representations, scheduling, cloud/self-hosted paths, and agent plugins. [5] [6] | Broader memory-system architecture with cloud, self-hosted, and local-plugin routes. [5] [6] | Consider when a team wants a wider memory operating system, including memory modules and plugin ecosystem, rather than a narrow engineering-memory bridge. |
| **basic-memory** | Local Markdown files connected over MCP to Claude, Codex, and Cursor, with a Claude Code plugin. [7] [8] | File-based memory that the agent searches and writes into during a session. [7] [8] | Consider when plain Markdown files in the project, read and written by the agent over MCP, are the desired record. |
| **Letta Code** | Letta's coding harness, where memory is MemFS, a git-backed memory filesystem updated by background "dreaming" subagents. [9] [10] | Agent-managed memory with an optional review step that does not ask for approval. [10] | Consider when a git-backed memory filesystem maintained by background agents fits the workflow. |
| **Claude Code memory** | Built in. `CLAUDE.md` or `AGENTS.md` files that you write, plus auto memory: notes that Claude writes for itself. [14] | Loaded into each session as context, "not enforced configuration". Auto memory is local files, one folder per repository. [14] | Keep it for build and test instructions and personal preferences. It is enough when you use only Claude Code and rarely change decisions. |
| **Trail-Code** | A code map, plus learnings: Markdown files in `.trail/learnings/` that say what was decided, what was ruled out and what to watch for. [16] | Files committed with the code and shared through Git, with no server. `trail check` compares a branch with the learnings. [16] | Choose when a team wants learnings reviewed in pull requests and a map of the code in the same tool. |

## The Decision Dimensions That Matter

| Dimension | AMB | Broad memory layers and packaged coding memory | Context Graph platforms and temporal graph frameworks | Memory operating systems |
|---|---|---|---|---|
| **Primary job** | Govern reusable engineering knowledge and task-time context for coding agents. | Persist and deliver agent/application or coding-workflow memory. [1] [2] | Model and retrieve evolving relationships and facts as graph context. [3] [4] | Organize and operate multiple kinds of memory across an agent system. [5] [6] |
| **Authority model** | Durable memory, state, and episode records are distinct from derived views and transient context. | Product-specific memory representations and controls; do not assume AMB-style authority semantics. | Graph facts, provenance, and retrieval are central concepts; do not assume AMB-style episode authority. [3] [4] | MemCube and memory-module abstractions are central; do not assume AMB-style governance or review semantics. [5] [6] |
| **Context construction** | Derived repository WHAT stays separate from governed task-memory assembly; durable WHY does not bypass governed recall. | OpenMemory documents automatic capture and context delivery; Mem0 documents a general memory layer. [1] [2] | Zep documents automated context assembly; Graphiti documents graph/semantic/keyword hybrid search. [3] [4] | MemOS documents store/retrieve/manage APIs and memory scheduling. [5] [6] |
| **Automation boundary** | Agents save a decision that the user stated without asking, and ask before they replace one. No learning from transcripts, ranking/prompt mutation, or autonomous skill acquisition; daily upkeep only reports by default. | OpenMemory documents automatic capture and delivery. [2] | Graph updates and context assembly are product/framework concerns documented by Zep and Graphiti. [3] [4] | MemOS documents plugin routes with automatic recall and retention, and a tiered skill-evolution model. [5] |
| **Deployment and integration** | Local stdio MCP by default, plus optional operator-managed Streamable HTTP. Optional gateway/RBAC limits configured principals; this is not hosted multi-tenant identity infrastructure. | Mem0 documents managed and self-hosted paths; OpenMemory targets MCP-compatible coding agents. [1] [2] | Zep is managed; Graphiti is open source and documents an MCP server. [3] [4] | MemOS documents cloud, self-hosted, and local agent-plugin paths. [5] [6] |

The table does not mark a single approach as “more capable.” It identifies which concern each architecture makes central. For example, a team may rationally choose a Context Graph because temporal entity relationships are its core product data model, or choose a packaged coding-agent memory layer because automatic capture is intentional. Neither choice makes AMB’s local authority and review boundary obsolete; it means the team has a different operating requirement.

## What the Sources Support About Each Alternative

### Mem0: broad memory layer for applications and agents

Mem0’s official documentation describes long-term memory that persists across sessions, tools, and runs. It presents a managed platform, an open-source option that can run as a library or Docker stack, coding-agent plugins, and framework integrations. [1] Its README documents the extraction path as "Single-pass ADD-only extraction" where "Memories accumulate; nothing is overwritten." [11] AMB instead records a change with an explicit `revise` supersession link, so the predecessor stays auditable rather than accumulating beside the new fact. The sources support describing Mem0 as a broader memory layer with managed and self-hosted routes. It does **not** support treating it as a drop-in implementation of AMB’s lifecycle-governed task-memory assembly, Dynamic State authority, or episode/verification contracts.

**Architectural-fit interpretation.** Mem0 is a reasonable starting point when a product needs broad memory infrastructure and deployment choice for application or agent integration. AMB is more focused when the problem is local, inspectable engineering memory for coding-agent work and the team wants explicit separation between durable records, derived context, and reviewable evidence.

### OpenMemory: packaged coding-agent memory with automatic delivery

OpenMemory describes itself as a persistent MCP memory layer for coding agents. Its official page documents automatic capture of coding preferences, patterns, and setup; project/repository-matching retrieval; automatic injection of relevant memory into an agent; and controls to browse, tag, manage, version, and set visibility for memories, with access logs. [2]

**Architectural-fit interpretation.** OpenMemory is relevant when automatic capture and automatic context delivery are deliberate product choices for a coding-agent workflow. AMB instead makes lifecycle-governed selection explicit, renders compiled context transiently, and does not automatically write lessons back into durable memory. This is a difference in automation and authority boundaries, not a claim that one design is universally superior.

### Zep: managed Context Graph memory for enterprise-scale operation

Zep’s official product page positions its service as managed agent memory built on Context Graphs. It documents graph construction from chat history, business data, and user interactions, along with automated context assembly and substrate-level access control, retention, provenance, and audit. [3] Those are managed-platform facts, not evidence that Zep’s model is equivalent to a local MCP bridge.

**Architectural-fit interpretation.** Zep is a relevant alternative when a managed enterprise Context Graph service, graph-scale operation, and centrally governed access/retention/audit are primary requirements. AMB is the narrower choice for trusted local operators who want a local engineering-memory authority and who do not need a hosted multi-tenant product surface.

### Graphiti: open-source temporal Context Graph framework

Graphiti’s official documentation calls it an open-source framework for temporal knowledge graphs, also called Context Graphs. The docs describe real-time incremental graph updates without batch recomputation, adding text or JSON episodes, hybrid semantic/keyword/graph search, custom entities, and a Graphiti MCP server for assistants such as Claude Desktop or Cursor. [4] Its README states that facts "have validity windows" and that when information changes, "old facts are invalidated — not deleted." [12]

**Architectural-fit interpretation.** Graphiti is relevant when temporal graph structure, custom entities/edges, and graph-native retrieval are core design requirements. AMB’s lifecycle state and revision history govern engineering-memory eligibility, but AMB does not claim to be a temporal knowledge-graph framework or graph database.

### MemOS: a broader memory operating-system architecture

The MemOS repository and documentation describe a Memory Operating System for LLMs and agents. Its documented surface includes a unified API to add, retrieve, edit, and delete memory; multimodal and tool memory; composable MemCubes; asynchronous ingestion; feedback/correction; cloud API, self-hosted service, and local/cloud plugin routes. Its documentation also presents textual, activation/KV-cache, and parametric memory modules. [5] [6]

The repository additionally documents some local and cloud plugin behaviors that automatically recall context before a task and retain experience after a successful turn, plus a tiered skill-evolution model. [5] This is evidence of MemOS’s stated operating model; it is not a claim about its outcome quality or a cross-project benchmark conclusion.

**Architectural-fit interpretation.** MemOS is relevant when a team wants a broad memory-system architecture with multiple memory representations, plugins, and optional automated retention or skill-evolution behavior. AMB explicitly chooses a smaller local engineering-memory scope, and keeps what the user stated or an agent checked, not what a model extracted from a conversation.

### basic-memory: local Markdown files over MCP

basic-memory stores memory as local Markdown files and connects them over MCP to Claude, Codex, and Cursor. Its Claude Code plugin, installed with `bm install claude-code`, adds session-start briefings and pre-compaction checkpoints. [7] Its default output style instructs Claude to search before recalling and to capture material decisions inline "without being asked." [8]

**Architectural-fit interpretation.** basic-memory fits when the record should be ordinary Markdown files the agent reads and writes directly. AMB keeps the durable record in SQLite/WAL. Its agents also save a decision without being asked, but only one that the user stated, and they ask before they replace a current one.

### Letta Code: a git-backed memory filesystem with background updates

Letta Code is Letta's coding harness in the `letta-ai/letta` repository. [9] Its memory is MemFS, a git-backed memory filesystem, and "dreaming" uses background subagents to update that memory. Its optional agent review step "does not ask you for approval." [10]

**Architectural-fit interpretation.** Letta Code fits when background agents should maintain a git-tracked memory filesystem on their own. AMB's daily upkeep only reports by default. When the owner sets it to `apply`, it archives exact copies and escalates late open items, and it never rewrites a decision.

### Claude Code memory: CLAUDE.md, auto memory and Projects

Claude Code has two mechanisms, and both load at the start of a session. You write `CLAUDE.md` files. Claude writes auto memory: "notes Claude writes itself based on your corrections and preferences." Auto memory is on by default in local sessions and is stored per repository under `~/.claude/projects/<project>/memory/`. The first 200 lines or 25KB of its `MEMORY.md` index load at the start. Claude Code also reads `AGENTS.md` when there is no `CLAUDE.md`. [14]

When a rule changes, you or Claude edit the file. The docs say that "if two instructions contradict each other, Claude may pick one arbitrarily", and `/doctor prompt-audit` looks for outdated and conflicting instructions when you run it. [14] One user reports that a session left open keeps the old version of a memory file after another session changed it. [15]

The redesigned Projects, in beta, add a memory that a project's threads share: "Every thread now adds to and draws from a shared memory." The announcement does not say what happens to an entry that is replaced. [18]

**Architectural-fit interpretation.** Claude Code's own memory needs no setup and is the right place for instructions and preferences. AMB adds two things for decisions that change: a replaced decision stays in the history but is no longer recalled, and Cursor, Codex and other clients read the same store. AMB does not read, write or replace Claude Code's memory. AMB's `scan` and `/doctor prompt-audit` overlap: both look for instructions that no longer match the project.

### Trail-Code: a code map and learnings in the repository

Trail-Code, formerly Graft, builds a map of the code and keeps learnings next to it. A learning is a Markdown file in `.trail/learnings/`, committed and reviewed like any other change. The agent brings in the learnings that touch the code at hand and "saves one when you ask". `trail check` compares a branch with the learnings, and the agent is told to run it before it commits, pushes or opens a pull request. Personal learnings stay in `~/.trail`. [16]

It also handles changed decisions. `trail note --replaces <file>` "supersedes an old one": the old file stays as the record. [17] In its [source](https://github.com/trailhq/Trail-Code/blob/main/src/notes/learning-fields.ts), recall and `trail check` read only the newest one. A learning about code that no longer exists is marked as possibly stale. [17]

**Architectural-fit interpretation.** This is the project closest to AMB, and the two agree on the main point: a replaced decision should leave recall and stay in the history. They differ in where decisions live and when they are saved. Trail-Code keeps them as files in each repository, so a team shares and reviews them through Git, and adds a code map. AMB keeps them in one local store that covers all your projects. The agent saves a decision when you state one, and asks only if it conflicts with a saved one. To share AMB decisions with a team, you commit an export, `.amb/decisions.md`, which the GitHub Action checks on each pull request. AMB has no code map.

### Cursor Memories (removed in 2.1.x)

Cursor previously shipped a built-in Memories feature. Per a Cursor staff forum reply, that feature "was intentionally removed starting from version 2.1.x," and users were directed to "Export memories" into Rules or to downgrade to 2.0.77. [13] This comparison records that removal; it does not describe a current Cursor memory product.

## Choosing a Direction

Choose **AMB** when the principal need is a shared and inspectable engineering record for coding agents, with a small local MCP boundary, lifecycle-governed context selection, separate mutable state authority, and evidence that can inform human review without becoming automatic learning. It is especially appropriate when a team wants to preserve the distinction between “selected context,” “evidence linked to an outcome,” and “a reviewed change to durable knowledge.”

Choose **Mem0** when the principal need is a general-purpose memory layer for an application or agent system, particularly when managed API access, framework integrations, or a self-hosted memory stack are stronger requirements than AMB’s narrow local engineering-memory contract. [1]

Choose **OpenMemory** when the principal need is coding-agent memory with automatic capture, project-scoped retrieval, automatic context delivery, and the product controls documented by its official page. [2]

Choose **Zep** when the principal need is a managed enterprise Context Graph platform with graph-centric context assembly and centrally operated governance features. Choose **Graphiti** when the requirement is instead an open-source temporal graph framework with graph-native retrieval and an MCP integration path. [3] [4]

Choose **MemOS** when the principal need is a broader memory operating system with memory modules, MemCube composition, scheduling, and plugin/deployment options that are intentionally beyond AMB’s scope. [5] [6]

Choose **basic-memory** when the principal need is local Markdown files the agent searches and writes over MCP, including session-start briefings from its Claude Code plugin. [7] [8]

Choose **Letta Code** when the principal need is a coding harness whose memory is a git-backed filesystem updated by background subagents. [9] [10]

Choose **Claude Code's own memory** when Claude Code is the only agent you use, and its notes and your `CLAUDE.md` rarely contradict each other. [14]

Choose **Trail-Code** when a team wants learnings as reviewed files in the repository, shared through Git, together with a code map. [16]

## AMB’s Deliberate Boundaries

The narrowness of AMB is intentional. The current implementation does not claim hosted execution, a hosted multi-tenant HTTP platform, a scheduler or queue, OAuth, a general ACL system, authenticated human or model identity, automatic reranking, online training, automatic durable writeback, automatic prompt/policy mutation, or autonomous skill acquisition. Optional Streamable HTTP and gateway/RBAC principal limits do not change those non-claims. A verification receipt does not prove that a memory was applied or caused a verified result. See [Production Status](PRODUCTION-STATUS.md), [Architecture](ARCHITECTURE.md), [Trust Boundary](TRUST-BOUNDARY.md), and [Closed-Loop Episode Authority](CLOSED-LOOP-EPISODE.md).

These boundaries should remain visible when comparing AMB with products that intentionally automate capture, delivery, retention, graph updates, or skill evolution. The correct question is not which label—“memory,” “graph,” or “OS”—sounds broader. It is which authority, deployment, automation, and review model fits the work.

## Sources Reviewed

| Source | Product / scope | Reviewed |
|---|---|---|
| [Mem0 documentation][1] | Managed platform, integrations, and open-source/self-hosted overview. | 2026-11-13 |
| [OpenMemory official product page][2] | Coding-agent MCP positioning, automatic capture/delivery, project scope, and controls. | 2026-11-13 |
| [Zep official product page][3] | Managed Context Graph platform, context assembly, governance, and provenance/audit positioning. | 2026-11-13 |
| [Graphiti official documentation][4] | Open-source temporal Context Graph framework, graph updates, search, and MCP server. | 2026-11-13 |
| [MemOS official repository][5] | Memory Operating System, APIs, plugins, deployment routes, and documented automation behavior. | 2026-11-13 |
| [MemOS official documentation][6] | Modular memory architecture, MemCube, memory types, and open-source concepts. | 2026-11-13 |
| [basic-memory README][7] | Local Markdown memory over MCP for Claude, Codex, and Cursor, plus the Claude Code plugin. | 2026-11-13 |
| [basic-memory Claude Code output style][8] | Default output style: search before recalling and capture material decisions inline. | 2026-11-13 |
| [Letta repository][9] | Letta's coding harness, Letta Code. | 2026-11-13 |
| [Letta Code memory documentation][10] | MemFS git-backed memory filesystem, dreaming subagents, and the optional review step. | 2026-11-13 |
| [Mem0 README][11] | Single-pass ADD-only extraction where memories accumulate and nothing is overwritten. | 2026-11-13 |
| [Graphiti README][12] | Fact validity windows and invalidation of old facts instead of deletion. | 2026-11-13 |
| [Cursor forum: Memories removal][13] | Staff reply that built-in Memories was removed starting in version 2.1.x. | 2026-11-13 |
| [Claude Code memory documentation][14] | CLAUDE.md, AGENTS.md, auto memory and `/doctor prompt-audit`. | 2026-12-24 |
| [Claude Code issue 109125][15] | One user's report of a session that keeps an old memory file. Not a product fact. | 2026-12-24 |
| [Trail-Code README][16] | Code map, learnings, sharing through Git and `trail check`, at version 0.32.0. | 2026-12-24 |
| [Trail-Code changelog][17] | `--replaces` in 0.24.0 and the mark for stale learnings in 0.30.0. | 2026-12-24 |
| [Anthropic: Projects redesigned][18] | Shared memory between a project's threads, in beta. | 2026-12-24 |

[1]: https://docs.mem0.ai/introduction "Mem0 Documentation — Build with Mem0"
[2]: https://mem0.ai/openmemory "OpenMemory — Mem0"
[3]: https://www.getzep.com/ "Zep — Agent memory at enterprise scale"
[4]: https://help.getzep.com/graphiti/getting-started/welcome "Graphiti Documentation — Welcome"
[5]: https://github.com/MemTensor/MemOS "MemTensor/MemOS — GitHub"
[6]: https://memos-docs.openmem.net/open_source/home/overview/ "MemOS Documentation — Overview"
[7]: https://github.com/basicmachines-co/basic-memory/blob/main/README.md "basic-memory — README"
[8]: https://github.com/basicmachines-co/basic-memory/blob/main/plugins/claude-code/output-styles/basic-memory.md "basic-memory — Claude Code output style"
[9]: https://github.com/letta-ai/letta "letta-ai/letta — GitHub"
[10]: https://docs.letta.com/letta-code/memory "Letta Code — Memory"
[11]: https://github.com/mem0ai/mem0/blob/main/README.md "Mem0 — README"
[12]: https://github.com/getzep/graphiti/blob/main/README.md "Graphiti — README"
[13]: https://forum.cursor.com/t/are-my-memories-gone/144057 "Cursor forum — Are my memories gone?"
[14]: https://code.claude.com/docs/en/memory "Claude Code — How Claude remembers your project"
[15]: https://github.com/anthropics/claude-code/issues/109125 "Claude Code — issue 109125"
[16]: https://github.com/trailhq/Trail-Code/blob/main/README.md "Trail-Code — README"
[17]: https://github.com/trailhq/Trail-Code/blob/main/CHANGELOG.md "Trail-Code — Changelog"
[18]: https://claude.com/resources/articles/projects-redesigned "Anthropic — Projects redesigned"

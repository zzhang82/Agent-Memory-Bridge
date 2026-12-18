# Architecture

Agent Memory Bridge (AMB) is a **local-first, governed engineering-memory bridge** for coding agents. Its architecture keeps durable authority separate from rebuildable views, transient prompt context, and historical evidence. This page is the high-level entrypoint; the linked references remain the detailed contracts.

> **Authority rule:** a useful rendering, receipt, report, or historical announcement does not become runtime authority merely because it exists. Durable records and their explicit contracts remain the source of truth.

## Optional lifecycle adapter

A host may optionally run `lifecycle-hook` with kind `session_start`, `task_prompt`, `compaction`, `ignore`, or `capture`. The hook resolves the checkout through the governed project resolver. A task prompt can make one targeted recall. An exact repeat of that prompt is suppressed; a reworded prompt can recall again. `kind: "capture"` can store one hidden review candidate from a `memory.visible_artifact.v1` object already present on the event. It does not read a client transcript, summarize a session, or promote the candidate. Vendor-shaped keys are ignored. If a remote authority URL is configured, recall uses the existing MCP Streamable HTTP transport and never opens or falls back to a local database. Capture itself runs only when the selected authority is local. Evidence logs and injected context are derived or transient. They are not durable memory, a scheduler, or a second authority. Plain MCP use does not load this hook. The v0.35 Codex Stop trial is historical and is described in [Write-side capture](WRITE-SIDE-CAPTURE.md).

## The System in One View

```mermaid
flowchart TD
    A[Durable engineering memory<br/>records, revisions, lifecycle history] --> C[Lifecycle-aware recall]
    R[Repository Knowledge / WHAT<br/>derived, bounded, rebuildable] --> C
    C --> E[Governed task-memory assembly]
    B[Dynamic State authority<br/>exact-key mutable release state]
    J[Episode / run authority] --> K[Verification receipt]
    K --> L[Current verified outcome]
    L --> M[Reviewable evidence for future improvement]

    N[Historical release and proof material] -. historical evidence, not runtime authority .-> M
```

The diagram shows an authority chain, not an automatic-learning loop. A selected context does **not** prove that an agent applied a memory; an applied memory does **not** prove that it caused an outcome; and outcome evidence does **not** automatically write lessons back into memory.

## Four Kinds of Information

| Kind | What it contains | Authority and retention boundary |
|---|---|---|
| **Durable authority** | Engineering-memory records and their revision/lifecycle history; exact-key Dynamic State mutations and state-head authority; run, work-item, event, artifact, outcome, and verification-receipt authority. | Stored through the existing SQLite/WAL authority boundaries. These records determine what can be recovered, evaluated, or corrected later. |
| **Derived / rebuildable views** | Repository knowledge snapshots, FTS5 and optional embedding indexes, lifecycle-aware recall results, governed task-memory assembly, projections, and reports. | Rebuildable from repository source or durable authority and code. They assist inspection or selection but do not own memory, mutable state, or outcome authority. |
| **Historical evidence** | Release announcements, benchmark snapshots, proof artifacts, and prior acceptance evidence. | Useful for provenance and review, but not current runtime authority or a substitute for the current product documentation. |

## Durable Authority

### Engineering memory is durable, correctable knowledge

AMB stores local engineering memory such as decisions, gotchas, procedures, concepts, beliefs, supporting records, and coordination signals. Revisions, supersession, deletion, validity, and applicability are part of the durable record model. The system can suppress stale, superseded, unsafe, or inapplicable records before they are used as task context.

This does not make stored memory immutable or universally applicable. Humans can correct, replace, or remove records through the governed paths described in the [authority contract](AUTHORITY-CONTRACT.md). Durable memory is distinct from mutable operational state.

### Dynamic State is a separate logical authority boundary

Dynamic State is an internal, exact-key release-state lane over the existing local store. It owns typed state transitions, owner assignment, restore-as-a-new-version, optimistic version and database-epoch preconditions, idempotency outcomes, immutable accepted mutations, and a rebuildable current-head projection.

It is **not** semantic memory, retrieval ranking, an embedding index, or a second recall system.

### Episode and verification authority are durable evidence

A run and its work items, events, artifacts, outcomes, and memory-attribution links form the durable episode record. Verification receipts bind governed evidence to an outcome. The current outcome is the head of an append-only correction chain; a strong verified outcome requires the existing governed verification conditions.

Detailed behavior, privacy constraints, and outcome rules remain in the [episode authority contract](CLOSED-LOOP-EPISODE.md) and the [trust boundary](TRUST-BOUNDARY.md).

## Derived Context Path

### Lifecycle-aware recall and governed task memory

Recall and task-memory assembly are responsible for governed selection over durable memory. Lifecycle-aware eligibility and relation-aware suppression happen before anything is returned as task context. This preserves one governed memory-selection path instead of creating a second retrieval or ranking system.

Task-memory assembly is therefore a derived view: it can be rendered, inspected, and regenerated, but it does not replace the stored record, revision, lifecycle, or relation authority. See [Context Assembly](CONTEXT-ASSEMBLY.md) for the detailed startup and task-time assembly reference.

## What May Improve Only Through Review

Current run, retrieval, and context evidence can make future review more informed. They do not automatically modify ranking, prompts, policy, durable memory, procedures, or skills. Consolidation and utility signals remain derived, reviewable, and shadow-only under the existing contracts.

> **No autonomous skill acquisition:** AMB does not treat self-generated reflection as automatically trusted knowledge, does not automatically write back context-derived lessons, and does not claim autonomous prompt or policy evolution.

The [run-consolidation reference](RUN-CONSOLIDATION.md) describes the current shadow-only consolidation boundary. The [trust boundary](TRUST-BOUNDARY.md) describes the local trust model, non-goals, and privacy constraints.

## Where to Go Deeper

| Question | Detailed reference |
|---|---|
| What is durable authority, what is rebuildable, and what requires review? | [Authority Contract](AUTHORITY-CONTRACT.md) |
| How do startup and task-time assembly work behind the existing MCP surface? | [Context Assembly](CONTEXT-ASSEMBLY.md) |
| What are the privacy, provenance, and non-goal boundaries? | [Trust Boundary](TRUST-BOUNDARY.md) |
| How do runs, artifacts, receipts, outcomes, and current authority work? | [Closed-Loop Episode Authority](CLOSED-LOOP-EPISODE.md) |
| What does shadow-only consolidation mean? | [Run Consolidation](RUN-CONSOLIDATION.md) |
| What is implemented in the checked-out source? | [Production Status](PRODUCTION-STATUS.md) |
| What is planned rather than implemented? | [Roadmap](ROADMAP.md) |
| How should multiple machines share authority without network-sharing SQLite/WAL? | [Cross-machine authority ADR](adr/0001-cross-machine-authority.md) |

[Capability History](../CHANGELOG.md) summarizes durable historical milestones; per-release notes live in [GitHub Releases](https://github.com/zzhang82/Agent-Memory-Bridge/releases), and benchmark/proof artifacts remain available as detailed evidence. They are no longer required reading for the current architecture story.

# ADR-0003: Memory upkeep: consolidate, score, close, look back

Status: accepted for the work on #162, #163, #164 and #165.
Date: 2026-12-25

## Why

AMB keeps a project's decisions next to the memory that coding agents ship with. A store that only grows gets worse: copies pile up, expired rules stay in recall, two records disagree, and work that was handed out is never closed because closing it depended on someone remembering. Four issues describe parts of that one problem:

- #162: a nightly consolidation in three layers.
- #165: open items that surface when they go stale, and cannot be closed by their own author.
- #164: which version of a skill each agent has, and which one it used.
- #163: postmortems that are numbered, linked and shown before the files they are about change.

Two needs join them: a **trust score with a funnel**, so that the store can say which records to rely on, and a **trail**, so that anyone can look back at how a record got to where it is.

## The loop

```mermaid
flowchart LR
    S[store / revise] --> F[Funnel<br/>current, unique, checked, trusted]
    F --> R[Report]
    R -->|opt-in| A[Archive copies<br/>supersede, never delete]
    A --> T[Trail<br/>who, when, why]
    A -.->|undo by run id| S
    O[Open items] --> R
    P[Postmortems] --> S
    R -->|one line at session start| S
```

Consolidation is the center. It runs each night, reads the whole store, and writes a report. It changes records only when the owner turned that on.

## Decisions

### 1. Everything is an ordinary record. Schema stays v12.

Open items, postmortems, skills and skill uses are `kind="memory"` records with a `record_type`, in the same `field: value` shape as decisions. A change of state is a `revise`, so the old state, the actor and the reason are kept by the revision link that already exists.

An older AMB refuses to open a store with a newer schema. Several agents share one store and do not upgrade together, so a schema v13 would take memory away from every agent that is one version behind. Records need no migration: a 0.44.1 store opens as it is, and a 0.44.1 client can still read a store that holds the new records. The state of a record is in `state:`, because 0.44.1 calls a store unhealthy, and refuses to back it up, when a `status:` has a value it does not know.

The rules for these types run inside the store and revise transactions, not in the CLI. An agent that uses MCP gets the same numbering and the same refusals.

### 2. No new MCP tools.

The default surface stays at 13 tools (#139). Agents write the new types with `store` and `revise`, and find them with `recall` and `tags_any=["kind:postmortem"]`. The CLI adds commands for people and for scheduled jobs.

### 3. Trust is a score with reasons, computed when it is read.

Every current record gets 0 to 100, starting at 50. Each reason that moves the score is listed next to it, so the number can be argued with.

| Reason | Points |
|---|---|
| The user said it, or a person reviewed it (`source: user-direction`, `confidence: validated` or `human-reviewed`) | +20 |
| It has a reason, a cause or a fix | +5 |
| It has evidence, or another record supports it | +5 |
| Someone confirmed it against a commit | +10 |
| Another session or client stored the same thing | +5 each, up to +15 |
| Recall feedback says helpful | +5 each, up to +15 |
| Written by an automatic process, or marked candidate, tentative or low | -15 |
| Recall feedback says outdated or misleading | -20 each, up to -40 |
| A file or record it depends on has changed | -25 |
| A record it was built from was deleted | -15 |

70 and above is **trusted**, 40 to 69 is **usable**, below 40 **needs a look**.

- Age alone does not lower the score. An old decision is still the decision.
- The weights are a judgment, not learned from data. They sit in one table in the code.
- The score orders reports and picks which copy to keep. It does not change recall ranking and does not retire a record. The rule that feedback never changes recall on its own stays.
- Actors and clients are what the caller said they are, as everywhere in AMB. Only the HTTP gateway checks them.

### 4. The funnel shows what falls out, and why.

`stored → current → unique → checked → trusted`. For each step the report gives the count, the records that fell out, and the reason: replaced, expired, same text as another, disagrees with another, needs a look.

### 5. Similar is not the same.

| Layer | Finds | May change the store |
|---|---|---|
| L1, no model | The same characters, ignoring blank lines, repeated spaces, Markdown marks, the full stop at the end of a line, and bookkeeping fields. Code counts exactly as written; expired and replaced records; the same text from different clients or namespaces | With `--apply`: archives copies inside one namespace |
| L2, embeddings | Clusters above a cosine threshold | With `--apply --layer 2`: archives a member only when its content words are the same, in the same order, as the kept record's |
| L3, a model the user configures | Clusters that L2 found but could not settle | Off unless a command is configured, and only with `--apply --layer 3` |

"Use pnpm, not npm" and "Use npm, not pnpm" have a cosine similarity of 1.0 when words are counted. "Timeout 30" and "timeout 60" are close under any embedding. `Src/Widget.py` and `src/widget.py` are two files on Linux, and `save` and `save!` are two methods in Ruby, so a difference in case, punctuation or character form is listed and never archived. So similarity finds candidates and never retires anything by itself. A cluster whose members differ in content words is listed as **may disagree**, for the agent, the user or L3 to settle.

Without an embedding model, L2 compares the words of the two claims. The threshold of 0.5 is measured on the public decision benchmark: with the old and the new version of 24 decisions stored side by side, it finds 19 of the 24 pairs and no unrelated pair. With a semantic embedding model it reads the stored vectors, and the threshold is 0.85, which is not measured.

A pair that is right as it is gets the tag `distinct_from:<id>` through `annotate`, and is not reported again.

L3 may answer "same", "different" or "merge". It cannot merge, archive or silence a decision, a constraint, a postmortem, or anything the user stated (#137): on those its answer is shown as advice. A merged record is marked as written by a model.

### 6. Archive, never delete. Undo is one command.

Archiving adds a revision link from the copy to the kept record, signed with the run id, and gives the kept record the copy's labels. A copy that another record points at by id stays where it is. Recall, browse, list and the index already leave out records with such a link. Both happen in one transaction. `consolidate --undo <run-id>` removes that run's links. A label that consolidation gave the kept record comes off when no archived copy needs it any more, whichever run is undone last. It skips a copy whose kept record was revised later, because bringing that copy back would bring back a stale rule.

Forgetting a record also forgets the copies that consolidation archived under it. A person who asks to forget a sentence means every copy.

### 7. The trail reads what is already stored.

`memory trail <id>` prints one record the way an ADR reads: the current text, its status and trust, then each version with its date, author and reason for the change, the copies that were folded in, the feedback, and the postmortems that link to it. Forgotten versions appear as forgotten, without their text. `memory trail` without an id prints the changes of the whole project in order.

### 8. Open items: the author cannot close them.

States: `open → returned → done`, or `blocked`. An item has an owner and an expected-by date; a missing date becomes seven days. Closing needs evidence, and a check by an actor who never owned the item and did not return it. A file given as evidence is stored with its SHA-256. The CLI reads the file again when the item is closed and refuses if it changed. The server does not: over HTTP, a hash of any path would tell a remote caller what is on the machine.

The digest lists items past their date and items returned but not checked for two days. `digest --escalate` moves each of them one step a day at most: reminder, then the alternate owner, then "needs a person". Each step is a revision, so it is in the trail. Without `--escalate` nothing is written.

### 9. Skills: AMB keeps the register, not the files.

`skills register <folder>` records name, version, digest, scope and review date. `skills verify` compares the register with the skill folders of each client, and with any folder given as `name=path`, and writes nothing. A folder's content cannot change under the same version. An agent records a use with the version it used. `skills undo <name>` returns the register to the previous version; `verify` then names the agents that still have the withdrawn one. AMB does not copy skill files: installers do that, and AMB would become a second one.

### 10. Postmortems: numbered, linked, and shown in time.

`PM-001` and up, per namespace, and a number is never reused. `applies_to` uses the same path globs as decisions. When an agent is about to change a matching file, the reminder names the postmortem once per session. Recall lists linked postmortems next to a record; the link is `evidence_refs`, and it follows the record to its later versions. Import keeps the Markdown body as it was, and export writes it back.

### 11. The night run needs no scheduler.

A server that is already up, over stdio or HTTP, checks once an hour whether today's report is due and writes it to `upkeep/` in the AMB home folder. A lock keeps two servers from doing it twice, and a night that the machine slept through runs at the next chance. `[upkeep] nightly` is `report` by default; `apply` also archives L1 copies, and `off` turns it off. `consolidate` can also run from cron.

When two of the user's decisions still disagree, the session-start reminder adds one line. When nothing does, it adds none.

## What this does not do

- It does not rerank recall, rewrite a decision, or store what an agent guessed.
- It does not verify who an actor is outside the gateway.
- It does not read a remote store from the CLI. Run the upkeep commands on the machine that holds the store.

## Order of work

1. #162: funnel, trust, consolidation, undo and trail.
2. #165: open items, on a small shared module for numbered records.
3. #163: postmortems, on the same module.
4. #164: the skill register.

Each is one pull request, with a test for every acceptance point in its issue and an upgrade test on a store written by 0.44.1.

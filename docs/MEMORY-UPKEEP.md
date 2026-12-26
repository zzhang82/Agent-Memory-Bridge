# Memory upkeep

A shared memory collects copies, expired rules and records that disagree. `consolidate` shows them, says how far each record can be trusted, and archives copies when you ask. `memory trail` shows how a record got to what it says now. The design and its reasons are in [ADR-0003](adr/0003-memory-upkeep.md).

Run these commands on the machine that holds the store.

## See what is there

```text
agent-memory-bridge consolidate              # this project
agent-memory-bridge consolidate --all        # every namespace
```

This changes nothing. The report starts with a funnel:

```text
- stored: 75
- current: 75
- unique: 73 (1 same text as another record; 1 same words in the same order as another record)
- checked: 35 (38 may disagree with another record)
- trusted: 10 (25 usable, with little to back it)
```

It then lists the copies, the records that may disagree, and the records whose trust is low, with the reason for each. A recall check asks for the kept records and for a few others, with and without the copies.

## Archive copies

```text
agent-memory-bridge consolidate --apply              # same text
agent-memory-bridge consolidate --apply --layer 2    # also the same words in the same order
agent-memory-bridge consolidate --undo <run-id>
```

An archived copy is not deleted. It gets a link to the record that is kept, like a decision that was revised, so `recall` and `browse` leave it out. The record that is kept is the one other records point at, then the most trusted, then the oldest.

The same text means the same characters in the same lines. Only blank lines, repeated spaces, bullets, bold, the marks around code, and the full stop at the end of a line are ignored. What stands in code marks counts exactly as written, so `` `a.py` `` and `` `a.py。` `` are two files, and a full stop after a path without code marks counts too. Two records that differ only in case, punctuation or the form of a character are listed as almost the same and both stay, because they can name different things: `Src/a.py` and `src/a.py`, `A.py` with a normal and a full-width A, `save` and `save!`. `revise` one if they mean the same, or tag it `distinct_from:<id>`.

`--undo` leaves a copy archived when the kept record has been replaced since, because the copy would bring the old rule back. When you forgot a text that a model merged, `--undo` brings its sources back. Labels that the kept record took over come off again, unless another archived copy still needs them. Then they come off with the last of those copies, so runs can be undone in any order. This also works when a copy was forgotten in between. Labels that the kept record had before stay, and so do labels that someone else added. Forgetting a kept record also forgets its archived copies.

## Settle what disagrees

Similar text is not the same text, so AMB lists such pairs and does not choose. For each pair:

- One of them no longer holds: `revise` it.
- Both are right: `annotate` one with the tag `distinct_from:<id of the other>`. The pair is not reported again.

When two decisions still disagree, the session-start reminder says so in one line. A client of a [remote authority](REMOTE-DEPLOYMENT.md) does not get it, because the reminder reads the store on the same machine.

## Layer 3: ask a model

`--layer 3` sends each pair that is still open to a program you configure in `[upkeep] model_command`. The program reads one JSON object from stdin:

```json
{"schema": "amb.consolidate_cluster.v1", "question": "...", "records": [{"id": "...", "created_at": "...", "content": "...", "trust": 50}]}
```

It answers `{"answer": "same", "keep": "<id>"}`, `{"answer": "different"}` or `{"answer": "merge", "content": "..."}`, with an optional `reason`. Without `--apply`, the answers are only shown.

A decision, a constraint, a postmortem and anything the user stated is never changed by a model. Its answer is shown as advice.

Each answer is applied completely or not at all: when a merge fails, its text is not stored and the records stay as they were. A merge is also dropped when one of its records changed while the model was thinking, and a merged text may not replace other records or be a decision. When a run stops partway, the error names its run id, so that `--undo` can reverse what was done. An answer of `different` has a run id too, and `--undo` takes its `distinct_from:` tags off.

## Every day, without setting anything up

A running AMB server writes the report once a day to `upkeep/` in the AMB home folder: `latest.json`, and one Markdown page a day for two weeks. Set `nightly = "apply"` in [`[upkeep]`](CONFIGURATION.md#upkeep) to archive copies with the same text and escalate stale [open items](OPEN-ITEMS.md) as well, or `"off"` to stop it.

To run it from cron instead:

```text
0 3 * * * agent-memory-bridge consolidate --all --format json > ~/amb-upkeep.json
```

## Trust

Each current record gets 0 to 100, starting at 50. The [table in ADR-0003](adr/0003-memory-upkeep.md#3-trust-is-a-score-with-reasons-computed-when-it-is-read) lists what moves it. The weights are a judgment, not learned from data. The score orders reports and picks which copy to keep. It does not change recall order, and it does not retire a record.

## How a record got here

```text
agent-memory-bridge memory trail <id>
agent-memory-bridge memory trail              # every change in this project, oldest first
```

```text
# Use pnpm.

- Status: current
- Trust: 75 (trusted): stated by the user or reviewed +20, gives a reason +5

## Why

Lockfile drift broke CI.

## How it got here

1. 2026-03-01, frank via codex: Use npm. Why: It ships with Node.
2. 2026-05-14, frank via claude-code: Use pnpm. Why: Lockfile drift broke CI. Changed because: CI broke twice
```

Any version's id gives the same trail. A version that was forgotten is listed without its text.

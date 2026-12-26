# Open items

Work that was handed out stays open when closing it depends on someone remembering. An open item has an owner and a date, shows up when it goes stale, and can only be closed with evidence that someone other than its author checked. The reasons for this design are in [ADR-0003](adr/0003-memory-upkeep.md#8-open-items-the-author-cannot-close-them).

## From an agent

Open items are ordinary records. No extra MCP tool is needed.

Open one with `store`. It gets the next number in its namespace, and a date seven days ahead if you give none:

```text
record_type: open-item
claim: Fix the flaky login test
owner: bot-b
alternate_owner: bot-c
expected_by: 2027-01-15
```

The owner returns it with `revise`. Send only the fields that change, and pass `actor`:

```text
record_type: open-item
state: returned
evidence: reports/login.txt@sha256:<hash> | commit:3f2a9c1
```

Someone else compares the evidence with the claim, and closes it with `revise`:

```text
record_type: open-item
state: done
check: Ran the test 50 times on 3f2a9c1, no failure
```

If the evidence is not good enough, that person sends it back with `state: open` and says why in `reason`.

| State | Needs |
|---|---|
| `open` | An owner. The claim can change only in this state. |
| `returned` | `actor`, and evidence: `<file>@sha256:<hash>`, a URL, `commit:<hash>` or `record:<id>`. |
| `blocked` | A `blocked_reason`. |
| `done` | A `check`, and an `actor` who never owned the item and did not return it. |

AMB refuses anything else, over MCP and in the CLI. Another record cannot replace an open item either. `forget` still deletes one, and leaves a tombstone.

`recall` with `tags_any=["kind:open-item"]` finds unfinished items. An item that is done is no longer recalled.

### Who may change what

Over the [HTTP gateway](REMOTE-DEPLOYMENT.md), where the actor is a verified principal, each one changes only what its part in the item allows. A refusal leaves the item as it was.

| Principal | May |
|---|---|
| Opened it, or an admin | Change all of it. |
| Owner or alternate owner | Return, block or reopen it, move the date, and hand it over. Not the claim, the brief, the title or the text. |
| Any other writer in the namespace | Close returned work with a `check`, or send it back with `state: open`. Nothing else. |

Over stdio and in the CLI, an actor is what the caller says it is, so these limits do not apply there. That nobody closes their own work applies everywhere.

## From the command line

Run these on the machine that holds the store.

```text
agent-memory-bridge items add "Fix the flaky login test" --by lead --owner bot-b --expected-by 2027-01-15
agent-memory-bridge items update OI-001 --state returned --evidence reports/login.txt --by bot-b
agent-memory-bridge items update OI-001 --state done --check "50 runs, no failure" --by lead
agent-memory-bridge items list
```

The CLI adds the SHA-256 of a file. When you close the item, it reads the file again from the current folder and refuses if the file is missing or has changed. Over MCP, AMB does not open files: whoever closes the item compares the hash.

## What went stale

```text
agent-memory-bridge items digest               # changes nothing
agent-memory-bridge items digest --escalate
```

The digest lists items past their date, and items that were returned and not checked for two days (`--check-within` changes that). `--escalate` moves each of them one step, at most once a day:

1. **reminder**
2. **alternate**: the alternate owner takes over late work. Returned work keeps its owner, because it needs a check. This step is skipped when there is no alternate.
3. **person**: the session-start reminder tells the agent to ask the user.

Each step is a revision, so `memory trail OI-001` shows it. A new date starts the steps again, and the digest says how often an item was postponed.

The [daily report](MEMORY-UPKEEP.md#every-day-without-setting-anything-up) includes the digest, and escalates when `nightly = "apply"`. When something in the project is stale, the session-start reminder adds one line. When nothing is, it adds none. A client of a [remote authority](REMOTE-DEPLOYMENT.md) gets no such line, because it reads the store on the same machine.

## Limits

- An actor is what the caller says it is. Only the [HTTP gateway](TRUST-BOUNDARY.md) ties it to a verified principal.
- AMB checks that the evidence is there and who checked it. It does not judge whether the work is good.
- An AMB older than this one can read open items. If it writes `done` itself, the item counts as returned and still waits for its check.

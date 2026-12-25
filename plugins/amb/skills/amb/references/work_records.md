# Work Records

Records that have a number and a state. AMB assigns the number, and refuses a change that breaks the rules below. Send only the fields that change in `revise`, always with `record_type` and `actor`.

## Open items

Use one when you hand work to another agent, or promise a result, and it has to come back.

```text
store(
  namespace="project:demo-app",
  kind="memory",
  actor="lead",
  content="record_type: open-item\nclaim: Fix the flaky login test\nowner: bot-b\nexpected_by: 2027-01-15"
)
```

| Step | Who | `replacement_content` for `revise` |
|---|---|---|
| Return the work | The owner | `record_type: open-item`, `state: returned`, `evidence: <file>@sha256:<hash>` (or a URL, `commit:<hash>`, `record:<id>`) |
| Close it | Someone who never owned or returned it | `record_type: open-item`, `state: done`, `check: <what you compared and found>` |
| Send it back | The one who checked | `record_type: open-item`, `state: open`, with the `reason` argument |
| Report that it is stuck | The owner | `record_type: open-item`, `state: blocked`, `blocked_reason: <what it waits for>` |

- Before you close an item, open the evidence and compare it with the claim. Compare a file's hash too.
- Never close your own work, and never change `actor` to get past the check.
- `recall` with `tags_any=["kind:open-item"]` lists unfinished items.
- `uvx agent-memory-bridge items digest` lists the stale ones, on the machine that holds the store.

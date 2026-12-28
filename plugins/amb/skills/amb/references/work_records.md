# Work Records

Records with rules of their own. AMB assigns the numbers, and refuses a change that breaks a rule. Send only the fields that change in `revise`, always with `record_type` and `actor`.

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

## Postmortems

Write one when something failed in a way that can happen again, and the cause is known. A gotcha is a tip for the next person. A postmortem also says what stops the failure.

```text
store(
  namespace="project:demo-app",
  kind="memory",
  actor="bot-b",
  content="record_type: postmortem\nclaim: Two writers lost an update\ncause: The read and the write were in two transactions\nprevention: test_two_writers\napplies_to: src/store/*.py\nevidence_refs: <id of the decision or gotcha it is about>"
)
```

- `state` is `open`, `mitigated` or `closed`. `closed` needs a `cause` and a `prevention`: a test or a gate, not a promise to be careful.
- `applies_to` uses the same path globs as a decision. In clients with an AMB edit hook, editing such a file brings up the postmortem, in some of them only after the edit. Check your change against its cause.
- `bad` and `good` hold the code before and after, or a link to the diff.
- `recall` with `tags_any=["kind:postmortem"]` finds postmortems for a task. A recalled record that has postmortems lists them under `postmortems`.

## Skill use

When the project keeps a skill register, record a registered skill after you applied it:

```text
store(
  namespace="project:demo-app",
  kind="memory",
  actor="bot-b",
  content="record_type: skill-use\nskill: deploy\nversion: 1.1.0"
)
```

- Write the version that you loaded, not the one that the register names.
- Once a day for each skill is enough. AMB ignores a second one.

# Record templates

Store compact field-oriented payloads. One record, one claim. Titles are short and stable. Tags are `key:value` labels, not sentences.

Write durable rows with `kind="memory"`. The handoff template is the exception: it is `kind="signal"`.

Do not put transcripts, secrets, raw diffs, or chain-of-thought into `content`.

## Anti-pollution filter: Structure over prose

Never store mechanical rules that can be enforced by a compiler, linter, type system, or test suite. Before storing a record with `kind="memory"`, ask:

1. *Can a linter catch it?* (Configure ESLint/Biome/Ruff; do not store in AMB)
2. *Can static types or runtime assertions enforce it?* (Harden TypeScript types or Pydantic validators; do not store in AMB)
3. *Is it an irreversible architectural decision, domain boundary, or external SDK gotcha?* (Store in AMB with explicit trigger, claim, and rationale)

Put the record type in the content as `record_type: <type>`. Use `tags` only for retrieval labels such as `domain:<name>`, `component:<name>`, `symptom:<slug>` or `fix:<slug>`. Reserved policy prefixes (`kind:`, `status:`, `scope:` and the others listed in [revision_and_correction.md](revision_and_correction.md)) are not for callers.

`promote` can later reclassify a row to `learn`, `gotcha` or `domain-note`. You do not need it to store a good record. Create with `store`. Change a fact with `revise`.

## Decision

Use when the user states a choice that should outlast the session. `decisions export` and the pull request check read only records in this shape.

```text
record_type: decision
claim: <the choice, one sentence>
reason: <why, in the user's words where possible>
applies_to: <optional path globs, separated by |>
forbids: <optional path globs, separated by |>
scope: <namespace>
confidence: validated
source: user-direction
```

- `record_type` and `claim` are required. If the user gave no reason, leave `reason` out. Do not make one up.
- `applies_to`: the pull request check reminds a change that touches these paths.
- `forbids`: the pull request check flags a change that adds or edits these paths.

Example store:

```text
store(
  namespace="project:demo-app",
  kind="memory",
  title="SQLite stays the source of truth",
  tags=["domain:storage"],
  content="record_type: decision\nclaim: SQLite rows stay the source of truth.\nreason: A cache that drifted from the database shipped stale prices last quarter.\napplies_to: src/cache/**\nscope: project:demo-app\nconfidence: validated\nsource: user-direction"
)
```

## Gotcha

Use for a repeated failure with a checked symptom and fix.

```text
record_type: gotcha
claim: <the pitfall>
trigger: <when it appears>
symptom: <what the agent observes>
cause: <why>
fix_or_decision: <what to do instead>
scope: <namespace>
confidence: observed | validated
source: live-debugging | repo-validation
```

Example:

```text
record_type: gotcha
claim: Signal-only placeholder fields were sent on direct storage queries.
trigger: Lower-level repository query fails validation or returns empty results despite stored memory.
symptom: Direct storage queries filter out memories when signal_status is present.
cause: Client wrapper sent signal lifecycle placeholder fields to direct repository APIs.
fix_or_decision: Keep signal-only fields omitted for kind="memory". While MCP boundary drops placeholders, direct storage stays strict.
scope: project:demo-app
confidence: observed
source: live-debugging
```

Tags that earn their keep: `symptom:<slug>`, `fix:<slug>`.

## Constraint

Use for a hard boundary the user set: what must not change, what is out of scope, what must stay pinned.

```text
record_type: constraint
claim: <the boundary>
reason: <why it is fixed>
trigger: <when someone is about to cross it>
fix_or_decision: <refuse or stay inside this line>
scope: <namespace>
confidence: validated
source: user-direction
```

Example:

```text
store(
  namespace="project:demo-app",
  kind="memory",
  title="No new public API endpoints this quarter",
  tags=["domain:api"],
  content="record_type: constraint\nclaim: Do not add public API endpoints before the v2 freeze ends.\nreason: Partners pinned the v1 contract until March.\ntrigger: When a change adds a route under src/api/public.\nfix_or_decision: Put new behaviour behind an internal route.\nscope: project:demo-app\nconfidence: validated\nsource: user-direction"
)
```

## Procedure

Use for a stable how-to that is shorter than a skill and specific to this scope. Link out; do not paste the skill.

```text
record_type: procedure
claim: <what procedure is now the default>
trigger: <when to follow it>
fix_or_decision: <ordered steps, one line each>
scope: <namespace>
confidence: validated
source: user-direction | repo-validation
```

Example content:

```text
record_type: procedure
claim: Release notes are checked against the changelog before tagging.
trigger: When cutting a release.
fix_or_decision: 1. Read CHANGELOG.md. 2. Compare the release notes. 3. Stop if a listed change is missing.
scope: project:demo-app
confidence: validated
source: repo-validation
```

If the procedure is reusable across projects, prefer a skill plus a short pointer record over a long memory row.

## Domain note

Use after several records in one domain agree and a single routing summary will save future recalls. Store it in `domain:<name>`, not in every project.

```text
record_type: domain-note
topic: <domain>
pattern: <what keeps recurring>
default_practice: <what to do by default>
common_failure_modes: <short list>
routing_or_judgment: <how the next agent should choose>
scope: domain:<name>
confidence: observed | validated
source: synthesized-from-multiple-records
```

Example:

```text
store(
  namespace="domain:release",
  kind="memory",
  title="Release surface checks",
  tags=["domain:release"],
  content="record_type: domain-note\ntopic: release surface\npattern: Version numbers drift in README and announcements before the package changes.\ndefault_practice: Read the version from pyproject.toml, not from older docs.\ncommon_failure_modes: copying an old README badge, counting client prefixes as extra tools\nrouting_or_judgment: Recall this domain note when a task mentions tools, schema, or release notes.\nscope: domain:release\nconfidence: validated\nsource: synthesized-from-multiple-records"
)
```

Do not synthesize a domain note from a single session.

## Handoff

A handoff is coordination state. It expires. It is not a decision.

```text
store(
  namespace="project:demo-app",
  kind="signal",
  title="Review the schema pin note",
  tags=["workflow:release"],
  correlation_id="release-2026-10-07",
  ttl_seconds=86400,
  content="event: review-needed\nsummary: Schema pin note is stored and ready for review.\nowner: reviewer\nnext_action: Recall project:demo-app for the schema pin, then ack this signal.\nscope: project:demo-app"
)
```

`ttl_seconds` or `expires_at` belongs on this call only. Claiming and acknowledging use `claim_signal` and `ack_signal`, documented in [advanced_modes.md](advanced_modes.md).

## Quick classifier

| You have | Store as |
|---|---|
| A choice the user stated | decision, `kind="memory"` |
| A checked failure and fix | gotcha, `kind="memory"` |
| A do-not-cross boundary | constraint, `kind="memory"` |
| A short repeated how-to | procedure, `kind="memory"` |
| A synthesis of several records | domain-note in `domain:<name>` |
| Work for another agent to pick up | handoff, `kind="signal"` |
| A changed fact | do not use these templates with `store`; `revise` the old id |

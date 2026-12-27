# Decision check

`agent-memory-bridge decisions check` compares a change set with the project's current decisions and reports two things:

- **Conflicts**: the change adds, edits or renames a file into a path a decision `forbids`.
- **Reminders**: the change touches a path a decision `applies_to`. The reviewer sees the decision and its reason next to the diff.

It only matches the paths written on a decision. It never guesses from the claim's wording, so every finding points back to a path that is written on a decision.

## 1. Give decisions paths

Decisions are stored as structured records. Add one or both fields, as `|`-separated globs:

```text
record_type: decision
claim: Use pnpm, not npm.
reason: Lockfile drift broke CI twice.
applies_to: package.json | pnpm-workspace.yaml
forbids: package-lock.json | yarn.lock
```

Ask your agent to add them when you state a decision, or to `revise` an existing one. The `amb` skill and the [rules to paste](INTEGRATIONS.md#rules-to-paste) cover this for decisions about specific files.

Globs match like `.gitignore`:

| Glob | Matches |
|---|---|
| `package-lock.json` | that file name at any depth |
| `*.lock` | any `.lock` file at any depth |
| `src/api/**` | everything under `src/api/` |
| `src/api/` | everything under `src/api/` |
| `src/*.ts` | `.ts` files under `src/` (a `*` also crosses `/`) |

Matching is case-sensitive. Deleting a forbidden file is not a conflict.

## 2. Export to the repo

CI has no access to your local store, so the check reads a file in the repo:

```bash
agent-memory-bridge decisions export            # .amb/decisions.md, current namespace
agent-memory-bridge decisions export --namespace project:shop --output docs/decisions.md
```

The file lists live decisions only: replaced (`revise`d), forgotten and expired records are left out. It is plain Markdown, one `##` heading per decision, so a pull request that re-exports shows reviewers exactly which decisions changed. Edit decisions through your agent and export again; hand edits are overwritten on the next export.

## 3. Check

Locally, against the branch you will merge into:

```bash
agent-memory-bridge decisions check --base origin/main
agent-memory-bridge decisions check --base origin/main --fail-on-conflict   # exit 1 on a conflict
agent-memory-bridge decisions check --base origin/main --format json
```

`--base` uses `git diff --name-status <base>...HEAD`. `--changes FILE` (or `-` for stdin) reads the same `STATUS<TAB>PATH` lines from anywhere else.

Exit codes: `0` report printed, `1` conflict with `--fail-on-conflict`, `2` the decisions file or the base ref could not be read.

## 4. GitHub Action

```yaml
# .github/workflows/decisions.yml
on: pull_request
permissions:
  contents: read
  pull-requests: write
jobs:
  decisions:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v6
      - uses: zzhang82/Agent-Memory-Bridge@v0.45.0
        with:
          fail-on-conflict: "false"
```

| Input | Default | Meaning |
|---|---|---|
| `decisions-file` | `.amb/decisions.md` | The exported file. |
| `comment` | `true` | Post one comment, and update the same comment on later pushes. |
| `fail-on-conflict` | `false` | Fail the job on a conflict, so branch protection can block the merge. |
| `github-token` | `github.token` | Reads the pull request's files and writes the comment. |

The action installs AMB from the action's own ref into a temporary virtual environment (Python 3.12 via `actions/setup-python`, without changing the job's Python), reads the changed files from the GitHub API, and writes the report to the job summary. It only comments when a decision applies, or to update its earlier comment. Pull requests from forks get a read-only token: the report still appears in the job summary.

Nothing is sent anywhere but GitHub: the check runs on the runner, against the committed file.

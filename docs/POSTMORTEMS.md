# Postmortems

A postmortem records what went wrong, why, and which test or gate stops it from happening again. AMB numbers them, links them to other records, and shows them to an agent before it changes the same files.

## Write one

From an agent, with `store`:

```text
record_type: postmortem
claim: Two writers lost an update
date: 2026-03-04
cause: The read and the write were in two transactions
bad: https://github.com/example/shop/commit/1111111
good: https://github.com/example/shop/commit/2222222
prevention: test_two_writers runs both at once
applies_to: src/store/*.py | schema.sql
evidence_refs: <id of a record this is about>
```

Or from the command line, on the machine that holds the store:

```text
agent-memory-bridge postmortem add "Two writers lost an update" --cause "..." --applies-to "src/store/*.py"
agent-memory-bridge postmortem update PM-001 --state closed --prevention "test_two_writers runs both at once"
```

| Field | |
|---|---|
| `claim` | Required. What went wrong. |
| `number` | `PM-001` and up in each namespace. AMB assigns it, and does not use a number again. |
| `state` | `open`, `mitigated` or `closed`. `closed` needs a `cause` and a `prevention`. |
| `date` | Today if you leave it out. |
| `applies_to` | Path globs, separated by `\|`, as for [decisions](DECISION-CHECK.md). |
| `evidence_refs` | Records in the same namespace that this is about. |

Text below the fields is kept as it is. A `revise` that sends only fields changes those fields and keeps the text.

## When it comes back

- **Before a file changes.** When an agent is about to change a file that matches `applies_to`, the [reminder](INTEGRATIONS.md) names the postmortem with its cause and prevention, once a session. Cursor shows it right after the first change. A file changed by a shell command is not seen. A client of a [remote authority](REMOTE-DEPLOYMENT.md) does not get this reminder, because it reads the store on the same machine.
- **In `recall`.** A search finds postmortems like any other record, and `tags_any=["kind:postmortem"]` finds only them. A recalled record that a postmortem links to lists it under `postmortems`, with its number, state, cause and author. The link stays when the record is revised.
- **On request.**

```text
agent-memory-bridge postmortem search "lost update"
agent-memory-bridge postmortem list --path src/store/write.py
agent-memory-bridge postmortem show PM-001
```

## Import a folder

```text
agent-memory-bridge postmortem import docs/postmortems
agent-memory-bridge postmortem export docs/postmortems
```

Import keeps the text of each Markdown file and reads these from it:

| Field | From |
|---|---|
| `claim` | The first `#` heading, or the file name |
| `number` | `PM-012` in the heading or the file name. If AMB already used that number, the file gets the next one, and the command says so. |
| `date`, `state`, `applies_to` | Lines such as `Date: 2026-03-04`, `**Status:** Resolved` and `Applies to: src/*.py`. A date in the file name also works. |
| `cause`, `prevention` | The first paragraph under a heading such as "Root cause" or "Prevention" |

A file that is resolved but has no cause or prevention becomes `mitigated`. `README.md`, `index.md` and `template.md` are skipped. Run the import again after you edit files: only those that changed get a new version.

A file is known by its repository, its folder and its name, so `incident.md` in two folders or in two repositories is two incidents. Two checkouts are the same repository when they have the same `origin`. When one of them has no remote `origin`, the first commit decides, and without commits the place on disk. So every clone and worktree can import the same folder, whatever the checkout is called, and a fork or a repository that got a new `origin` address counts as another one. Outside Git a folder is tied to where it is, and a folder that you moved is imported as new. When a file now names another number than the one it was imported as, nothing is imported and the command says which file.

Export writes the same text back, with one newline at the end. Every postmortem gets its own file. When two would get the same name, also when only the case differs or one name is a folder of the other, the second gets its number in front, or moves out of the folder that is in the way.

All names are chosen before the first file is written. Export writes over a file only when AMB has had its text. When you edited an imported file and did not import it yet, nothing is written and the command says which file. A file that AMB does not know stays as it is, and the postmortem gets another name.

Postmortems that did not come from the folder are listed in `.amb-postmortems.json` next to the files, with the id of each record. Keep that file with the folder: with it, an import knows that `incident.md` is a postmortem it already has, and an edit there changes that one. Without it, or in another store, the files are new incidents. If you changed the state in AMB after the import, export names the files whose text still says the old one.

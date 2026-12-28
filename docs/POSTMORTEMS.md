# Postmortems

A postmortem records what went wrong, why, and which test or gate stops it from happening again. AMB numbers them, links them to other records, and can remind an agent of them when it edits the same files.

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

Text below the fields is kept as it is. A `revise` that sends only fields changes those fields and keeps the text. A field without a value, such as `cause:`, empties `cause`, `bad`, `good`, `prevention` or `applies_to`.

## When it comes back

- **When an agent edits a file.** When an edit targets a file that matches `applies_to`, the [reminder](INTEGRATIONS.md) names up to two matching postmortems, each at most once a session, with the cause and prevention when they are recorded. Claude Code and VS Code show it before the edit. Cursor shows it after the edit, and OpenCode adds it to the tool's result or error. AMB installs no hook for file edits in Codex or Cline, so they do not show it. A file changed by a shell command is not seen. A client of a [remote authority](REMOTE-DEPLOYMENT.md) does not get this reminder, because it reads the store on the same machine.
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

A file that is resolved becomes `mitigated` when neither the file nor AMB has a cause and a prevention. `README.md`, `index.md`, `template.md` and empty files are skipped.

A file is known by its repository, its folder and its name, so `incident.md` in two folders or in two repositories is two incidents. Two checkouts are the same repository when they have the same `origin`. When one of them has no remote `origin`, the first commit decides, and without commits the place on disk. So every clone and worktree can import the same folder, whatever the checkout is called, and a fork or a repository that got a new `origin` address counts as another one. Outside Git a folder is tied to where it is, and a folder that you moved is imported as new. When a file now names another number than the one it was imported as, nothing is imported and the command says which file.

Export writes the same text back, with one newline at the end. Every postmortem gets its own file. When two would get the same name, also when only the case differs or one name is a folder of the other, the second gets its number in front, or moves out of the folder that is in the way.

All names are chosen before the first file is written. A file that AMB does not know stays as it is, and the postmortem gets another name.

### When the files and AMB both change

Import and export note in `.amb-postmortems.json`, next to the files, which version each file has the text of. The next run compares the file and AMB with that version:

| Since then | Import | Export |
|---|---|---|
| Nothing changed | Changes nothing | Writes the same text |
| Only the file was edited | Stores a new version, also when the edit goes back to an older text | Stops and names the file |
| Only AMB has something newer | Leaves AMB as it is and names the file | Updates the file |
| Both changed | Stops and names the file | Stops and names the file |

A command that stops has written nothing. After a stop, `postmortem show PM-001` prints the text in AMB. Then choose one:

- To keep the file, also after you merged the two texts in it: `postmortem import <folder> --take incident.md`. The text that AMB had stays as an older version.
- To keep AMB's text: delete the file and export.

An edit changes only the fields whose lines it changed, so a state that was set with `postmortem update` stays when you correct a typo. A line that you delete, such as `Applies to:`, is gone from the record too. If you changed the state in AMB after the import, export names the files whose text still says the old one.

Keep `.amb-postmortems.json` with the folder when you copy or move it. If several checkouts of a repository use one store, commit it, so that it always fits the files. When it is missing, AMB still knows the files that it first imported from that folder. It leaves a file with an older text alone, and it stops at an edited one if the postmortem had more than one text. Files that AMB exported there are new incidents without it, and in another store.

# Scan your agent rules

`agent-memory-bridge scan` reads the instruction files coding agents load and lists the
rules that no longer match the repository. It reads files only: no AMB store, no account,
no network.

```bash
uvx agent-memory-bridge scan            # this folder
uvx agent-memory-bridge scan path/to/repo --json
uvx agent-memory-bridge scan --fail-on-findings   # exit 1 for CI
```

## What it reads

`CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, `.cursorrules`, `.windsurfrules`, `.clinerules`,
`.github/copilot-instructions.md` and `.cursor/rules/*.mdc`, at any depth. A file that is a
symlink to another rule file is read once.

## What it reports

Each finding has the rule's `file:line`.

| Finding | Example |
| --- | --- |
| A path that does not exist | `` `src/runtime/` does not exist ``, with the closest existing path when one is clear |
| A package manager the project does not use | `npm install` in a rule, `pnpm-lock.yaml` next to it |
| A script that is not defined | `pnpm run typecheck`, no `typecheck` in `package.json` |
| A make target that is not defined | `make test-py-3.9`, while the Makefile has `test-py-3.10` to `test-py-3.12` |
| One rule, two values | `Use Node 18` in `CLAUDE.md`, `Use Node 20` in `AGENTS.md` for the same folder |

To keep false alarms low, it skips:

- paths in code blocks, and paths on a line that forbids them ("do not create `src/old.ts`"),
- paths your `.gitignore` covers, such as `dist/`,
- hidden and `_underscore` folders and template names such as `upgrade-vA-B-to-vX-Y.md`,
- paragraphs that point at another repository,
- commands in prose ("published to npm"); only `code spans` and code blocks count,
- `npm install -g` and `npm view`, which do not touch your lockfile,
- `pnpm <name>` when `<name>` is a dependency's binary, such as `pnpm tsx`,
- files in different folders that set different values on purpose, such as a sub-package's own line length.

## On real repositories

On December 19, 2026 we ran it on the agent rule files of 12 open-source AI projects and
checked every finding by hand. It reported 16 findings in 4 projects, and all 16 were real:

| Repository | Commit | Rule files | Findings |
| --- | --- | --- | --- |
| cline/cline | `9989d14323` | 4 | 10 |
| mem0ai/mem0 | `01e71093f8` | 11 | 4 |
| continuedev/continue | `5522c6f44c` | 1 | 1 |
| getzep/graphiti | `cdb6ff9272` | 3 | 1 |
| vercel/ai, archestra-ai/archestra, openai/codex, crewAIInc/crewAI, langchain-ai/langgraph, letta-ai/letta, microsoft/playwright-mcp, modelcontextprotocol/python-sdk | | 30 | 0 |

The findings were rules that describe code which has moved or been removed: a Copilot
instructions file describing a prompt module that no longer exists, a `make` target for a
Python version the project dropped, a script that was never added, and a source file that
moved. A scan with no findings does not prove a file is current; it only checks what a
file can be checked against.

## After a scan

Fix the file, or record the current rule once with
[`agent-memory-bridge decisions import`](../README.md#project-decisions-agent-memory-bridge)
so Claude Code, Cursor and Codex read one version, and the
[GitHub Action](DECISION-CHECK.md) checks pull requests against it.

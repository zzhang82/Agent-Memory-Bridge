# Skill register

Copying a skill to several agents does not show that they have it. The register says which version is current, `verify` finds the agents with another one, and agents record which version they applied.

AMB does not copy skill files. An installer such as `npx skills add` does that. Run these commands on the machine that holds the store.

## Register

```text
agent-memory-bridge skills register skills/deploy --install "npx skills add example/skills@v1.1.0"
agent-memory-bridge skills register skills/          # every skill in the folder
```

| Kept | From |
|---|---|
| `version` | `--version`, else the version in the front matter of `SKILL.md`, else the start of the digest |
| `digest` | SHA-256 over all files of the skill, also those behind a linked folder. Line endings do not count. |
| `scope` | `--scope`: the catalogs that must have it, separated by `\|`. Default: all. |
| `review_by` | `--review-by`. Default: in 180 days. |
| `install` | `--install`: how to get this version. |

A new version is a revision, so `memory trail` shows who changed it. Files that changed under the same version are refused: raise the version first. A single Markdown file works too, for a lesson that has no folder.

The register is in the `global` namespace, because a skill is not tied to one project. `--namespace` changes that.

## Verify

```text
agent-memory-bridge skills verify
agent-memory-bridge skills verify --catalog bot-a=/srv/bot-a/skills --catalog bot-b=/srv/bot-b/skills
```

```text
bot-a: 91 of 91 skills are current
bot-b: 107 of 109 skills are current
- deploy: has 1.0.0, an older version; 1.1.0 is current
- review: missing, 2.1.0 is current
```

It reads and changes nothing. A skill that cannot be read completely, because of a broken link or a link that goes in a circle, is reported and does not count as current. It exits with 1 when a catalog has another version, lacks a skill in its scope, or cannot be found, so a CI job can use it.

Without `--catalog`, it looks at `.claude/skills`, `.codex/skills`, `.cursor/skills` and `.agents/skills` in the current folder and the home folder, and at the [`[skills] catalogs`](CONFIGURATION.md#skills) you configured. A scope can name those as `claude`, `codex`, `cursor` and `agents`. Skills that a client keeps elsewhere, such as in a plugin folder, need `--catalog`.

The [daily report](MEMORY-UPKEEP.md#every-day-without-setting-anything-up) includes the same check for the home folder and the configured catalogs, once a skill is registered.

## Record a use

An agent stores this after it applied a skill, with its own name as `actor`:

```text
record_type: skill-use
skill: deploy
version: 1.1.0
```

Or: `agent-memory-bridge skills use deploy --version 1.1.0 --by bot-a`. One record a day is kept for each agent, skill and version. `skills list` shows the last use by each agent, and `verify` names agents that last used a version that is not current. `recall` with `tags_any=["kind:skill-use"]` returns the records. Other recalls leave them out.

A use is what the agent says about itself. Compare it with `verify`, which reads the files.

## Undo

```text
agent-memory-bridge skills undo deploy
```

The version before the current one becomes current again, and the command prints how to install it. The files stay as they are: `verify` now names every agent that still has the withdrawn version.

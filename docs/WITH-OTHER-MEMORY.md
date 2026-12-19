# Use AMB next to Mem0 or another memory layer

AMB is not a general memory layer. Keep the one you use, and add AMB for the part it does
not cover: the project's decisions.

- **Mem0, Claude Code auto memory, claude-mem and similar tools** remember what the agent
  learns from conversations: your preferences, facts about you and your work. An LLM picks
  what to keep.
- **AMB** keeps the few rules a team stated on purpose ("we use pnpm, not npm, because
  lockfile drift broke CI"), each with its reason. A changed rule is replaced explicitly,
  the old one stays in history and is no longer returned as current, and a GitHub Action
  checks pull requests against the current set.

| | Mem0 and similar | AMB |
| --- | --- | --- |
| What goes in | Facts an LLM extracts from the conversation | Decisions a person stated, in their words, with the reason |
| When something changes | Mem0's extraction is add-only: the new fact is stored next to the old one, and an app can call update or delete explicitly ([Mem0 docs](https://docs.mem0.ai/core-concepts/memory-evaluation)) | `revise` marks the old decision superseded and links it to the new one |
| Where it lives | Mem0 Platform (hosted) or a self-hosted Mem0 server | One local SQLite file that every client shares |
| Pull requests | Not covered | The Action comments when a PR breaks a decision |

## Run both in one client

Claude Code, with the AMB plugin and Mem0's hosted MCP server (the Mem0 command is from
[Mem0's MCP guide](https://docs.mem0.ai/platform/mem0-mcp)):

```text
/plugin marketplace add zzhang82/Agent-Memory-Bridge
/plugin install amb@agent-memory-bridge
```

```bash
npx mcp-add --name mem0-mcp --type http --url "https://mcp.mem0.ai/mcp" --clients "claude code"
```

Cursor (`.cursor/mcp.json`):

```json
{
  "mcpServers": {
    "agent-memory-bridge": { "command": "uvx", "args": ["agent-memory-bridge", "serve"] },
    "mem0-mcp": { "type": "http", "url": "https://mcp.mem0.ai/mcp" }
  }
}
```

## Tell the agent which one to use

With two memory servers, say which one owns what. Add this to `CLAUDE.md`, `AGENTS.md` or
your Cursor rules:

```markdown
## Memory
- Project decisions and team rules: Agent Memory Bridge. Recall before acting on a rule,
  store a decision the user states with its reason, and use `revise` when it changes.
- Personal preferences and facts from our conversations: Mem0.
- If the two disagree about a project rule, the current AMB decision wins.
```

## Move a decision you already have

If a team rule ended up in a general memory, store it in AMB once with its reason, then
delete the copy in the other tool so there is one current version. To start from the rules
already written in `CLAUDE.md`, `AGENTS.md` or ADRs, run
`agent-memory-bridge decisions import`; to find the ones that went out of date, run
`agent-memory-bridge scan`.

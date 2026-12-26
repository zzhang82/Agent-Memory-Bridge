<p align="center">
  <img src="https://raw.githubusercontent.com/zzhang82/Agent-Memory-Bridge/main/assets/amb-hero.zh-CN.png" alt="你的编程 agent 还在照着你已经改掉的规则做事。AMB 让它停下来。旁边是 .amb/decisions.md，列出当前决策和理由；新的 Claude Code 会话只召回当前的认证决策。" width="100%" />
</p>

<h1 align="center">Agent Memory Bridge</h1>

<p align="center"><strong>你的编程 agent 还在照着你已经改掉的规则做事。AMB 让它停下来。</strong></p>

<p align="center">
  一份给编程 agent 用的本地决策日志。每条决策都带着理由。<br />
  你改一次主意，Claude Code、Cursor 和 Codex 拿到的都是新答案。
</p>

<p align="center"><a href="README.md">English</a> · <a href="https://frankzhang.ca/amb/?lang=zh">官网</a> · <a href="https://frankzhang.ca/amb/kitchen/?lang=zh">90 秒小游戏</a> · <a href="docs/COMPARISON.md">对比</a>（英文）</p>

<p align="center">
  <a href="https://pypi.org/project/agent-memory-bridge/"><img src="https://img.shields.io/pypi/v/agent-memory-bridge?label=PyPI&labelColor=0e0f11&color=7b8cff" alt="PyPI" /></a>
  <a href="https://github.com/zzhang82/Agent-Memory-Bridge/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/zzhang82/Agent-Memory-Bridge/ci.yml?branch=main&label=CI&labelColor=0e0f11" alt="CI" /></a>
  <a href="https://github.com/zzhang82/Agent-Memory-Bridge/releases"><img src="https://img.shields.io/github/v/release/zzhang82/Agent-Memory-Bridge?label=release&labelColor=0e0f11&color=7b8cff" alt="GitHub Release" /></a>
  <a href="https://modelcontextprotocol.io"><img src="https://img.shields.io/badge/MCP-server-7b8cff?labelColor=0e0f11" alt="MCP server" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.11%2B-7b8cff?labelColor=0e0f11" alt="Python 3.11+" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-7b8cff?labelColor=0e0f11" alt="MIT License" /></a>
</p>

## 装进 Claude Code

两条命令，不用注册账号。

```text
/plugin marketplace add zzhang82/Agent-Memory-Bridge
/plugin install amb@agent-memory-bridge
```

Cursor、Codex 等其他客户端见[快速上手](#快速上手)。

## 查出已经过时的规则

`scan` 读取 `CLAUDE.md`、`AGENTS.md`、`GEMINI.md`、Cursor 规则和 Copilot 规则，对照仓库本身，列出对不上的地方。它只读文件，不用任何设置，也不联网。用上 AMB 以后，它还会列出仍写着已被替换的决策的行；会话开始时，agent 也会收到提醒。

```bash
uvx agent-memory-bridge scan
```

```text
Scanned 4 rule files: 3 findings.

Points to a file or folder that does not exist (1)
  CLAUDE.md:12  `src/runtime/` does not exist in the repository.
      closest match: src/core/runtime/

Names a package manager the project does not use (1)
  AGENTS.md:31  Says `npm`, but the project is locked with pnpm (`pnpm-lock.yaml`).

Runs a make target that is not defined (1)
  AGENTS.md:40  `make test-py-3.9` is not a target in `Makefile`.
      closest match: test-py-3.12
```

在 12 个开源 AI 项目上，`scan` 在其中 4 个里找到 16 条过时的规则，每条都人工核对过。详见 [Scan your agent rules](docs/SCAN.md)（英文）。

## AMB 做什么

- **记下你定了什么，以及为什么。** 在对话里说一次就行：*"用 pnpm，不用 npm，因为 lockfile 漂移把 CI 搞挂过。"* agent 用你的原话作为来源存下这条决策，并用一句话告诉你。它不会让你确认。
- **你改主意，旧规则就退场。** 新决策取代旧决策。旧的留在历史里，但召回时不再作为当前答案返回。只有新决策和已存的决策冲突时，agent 才问你一次。
- **每个工具读同一份日志。** Claude Code、Cursor、Codex、Cline、VS Code 和 OpenCode 读同一个本地 SQLite 存储。默认设置下，数据不离开你的机器。
- **检查你的 pull request。** PR 碰到某条决策禁止的文件时，GitHub Action 会留言，并引用理由。
- **从你已经写好的规则开始。** `decisions import` 把 `CLAUDE.md`、`AGENTS.md` 和 ADR 里的规则变成决策。

## 跑出来的数字，答错的也公开

| 结果 | 对比 | 测的是什么 |
|---|---|---|
| 前 3 条里出现旧决策：**0%** | 把每个版本都存下来：79% | 24 条各改过一次的决策，48 个问题 |
| [LoCoMo](https://github.com/snap-research/locomo) 前 10 条命中：**71%** | 普通 BM25：60% | 10 段长对话，1,536 个问题 |
| 过时规则：**16** 条 | 分布在 12 个项目中的 4 个 | 在开源 AI 项目上跑 `scan`，每条人工核对 |

在第一组问题上，AMB 还有 83% 的问题在前 3 条里给出当前决策。两项基准都不用大模型，也不用向量，各一条命令就能重跑。完整表格、方法和测不到的地方见 [Benchmarks](docs/BENCHMARKS.md)（英文）。

## 为什么不直接写在 CLAUDE.md 里？

CLAUDE.md 留着写怎么构建和测试。决策不一样，因为决策会变。

| | `CLAUDE.md` 和 `AGENTS.md` | AMB |
|---|---|---|
| 决策变了 | 旧的那行一直在，直到有人发现并删掉。 | 新决策取代旧的。旧的留在历史里，但不再作为当前答案返回。 |
| 为什么这么定 | 很少写下来。 | 每条决策都带着你的原话、理由和来源。 |
| 谁在读 | 看工具。没有 `CLAUDE.md` 时，Claude Code 才读 `AGENTS.md`。 | Claude Code、Cursor、Codex、Cline、VS Code 和 OpenCode 读同一个本地库。 |
| Pull request | 没人对照检查。 | GitHub Action 在 PR 违反某条决策时留言，并引用理由。 |

AMB 保存决策的方式和[架构决策记录（ADR）](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions)一样。想和 Mem0 或其他记忆层一起用，见 [Use AMB next to Mem0](docs/WITH-OTHER-MEMORY.md)（英文）。

## 60 秒看效果

这个示例用三个独立进程共用一个临时存储，不会碰你真正的记忆。

```bash
uv run --no-project --with agent-memory-bridge python examples/quickstart/changed_decision.py
```

```text
Session 1: the team decides on an error format
  stored 20261214074930154371-0bf62bf6

Session 2: mobile v1 is retired, so the decision changes
  20261214074930154371-0bf62bf6 replaced by 20261214074931059664-5aa1f7ff

Session 3: a cold session asks in plain words
  records returned: 1
  record_type: decision
  claim: API errors return RFC 9457 problem+json.
  reason: Mobile v1 is retired and every client now parses problem+json.
  supersedes: 20261214074930154371-0bf62bf6
  lineage: intact

Old rule returned: no
```

冷启动的会话只拿到一个答案：当前规则、它的理由，以及它取代了哪一条规则。

<p align="center">
  <a href="https://frankzhang.ca/amb/kitchen/?lang=zh"><img src="https://raw.githubusercontent.com/zzhang82/Agent-Memory-Bridge/main/assets/amb-kitchen.zh-CN.png" alt="AMB Kitchen，90 秒浏览器小游戏：召回已存的决策只要 0.6 秒，重做要 7 秒，并且要抓住那条已经被替换的决策。" width="880" /></a>
</p>

## 快速上手

你需要 [uv](https://docs.astral.sh/uv/)。其他安装方式见[进阶用法](#进阶用法)。下面所有客户端共用 `~/.local/share/agent-memory-bridge` 里的同一个本地存储，所以你在 Claude Code 里定下的决策，在 Cursor 和 Codex 里也有。

### 1. 把服务器加进你的 agent

Claude Code 装插件。插件包含服务器、提醒 agent 什么时候去查的 hook，以及 `amb` 技能。

```text
/plugin marketplace add zzhang82/Agent-Memory-Bridge
/plugin install amb@agent-memory-bridge
```

只要服务器、不要 hook 的话，运行 `claude mcp add amb -- uvx agent-memory-bridge serve`。

Cursor（`.cursor/mcp.json`）和大多数其他 MCP 客户端，加上这一项：

```json
{
	"mcpServers": {
		"agent-memory-bridge": { "command": "uvx", "args": ["agent-memory-bridge", "serve"] }
	}
}
```

Codex（`~/.codex/config.toml`）加上这一项：

```toml
[mcp_servers.agent-memory-bridge]
command = "uvx"
args = ["agent-memory-bridge", "serve"]
```

更多客户端、远程部署和命令的准确格式见 [Integrations](docs/INTEGRATIONS.md)（英文）。

### 2. 告诉 agent 什么时候用它

装了 Claude Code 插件的话，跳过这一步，插件的 hook 和技能会做这件事。

单独一个 MCP 服务器只是多了几个工具。把下面这段规则贴进 `CLAUDE.md`、`AGENTS.md` 或 Cursor 规则，agent 才会去查：

```markdown
## Project decisions (Agent Memory Bridge)
- Before starting a task, call `recall` with namespace `project:<this repo's folder name>` (lowercase, with hyphens; in a Git worktree, the main checkout's folder) and the task as the query. Follow current decisions. Each one includes its reason.
- When I state a decision ("from now on X, because Y"), `recall` the topic first. If nothing conflicts, `store` it right away as `record_type: decision`, `claim: ...`, `reason: ...` with my words as the source. Don't ask. If it is about specific files, add `applies_to: <path globs>` or `forbids: <path globs>`.
- If it replaces or contradicts a current decision, ask me once, then call `revise` on the old record instead of storing a second one.
- After a `store` or `revise`, tell me in one line what you saved or replaced.
- Store a gotcha only after you reproduced and fixed it. Never store your own guesses.
```

想把提醒放进 hook 而不是规则文件，运行 `triggers install <client>`，见[进阶用法](#进阶用法)。

想让 agent 掌握完整做法，再装上 `amb` 技能。Claude Code、Codex、Cursor 和其他能加载技能的 agent 都能用：

```bash
npx skills add zzhang82/Agent-Memory-Bridge --skill amb
```

### 3. 试一下

在一个会话里说：*"用 pnpm，不用 npm，因为 lockfile 漂移把 CI 搞挂过。记住这条。"*

开一个新会话，让 agent 加一个依赖。它会召回这条规则，用 pnpm。之后改主意：*"我们换成 bun 了，修改包管理器那条决策。"* 新会话就只拿到 bun 那条。

### 4. 查看或撤销存下的内容

在项目文件夹里运行：

```bash
uvx agent-memory-bridge memory list                   # 这个项目存了什么
uvx agent-memory-bridge memory show <id>              # 看一条，带理由
uvx agent-memory-bridge memory forget <id> --dry-run  # 先看撤销它会动到什么
uvx agent-memory-bridge memory forget <id>            # 撤销它
```

故意没有 `memory store` 命令。决策要以你的原话为来源，所以由 agent 在你说出来的时候存。`uvx agent-memory-bridge first-run` 会显示库在哪里，以及问一个示例问题能拿回什么。它不存任何记忆。

### 5. 导入你已经写好的规则

在项目根目录运行 `uvx agent-memory-bridge decisions import`。它列出在 `CLAUDE.md`、`AGENTS.md` 和 ADR（`docs/adr` 和 `docs/decisions`）里找到的规则，每条带文件和行号。你选之前什么都不存。`--only 1,3,5-7` 存这几条，`--yes` 全部存下。再跑一次会跳过已经存过的。

## 用决策检查 pull request

给决策加上它管的路径，写成 `applies_to:` 或 `forbids:` 的 glob。比如 pnpm 那条可以写 `forbids: package-lock.json | yarn.lock`。把当前决策导出到仓库里并提交：

```bash
uvx agent-memory-bridge decisions export   # 写出 .amb/decisions.md
```

然后加上 GitHub Action。PR 新增或修改了某条决策禁止的文件时，它留一条评论。它也会提醒 reviewer 哪些决策管着改动的文件，每条带理由。没有相关决策时，它不出声。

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
      - uses: zzhang82/Agent-Memory-Bridge@v0.44.1
```

推送之前，运行 `agent-memory-bridge decisions check --base origin/main` 能看到同样的报告。匹配规则和选项见 [Decision check](docs/DECISION-CHECK.md)（英文）。

## 和其他方案的对比

CLAUDE.md 仍然适合写怎么构建和测试。AMB 管的是会变的决策。下表根据各项目 2026 年 12 月的官方文档整理，来源和细节见[对比](docs/COMPARISON.md)（英文）。

| | `CLAUDE.md` 和规则文件 | Claude Code 自动记忆 | mem0 和 OpenMemory | claude-mem | Trail-Code | **AMB** |
|---|---|---|---|---|---|---|
| 谁决定存什么 | 你，手动编辑文件 | Claude | LLM 抽取事实 | 每个会话自动记录 | 你开口，agent 写下来 | **你说出来，agent 存下，只有冲突时才问** |
| 决策变了 | 手动改。两条规则冲突时，agent 可能随便选一条。 | 让 Claude 合并或删掉过时的笔记 | 新事实加进来，旧的还在 | 没有写明 | `--replaces` 让旧的那条退场，文件留着 | **`revise` 取代旧的。旧规则不再被召回，历史保留。** |
| 规则带不带理由 | 你写了才有 | 有时有 | 没有 | 在摘要里 | 带：定了什么、排除了什么、要小心什么 | **总是带：主张、理由和来源** |
| Claude Code、Cursor 和 Codex 共用 | 部分可以：没有 `CLAUDE.md` 时，Claude Code 才读 `AGENTS.md` | 只有 Claude Code | 可以，通过 MCP | 以 Claude Code 为主 | 可以，通过仓库里的文件 | **可以，一个本地库，通过 MCP** |
| 存在哪里 | 你的仓库 | `~/.claude` | 托管服务，或用 Docker 自建 | 本地 SQLite | 仓库里的文件，通过 Git 共享 | **本地 SQLite，不用账号** |

Trail-Code 和 AMB 最像，而且功能更多：它还会画代码地图。团队想把经验当成一个仓库里的文件来评审和共享，选它。想让所有项目和工具共用一个库，并且说出决策 agent 就直接存下，选 AMB。

AMB 只存你说过的话，以及复现过的坑，每条都带来源。agent 不存自己的猜测。召回结果保持精简，之后也不用清理。

## 其他功能

- **带超时的 agent 交接。** 一个 worker 领取一个短期的交接项，并行的 agent 就不会做同一个任务。
- **记录多步任务。** 设置 `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1` 后，AMB 会记录多步任务的进度、核实过的结果，以及显示哪些记忆被用到的凭据。
- **客户端配置。** `connect` 会配置 Claude Code、Cursor、Codex、Cline 和 VS Code，并检查连接。`triggers install` 给每个客户端加上提醒。
- **只读视图。** `explore` 显示 AMB 对一个项目知道什么。`inspect` 显示某条记录为什么会被一次查询召回。

[术语表](docs/GLOSSARY.md)（英文）把这些名字对应到代码和 MCP 里的术语，比如 `namespace`、`supersedes`、`signal` 和 `lease_seconds`。

## 进阶用法

<details>
<summary>不用 uv 安装、绑定项目、手动存一条决策</summary>

AMB 需要 **Python 3.11+** 和 Git。

当前包/源码版本：`0.44.1`。

不用 uv 的话，装进虚拟环境，再把客户端指向它：

```bash
python3 -m venv .amb-venv
.amb-venv/bin/python -m pip install agent-memory-bridge==0.44.1
.amb-venv/bin/python -m agent_mem_bridge project init . --yes
.amb-venv/bin/python -m agent_mem_bridge doctor
```

下面命令里的 `<venv-python>` 在 Linux 和 macOS 上就是 `.amb-venv/bin/python`。源码检出请改用 `<venv-python> -m pip install -e .`，不要装固定版本的包。

`project init` 会识别 Git 仓库并建议一个 namespace，比如 `project:my-app`。加 `--yes` 不再询问，加 `--dry-run` 只预览不写入。它不会从文件里学习决策。之后 `project resolve .` 会返回这个 namespace。

用同一个持久的 `AGENT_MEMORY_BRIDGE_HOME` 运行 `<venv-python> -m agent_mem_bridge`。用 `connect <client> --yes` 和 `triggers install <client> --yes` 配置客户端，或者照 [Integrations](docs/INTEGRATIONS.md) 手写命令。客户端能列出 `store` 和 `recall` 就说明连上了。

手动存一条决策，用这些字段调用 `store`：

```text
record_type: decision
claim: Merge pull requests only after CI is green on the target branch.
reason: Broken main blocked two releases this month.
```

最早的双进程录制在 [examples/demo/first-win-demo.cast](examples/demo/first-win-demo.cast)，用 `python ./scripts/build_first_win_cast.py` 重新生成。

</details>

<details>
<summary>连接客户端、安装提醒、使用已有的存储目录</summary>

连接一个客户端并检查连接：

```bash
<venv-python> -m agent_mem_bridge connect claude-code --yes
<venv-python> -m agent_mem_bridge connect cursor --yes
<venv-python> -m agent_mem_bridge connect codex --yes
<venv-python> -m agent_mem_bridge connect cline --config-path ~/.cline/data/settings/cline_mcp_settings.json --yes
<venv-python> -m agent_mem_bridge connect vscode --yes
<venv-python> -m agent_mem_bridge connect cursor --check
```

`connect` 会写 `.mcp.json`（Claude Code 或 VS Code Copilot）、`.cursor/mcp.json`、`.codex/config.toml`、`.vscode/mcp.json` 或 Cline 的设置文件。要把客户端指向远程 HTTP 服务器，运行 `connect <client> --url <url> --token-file <path> --scope user`。在项目范围写 token 需要加 `--allow-project-token`。把那个配置文件加进 `.gitignore`，不要提交。

安装提醒，并查看各客户端支持哪种 hook：

```bash
<venv-python> -m agent_mem_bridge triggers matrix
<venv-python> -m agent_mem_bridge triggers install claude-code --yes
<venv-python> -m agent_mem_bridge triggers install cursor --yes
<venv-python> -m agent_mem_bridge triggers test claude-code
```

`triggers install` 会给每个客户端写 hook 和规则文件，比如 `.claude/settings.json`、`.cursor/hooks.json` 和 `AGENTS.md`。`connect` 或 `triggers install` 新建的文件会让 Git 工作区变脏。在你提交这些文件或把它们加进 `.gitignore` 之前，`explore` 和 `inspect` 会报告 `dirty_worktree`。

如果你在 `~/.codex/mem-bridge` 有旧的存储，v0.36 及之后不会自动打开它。把 `AGENT_MEMORY_BRIDGE_HOME` 设成那个目录，或者把它复制到 `~/.local/share/agent-memory-bridge`。步骤见[配置指南](docs/CONFIGURATION.md)（英文）。

两个技能放在 [plugins/amb/skills](plugins/amb/skills)，版本号跟包一致。`amb` 是日常用法，`amb-connect` 管安装、连接和排障。Claude Code 插件已经包含这两个技能。其他 agent 这样装：

```bash
npx skills add zzhang82/Agent-Memory-Bridge --skill amb
npx skills add zzhang82/Agent-Memory-Bridge --skill amb-connect
```

想看 AMB 知道什么、某条记录为什么被召回，运行只读视图：

```bash
<venv-python> -m agent_mem_bridge explore --namespace project:my-app
<venv-python> -m agent_mem_bridge inspect \
  --namespace project:my-app \
  --query "What is required before we merge a pull request?"
```

关于仓库的事实来自一个干净的 Git 提交。HEAD 变了或工作区有改动时，刷新一下。已存的决策不会变。

```bash
<venv-python> -m agent_mem_bridge bootstrap-repo . --namespace project:my-app
```

`doctor` 和 `verify` 检查服务器的前置条件，不能证明客户端已经加载了 MCP 配置。

</details>

## 远程服务器

AMB 默认作为本地 stdio 进程运行。你也可以通过 Streamable HTTP 运行，并加一个可选网关。网关给每个客户端一个 Bearer token 和四种角色之一：`admin`、`writer`、`reader` 或 `orchestrator`。每个 token 限定在 `project:*` 这样的 namespace 里。审计记录以 JSONL 写到 stdout、stderr 或文件，不写进数据库。服务器、NAS 或容器的部署见 [Remote Deployment](docs/REMOTE-DEPLOYMENT.md)（英文）。

## 信任与隐私

AMB 不需要托管的记忆服务。它把决策和交接信号、从仓库读出的事实分开存，并记录每条决策的来源。它拒收原始对话记录、隐藏推理和内联的文件内容。准确的规则见 [Trust Boundary](docs/TRUST-BOUNDARY.md) 和 [Authority Contract](docs/AUTHORITY-CONTRACT.md)（英文）。

不要用 AMB 存 linter 规则或语法约定。如果 agent 同一个机械错误犯两次，加一条 linter 规则、类型检查或 pre-commit hook。AMB 留给代码表达不了的理由。见 [Memory Hygiene](docs/MEMORY-HYGIENE.md)（英文）。

## MCP 工具

AMB 提供 **13 个公开 MCP 工具**：

- `store`、`recall`、`browse` 和 `stats`
- `forget`、`feedback`、`promote`、`annotate`、`revise` 和 `export`
- `claim_signal`、`extend_signal_lease` 和 `ack_signal`

运行记录工具（`begin_run`、`record_run_event`、`get_run` 和 `complete_run`）默认关闭，这样不会占用每个会话的上下文。设置 `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1` 打开，一共 17 个工具。已存的运行记录无论开关都保留。配置、`explore`、`inspect` 和报告都留在命令行里。

协议缓存契约：discovery 使用 `300000/public`，工具列表使用 `0/private`。见 [MCP 兼容性](docs/MCP-2026-COMPATIBILITY.md)（英文）。

## 当前状态

版本 `0.44.1`，数据库 schema v12。AMB 没有自动学习，只存你或你的 agent 让它存的东西。当前的证据和已知限制见[生产状态](docs/PRODUCTION-STATUS.md)（英文）。发布的版本在 [GitHub Releases](https://github.com/zzhang82/Agent-Memory-Bridge/releases)。

| 文档 | 内容 |
|---|---|
| [Architecture](docs/ARCHITECTURE.md) | 各部分怎么组合、数据怎么流动 |
| [Glossary](docs/GLOSSARY.md) | 功能名对应的代码和 MCP 术语 |
| [Configuration](docs/CONFIGURATION.md) | 所有配置项 |
| [Install for Agents](INSTALL_FOR_AGENTS.md) | 完整安装步骤，给 agent 照着做 |
| [Knowledge Explorer](docs/KNOWLEDGE-EXPLORER.md) | 只读的项目视图 |
| [Examples](examples/README.md) | 演示和示例输出 |

## 参与贡献

提交 PR 之前请先读 [CONTRIBUTING.md](CONTRIBUTING.md)。安全问题请按 [SECURITY.md](SECURITY.md) 报告。

以 [MIT](LICENSE) 许可发布。

<!-- mcp-name: io.github.zzhang82/agent-memory-bridge -->

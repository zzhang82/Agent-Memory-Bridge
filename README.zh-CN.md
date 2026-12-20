<p align="center">
  <img src="https://raw.githubusercontent.com/zzhang82/Agent-Memory-Bridge/main/assets/amb-hero.zh-CN.png" alt="规则只改一次，每个 agent 都按新的来。AMB 保存当前决策和理由，Claude Code、Cursor、Codex 和 PR 检查都读同一份。" width="100%" />
</p>

<h1 align="center">Agent Memory Bridge</h1>

<p align="center"><strong>你早就改了的规则，编码 agent 还在照旧执行。AMB 让它停下来。</strong></p>

<p align="center">
  AMB 是给编码 agent 用的决策日志。每条决策都带理由。新决策会取代旧决策。<br />
  Claude Code、Cursor 和 Codex 读的是同一份当前日志，GitHub Action 用它检查每个 PR。
</p>

<p align="center"><a href="README.md">English</a> · <a href="https://frankzhang.ca/amb/?lang=zh">官网</a> · <a href="https://frankzhang.ca/amb/kitchen/?lang=zh">90 秒小游戏</a> · <a href="docs/COMPARISON.md">对比</a>（英文）</p>

<p align="center">
  <a href="https://pypi.org/project/agent-memory-bridge/"><img src="https://img.shields.io/pypi/v/agent-memory-bridge?logo=pypi&logoColor=white" alt="PyPI" /></a>
  <a href="https://modelcontextprotocol.io"><img src="https://img.shields.io/badge/MCP_Server-Enabled-4A90E2?logo=protocolsdotio&logoColor=white" alt="MCP Server" /></a>
  <a href="https://github.com/zzhang82/Agent-Memory-Bridge/actions/workflows/ci.yml"><img src="https://github.com/zzhang82/Agent-Memory-Bridge/actions/workflows/ci.yml/badge.svg" alt="CI" /></a>
  <a href="https://github.com/zzhang82/Agent-Memory-Bridge/releases"><img src="https://img.shields.io/github/v/release/zzhang82/Agent-Memory-Bridge?logo=github&color=2ea44f" alt="GitHub Release" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-2ea44f.svg" alt="MIT License" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.11%2B-3776AB.svg" alt="Python 3.11+" /></a>
</p>

**在 Claude Code 里安装**（两条命令，不用注册账号）：

```text
/plugin marketplace add zzhang82/Agent-Memory-Bridge
/plugin install amb@agent-memory-bridge
```

Cursor、Codex 和其他客户端：见[快速上手](#快速上手)。

**或者先检查你已有的规则。** 不用任何设置，只读文件：

```bash
uvx agent-memory-bridge scan
```

它读取 `CLAUDE.md`、`AGENTS.md`、`GEMINI.md`、Cursor 和 Copilot 的规则文件，列出指向已经不存在的文件或目录的规则、和 lockfile 对不上的包管理器命令、没有定义的脚本和 make 目标，以及两个文件里数值不一致的同一条规则，每条都带 `文件:行号`。我们在 12 个开源 AI 项目上跑过，在其中 4 个里找到 16 条过时的规则，每条都人工核对过。详见 [Scan your agent rules](docs/SCAN.md)。

## 现在就能做到的

下面每一项在当前版本里都能用：

- **记下你定了什么，以及为什么。** 说一句 *"我们用 pnpm 不用 npm，因为 lockfile 漂移把 CI 搞挂过"*。agent 会把这条决策和你的原话一起存下，并用一句话告诉你。它不会让你确认。
- **你改主意，旧规则就退场。** 新决策取代旧决策。只有新决策和已存的决策冲突时，agent 才问你一次。下一个会话只拿到一个答案。
- **每个工具读同一份日志。** Claude Code、Cursor、Codex、Cline、VS Code 和 OpenCode 读同一个本地 SQLite 存储。默认的本地设置下，数据不离开你的机器。
- **检查你的 PR。** PR 新增了某条决策禁止的文件时，GitHub Action 会留言，并引用那条决策的理由。
- **从你已经写好的规则开始。** `decisions import` 把 `CLAUDE.md`、`AGENTS.md` 和 ADR 里的规则变成决策。

## 基准测试

- **决策改了之后：** 24 条各改过一次的项目决策（48 个问题）上，AMB 有 83% 的问题在前 3 条里给出当前决策，而且从来没有返回过已被取代的旧决策。用同样的检索、但把每个版本都存下来（只增不改的记忆就是这样），有 79% 的问题在前 3 条里出现了旧决策。
- **检索质量：** 在公开基准 [LoCoMo](https://github.com/snap-research/locomo)（10 段长对话、1,536 个问题）上，AMB 默认的检索有 71% 的问题能在前 10 条结果里找到包含答案的那句对话。同样的文本用普通 BM25 是 60%。

两项都不用 LLM，也不用向量，各一条命令就能复跑。完整表格、方法和测不到的地方见 [Benchmarks](docs/BENCHMARKS.md)。

## 为什么不直接用 CLAUDE.md？

构建和测试命令继续放在 `CLAUDE.md`。决策不一样，因为决策会变。

决策变了，规则文件里的旧那行还在，要你自己找出来删掉。理由很少写下来。每个工具读自己的文件，也没人拿它去检查 PR。

AMB 记决策的方式和[架构决策记录（ADR）](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions)一样。被推翻的决策标记为"已取代"，留在历史里，但不再作为当前决策返回。agent 在每个工具里读这份日志，GitHub Action 在每个 PR 上读这份日志。和 Claude Code 自带记忆、mem0、claude-mem 的对比见[和其他方案的对比](#和其他方案的对比)。

## 60 秒看效果

三个独立进程共用一个临时存储，不会碰你真正的记忆：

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

冷启动的第三个会话用大白话提问，只拿到一个答案：当前规则、它的理由，以及它替换掉的是哪一条。

<p align="center">
  <a href="https://frankzhang.ca/amb"><img src="https://raw.githubusercontent.com/zzhang82/Agent-Memory-Bridge/main/assets/readme-loop-v2.gif" alt="一次 AMB MCP 会话的回放：会话 1 存下一条带理由和来源的决策，会话结束，冷启动的会话 2 召回同一条记录，lineage 完整，recheck 为 current。" width="880" /></a>
</p>
<p align="center"><a href="https://frankzhang.ca/amb/kitchen/?lang=zh"><strong>玩 90 秒小游戏 → frankzhang.ca/amb/kitchen</strong></a> · <a href="https://github.com/zzhang82/Agent-Memory-Bridge/blob/main/assets/readme-loop-v2.mp4">MP4</a></p>

## 快速上手

需要先装 [uv](https://docs.astral.sh/uv/)（不用 uv 的话见[进阶用法](#进阶用法)里的其他安装方式）。下面所有客户端共用 `~/.local/share/agent-memory-bridge` 里的同一个本地存储，所以在 Claude Code 里定下的决策，在 Cursor 和 Codex 里也认。

**1. 把服务器加到你的 agent**

Claude Code，装插件（服务器加上提醒 agent 什么时候去查的 hooks）：

```text
/plugin marketplace add zzhang82/Agent-Memory-Bridge
/plugin install amb@agent-memory-bridge
```

只装服务器：`claude mcp add amb -- uvx agent-memory-bridge serve`。

Cursor（`.cursor/mcp.json`），以及大多数其他 MCP 客户端：

```json
{
  "mcpServers": {
    "agent-memory-bridge": { "command": "uvx", "args": ["agent-memory-bridge", "serve"] }
  }
}
```

Codex（`~/.codex/config.toml`）：

```toml
[mcp_servers.agent-memory-bridge]
command = "uvx"
args = ["agent-memory-bridge", "serve"]
```

更多客户端、远程部署和准确的命令形式见[集成文档](docs/INTEGRATIONS.md)。

**2. 告诉 agent 什么时候用它**

装了 Claude Code 插件可以跳过这一步，插件的 hooks 会做这件事。只装 MCP 服务器的话，它只是多了几个工具。把下面这段贴进 `CLAUDE.md`、`AGENTS.md` 或 Cursor 规则里，agent 才会真的去查：

```markdown
## Project decisions (Agent Memory Bridge)
- Before starting a task, call `recall` with namespace `project:<this repo's folder name>` and the task as the query. Follow current decisions; each one includes its reason.
- When I state a decision ("from now on X, because Y"), `recall` the topic first. If nothing conflicts, `store` it right away as `record_type: decision`, `claim: ...`, `reason: ...` with my words as the source; don't ask. If it is about specific files, add `applies_to: <path globs>` or `forbids: <path globs>`.
- If it replaces or contradicts a current decision, ask me once, then call `revise` on the old record instead of storing a second one.
- After a `store` or `revise`, tell me in one line what you saved or replaced.
- Store a gotcha only after you reproduced and fixed it. Never store your own guesses.
```

想用 hook 自动提醒、而不是写在规则文件里？用 `triggers install <client>`，见[进阶用法](#进阶用法)。

**3. 试一下**

在一个会话里说：*“我们用 pnpm，不用 npm，因为 lockfile 漂移让 CI 挂过两次。记住这条。”*

开一个新会话，让 agent 加一个依赖。它应该会召回这条规则并使用 pnpm。之后改主意（*“我们换成 bun 了，更新包管理器那条决策”*），新会话就只会拿到 bun 那条。

**4. 导入你已经写下的规则**

在项目根目录运行 `uvx agent-memory-bridge decisions import`，它会列出 `CLAUDE.md`、`AGENTS.md` 和 ADR（`docs/adr`、`docs/decisions`）里的规则，每条带文件和行号。你挑之前什么都不保存：`--only 1,3,5-7` 保存这几条，`--yes` 全部保存。重复运行会跳过已经保存的。

## 在 PR 上检查决策

给决策写上它覆盖的路径，用 `applies_to:` 或 `forbids:` 加路径通配（上面 pnpm 那条可以写 `forbids: package-lock.json | yarn.lock`）。把当前决策导出到仓库并提交：

```bash
uvx agent-memory-bridge decisions export   # 写入 .amb/decisions.md
```

再加上 GitHub Action。每个 PR 如果新增或修改了某条决策禁止的文件，它会留一条评论；改到某条决策覆盖的文件时，它会把这条决策和原因提醒给审阅的人。没有相关决策时不留评论。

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
      - uses: zzhang82/Agent-Memory-Bridge@v0.43.0
```

推送前运行 `agent-memory-bridge decisions check --base origin/main`，会打印同样的报告。匹配规则和选项见 [决策检查](docs/DECISION-CHECK.md)。

## 和其他方案的对比

`CLAUDE.md` 仍然适合放构建和测试方法。AMB 用来放会变的决策。下表根据各项目自己的文档整理，截至 2026 年 12 月；来源和细节见[对比文档](docs/COMPARISON.md)（英文）。

| | `CLAUDE.md` / 规则文件 | Claude Code auto memory | mem0 / OpenMemory | claude-mem | **AMB** |
|---|---|---|---|---|---|
| 谁决定记什么 | 你，手动改文件 | Claude 自己 | LLM 自动抽取 | 自动记录整个会话 | **你说了算，agent 直接存，冲突才问** |
| 决策变了怎么办 | 手动改；两条冲突时 agent 可能随便挑一条 | 提醒 Claude 合并或删掉过时笔记 | 只增不改，旧的一直在 | 没有说明 | **`revise` 替换，旧规则不再被召回，历史保留** |
| 规则带不带理由 | 看你写没写 | 有时候 | 不带 | 在摘要里 | **总是带：claim + reason + 来源** |
| Claude Code、Cursor、Codex 共用 | 每个工具一份文件 | 只有 Claude Code | 可以，走 MCP | 以 Claude Code 为主 | **可以，一个本地存储走 MCP** |
| 存在哪 | 你的仓库 | `~/.claude` | 云端，或自建 Docker | 本地 SQLite | **本地 SQLite，不用账号** |

AMB 只存你说过的话和复现过的坑，每条都带来源。agent 不存自己的猜测，只有新决策要替换旧决策时才问你一次。这是刻意的：召回结果很短，以后也不用清理。

## 还能做什么

1. **决策与规则**：一条已确认的决策和它的理由，让下一次会话知道代码*为什么*这样写。
2. **替换过时决策**：被替换的规则默认不再浮出，但保留在变更历史里。
3. **带超时的 agent 交接**：一个工作进程认领短期交接项，避免并行 agent 争抢同一任务。
4. **工作运行记录与回执**（需设置 `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1` 开启）：记录多步任务进展、验证结果，以及哪些记忆曾被展示的回执。
5. **客户端配置与提醒**：`connect` 一键配置 Claude Code、Cursor、Codex、Cline 和 VS Code 并检查连接；`triggers install` 安装各客户端的提醒。

如果你在阅读 Python 源码或原始 MCP JSON，请参阅[日常用语与代码术语对照表](docs/GLOSSARY.md)了解精确的代码与协议字段名（如 `namespace`、`supersedes`、`signal`、`lease_seconds`、`episode`、`attestation`）。

## 进阶用法

<details>
<summary>其他安装方式、项目绑定，以及最初的双进程闭环</summary>

AMB 需要 **Python 3.11+** 和 Git。

当前包/源码版本：`0.43.0`。

不用 uv 的话，装进一个虚拟环境，再让客户端指向它：

```bash
python3 -m venv .amb-venv
.amb-venv/bin/python -m pip install agent-memory-bridge==0.43.0
.amb-venv/bin/python -m agent_mem_bridge project init . --yes
.amb-venv/bin/python -m agent_mem_bridge doctor
```

后文命令里的 `<venv-python>` 在 Linux 和 macOS 上指 `.amb-venv/bin/python`。`project init` 检测 Git 仓库并建议一个类似 `project:my-app` 的 namespace；它支持用 `--yes` 进行非交互式执行，或用 `--dry-run` 在不写入的情况下预览。它不会从代码树学习决策。绑定之后，`project resolve .` 返回该 namespace。

用持久的 `AGENT_MEMORY_BRIDGE_HOME` 运行 `<venv-python> -m agent_mem_bridge`。用 `connect <client> --yes`（以及 `triggers install <client> --yes`）配置客户端，或按[集成文档](docs/INTEGRATIONS.md)手工写入命令形式。客户端列出 `store` 和 `recall` 时，连接才算成立。

用 `store` 保存一条已确认的决策：

```text
record_type: decision
claim: Merge pull requests only after CI is green on the target branch.
reason: Broken main blocked two releases this month.
```

自由格式的 `kind="memory"` 笔记依然可以被 `recall` 召回，而 `explore` 和 `inspect` 会列出声明了 `record_type: decision` 或 `record_type: constraint` 的记录。

最初的证明是一段本地 stdio 录制：一个进程存下一条决策，同一个 AMB home 上的第二个进程召回主张和理由。来源是 [examples/demo/first-win-demo.cast](examples/demo/first-win-demo.cast)，用 `python ./scripts/build_first_win_cast.py` 重新生成。上面的动画是从已安装的服务器捕获的一次 MCP 会话的回放，录自早期版本的 [frankzhang.ca/amb](https://frankzhang.ca/amb)。

```text
# Session A: store one explicit decision
namespace: project:checkout-app
claim: Merge pull requests only after CI is green on the target branch.
reason: Broken main blocked two releases this month.
stored: true

# Session B: a second stdio process, same home, recall at start
query: What is required before we merge a pull request?
claim: Merge pull requests only after CI is green on the target branch.
reason: Broken main blocked two releases this month.
same_record: true
fresh_process: true
```

</details>

<details>
<summary>客户端、触发器、已有 home，以及可选审阅</summary>

用一条命令配置支持的客户端，并运行三层连接检查：

```bash
<venv-python> -m agent_mem_bridge connect claude-code --yes
<venv-python> -m agent_mem_bridge connect cursor --yes
<venv-python> -m agent_mem_bridge connect codex --yes
<venv-python> -m agent_mem_bridge connect cline --config-path ~/.cline/data/settings/cline_mcp_settings.json --yes
<venv-python> -m agent_mem_bridge connect vscode --yes
<venv-python> -m agent_mem_bridge connect cursor --check
```

`connect` 写入 `.mcp.json`（Claude Code 项目范围，或 VS Code Copilot 项目格式）、`.cursor/mcp.json`、`.codex/config.toml`、`.vscode/mcp.json`，或 Cline 设置（`cline_mcp_settings.json`）。用 `connect <client> --url <url> --token-file <path> --scope user` 把客户端指向远程 HTTP 权威。项目范围的令牌写入需要 `--allow-project-token`，该配置文件必须加入 gitignore，且不得提交。

安装各客户端的触发提醒，并查看诚实的 6×6 客户端支持矩阵（`native_hook`、`deferred_hook`、`trust_gated_hook`、`instruction_rule`）：

```bash
<venv-python> -m agent_mem_bridge triggers matrix
<venv-python> -m agent_mem_bridge triggers install claude-code --yes
<venv-python> -m agent_mem_bridge triggers install cursor --yes
<venv-python> -m agent_mem_bridge triggers test claude-code
```

`triggers install` 写入 `.claude/settings.json`、`.cursor/hooks.json`、`.codex/hooks.json`、`AGENTS.md`、`.github/hooks/amb-triggers.json`、`.github/copilot-instructions.md`、`.clinerules/amb-triggers.md`、`.cline/rules/amb-triggers.md` 和 `.opencode/plugins/amb-triggers.js`。`connect` 或 `triggers install` 新建的未跟踪项目文件会把 Git 工作区标成脏。在这些文件被提交或加入 gitignore 之前，`explore` 和 `inspect` 会报告 `dirty_worktree`。

如果已有 bridge 位于 `~/.codex/mem-bridge`，v0.36+ 不会自动打开它。把 `AGENT_MEMORY_BRIDGE_HOME` 指到该目录，或把目录复制到 `~/.local/share/agent-memory-bridge`。具体切换见[配置说明](docs/CONFIGURATION.md)。

配套技能是发现和日常使用的可选帮助。它们不能代替上面的启动规则；更多背景见[生命周期与 hook 配方](https://github.com/zzhang82/Agent-Memory-Skills/blob/main/skills/amb-connect/references/lifecycle_and_hooks.md)。从 [Agent-Memory-Skills](https://github.com/zzhang82/Agent-Memory-Skills) 安装：

```bash
npx skills add zzhang82/Agent-Memory-Skills --skill amb
npx skills add zzhang82/Agent-Memory-Skills --skill amb-connect
```

- [`amb`](https://github.com/zzhang82/Agent-Memory-Skills/blob/main/skills/amb/SKILL.md)（[raw](https://raw.githubusercontent.com/zzhang82/Agent-Memory-Skills/main/skills/amb/SKILL.md)）
- [`amb-connect`](https://github.com/zzhang82/Agent-Memory-Skills/blob/main/skills/amb-connect/SKILL.md)（[raw](https://raw.githubusercontent.com/zzhang82/Agent-Memory-Skills/main/skills/amb-connect/SKILL.md)）

源码检出请改用 `<venv-python> -m pip install -e .`，不要装固定版本包。

面向人的 Explore 回答“AMB 现在知道什么”。Inspect 回答“这条信息为什么出现”。两者都是本地只读操作，不是成功验收。

```bash
<venv-python> -m agent_mem_bridge explore --namespace project:my-app
<venv-python> -m agent_mem_bridge inspect \
  --namespace project:my-app \
  --query "What is required before we merge a pull request?"
```

代码告诉 AMB 仓库里有什么。已确认的决策告诉它为什么。派生的仓库事实来自一次干净的 Git 提交。HEAD 变了，或工作区不干净时，要显式刷新：

```bash
<venv-python> -m agent_mem_bridge bootstrap-repo . --namespace project:my-app
```

刷新仓库事实不会改动已保存的决策。Explore 只在 CLI 里，不是多出来的 MCP 工具。

`doctor` 和 `verify` 检查服务端先决条件。它们不能证明客户端加载了 MCP 配置。`first-run` 是可选引导，不是第一次成功的路径。

</details>

## 一条决策如何保持可追溯

有用的部分不是记得更多，而是知道一条决策从哪里来、现在是否仍然有效，以及后来怎样变过。

| 记忆问题 | AMB 的处理方式 |
|---|---|
| 当前仓库事实 | 从干净仓库状态派生，并显式刷新 |
| 人做出的决策和约束 | 作为受治理的持久记忆显式保存 |
| 已经变化的知识 | 通过修订或 supersession 演化，而不是静默覆盖 |
| 某段上下文为什么出现 | 可通过本地派生视图与 evidence path 检查 |
| 跨会话复用 | 通过同一个已配置的本地 AMB home 共享 |
| 隐私 | 本地优先，不要求托管式记忆服务 |

代码告诉下一次会话现在有什么。AMB 保留代码解释不了的、已经确认的理由。

## AMB 是什么，以及不是什么

AMB 是面向编码智能体的、受治理的本地项目记忆层。持久知识、仓库派生事实、provenance 和后续修正保持可区分。

它不是聊天记录归档器，不承诺智能体会记住所有事情，也不会默默把每一段对话都转换成持久事实。它没有自动学习。

### 记忆卫生：结构优先于提示词

切勿将记忆当成存放 linter 报错、目录约定或语法禁忌的“提示词垃圾桶”。如果智能体两次犯同样的机械性错误，请通过 linter 规则、类型守卫（type guard）或 pre-commit 检查来加固仓库环境。AMB 持久记忆应严格保留给代码无法自述的“原因”：架构决策、业务不变量边界与第三方库坑点。详见[记忆卫生指南](docs/MEMORY-HYGIENE.md)与 3 步入库过滤法则。

## 想了解细节？

| 文档 | 用途 |
|---|---|
| [术语对照表](docs/GLOSSARY.md) | 日常用语功能名称与代码、JSON 及 MCP 协议字段对照 |
| [首次成功演示](examples/demo/README.md) | 本地双进程记录，以及更早的协作演示 |
| [架构](docs/ARCHITECTURE.md) | 系统形态与数据流 |
| [权威模型](docs/AUTHORITY-CONTRACT.md) | 持久权威、派生视图、修正与审计规则 |
| [Knowledge Explorer](docs/KNOWLEDGE-EXPLORER.md) | 面向人的只读项目视图 |
| [记忆卫生指南](docs/MEMORY-HYGIENE.md) | 防污染准则与“结构优于提示词”边界 |
| [生产状态](docs/PRODUCTION-STATUS.md) | 当前实现事实、证据与已知边界 |
| [集成](docs/INTEGRATIONS.md) | 通用 stdio MCP 安装契约 |
| [智能体安装指南](INSTALL_FOR_AGENTS.md) | 从安装到首次成功的完整流程 |
| [配置](docs/CONFIGURATION.md) | 完整配置参考 |
| [示例](examples/README.md) | 脱敏 Demo 与工件 |

## 技术模型

在内部，AMB 将从 Git 读取的代码事实（`derived_repository`）与人工确认的决策（`governed_durable_memory`）分开，避免一方悄悄变成另一方。代码与协议字段对照见[术语对照表](docs/GLOSSARY.md)。对维护者和审阅者，当前权威流如下：

```mermaid
flowchart LR
    A[Decisions & Rules / WHY] --> C[Current-Version Recall]
    B[Code Facts / WHAT] --> C
    C --> E[Task Memory]
    H[Tracked Work Runs] --> I[Verification Receipt]
    I --> J[Verified Outcome]
```

SQLite/WAL 记录是持久权威。仓库 snapshot、FTS 记录、embedding sidecar、报告和 Explorer 视图都是派生内容。

## 可选 HTTP 网关与部署

AMB 默认作为本地优先的 stdio 进程运行，同时提供官方可选的 **Streamable HTTP 传输**与**可选 HTTP 网关**：

- **本地 stdio**：无需认证或网关配置；对单个 Agent 的运行方式与此前相同。
- **可选 HTTP 网关**：按客户端使用 Bearer token、4 种角色（`admin`、`writer`、`reader`、`orchestrator`）、命名空间限制（`project:*`、`domain:*`），以及结构化 JSONL 审计行。
- **审计不进入 SQLite**：审计行写入 stdout、stderr 或文件，不写入数据库。

远程服务器、NAS 或容器化部署详情请参阅[远程部署指南](docs/REMOTE-DEPLOYMENT.md)。

## 信任与隐私

AMB 本地优先，不依赖托管式记忆服务。它将持久记忆、协作 Signal 和可变 Dynamic State 分开，保留可见 provenance，并拒绝把原始 transcript、隐藏推理或内联 artifact body 写入持久 episode 通道。

精确边界请见[信任边界](docs/TRUST-BOUNDARY.md)、[权威契约](docs/AUTHORITY-CONTRACT.md)和[闭环 Episode 权威](docs/CLOSED-LOOP-EPISODE.md)。

## MCP 工具

AMB 暴露 **13 个公开 MCP 工具**：

- `store`、`recall`、`browse`、`stats`
- `forget`、`feedback`、`promote`、`annotate`、`revise`、`export`
- `claim_signal`、`extend_signal_lease`、`ack_signal`

运行记录工具（`begin_run`、`record_run_event`、`get_run`、`complete_run`）默认关闭，免得每个会话都占上下文。设置 `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1` 可以打开；已存的运行记录不受影响。

公开工具接口保持精简。Setup、Project Init、Explore、Inspect、上下文组装和审阅报告继续作为 CLI 或内部派生工作流，而不会变成更多 MCP 工具。

本地协议缓存契约为：discovery 使用 `300000/public`，工具列表使用 `0/private`。详情请见 [MCP 兼容性](docs/MCP-2026-COMPATIBILITY.md)。

## 当前成熟度

当前包/源码版本是 `0.43.0`。schema 仍为 v12。公开 MCP 接口默认 13 个工具，打开运行记录后是 17 个。没有自动学习。`project init` 是首选的首次项目路径。默认 Explore 是覆盖现有仓库派生上下文与受治理项目知识的 Human-first 视图。当前证据与非声明位于[生产状态](docs/PRODUCTION-STATUS.md)，已发布工件位于 [GitHub Releases](https://github.com/zzhang82/Agent-Memory-Bridge/releases)。

## 参与贡献

开发和公开接口要求请见 [CONTRIBUTING.md](CONTRIBUTING.md)，漏洞报告方式请见 [SECURITY.md](SECURITY.md)。

项目采用 [MIT](LICENSE) 许可证。

<!-- mcp-name: io.github.zzhang82/agent-memory-bridge -->

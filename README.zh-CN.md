<p align="center">
  <img src="https://raw.githubusercontent.com/zzhang82/Agent-Memory-Bridge/main/assets/amb-hero.zh-CN.png" alt="决定你来做，记录交给 agent。旁边是一条像 ADR 一样的决策：用 pnpm，不用 npm，带着状态、理由，以及它取代的那条 npm 决策。" width="100%" />
</p>

<h1 align="center">Agent Memory Bridge</h1>

<p align="center"><strong>决定你来做，记录交给 agent。</strong></p>

<p align="center">
  AMB 是一份由编程 agent 自己写、自己查、自己更新的 ADR（架构决策记录）。<br />
  一个决定说一次，Claude Code、Cursor 和 Codex 读的都是同一份记录。保存不用你确认；新决定和已存的冲突时，agent 会先问你。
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

[架构决策记录（ADR）](https://cognitect.com/blog/2011/11/15/documenting-architecture-decisions)写的是：定了什么，为什么这么定，取代了哪一条。难的是让它一直不过时。用了 AMB，你说出决定，agent 就写下来；它干活之前先查，你改了主意，它就让旧的那条退场。

## 安装

你需要 [uv](https://docs.astral.sh/uv/)，不用注册账号。在 Claude Code 里运行：

```text
/plugin marketplace add zzhang82/Agent-Memory-Bridge
/plugin install amb@agent-memory-bridge
```

用 Cursor 的话，在项目文件夹里运行下面两条，然后重新加载客户端。Codex 或 VS Code 把 `cursor` 换成 `codex` 或 `vscode`。用 Codex 的话，开始之前先用 `/hooks` 批准新的 hook。

```bash
uvx agent-memory-bridge connect cursor --yes            # 加上服务器
uvx agent-memory-bridge triggers install cursor --yes   # 加上提醒
```

然后照常和 agent 说话：

1. 说：*"以后用 pnpm，不用 npm，因为 lockfile 漂移把 CI 搞挂过。"* agent 存下这条决策，并用一句话告诉你。
2. 在任何一个连上的工具里开一个新会话，让它加一个依赖。它会用 pnpm。
3. 说：*"决定改用 bun。"* agent 会问你一次，bun 是不是取代 pnpm。之后每个会话拿到的都是 bun。

说到“以后”“统一用”“决定改”这类词，会触发一次保存提醒（Cursor 和 VS Code 要等 agent 之后调用工具时才送到）。换成别的说法时，agent 靠会话开始时收到的规则来判断。

Cline、OpenCode 和其他 MCP 客户端见 [Integrations](docs/INTEGRATIONS.md)（英文）。AMB 按文件夹名区分项目。两个仓库同名时，先在其中一个里运行类似 `uvx agent-memory-bridge project init --namespace project:api-b` 的命令，再运行上面两条。这个仓库至少要有一次提交，而且工作区要干净。

## 哪些不用你管

| 什么时候 | 会发生什么 | 什么要等你 |
|---|---|---|
| 你说出一个决定 | agent 连同理由一起存下，并用一句话告诉你。 | 不用等你，除非它和已存的决策冲突。这时 agent 问你一次，再替换旧的。 |
| 开始一个任务 | agent 会收到提醒，先查相关的决策。 | 不用等你。 |
| agent 改到事故复盘里登记过的文件 | 提醒会指出那份事故复盘、原因和防止办法（Claude Code 和 VS Code 在改之前，Cursor 和 OpenCode 在改之后）。 | 不用等你。 |
| `CLAUDE.md` 里还写着你已经替换掉的决策 | agent 会知道是哪个文件哪一行，并照新的决策做。 | agent 会问要不要改那一行。AMB 不会自己动手改。 |
| 每天一次，只要有客户端开着 | AMB 检查整份记录：重复的、可能互相矛盾的、依据不足的、过期没做完的，然后写一份报告。 | 任务碰到两条互相矛盾的决策时，agent 会问你哪条算数。 |
| 有人开了 pull request | 加上 [GitHub Action](#检查-pull-request) 后，有文件违反决策时它会留言，并引用理由。 | 合不合并由你定。 |

每天的检查默认什么都不改。想让它顺手归档完全相同的副本，并逐级催办过期的事项，在 `~/.config/agent-memory-bridge/config.toml` 里写上：

```toml
[upkeep]
nightly = "apply"   # 默认是 "report"，"off" 是关掉
```

归档的副本不会删除，`uvx agent-memory-bridge consolidate --undo <run-id>` 能把它们恢复回来。见 [Memory upkeep](docs/MEMORY-UPKEEP.md)（英文）。

**它做到哪里为止。** agent 收到的要求是：只存你说过的决定，以及它自己复现并修好的问题，不存自己的猜测。两条决策矛盾时，AMB 从不替你选。提醒会告诉 agent 什么时候该存、什么时候该查，但动手的是 agent，所以模型仍可能漏掉一次；用 `memory list` 可以看到实际存了什么。表里的每种提醒，Claude Code 和 OpenCode 都有对应的 hook。Cursor 和 VS Code 有些提醒晚一步送到。Codex 只有一部分 hook，Cline 没有；缺的地方，agent 靠写好的规则来做。见 [Integrations](docs/INTEGRATIONS.md)（英文）。

## 一条决策在 AMB 里的样子

这个示例先定下一个决策，再改掉它，然后由第三个独立进程来问。它用的是临时存储。在这个仓库的克隆里运行：

```bash
uv run --no-project --with agent-memory-bridge python examples/quickstart/changed_decision.py
```

第三个进程只拿到当前规则。示例最后打印出这条记录本身：

```text
# API errors return RFC 9457 problem+json.

- Status: current
- Record: `20261227014909898142-317b5cd4` in project:checkout-app
- Trust: 75 (trusted): stated by the user or reviewed +20, gives a reason +5

## Why

Mobile v1 is retired and every client now parses problem+json.

## How it got here

1. 2026-12-27, sam: API errors use our custom {code, message} JSON shape. Why: Mobile app v1 can only parse that shape.
2. 2026-12-27, sam: API errors return RFC 9457 problem+json. Why: Mobile v1 is retired and every client now parses problem+json. Changed because: Mobile v1 was retired.
```

这一页没有人写过，是 AMB 根据这条决策和它的历史生成的。想查看记录或预览删除，在项目文件夹里运行：

```bash
uvx agent-memory-bridge memory list                   # 这个项目存了什么
uvx agent-memory-bridge memory trail <id>             # 像 ADR 一样看一条，带每个版本
uvx agent-memory-bridge memory trail                  # 最近 30 次改动，从最早的开始
uvx agent-memory-bridge memory forget <id> --dry-run  # 先看删掉它会动到什么
uvx agent-memory-bridge consolidate                   # 重复、矛盾和可信度
```

<p align="center">
  <a href="https://frankzhang.ca/amb/kitchen/?lang=zh"><img src="https://raw.githubusercontent.com/zzhang82/Agent-Memory-Bridge/main/assets/amb-kitchen.zh-CN.png" alt="AMB Kitchen，90 秒浏览器小游戏：召回已存的决策只要 0.6 秒，重做要 7 秒，并且要抓住那条已经被替换的决策。" width="880" /></a>
</p>

## 从你已有的规则开始

`scan` 找出已经过时的规则。它拿 `CLAUDE.md`、`AGENTS.md`、Cursor 规则这类文件和仓库对照。它只读文件，还没装 AMB 也能用。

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

`decisions import` 列出 `CLAUDE.md`、`AGENTS.md` 和 ADR（`docs/adr` 和 `docs/decisions`）里的规则，每条带文件和行号，只存你选中的：

```bash
uvx agent-memory-bridge decisions import               # 预览
uvx agent-memory-bridge decisions import --only 1,3,5-7
```

`CLAUDE.md` 留着写怎么构建和测试，会变的决策放进 AMB。见 [Scan your agent rules](docs/SCAN.md)（英文）。

## 检查 pull request

一条决策可以写明它管哪些文件（`applies_to`），或者禁止哪些文件（`forbids`）。比如 pnpm 那条可以写 `forbids: package-lock.json | yarn.lock`。把当前决策导出，并提交这个文件：

```bash
uvx agent-memory-bridge decisions export   # 写出 .amb/decisions.md
```

然后加上 Action。PR 新增或修改了被禁止的文件时，它留一条评论；它也会提醒 reviewer 哪些决策管着改动的文件；没有相关决策时，它不出声。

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
      - uses: zzhang82/Agent-Memory-Bridge@v0.45.1
```

本地检查和选项见 [Decision check](docs/DECISION-CHECK.md)（英文）。

## 不只是决策

agent 用已有的工具就能写下面这些，每条都和决策一样保留历史。

- **[事故复盘](docs/POSTMORTEMS.md)（英文）：** 哪里出了问题，为什么，靠哪个测试或检查防止再犯。agent 改同一批文件时，Claude Code 和 VS Code 在改之前提醒，Cursor 和 OpenCode 在改之后提醒，Codex 和 Cline 不提醒。你可以导入一整个文件夹的 Markdown。
- **[待办事项](docs/OPEN-ITEMS.md)（英文）：** 你交给 agent 的活，有负责人和日期。要有证据，并且由负责人以外的人核对过，才能关闭。
- **[技能登记](docs/SKILL-REGISTER.md)（英文）：** 一个技能现在是哪个版本，哪些 agent 还在用旧的。

并行的 agent 还可以领取短期的交接项，这样两个 agent 不会做同一个任务。

## 和其他方案的对比

下表根据各项目 2026 年 11 月和 12 月的官方文档整理。来源和更多项目见[对比](docs/COMPARISON.md)（英文）。

| | 规则文件（`CLAUDE.md`） | Claude Code 自动记忆 | mem0 和 OpenMemory | Trail-Code | **AMB** |
|---|---|---|---|---|---|
| 谁决定存什么 | 你，手动编辑文件 | Claude | LLM 抽取事实 | 你开口，agent 写下来 | **你说出决定，agent 就存** |
| 决策变了 | 你找到旧的那行，自己改 | 让 Claude 合并或删掉过时的笔记 | 新事实加进来，旧的还在 | `--replaces` 让旧的那条退场，文件留着 | **新的取代旧的。旧的不再被召回，留在历史里。** |
| 规则带不带理由 | 你写了才有 | 有时有 | 没有 | 带 | **带，只要你说了** |
| Claude Code、Cursor 和 Codex 共用 | 部分可以 | 只有 Claude Code | 可以，通过 MCP | 可以，通过仓库里的文件 | **可以，一个本地库，通过 MCP** |
| 存在哪里 | 你的仓库 | `~/.claude` | 托管服务，或用 Docker 自建 | 你的仓库 | **本地 SQLite，不用账号** |

Trail-Code 和 AMB 最像，它还会画代码地图。团队想把经验当成一个仓库里的文件来评审，选它。想让所有项目和工具共用一份记录，并且你说出决定 agent 就存下，选 AMB。

AMB 不是用来记偏好和聊天内容的通用记忆。它可以和 [Mem0](docs/WITH-OTHER-MEMORY.md) 或其他记忆层一起用（英文）。

## 证据和限制

在一组测试里，24 条决策各改过一次，一共问 48 个问题，AMB 一次也没有返回被替换的决策；有 8 个问题，它没能在前 3 条里给出当前决策。[Benchmarks](docs/BENCHMARKS.md)（英文）里有测试方法、LoCoMo 结果、答错的题，以及重跑每项测试的命令。

版本 `0.45.1`，数据库 schema v12。针对旧规则、矛盾决策、过期事项和事故复盘的提醒有自动化测试，但还没有在真实的 agent 会话里测过。它们读的是你本机的存储，所以连远程服务器的客户端收不到。哪些验证过、哪些没有，见[生产状态](docs/PRODUCTION-STATUS.md)（英文）。

## 参考

<details>
<summary>不用 uv 安装</summary>

AMB 需要 **Python 3.11+** 和 Git。当前包/源码版本：`0.45.1`。

```bash
python3 -m venv .amb-venv
.amb-venv/bin/python -m pip install agent-memory-bridge==0.45.1
.amb-venv/bin/python -m agent_mem_bridge connect cursor --yes
.amb-venv/bin/python -m agent_mem_bridge triggers install cursor --yes
.amb-venv/bin/python -m agent_mem_bridge doctor
```

本页的 `uvx agent-memory-bridge` 都换成 `<venv-python> -m agent_mem_bridge`，其中 `<venv-python>` 在 Linux 和 macOS 上是 `.amb-venv/bin/python`。源码检出请改用 `<venv-python> -m pip install -e .` 安装。

</details>

<details>
<summary>MCP 工具</summary>

AMB 提供 **13 个公开 MCP 工具**：

- `store`、`recall`、`browse` 和 `stats`
- `forget`、`feedback`、`promote`、`annotate`、`revise` 和 `export`
- `claim_signal`、`extend_signal_lease` 和 `ack_signal`

设置 `AGENT_MEMORY_BRIDGE_RUN_LEDGER=1` 会再加四个记录多步任务的工具：`begin_run`、`record_run_event`、`get_run` 和 `complete_run`。本页其他功能都是命令行命令。

协议缓存契约：discovery 使用 `300000/public`，工具列表使用 `0/private`。见 [MCP 兼容性](docs/MCP-2026-COMPATIBILITY.md)（英文）。

</details>

**隐私。** AMB 默认是一个本地进程，把记录存在 `~/.local/share/agent-memory-bridge` 里的一个 SQLite 库。除非你配置了远程服务器或外部模型，AMB 自己不会把数据发出本机；但编程工具可能会把召回的记录发给它用的模型。普通记录不做过滤，不要存对话记录、隐藏推理或文件内容。见 [Trust Boundary](docs/TRUST-BOUNDARY.md)（英文）。

**远程服务器。** 想让几台机器共用一个库，可以通过 HTTP 运行 AMB，给每个客户端一个 token 和一种角色。见 [Remote Deployment](docs/REMOTE-DEPLOYMENT.md)（英文）。

下面的文档都是英文。

| 文档 | 内容 |
|---|---|
| [Integrations](docs/INTEGRATIONS.md) | 每个客户端、手动配置，以及客户端没有 hook 时[可以粘贴的规则](docs/INTEGRATIONS.md#rules-to-paste) |
| [Configuration](docs/CONFIGURATION.md) | 所有配置项 |
| [Install for Agents](INSTALL_FOR_AGENTS.md) | 完整安装步骤，给 agent 照着做 |
| [ADR-0003](docs/adr/0003-memory-upkeep.md) | 日常整理、可信度和历史为什么这样设计 |
| [Memory Hygiene](docs/MEMORY-HYGIENE.md) | 什么该放进 AMB，什么该交给 linter |
| [Architecture](docs/ARCHITECTURE.md) 和 [Glossary](docs/GLOSSARY.md) | 各部分怎么组合，代码里叫什么 |
| [Knowledge Explorer](docs/KNOWLEDGE-EXPLORER.md) | 只读视图，看 AMB 对一个项目知道什么 |
| [Examples](examples/README.md) | 演示和示例输出 |

## 参与贡献

提交 PR 之前请先读 [CONTRIBUTING.md](CONTRIBUTING.md)。安全问题请按 [SECURITY.md](SECURITY.md) 报告。

以 [MIT](LICENSE) 许可发布。

<!-- mcp-name: io.github.zzhang82/agent-memory-bridge -->

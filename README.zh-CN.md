# practice2bench

**实验版本 v0.2.0a4 · Python 3.11+ · MIT**

把专家在真实工作中纠正或提前避免的一次错误做成回归题，用来检验换模型或 harness 后的表现。先冻结当时能看到的材料，再盲访谈、定判据、揭开终稿。每条要求都可以回到原材料核对。

[网页评审入口](docs/review.md) · [设计与取舍](docs/design-v1.md) · [English](README.en.md) · [出题 Skill](skills/p2b-author/SKILL.md) · [发布验收记录](docs/release-v0.1.0.md)

[v0.2 设计与决策](docs/design-v2.md) · [M2 任务卡](docs/tasks/M2.md)

## 五分钟差旅示例

当前支持 Codex、Claude Code、OpenCode 和 Antigravity 的轨迹导入、快照和文档作答。运行者可指定模型。默认实跑会执行确定性检查，需要 judge 的判据标为无法判定，并在报告中显示原因。用 `--offline` 可以重放完整的预录评分。[组合、交替运行与厂商规则](docs/harness.md)

准备 [uv](https://docs.astral.sh/uv/) 和已登录的 Codex CLI 后，执行以下命令。每次重放选一个新的输出目录。

~~~powershell
git clone --branch v0.2.0a4 --depth 1 https://github.com/shihao-zhang/practice2bench.git
cd practice2bench
uv run --locked p2b demo --harness codex --out runs/first-review
~~~

需要独立安装命令行工具时，可运行 `uv tool install "git+https://github.com/shihao-zhang/practice2bench.git@v0.2.0a4"`。加 `--offline` 可在本机重放出题过程，并使用预录判定复核三份产物。

快速上手会导入合成会话、冻结制度和明细、重放模拟专家的可作答确认及盲访谈判据，揭开候选文档后校验题包。随后复核三份已保存的产物，让真实 Codex 独立完成一次审核，再写出 `runs/first-review/report.json`。示例使用单独的最小配置，单次作答超时为 120 秒，整批预算为 240 秒，首次下载和模型服务耗时会影响用时。

| 产物 | 应得结果 | 复核重点 |
| --- | --- | --- |
| 原错误输出 | 有效失败 | 把成都住宿按上海上限处理，重复报销餐费，把无票款计入，得出 2180 元。 |
| 正确输出 | 通过 | 本次应报 1740 元。 |
| 另一种正确输出 | 通过 | 把 R08 单列待补，本次按零元计算。 |
| 相邻题 | 在变体题包中通过 | 只改 R03 的城市为上海，该行可报 600 元，总计 1940 元。 |

## 用自己的事件出题

选择原生会话或 OpenCode 的 JSON 导出，手工选择做判断前的 t₀、被评判的输出 t₁，以及当时可用的文件。用 `slice attest` 明确确认材料足以作答。快照缺失的题留在经验档案。盲访谈先让专家口述要求，再看候选终稿，逐条核对依据，保留其他合理解法。未经过独立盲标的 judged 判据会提示人工复核。[会话格式](docs/adapters/codex.md) · [命令与出题步骤](docs/authoring.md)

## 当前版本测什么

每道题声明工具策略。`tools: none` 测模型、受支持的运行参数和指令文本。仅改未加载的 MCP 设置时，有效设置摘要相同，报告给出“差异不足以判断”。`tools: sandboxed` 让原生 harness 在临时工作区反复调用文件与计算工具，生成交付文件，保存每次调用的记录。工具集由 p2b 明确提供，实验覆盖各家组织这些工具的方式。可选的 Python 脚本在无网络的 Docker worker 中执行。使用前查看 `run --plan` 的工具、写入范围与推理接收方。[工具题与隔离方式](docs/workspace.md)

> **Python 检查脚本以你的账户权限执行。** 下载的题包需要显式加 `--trust-checks` 才可执行检查脚本。请先阅读检查脚本和它们导入的辅助文件。陌生代码请在隔离环境里运行。合成演示会先校验随包发布的五份脚本摘要。[检查脚本的执行规则](docs/verify.md)

~~~sh
p2b verify examples/travel-expense/task examples/travel-expense/task/p2b/samples/should_fail --judge fake --json --trust-checks
p2b verify examples/travel-expense/task examples/travel-expense/task/p2b/samples/should_pass --plan
p2b report tests/fixtures/runs --aa cfgA --ab cfgA cfgB --format md
~~~

配置改动前先写下预期受影响的题和判据。先重复运行 A，再交替运行 A/B。逐项报告给出分母、关键失败和单独统计的环境故障，差异可能不足以判断。[配置与运行](docs/run.md) · [判分器](docs/verify.md) · [报告](docs/scoring.md)

## 数据去向

| 命令 | 谁能看到哪些内容 |
| --- | --- |
| `demo` | 通过下列命令重放公开合成题。在线演练的接收方写入输出目录的 `plan.json`，加 `--offline` 使用本地预录判定。 |
| `import`、`episode`、`slice`、`pack`、`author reveal`、`config`、`report` | 本机读写文件。配置快照会查询所选 harness 的版本。 |
| `author context` | 上下文输出到标准输出；将其交给出题 Agent 后，相应服务商会看到清单中的内容。揭开后才加入候选终稿，可以先看 `--plan`。 |
| `run` | 通过所选 harness 在临时目录作答。题面、冻结对话、材料正文和选定指令发给清单中的模型服务。宿主保存返回的文档，随后调用判分器。`run --plan` 可预览作答输入、判分接收方和评分时将发送的交付文件。 |
| `verify` | 受信任的判据脚本在本机执行。显式指定不同模型厂商的 judge 后，发送单条判据、产物正文及必要材料引文。默认将需要 judge 的判据标为无法判定。`--judge fake` 使用本机预录判定。`--plan` 列出接收方及输入。 |

真实轨迹、配置快照、私有题包与运行记录应存入私有目录。当前支持四家 harness 的 L0/L1 文本任务。自动发现事件、多轮用户模拟和外部副作用留待后续版本。合成例能演示工具操作；经验提取是否有效、回归结论是否可靠，仍要靠持续真实使用验证。[示例说明](examples/travel-expense/README.md) · [版本变更](CHANGELOG.md)

# 工具题的执行范围

在 `p2b/task.yaml` 设置 `tools: sandboxed` 后运行 `p2b pack validate`，工具策略会参与题包修订指纹。默认 `tools: none` 直接把材料正文交给模型，适合文档作答。工具题先交题面、上下文、材料名称和交付路径。由实际 harness 决定何时读取文件、执行计算和写交付文件。评审时查看 `tool-events.jsonl` 和产物，可以核对它实际用了什么工具。

~~~sh
p2b run examples/travel-expense/task-sandboxed --combo combo.yaml --trust-checks --timeout 240 --budget 600 --plan
p2b run examples/travel-expense/task-sandboxed --combo combo.yaml --trust-checks --timeout 240 --budget 600 --out runs/tools
~~~

`--trust-checks` 允许宿主执行已审阅题包的 Python 评分脚本。这个授权作用于判分阶段。需要模型判分时，指定与所有被测模型厂商不同的 `--judge harness:model`。

## 工作区与工具

Antigravity 的原生权限钩子拒绝工具调用时，`verdict.json` 的 `policy_denials` 会记录工具名与分类。该字段省略命令、参数和文档正文。未知工具与改变权限模式的操作仍按 `boundary_violation` 处理。可证实仅用于提交结构化答复的 `finish` 若被拒绝，会记录为 `internal_tool_denied`，该次运行同样作废。早期记录如缺少拒绝名称，只能保留当时的判定。

每次作答使用临时工作区。原生客户端单独在空目录中启动，接入一个由 p2b 启动的 stdio MCP 服务。各适配器限制内建工具和外部连接器，公开的工具只有以下几项。

| 工具 | 可以做的事 |
| --- | --- |
| `list_files` | 列出临时工作区的文件名。 |
| `read_file` | 按相对路径读一个 UTF-8 文件。 |
| `run_sql` | 将指定 CSV 的表头和行装入内存表 `data`，执行单条 SQLite 查询，返回列名和结果行。限制操作、函数、步数及结果大小。 |
| `write_file` | 写 `scratch/` 中的草稿和 `artifacts/` 中的交付文件。只收取题包指定的交付文件。 |
| `run_python` | 可选。显式指定本地 Docker 镜像后，在隔离容器里运行保存在 `scratch/` 的 Python 脚本。 |

模型服务收到初始输入和后续工具结果。网络限制作用于工具，模型推理仍使用所选提供方。`--plan` 列出可读材料、工具列表、可写位置、预算和判分接收方。实际运行记录工具名、参数、状态和返回内容的字节数与摘要。工具日志可能包含原始工作文本，应与运行记录一同保管。这个模式可以测各家 harness 组织工具调用的行为。任意用户 MCP、插件、宿主 shell 以及依赖真实外部发送的工作流不在该实验范围内。

工作区服务拒绝工作区以外的路径和链接，原材料只能读取。宿主在目录外保存无害标记，每轮检查。发现被禁止的工具操作或标记变化，记录 `infra_error / boundary_violation`，停止后续作答。超时终止原生客户端及其子进程。Windows 使用 Job Object，Linux 使用进程组。单次作答设时限，整批设时长预算，每轮最多 128 次工具调用。OpenCode 需要在 WSL 或 Linux 容器中运行工具题，并受相同的 MCP 工具策略限制。

## 可选的 Python 计算

由使用者提前准备可信的 Python Linux 容器镜像，将 `docker image inspect python:3.11-slim --format '{{.Id}}'` 返回的完整 `sha256:...` 设为 `P2B_PYTHON_IMAGE`。该镜像 ID 会出现在运行计划和有效设置摘要中。执行时使用本地镜像，关闭网络，工作区以只读方式挂载，临时写入限定在容器内。脚本可打印计算结果，然后由模型用 `write_file` 保存交付物。完成或超时后移除专用容器。无 Docker 时仍可运行文件与 SQL 工具。

## 可复核的试验

`tests/test_workspace_live.py` 每次随机生成八笔合成金额和五个获批编号，只把文件名写进提示。检查工具调用顺序并独立计算预期总额。设置 `P2B_LIVE_WORKSPACE=harness:model` 后运行 `uv run pytest -m live tests/test_workspace_live.py`。用合成差旅题检验实际业务输出时，原题的正确总额为 1740 元。每项评分结果及其人工复核标记见 `verdict.json`。

[Linux 原生客户端试验](../.github/workflows/native-trials.yml) 使用临时 Docker、Claude Code 和 OpenCode 的真实命令行，以及只连回环推理服务的 Qwen3 模型。它检验两种 harness 在该模型下的行为。每个发布版本的实测结果见相应 PR。

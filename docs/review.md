# 评审 practice2bench v0.2.0

从这个入口可以对照源码、测试和发行记录，检查一段专家经历如何变成可复核的回归题。以下示例使用合成差旅记录。完整的使用说明列出每一步需要的 CLI、模型账号和数据去向。[中文快速上手](../README.md) · [v2 设计](design-v2.md) · [M2 任务卡](tasks/M2.md) · [发行记录](release-v0.2.0.md)

自动化评审可读取固定在发行标签上的原文。[导读 Raw](https://raw.githubusercontent.com/shihao-zhang/practice2bench/v0.2.0/docs/review.md) · [验收 Raw](https://raw.githubusercontent.com/shihao-zhang/practice2bench/v0.2.0/docs/release-v0.2.0.md) · [运行器 Raw](https://raw.githubusercontent.com/shihao-zhang/practice2bench/v0.2.0/src/practice2bench/run/service.py) · [评分器 Raw](https://raw.githubusercontent.com/shihao-zhang/practice2bench/v0.2.0/src/practice2bench/verify/service.py) · [报告 Raw](https://raw.githubusercontent.com/shihao-zhang/practice2bench/v0.2.0/src/practice2bench/report/core.py)

逐卡实现和测试可从各 PR 查阅。[M2-1 可信判分与盲访谈](https://github.com/shihao-zhang/practice2bench/pull/2) · [M2-2 组合与厂商规则](https://github.com/shihao-zhang/practice2bench/pull/3) · [M2-3 三个新适配器](https://github.com/shihao-zhang/practice2bench/pull/4) · [M2-4 工作区工具](https://github.com/shihao-zhang/practice2bench/pull/5) · [M2-5 两侧覆盖与题目复核](https://github.com/shihao-zhang/practice2bench/pull/6) · [M2-6 发行验收](https://github.com/shihao-zhang/practice2bench/pull/7)

## 出题时，主持者看到了什么

会话 A 在原答错输出之前选取材料，CLI 冻结可见上下文。新会话 B 在关闭文件工具的环境中接收上下文，访谈专家并起草判据。A 审计 B 的揭开前日志后再查看候选终稿。可复核的证据包括两次会话的身份是否不同、输入清单是否含终稿、候选独有片段是否在记录中出现。独有片段审计检查记录中的文本。真实专家的访谈质量需要实际出题验证。[主持 Skill](../skills/p2b-author/SKILL.md) · [出题流程](authoring.md) · [台账与揭开逻辑](../src/practice2bench/taskpack/author.py) · [日志审计](../src/practice2bench/taskpack/transcript.py)

## 同一道题可以接受哪些答案

原输出报了 2180 元。逐行处理住宿上限、重复餐费和待补发票，应报总额为 1740 元。将待补发票单列也是合理做法。R03 城市从成都改为上海后，该笔可报 600 元，总额变为 1940 元。对照样本应覆盖正确答案和错误答案两侧，查看每条判据的样本来源与判分记录。两个需要模型判断的判据仍需独立盲标。[合成题说明](../examples/travel-expense/README.md) · [判据](../examples/travel-expense/task/p2b/criteria.yaml) · [样本](../examples/travel-expense/task/p2b/samples/) · [外来题包与 judge](verify.md)

## 换模型或 harness 后，证据能支持什么结论

每份运行记录包含 harness 快照、请求模型和实际报告的模型。先核对作答者与 judge 的厂商、工具权限、数据接收方和隔离标记，再看每组的有效分母与关键失败。A/B 方向需要满足有效次数、Fisher 检验和 A/A 波动三项门槛。每组只跑两次时应显示“样本不足”。所有有效作答都因同一判据失败的跨厂商题会提示专家检查题目本身。[组合与调度](harness.md) · [工具模式](run.md) · [回归规则](scoring.md) · [运行器](../src/practice2bench/run/service.py) · [检验实现](../src/practice2bench/report/statistics.py)

## 从真实模型错误检查判据

相邻题里，Qwen3-4B 打印总额 1940 元，R05 的 100 元餐补却记为零，各行只合计 1840 元。旧检查器接受了打印总额。修订后按行号检查金额、逐行和与声明总额，这份保留的错误产物重新判为有效失败。检查本版记录时，可核对该产物、修订后的脚本和重新校准的结果。[业务反例与修复](https://github.com/shihao-zhang/practice2bench/pull/6) · [Linux 重判与 Harbor](https://github.com/shihao-zhang/practice2bench/actions/runs/47495996267)

## 复核历史版本

v0.1.0 使用 Codex 文档作答并以同厂商模型评分，保留了三次合成实跑结果。v0.2.0 的独立厂商规则与样本门槛适用于新实验。历史数据继续按当时的运行记录解释。[v0.1.0 证据](release-v0.1.0.md) · [验收评审](reviews/v0.1.0-acceptance-review.md) · [v0.1.0 标签](https://github.com/shihao-zhang/practice2bench/tree/v0.1.0)

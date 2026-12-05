# practice2bench

**Experimental · v0.2.0a4 · Python 3.11+ · MIT**

Turn a correction from expert work, or a mistake an expert prevented, into a task that can test a harness and model together. Freeze the information available at the decision, interview the expert before revealing their final document, then run and score new output against grounded criteria.

[Web review guide](docs/review.md) · [Design and decisions](docs/design-v1.md) · [中文](README.md) · [Authoring protocol](skills/p2b-author/SKILL.md) · [Release evidence](docs/release-v0.1.0.md)

[v0.2 design](docs/design-v2.md) · [M2 plan](docs/tasks/M2.md)

## Five-minute example

This prerelease supports Codex, Claude Code, OpenCode and Antigravity for trace import, snapshots and document delivery. Default live grading runs deterministic checks and leaves judged criteria undecidable. The saved report identifies the reason. Use `--offline` to replay all recorded decisions. [Harness combinations and vendor policy](docs/harness.md).

Install [uv](https://docs.astral.sh/uv/) and sign in to the native Codex CLI for live runs. The following commands use the tagged source and its locked dependencies. Choose a new output directory on each replay.

~~~sh
git clone --branch v0.2.0a4 --depth 1 https://github.com/shihao-zhang/practice2bench.git
cd practice2bench
uv run --locked p2b demo --harness codex --out runs/first-review
~~~

For a standalone executable, run `uv tool install "git+https://github.com/shihao-zhang/practice2bench.git@v0.2.0a4"`. From the checkout, use `uv run p2b --help` to explore the commands.

The replay imports the session, freezes two files, replays the **recorded synthetic expert's** decision and blind rubric, reveals the candidate, and validates the task. It verifies three saved outputs, runs one real Codex on the task, then writes the per-criterion report to `runs/first-review/report.json`. The live step uses an explicitly minimal configuration, a 120-second SUT timeout and a 240-second batch budget. Provider latency and first-install downloads affect elapsed time. Add `--offline` to exercise authoring and score the saved outputs using local recorded decisions.

| Artifact | Expected result | What to inspect |
| --- | --- | --- |
| Original incorrect review | `valid_fail` | R03 exceeds the city cap, R06 duplicates a meal allowance, R08 lacks an invoice. Claimed total ¥2,180. |
| Correct review | `pass` | Payable total ¥1,740. |
| Alternative correct review | `pass` | R08 goes in a pending-invoice table and adds zero to this payment. |
| Adjacent task | `pass` on its own revised materials | Changing only R03’s city to Shanghai makes ¥600 payable. Total ¥1,940. |

## Use your own event

Choose a Codex rollout JSONL and the last materials available before the decision. The [adapter guide](docs/adapters/codex.md) explains event numbering. Choose `t0` and `t1` yourself. The following indices and paths refer to the synthetic example.

~~~sh
p2b import examples/travel-expense/trace/session.jsonl --agent codex --out runs/episode.json
p2b episode show runs/episode.json
p2b slice runs/episode.json --t0 8 --t1 9 --materials examples/travel-expense/materials --final examples/travel-expense/final --test-point full_delivery --out runs/slice
p2b slice attest runs/slice
p2b pack init runs/slice --id expense-01 --family expense --out bench/expense-01
p2b author context bench/expense-01 --plan
~~~

Attest only after the expert confirms the frozen inputs suffice. Follow the [eight-step Skill](skills/p2b-author/SKILL.md) to draft criteria, reveal the candidate, make a contrasting sample and freeze the rubric. Partial snapshots stay in the archive. The expert's final document is one candidate answer. Require each hard constraint to have support in the original materials. An unvalidated judged decision carries a human-review flag.

## What this preview measures

Each task declares its tool policy. With `tools: none`, the test covers the model, supported runtime parameters and instruction text. Editing an inactive MCP entry preserves the effective digest and yields an inconclusive comparison. With `tools: sandboxed`, the native harness can repeatedly read, compute and write deliverables using p2b’s scoped tools in a disposable workspace. The record shows each tool call. An optional Python worker executes scripts in an offline Docker container. Check `run --plan` for tools, writable paths and inference recipients. [Workspace tools and isolation](docs/workspace.md)

> **Python checks run with your account permissions.** A downloaded pack requires explicit `--trust-checks` to execute its scripts. Inspect all checks and their helpers first. Use an isolated environment for unfamiliar code. The synthetic demo verifies the five shipped script digests before replay. [Check policy](docs/verify.md)

~~~sh
p2b verify examples/travel-expense/task examples/travel-expense/task/p2b/samples/should_fail --judge fake --json --trust-checks
p2b verify examples/travel-expense/task examples/travel-expense/task/p2b/samples/should_pass --plan
p2b report tests/fixtures/runs --aa cfgA --ab cfgA cfgB --format md
~~~

For a configuration change, write down the predicted affected tasks and criteria first. Repeat A, then alternate A/B while holding the other settings constant. The report shows denominators, infrastructure outcomes and critical failures. An observed difference can be inconclusive. [Run and restore](docs/run.md) · [Judge details](docs/verify.md) · [Report interpretation](docs/scoring.md)

## Where data goes

| Commands | Input and recipient |
| --- | --- |
| `demo` | Replays the public synthetic fixture through the same commands below. Live mode uses the SUT and judge destinations listed by its saved `plan.json`. With `--offline`, all scoring uses the recordings. |
| `import`, `episode`, `slice`, `pack`, `author reveal`, `config`, `report` | File operations on the local machine. Snapshots invoke the installed CLI to read its version. |
| `author context` | Writes a context bundle to stdout. Passing it to an authoring agent sends its listed texts to that agent’s provider. The candidate enters the bundle only after reveal. Inspect `--plan` first. |
| `run` | The selected harness sends the instruction, frozen conversation, material text and listed instructions to the model service identified in its plan. The host saves the documents and invokes the judge. Use `run --plan` for SUT inputs and the planned grading destination. Once an artifact exists, `verify --plan` lists the exact excerpts, sizes and hashes. |
| `verify` | Local Python checks execute trusted pack code. An explicitly selected independent judge receives one criterion, the submitted files and the anchored material excerpt. The default withholds judged decisions. `--judge fake` replays recorded decisions locally. `--plan` lists exact recipients and payloads. |

Keep private sessions, task packs, run artifacts and configuration snapshots in private directories. Use local storage for family disclosure and training-use history. This release supports four harnesses for document tasks with UTF-8 text inputs at L0/L1. Automated event discovery, interactive user simulation and external side effects are future work. The example exercises the machinery. Longitudinal evidence of expertise capture and reliability of regression decisions requires real expert use.

See the [synthetic scenario](examples/travel-expense/README.md), [M1 requirements](docs/tasks/M1.md) and [changelog](CHANGELOG.md).

# practice2bench

**Experimental · v0.2.0 · Python 3.11+ · MIT**

Turn a correction from expert work, or a mistake the expert prevented, into a regression task. Freeze the information available at the decision. Interview the expert before revealing the candidate answer. Run the task again after changing the model or harness and inspect which judgments held up.

[中文](README.md) · [Web review guide](docs/review.md) · [Design and decisions](docs/design-v2.md) · [M2 requirements](docs/tasks/M2.md) · [Release evidence](docs/release-v0.2.0.md)

## Five-minute offline example

Install Git and uv, then run the following in a new directory. Initial installation downloads Python dependencies. The offline replay uses a synthetic session, a travel policy, a simulated interview and recorded grading decisions. It works without a model account. [Install uv](https://docs.astral.sh/uv/)

~~~sh
git clone --branch v0.2.0 --depth 1 https://github.com/shihao-zhang/practice2bench.git
cd practice2bench
uv run --locked p2b demo --offline --out runs/replay
~~~

The replay imports 15 log records, selects an expense-review mistake and creates a six-criterion pack at `runs/replay/task`. Inspect `p2b/interview.md` for the reasoning and `p2b/samples/` for the contrasts. Choose a new `--out` directory on each replay. Omitting `--out` creates a fresh directory under `runs/`. For a standalone CLI, use `uv tool install "git+https://github.com/shihao-zhang/practice2bench.git@v0.2.0"`. Run the example commands from the checkout root.

| Sample | Expected outcome | Decision to inspect |
| --- | --- | --- |
| Original review | `valid_fail` | Claimed ¥2,180, exceeding the actual city's lodging cap, duplicating a meal allowance and including a missing receipt. |
| Correct review | `pass` | The line-by-line application of the policy gives ¥1,740. |
| Alternative correct review | `pass` | R08 is listed as pending and adds zero to this payment. |
| Adjacent task | `pass` on the variant | Moving R03 to Shanghai makes ¥600 payable and changes the total to ¥1,940. |

> **Python check scripts run with your account permissions.** The bundled replay verifies the shipped script fingerprints. Review all checks and imported helpers in an external pack. Use `--trust-checks` for a specific invocation once you trust its code. Use an isolated environment for unfamiliar code. [Script policy and grading](docs/verify.md)

## Build a task from your own work

Select the source with `--harness`. Choose the decision point, the evaluated output and the original materials. The indices below belong to the synthetic session. Execute `slice attest` once the expert confirms that the materials suffice. Session A prepares the task and previews what the interviewer will receive.

~~~sh
uv run --locked p2b import examples/travel-expense/trace/session.jsonl --harness codex --out runs/episode.json
uv run --locked p2b episode show runs/episode.json
uv run --locked p2b slice runs/episode.json --t0 8 --t1 9 --materials examples/travel-expense/materials --final examples/travel-expense/final --test-point full_delivery --out runs/slice
uv run --locked p2b slice attest runs/slice
uv run --locked p2b pack init runs/slice --id expense-01 --family expense --out bench/expense-01
uv run --locked p2b author context bench/expense-01 --include-materials --recipient "my authoring Agent" --plan
~~~

A replaces `--plan` with `--json` in the last command. Give that output and the Skill's opening prompt to a fresh session B. B interviews the expert and drafts criteria with file tools disabled. A runs `p2b author audit-transcript TASK TRANSCRIPT` on the pre-reveal record, reveals the candidate answer, checks the evidence, prepares contrast samples and validates the pack. Tasks with incomplete materials belong in the archive. Store interview logs and private tasks locally. [Eight-step authoring Skill](skills/p2b-author/SKILL.md) · [Commands and rubric format](docs/authoring.md)

## Four harnesses and two task modes

A **combination** pairs a harness snapshot with a model. Snapshots inventory instructions, skills, permissions and other settings. Credentials remain references. Run `p2b harness list --json` for local versions and capabilities. Each adapter supports trace import, snapshot and restore, document delivery and judging. Live execution requires its CLI and an available model. The guides describe installation and the tested environments.

| Harness | Trace input | Document mode |
| --- | --- | --- |
| [Codex](docs/adapters/codex.md) | Local rollout JSONL | Native `codex exec` with restricted instructions and a model request |
| [Claude Code](docs/adapters/claude-code.md) | Selected project session JSONL | `claude --print` with a hosted account or explicit local service |
| [OpenCode](docs/adapters/opencode.md) | JSON from `opencode export` | `opencode run` with a provider-qualified model ID |
| [Antigravity](docs/adapters/antigravity.md) | Selected native conversation log | Streaming `agy` with per-call tool policy checks |

`tools: none` is the default for new and existing tasks. It measures the model, supported runtime parameters and selected instruction text. An MCP-only change with identical effective inputs yields an inconclusive comparison. With `tools: sandboxed`, the harness uses controlled tools on a temporary copy of the materials and writes deliverables under the permitted paths. Preview tools, write scope, network policy, timeout and budget with `--plan`. A missing isolation capability gives a structured reason. OpenCode workspace trials require WSL or a Linux container. Workspace tools list files, read text, query CSV data with restricted SQL, and write draft and deliverable files. Optional Python execution requires a separately configured local Docker image. [Tools and environments](docs/workspace.md) · [Restore rehearsal](docs/run.md)

## Reproduce the three-vendor Linux trial

The GitHub Actions workflow installs the CLI on a temporary Linux host, authors a task with two independent model sessions, then alternates two combinations. Claude Code uses Alibaba Qwen, OpenCode uses IBM Granite, and a separate Claude Code judge uses Microsoft Phi. The runner downloads the quantized weights from the three official repositories and verifies the pinned revisions and SHA-256 hashes. Three endpoints listen only on loopback in an isolated network. The trial retains its synthetic interview, audit, deliverables, decisions and report.

In a repository where you have write access, including your own fork, open Actions → **Three-vendor release trial** → **Run workflow**. Download `synthetic-trial` to inspect `report.md`, `totals.json` and the raw criterion results. You can also inspect the saved release evidence. This route needs no model accounts. [Workflow and commands](.github/workflows/three-vendors.yml) · [Pinned weights](scripts/acceptance/three_models.json) · [Release evidence](docs/release-v0.2.0.md)

## Alternate combinations using hosted model accounts

This example requires signed-in Codex and Antigravity CLIs with available model quota. Continue from the offline replay. To use the task from a two-session interview, substitute its frozen directory for `runs/replay/task`. The subjects use models from OpenAI and Google. The judge uses an Anthropic model via Antigravity. Adjust the specific model IDs for your account. Snapshot discovery starts in the public example directory and may include repository instructions. Calibrate the sample decisions and preview the outgoing data.

~~~sh
uv run --locked p2b harness list
uv run --locked p2b pack calibrate runs/replay/task --judge fake
uv run --locked p2b snapshot --harness codex --home examples/travel-expense --project examples/travel-expense --user-root examples/travel-expense --out bench/snapshot-A
uv run --locked p2b snapshot --harness antigravity --home examples/travel-expense --project examples/travel-expense --user-root examples/travel-expense --out bench/snapshot-B
uv run --locked p2b combo create --harness codex --snapshot bench/snapshot-A --model gpt-6.2-astra --out bench/a.yaml
uv run --locked p2b combo create --harness antigravity --snapshot bench/snapshot-B --model "Orchestrator (Carbon)" --out bench/b.yaml
uv run --locked p2b run runs/replay/task --combo bench/a.yaml --combo bench/b.yaml --interleave --runs 2 --judge "antigravity:Claude Sonnet 5.5 (Low)" --timeout 480 --budget 3600 --out runs/comparison --plan
~~~

After reviewing the recipients and inputs, execute the batch. Its order is A, B, A, B. If all four calls deliver an artifact, the two judged criteria require eight grading calls. Each record retains the combination, requested and reported models, artifacts, criterion decisions and data flow.

~~~sh
uv run --locked p2b run runs/replay/task --combo bench/a.yaml --combo bench/b.yaml --interleave --runs 2 --judge "antigravity:Claude Sonnet 5.5 (Low)" --timeout 480 --budget 3600 --out runs/comparison
uv run --locked p2b report runs/comparison --format md
~~~

Two observations per group exercise the schedule and fall below the directional threshold. For a regression decision, record your expectations first and repeat A to estimate variation. A directional result requires five eligible runs per comparison group, four A/A observations, two-sided Fisher p ≤ 0.05 and an absolute difference exceeding the observed A/A spread. Only passes and valid failures enter the ability denominator. Critical failures are listed separately. A confirmed deterministic hard failure and a concurrent judge fault both remain visible. Comparisons of three or more groups are pairwise. [Combinations and scheduling](docs/harness.md) · [Reading reports](docs/scoring.md)

Sample metadata records provenance. An eligible task without an independently sourced alternative answer receives a warning. Boundary coverage lists the samples that exercise rejection and acceptance for each criterion. If every eligible run from combinations representing at least two vendors fails the same criterion, the report flags `suspect_task` and excludes the task from the ability denominator pending expert review. Use `p2b task review TASK --resolve "findings"` to record the expert's conclusion. Judged criteria still require independent blind labels for validation.

## Data flow and compatibility

| Commands | Input and recipient |
| --- | --- |
| `import`, `episode`, `slice`, `pack init/validate`, `author reveal/audit-transcript`, `combo`, `task review`, `report` | Read and write selected local files. `snapshot`, `restore` and `harness list` may query a local CLI. |
| `author context` | Writes the context to stdout. Giving it to an interviewer exposes the listed material to that model service. The candidate enters the bundle after reveal. |
| `run` | The selected harness's service receives the instruction, frozen conversation, visible materials and selected instructions. Workspace tool results enter the subject's context. `--plan` covers both subject and judge destinations. |
| `verify`, `pack calibrate` | Trusted Python scripts execute locally. The selected judge receives one criterion, its necessary quote and the artifact. `--plan` lists filenames, byte counts and recipients. `--judge fake` replays local decisions. |
| `demo` | Replays a public synthetic task. `--offline` uses local recordings. Live mode saves its plan to `plan.json` in the output directory. |

The judge's model vendor must differ from all subject vendors. A conflict, unpinned model or unknown vendor withholds external decisions. Local checks proceed and judged criteria receive `undecidable` with a reason. For `verify`, supply the original artifact directory alongside its run metadata or declare the subjects with `--combo`. Keep real sessions, tasks, snapshots and run evidence in private directories.

The `--agent`, `--config`, `p2b config snapshot` and `p2b config restore` aliases print migration hints in v0.2 and are scheduled for removal in v0.3.0. Use `--harness`, `--combo`, `p2b snapshot` and `p2b restore` respectively. Prior task packs and run records remain readable. Understanding how reliably tasks capture professional judgment requires sustained use with real experts. [Synthetic scenario](examples/travel-expense/README.md) · [Changelog](CHANGELOG.md)

# v0.2.0 acceptance evidence

The observations below use public synthetic expenses. The native CLIs and model weights are identified separately. A completed run shows what a particular combination did on this task. Model judgments still require independent human labels for validation.

## Acceptance by card

| Card | Evidence |
| --- | --- |
| [M2-1 · v0.2.0a1](https://github.com/shihao-zhang/practice2bench/pull/2) | Six Fisher cases exercise the minimum counts, two-sided test and A/A spread. A clean synthetic interview transcript passes the candidate-fragment audit, and a deliberately contaminated copy fails. Unrecognized executable checks require per-invocation trust. A deterministic hard failure on a completed eligible run remains countable when the judge fails, with the judge fault preserved separately. |
| [M2-2 · v0.2.0a2](https://github.com/shihao-zhang/practice2bench/pull/3) | Shared harness interfaces, portable model combinations, cross-vendor grading, version checks and pairwise reports. In the Windows Codex restore rehearsal, restoring one instruction returned the full manifest SHA-256 to A. A local synthetic live trial requested and reported `gpt-6.2-astra`, met four deterministic criteria and withheld the two judged decisions with no external judge selected. |
| [M2-3 · v0.2.0a3](https://github.com/shihao-zhang/practice2bench/pull/4) | Three additional native adapters, importers, synthetic traces and opt-in smoke tests. Version-specific guides record session formats, sign-in, settings, restoration and how each client disables tools. The PR lists aggregate counts from real CLI session files generated with synthetic inputs. |
| [M2-4 · v0.2.0a4](https://github.com/shihao-zhang/practice2bench/pull/5) | Native tool loops with a restricted workspace service. A Windows Codex trial read both files, queried the CSV and wrote its result, with the canary intact. The randomized tool test checks the amount independently. Tests cover write scope, outward requests, canary changes, process-tree termination, and OpenCode environment requirements. [Tool policy and platform evidence](workspace.md) |
| [M2-5 · v0.2.0a5](https://github.com/shihao-zhang/practice2bench/pull/6) | Sample provenance and calibration receipts identify which criteria each contrast exercises. Reports flag repeated failures shared across vendors and exclude suspect tasks from ability counts until expert review. A real Qwen output exposed an arithmetic error in the original verifier. All three packs were revised and recalibrated. [Scoring protocol](scoring.md) |
| [M2-6 · v0.2.0](https://github.com/shihao-zhang/practice2bench/pull/7) | Fresh installation, two-session authoring, two native clients with different subject-model vendors, a third vendor as judge, an interleaved four-trial report and review of the public terminology. The release PR provides the exact revision and CI links. |

## Fresh installation

On 2026-12-05 a fresh Windows clone of candidate `f4d640f` completed `uv sync --locked --offline` with a warm cache. Cloning and installing took 12.81 seconds. The offline replay took another 5.58 seconds. Independently installing the Git commit with `uv tool install` into a new tool directory took 27.61 seconds and reported version `0.2.0`. The bilingual README's local commands for import, episode summary, selection, attestation, initialization, authoring preview, calibration, harness inventory, snapshots, combinations and the hosted-route plan ran successfully. The lockfile and worktree were clean.

At `f4d640f`, the Ubuntu and Windows quality jobs each passed Ruff lint, formatting and strict mypy, with 213 pytest cases passed, one environment-specific case skipped and four live tests deselected. The native model trials run separately. The Windows check also ran `p2b demo --offline` with an automatically selected output directory. The four legacy import, run, snapshot and restore forms each emitted their migration hint and completed. [Checks at the tested commit](https://github.com/shihao-zhang/practice2bench/actions/runs/47496804985) · [Latest checks for M2-6](https://github.com/shihao-zhang/practice2bench/pull/7/checks)

## Two-session authoring on Windows

A fresh Antigravity session using `gemini-4-carbon-high` selected t₀ = 8 and t₁ = 9 in the synthetic 15-record Codex episode. The host froze the selected material and obtained the simulated expert's attestation. A separate Codex session using `gpt-6.2-astra` received the Skill's opening prompt and the pre-reveal context from `p2b author context --include-materials` in an empty workspace with file tools disabled. It proposed nine criteria. All nine quotes were present in the instruction or materials. The audit of its transmitted text and reply found zero of ten candidate-only fragments. The host mapped the proposals to six published executable criteria before reveal, then validated the task. Expected answers and contrast scores came from the synthetic scenario.

An earlier attempt to use Carbon as interviewer timed out, and a subsequent attempt lacked the required tool-policy receipt. These attempts produced no accepted interview. Using Codex for B completed the exercise. M2-1 also records an independent two-session Antigravity rehearsal and a deliberately contaminated transcript. Counts show what was observed in the supplied transcripts. A real expert's time, difficulty and judgment remain questions for the separate self-use track.

## Three model vendors on Linux

The trial downloads official GGUF weights at fixed repository commits and verifies each SHA-256. A pinned llama.cpp image serves each weight on its own loopback endpoint. Temperature is zero and responses follow a JSON schema. The Docker clients and servers share a network with only the loopback interface. The workflow starts from a fresh checkout and uses locked dependencies for the README replay. It installs the native clients and the candidate package in a new image for the model experiment. The settings and weights are temporary. The workflow artifact contains synthetic inputs, replies, task pack, audit, plans, model identities, verdicts, and the Markdown and JSON reports. [Workflow](../.github/workflows/three-vendors.yml) · [Source commits and full hashes](../scripts/acceptance/three_models.json) · [CLI exercise](../scripts/acceptance/three_vendors.py)

| Role | Native CLI | Weight and model vendor | Official source |
| --- | --- | --- | --- |
| A and simulated author | Claude Code 2.1.337 | Qwen3-4B, Alibaba | [Qwen Q4_K_M](https://huggingface.co/Qwen/Qwen3-4B-GGUF/tree/bc640142c66e1fdd12af0bd68f40445458f3869b) |
| B | OpenCode 2.4.5 | Granite 3.3 2B Instruct, IBM | [Granite Q4_K_M](https://huggingface.co/ibm-granite/granite-3.3-2b-instruct-GGUF/tree/7cdf86ccd1f1bb3491c9b7017b033f2e51367397) |
| Independent judge | Claude Code 2.1.337, separate snapshot | Phi-3 Mini 4K Instruct, Microsoft | [Phi Q4](https://huggingface.co/microsoft/Phi-3-mini-4k-instruct-gguf/tree/a64113399c2f6b8ad3e11c394733a2ddadaa7f33) |

In the first CPU trial, two separate Qwen client calls received the synthetic episode and the blind context respectively. The audit of 15 nonempty lines matched zero of ten candidate-only fragments. Reading B's reply exposed an authoring problem. The model had copied the historic failure table from its visible context. The transcript passed the leakage test while failing the interview objective. The revised rehearsal puts the historical records before the live authoring instructions and explicitly checks that B writes questions, answers and proposed criteria. [First four-trial experiment](https://github.com/shihao-zhang/practice2bench/actions/runs/47496805095)

The first experiment used an explicit judge snapshot, `--interleave --runs 2` and synthetic inputs. All four calls reported the expected model ID, matched their planned data flow and preserved the canary. Eight independent Phi decisions were recorded. There were zero timeouts and infrastructure errors.

| Sequence | Subject | Critical failures | Raw outcome |
| --- | --- | --- | --- |
| 1 | Qwen | total, lodging | `valid_fail` |
| 2 | Granite | total, lodging, meal | `valid_fail` |
| 3 | Qwen | total, lodging, meal | `valid_fail` |
| 4 | Granite | total, lodging, meal | `valid_fail` |

The first Qwen answer gave ¥0 for the R05 allowance and R09 lodging, and printed a total of ¥1,490. The first Granite answer charged ¥600 for the capped R03, ¥80 for R06 and ¥160 for the missing R08 receipt. All four missed `group`, `lodging` and `total`. With two distinct vendors the report flagged `suspect_task`. Each group retained two raw valid failures and two exclusions, leaving zero eligible observations. The A/B conclusion was inconclusive. The shared-failure flag calls for review of the task and its checker. These small models made substantive mistakes on the materials.

Phi marked the citations criterion met for the first Qwen answer, even though that table omitted the required policy clause numbers. Some judgment explanations hit the trial decoder's 160-character limit. The two judged criteria carry `needs_human_review`. The trial establishes independent routing and leaves grading accuracy open.

In the completed follow-up at `d2023ad`, session B produced three distinct questions, simulated expert answers and draft criteria. It identified the Chengdu cap and the missing-invoice rule, but called ¥600 compliant while also pointing out that ¥600 exceeds ¥400. It also conflated a meal purchase with a meal allowance. Its eight-line supplied transcript passed the ten-fragment audit with zero matches. The simulation matched three rubric topics before reveal; total, citations and grouping were added with recorded evidence after reveal. Six criteria were frozen and displayed in the coverage report. [Completed Linux end-to-end trial](https://github.com/shihao-zhang/practice2bench/actions/runs/47498089962)

The follow-up recorded four `valid_fail` outcomes, zero timeouts or infrastructure errors, all four expected canaries, and eight real Phi decisions. The groups alternated Qwen, Granite, Qwen, Granite. All four failed total. Trial 3 failed total alone among the hard constraints; the other three also failed lodging and meal. The common total failure triggered `suspect_task` and an inconclusive comparison with both groups excluded from the ability denominator. Each actual transfer's UTF-8 length, hash and receiving endpoint were checked against the retained artifacts and per-combination plans from both completed jobs.

The two executed trials capped the judge explanations at 160 characters. The final manual workflow removes the artificial length caps and includes explicit receipt assertions. A further queued job was canceled before it started. The completed runs above are the model evidence.

## What the expense verifier caught

In the adjacent city case, an OpenCode run using Qwen3-4B printed the correct grand total of ¥1,940 but assigned ¥0 to the ¥100 meal allowance on R05. Its listed amounts added up to ¥1,840. The old total check accepted the stated number. The revised check verifies row IDs, each amount, their sum and the stated total, including a separate pending-items table. Regrading the retained answer gives `valid_fail` with the R05 discrepancy. Comparisons against an older checker revision require rescoring both sets of retained artifacts. [Counterexample and revised checks](https://github.com/shihao-zhang/practice2bench/pull/6)

The Linux Docker trial with Harbor 0.28.0 exercised correct and original failing answers on the primary and adjacent packs. Rewards were 1, 0, 1 and 0. The later trial repeated the checks after the total verifier revision. [Initial Harbor trial](https://github.com/shihao-zhang/practice2bench/actions/runs/47493051862) · [Revised calibration and Harbor trial](https://github.com/shihao-zhang/practice2bench/actions/runs/47495996267)

For the published primary pack, total, lodging, meal, invoice and citations have accepting and rejecting samples. Grouping has accepting samples only. The final primary and adjacent packs include the separately produced `alt_anthropic` alternative. Both submissions retain R08 at zero when showing it in the main and pending tables. The group checker now accepts this legitimate repeated presentation while checking employee grouping within each table. The workspace variant has no independently sourced correct alternative and displays the corresponding warning. Published calibrations use recorded judgments for the two unvalidated criteria. [Primary provenance](../examples/travel-expense/task/p2b/samples/origins.json) · [Calibration record](../examples/travel-expense/task/p2b/boundary.json) · [Revision and provenance checks](authoring.md)

## Supported scope and open items

Document trials cover selected instructions, model, and supported runtime settings. Workspace trials expose only the listed file and SQL operations, with optional Python in a local Docker image. OpenCode requires WSL or a Linux container for workspace tasks. Arbitrary host tools and business systems that send messages externally lie outside the tested interface. The tool-policy receipts identify which operations actually ran. [Workspace trial scope](workspace.md)

The Linux three-vendor flow used genuine Claude Code and OpenCode executables against pinned, local model weights. On this PC the owner could not sign in to hosted Claude Code, and free hosted OpenCode models reported quota limits. The hosted Codex/Carbon/Sonnet comparison in the README was verified through the planning step. The Windows host had exhausted relevant model quota during preparation. The Linux trial supplied the complete independent-vendor comparison. Independent human grading and a full task from private expert work remain part of self-use. [Adapter-specific evidence](harness.md)

A Windows Antigravity/Sonnet document trial reported the actual Anthropic model but its response failed the declared delivery format (`infra_error / invalid_agent_response`). In a workspace trial, the harness made three successful MCP operations and produced ¥1,740 on offline inspection. An unresolved hook denial invalidated that run as `infra_error / boundary_violation`. Neither was counted as a business failure. The associated workspaces and opt-in tests explain the boundary evidence. [Native client records](https://github.com/shihao-zhang/practice2bench/pull/4) · [Workspace records](https://github.com/shihao-zhang/practice2bench/pull/5)

`--agent`, `--config` and `p2b config snapshot/restore` print migration hints and are scheduled for removal in v0.3.0. Current commands use harness, model, snapshot and combination terminology. Legacy JSON keys and historical design/release documents retain their original identifiers. [Migration guide](harness.md) · [v0.1.0 evidence](release-v0.1.0.md)

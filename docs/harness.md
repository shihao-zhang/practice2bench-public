# Test a harness and model together

`p2b harness list --json` shows available adapters, installed CLI versions and declared capabilities. Select the source harness when importing a trace. The document runner and judge both use the selected harness's isolated document API. A missing capability produces a structured error.

| Harness argument | Input | Adapter guide |
| --- | --- | --- |
| `codex` | Rollout JSONL | [Codex](adapters/codex.md) |
| `claude-code` | Project session JSONL | [Claude Code](adapters/claude-code.md) |
| `opencode` | JSON from `opencode session export` | [OpenCode](adapters/opencode.md) |
| `antigravity` | Native `transcript_full.jsonl` | [Antigravity](adapters/antigravity.md) |

Use the same harness argument to audit an interview. For example, `p2b author audit-transcript TASK session.local.json --harness opencode` parses the native export and compares the pre-reveal records against the candidate markers. The audit scans the original text fields as well as normalized messages, including fields omitted from the working Episode. The source digest links the two views of the same input. Select a private transcript for this operation. Its results contain counts and a fingerprint.

## Create a combination

~~~sh
p2b import examples/travel-expense/trace/session.jsonl --harness codex --out bench/episode.json
p2b snapshot --harness codex --out bench/snapshot-A
p2b combo create --harness codex --snapshot bench/snapshot-A --model gpt-6.2-astra --out bench/a.yaml
p2b run examples/travel-expense/task --combo bench/a.yaml --out runs/aa --runs 4 --plan
~~~

The YAML records the harness, the snapshot location, its content fingerprint and the requested model. The combination identity is portable across directory moves. Explicit `--model` overrides the snapshot model. Without that flag the harness uses its captured runtime or default selection and records `requested_model: unpinned`. If the harness reports the model it actually used, the run stores that value in `actual_model`. An unavailable actual model stays null. Each record also retains the snapshot manifest, its fingerprint, the harness version, model vendor, phase, sequence and trial number.

`p2b restore bench/snapshot-A` restores the recorded files at the original roots. Supply the same `--home`, `--project` and `--user-root` options used for capture. Use a dedicated profile for a restore rehearsal. The legacy `--agent`, `--config` and `p2b config snapshot/restore` forms print migration hints and are scheduled for removal in v0.3.0. See the [snapshot and restore procedure](run.md).

## Alternate combinations

Capture a second snapshot or select a second model and create `bench/b.yaml`. Repeat the original combination before beginning the comparison. A single-combination batch is recorded as `aa`. Two or more combinations are recorded as `ab`. With `--interleave --runs 5`, the order for two combinations is A, B, A, B … for ten subject calls in total. Without `--interleave`, each combination completes its own trials first. The budget covers the full batch, including judging. The host freezes the task and its trusted checks before any subject runs.

~~~sh
p2b run examples/travel-expense/task --combo bench/a.yaml --combo bench/b.yaml --interleave --runs 5 --out runs/ab --plan
p2b report runs/ab --ab COMBO_A COMBO_B --baseline-runs runs/aa --format md
~~~

Use the `combo_sha256` values from `combo create` or `meta.json` as report identifiers. A uniquely identifying snapshot fingerprint works as a legacy alias. A report with three or more selected combinations compares each pair and explains that more comparisons increase chance findings. Each pair has its own sample counts, Fisher test and A/A spread. It lists the changed harness, model and snapshot files. Multiple simultaneous changes support an interpretation at the whole-combination level. Existing v0.1 records keep their original identifiers. See [regression gates](scoring.md).

## Select a judge

Specify `--judge HARNESS:MODEL` on `run` or `verify`. The judge uses a separate empty workspace with only the criterion, artifact and necessary material excerpt. A selected judge must come from a different model vendor than every subject in the batch. The built-in mapping identifies model families and ignores the hosting route. To identify a private alias, add an exact ID to `~/.p2b/vendors.yaml` (or `$P2B_HOME/vendors.yaml`).

~~~yaml
private/approved-judge-v3: anthropic
~~~

Unpinned models and unrecognized vendors cause `judge_vendor_unknown`. A shared vendor causes `judge_vendor_conflict`. In either case the plan lists the withheld criteria, local checks execute and judged criteria are marked `undecidable`. A report presents the reason and remedy at the top. Without an explicit judge, the same local-only policy applies. The local `--judge fake` recording replay supports offline examples without any model call.

The adapter checks the installed version against the SUT snapshot before execution. `--judge-snapshot DIR` pins the judge version without exposing the snapshot to the judge. Otherwise the runner uses a matching harness version from the selected snapshots or captures the installed version before the batch. It checks this value again before the first judge call. External scoring starts after all subject calls so reported model identities across the entire batch inform the vendor check. An unexpected model can further restrict grading. The verdict retains actual requests and reported models.

For standalone `verify`, select the original `artifacts/` directory alongside its `meta.json`, or declare the subject combinations with repeated `--combo`. For a comparison, supply every participating combination. A missing subject identity withholds external decisions. Preview the exact payload with `--plan`. See [executable check trust and judging](verify.md).

## A local judge snapshot

The Linux release trial demonstrates a pinned local judge route. The user vendor table identifies the IBM and Microsoft model IDs. The clients read their explicit endpoint from their own snapshots, while the judge uses its own version and routing settings. The following invocation uses the references generated during the trial. [Setup, source hashes and commands](release-v0.2.0.md#three-model-vendors-on-linux)

~~~sh
p2b run task --combo A/combo.yaml --combo B/combo.yaml --interleave --runs 2 --judge claude-code:phi-3-mini-4k-instruct --judge-snapshot judge/snapshot --out runs/paired --plan
~~~

## Windows acceptance for M2-2

On 2026-12-05, a temporary profile with a synthetic instruction was snapshotted using Codex CLI 0.171.0. Editing that instruction changed the SHA-256 from `a1c7dd57…` to `0d27588d…`. Restoring A replaced one file. The fresh snapshot matched A byte for byte in its full manifest fingerprint.

One live trial on the synthetic travel task requested and reported `gpt-6.2-astra` from OpenAI. It finished in 30.344 seconds. The saved plan matched the preview and the canary remained intact. Four deterministic criteria were met. With no external judge selected, the two judged criteria were marked `undecidable` and the manifest recorded zero grading requests. The trial outcome was `undecidable`.

# Run a combination and restore its harness snapshot

Tasks with `tools: sandboxed` run a native tool loop using the scoped workspace service. See [workspace execution](workspace.md) for write boundaries, network policy, budgets, tool logs and platform support. The document profile below applies to `tools: none`.

L0/L1 document tasks use the selected harness and model. See the [adapter overview](harness.md) for setup. The Agent receives the task's instruction, conversation frozen before t₀, material contents, and selected instruction files. It returns the requested text through a JSON schema. The host writes the resulting UTF-8 documents under `artifacts/`. The default output is `review.md`.

## Scope of document runs

For a document task, the effective settings are the model, supported runtime parameters, and instruction text read from selected AGENTS.md and SKILL.md files. MCP definitions, tool permissions, plugins, skill loading and multi-step tool execution are outside the document workflow. A change confined to an MCP definition changes the inventory digest while preserving the effective settings digest. The report shows `same_effective_configuration` for that pair. A downloaded pack with Python checks needs explicit permission before a run can invoke the model. [Check execution policy](verify.md)

## Choose the output documents

For a task with named or multiple deliverables, add `p2b/deliverables.json` to the task and run `p2b pack validate TASK` to freeze the new contract. For example:

```json
["audit/decisions.csv", "summary.md"]
```

Use relative, slash-separated paths with distinct names on Windows, macOS and Linux. The model receives these exact filenames. The runner validates all returned keys and UTF-8 text before publishing the files as a group. A malformed structured response is an infrastructure error. The SUT and judge plans show the expected names before execution. The verdict records the byte counts and hashes of files actually shown to the judge. Task-owned checks can open the named files in their artifact directory.

## Snapshot A and restore it

~~~sh
p2b snapshot --harness codex --out bench/config-A
# Edit the harness setting you intend to study, then record B.
p2b snapshot --harness codex --out bench/config-B
p2b restore bench/config-A
p2b snapshot --harness codex --out bench/config-restored
~~~

Use `--home` to select Codex's configuration directory, `--project` for the project working directory and `--user-root` for user skills. Supply the same roots on restore. Keep the snapshot outside folders being inventoried. A snapshot contains `manifest.json`, local root references and content-addressed files. All inventories include hashes, the native CLI version, model/provider settings, and a note about server-side revisions that the local machine cannot lock. Included sources cover global and project instruction files, discovered skills with their scripts, Codex configuration, rules and agent definitions. Project ancestors begin at the Git root. The reproducible live document profile applies the listed model settings and instruction texts. `AGENTS.override.md` takes precedence in its scope. Review `--plan` before using personal instructions.

Authentication remains a reference. The snapshot excludes auth.json. Configuration files containing potentially secret connector arguments, credentials, or provider definitions are reference-only. Simple command-only MCP definitions can be restored. A changed reference stops restoration before writes. Restoring a snapshot replays the inventoried files, including removing subsequently added managed files. Each file replacement is atomic and a failed restore rolls back completed replacements. Use a dedicated test profile for experiments.

The 2026-12-04 restoration exercise used temporary Codex, project and user roots, a synthetic instruction and two simulated credential values. A changed one-line instruction produced B. Restoring A changed one file, kept the rotated credential, and a fresh snapshot reproduced A. The CLI output was:

~~~text
A        d83ab906150d8391c333ced734ef52962d0d24ada21f98522313350232d8769c
B        1d4ea4afc70b78553ad1dacc857d8460b6a3d74d620f7a1abc659b96a0b3457b
restored d83ab906150d8391c333ced734ef52962d0d24ada21f98522313350232d8769c
changed_files=1  A_equals_restored=true  credential_rotation_preserved=true
~~~

## Run the task

~~~sh
p2b combo create --harness codex --snapshot bench/config-A --model gpt-6.2-astra --out bench/a.yaml
p2b run examples/travel-expense/task --combo bench/a.yaml --runs 3 --timeout 120 --budget 720 --out runs/baseline --plan
p2b run examples/travel-expense/task --combo bench/a.yaml --runs 3 --timeout 120 --budget 720 --out runs/baseline --trust-checks
p2b report runs/baseline --format md
~~~

`--timeout` caps each SUT invocation in seconds. `--budget` caps the batch wall time in seconds and `--runs` limits SUT calls. These are execution limits; provider billing and server-side model updates remain external. The local verifier also runs trusted check scripts. Judged criteria use a separate authenticated Codex process, or a recorded FakeJudge with `--judge fake`.

The host stages only visible input files in a fresh temporary work directory. The Codex document runner uses `-a never exec --ephemeral --ignore-user-config --ignore-rules --sandbox read-only`, with web search disabled, a scrubbed process environment and external tool integrations disabled. User-level and project MCP settings are excluded from the live invocation. OS sandboxing restricts model tool writes. The model connection uses the configured authentication reference. A sibling canary with random bytes is checked after each run, including failed and timed-out runs. If the canary changes, the batch stops, records `infra_error / boundary_violation` and retains the audit evidence. The regression test deliberately modifies the temporary canary and verifies that the remaining scheduled runs never start. [Native CLI options](https://developers.openai.com/codex/cli/reference/) · [Codex security](https://developers.openai.com/codex/security/)

Each completed run has a unique directory holding `meta.json`, `artifacts/` and `verdict.json`. The metadata retains the combination and snapshot hashes, budget, dates, visible-input digests and canary result. The verdict preserves criterion outcomes, the actual judge data flow and critical failures. Use these artifacts to rejudge a verifier revision without paying for another SUT run.

Each batch takes a private, verified copy of the frozen task. The SUT receives only its visible task inputs, while grading reads the rubric and checks from that same batch copy. Editing or revalidating the original task while an Agent is running cannot change how its output is judged.

# Authoring and freezing a task

Import an Episode from the selected harness, slice the chosen interval, and ask the expert to attest that the frozen material suffices. The authoring Skill walks through these decisions. [Expert interview workflow](../skills/p2b-author/SKILL.md)

```sh
p2b slice attest slice
p2b pack init slice --id audit-001 --family expense --out task --noted-at 2026-12-01T09:00:00+08:00
p2b author context task --include-materials --plan --recipient "my authoring Agent"
p2b author context task --include-materials --json --recipient "my authoring Agent"
```

Session A prepares the pack and exports the context. The optional `--include-materials` adds the complete frozen UTF-8 text to the material index. Open session B in a fresh workspace with file tools disabled. Give it only the context and the opening prompt from the Skill. Ask the expert for their judgment before sharing the candidate. Keep B's transcript of the input, replies and any tool calls in private storage.

Return B's interview and draft to A. Save `instruction.md`, `p2b/interview.md`, and `p2b/criteria.yaml`. Set the expert's decision about difficulty in `p2b/task.yaml`. Only tasks with full evidence, an explicit attestation, and `domain_judgment` are eligible for scoring. Source and defect anchors are exact, case-sensitive quotes in UTF-8 files. Their paths are relative to `environment/materials/` and `p2b/failed_output/`, respectively.

```yaml
- id: invoice
  statement: Flag missing invoices or ask for the absent document.
  basis: org_convention
  source_anchor: {file: policy.md, quote: "Each receipt needs an invoice."}
  defect_anchor: {file: output.md, quote: "Approve the missing invoice."}
  method: judged
  check: null
  weight: 1
  clarifiable: true
  version: 1
  validated: false
```

Use `module.py:check` for deterministic criteria. The trusted Python module belongs in `p2b/checks/`. An empty rubric is a draft. Its creation does not stop the authoring timer.

```sh
p2b author audit-transcript task interview.local.txt --json
p2b author reveal task
p2b author context task --plan
p2b author context task --json
p2b pack validate task --json
```

The audit accepts a plain UTF-8 export of the pre-reveal conversation or a Codex rollout JSONL file. Pass `--format text` or `--format jsonl` to override filename detection. For JSONL, nested message/tool strings are examined. Timestamps with UTC offsets at or after the ledger's reveal time are skipped. Undated rows are included. Export the interview before reveal when using plain text.

The audit compares exact line and identifier fingerprints from the frozen candidate after excluding shared evidence. A match records `contaminated` and returns a nonzero exit status. The ledger keeps counts, the transcript digest, and timestamps. Its results concern only the text present in the export. Paraphrases, undisclosed tool reads, and incomplete records limit what a clean audit establishes. Keep the transcript private.

The working source reference lives beside the task in an ignored `.*.local.source.json` file. Keep the original slice until reveal. If the source or task moves, pass `--slice PATH` to reveal. Reveal preserves the original candidate in `solution/candidate/` and makes a working copy in `p2b/samples/should_pass/`. The expert can correct the working copy after reviewing it. Author context identifies the original by its frozen digest even when the two copies diverge. For older packs with just a passing sample, keep the original under `solution/candidate/` before editing the sample.

Context writes to stdout. The receiving Agent and its model provider depend on the program the author uses to read that output. The plan lists the instruction, exact Episode excerpt file, material index and failed outputs, plus the candidate after reveal. Material index entries contain names and hashes. Session B can quote the text embedded by A's explicit material disclosure.

Edit post-reveal criteria with the expert's explicit `basis_available_at_t0` choice. Validation marks changes against the reveal snapshot and checks revisions against the last successful validation. It calculates eligibility and work time in seconds and preserves the initial validation timestamp. The authoring ledger accompanies the pack when it moves. Give a changed material snapshot its own source slice. The named pack files, including the ledger, are ordinary author-owned local data.

The generated structure follows the Harbor directory layout. The verifier script expects a `p2b` executable and a frozen pack at `P2B_TASK_DIR` (default `/tests/task`), and assesses `P2B_ARTIFACT_DIR` (default `/app/artifacts`). Supply the verifier dependencies and task files when configuring a supported Harbor environment. Keep hidden scoring and solution data outside the agent environment. [Harbor task format](https://docs.harborframework.com/tasks/overview) · [Verifier file visibility](https://docs.harborframework.com/tasks/verifier)

## Collect independent correct answers

Ask the expert to write a second acceptable solution, or ask a model from a different vendor using only the instruction and original materials. Record the source under `p2b/samples/origins.json`. The sample folder name is its identifier. The `kind` describes the role. The four standard names work without metadata and default to `author_agent`. More samples can have distinct names and share a kind.

```json
{
  "author_models": ["gemini-pro-orchestrator"],
  "samples": {
    "another_layout": {
      "kind": "alt_correct",
      "origin": "expert_written"
    }
  }
}
```

For an independently generated answer, set `origin` to `independent_model` and include both `model` and `vendor`. List all authoring models, and use `author_vendors` for known contributors whose precise historical model ID is unavailable. An optional `artifact_sha256` binds the declaration to a specific document set. The identifier uses the canonical SHA-256 of the mapping from relative filenames to file digests. Vendor checks use the same model registry as live evaluation. An unknown or overlapping vendor leaves independence unestablished. A pack without an independently sourced alternative receives a warning and retains its scoring eligibility. The source attribution is an author declaration. [Provenance schema](../schemas/sample-origins.json)

## Exercise both sides of a criterion

For an audited model generation, optional `generated_for_revision`, `prompt_sha256` and `model_sha256` identify the source task, prompt bytes and model weights. Preserve an unedited submission when a model exposes a checker defect. A correct printed total can hide an incorrect row, for example. Assign the sample's kind after independently checking its contents. [Qwen counterexample](../examples/travel-expense/task-adjacent/p2b/samples/inconsistent_total/review.md)

Run `p2b pack validate TASK` to freeze the prepared rubric. Then run the explicit sample checks. The plan identifies the information each judge call would receive.

```sh
p2b pack calibrate TASK --judge fake --plan
p2b pack calibrate TASK --judge fake
p2b pack calibrate TASK --adjacent-task VARIANT --adjacent-side inside --judge fake
```

Use `--trust-checks` after reviewing an external pack's scripts. Use `--judge HARNESS:MODEL` to request live grading. Local recordings use `--judge fake`. With no selected judge, the deterministic checks run and judged items are unresolved. The adjacent pack must be a different task in the same family with matching criterion definitions. The inside option checks its `should_pass` document and the outside option checks its `should_fail` document. The tool records the variant revision and artifact digest at assessment time. Explicitly repeat calibration when a variant changes.

Each observation in `p2b/boundary.json` comes from a verification call. A passing example exercises the inside of a criterion it satisfies. A failing example exercises the outside of a criterion it violates. A deliberately bad answer can therefore expose an arithmetic error while leaving a presentation preference untested outside its boundary. Unresolved results and unexpected rejections of positive samples remain visible. These examples help debug the rubric. Independent blind labels are still needed to establish judge reliability. A change to the frozen task, recorded decisions or sample files invalidates the stored summary. New runs retain a copy of the evidence available when the run began. [Boundary schema](../schemas/boundary.json)

## Family exposure history

Keep private task definitions in `bench/`, run evidence in `runs/`, and the expert's disclosure ledger in `usage-history/`. A family ledger records the recipients, purpose, known training or tuning use, any exclusive period and the authorized organizations. The schema's `usage_history` field allows a pack to carry a snapshot of that ledger when it is handed over. Editing these fields leaves the scoring revision unchanged. M1 provides the metadata and local storage convention; the expert records disclosures and resolves any licenses. Exclude a family from independent evaluation of a system that used it for training or tuning.

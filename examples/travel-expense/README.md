# Synthetic travel-expense review

Every person, policy, expense and conversation in this directory was created for the demonstration. The example contains one family of two tasks. The original task asks for a complete review of ten expense rows. The adjacent task changes only the city on R03 and records the expected consequence before running the verifier.

| Entry | Purpose |
| --- | --- |
| `trace/session.jsonl`, `materials/`, `final/` | Synthetic raw rollout, two contemporaneous files, and candidate document. |
| `task/` | Frozen original; six criteria, local checks, blind interview and sample artifacts. |
| `task-adjacent/` | Separate pack and frozen materials for the same task family. |
| `quickstart.py` | Uses the installed CLI to replay the recorded authoring decisions and optionally run a real Codex. |

The original authoring pass used the p2b-author Skill and a fresh agy Orchestrator (Carbon) session with the candidate withheld. Carbon simulated the finance reviewer from the provided policy, ledger and original failure. The published rubric condenses that draft into six independently assessable statements, retaining the prescribed distinction between hard constraints, organizational convention and personal preference. Each pack records the interview and reveal. The two judged criteria remain unvalidated.

~~~sh
p2b verify examples/travel-expense/task examples/travel-expense/task/p2b/samples/alt_correct --judge fake --trust-checks
p2b verify examples/travel-expense/task-adjacent examples/travel-expense/task-adjacent/p2b/samples/should_pass --judge fake --trust-checks
~~~

## A counterexample from an independent model

For the primary and adjacent tasks, a fresh Claude Sonnet 5.5 (Low) conversation received only the instruction, policy and ledger, plus a request for one table per employee and a checked total. Native harness records identified `claude-sonnet-5-5-low` in both sessions. The unedited answers give ¥1,740 and ¥1,940. Both show R08 as zero in the employee table and again as zero in a pending-items table. This exposed a second verifier defect. Grouping now checks employee contiguity inside each table, while the total checker enforces consistency whenever an ID appears in more than one table. A separate live tool trial is required for the sandboxed task; the two document answers are only attached to their corresponding document packs. [Primary independent answer](task/p2b/samples/alt_anthropic/review.md) · [Adjacent independent answer](task-adjacent/p2b/samples/alt_anthropic/review.md)

The generation had no candidate, rubric or tools. Submission files preserve the provider's response. The provenance records the prompt and artifact digests. The four deterministic checks were executed; the two judged decisions in the offline replay were recorded by matching R08 and the cited policy clauses against the output. They remain marked for human review.

OpenCode running Qwen3-4B on the adjacent city task produced a document with the correct printed total of ¥1,940. It incorrectly assigned ¥0 to the R05 allowance, so its unique payable rows add up to ¥1,840. The earlier total checker only compared the printed figure with the expected sum. This model-generated error exposed a gap in the verifier. The document is preserved verbatim as a negative sample. Its metadata identifies the model, harness, vendor, prompt digest and task revision used during generation. [Original submission](task-adjacent/p2b/samples/inconsistent_total/review.md) · [Provenance](task-adjacent/p2b/samples/origins.json)

The updated checker requires every ledger ID to have a consistent payable amount equal to its entitlement, and requires the stated total to equal the sum of the itemized amounts. It joins rows from separately labelled tables by ID, including a table for pending items. All three packs have been re-frozen with the new check digest. Regrade older artifacts against this revision when comparing runs. The original rubric statement still describes the amount derived from the itemized decisions.

~~~sh
p2b verify examples/travel-expense/task-adjacent examples/travel-expense/task-adjacent/p2b/samples/inconsistent_total --judge fake --trust-checks --json
p2b pack calibrate examples/travel-expense/task --adjacent-task examples/travel-expense/task-adjacent --judge fake --trust-checks
~~~

The fake decisions are keyed by submitted content. Copying a correct document to a directory named `should_fail` preserves its recorded decision. A new document without a recording requires a live judge or human review. The candidate and the pending-invoice alternative both total ¥1,740. The adjacent answer totals ¥1,940. [Run the example](../../README.en.md) · [Harbor preparation](../../docs/harbor.md)

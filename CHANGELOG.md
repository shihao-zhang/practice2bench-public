# Changelog

## v0.2.0a5

- Record the origin of each contrasting answer and warn when an eligible task lacks an independently written alternative.
- Calibrate positive, negative and adjacent examples against individual criteria. Reports retain actual evidence for both sides and identify criteria with only one observed side.
- Screen common failures across vendors. Exclude suspect tasks from ability counts until the expert records a resolution. Reassess new evidence.
- Check the expense examples' stated total against the itemized amounts. An independent Qwen3-4B answer exposed a correct printed total coupled with a missing 100-yuan allowance.

## v0.2.0a4

- Add `tools: sandboxed` to let native clients read files, compute and save artifacts through a workspace-scoped MCP server. Existing tasks default to document mode.
- Record tool policies and tool activity, terminate process trees on timeout and stop a batch on a boundary violation. Optional Python scripts run inside a local, offline Docker worker.
- Supply a synthetic tool-using expense task and a reproducible Linux trial using a local model with the Claude Code and OpenCode clients. [Tool execution and limits](docs/workspace.md)

## v0.2.0a3

- Add Claude Code, OpenCode and Antigravity adapters for native trace import, snapshots, document tasks and independent judging.
- Read OpenCode v2 exports through the official session command and capture actual model IDs from CLI-reported evidence.
- Support explicit numeric loopback model endpoints for Claude Code and OpenCode, with local endpoint disclosure and temporary profiles.
- Audit blind transcripts through the selected harness importer. Include three synthetic session formats, offline interoperability tests and opt-in real CLI smoke trials.

## v0.2.0a1

- Require enough observations, a two-sided Fisher exact p-value ≤ 0.05, and an A/B rate difference exceeding A/A spread for a directional comparison.
- Split authoring into preparation and a fresh blind interview. Export the frozen materials on request and audit the transcript for candidate-only fingerprints.
- Require per-call permission for external Python checks. The synthetic replay pins the five published files.
- Preserve a confirmed deterministic hard failure when the judge fails or cannot decide. Record the judge fault separately.

## 0.1.0 — 2026-12-04

First experimental release. Import local Codex rollouts, manually select a decision interval and attest the material snapshot, conduct blind authoring, freeze traceable criteria, run an isolated document task, and compare per-criterion results. The synthetic travel example includes an original failure, an alternative correct treatment of a missing invoice and an adjacent change of city.

The release supports Codex L0/L1 UTF-8 document tasks, a recorded judge for CI and an authenticated Codex judge for live scoring. Unpinned provider revisions, calibration of human-judged criteria and the small-sample regression heuristic limit interpretation. The author's real-event interview and longer-term field evaluation are separate from the synthetic test suite. Harbor oracle execution depends on an available container environment. [Acceptance evidence](docs/release-v0.1.0.md)

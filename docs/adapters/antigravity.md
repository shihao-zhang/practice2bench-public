# Antigravity CLI

The adapter targets `agy` 1.5.23. Place the official native command on PATH and sign in using the CLI. Use the model names reported by `agy models`. [Headless interface](https://antigravity.google/docs/cli/headless/) · [Settings](https://antigravity.google/docs/cli/settings/)

## Import a native transcript

Version 1.5.23 stores the completed transcript under `~/.gemini/antigravity-cli/brain/<conversation>/.system_generated/logs/transcript_full.jsonl`. Select the precise transcript for the incident. The importer unwraps USER_REQUEST blocks, extracts PLANNER_RESPONSE text and tool calls, links generic results in order, and preserves unknown records. Absolute reads lacking a workspace root have unknown fidelity. This version's conversations command exposes list, clean and compact. The native log supplies the contents needed for a user-selected import.

~~~sh
p2b import examples/travel-expense/trace/antigravity/transcript_full.jsonl --harness antigravity --out runs/episode.json
p2b episode show runs/episode.json
p2b snapshot --harness antigravity --out runs/agy-config
~~~

## Snapshot and execution

The independent judge takes its runtime from the judge's own model selection and optional snapshot. Use `P2B_AGY_JUDGE_SETTINGS` for explicit session-only judge preferences. Subject settings supplied through `P2B_AGY_SETTINGS` are scoped to the subject. The CLI's explicit `--model` selects the model for the individual role. Antigravity is the service destination for both roles. The model vendor is determined from model identities, including the actual CLI-reported identity.

The snapshot home defaults to `~/.gemini`. The inventory covers AGENTS.md, GEMINI.md, `antigravity-cli/settings.json`, rules, skills, agents, workflows, hooks and MCP settings in config/. Repository roots include .agents and root instruction files. MCP settings are recorded by reference. Document mode includes the selected model, planner and executor preference, and captured rule and instruction text. Set `P2B_AGY_SETTINGS` to a private JSON object for a session-only model, orchestrator and trusted workspace list. Workspace paths stay in the local invocation. The CLI manages its credentials. A temporary profile needs access to the CLI's native login or its supported key environment.

The adapter starts a single `agy --settings … --input-format stream-json --output-format stream-json` subprocess and supplies one user message over stdin. No command-line length limit applies to the prompt. It requests structured output and a print timeout. The provider sees the prompt data selected by `--plan`. Calls through Antigravity may use models from different publishers. The actual model is read from this session's native transcript, token usage from the CLI result. Multiple reported model identities leave the actual identity unresolved. The same adapter supports `--judge antigravity:<model>`.

For document tasks a temporary customization root supplies a PreToolUse gate. Every ordinary tool request is denied. Only the internal finish operation returns the JSON response. Native permissions additionally deny file access, commands, URL access and MCP. The adapter checks that the per-invocation gate ran and that every ordinary tool request listed in the native transcript has a corresponding denial. A missing gate receipt invalidates the result. The CLI may display its full tool catalog in the initial event. [Permission rules](https://antigravity.google/docs/permissions?tab=cli) · [Hook decisions](https://antigravity.google/docs/hooks)

Set `P2B_LIVE_ANTIGRAVITY_MODEL` and run `uv run pytest -m live tests/test_multi_harness_live.py -k antigravity -s` to exercise the published task. A Windows subprocess trial with 40,068 bytes of synthetic input returned valid structured JSON, usage, and the model ID `gemini-4-carbon-high`. A configured model remains subject to service availability and quotas.

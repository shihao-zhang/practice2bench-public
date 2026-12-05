# Claude Code

The adapter targets Claude Code 2.1.337. Install the official native CLI and put `claude` on PATH. `p2b harness list` checks its version. Sign in with the CLI for hosted runs. [Installation](https://code.claude.com/docs/en/setup) · [CLI options](https://code.claude.com/docs/en/cli-reference)

## Import a session

Select a completed JSONL file under `~/.claude/projects/<project>/<session>.jsonl`. The importer reads user and assistant content blocks, tool calls, linked results and explicit file paths. It preserves unknown records, strips known local path prefixes and keeps work content in the private Episode. The following commands use a synthetic four-turn review.

~~~sh
p2b import examples/travel-expense/trace/claude-code/session.jsonl --harness claude-code --out runs/episode.json
p2b episode show runs/episode.json
p2b snapshot --harness claude-code --out runs/claude-config
~~~

## What the snapshot covers

The home root defaults to `CLAUDE_CONFIG_DIR` or `~/.claude`. The inventory includes CLAUDE.md, settings and the skills, agents, rules, hooks and commands directories. Project and repository ancestors include CLAUDE.md, CLAUDE.local.md, project .claude files and .mcp.json. Provider settings containing environment entries and MCP configuration are kept by reference. The selected model and captured instruction, rule and skill text participate in the document prompt. The CLI retains control of sign-in. Project-specific sign-in, organization policies, user profile databases and server-side model revisions have separate lifecycles.

## Document mode and verification

The adapter starts `claude --print` with an empty built-in tool list, an explicit empty MCP map, strict MCP selection, disabled slash commands, disabled session persistence, and disabled hooks. Hosted calls use safe mode, the ordinary Claude Code login and a JSON schema. A prompt is sent on stdin. The response supplies structured output, usage and model IDs under modelUsage. If the response lists several models, the single actual identity is unknown. On Windows a local npm installation resolves to its native executable. The same adapter also handles `--judge claude-code:<model>`. A judge receives the grading evidence and a verdict schema, independently of the subject profile.

To exercise a local Messages API, create settings.json in a dedicated snapshot home. Select an explicit model alias matching the server. The endpoint is shown in `--plan`. The client uses bare mode, a temporary home, a local placeholder, and a JSON response instruction. Only numeric loopback URLs are supported for this override. [Messages API gateway configuration](https://code.claude.com/docs/en/llm-gateway)

~~~json
{"model":"Qwen3-0.6B","env":{"ANTHROPIC_BASE_URL":"http://127.0.0.1:8080"}}
~~~

For the opt-in smoke test, set `P2B_LIVE_CLAUDE_CODE_MODEL` and optionally `P2B_LIVE_CLAUDE_CODE_ENDPOINT`, then run `uv run pytest -m live tests/test_multi_harness_live.py -k claude -s`. The test performs a snapshot/restore rehearsal and compares the published task's plan with the captured run. The Windows acceptance trial used the native CLI and synthetic responses from a loopback Messages service. Hosted Anthropic credentials were unavailable.

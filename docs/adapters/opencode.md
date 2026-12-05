# OpenCode

The adapter runs OpenCode v2.4.5 in standalone mode. Install the official `@opencode/cli` and put `opencode` on PATH. Connect a provider with `opencode auth login` for hosted runs. [Commands](https://opencode.ai/docs/cli/commands/) · [Provider configuration](https://opencode.ai/docs/providers/)

## Export and import

Choose a session and use the official v2 export command. The v1 command is `opencode export <session-id>`. The importer reads only the supplied JSON export. V2 uses top-level session information with a location and typed messages. V1 uses `messages[].info` and `messages[].parts`. Text, tool calls and results become Episode events. Unknown types remain inspectable raw records. Keep session exports private.

~~~sh
opencode session export <session-id> > session.local.json
p2b import session.local.json --harness opencode --out runs/episode.json
p2b episode show runs/episode.json
p2b snapshot --harness opencode --out runs/opencode-config
~~~

There is a synthetic v2 file at `examples/travel-expense/trace/opencode/session.json`.

## Snapshot and execution

The config root defaults to `$XDG_CONFIG_HOME/opencode` or `~/.config/opencode`. Snapshots collect opencode.json/jsonc and instruction files, global and project agents, skills, commands, plugins and tools. Project roots include .opencode and .agents/skills. Document mode projects the selected model and captured instruction and skill text. Provider connection data stays with the CLI. A declared provider prefix determines the service in `--plan`. The provider and publisher of a model can differ.

Each run uses `opencode run --standalone --agent p2b --format json --archived` in a fresh directory with an explicit deny rule for every tool. The prompt is supplied on stdin, the expected response schema in the agent's system instruction. The adapter checks the event stream for unexpected tool calls and exports only the newly created session through the official command to read the actual model and usage. Hosted trials use the CLI's normal provider data store, which can retain the archived session. Use `--judge opencode:<provider>/<model>` for an independent verdict. [Permissions](https://opencode.ai/docs/permissions/) · [Agent instructions](https://opencode.ai/docs/agents/)

To use a local Chat Completions service, create opencode.json in a dedicated snapshot home. Only the `local` provider's numeric loopback endpoint is projected, along with the selected model ID. These runs use temporary data storage. `--plan` shows the exact endpoint.

~~~json
{"model":"local/Qwen3-0.6B","providers":{"local":{"package":"@opencode/ai/providers/openai-compatible","settings":{"baseURL":"http://127.0.0.1:8080/v1"},"models":{"Qwen3-0.6B":{"name":"Qwen3-0.6B"}}}}}
~~~

For the opt-in smoke test, set `P2B_LIVE_OPENCODE_MODEL` and optionally `P2B_LIVE_OPENCODE_ENDPOINT`, then run `uv run pytest -m live tests/test_multi_harness_live.py -k opencode -s`. The test checks restoration, the plan, the canary and the recorded model. During the Windows rehearsal three free hosted models reported a quota limit. A separate native CLI trial used a loopback Chat Completions service with synthetic responses.

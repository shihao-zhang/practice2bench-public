"""The native workspace clients should expose only their dedicated MCP server."""

import json

import pytest

from practice2bench.harness import claude_code, opencode
from practice2bench.harness.antigravity.gate import decision
from practice2bench.harness.base import CapabilityUnavailable, SandboxCapability

MCP = {"command": "local-server", "args": ["--fixture"]}


def test_claude_workspace_starts_only_dedicated_mcp(tmp_path, monkeypatch):
    monkeypatch.setattr(claude_code.adapter, "executable", lambda: "official-cli")

    def inspect(args, **kwargs):
        assert args[args.index("--tools") + 1] == ""
        assert "--strict-mcp-config" in args
        assert args[args.index("--allowedTools") + 1] == "mcp__p2b__*"
        assert json.loads(args[args.index("--mcp-config") + 1]) == {
            "mcpServers": {"p2b": MCP}
        }
        return b'{"subtype":"success","result":"ok","modelUsage":{"test":{}}}'

    monkeypatch.setattr(claude_code, "checked", inspect)
    r = claude_code.adapter.run_workspace(b"run", {}, tmp_path, 5, runtime={}, mcp=MCP)
    assert r.actual_model == "test"


def test_opencode_v2_permissions_are_scoped_to_workspace_server():
    cfg = opencode._parameters({}, MCP)
    permissions = cfg["agents"]["p2b"]["permissions"]
    assert permissions == [
        {"action": "*", "resource": "*", "effect": "deny"},
        {"action": "p2b_*", "resource": "*", "effect": "allow"},
    ]
    assert cfg["mcp"]["servers"] == {
        "p2b": {"type": "local", "command": ["local-server", "--fixture"]}
    }


def test_opencode_rejects_workspace_without_linux_boundary(tmp_path, monkeypatch):
    monkeypatch.setattr(
        opencode.adapter, "sandbox_capability", lambda: SandboxCapability()
    )
    with pytest.raises(CapabilityUnavailable):
        opencode.adapter.run_workspace(b"run", {}, tmp_path, 5, runtime={}, mcp=MCP)


@pytest.mark.parametrize(
    ("server", "tool", "expected"),
    [
        ("p2b", "read_file", "auto_approve"),
        ("p2b", "write_file", "auto_approve"),
        ("p2b", "run_sql", "auto_approve"),
        ("other", "read_file", "deny"),
        ("p2b", "run_command", "deny"),
    ],
)
def test_antigravity_native_dispatch_is_scoped(server, tool, expected):
    call = {"name": "call_mcp_tool", "args": {"ServerName": server, "ToolName": tool}}
    req = {"hookEventName": "PreToolUse", "toolCall": call}
    assert decision(req, workspace=True)["decision"] == expected
    assert decision(req)["decision"] == "deny"
    assert decision({"toolCall": {"name": tool}}, workspace=True)["decision"] == "deny"

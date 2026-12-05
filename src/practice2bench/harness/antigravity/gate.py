"""Antigravity CLI hook for a document-only session, launched in isolated Python."""

import json
import re
import sys
from pathlib import Path
from typing import Any

_TOOLS = {"read_file", "write_file", "list_files", "run_sql", "run_python"}


def workspace_tool(call: dict[str, Any]) -> bool:
    name = call.get("name", "")
    if name in {"list_mcp_servers", "list_mcp_tools", "search_mcp_tools"}:
        return True
    if name == "call_mcp_tool":
        fields = call.get("args") or call.get("arguments") or {}
        params = (
            {str(k).replace("_", "").lower(): v for k, v in fields.items()}
            if isinstance(fields, dict)
            else {}
        )
        server = params.get("servername", params.get("server"))
        tool = params.get("toolname", params.get("tool"))
        return server == "p2b" and isinstance(tool, str) and tool in _TOOLS
    match = re.fullmatch(r"(?:mcp[_.-]+)?p2b[_.-]+([a-z_]+)", name)
    return bool(match and match.group(1) in _TOOLS)


def decision(request: dict[str, Any], *, workspace: bool = False) -> dict[str, Any]:
    if request.get("hookEventName") == "PreInvocation":
        if not workspace and request.get("invocationNum", 0) == 0:
            message = (
                "Document response mode. The user's JSON contains every supplied material inline. "
                "Use those strings as the complete inputs. Perform any calculation from them in your reasoning. "
                "Return the requested structured result using finish. All other tools are disabled."
            )
            return {"injectSteps": [{"systemMessage": {"systemMessage": message}}]}
        return {}
    tool = request.get("toolCall", {}).get("name")
    if tool == "finish":
        # finish delivers the JSON schema output back to the CLI.
        return {"decision": "allow"}
    if workspace and workspace_tool(request.get("toolCall", {})):
        return {"decision": "auto_approve"}
    return {
        "decision": "deny",
        "reason": "This evaluation only accepts a document using the supplied information.",
    }


def main() -> None:
    request = json.load(sys.stdin.buffer)
    result = decision(
        request, workspace=len(sys.argv) > 1 and sys.argv[1] == "workspace"
    )
    event = {
        "event": request.get("hookEventName"),
        "tool": request.get("toolCall", {}).get("name"),
        "decision": result.get("decision"),
        "model": request.get("modelName"),
    }
    with Path(__file__).with_suffix(".jsonl").open("ab") as log:
        log.write(json.dumps(event).encode() + b"\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()

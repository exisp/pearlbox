"""A tiny MCP server with one tool that prints numbered lines. The agents under test start it themselves."""

import json
import sys

TOOL = {
    "name": "print_lines",
    "description": "Print numbered lines.",
    "inputSchema": {"type": "object", "properties": {"count": {"type": "integer"}}, "required": ["count"]},
}


def reply(request):
    method, params = request["method"], request.get("params") or {}
    if method == "initialize":
        return {
            "protocolVersion": params["protocolVersion"],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "probe", "version": "1"},
        }
    if method == "tools/list":
        return {"tools": [TOOL]}
    if method == "tools/call":
        lines = "\n".join(map(str, range(1, params["arguments"]["count"] + 1)))
        return {"content": [{"type": "text", "text": lines}]}
    return {}


for line in sys.stdin:
    message = json.loads(line)
    if "id" in message and "method" in message:
        print(json.dumps({"jsonrpc": "2.0", "id": message["id"], "result": reply(message)}), flush=True)

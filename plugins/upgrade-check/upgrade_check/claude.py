"""Claude Code: plant markers in every place it reads instructions from, then see which ones it sends."""

import json
from pathlib import Path

from .probe import (
    LINES,
    MCP_SERVER,
    MCP_TOOL,
    PROMPT,
    Facts,
    ProbeFailed,
    arrived,
    launch,
    mark,
    only_appends,
    returned,
    size,
    write,
)
from .server import stand_in

PACKAGE = "@anthropic-ai/claude-code"
COMMAND = "claude"
# Where a company puts its own settings. They apply to every Claude Code on the computer, also to the ones tested here.
MANAGED = (
    "/etc/claude-code",
    "/Library/Application Support/ClaudeCode",
    "/Library/Managed Preferences/com.anthropic.claudecode.plist",  # sent by a device management such as Jamf
    "/Library/Managed Preferences/*/com.anthropic.claudecode.plist",
)
MARKERS = (
    "user-memory",
    "project-memory",
    "imported-file",
    "nested-memory",
    "nested-memory-shell",
    "project-rule",
    "user-rule",
    "skill",
    "agent",
    "session-hook",
    "tool-hook",
    "appended-prompt",
)


def steps(project: Path):
    """The tool calls the stand-in asks for, in order."""
    script = {
        "read": ("Read", {"file_path": str(project / "read" / "notes.txt")}),
        "cat": ("Bash", {"command": "cat shell/notes.txt", "description": "Print notes"}),
    }
    for amount, count in LINES.items():
        script[f"shell-{amount}"] = ("Bash", {"command": f"seq 1 {count}", "description": "Print lines"})
        script[f"mcp-{amount}"] = (MCP_TOOL, {"count": count})
    return script


def build(root: Path):
    """The throwaway project and home folder."""
    home, project = root / "home", root / "project"
    config = home / ".claude"
    write(config / "CLAUDE.md", mark("user-memory"))
    write(project / "CLAUDE.md", mark("project-memory") + "\n@docs/more.md\n")
    write(project / "docs" / "more.md", mark("imported-file"))
    for folder, name in (("read", "nested-memory"), ("shell", "nested-memory-shell")):
        write(project / folder / "notes.txt", "Nothing here.\n")
        write(project / folder / "CLAUDE.md", mark(name))
    for folder, name in ((project / ".claude", "project-rule"), (config, "user-rule")):
        write(folder / "rules" / "notes.md", f'---\npaths:\n  - "read/**"\n---\n{mark(name)}\n')
    write(
        project / ".claude" / "skills" / "probe" / "SKILL.md",
        f"---\nname: probe\ndescription: {mark('skill')}\n---\nNothing.\n",
    )
    write(
        project / ".claude" / "agents" / "probe.md",
        f"---\nname: probe\ndescription: {mark('agent')}\n---\nNothing.\n",
    )
    hooks = {}
    for event, name in (("SessionStart", "session-hook"), ("PostToolUse", "tool-hook")):
        output = {"hookSpecificOutput": {"hookEventName": event, "additionalContext": mark(name)}}
        file = write(config / f"{event}.json", json.dumps(output))
        hooks[event] = [{"hooks": [{"type": "command", "command": f"cat '{file}'"}]}]
    allow = ["Read", "Bash", "mcp__probe"]
    write(config / "settings.json", json.dumps({"hooks": hooks, "permissions": {"allow": allow}}))
    write(root / "mcp.json", json.dumps({"mcpServers": {"probe": MCP_SERVER}}))
    return home, project


def probe(program: Path, root: Path, model=None) -> Facts:
    home, project = build(root)
    script = steps(project)
    command = [program, "-p", PROMPT, "--mcp-config", root / "mcp.json"]
    command += ["--append-system-prompt", mark("appended-prompt")]
    if model:
        command += ["--model", model]
    with stand_in(lambda body: answer(body, script)) as (url, bodies):
        launch(
            command,
            project,
            home,
            url,
            ANTHROPIC_BASE_URL=url,
            ANTHROPIC_API_KEY="none",
            DISABLE_AUTOUPDATER="1",
            CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
            MCP_CONNECTION_NONBLOCKING="false",  # wait for the MCP server, even if Python starts slowly,
            MCP_CONNECT_TIMEOUT_MS="30000",  # and for more than 5 seconds
            ENABLE_TOOL_SEARCH="true",  # before 2.1.304 it was off at any address but the vendor's
        )
    return read(bodies)


def read(bodies) -> Facts:
    turns = [body for body in bodies if body.get("tools")]
    if not turns:
        raise ProbeFailed("it never asked the model anything")
    first, last = turns[0], turns[-1]
    results = tool_results(last)
    facts = Facts(
        model=first["model"],
        start=size([first["tools"], first.get("system"), first["messages"]]),
        tools={tool["name"] for tool in first["tools"]},
        arrived=arrived(MARKERS, turns, results),
        returned=returned(results),
    )
    cached = all('"cache_control": {' in json.dumps(turn) for turn in turns)
    facts.arrived["cache"] = cached and only_appends([history(turn) for turn in turns])
    return facts


def history(body) -> list:
    """The request as one list in cache order, without the parts that move or change on purpose."""
    system = [part for part in body.get("system") or [] if "billing-header" not in part["text"]]
    parts = [body["tools"], *system]
    for message in body["messages"]:
        content = message["content"]
        parts += content if isinstance(content, list) else [{"type": "text", "text": content}]
    return [
        {key: value for key, value in part.items() if key != "cache_control"} if isinstance(part, dict) else part
        for part in parts
    ]


def tool_results(body) -> dict:
    found = {}
    for message in body["messages"]:
        for part in message["content"] if isinstance(message["content"], list) else []:
            if part["type"] == "tool_result":
                content = part["content"]
                if isinstance(content, list):
                    content = "".join(item.get("text", "") for item in content)
                found[part["tool_use_id"].replace("toolu_", "")] = content
    return found


def answer(body, script):
    """The next scripted call, or a closing word when all are done."""
    if "messages" not in body:
        return None
    done = tool_results(body)
    todo = [name for name in script if name not in done] if body.get("tools") else []
    if todo:
        tool, arguments = script[todo[0]]
        block = {"type": "tool_use", "id": f"toolu_{todo[0]}", "name": tool, "input": {}}
        delta = {"type": "input_json_delta", "partial_json": json.dumps(arguments)}
    else:
        block, delta = {"type": "text", "text": ""}, {"type": "text_delta", "text": "Done."}
    message = {
        "id": f"msg_{len(done)}",
        "type": "message",
        "role": "assistant",
        "model": body["model"],
        "content": [],
        "stop_reason": None,
        "stop_sequence": None,
        "usage": {"input_tokens": 1, "output_tokens": 1},
    }
    stop = {"stop_reason": "tool_use" if todo else "end_turn", "stop_sequence": None}
    return [
        {"type": "message_start", "message": message},
        {"type": "content_block_start", "index": 0, "content_block": block},
        {"type": "content_block_delta", "index": 0, "delta": delta},
        {"type": "content_block_stop", "index": 0},
        {"type": "message_delta", "delta": stop, "usage": {"output_tokens": 1}},
        {"type": "message_stop"},
    ]

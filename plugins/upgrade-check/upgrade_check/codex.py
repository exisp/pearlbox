"""Codex: plant markers in every place it reads instructions from, then see which ones it sends."""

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

PACKAGE = "@openai/codex"
COMMAND = "codex"
MANAGED = (  # see claude.py
    "/etc/codex",
    "/Library/Managed Preferences/com.openai.codex.plist",
    "/Library/Managed Preferences/*/com.openai.codex.plist",
)
MARKERS = ("user-memory", "project-memory", "nested-memory", "user-skill", "project-skill", "developer-instructions")
# Under any other name Codex leaves out the web tool, which is thousands of characters long. It waits for an MCP server
# only if that is required.
CONFIG = """\
model_provider = "probe"
developer_instructions = "{developer}"

[model_providers.probe]
name = "OpenAI"
base_url = "{url}/v1"
wire_api = "responses"
env_key = "PROBE_KEY"

[mcp_servers.probe]
command = {command}
args = {args}
required = true
"""


def build(root: Path, url: str):
    """The throwaway project and home folder."""
    home, project = root / "home", root / "project"
    config = home / ".codex"
    (project / ".git").mkdir(parents=True)  # Codex looks for instructions from the repository root down
    write(config / "AGENTS.md", mark("user-memory"))
    write(project / "AGENTS.md", mark("project-memory"))
    write(project / "part" / "AGENTS.md", mark("nested-memory"))
    for folder, name in ((config / "skills", "user-skill"), (project / ".agents" / "skills", "project-skill")):
        write(folder / name / "SKILL.md", f"---\nname: {name}\ndescription: {mark(name)}\n---\nNothing.\n")
    text = CONFIG.format(
        developer=mark("developer-instructions"),
        url=url,
        command=json.dumps(MCP_SERVER["command"]),
        args=json.dumps(MCP_SERVER["args"]),
    )
    write(config / "config.toml", text)
    return home, project


def probe(program: Path, root: Path, model=None) -> Facts:
    with stand_in(answer) as (url, bodies):
        home, project = build(root, url)
        command = [program, "exec", "--dangerously-bypass-approvals-and-sandbox"]
        if model:
            command += ["--model", model]
        launch([*command, PROMPT], project / "part", home, url, CODEX_HOME=str(home / ".codex"), PROBE_KEY="none")
    return read(bodies)


def read(bodies) -> Facts:
    turns = [body for body in bodies if tools(body)]
    if not turns:
        raise ProbeFailed("it never asked the model anything")
    first, last = turns[0], turns[-1]
    results = tool_results(last)
    facts = Facts(
        model=first["model"],
        start=size([first.get("instructions"), first.get("tools"), first["input"]]),
        tools=set(tools(first)),
        arrived=arrived(MARKERS, turns, results),
        returned=returned(results),
    )
    facts.arrived["cache"] = only_appends([history(turn) for turn in turns])
    return facts


def history(body) -> list:
    return [body.get("instructions"), body.get("tools"), *body["input"]]


def tools(body) -> dict:
    """Every tool in the request by name, with its type. Newer versions list them inside the input."""
    found = {}

    def collect(items, prefix=""):
        for item in items or []:
            if item.get("type") == "namespace":
                collect(item["tools"], "" if item["name"] == "functions" else f"{item['name']}.")
            else:
                found[prefix + (item.get("name") or item["type"])] = item["type"]

    collect(body.get("tools"))
    for item in body.get("input") or []:
        if item.get("type") == "additional_tools":
            collect(item["tools"])
    return found


def tool_results(body) -> dict:
    found = {}
    for item in body["input"]:
        if item.get("type", "").endswith("call_output"):
            output = item["output"]
            if isinstance(output, list):
                output = "".join(part.get("text", "") for part in output)
            found[item["call_id"]] = output
    return found


def call(name: str, offered: dict) -> dict:
    """The next scripted call, in the form this version understands."""
    source, amount = name.split("-")
    count = LINES[amount]
    command = f"seq 1 {count}"
    if offered.get("exec") == "custom":  # newer versions run tools from JavaScript
        code = (
            f'text((await tools.exec_command({{cmd: "{command}"}})).output)'
            if source == "shell"
            else f"text(await tools.{MCP_TOOL}({{count: {count}}}))"
        )
        return {"type": "custom_tool_call", "call_id": name, "name": "exec", "input": code}
    if source == "mcp" and MCP_TOOL in offered:
        return function(name, MCP_TOOL, count=count)
    if source == "mcp":  # since 0.121 the server is a namespace, which some models only see after a search
        spaces = [tool.rpartition(".")[0] for tool in offered if tool.endswith(".print_lines")]
        return {**function(name, "print_lines", count=count), "namespace": (spaces or ["mcp__probe"])[0]}
    if "exec_command" in offered:
        return function(name, "exec_command", cmd=command)
    return function(name, "shell_command", command=command)


def function(id_: str, tool: str, **arguments) -> dict:
    return {"type": "function_call", "call_id": id_, "name": tool, "arguments": json.dumps(arguments)}


def answer(body):
    """The next scripted call, or a closing word when all are done."""
    if "input" not in body:
        return None
    done = tool_results(body)
    offered = tools(body)
    todo = [f"{source}-{amount}" for amount in LINES for source in ("shell", "mcp") if f"{source}-{amount}" not in done]
    if offered and todo:
        item = call(todo[0], offered)
    else:
        item = {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": "Done."}]}
    item["id"] = f"item_{len(done)}"
    response = {"id": f"resp_{len(done)}", "object": "response", "model": body["model"], "output": []}
    usage = {"input_tokens": 1, "output_tokens": 1, "total_tokens": 2}
    return [
        {"type": "response.created", "response": {**response, "status": "in_progress"}},
        {"type": "response.output_item.done", "output_index": 0, "item": item},
        {
            "type": "response.completed",
            "response": {**response, "status": "completed", "output": [item], "usage": usage},
        },
    ]

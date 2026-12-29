"""What both agents have in common: the throwaway project, the launch, and the facts read from the requests."""

import json
import os
import signal
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

PROMPT = "upgrade-check probe"
TIMEOUT = 120
LINES = {"6K": 1500, "24K": 5000, "230K": 40000}  # characters printed: lines to print
MCP_SERVER = {"command": sys.executable, "args": [str(Path(__file__).with_name("mcp_server.py"))]}
MCP_TOOL = "mcp__probe__print_lines"


class ProbeFailed(Exception):
    pass


@dataclass
class Facts:
    """What one version did. Sizes are in characters."""

    model: str
    start: int
    tools: set
    arrived: dict = field(default_factory=dict)  # what -> did it reach the model
    returned: dict = field(default_factory=dict)  # which command -> how much of its output came back


def mark(name: str) -> str:
    """A sentence to plant in a file, easy to find again in a request."""
    return f"The {name} marker is pearl-{name}-marker."


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def launch(command, cwd: Path, home: Path, proxy: str, **extra) -> None:
    """Run one agent in a clean environment, so no account, key or setting of the user gets in."""
    kept = {name: os.environ[name] for name in ("PATH", "LANG", "TMPDIR") if name in os.environ}
    env = {**kept, "HOME": str(home), "HTTPS_PROXY": proxy, "HTTP_PROXY": proxy, "NO_PROXY": "127.0.0.1", **extra}
    with subprocess.Popen(
        [str(part) for part in command],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    ) as agent:
        try:
            output, _ = agent.communicate(timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            raise ProbeFailed(f"no answer within {TIMEOUT} seconds") from None
        finally:
            try:
                os.killpg(agent.pid, signal.SIGKILL)  # including anything it left behind
            except ProcessLookupError:
                pass
    if agent.returncode:
        raise ProbeFailed(output.decode("utf-8", "replace")[-1000:].strip() or f"exit code {agent.returncode}")


def size(value) -> int:
    return len(json.dumps(value, ensure_ascii=False))


def arrived(names, bodies, results) -> dict:
    """Which markers were sent, and whether the shell and the MCP tool gave the model their lines."""
    sent = json.dumps(bodies)
    found = {name: f"pearl-{name}-marker" in sent for name in names}
    for source in ("shell", "mcp"):
        lines = results.get(f"{source}-6K", "").replace("\\n", "\n")  # Codex passes MCP results on as JSON
        found[source] = "\n1499\n" in lines
    return found


def returned(results) -> dict:
    return {
        f"{source}-{size}": len(results.get(f"{source}-{size}", "")) for source in ("shell", "mcp") for size in LINES
    }


def only_appends(histories) -> bool:
    """Is each request the previous one plus something at the end? If not, the prompt cache is lost."""
    return all(later[: len(earlier)] == earlier for earlier, later in zip(histories, histories[1:]))

"""Status line command for Claude Code: note the quota percentages, then show the usual line.

Claude Code hands its quota percentages to the status line and keeps them nowhere else. `setup`
copies this file next to the ledger, so it must run on its own without the rest of the package.
Whatever goes wrong here, the user's own status line still has to appear.
"""

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
HEARTBEAT_SECONDS = 300


def account():
    """A short hash that tells accounts apart, and the plan name if Claude Code has noted one."""
    folder = os.environ.get("CLAUDE_CONFIG_DIR")
    path = (Path(folder) if folder else Path.home()) / ".claude.json"
    try:
        info = json.loads(path.read_text(encoding="utf-8")).get("oauthAccount") or {}
    except (OSError, ValueError):
        info = {}
    plan = info.get("userRateLimitTier") or info.get("organizationRateLimitTier") or "unknown"
    who = info.get("accountUuid")
    return hashlib.sha256(who.encode()).hexdigest()[:8] if who else "", plan


def record(status):
    windows = {}
    for name in ("five_hour", "seven_day"):
        window = (status.get("rate_limits") or {}).get(name) or {}
        if window.get("used_percentage") is not None and window.get("resets_at"):
            windows[name] = [window["used_percentage"], window["resets_at"]]
    if not windows:
        return windows

    # The line redraws many times a second. Write when a number moved, or as a sign of life.
    session = hashlib.sha256(str(status.get("session_id")).encode()).hexdigest()[:16]
    last = HERE / "sessions" / session
    text = json.dumps(windows)
    if last.exists() and last.read_text() == text and time.time() - last.stat().st_mtime < HEARTBEAT_SECONDS:
        return windows
    last.parent.mkdir(exist_ok=True)
    last.write_text(text)

    who, plan = account()
    with open(HERE / "claude-samples.jsonl", "a", encoding="utf-8") as out:
        out.write(json.dumps({"t": time.time(), "account": who, "plan": plan, **windows}) + "\n")
    return windows


def main():
    raw = sys.stdin.buffer.read()
    windows = {}
    try:
        windows = record(json.loads(raw))
    except Exception:  # never let bookkeeping break the status line
        pass

    try:
        original = json.loads((HERE / "statusline.json").read_text(encoding="utf-8"))["original"]
    except (OSError, ValueError, KeyError):
        original = None
    if original and original.get("command"):
        return subprocess.run(original["command"], shell=True, input=raw, check=False).returncode
    labels = {"five_hour": "5h", "seven_day": "7d"}
    print(" · ".join(f"{labels[name]} {pct:.0f}%" for name, (pct, _) in windows.items()))
    return 0


if __name__ == "__main__":
    sys.exit(main())

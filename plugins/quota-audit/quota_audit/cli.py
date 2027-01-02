"""Command line: check, report, setup, and the two quiet commands the hook uses."""

import argparse
import json
import os
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import __version__, claude, codex, render, statusline
from .blocks import histories
from .ledger import Ledger, home
from .pricing import cost
from .verdict import BASELINE_DAYS, DAY, RECENT_DAYS, SHRUNK, findings, mixed

LOOK_BACK_DAYS = 90
REFRESH_HOURS = 6


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="quota-audit", description="Does 1% of your Claude Code or Codex quota still buy what it used to?"
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check", help="show the result")
    report = commands.add_parser("report", help="write the evidence as Markdown")
    report.add_argument("-o", "--output", type=Path, help="write to a file instead of the screen")
    for command in (check, report):
        command.add_argument(
            "--split",
            type=parse_day,
            metavar="YYYY-MM-DD",
            help="day to compare before and after (default: a week ago)",
        )
    setup = commands.add_parser("setup", help="start recording Claude Code percentages through its status line")
    setup.add_argument("--undo", action="store_true", help="put the previous status line back")
    check.set_defaults(run=run_check)
    report.set_defaults(run=run_report)
    setup.set_defaults(run=run_setup)
    commands.add_parser("hook").set_defaults(run=run_hook)
    commands.add_parser("refresh").set_defaults(run=run_refresh)
    options = parser.parse_args(argv)
    try:
        return options.run(options)
    except (OSError, sqlite3.Error, statusline.CannotChange) as problem:
        if options.command in ("hook", "refresh"):  # never in the way of a session
            return 0
        print(f"quota-audit: {problem}\n{render.say('access', home=home())}", file=sys.stderr)
        return 2


def parse_day(text: str) -> float:
    try:
        return datetime.strptime(text, "%Y-%m-%d").timestamp()
    except ValueError:
        raise argparse.ArgumentTypeError("use a date like 2026-12-01") from None


def audit(split: float):
    """Read new logs, then compare the two sides of `split`. The third part of the answer is what had to be left out:
    (name of a text, its values)."""
    ledger = Ledger()
    start = split - BASELINE_DAYS * DAY
    since = min(time.time() - LOOK_BACK_DAYS * DAY, start)
    locked = claude.scan(ledger, since) + codex.scan(ledger, since)
    usage = {tool: ledger.usage(tool, since) for tool in render.TOOLS}
    history = histories(ledger.samples(since), usage)
    ledger.db.close()
    found = findings(history, split)
    left_out = [
        (render.MIXED, {"meter": render.meter_name(meter), "count": count, "total": total})
        for meter, count, total in mixed(history, found, split)
    ]
    unpriced = sorted({u.model for tool in usage for u in usage[tool] if u.t >= start and cost(u) is None})
    if unpriced:
        left_out.append((render.UNPRICED, {"models": ", ".join(unpriced)}))
    if locked:
        left_out.append((render.LOCKED, {"count": len(locked), "path": locked[0]}))
    return found, history, left_out


def a_week_ago() -> float:
    return time.time() - RECENT_DAYS * DAY


def run_check(options) -> int:
    split = options.split or a_week_ago()
    found, _, left_out = audit(split)
    advice = statusline.advice() if claude.config_dir().exists() else None
    print(render.summary(found, split, left_out, render.say(advice, home=home()) if advice else ""))
    return 0


def run_report(options) -> int:
    split = options.split or a_week_ago()
    text = render.report(*audit(split), split)
    if options.output:
        options.output.write_text(text, encoding="utf-8")
        print(options.output)
    else:
        print(text, end="")
    return 0


def run_setup(options) -> int:
    if options.undo:
        print("Status line restored." if statusline.uninstall() else "The recorder was not installed.")
        return 0
    changed = statusline.install()
    if statusline.advice() == "line_off":
        print(render.say("line_off"))
    elif changed:
        print(f"Recording. Settings changed: {statusline.settings_path()}\nTo undo: run setup again with --undo")
    else:
        print("Already recording.")
    return 0


def run_hook(_) -> int:
    """At session start: show a waiting alert at once, and do the slow reading in the background."""
    waiting = home() / "alert.json"
    if waiting.exists() and attended():
        text = load(waiting).get("text")
        waiting.unlink()
        if text:
            print(json.dumps({"systemMessage": text}))
    stamp = home() / "refreshed"
    if not stamp.exists() or time.time() - stamp.stat().st_mtime > REFRESH_HOURS * 3600:
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.touch()
        subprocess.Popen(
            [sys.executable, sys.argv[0], "refresh"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    return 0


def attended() -> bool:
    """False in `claude -p` and `codex exec`, where nobody would see an alert."""
    if os.environ.get("CLAUDE_CODE_SESSION_ATTENDED") == "0":
        return False
    try:
        with open(json.load(sys.stdin)["transcript_path"], encoding="utf-8") as log:
            return json.loads(log.readline())["payload"]["source"] != "exec"
    except (OSError, ValueError, KeyError, TypeError):  # Claude Code, or nothing to go by
        return True


def load(path: Path) -> dict:
    """A small JSON file of ours, or {} when it is missing or was cut short."""
    try:
        found = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return found if isinstance(found, dict) else {}


def run_refresh(_) -> int:
    """Update the ledger and leave an alert for the next session, at most once a week per meter."""
    statusline.refresh()
    found, _, left_out = audit(a_week_ago())
    if render.LOCKED in dict(left_out):  # work that is missing looks like a smaller quota
        return 0
    told_path = home() / "told.json"
    told = load(told_path)
    fresh = [
        f
        for f in found
        if f.outcome == SHRUNK and time.time() - told.get(f"{f.meter} {f.setup}", 0) > RECENT_DAYS * DAY
    ]
    if fresh:
        text = "\n".join(render.alert(finding) for finding in fresh)
        (home() / "alert.json").write_text(json.dumps({"text": text}, ensure_ascii=False), encoding="utf-8")
        told.update({f"{f.meter} {f.setup}": time.time() for f in fresh})
        told_path.write_text(json.dumps(told), encoding="utf-8")
    return 0

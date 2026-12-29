"""Command line: check, report, setup, and the two quiet commands the hook uses."""

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from . import __version__, claude, codex, render, statusline
from .blocks import histories
from .ledger import Ledger, home
from .pricing import cost
from .verdict import DAY, RECENT_DAYS, SHRUNK, findings

KEEP_DAYS = 90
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
    return options.run(options)


def parse_day(text: str) -> float:
    try:
        return datetime.strptime(text, "%Y-%m-%d").timestamp()
    except ValueError:
        raise argparse.ArgumentTypeError("use a date like 2026-12-01") from None


def audit(split: float):
    """Read new logs, then compare the two sides of `split`."""
    ledger = Ledger()
    since = time.time() - KEEP_DAYS * DAY
    claude.scan(ledger, since)
    codex.scan(ledger, since)
    usage = {tool: ledger.usage(tool, since) for tool in render.TOOLS}
    history = histories(ledger.samples(since), usage)
    unpriced = sorted({u.model for tool in usage for u in usage[tool] if u.t >= split and cost(u) is None})
    return findings(history, split), history, unpriced


def a_week_ago() -> float:
    return time.time() - RECENT_DAYS * DAY


def run_check(options) -> int:
    split = options.split or a_week_ago()
    found, _, unpriced = audit(split)
    recording = statusline.installed() or not claude.config_dir().exists()
    print(render.summary(found, split, unpriced, recording))
    return 0


def run_report(options) -> int:
    split = options.split or a_week_ago()
    found, history, _ = audit(split)
    text = render.report(found, history, split)
    if options.output:
        options.output.write_text(text, encoding="utf-8")
        print(options.output)
    else:
        print(text, end="")
    return 0


def run_setup(options) -> int:
    if options.undo:
        print("Status line restored." if statusline.uninstall() else "The recorder was not installed.")
    elif statusline.install():
        print(f"Recording. Settings changed: {statusline.settings_path()}\nTo undo: run setup again with --undo")
    else:
        print("Already recording.")
    return 0


def run_hook(_) -> int:
    """At session start: show a waiting alert at once, and do the slow reading in the background."""
    waiting = home() / "alert.json"
    if waiting.exists():
        print(json.dumps({"systemMessage": json.loads(waiting.read_text(encoding="utf-8"))["text"]}))
        waiting.unlink()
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


def run_refresh(_) -> int:
    """Update the ledger and leave an alert for the next session, at most once a week per meter."""
    statusline.refresh()
    found, _, _ = audit(a_week_ago())
    told_path = home() / "told.json"
    told = json.loads(told_path.read_text(encoding="utf-8")) if told_path.exists() else {}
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

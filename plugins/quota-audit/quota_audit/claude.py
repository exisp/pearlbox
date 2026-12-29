"""Claude Code: usage comes from its transcripts, percentages from our status line recorder."""

import json
import os
from datetime import datetime
from pathlib import Path

from .ledger import Ledger, Sample, Usage, home

WINDOWS = {"five_hour": 300, "seven_day": 10080}


def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def scan(ledger: Ledger, newer_than: float) -> None:
    for path in sorted((config_dir() / "projects").rglob("*.jsonl")):
        if path.stat().st_mtime >= newer_than and ledger.changed(path):
            ledger.add(path, [], read_usage(path))
    recorded = home() / "claude-samples.jsonl"
    if recorded.exists() and ledger.changed(recorded):
        ledger.add(recorded, read_samples(recorded), [])


def read_usage(path: Path):
    with open(path, encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if '"usage"' not in line or '"assistant"' not in line:
                continue
            try:
                row = json.loads(line)
                message = row["message"]
                usage = message["usage"]
                t = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).timestamp()
            except (ValueError, KeyError, TypeError):
                continue
            if row.get("type") != "assistant" or message.get("model") == "<synthetic>":
                continue
            written = usage.get("cache_creation_input_tokens") or 0
            hour = (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
            yield Usage(
                tool="claude",
                id=message.get("id") or row.get("uuid"),
                t=t,
                model=message.get("model") or "unknown",
                client=row.get("entrypoint") or "unknown",
                speed=usage.get("speed") or "standard",
                input=usage.get("input_tokens") or 0,
                write_5m=max(0, written - hour),
                write_1h=hour,
                cache_read=usage.get("cache_read_input_tokens") or 0,
                output=usage.get("output_tokens") or 0,
            )


def read_samples(path: Path):
    with open(path, encoding="utf-8") as lines:
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:  # a line cut short by a crash
                continue
            for name, minutes in WINDOWS.items():
                if name in row:
                    pct, resets_at = row[name]
                    yield Sample("claude", "plan", minutes, row["plan"], row["account"], row["t"], pct, resets_at)

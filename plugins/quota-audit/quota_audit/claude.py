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
    # Model calls outside the conversation, such as /compact, are not in the transcript but in a .record file.
    for pattern, read in (("*.jsonl", read_transcript), ("*.jsonl.record", read_calls)):
        for path in sorted((config_dir() / "projects").rglob(pattern)):
            file = ledger.unread(path, newer_than)
            if file:
                ledger.add(file, [], read(path))
    recorded = home() / "claude-samples.jsonl"
    file = ledger.unread(recorded)
    if file:
        ledger.add(file, read_samples(recorded), [])


def rows(path: Path, marker: str):
    with open(path, encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if marker not in line:
                continue
            try:
                row = json.loads(line)
                yield row, datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).timestamp()
            except (ValueError, KeyError, TypeError, AttributeError):  # also a line cut short by a crash
                continue


def read_transcript(path: Path):
    for row, t in rows(path, '"usage"'):
        message = row.get("message")
        if row.get("type") != "assistant" or not isinstance(message, dict) or message.get("model") == "<synthetic>":
            continue
        if isinstance(message.get("usage"), dict):
            yield from usages(message.get("id") or row.get("uuid"), t, message.get("model"), row, message["usage"])


def read_calls(path: Path):
    """Here the request, which names the model, and the result are on different lines, linked by parentUuid."""
    models = {}
    for row, t in rows(path, '"uuid"'):
        call = row.get("attachment") or {}
        models[row["uuid"]] = (call.get("sent") or {}).get("model") or models.get(row.get("parentUuid"))
        tokens = (call.get("came") or {}).get("usage")
        if tokens:
            yield from usages(row["uuid"], t, models[row["uuid"]], row, tokens)


def usages(id_, t, model, row, tokens):
    client = row.get("entrypoint") or "unknown"
    yield usage(id_, t, model, client, tokens)
    # The advisor is a second model that answers inside a response. The totals leave it out, the quota does not.
    for i, step in enumerate(tokens.get("iterations") or []):
        if step.get("type") == "advisor_message":
            yield usage(f"{id_}:{i}", t, step.get("model"), client, step)


def usage(id_, t, model, client, tokens) -> Usage:
    written = tokens.get("cache_creation_input_tokens") or 0
    hour = (tokens.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
    return Usage(
        tool="claude",
        id=id_,
        t=t,
        model=model or "unknown",
        client=client,
        speed=tokens.get("speed") or "standard",
        input=tokens.get("input_tokens") or 0,
        write_5m=max(0, written - hour),
        write_1h=hour,
        cache_read=tokens.get("cache_read_input_tokens") or 0,
        output=tokens.get("output_tokens") or 0,
    )


def read_samples(path: Path):
    with open(path, encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                row = json.loads(line)
                for name, minutes in WINDOWS.items():
                    if name in row:
                        pct, resets_at = row[name]
                        yield Sample("claude", "plan", minutes, row["plan"], row["account"], row["t"], pct, resets_at)
            except (ValueError, KeyError, TypeError):  # a line cut short by a crash
                continue

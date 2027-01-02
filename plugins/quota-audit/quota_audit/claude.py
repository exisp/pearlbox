"""Claude Code: usage comes from its transcripts, percentages from our status line recorder."""

import json
import os
from datetime import datetime
from pathlib import Path

from .ledger import UNKNOWN_SHAPE, Ledger, Sample, Usage, checked, home

WINDOWS = {"five_hour": 300, "seven_day": 10080}


def config_dir() -> Path:
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")


def scan(ledger: Ledger, newer_than: float) -> list:
    """Returns the logs that this user may not read."""
    locked = []
    # Model calls outside the conversation, such as /compact, are not in the transcript but in a .record file.
    for pattern, read in (("*.jsonl", read_transcript), ("*.jsonl.record", read_calls)):
        for path in sorted((config_dir() / "projects").rglob(pattern)):
            try:
                file = ledger.unread(path, newer_than)
                if file:
                    ledger.add(file, [], read(path))
            except PermissionError:
                locked.append(path)
    recorded = home() / "claude-samples.jsonl"
    file = ledger.unread(recorded)
    if file:
        ledger.add(file, read_samples(recorded), [])
    return locked


def each_line(path: Path, marker: str, read):
    """What `read` finds in each line of a log that holds `marker`. A line with an unknown shape is skipped."""
    with open(path, encoding="utf-8", errors="replace") as lines:
        for line in lines:
            if marker not in line:
                continue
            try:
                found = [checked(row) for row in read(json.loads(line))]
            except UNKNOWN_SHAPE:  # also a line cut short by a crash
                continue
            yield from found


def read_transcript(path: Path):
    def read(row):
        message = row.get("message")
        if (
            row.get("type") == "assistant"
            and message.get("model") != "<synthetic>"
            and message.get("usage") is not None
        ):
            yield from usages(message.get("id") or row["uuid"], message.get("model"), row, message["usage"])

    return each_line(path, '"usage"', read)


def read_calls(path: Path):
    """Here the request, which names the model, and the result are on different lines, linked by parentUuid."""
    models = {}

    def read(row):
        call = row.get("attachment") or {}
        models[row["uuid"]] = (call.get("sent") or {}).get("model") or models.get(row.get("parentUuid"))
        tokens = (call.get("came") or {}).get("usage")
        if tokens:
            yield from usages(row["uuid"], models[row["uuid"]], row, tokens)

    return each_line(path, '"uuid"', read)


def usages(id_, model, row, tokens):
    t = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).timestamp()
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
    def read(row):
        for name, minutes in WINDOWS.items():
            if name in row:
                pct, resets_at = row[name]
                yield Sample("claude", "plan", minutes, row["plan"], row["account"], row["t"], pct, resets_at)

    return each_line(path, "", read)

"""Codex: its session logs hold both the token counts and the quota percentages."""

import json
import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from .ledger import FREE, Ledger, Sample, Usage

MARKERS = ('"session_meta"', '"turn_context"', '"thread_settings_applied"', '"token_usage_record"', '"token_count"')
# A forked session starts with a copy of its parent's log, written within moments of its creation.
REPLAY_SECONDS = 5


def sessions_dirs():
    root = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    return [root / "sessions", root / "archived_sessions"]


def scan(ledger: Ledger, newer_than: float) -> None:
    for folder in sessions_dirs():
        for path in sorted(folder.rglob("rollout-*.jsonl*")):
            file = ledger.unread(path, newer_than)
            lines = open_log(path) if file else None
            if lines is not None:
                ledger.add(file, *read(lines))


def open_log(path: Path):
    """Lines of a session log. Codex compresses old ones, which needs the `zstd` command to read."""
    if path.suffix != ".zst":
        return open(path, encoding="utf-8", errors="replace")
    if not shutil.which("zstd"):
        return None
    done = subprocess.run(["zstd", "-dcq", str(path)], stdout=subprocess.PIPE, check=False)
    return done.stdout.decode("utf-8", "replace").splitlines()


def read(lines):
    samples, usages = [], []
    thread = client = model = "unknown"
    speed = "standard"
    free = False
    forked_until = 0.0
    total, recorded = {}, False

    for line in lines:
        if not any(marker in line for marker in MARKERS):
            continue
        try:
            row = json.loads(line)
            t = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).timestamp()
            body = row["payload"]
            kind = body.get("type") if row["type"] == "event_msg" else row["type"]

            if kind == "session_meta" and thread == "unknown":
                thread, client = body.get("id") or thread, body.get("originator") or client
                # Automatic approval review runs as a session of its own. ChatGPT plans do not charge for it.
                free = body.get("thread_source") == "guardian_review"
                if body.get("forked_from_id"):
                    forked_until = t + REPLAY_SECONDS
            elif kind == "turn_context":
                model = body.get("model") or model
            elif kind == "thread_settings_applied":
                speed = (body.get("thread_settings") or {}).get("service_tier") or "standard"
                speed = "standard" if speed == "default" else speed  # logged after fast mode was turned off
            elif kind == "token_usage_record":
                recorded = True
                if t > forked_until:
                    tokens = to_usage(body["response_id"], t, body.get("model") or model, client, speed, body["usage"])
                    usages.append(tokens)
            elif kind == "token_count":
                now = (body.get("info") or {}).get("total_token_usage")
                if now:
                    # Logs from before token_usage_record only have a running total.
                    if not recorded and t > forked_until and now != total:
                        spent = {key: max(0, value - (total.get(key) or 0)) for key, value in now.items()}
                        usages.append(to_usage(f"{thread}:{now['total_tokens']}", t, model, client, speed, spent))
                    total, recorded = now, False
                if t > forked_until:
                    samples.extend(to_samples(t, body.get("rate_limits") or {}))
        except (ValueError, KeyError, TypeError, AttributeError):  # a line cut short, or of an unknown shape
            continue
    return samples, [usage._replace(speed=FREE) for usage in usages] if free else usages


def to_usage(id_, t, model, client, speed, tokens) -> Usage:
    cached = tokens.get("cached_input_tokens") or 0
    return Usage(
        tool="codex",
        id=id_,
        t=t,
        model=model,
        client=client,
        speed=speed,
        input=max(0, (tokens.get("input_tokens") or 0) - cached),
        write_5m=0,  # Codex does not charge for cache writes
        write_1h=0,
        cache_read=cached,
        output=tokens.get("output_tokens") or 0,
    )


def to_samples(t, limits):
    for slot in ("primary", "secondary"):
        window = limits.get(slot) or {}
        resets_at = window.get("resets_at")
        if resets_at is None and window.get("resets_in_seconds") is not None:
            resets_at = t + window["resets_in_seconds"]
        if resets_at is None or window.get("used_percent") is None or not window.get("window_minutes"):
            continue
        yield Sample(
            tool="codex",
            limit=limits.get("limit_id") or "codex",
            minutes=window["window_minutes"],
            plan=limits.get("plan_type") or "unknown",
            account="",
            t=t,
            pct=window["used_percent"],
            resets_at=resets_at,
        )

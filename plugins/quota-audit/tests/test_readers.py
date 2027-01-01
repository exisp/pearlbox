"""Log lines here copy the shape of real ones from Claude Code 2.1.358 and Codex 0.180.0."""

import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from quota_audit import claude, codex
from quota_audit.ledger import Ledger
from quota_audit.pricing import cost


def codex_line(second, kind, **payload):
    event = kind in ("token_count", "thread_settings_applied")
    if event:
        payload["type"] = kind
    return json.dumps(
        {"timestamp": f"2026-12-29T04:40:{second:02}.000Z", "type": "event_msg" if event else kind, "payload": payload}
    )


def tokens(input_, cached, output):
    return {
        "input_tokens": input_,
        "cached_input_tokens": cached,
        "output_tokens": output,
        "total_tokens": input_ + output,
    }


LIMITS = {
    "limit_id": "codex",
    "plan_type": "plus",
    "primary": {"used_percent": 11.0, "window_minutes": 300, "resets_at": 1798528222},
    "secondary": {"used_percent": 4.0, "window_minutes": 10080, "resets_in_seconds": 60},
}


class Codex(unittest.TestCase):
    def test_usage_records_are_not_counted_again_from_the_running_total(self):
        samples, usages = codex.read(
            [
                codex_line(1, "session_meta", id="a", originator="codex_exec"),
                codex_line(1, "turn_context", model="gpt-6.2-sol"),
                codex_line(1, "thread_settings_applied", thread_settings={"service_tier": "fast"}),
                codex_line(2, "token_usage_record", response_id="r1", model="gpt-6.2-sol", usage=tokens(1000, 400, 50)),
                codex_line(3, "token_count", info={"total_token_usage": tokens(1000, 400, 50)}, rate_limits=LIMITS),
            ]
        )
        self.assertEqual(
            [(u.id, u.input, u.cache_read, u.output, u.speed) for u in usages], [("r1", 600, 400, 50, "fast")]
        )
        self.assertEqual([(s.minutes, s.pct, s.plan) for s in samples], [(300, 11.0, "plus"), (10080, 4.0, "plus")])
        self.assertEqual(samples[1].resets_at, samples[1].t + 60)

    def test_older_logs_use_the_running_total(self):
        def count(second, *total):
            return codex_line(second, "token_count", info={"total_token_usage": tokens(*total)}, rate_limits=None)

        _, usages = codex.read(
            [
                codex_line(1, "session_meta", id="a", originator="cli"),
                codex_line(1, "turn_context", model="gpt-5.5"),
                count(2, 1000, 0, 50),
                count(3, 1000, 0, 50),  # repeated without new work
                count(4, 3000, 800, 90),
            ]
        )
        self.assertEqual([(u.input, u.cache_read, u.output) for u in usages], [(1000, 0, 50), (1200, 800, 40)])

    def test_history_copied_into_a_fork_is_not_counted(self):
        def count(second, *total):
            return codex_line(second, "token_count", info={"total_token_usage": tokens(*total)}, rate_limits=LIMITS)

        samples, usages = codex.read(
            [
                codex_line(1, "session_meta", id="b", forked_from_id="a"),
                codex_line(1, "session_meta", id="a"),
                codex_line(1, "turn_context", model="gpt-5.5"),
                count(1, 9000, 0, 500),
                count(30, 9500, 0, 510),
            ]
        )
        self.assertEqual([(u.input, u.output) for u in usages], [(500, 10)])
        self.assertEqual({s.t for s in samples}, {usages[0].t})

    def test_automatic_approval_review_is_free(self):
        samples, usages = codex.read(
            [
                codex_line(1, "session_meta", id="g", originator="codex_exec", thread_source="guardian_review"),
                codex_line(2, "token_usage_record", response_id="r1", model="gpt-6.2-sol", usage=tokens(1000, 400, 50)),
                codex_line(3, "token_count", info={"total_token_usage": tokens(1000, 400, 50)}, rate_limits=LIMITS),
            ]
        )
        self.assertEqual((len(samples), usages), (2, []))

    def test_speed_is_standard_again_after_fast_mode(self):
        lines = [codex_line(1, "session_meta", id="a", originator="cli")]
        for second, tier in ((2, "priority"), (4, "default")):
            lines.append(codex_line(second, "thread_settings_applied", thread_settings={"service_tier": tier}))
            lines.append(codex_line(second + 1, "token_usage_record", response_id=tier, usage=tokens(10, 0, 5)))
        self.assertEqual([usage.speed for usage in codex.read(lines)[1]], ["priority", "standard"])


class Claude(unittest.TestCase):
    def test_compaction_and_advisor_are_counted(self):
        used = {"input_tokens": 165, "cache_read_input_tokens": 32282, "output_tokens": 570, "iterations": []}

        def call(id_, parent, **attachment):
            return {
                "type": "attachment",
                "uuid": id_,
                "parentUuid": parent,
                "timestamp": "2027-01-01T14:00:17.787Z",
                "entrypoint": "cli",
                "attachment": {"type": "model_call", "source": "compact", **attachment},
            }

        record = [
            call("a", None, sent={"model": "claude-opus-5-6"}),
            call("b", None, sent={"model": "claude-sonnet-5-6"}),
            {**call("c", "a"), "type": "user", "attachment": None},
            call("d", "c", came={"usage": used}),
            call("e", "b", came={"usage": {**used, "output_tokens": 1}}),
        ]
        advised = {
            "input_tokens": 412,
            "output_tokens": 531,
            "iterations": [
                {"type": "message", "input_tokens": 412, "output_tokens": 89},
                {"type": "advisor_message", "model": "claude-opus-5-6", "input_tokens": 82300, "output_tokens": 1612},
            ],
        }
        message = {"id": "m", "model": "claude-sonnet-5-6", "usage": advised}
        transcript = [{"type": "assistant", "timestamp": "2027-01-01T14:00:00Z", "message": message}]
        with tempfile.TemporaryDirectory() as folder:
            session = Path(folder) / "projects" / "p" / "s"
            session.mkdir(parents=True)
            (session / "calls.jsonl.record").write_text("\n".join(map(json.dumps, record)))
            (session / "s.jsonl").write_text("\n".join(map(json.dumps, transcript)))
            ledger = Ledger(Path(folder) / "ledger.db")
            with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": folder, "QUOTA_AUDIT_HOME": folder}):
                claude.scan(ledger, 0)
            found = {(u.model, u.input, u.cache_read, u.output, u.client) for u in ledger.usage("claude", 0)}
            ledger.db.close()
        self.assertEqual(
            found,
            {
                ("claude-sonnet-5-6", 412, 0, 531, "unknown"),
                ("claude-opus-5-6", 82300, 0, 1612, "unknown"),
                ("claude-opus-5-6", 165, 32282, 570, "cli"),
                ("claude-sonnet-5-6", 165, 32282, 1, "cli"),
            },
        )

    def test_a_response_logged_several_times_counts_once(self):
        def line(output, id_="m1", model="claude-opus-5-6"):
            usage = {
                "input_tokens": 10,
                "cache_creation_input_tokens": 300,
                "cache_creation": {"ephemeral_1h_input_tokens": 200},
                "cache_read_input_tokens": 5000,
                "output_tokens": output,
            }
            message = {"id": id_, "model": model, "usage": usage}
            row = {
                "type": "assistant",
                "timestamp": "2026-12-12T10:39:15.110Z",
                "entrypoint": "cli",
                "message": message,
            }
            return json.dumps(row)

        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "session.jsonl"
            log.write_text("\n".join([line(1), line(80), "{cut", line(5, "m2", "<synthetic>")]))
            ledger = Ledger(Path(folder) / "ledger.db")
            for _ in range(2):
                ledger.add(("log", 1, 1), [], claude.read_transcript(log))
            (usage,) = ledger.usage("claude", 0)
            ledger.db.close()
        self.assertEqual((usage.output, usage.write_5m, usage.write_1h, usage.client), (80, 100, 200, "cli"))
        self.assertAlmostEqual(cost(usage), (10 * 4 + 100 * 5 + 200 * 8 + 5000 * 0.2 + 80 * 20) / 1e6)

    def test_models_without_a_price_are_not_guessed(self):
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "session.jsonl"
            row = {"type": "assistant", "timestamp": "2026-12-12T10:39:15Z", "message": {"id": "m", "usage": {}}}
            for model, known in (
                ("claude-haiku-4-5-20251001", True),
                ("claude-opus-5-6[1m]", True),
                ("who-knows", False),
            ):
                row["message"]["model"] = model
                log.write_text(json.dumps(row))
                (usage,) = claude.read_transcript(log)
                self.assertEqual(cost(usage) is not None, known, model)


class Files(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "ledger.db"
        self.log = Path(folder.name) / "secret-project.jsonl"
        self.log.write_text("one\n")

    def test_a_line_that_arrives_during_the_reading_is_not_missed(self):
        ledger = Ledger(self.path)
        file = ledger.unread(self.log)
        with open(self.log, "a") as log:
            log.write("two\n")
        ledger.add(file, [], [])
        self.assertIsNotNone(ledger.unread(self.log))
        ledger.add(ledger.unread(self.log), [], [])
        self.assertIsNone(ledger.unread(self.log))
        self.assertIsNone(ledger.unread(self.log.with_name("gone.jsonl")))
        ledger.db.close()
        self.assertNotIn(b"secret-project", self.path.read_bytes())

    def test_a_ledger_of_0_1_0_loses_its_paths_and_keeps_its_readings(self):
        Ledger(self.path).db.close()
        with sqlite3.connect(self.path) as old:
            old.execute("PRAGMA user_version = 0")
            old.execute("INSERT INTO files VALUES (?, 1, 1)", (str(self.log),))
            for tool in ("claude", "codex"):
                old.execute("INSERT INTO usage VALUES (?, 'a', 5, 'm', 'c', 'standard', 1, 0, 0, 0, 1)", (tool,))
        old.close()
        for _ in range(2):
            ledger = Ledger(self.path)
            self.assertEqual((len(ledger.usage("claude", 0)), ledger.usage("codex", 0)), (1, []))
            ledger.db.close()
        self.assertNotIn(b"secret-project", self.path.read_bytes())


if __name__ == "__main__":
    unittest.main()

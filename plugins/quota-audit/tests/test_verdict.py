"""A pretend vendor with a known quota: the audit has to find what we built in, and nothing else."""

import io
import os
import random
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from quota_audit import cli, verdict
from quota_audit.blocks import Block, histories
from quota_audit.ledger import Ledger, Sample, Usage
from quota_audit.pricing import KINDS, cost, costs
from quota_audit.render import report, summary

DAY = verdict.DAY
START = 1_790_000_000.0
SPLIT = START + 28 * DAY
WINDOW = 5 * 3600


class Vendor:
    """Charges a 5-hour window in dollars per percent and shows whole numbers, like the real ones."""

    def __init__(self, seed=1, weights=None):
        self.random = random.Random(seed)
        self.samples, self.usage = [], []
        self.weights = weights or {}  # kind of token -> what the quota charges for it, as a multiple of its price

    def work_day(self, day, rate, client="cli", outside=0.0, refill=False, writing=False, idle=False, plan="max"):
        """`outside` points are used between two sittings, where this machine cannot see it.
        `writing` is work with long answers and little context. `idle` repeats the last reading during the break."""
        t = opened = START + day * DAY
        used = 0.0
        for i in range(400):
            t += self.random.uniform(5, 60)
            if i == 200:
                if idle:
                    last = self.samples[-1]
                    self.samples += [last._replace(t=t + minute * 60) for minute in range(5, 60, 5)]
                t += 3600
                used += outside
                if refill:
                    used = 0.0
            usage = Usage(
                "claude", f"{day}-{client}-{i}", t, "claude-opus-5-6", client, "standard",
                self.random.randint(0, 3000), self.random.randint(0, 9000), 0,
                self.random.randint(20_000, 200_000), self.random.randint(50, 3000),
            )  # fmt: skip
            if writing:
                usage = usage._replace(cache_read=usage.cache_read // 3, output=usage.output * 3)
            used += sum(self.weights.get(kind, 1) * dollars for kind, dollars in costs(usage).items()) / rate
            if used >= 100:
                break
            self.usage.append(usage)
            self.samples.append(Sample("claude", "plan", 300, plan, "", t + 1, float(int(used)), opened + WINDOW))

    def audit(self):
        self.usage.sort(key=lambda usage: usage.t)
        self.histories = histories(self.samples, {"claude": self.usage})
        return verdict.findings(self.histories, SPLIT)


def eight_days(**spent):
    """A period with one block a day that always bought the same dollars of each kind of token."""
    spent = {**dict.fromkeys(KINDS, 0.0), **spent}
    return verdict.Period([Block(START + day * DAY, points=1, spent=spent) for day in range(8)], unseen=0.0)


def only(found):
    (finding,) = found
    return finding


class Verdict(unittest.TestCase):
    def test_a_cut_is_found_and_measured(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30 if day < 28 else 0.20)
        finding = only(vendor.audit())
        self.assertEqual(finding.outcome, verdict.SHRUNK)
        self.assertAlmostEqual(finding.before.rate(), 0.30, delta=0.02)
        self.assertAlmostEqual(finding.after.rate(), 0.20, delta=0.02)

    def test_an_unchanged_quota_is_not_called_a_cut(self):
        for seed in range(10):
            vendor = Vendor(seed)
            for day in range(35):
                vendor.work_day(day, rate=0.30)
            self.assertEqual(only(vendor.audit()).outcome, verdict.STEADY)

    def test_use_elsewhere_between_sittings_does_not_look_like_a_cut(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30, outside=0 if day < 28 else 25)
        finding = only(vendor.audit())
        self.assertEqual(finding.outcome, verdict.STEADY)
        self.assertGreater(finding.after.unseen, 0.2)

    def test_a_cut_is_not_claimed_when_much_was_used_elsewhere(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30 if day < 28 else 0.20, outside=0 if day < 28 else 15)
        self.assertEqual(only(vendor.audit()).outcome, verdict.OUTSIDE)

    def test_a_raise_is_not_claimed_when_much_was_used_elsewhere_before(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.20 if day < 28 else 0.30, outside=15 if day < 28 else 0)
        found = vendor.audit()
        self.assertEqual(only(found).outcome, verdict.OUTSIDE)
        with mock.patch.dict(os.environ, {"QUOTA_AUDIT_LANG": "en"}):
            text = summary(found, SPLIT)
        self.assertRegex(text, rf"looks \d+% larger, but before, {only(found).before.unseen:.0%} of the rise")

    def test_a_rise_during_a_break_is_noticed_although_the_old_reading_was_repeated(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30, outside=0 if day < 28 else 25, idle=True)
        finding = only(vendor.audit())
        self.assertEqual(finding.outcome, verdict.STEADY)
        self.assertGreater(finding.after.unseen, 0.2)

    def test_other_work_is_not_mistaken_for_another_quota(self):
        # The first is what someone measured on a subscription.
        for weights in (
            {"cache_read": 0.5, "write_5m": 0.5},
            {"cache_read": 0},
            {"cache_read": 0, "write_5m": 0.5},
            {"cache_read": 0.5, "write_5m": 0.5, "output": 2},
        ):
            for before, after in ((False, True), (True, False)):
                vendor = Vendor(weights=weights)
                for day in range(35):
                    vendor.work_day(day, rate=0.15, writing=before if day < 28 else after)
                finding = only(vendor.audit())
                self.assertGreater(abs(finding.change), verdict.MIN_CHANGE)
                self.assertEqual(finding.outcome, verdict.WORKLOAD)

    def test_work_that_moves_to_subagents_is_not_mistaken_for_a_cut(self):
        # Their cache is written for 5 minutes instead of an hour. That is cheaper on the price list, perhaps not here.
        main, moved = eight_days(write_1h=16, output=4), eight_days(write_5m=10, output=4)
        self.assertEqual(verdict.judge(main, moved), verdict.WORKLOAD)
        self.assertEqual(verdict.judge(moved, main), verdict.WORKLOAD)
        self.assertEqual(verdict.judge(main, eight_days(write_1h=10, output=2.5)), verdict.SHRUNK)

    def test_a_change_that_nearly_vanishes_with_other_weights_is_not_claimed(self):
        for kind, amount, output, real in (
            ("cache_read", 5, 9.9, False),
            ("cache_read", 5, 9.5, True),
            ("write_5m", 6, 10.7, False),
            ("write_5m", 6, 10.5, True),
        ):
            full, less = eight_days(**{kind: 10}, output=10), eight_days(**{kind: amount}, output=output)
            self.assertEqual(verdict.judge(full, less), verdict.SHRUNK if real else verdict.WORKLOAD)
            self.assertEqual(verdict.judge(less, full), verdict.GREW if real else verdict.WORKLOAD)

    def test_a_cut_is_found_when_the_quota_has_other_weights_than_the_price_list(self):
        vendor = Vendor(weights={"cache_read": 0.5, "write_5m": 0.5})
        for day in range(35):
            vendor.work_day(day, rate=0.20 if day < 28 else 0.14)
        self.assertEqual(only(vendor.audit()).outcome, verdict.SHRUNK)

    def test_a_second_model_makes_a_block_useless_before_it_can_fake_a_change(self):
        for share, outcome in ((0.05, verdict.STEADY), (0.2, verdict.TOO_LITTLE)):
            vendor = Vendor()
            for day in range(35):
                vendor.work_day(day, rate=0.30)
            extra = [  # paid for from another purse until the split
                usage._replace(id=usage.id + "x", model="claude-sonnet-5-6", output=int(cost(usage) * share * 1e5))
                for usage in vendor.usage
                if usage.t < SPLIT
            ]
            vendor.usage += [usage._replace(input=0, write_5m=0, cache_read=0) for usage in extra]
            found = {finding.setup: finding.outcome for finding in vendor.audit()}
            self.assertEqual(found["claude-opus-5-6 via cli"], outcome)

    def test_responses_without_tokens_prove_nothing(self):
        for empty in (lambda usage: usage.t < SPLIT, lambda usage: usage.t >= SPLIT):
            vendor = Vendor()
            for day in range(35):
                vendor.work_day(day, rate=0.30)
            nothing = dict.fromkeys(KINDS, 0)
            vendor.usage = [usage._replace(**nothing) if empty(usage) else usage for usage in vendor.usage]
            self.assertEqual(only(vendor.audit()).outcome, verdict.TOO_LITTLE)

    def test_a_reading_without_a_plan_belongs_to_the_plan_around_it(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30 if day < 28 else 0.20, plan="max" if day % 2 else "unknown")
        finding = only(vendor.audit())
        self.assertEqual((finding.meter.plan, finding.outcome), ("max", verdict.SHRUNK))

    def test_clients_are_never_compared_with_each_other(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30, client="cli") if day < 28 else vendor.work_day(day, 0.17, client="sdk-cli")
        self.assertEqual({finding.outcome for finding in vendor.audit()}, {verdict.TOO_LITTLE})

    def test_one_busy_day_is_not_enough(self):
        vendor = Vendor()
        for day in range(29):
            vendor.work_day(day, rate=0.30 if day < 28 else 0.20)
        finding = only(vendor.audit())
        self.assertGreater(len(finding.after.blocks), verdict.MIN_BLOCKS)
        self.assertEqual(finding.outcome, verdict.TOO_LITTLE)

    def test_an_early_refill_starts_over(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30, refill=day >= 28)
        finding = only(vendor.audit())
        self.assertEqual(finding.outcome, verdict.STEADY)
        self.assertAlmostEqual(finding.after.rate(), 0.30, delta=0.02)

    def test_the_report_states_the_result(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30 if day < 28 else 0.20)
        text = report(vendor.audit(), vendor.histories, [], SPLIT)
        self.assertRegex(text, r"SHRUNK: 1% buys 3\d% less")
        self.assertIn("claude-opus-5-6 via cli", text)


class Command(unittest.TestCase):
    def test_a_day_long_ago_still_has_its_baseline(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30 if day < 28 else 0.20)
        with tempfile.TemporaryDirectory() as folder:
            places = {name: folder for name in ("QUOTA_AUDIT_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME")}
            with mock.patch.dict(os.environ, places), mock.patch("time.time", return_value=SPLIT + 120 * DAY):
                ledger = Ledger()
                ledger.add(("f", 1, 1), vendor.samples, vendor.usage)
                ledger.db.close()
                found, _, _ = cli.audit(SPLIT)
        self.assertEqual(only(found).outcome, verdict.SHRUNK)

    def run_with(self, vendor, *command, locked=()):
        """What the program prints for the samples and the usage of this vendor."""
        with tempfile.TemporaryDirectory() as folder:
            places = {name: folder for name in ("QUOTA_AUDIT_HOME", "CLAUDE_CONFIG_DIR", "CODEX_HOME")}
            with mock.patch.dict(os.environ, {**places, "QUOTA_AUDIT_LANG": "en"}):
                ledger = Ledger()
                ledger.add(("f", 1, 1), vendor.samples, vendor.usage)
                ledger.db.close()
                with mock.patch("time.time", return_value=START + 35 * DAY), redirect_stdout(io.StringIO()) as out:
                    with mock.patch("quota_audit.codex.scan", return_value=list(locked)):
                        self.assertEqual(cli.main(command), 0)
            alert = Path(folder) / "alert.json"
            return out.getvalue() + (alert.read_text() if alert.exists() else "")

    def test_what_was_left_out_is_named_with_the_reason(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30)
        for name, model, reason in (
            (
                "half of it with a second model",
                "claude-sonnet-5-6",
                r"Claude Code 5h \[max\]: (\d+) of \1 blocks left out",
            ),
            ("without a price, only before the split", "who-knows", "no known price: who-knows"),
        ):
            with self.subTest(name):
                other = Vendor()
                other.samples = vendor.samples
                other.usage = [
                    usage._replace(model=model) if i % 2 and (model != "who-knows" or usage.t < SPLIT) else usage
                    for i, usage in enumerate(vendor.usage)
                ]
                for command in ("check", "report"):
                    self.assertRegex(self.run_with(other, command), reason)
                self.assertNotIn("Not enough quota readings", self.run_with(other, "check"))

    def test_logs_that_cannot_be_read_are_named_and_silence_the_alert(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30 if day < 28 else 0.20)
        locked = [Path("/secret/log.jsonl")]
        self.assertIn("1 logs, such as /secret/log.jsonl", self.run_with(vendor, "check", locked=locked))
        text = self.run_with(vendor, "report", locked=locked)
        self.assertIn("no permission to read: 1 logs", text)
        self.assertNotIn("secret", text)
        self.assertIn("now buys", self.run_with(vendor, "refresh"))
        self.assertEqual(self.run_with(vendor, "refresh", locked=locked), "")


if __name__ == "__main__":
    unittest.main()

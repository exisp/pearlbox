"""A pretend vendor with a known quota: the audit has to find what we built in, and nothing else."""

import random
import unittest

from quota_audit import verdict
from quota_audit.blocks import histories
from quota_audit.ledger import Sample, Usage
from quota_audit.pricing import cost
from quota_audit.render import report

DAY = verdict.DAY
START = 1_790_000_000.0
SPLIT = START + 28 * DAY
END = SPLIT + 7 * DAY
WINDOW = 5 * 3600


class Vendor:
    """Charges a 5-hour window in dollars per percent and shows whole numbers, like the real ones."""

    def __init__(self, seed=1):
        self.random = random.Random(seed)
        self.samples, self.usage = [], []

    def work_day(self, day, rate, client="cli", outside=0.0, refill=False):
        """`outside` points are used between two sittings, where this machine cannot see it."""
        t = opened = START + day * DAY
        used = 0.0
        for i in range(400):
            t += self.random.uniform(5, 60)
            if i == 200:
                t += 3600
                used += outside
                if refill:
                    used = 0.0
            usage = Usage(
                "claude", f"{day}-{client}-{i}", t, "claude-opus-5-6", client, "standard",
                self.random.randint(0, 3000), self.random.randint(0, 9000), 0,
                self.random.randint(20_000, 200_000), self.random.randint(50, 3000),
            )  # fmt: skip
            used += cost(usage) / rate
            if used >= 100:
                break
            self.usage.append(usage)
            self.samples.append(Sample("claude", "plan", 300, "max", "", t + 1, float(int(used)), opened + WINDOW))

    def audit(self):
        self.usage.sort(key=lambda usage: usage.t)
        self.histories = histories(self.samples, {"claude": self.usage})
        return verdict.findings(self.histories, SPLIT)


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
        self.assertAlmostEqual(finding.before.rate, 0.30, delta=0.02)
        self.assertAlmostEqual(finding.after.rate, 0.20, delta=0.02)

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

    def test_clients_are_never_compared_with_each_other(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30, client="cli") if day < 28 else vendor.work_day(day, 0.17, client="sdk-cli")
        self.assertEqual({finding.outcome for finding in vendor.audit()}, {verdict.TOO_LITTLE})

    def test_an_early_refill_starts_over(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30, refill=day >= 28)
        finding = only(vendor.audit())
        self.assertEqual(finding.outcome, verdict.STEADY)
        self.assertAlmostEqual(finding.after.rate, 0.30, delta=0.02)

    def test_the_report_states_the_result(self):
        vendor = Vendor()
        for day in range(35):
            vendor.work_day(day, rate=0.30 if day < 28 else 0.20)
        text = report(vendor.audit(), vendor.histories, SPLIT)
        self.assertRegex(text, r"SHRUNK: 1% buys 3\d% less")
        self.assertIn("claude-opus-5-6 via cli", text)


if __name__ == "__main__":
    unittest.main()

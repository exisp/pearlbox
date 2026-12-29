"""Decide whether one percent buys less than it used to, and say so only when the data is clear."""

from dataclasses import dataclass
from statistics import median, quantiles

from .blocks import MIXED, History, Meter

DAY = 86400
RECENT_DAYS = 7
BASELINE_DAYS = 28
MIN_BLOCKS = 6  # with six, noise alone passes for a cut about 2% of the time or less
MIN_CHANGE = 0.15
MAX_UNSEEN_RISE = 0.10
MAX_CACHE_SHIFT = 0.20

SHRUNK, GREW, STEADY = "shrunk", "grew", "steady"
TOO_LITTLE, OUTSIDE, WORKLOAD = "too_little", "outside", "workload"


@dataclass
class Period:
    blocks: list
    unseen: float  # share of the meter's rise that happened while nothing ran here

    @property
    def rates(self):
        return [block.rate for block in self.blocks]

    @property
    def rate(self) -> float:
        return median(self.rates)

    @property
    def tokens(self) -> float:
        return median(block.tokens_per_point for block in self.blocks)

    @property
    def cache_share(self) -> float:
        return median(block.cache_share for block in self.blocks)

    @property
    def middle(self):
        """The range that holds the middle half of the blocks."""
        low, _, high = quantiles(self.rates, n=4, method="inclusive")
        return low, high


@dataclass
class Finding:
    meter: Meter
    setup: str
    before: Period
    after: Period
    outcome: str

    @property
    def change(self) -> float:
        return self.after.rate / self.before.rate - 1


def findings(histories: dict, split: float, baseline_days: float = BASELINE_DAYS):
    """Compare the weeks before `split` with everything after it, one finding per meter and setup."""
    start = split - baseline_days * DAY
    result = []
    for meter, history in sorted(histories.items()):
        for setup in sorted({block.setup for block in history.blocks if block.end >= start} - {MIXED}):
            before = period(history, setup, start, split)
            after = period(history, setup, split, float("inf"))
            result.append(Finding(meter, setup, before, after, judge(before, after)))
    return result


def period(history: History, setup: str, start: float, end: float) -> Period:
    def points(rises):
        return sum(rise for t, rise in rises if start <= t < end)

    seen, unseen = points(history.seen), points(history.unseen)
    blocks = [b for b in history.blocks if b.setup == setup and start <= b.start and b.end < end]
    return Period(blocks, unseen / (seen + unseen) if seen + unseen else 0.0)


def judge(before: Period, after: Period) -> str:
    if min(len(before.blocks), len(after.blocks)) < MIN_BLOCKS:
        return TOO_LITTLE
    change = after.rate / before.rate - 1
    (before_low, before_high), (after_low, after_high) = before.middle, after.middle
    shrunk = change <= -MIN_CHANGE and after_high < before_low
    grew = change >= MIN_CHANGE and after_low > before_high
    if not (shrunk or grew):
        return STEADY
    if abs(after.cache_share - before.cache_share) > MAX_CACHE_SHIFT:
        return WORKLOAD
    # Work done elsewhere makes the local rate look worse, so it can fake a cut but not a raise.
    if shrunk and after.unseen > before.unseen + MAX_UNSEEN_RISE:
        return OUTSIDE
    return SHRUNK if shrunk else GREW

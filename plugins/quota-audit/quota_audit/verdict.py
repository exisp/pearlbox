"""Decide whether one percent buys less than it used to, and say so only when the data is clear."""

from dataclasses import dataclass
from datetime import date
from itertools import product
from statistics import median, quantiles

from .blocks import MIXED, History, Meter

DAY = 86400
RECENT_DAYS = 7
BASELINE_DAYS = 28
# With less than this, noise alone passes for a cut more than about 3% of the time. Blocks of one day tend to hold
# the same kind of work, so many blocks of a single day prove little.
MIN_BLOCKS = 8
MIN_DAYS = 3
MIN_CHANGE = 0.15
MAX_UNSEEN_RISE = 0.10
# Nobody outside knows what each kind of token weighs in the quota. When the work itself changed, a wrong weight
# looks like a changed quota. So a change has to point the same way whether a kind of token counts half or twice its
# price, and cached tokens nothing or twice, in every combination. Then it does so for the weights in between too.
# In 821 large changes that came from other work alone, at most 0.5% was left.
WEIGHTS = [
    {"input": fresh, "write_5m": written, "write_1h": written, "cache_read": cached, "output": output}
    for fresh, written, cached, output in product((0.5, 2), (0.5, 2), (0, 2), (0.5, 2))
]
MIN_LEFT = 0.03

SHRUNK, GREW, STEADY = "shrunk", "grew", "steady"
TOO_LITTLE, OUTSIDE, WORKLOAD = "too_little", "outside", "workload"


@dataclass
class Period:
    blocks: list
    unseen: float  # share of the meter's rise that happened while nothing ran here

    def rate(self, weights=None) -> float:
        return median(block.rate(weights) for block in self.blocks)

    @property
    def days(self) -> int:
        return len({date.fromtimestamp(block.start) for block in self.blocks})

    @property
    def enough(self) -> bool:
        return len(self.blocks) >= MIN_BLOCKS and self.days >= MIN_DAYS

    @property
    def tokens(self) -> float:
        return median(block.tokens_per_point for block in self.blocks)

    @property
    def cache_share(self) -> float:
        return median(block.cache_share for block in self.blocks)

    @property
    def middle(self):
        """The range that holds the middle half of the blocks."""
        low, _, high = quantiles((block.rate() for block in self.blocks), n=4, method="inclusive")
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
        return self.after.rate() / self.before.rate() - 1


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
    if not (before.enough and after.enough):
        return TOO_LITTLE
    (before_low, before_high), (after_low, after_high) = before.middle, after.middle
    factor = after.rate() / before.rate()
    shrunk = factor <= 1 - MIN_CHANGE and after_high < before_low
    grew = factor >= 1 + MIN_CHANGE and after_low > before_high
    if not (shrunk or grew):
        return STEADY
    sides = [(before.rate(weights), after.rate(weights)) for weights in WEIGHTS]
    if shrunk and any(new > old * (1 - MIN_LEFT) for old, new in sides):
        return WORKLOAD
    if grew and any(new < old * (1 + MIN_LEFT) for old, new in sides):
        return WORKLOAD
    # Work done elsewhere makes the local rate look worse, so it can fake a cut but not a raise.
    if shrunk and after.unseen > before.unseen + MAX_UNSEEN_RISE:
        return OUTSIDE
    return SHRUNK if shrunk else GREW

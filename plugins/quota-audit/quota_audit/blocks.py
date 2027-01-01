"""Cut quota history into blocks: stretches where the meter rose 5 points and all the work is known.

Percentages are usually whole numbers, so "1%" on its own can be off by almost a point. A block
therefore starts and ends at the moment the meter ticks, and spans at least BLOCK_POINTS.

The quota is also spent by things this machine cannot see, such as web chat or another computer.
When the meter rises while nothing ran here, that rise is set aside as `unseen` instead of being
blamed on local work.
"""

from bisect import bisect_right
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import groupby
from typing import NamedTuple

from .ledger import Sample, Usage
from .pricing import KINDS, base_model, costs

BLOCK_POINTS = 5
QUIET_SECONDS = 30 * 60  # no local response for this long: a rise in between is not ours
LAG_SECONDS = 10 * 60  # how late the meter may react to a response
SAME_RESET_SECONDS = 15 * 60  # reset times wobble; closer than this is the same window
PURE = 0.9  # what the other tenth does to the rate stays below the change that counts (MIN_CHANGE)
MIXED = "mixed"


class Meter(NamedTuple):
    """One percentage the vendor shows, for example the weekly limit of Codex on the Plus plan."""

    tool: str
    limit: str
    minutes: int
    plan: str


@dataclass
class Block:
    start: float
    end: float = 0.0
    points: float = 0.0
    spent: dict = field(default_factory=lambda: dict.fromkeys(KINDS, 0.0))  # dollars at list prices
    tokens: dict = field(default_factory=lambda: dict.fromkeys(KINDS, 0))
    setups: dict = field(default_factory=lambda: defaultdict(float))
    priced: bool = True

    def add(self, work) -> None:
        for usage in work:
            dollars = costs(usage)
            if dollars is None:
                self.priced = False
                continue
            self.setups[setup_of(usage)] += sum(dollars.values())
            for kind in KINDS:
                self.spent[kind] += dollars[kind]
                self.tokens[kind] += getattr(usage, kind)

    def rate(self, weights=None) -> float:
        """Dollars of work, at list prices, that one percent bought. `weights` counts kinds of tokens at a multiple
        of their price, to see whether a result hangs on those prices."""
        return sum(dollars * (weights or {}).get(kind, 1) for kind, dollars in self.spent.items()) / self.points

    @property
    def tokens_per_point(self) -> float:
        return sum(self.tokens.values()) / self.points

    @property
    def cache_share(self) -> float:
        return self.tokens["cache_read"] / (sum(self.tokens.values()) or 1)

    @property
    def setup(self) -> str:
        """Model, client and speed behind nearly all of the work. Only like is compared with like."""
        name, dollars = max(self.setups.items(), key=lambda item: item[1])
        return name if dollars >= PURE * sum(self.setups.values()) else MIXED


@dataclass
class History:
    """Everything known about one meter. `seen` and `unseen` are (time, points) pairs."""

    blocks: list = field(default_factory=list)
    seen: list = field(default_factory=list)
    unseen: list = field(default_factory=list)


def setup_of(usage: Usage) -> str:
    name = f"{base_model(usage.model)} via {usage.client}"
    return name if usage.speed == "standard" else f"{name} ({usage.speed})"


def histories(samples, usage_by_tool) -> dict:
    def meter(sample: Sample) -> tuple:
        return (sample.tool, sample.limit, sample.minutes, sample.plan, sample.account)

    result = defaultdict(History)
    for key, group in groupby(sorted(with_plans(samples), key=lambda s: (meter(s), s.resets_at)), meter):
        work = Work(usage_by_tool[key[0]])
        for window in split_windows(group):
            walk(window, work, result[Meter(*key[:4])])
    for history in result.values():
        history.blocks.sort(key=lambda block: block.start)
    return dict(result)


def with_plans(samples):
    """Codex leaves the plan out of some logs, for example on networks that block websockets. It is then the
    plan of the last reading that has one, or of the first one to come."""
    samples = sorted(samples, key=lambda s: s.t)
    plans = {}
    for sample in reversed(samples):
        if sample.plan != "unknown":
            plans[sample.tool, sample.account] = sample.plan
    for sample in samples:
        if sample.plan != "unknown":
            plans[sample.tool, sample.account] = sample.plan
        yield sample._replace(plan=plans.get((sample.tool, sample.account), "unknown"))


def split_windows(samples):
    """Group readings, already sorted by reset time, into the quota windows they belong to."""
    window = []
    for sample in samples:
        if window and sample.resets_at - window[-1].resets_at > SAME_RESET_SECONDS:
            yield sorted(window, key=lambda s: s.t)
            window = []
        window.append(sample)
    if window:
        yield sorted(window, key=lambda s: s.t)


class Work:
    """Local responses of one tool, ordered by time."""

    def __init__(self, usages):
        self.usages = usages
        self.times = [usage.t for usage in usages]

    def between(self, start: float, end: float):
        return self.usages[bisect_right(self.times, start) : bisect_right(self.times, end)]

    def quiet(self, start: float, end: float) -> bool:
        """True when the rise from start to end cannot be put down to work done here."""
        if not self.between(start - LAG_SECONDS, end):
            return True
        # The status line repeats old numbers while nothing runs, so the reading at `start` may be as
        # old as the last response before it.
        known = bisect_right(self.times, start)
        start = self.times[known - 1] if known else start
        marks = [start, *self.times[known : bisect_right(self.times, end)], end]
        return max(b - a for a, b in zip(marks, marks[1:])) > QUIET_SECONDS


def walk(window, work: Work, history: History) -> None:
    peak, block = window[0].pct, None
    for i in range(1, len(window)):
        before, now = window[i - 1], window[i]
        if block:
            block.add(work.between(before.t, now.t))

        if was_reset(window, i, peak):
            peak, block = now.pct, None
            continue
        rise = now.pct - peak
        if rise <= 0:  # unchanged, or an older reading from a parallel session
            continue
        peak = now.pct

        if work.quiet(before.t, now.t):
            history.unseen.append((now.t, rise))
            block = None
            continue
        history.seen.append((now.t, rise))
        if block:
            block.points += rise
            if block.points < BLOCK_POINTS:
                continue
            block.end = now.t
            if block.priced and sum(block.spent.values()):
                history.blocks.append(block)
        block = Block(start=now.t)


def was_reset(window, i: int, peak: float) -> bool:
    """The vendor sometimes refills a quota early. One low reading is noise, two are a refill."""
    return all(sample.pct < peak - BLOCK_POINTS for sample in window[i : i + 2])

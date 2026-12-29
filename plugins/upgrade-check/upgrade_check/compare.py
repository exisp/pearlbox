"""What changed between the facts of two versions."""

from dataclasses import dataclass

from .probe import MCP_TOOL, Facts

GROWTH = 0.25  # growing by this much counts as a warning


@dataclass(frozen=True)
class Difference:
    lost: list  # reached the model before, does not now
    gained: list
    grew: list  # (what, before, after), at least GROWTH larger
    shrank: list
    tools_gone: list
    tools_new: list
    same: int  # checks with no difference

    @property
    def warning(self) -> bool:
        return bool(self.lost or self.grew)


def compare(old: Facts, new: Facts) -> Difference:
    lost = [name for name in old.arrived if old.arrived[name] and not new.arrived[name]]
    gained = [name for name in old.arrived if new.arrived[name] and not old.arrived[name]]
    sizes = [("start", old.start, new.start)]
    sizes += [(name, old.returned[name], new.returned[name]) for name in old.returned]
    grew = [row for row in sizes if row[2] > row[1] * (1 + GROWTH)]
    shrank = [row for row in sizes if row[2] < row[1] * (1 - GROWTH)]
    return Difference(
        lost=lost,
        gained=gained,
        grew=grew,
        shrank=shrank,
        tools_gone=sorted(old.tools - new.tools - {MCP_TOOL}),
        tools_new=sorted(new.tools - old.tools - {MCP_TOOL}),
        same=len(old.arrived) + len(sizes) - len(lost + gained + grew + shrank),
    )

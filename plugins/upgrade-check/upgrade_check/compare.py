"""What changed between the facts of two versions."""

from dataclasses import dataclass

from .probe import Facts

GROWTH = 0.25  # growing by this much counts as a warning


@dataclass(frozen=True)
class Difference:
    lost: list  # reached the model before, does not now
    gained: list
    neither: list  # does not reach the model in either version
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
    neither = [name for name in old.arrived if not (old.arrived[name] or new.arrived[name])]
    sizes = [("start", old.start, new.start)]
    sizes += [(name, old.returned[name], new.returned[name]) for name in old.returned]
    grew = [row for row in sizes if row[2] > row[1] * (1 + GROWTH)]
    shrank = [row for row in sizes if row[2] < row[1] * (1 - GROWTH)]
    return Difference(
        lost=lost,
        gained=gained,
        neither=neither,
        grew=grew,
        shrank=shrank,
        tools_gone=only(old, new),
        tools_new=only(new, old),
        same=len(old.arrived) + len(sizes) - len(lost + gained + neither + grew + shrank),
    )


def only(one: Facts, other: Facts) -> list:
    """Tools of one version that the other lacks, without our own, whose name differs between versions."""
    return sorted(tool for tool in one.tools - other.tools if not tool.endswith("print_lines"))

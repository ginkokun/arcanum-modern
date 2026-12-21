"""Observations for MRV-796 §12, not an outcome or a launch protocol."""
import json
from dataclasses import dataclass

from s5_stationary import Blocked, Result
from s5_stationary_wire import pairs

PREFIX = b"ARC_ROUTE_SURVEY "
ATTACHMENTS = 36
MAX_COUNTER = (1 << 32) - 1
MAX_LINE = 4096


def _triple(values, kind):
    return (type(values) is kind and len(values) == 3
            and all(type(value) is int and 0 <= value <= MAX_COUNTER for value in values))


@dataclass(frozen=True)
class WalkObservation:
    # Rows are attachment 0..35; columns are hero-triggered non-self object
    # scripts (portal, critter, other). A null tile-script attachee is not an object.
    script_counts: tuple[tuple[int, int, int], ...]
    sector_walk_delta: tuple[int, int, int]  # loads, evictions, writes
    complete: bool

    def fixture_safe(self):
        return (self.complete is True
                and type(self.script_counts) is tuple and len(self.script_counts) == ATTACHMENTS
                and _triple(self.sector_walk_delta, tuple)
                and all(_triple(row, tuple) and row[0] == row[1] == 0 for row in self.script_counts))


def parse_walk_observed(line):
    """Parse exactly one bounded ASCII line; incomplete observations stay incomplete."""
    if (type(line) is not bytes or len(line) > MAX_LINE or not line.startswith(PREFIX)
            or not line.endswith(b"\n") or b"\n" in line[:-1] or b"\r" in line):
        raise Blocked(Result.PROTOCOL)
    try:
        row = json.loads(line[len(PREFIX):-1].decode("ascii"), object_pairs_hook=pairs)
    except (ValueError, RecursionError):
        raise Blocked(Result.PROTOCOL) from None
    if (type(row) is not dict or set(row) != {"event", "script_counts", "sector_walk_delta",
                                            "walk_observation_complete"}
            or row["event"] != "walk_observed" or type(row["walk_observation_complete"]) is not bool
            or type(row["script_counts"]) is not list or len(row["script_counts"]) != ATTACHMENTS
            or not all(_triple(counts, list) for counts in row["script_counts"])
            or not _triple(row["sector_walk_delta"], list)):
        raise Blocked(Result.PROTOCOL)
    return WalkObservation(tuple(map(tuple, row["script_counts"])),
                           tuple(row["sector_walk_delta"]), row["walk_observation_complete"])

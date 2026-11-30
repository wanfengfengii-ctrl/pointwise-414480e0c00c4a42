from dataclasses import dataclass
from itertools import chain

from desks.intervals import pause_intervals
from desks.repository import SEATS
from judging.coverage import WindowCoverage


@dataclass(frozen=True)
class EffectiveTimeRange:
    minimum: int
    maximum: int

    @property
    def exact(self) -> int | None:
        return self.minimum if self.minimum == self.maximum else None


def _union_length(intervals) -> int:
    total = 0
    rightmost = None
    for start, end in sorted(intervals):
        if rightmost is None or start >= rightmost:
            total += end - start
            rightmost = end
        elif end > rightmost:
            total += end - rightmost
            rightmost = end
    return total


def _intersection_length(left, right) -> int:
    total = 0
    i = j = 0
    while i < len(left) and j < len(right):
        left_start, left_end = left[i]
        right_start, right_end = right[j]
        end = min(left_end, right_end)
        total += max(0, end - max(left_start, right_start))
        if left_end == end:
            i += 1
        if right_end == end:
            j += 1
    return total


def effective_time_range(coverage: WindowCoverage) -> EffectiveTimeRange:
    lead, sound = coverage.seats
    known_paused = _union_length(chain(lead.paused, sound.paused))
    known_running = _intersection_length(lead.running, sound.running)
    return EffectiveTimeRange(known_running, coverage.end - coverage.start - known_paused)


def candidate_used_time(candidate, start: int, end: int) -> int:
    """Effective beats used inside [start, end) under one complete paired candidate."""
    paused = []
    for seat in SEATS:
        paused.extend((interval.start, interval.end)
                      for interval in pause_intervals(candidate.seat_actions(seat), end))
    return end - start - _union_length(paused)

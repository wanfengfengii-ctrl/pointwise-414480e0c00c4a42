from dataclasses import dataclass

from desks.delivery import read_delivered_evidence
from desks.evidence import SeatFacts
from desks.repository import SEATS
from rounds.repository import RoundRecord


@dataclass(frozen=True)
class SeatCoverage:
    seat: str
    through: int
    paused: tuple[tuple[int, int], ...]
    running: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class WindowCoverage:
    start: int
    end: int
    seats: tuple[SeatCoverage, SeatCoverage]


def _clip_facts(seat: str, start: int, end: int, facts: SeatFacts | None) -> SeatCoverage:
    if facts is None:
        return SeatCoverage(seat, start, (), ())
    through = min(end, facts.through)
    pauses = []
    running = []
    cursor = start
    for pause in facts.pauses:
        if pause.start >= through:
            break
        if cursor < pause.start:
            running.append((cursor, pause.start))
        cursor = min(through, pause.end)
        pauses.append((pause.start, cursor))
    if cursor < through:
        running.append((cursor, through))
    return SeatCoverage(seat, through, tuple(pauses), tuple(running))


def collect_coverage(connection, record: RoundRecord, received_beat: int) -> WindowCoverage:
    start = record.config.opening_beat
    if not start <= received_beat <= record.current_beat:
        raise ValueError('receipt window is outside its round')
    lead, sound = SEATS
    return WindowCoverage(start, received_beat, (
        _clip_facts(lead, start, received_beat, read_delivered_evidence(connection, record, lead)),
        _clip_facts(sound, start, received_beat, read_delivered_evidence(connection, record, sound)),
    ))

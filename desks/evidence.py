from dataclasses import asdict, dataclass

from desks.intervals import PauseInterval, pause_intervals, terminal_seat_state
from desks.repository import (
    DeskCheckpoint, DeliveredEvidenceRepository, LocalDeskRepository, require_seat,
)
from rounds.config import is_beat, require_identifier
from rounds.repository import RoundRecord


@dataclass(frozen=True)
class SeatFacts:
    round_id: str
    seat: str
    start: int
    through: int
    pauses: tuple[PauseInterval, ...]


def _require_boundary(record: RoundRecord, through: int) -> None:
    if not is_beat(through) or not record.config.opening_beat <= through <= record.current_beat:
        raise ValueError('checkpoint must end at a boundary within the finished portion of this round')


def build_checkpoint(local, record: RoundRecord, seat: str, through: int | None = None) -> DeskCheckpoint:
    require_seat(seat)
    if through is None:
        through = record.current_beat
    _require_boundary(record, through)
    round_id = record.config.round_id
    actions = LocalDeskRepository.list_actions(local, round_id, seat, before=through)
    return DeskCheckpoint(round_id, seat, through, actions)


def confirm_checkpoint_facts(record: RoundRecord, checkpoint: DeskCheckpoint) -> SeatFacts:
    require_seat(checkpoint.seat)
    if checkpoint.round_id != record.config.round_id:
        raise ValueError('checkpoint belongs to another round')
    _require_boundary(record, checkpoint.through)
    start = record.config.opening_beat
    previous = start - 1
    expected_kind = 'pause'
    seen_buttons = set()
    for action in checkpoint.actions:
        require_identifier(action.button_id, 'button_id')
        if action.round_id != checkpoint.round_id or action.seat != checkpoint.seat:
            raise ValueError('action belongs to another round or desk')
        if not is_beat(action.beat) or not previous < action.beat < checkpoint.through:
            raise ValueError('checkpoint actions must be ordered strictly inside the finished prefix')
        if action.kind != expected_kind or action.button_id in seen_buttons:
            raise ValueError('checkpoint actions must alternate and have distinct button IDs')
        seen_buttons.add(action.button_id)
        previous = action.beat
        expected_kind = 'resume' if expected_kind == 'pause' else 'pause'
    return SeatFacts(
        checkpoint.round_id, checkpoint.seat, start, checkpoint.through,
        pause_intervals(checkpoint.actions, checkpoint.through),
    )


def seat_status(local, center, record: RoundRecord, seat: str) -> dict:
    checkpoint = build_checkpoint(local, record, seat)
    facts = confirm_checkpoint_facts(record, checkpoint)
    actions = LocalDeskRepository.list_actions(local, checkpoint.round_id, seat)
    delivered = DeliveredEvidenceRepository.find(center, checkpoint.round_id, seat)
    latest_notice = DeliveredEvidenceRepository.latest_notice(center, checkpoint.round_id, seat)
    return {
        'round_id': checkpoint.round_id,
        'seat': seat,
        'current_beat': record.current_beat,
        'state': terminal_seat_state(actions),
        'actions': [asdict(action) for action in actions],
        'confirmed': {
            'start': facts.start,
            'through': facts.through,
            'pauses': [asdict(interval) for interval in facts.pauses],
        },
        'delivered_through': delivered.through if delivered is not None else None,
        'latest_notice': asdict(latest_notice) if latest_notice is not None else None,
    }

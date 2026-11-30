from dataclasses import dataclass

from desks.repository import DeskAction


@dataclass(frozen=True)
class PauseInterval:
    start: int
    end: int
    pause_button_id: str
    resume_button_id: str | None


def pause_intervals(actions: tuple[DeskAction, ...], through: int) -> tuple[PauseInterval, ...]:
    intervals = []
    pending_pause = None
    for action in actions:
        if action.beat >= through:
            break
        if action.kind == 'pause':
            pending_pause = action
        else:
            intervals.append(PauseInterval(
                pending_pause.beat, action.beat, pending_pause.button_id, action.button_id
            ))
            pending_pause = None
    if pending_pause is not None:
        intervals.append(PauseInterval(pending_pause.beat, through, pending_pause.button_id, None))
    return tuple(intervals)


def terminal_seat_state(actions: tuple[DeskAction, ...]) -> str:
    return 'paused' if actions and actions[-1].kind == 'pause' else 'running'

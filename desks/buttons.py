from desks.repository import ACTION_KINDS, DeskAction, LocalDeskRepository, require_seat
from rounds.clock import InvalidBeat, require_current_beat
from rounds.config import is_beat, require_identifier
from rounds.repository import RoundRecord
from rounds.storage import write_transaction


class ButtonConflict(ValueError):
    pass


class InvalidButtonTransition(ValueError):
    pass


def press_button(connection, record: RoundRecord, seat, button_id, beat, kind) -> DeskAction:
    require_seat(seat)
    require_identifier(button_id, 'button_id')
    if not is_beat(beat):
        raise InvalidBeat('beat must be a nonnegative integer')
    if kind not in ACTION_KINDS:
        raise ValueError('kind must be pause or resume')
    action = DeskAction(record.config.round_id, seat, button_id, beat, kind)
    with write_transaction(connection):
        existing = LocalDeskRepository.find_action(connection, action.round_id, seat, button_id)
        if existing is not None:
            if existing != action:
                raise ButtonConflict('this button ID already identifies another action')
            return existing
        require_current_beat(record, beat)
        last = LocalDeskRepository.last_action(connection, action.round_id, seat)
        if last is not None and last.beat >= beat:
            raise InvalidButtonTransition('this desk already changed state at that beat or later')
        paused = last is not None and last.kind == 'pause'
        if (kind == 'pause') == paused:
            raise InvalidButtonTransition('this action does not change the desk state')
        return LocalDeskRepository.append_action(connection, action)

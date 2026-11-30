from rounds.config import is_beat
from rounds.repository import RoundRecord, RoundRepository


class InvalidBeat(ValueError):
    pass


def advance_beat(connection, round_id: str, beat: int) -> RoundRecord:
    record = RoundRepository.require(connection, round_id)
    if not is_beat(beat) or beat < record.current_beat:
        raise InvalidBeat('the round beat must be a nonnegative integer and cannot move backward')
    if beat == record.current_beat:
        return record
    return RoundRepository.set_beat(connection, round_id, beat)


def require_current_beat(record: RoundRecord, beat: int) -> None:
    if not is_beat(beat) or beat != record.current_beat:
        raise InvalidBeat('a new button action must use the current beat')

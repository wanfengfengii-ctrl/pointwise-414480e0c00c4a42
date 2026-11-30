from rounds.config import validate_round_config
from rounds.repository import RoundRecord, RoundRepository


class RoundConfigConflict(ValueError):
    pass


class IntakeStopped(ValueError):
    pass


def open_round(connection, round_id, opening_beat, limit) -> RoundRecord:
    config = validate_round_config(round_id, opening_beat, limit)
    existing = RoundRepository.find(connection, config.round_id)
    if existing is None:
        return RoundRepository.insert(connection, config)
    if existing.config != config:
        raise RoundConfigConflict('this round already has another configuration')
    return existing


def require_accepting(record: RoundRecord) -> None:
    if not record.accepting:
        raise IntakeStopped('this round has stopped accepting new drafts')


def stop_intake(connection, round_id: str) -> RoundRecord:
    record = RoundRepository.require(connection, round_id)
    if not record.accepting:
        return record
    return RoundRepository.stop_accepting(connection, round_id)

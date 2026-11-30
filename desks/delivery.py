from desks.evidence import SeatFacts, confirm_checkpoint_facts
from desks.repository import ACTION_KINDS, DeskAction, DeskCheckpoint, DeliveredEvidenceRepository, require_seat
from rounds.config import is_beat, require_identifier
from rounds.repository import RoundRecord, RoundRepository


class EvidenceConflict(ValueError):
    pass


def accept_checkpoint(connection, checkpoint: DeskCheckpoint) -> DeskCheckpoint:
    record = RoundRepository.require(connection, checkpoint.round_id)
    confirm_checkpoint_facts(record, checkpoint)
    previous = DeliveredEvidenceRepository.find(connection, checkpoint.round_id, checkpoint.seat)
    if previous is not None:
        shared_boundary = min(checkpoint.through, previous.through)
        incoming = tuple(action for action in checkpoint.actions if action.beat < shared_boundary)
        saved = tuple(action for action in previous.actions if action.beat < shared_boundary)
        if incoming != saved:
            raise EvidenceConflict('report conflicts with the confirmed desk history')
        if checkpoint.through <= previous.through:
            return previous
    DeliveredEvidenceRepository.save(connection, checkpoint)
    return checkpoint


def read_delivered_evidence(connection, record: RoundRecord, seat: str) -> SeatFacts | None:
    require_seat(seat)
    checkpoint = DeliveredEvidenceRepository.find(connection, record.config.round_id, seat)
    if checkpoint is None:
        return None
    return confirm_checkpoint_facts(record, checkpoint)


def accept_notice(connection, notice: DeskAction) -> DeskAction:
    record = RoundRepository.require(connection, notice.round_id)
    require_seat(notice.seat)
    require_identifier(notice.button_id, 'button_id')
    if (not is_beat(notice.beat) or not record.config.opening_beat <= notice.beat <= record.current_beat
            or notice.kind not in ACTION_KINDS):
        raise ValueError('invalid desk notice')
    previous = DeliveredEvidenceRepository.find_notice(connection, notice.round_id, notice.seat, notice.button_id)
    if previous is not None:
        if previous != notice:
            raise EvidenceConflict('notice ID has already been used with other parameters')
        return previous
    DeliveredEvidenceRepository.save_notice(connection, notice)
    return notice

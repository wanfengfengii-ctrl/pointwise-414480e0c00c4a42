from closing.repository import BookRepository
from desks.delivery import accept_checkpoint
from desks.evidence import confirm_checkpoint_facts
from desks.repository import (
    ACTION_KINDS, DeskAction, DeskCheckpoint, DeliveredEvidenceRepository, SEATS, require_seat,
)
from intake.repository import SubmissionRepository
from paired.repository import PairedBundle, PairedBundleRepository, PairedCandidate
from rounds.config import is_beat, require_identifier
from rounds.repository import RoundRepository
from rounds.storage import write_transaction


# The service publishes one verification policy for every bundle.  Under
# 'single_seat' one full-boundary late report narrows the valid candidates;
# 'both_seats' would wait for full-boundary reports from both desks.
POLICY = 'single_seat'


class UnknownBundle(LookupError):
    pass


class PairedEvidenceConflict(ValueError):
    pass


def _parse_actions(record, seat: str, through, raw_actions) -> tuple[DeskAction, ...]:
    if not isinstance(raw_actions, list):
        raise ValueError('seat actions must be a list')
    actions = []
    for raw in raw_actions:
        if not isinstance(raw, dict) or set(raw) != {'button_id', 'beat', 'kind'}:
            raise ValueError('each action must supply button_id, beat and kind')
        require_identifier(raw['button_id'], 'button_id')
        if not is_beat(raw['beat']):
            raise ValueError('action beat must be a nonnegative integer')
        if raw['kind'] not in ACTION_KINDS:
            raise ValueError('kind must be pause or resume')
        actions.append(DeskAction(record.config.round_id, seat, raw['button_id'], raw['beat'], raw['kind']))
    actions = tuple(actions)
    confirm_checkpoint_facts(record, DeskCheckpoint(record.config.round_id, seat, through, actions))
    return actions


def _parse_bundle(record, bundle_id, through, candidates) -> PairedBundle:
    require_identifier(bundle_id, 'bundle_id')
    if not is_beat(through):
        raise ValueError('through must be a nonnegative integer beat')
    if not isinstance(candidates, list) or len(candidates) != 2:
        raise ValueError('candidates must list exactly two restorations')
    parsed = []
    seen_ids = set()
    for raw in candidates:
        if not isinstance(raw, dict) or set(raw) != {'candidate_id', 'lead', 'sound'}:
            raise ValueError('each candidate must supply candidate_id, lead and sound')
        candidate_id = require_identifier(raw['candidate_id'], 'candidate_id')
        if candidate_id in seen_ids:
            raise ValueError('candidate IDs must be distinct')
        seen_ids.add(candidate_id)
        parsed.append(PairedCandidate(
            candidate_id,
            _parse_actions(record, 'lead', through, raw['lead']),
            _parse_actions(record, 'sound', through, raw['sound']),
        ))
    return PairedBundle(record.config.round_id, bundle_id, through, tuple(parsed))


def _seat_evidence(connection, round_id: str) -> dict:
    return {seat: DeliveredEvidenceRepository.find(connection, round_id, seat) for seat in SEATS}


def _candidate_compatible(candidate: PairedCandidate, evidence: dict, through: int) -> bool:
    for seat in SEATS:
        checkpoint = evidence.get(seat)
        if checkpoint is None:
            continue
        shared = min(checkpoint.through, through)
        expected = tuple(action for action in candidate.seat_actions(seat) if action.beat < shared)
        actual = tuple(action for action in checkpoint.actions if action.beat < shared)
        if expected != actual:
            return False
    return True


def _reaches_bundle_boundary(bundle: PairedBundle, evidence: dict, seat: str) -> bool:
    checkpoint = evidence.get(seat)
    return checkpoint is not None and checkpoint.through >= bundle.through


def _narrowing_active(bundle: PairedBundle, evidence: dict) -> bool:
    reached = [_reaches_bundle_boundary(bundle, evidence, seat) for seat in SEATS]
    return any(reached) if POLICY == 'single_seat' else all(reached)


def _valid_candidates(bundle: PairedBundle, evidence: dict) -> tuple[PairedCandidate, ...]:
    if not _narrowing_active(bundle, evidence):
        return bundle.candidates
    return tuple(candidate for candidate in bundle.candidates
                 if _candidate_compatible(candidate, evidence, bundle.through))


def current_valid_candidates(connection, bundle: PairedBundle) -> tuple[PairedCandidate, ...]:
    return _valid_candidates(bundle, _seat_evidence(connection, bundle.round_id))


def _awaiting_seats(bundle: PairedBundle, evidence: dict) -> list:
    if POLICY == 'single_seat':
        return []
    return [seat for seat in SEATS if not _reaches_bundle_boundary(bundle, evidence, seat)]


def _registration_view(bundle: PairedBundle) -> dict:
    return {
        'round_id': bundle.round_id,
        'bundle_id': bundle.bundle_id,
        'through': bundle.through,
        'policy': POLICY,
        'candidate_ids': [candidate.candidate_id for candidate in bundle.candidates],
    }


def _bundle_view(connection, bundle: PairedBundle) -> dict:
    evidence = _seat_evidence(connection, bundle.round_id)
    view = _registration_view(bundle)
    view['candidate_ids'] = [candidate.candidate_id for candidate in _valid_candidates(bundle, evidence)]
    view['awaiting_seats'] = _awaiting_seats(bundle, evidence)
    return view


def require_bundle(connection, round_id: str) -> PairedBundle:
    bundle = PairedBundleRepository.find(connection, round_id)
    if bundle is None:
        raise UnknownBundle(f'round {round_id} has no paired evidence bundle')
    return bundle


def register_bundle(connection, round_id: str, bundle_id, through, candidates) -> dict:
    with write_transaction(connection):
        record = RoundRepository.require(connection, round_id)
        existing = PairedBundleRepository.find(connection, round_id)
        if (existing is None and (record.accepting
                                  or BookRepository.find_by_round(connection, round_id) is not None)):
            raise PairedEvidenceConflict('paired evidence requires a stopped round that is not yet sealed')
        bundle = _parse_bundle(record, bundle_id, through, candidates)
        if existing is not None:
            if bundle == existing:
                return _registration_view(existing)
            raise PairedEvidenceConflict('this round already keeps another paired evidence bundle')
        if through != record.current_beat:
            raise ValueError('through must equal the current beat at registration')
        deadlines = [submission.received_beat
                     for submission in SubmissionRepository.list_for_round(connection, round_id)]
        if deadlines and through < max(deadlines):
            raise ValueError('through must reach the deadline of every original draft')
        evidence = _seat_evidence(connection, round_id)
        if not all(_candidate_compatible(candidate, evidence, through) for candidate in bundle.candidates):
            raise PairedEvidenceConflict('a candidate conflicts with the confirmed desk history')
        PairedBundleRepository.insert(connection, bundle)
        return _registration_view(bundle)


def bundle_status(connection, round_id: str) -> dict:
    RoundRepository.require(connection, round_id)
    return _bundle_view(connection, require_bundle(connection, round_id))


def accept_seat_report(connection, round_id: str, seat, through, actions) -> dict:
    require_seat(seat)
    with write_transaction(connection):
        record = RoundRepository.require(connection, round_id)
        bundle = require_bundle(connection, round_id)
        if BookRepository.find_by_round(connection, round_id) is not None:
            raise PairedEvidenceConflict('this round is already sealed')
        checkpoint = DeskCheckpoint(
            record.config.round_id, seat, through, _parse_actions(record, seat, through, actions))
        current = _valid_candidates(bundle, _seat_evidence(connection, round_id))
        accept_checkpoint(connection, checkpoint)
        evidence = _seat_evidence(connection, round_id)
        if not any(_candidate_compatible(candidate, evidence, bundle.through) for candidate in current):
            raise PairedEvidenceConflict(
                'no current candidate supports this report together with the accepted evidence')
        return _bundle_view(connection, bundle)

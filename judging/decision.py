from decimal import Decimal

from intake.repository import Submission
from judging.coverage import collect_coverage
from judging.receipts import issue_first_receipt
from judging.repository import JudgmentRecord, JudgmentRepository, PairedEvidenceRef
from judging.timing import EffectiveTimeRange, candidate_used_time, effective_time_range
from paired.evidence import current_valid_candidates
from paired.repository import PairedBundleRepository
from rounds.repository import RoundRecord


def classify_time_range(bounds: EffectiveTimeRange, limit: Decimal) -> str:
    if bounds.maximum <= limit:
        return 'on_time'
    if bounds.minimum > limit:
        return 'late'
    return 'pending'


def _decide_with_bundle(connection, record: RoundRecord, submission: Submission,
                        existing: JudgmentRecord, bundle) -> JudgmentRecord:
    candidates = current_valid_candidates(connection, bundle)
    times = [candidate_used_time(candidate, record.config.opening_beat, submission.received_beat)
             for candidate in candidates]
    bounds = EffectiveTimeRange(min(times), max(times))
    status = classify_time_range(bounds, record.config.limit)
    if status == 'pending':
        return existing
    paired = PairedEvidenceRef(
        bundle.bundle_id, tuple(candidate.candidate_id for candidate in candidates))
    return issue_first_receipt(
        connection, submission.request.submission_id, submission.received_beat, status,
        bounds.minimum, bounds.maximum, paired)


def decide_submission(connection, record: RoundRecord, submission: Submission) -> JudgmentRecord:
    submission_id = submission.request.submission_id
    received_beat = submission.received_beat
    existing = JudgmentRepository.ensure_pending(connection, submission_id, received_beat)
    if existing.receipt is not None:
        return existing
    bundle = PairedBundleRepository.find(connection, record.config.round_id)
    if bundle is not None:
        return _decide_with_bundle(connection, record, submission, existing, bundle)
    coverage = collect_coverage(connection, record, received_beat)
    bounds = effective_time_range(coverage)
    status = classify_time_range(bounds, record.config.limit)
    if status == 'pending':
        return existing
    return issue_first_receipt(connection, submission_id, received_beat, status, bounds.minimum, bounds.maximum)

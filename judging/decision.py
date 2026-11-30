from decimal import Decimal

from intake.repository import Submission
from judging.coverage import collect_coverage
from judging.receipts import issue_first_receipt
from judging.repository import JudgmentRecord, JudgmentRepository
from judging.timing import EffectiveTimeRange, effective_time_range
from rounds.repository import RoundRecord


def classify_time_range(bounds: EffectiveTimeRange, limit: Decimal) -> str:
    if bounds.maximum <= limit:
        return 'on_time'
    if bounds.minimum > limit:
        return 'late'
    return 'pending'


def decide_submission(connection, record: RoundRecord, submission: Submission) -> JudgmentRecord:
    submission_id = submission.request.submission_id
    received_beat = submission.received_beat
    existing = JudgmentRepository.ensure_pending(connection, submission_id, received_beat)
    if existing.receipt is not None:
        return existing
    coverage = collect_coverage(connection, record, received_beat)
    bounds = effective_time_range(coverage)
    status = classify_time_range(bounds, record.config.limit)
    if status == 'pending':
        return existing
    return issue_first_receipt(connection, submission_id, received_beat, status, bounds.minimum, bounds.maximum)

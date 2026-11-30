from dataclasses import dataclass

from intake.repository import Submission, SubmissionRepository
from judging.receipts import find_first_receipt
from judging.repository import FirstReceipt


@dataclass(frozen=True)
class ClosingEligibility:
    pending_ids: tuple[str, ...]
    formal: tuple[tuple[Submission, FirstReceipt], ...]


def collect_closing_entries(connection, round_id: str) -> ClosingEligibility:
    pending = []
    formal = []
    for submission in SubmissionRepository.list_for_round(connection, round_id):
        submission_id = submission.request.submission_id
        receipt = find_first_receipt(connection, submission_id)
        if receipt is None:
            pending.append(submission_id)
        else:
            formal.append((submission, receipt))
    return ClosingEligibility(tuple(pending), tuple(formal))

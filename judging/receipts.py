from intake.requests import UnknownSubmission
from judging.repository import FirstReceipt, JudgmentRecord, JudgmentRepository, receipt_view
from rounds.config import require_identifier


def issue_first_receipt(connection, submission_id, received_beat, status, minimum, maximum,
                        paired=None) -> JudgmentRecord:
    receipt = FirstReceipt(
        f'receipt-{submission_id}', submission_id, received_beat, status, minimum, maximum, paired)
    return JudgmentRepository.store_first_receipt(connection, receipt)


def judgment_status(connection, submission_id: str) -> JudgmentRecord:
    require_identifier(submission_id, 'submission_id')
    record = JudgmentRepository.find(connection, submission_id)
    if record is None:
        raise UnknownSubmission(f'unknown submission {submission_id}')
    return record


def find_first_receipt(connection, submission_id: str) -> FirstReceipt | None:
    record = JudgmentRepository.find(connection, submission_id)
    return None if record is None else record.receipt


def judgment_view(record: JudgmentRecord) -> dict:
    response = {
        'submission_id': record.submission_id,
        'received_beat': record.received_beat,
        'status': record.status,
    }
    if record.receipt is not None:
        response['receipt'] = receipt_view(record.receipt)
    return response

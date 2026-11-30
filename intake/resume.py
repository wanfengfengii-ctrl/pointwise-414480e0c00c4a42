from intake.repository import Submission, SubmissionRepository
from intake.requests import SubmissionRequest, UnknownSubmission, require_same_request, validate_submission_request
from judging.decision import decide_submission
from judging.receipts import judgment_status
from judging.repository import JudgmentRecord, JudgmentRepository
from rounds.repository import RoundRepository
from rounds.storage import write_transaction


def continue_submission(connection, submission: Submission, refresh_evidence) -> JudgmentRecord:
    submission_id = submission.request.submission_id
    existing = JudgmentRepository.find(connection, submission_id)
    if existing is not None and existing.receipt is not None:
        return existing
    record = RoundRepository.require(connection, submission.request.round_id)
    refresh_evidence(connection, record, submission.received_beat)
    return decide_submission(connection, record, submission)


def resume_draft(connection, request: SubmissionRequest, refresh_evidence) -> JudgmentRecord:
    validate_submission_request(request)
    with write_transaction(connection):
        submission = SubmissionRepository.find(connection, request.submission_id)
        if submission is None:
            raise UnknownSubmission(f'unknown submission {request.submission_id}')
        require_same_request(submission.request, request)
        return continue_submission(connection, submission, refresh_evidence)

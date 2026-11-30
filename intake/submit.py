from intake.repository import SubmissionRepository
from intake.requests import SubmissionRequest, require_same_request, validate_submission_request
from intake.resume import continue_submission
from rounds.lifecycle import require_accepting
from rounds.repository import RoundRepository
from rounds.storage import write_transaction


def submit_draft(connection, request: SubmissionRequest, refresh_evidence):
    validate_submission_request(request)
    with write_transaction(connection):
        submission = SubmissionRepository.find(connection, request.submission_id)
        if submission is None:
            record = RoundRepository.require(connection, request.round_id)
            require_accepting(record)
            submission = SubmissionRepository.insert(connection, request, record.current_beat)
        else:
            require_same_request(submission.request, request)
        return continue_submission(connection, submission, refresh_evidence)

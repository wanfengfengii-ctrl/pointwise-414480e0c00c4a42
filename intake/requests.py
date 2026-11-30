from dataclasses import dataclass

from rounds.config import require_identifier


@dataclass(frozen=True)
class SubmissionRequest:
    round_id: str
    submission_id: str
    manuscript_id: str


class SubmissionConflict(ValueError):
    pass


class UnknownSubmission(LookupError):
    pass


def validate_submission_request(request: SubmissionRequest) -> SubmissionRequest:
    require_identifier(request.round_id, 'round_id')
    require_identifier(request.submission_id, 'submission_id')
    require_identifier(request.manuscript_id, 'manuscript_id')
    return request


def require_same_request(original: SubmissionRequest, incoming: SubmissionRequest) -> None:
    if original != incoming:
        raise SubmissionConflict('this submission ID already identifies another request')

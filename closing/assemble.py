from closing.eligibility import ClosingEligibility
from closing.repository import BookEntry, BookRecord


def assemble_book(round_id: str, eligibility: ClosingEligibility) -> BookRecord:
    if eligibility.pending_ids:
        raise ValueError('the book still has unsettled submissions')
    entries = []
    for submission, receipt in eligibility.formal:
        request = submission.request
        if (request.round_id != round_id or receipt.submission_id != request.submission_id
                or receipt.received_beat != submission.received_beat):
            raise ValueError('the receipt does not match this intake record')
        entries.append(BookEntry(request.submission_id, request.manuscript_id, submission.received_beat, receipt))
    return BookRecord(f'book-{round_id}', round_id, tuple(entries))

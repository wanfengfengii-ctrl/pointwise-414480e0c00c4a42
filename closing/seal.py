from closing.assemble import assemble_book
from closing.eligibility import collect_closing_entries
from closing.repository import BookRepository, book_view
from rounds.lifecycle import stop_intake
from rounds.storage import write_transaction


def seal_round(connection, round_id: str) -> dict:
    with write_transaction(connection):
        stop_intake(connection, round_id)
        previous = BookRepository.find_by_round(connection, round_id)
        if previous is not None:
            return book_view(previous)
        eligibility = collect_closing_entries(connection, round_id)
        if eligibility.pending_ids:
            return {'round_id': round_id, 'status': 'pending', 'pending_ids': list(eligibility.pending_ids)}
        book = assemble_book(round_id, eligibility)
        return book_view(BookRepository.insert(connection, book))

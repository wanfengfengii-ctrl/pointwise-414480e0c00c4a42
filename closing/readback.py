from closing.repository import BookRecord, BookRepository
from rounds.config import require_identifier


class UnknownBook(LookupError):
    pass


def read_book(connection, book_id: str) -> BookRecord:
    require_identifier(book_id, 'book_id')
    book = BookRepository.find_by_id(connection, book_id)
    if book is None:
        raise UnknownBook(f'unknown book {book_id}')
    return book

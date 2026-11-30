from dataclasses import dataclass
import json

from judging.repository import FirstReceipt, receipt_from_fields, receipt_view


@dataclass(frozen=True)
class BookEntry:
    submission_id: str
    manuscript_id: str
    received_beat: int
    receipt: FirstReceipt


@dataclass(frozen=True)
class BookRecord:
    book_id: str
    round_id: str
    entries: tuple[BookEntry, ...]


def _entry_fields(entry: BookEntry) -> dict:
    return {
        'submission_id': entry.submission_id,
        'manuscript_id': entry.manuscript_id,
        'received_beat': entry.received_beat,
        'receipt': receipt_view(entry.receipt),
    }


def _book_from_row(row) -> BookRecord | None:
    if row is None:
        return None
    entries = []
    for entry in json.loads(row['entries']):
        receipt = receipt_from_fields(entry['receipt'])
        entries.append(BookEntry(entry['submission_id'], entry['manuscript_id'], entry['received_beat'], receipt))
    return BookRecord(row['book_id'], row['round_id'], tuple(entries))


class BookRepository:
    @staticmethod
    def initialize(connection) -> None:
        connection.execute('''
            CREATE TABLE IF NOT EXISTS books (
                book_id TEXT PRIMARY KEY NOT NULL,
                round_id TEXT UNIQUE NOT NULL REFERENCES rounds (round_id),
                entries TEXT NOT NULL
            )
        ''')

    @staticmethod
    def find_by_round(connection, round_id: str) -> BookRecord | None:
        row = connection.execute('SELECT * FROM books WHERE round_id = ?', (round_id,)).fetchone()
        return _book_from_row(row)

    @staticmethod
    def find_by_id(connection, book_id: str) -> BookRecord | None:
        row = connection.execute('SELECT * FROM books WHERE book_id = ?', (book_id,)).fetchone()
        return _book_from_row(row)

    @staticmethod
    def insert(connection, book: BookRecord) -> BookRecord:
        entries = json.dumps([_entry_fields(entry) for entry in book.entries], ensure_ascii=False)
        connection.execute('''
            INSERT INTO books (book_id, round_id, entries) VALUES (?, ?, ?)
        ''', (book.book_id, book.round_id, entries))
        return book


def book_view(book: BookRecord) -> dict:
    return {
        'book_id': book.book_id,
        'round_id': book.round_id,
        'entries': [_entry_fields(entry) for entry in book.entries],
    }

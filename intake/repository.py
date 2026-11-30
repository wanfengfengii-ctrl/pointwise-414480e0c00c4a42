from dataclasses import dataclass

from intake.requests import SubmissionRequest


@dataclass(frozen=True)
class Submission:
    request: SubmissionRequest
    received_beat: int
    sequence: int


def _submission_from_row(row) -> Submission:
    request = SubmissionRequest(row['round_id'], row['submission_id'], row['manuscript_id'])
    return Submission(request, int(row['received_beat']), row['sequence'])


class SubmissionRepository:
    @staticmethod
    def initialize(connection) -> None:
        connection.execute('''
            CREATE TABLE IF NOT EXISTS submissions (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                submission_id TEXT UNIQUE NOT NULL,
                round_id TEXT NOT NULL REFERENCES rounds (round_id),
                manuscript_id TEXT NOT NULL,
                received_beat TEXT NOT NULL
            )
        ''')
        connection.execute('''
            CREATE INDEX IF NOT EXISTS submission_round_order ON submissions (round_id, sequence)
        ''')

    @staticmethod
    def find(connection, submission_id: str) -> Submission | None:
        row = connection.execute('''
            SELECT * FROM submissions WHERE submission_id = ?
        ''', (submission_id,)).fetchone()
        return None if row is None else _submission_from_row(row)

    @staticmethod
    def insert(connection, request: SubmissionRequest, received_beat: int) -> Submission:
        cursor = connection.execute('''
            INSERT INTO submissions (submission_id, round_id, manuscript_id, received_beat)
            VALUES (?, ?, ?, ?)
        ''', (request.submission_id, request.round_id, request.manuscript_id, str(received_beat)))
        return Submission(request, received_beat, cursor.lastrowid)

    @staticmethod
    def list_for_round(connection, round_id: str) -> tuple[Submission, ...]:
        rows = connection.execute('''
            SELECT * FROM submissions WHERE round_id = ? ORDER BY sequence
        ''', (round_id,))
        return tuple(_submission_from_row(row) for row in rows)

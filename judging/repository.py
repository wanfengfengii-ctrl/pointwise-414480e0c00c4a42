from dataclasses import dataclass


@dataclass(frozen=True)
class FirstReceipt:
    receipt_id: str
    submission_id: str
    received_beat: int
    status: str
    minimum_beats: int
    maximum_beats: int


@dataclass(frozen=True)
class JudgmentRecord:
    submission_id: str
    received_beat: int
    receipt: FirstReceipt | None

    @property
    def status(self) -> str:
        return 'pending' if self.receipt is None else self.receipt.status


class JudgmentRepository:
    @staticmethod
    def initialize(connection) -> None:
        connection.execute('''
            CREATE TABLE IF NOT EXISTS judgments (
                submission_id TEXT PRIMARY KEY NOT NULL REFERENCES submissions (submission_id),
                received_beat TEXT NOT NULL,
                receipt_id TEXT UNIQUE,
                status TEXT CHECK (status IN ('on_time', 'late')),
                minimum_beats TEXT,
                maximum_beats TEXT,
                CHECK (
                    (receipt_id IS NULL AND status IS NULL AND minimum_beats IS NULL AND maximum_beats IS NULL)
                    OR
                    (receipt_id IS NOT NULL AND status IS NOT NULL
                     AND minimum_beats IS NOT NULL AND maximum_beats IS NOT NULL)
                )
            )
        ''')

    @staticmethod
    def find(connection, submission_id: str) -> JudgmentRecord | None:
        row = connection.execute('''
            SELECT * FROM judgments WHERE submission_id = ?
        ''', (submission_id,)).fetchone()
        if row is None:
            return None
        received_beat = int(row['received_beat'])
        receipt = None
        if row['receipt_id'] is not None:
            receipt = FirstReceipt(
                row['receipt_id'], submission_id, received_beat, row['status'],
                int(row['minimum_beats']), int(row['maximum_beats']),
            )
        return JudgmentRecord(submission_id, received_beat, receipt)

    @staticmethod
    def ensure_pending(connection, submission_id: str, received_beat: int) -> JudgmentRecord:
        connection.execute('''
            INSERT INTO judgments (submission_id, received_beat) VALUES (?, ?)
            ON CONFLICT (submission_id) DO NOTHING
        ''', (submission_id, str(received_beat)))
        record = JudgmentRepository.find(connection, submission_id)
        if record.received_beat != received_beat:
            raise ValueError('judgment must use the original receipt window')
        return record

    @staticmethod
    def store_first_receipt(connection, receipt: FirstReceipt) -> JudgmentRecord:
        existing = JudgmentRepository.ensure_pending(connection, receipt.submission_id, receipt.received_beat)
        if existing.receipt is not None:
            return existing
        connection.execute('''
            UPDATE judgments SET receipt_id = ?, status = ?, minimum_beats = ?, maximum_beats = ?
            WHERE submission_id = ? AND receipt_id IS NULL
        ''', (
            receipt.receipt_id, receipt.status, str(receipt.minimum_beats), str(receipt.maximum_beats),
            receipt.submission_id,
        ))
        return JudgmentRepository.find(connection, receipt.submission_id)

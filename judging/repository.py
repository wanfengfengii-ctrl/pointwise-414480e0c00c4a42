from dataclasses import asdict, dataclass
import json


@dataclass(frozen=True)
class PairedEvidenceRef:
    bundle_id: str
    candidate_ids: tuple[str, ...]


@dataclass(frozen=True)
class FirstReceipt:
    receipt_id: str
    submission_id: str
    received_beat: int
    status: str
    minimum_beats: int
    maximum_beats: int
    paired_evidence: PairedEvidenceRef | None = None


@dataclass(frozen=True)
class JudgmentRecord:
    submission_id: str
    received_beat: int
    receipt: FirstReceipt | None

    @property
    def status(self) -> str:
        return 'pending' if self.receipt is None else self.receipt.status


def receipt_view(receipt: FirstReceipt) -> dict:
    view = asdict(receipt)
    if receipt.paired_evidence is None:
        del view['paired_evidence']
    return view


def receipt_from_fields(fields) -> FirstReceipt:
    paired = fields.get('paired_evidence')
    ref = None
    if paired is not None:
        ref = PairedEvidenceRef(paired['bundle_id'], tuple(paired['candidate_ids']))
    return FirstReceipt(
        fields['receipt_id'], fields['submission_id'], int(fields['received_beat']),
        fields['status'], int(fields['minimum_beats']), int(fields['maximum_beats']), ref,
    )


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
        connection.execute('''
            CREATE TABLE IF NOT EXISTS paired_receipts (
                submission_id TEXT PRIMARY KEY NOT NULL REFERENCES submissions (submission_id),
                bundle_id TEXT NOT NULL,
                candidate_ids TEXT NOT NULL
            )
        ''')

    @staticmethod
    def _find_paired_ref(connection, submission_id: str) -> PairedEvidenceRef | None:
        row = connection.execute('''
            SELECT bundle_id, candidate_ids FROM paired_receipts WHERE submission_id = ?
        ''', (submission_id,)).fetchone()
        if row is None:
            return None
        return PairedEvidenceRef(row['bundle_id'], tuple(json.loads(row['candidate_ids'])))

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
                JudgmentRepository._find_paired_ref(connection, submission_id),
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
        cursor = connection.execute('''
            UPDATE judgments SET receipt_id = ?, status = ?, minimum_beats = ?, maximum_beats = ?
            WHERE submission_id = ? AND receipt_id IS NULL
        ''', (
            receipt.receipt_id, receipt.status, str(receipt.minimum_beats), str(receipt.maximum_beats),
            receipt.submission_id,
        ))
        if cursor.rowcount and receipt.paired_evidence is not None:
            connection.execute('''
                INSERT INTO paired_receipts (submission_id, bundle_id, candidate_ids) VALUES (?, ?, ?)
            ''', (
                receipt.submission_id, receipt.paired_evidence.bundle_id,
                json.dumps(list(receipt.paired_evidence.candidate_ids), ensure_ascii=False),
            ))
        return JudgmentRepository.find(connection, receipt.submission_id)

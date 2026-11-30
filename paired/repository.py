from dataclasses import asdict, dataclass
import json

from desks.repository import DeskAction


@dataclass(frozen=True)
class PairedCandidate:
    candidate_id: str
    lead: tuple[DeskAction, ...]
    sound: tuple[DeskAction, ...]

    def seat_actions(self, seat: str) -> tuple[DeskAction, ...]:
        return getattr(self, seat)


@dataclass(frozen=True)
class PairedBundle:
    round_id: str
    bundle_id: str
    through: int
    candidates: tuple[PairedCandidate, ...]


def _candidate_from_fields(fields) -> PairedCandidate:
    lead = tuple(DeskAction(**action) for action in fields['lead'])
    sound = tuple(DeskAction(**action) for action in fields['sound'])
    return PairedCandidate(fields['candidate_id'], lead, sound)


def _candidate_fields(candidate: PairedCandidate) -> dict:
    return {
        'candidate_id': candidate.candidate_id,
        'lead': [asdict(action) for action in candidate.lead],
        'sound': [asdict(action) for action in candidate.sound],
    }


class PairedBundleRepository:
    @staticmethod
    def initialize(connection) -> None:
        connection.execute('''
            CREATE TABLE IF NOT EXISTS paired_bundles (
                round_id TEXT PRIMARY KEY NOT NULL REFERENCES rounds (round_id),
                bundle_id TEXT NOT NULL,
                through_beat TEXT NOT NULL,
                candidates TEXT NOT NULL
            )
        ''')

    @staticmethod
    def find(connection, round_id: str) -> PairedBundle | None:
        row = connection.execute(
            'SELECT * FROM paired_bundles WHERE round_id = ?', (round_id,)).fetchone()
        if row is None:
            return None
        candidates = tuple(_candidate_from_fields(fields) for fields in json.loads(row['candidates']))
        return PairedBundle(row['round_id'], row['bundle_id'], int(row['through_beat']), candidates)

    @staticmethod
    def insert(connection, bundle: PairedBundle) -> PairedBundle:
        candidates = json.dumps([_candidate_fields(candidate) for candidate in bundle.candidates],
                                ensure_ascii=False)
        connection.execute('''
            INSERT INTO paired_bundles (round_id, bundle_id, through_beat, candidates)
            VALUES (?, ?, ?, ?)
        ''', (bundle.round_id, bundle.bundle_id, str(bundle.through), candidates))
        return bundle

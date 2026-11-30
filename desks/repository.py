from dataclasses import asdict, dataclass
import json


SEATS = ('lead', 'sound')
ACTION_KINDS = ('pause', 'resume')


class UnknownSeat(LookupError):
    pass


def require_seat(seat: str) -> None:
    if seat not in SEATS:
        raise UnknownSeat('unknown desk')


@dataclass(frozen=True)
class DeskAction:
    round_id: str
    seat: str
    button_id: str
    beat: int
    kind: str


@dataclass(frozen=True)
class DeskCheckpoint:
    round_id: str
    seat: str
    through: int
    actions: tuple[DeskAction, ...]


def _action_from_row(row) -> DeskAction | None:
    if row is None:
        return None
    return DeskAction(row['round_id'], row['seat'], row['button_id'], int(row['beat']), row['kind'])


class LocalDeskRepository:
    @staticmethod
    def initialize(connection) -> None:
        connection.execute('''
            CREATE TABLE IF NOT EXISTS desk_actions (
                round_id TEXT NOT NULL,
                seat TEXT NOT NULL CHECK (seat IN ('lead', 'sound')),
                button_id TEXT NOT NULL,
                beat TEXT NOT NULL,
                kind TEXT NOT NULL CHECK (kind IN ('pause', 'resume')),
                PRIMARY KEY (round_id, seat, button_id),
                UNIQUE (round_id, seat, beat)
            )
        ''')
        connection.execute('''
            CREATE INDEX IF NOT EXISTS desk_action_order
            ON desk_actions (round_id, seat, length(beat), beat)
        ''')

    @staticmethod
    def find_action(connection, round_id: str, seat: str, button_id: str) -> DeskAction | None:
        row = connection.execute('''
            SELECT * FROM desk_actions WHERE round_id = ? AND seat = ? AND button_id = ?
        ''', (round_id, seat, button_id)).fetchone()
        return _action_from_row(row)

    @staticmethod
    def list_actions(connection, round_id: str, seat: str, before: int | None = None) -> tuple[DeskAction, ...]:
        query = 'SELECT * FROM desk_actions WHERE round_id = ? AND seat = ?'
        parameters = (round_id, seat)
        if before is not None:
            boundary = str(before)
            query += ' AND (length(beat), beat) < (?, ?)'
            parameters += (len(boundary), boundary)
        rows = connection.execute(query + ' ORDER BY length(beat), beat', parameters)
        return tuple(_action_from_row(row) for row in rows)

    @staticmethod
    def last_action(connection, round_id: str, seat: str) -> DeskAction | None:
        row = connection.execute('''
            SELECT * FROM desk_actions WHERE round_id = ? AND seat = ?
            ORDER BY length(beat) DESC, beat DESC LIMIT 1
        ''', (round_id, seat)).fetchone()
        return _action_from_row(row)

    @staticmethod
    def append_action(connection, action: DeskAction) -> DeskAction:
        connection.execute('''
            INSERT INTO desk_actions (round_id, seat, button_id, beat, kind) VALUES (?, ?, ?, ?, ?)
        ''', (action.round_id, action.seat, action.button_id, str(action.beat), action.kind))
        return action


class DeliveredEvidenceRepository:
    @staticmethod
    def initialize(connection) -> None:
        connection.execute('''
            CREATE TABLE IF NOT EXISTS desk_checkpoints (
                round_id TEXT NOT NULL REFERENCES rounds (round_id),
                seat TEXT NOT NULL,
                through_beat TEXT NOT NULL,
                actions TEXT NOT NULL,
                PRIMARY KEY (round_id, seat)
            )
        ''')
        connection.execute('''
            CREATE TABLE IF NOT EXISTS desk_notices (
                round_id TEXT NOT NULL REFERENCES rounds (round_id),
                seat TEXT NOT NULL,
                button_id TEXT NOT NULL,
                beat TEXT NOT NULL,
                kind TEXT NOT NULL,
                PRIMARY KEY (round_id, seat, button_id)
            )
        ''')

    @staticmethod
    def find(connection, round_id: str, seat: str) -> DeskCheckpoint | None:
        row = connection.execute('''
            SELECT through_beat, actions FROM desk_checkpoints WHERE round_id = ? AND seat = ?
        ''', (round_id, seat)).fetchone()
        if row is None:
            return None
        actions = tuple(DeskAction(**fields) for fields in json.loads(row['actions']))
        return DeskCheckpoint(round_id, seat, int(row['through_beat']), actions)

    @staticmethod
    def save(connection, checkpoint: DeskCheckpoint) -> None:
        actions = json.dumps([asdict(action) for action in checkpoint.actions], ensure_ascii=False)
        connection.execute('''
            INSERT INTO desk_checkpoints (round_id, seat, through_beat, actions) VALUES (?, ?, ?, ?)
            ON CONFLICT (round_id, seat) DO UPDATE SET
                through_beat = excluded.through_beat, actions = excluded.actions
        ''', (checkpoint.round_id, checkpoint.seat, str(checkpoint.through), actions))

    @staticmethod
    def find_notice(connection, round_id: str, seat: str, button_id: str) -> DeskAction | None:
        row = connection.execute('''
            SELECT * FROM desk_notices WHERE round_id = ? AND seat = ? AND button_id = ?
        ''', (round_id, seat, button_id)).fetchone()
        return _action_from_row(row)

    @staticmethod
    def save_notice(connection, notice: DeskAction) -> None:
        connection.execute('''
            INSERT INTO desk_notices (round_id, seat, button_id, beat, kind) VALUES (?, ?, ?, ?, ?)
        ''', (notice.round_id, notice.seat, notice.button_id, str(notice.beat), notice.kind))

    @staticmethod
    def latest_notice(connection, round_id: str, seat: str) -> DeskAction | None:
        row = connection.execute('''
            SELECT * FROM desk_notices WHERE round_id = ? AND seat = ?
            ORDER BY length(beat) DESC, beat DESC, button_id LIMIT 1
        ''', (round_id, seat)).fetchone()
        return _action_from_row(row)

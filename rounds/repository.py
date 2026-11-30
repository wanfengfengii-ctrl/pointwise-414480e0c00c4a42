from dataclasses import dataclass
from decimal import Decimal

from rounds.config import RoundConfig, require_identifier


class UnknownRound(LookupError):
    pass


@dataclass(frozen=True)
class RoundRecord:
    config: RoundConfig
    current_beat: int
    accepting: bool


class RoundRepository:
    @staticmethod
    def initialize(connection) -> None:
        connection.execute('''
            CREATE TABLE IF NOT EXISTS rounds (
                round_id TEXT PRIMARY KEY NOT NULL,
                opening_beat TEXT NOT NULL,
                time_limit TEXT NOT NULL,
                current_beat TEXT NOT NULL,
                accepting INTEGER NOT NULL CHECK (accepting IN (0, 1))
            )
        ''')

    @staticmethod
    def find(connection, round_id: str) -> RoundRecord | None:
        row = connection.execute('SELECT * FROM rounds WHERE round_id = ?', (round_id,)).fetchone()
        if row is None:
            return None
        config = RoundConfig(row['round_id'], int(row['opening_beat']), Decimal(row['time_limit']))
        return RoundRecord(config, int(row['current_beat']), bool(row['accepting']))

    @staticmethod
    def require(connection, round_id: str) -> RoundRecord:
        require_identifier(round_id, 'round_id')
        record = RoundRepository.find(connection, round_id)
        if record is None:
            raise UnknownRound(f'unknown round {round_id}')
        return record

    @staticmethod
    def insert(connection, config: RoundConfig) -> RoundRecord:
        opening = str(config.opening_beat)
        connection.execute('''
            INSERT INTO rounds (round_id, opening_beat, time_limit, current_beat, accepting)
            VALUES (?, ?, ?, ?, 1)
        ''', (config.round_id, opening, str(config.limit), opening))
        return RoundRecord(config, config.opening_beat, True)

    @staticmethod
    def set_beat(connection, round_id: str, beat: int) -> RoundRecord:
        connection.execute('UPDATE rounds SET current_beat = ? WHERE round_id = ?', (str(beat), round_id))
        return RoundRepository.require(connection, round_id)

    @staticmethod
    def stop_accepting(connection, round_id: str) -> RoundRecord:
        connection.execute('UPDATE rounds SET accepting = 0 WHERE round_id = ?', (round_id,))
        return RoundRepository.require(connection, round_id)

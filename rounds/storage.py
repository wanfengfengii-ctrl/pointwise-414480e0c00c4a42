from contextlib import contextmanager
import sqlite3


@contextmanager
def open_database(path):
    connection = sqlite3.connect(path, timeout=10, isolation_level=None)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute('PRAGMA foreign_keys = ON')
        yield connection
    finally:
        connection.close()


@contextmanager
def write_transaction(connection):
    connection.execute('BEGIN IMMEDIATE')
    try:
        yield connection
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


def initialize_database(path, repositories) -> None:
    with open_database(path) as connection, write_transaction(connection):
        for repository in repositories:
            repository.initialize(connection)

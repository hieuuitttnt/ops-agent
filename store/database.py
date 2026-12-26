import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path

CREATE_TABLES = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    type TEXT NOT NULL,
    data TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: str | Path):
        self.path = path
        with self.connect() as connection:
            connection.executescript(CREATE_TABLES)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Open a connection for one "with" block, then save the changes and close it."""
        with closing(sqlite3.connect(self.path)) as connection:
            connection.row_factory = sqlite3.Row  # allows row["name"] instead of row[0]
            # "with connection" saves the changes, or undoes them after an error.
            with connection:
                yield connection


def current_time() -> str:
    return datetime.now(UTC).isoformat()

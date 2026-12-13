"""Opening the app's SQLite database."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from notes_helper.db.migrations import migrate

MEMORY = ":memory:"


def connect(path: str | Path = MEMORY) -> sqlite3.Connection:
    """Open (or create) the database at ``path`` and bring its schema up to date.

    The connection is in autocommit mode: use ``Repository.transaction()`` to group
    statements. Foreign keys are on, so deleting a notebook, note or node also deletes
    everything under it.
    """
    conn = sqlite3.connect(path, isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        if str(path) != MEMORY:
            conn.execute("PRAGMA journal_mode = WAL")
        migrate(conn)
    except BaseException:
        conn.close()
        raise
    return conn

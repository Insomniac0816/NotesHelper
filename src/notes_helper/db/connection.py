"""Opening the app's SQLite database."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from notes_helper.db.migrations import migrate

MEMORY = ":memory:"
BUSY_TIMEOUT_SECONDS = 10  # how long a write waits for another connection's (task 5.10)


def connect(path: str | Path = MEMORY, *, any_thread: bool = False) -> sqlite3.Connection:
    """Open (or create) the database at ``path`` and bring its schema up to date.

    The connection is in autocommit mode: use ``Repository.transaction()`` to group
    statements. Foreign keys are on, so deleting a notebook, note or node also deletes
    everything under it.

    Background backups and imports open connections of their own, so a write that finds
    the database locked waits up to ``BUSY_TIMEOUT_SECONDS`` for the other one to finish
    instead of failing with "database is locked".

    ``any_thread``: it may be handed to another thread, never used by two at once.
    """
    conn = sqlite3.connect(
        path,
        timeout=BUSY_TIMEOUT_SECONDS,
        isolation_level=None,
        check_same_thread=not any_thread,
    )
    try:
        conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_SECONDS * 1000}")
        conn.execute("PRAGMA foreign_keys = ON")
        if str(path) != MEMORY:
            conn.execute("PRAGMA journal_mode = WAL")
        migrate(conn)
    except BaseException:
        conn.close()
        raise
    return conn

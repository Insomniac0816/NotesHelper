"""Numbered schema migrations and the runner that applies them.

Migration N is ``MIGRATIONS[N - 1]``. Never edit or reorder a migration that has
shipped: add a new one at the end instead.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Sequence
from typing import Final

_NOW: Final = "strftime('%Y-%m-%dT%H:%M:%SZ', 'now')"

_M0001_INITIAL: Final = f"""
CREATE TABLE notebooks (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL,
    cover       TEXT,
    created_at  TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at  TEXT NOT NULL DEFAULT ({_NOW})
);

CREATE TABLE notes (
    id           INTEGER PRIMARY KEY,
    notebook_id  INTEGER NOT NULL REFERENCES notebooks(id) ON DELETE CASCADE,
    title        TEXT NOT NULL,
    source_pdf   TEXT,
    created_at   TEXT NOT NULL DEFAULT ({_NOW}),
    updated_at   TEXT NOT NULL DEFAULT ({_NOW})
);
CREATE INDEX notes_notebook ON notes(notebook_id);

CREATE TABLE nodes (
    id           INTEGER PRIMARY KEY,
    note_id      INTEGER NOT NULL REFERENCES notes(id) ON DELETE CASCADE,
    parent_id    INTEGER REFERENCES nodes(id) ON DELETE CASCADE,
    position     INTEGER NOT NULL,
    type         TEXT NOT NULL
                 CHECK (type IN ('chapter', 'heading', 'block', 'line', 'image')),
    content      TEXT NOT NULL DEFAULT '',
    style        TEXT NOT NULL DEFAULT '{{}}' CHECK (json_valid(style)),
    source_page  INTEGER CHECK (source_page IS NULL OR source_page >= 1)
);
CREATE INDEX nodes_note_parent ON nodes(note_id, parent_id, position);
CREATE INDEX nodes_parent ON nodes(parent_id);

-- A node's parent must belong to the same note.
CREATE TRIGGER nodes_parent_same_note_insert BEFORE INSERT ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT note_id FROM nodes WHERE id = new.parent_id) IS NOT new.note_id
BEGIN
    SELECT RAISE(ABORT, 'parent node must belong to the same note');
END;

CREATE TRIGGER nodes_parent_same_note_update BEFORE UPDATE OF parent_id, note_id ON nodes
WHEN new.parent_id IS NOT NULL
     AND (SELECT note_id FROM nodes WHERE id = new.parent_id) IS NOT new.note_id
BEGIN
    SELECT RAISE(ABORT, 'parent node must belong to the same note');
END;

-- Full-text index over node content, kept in sync by triggers.
CREATE VIRTUAL TABLE nodes_fts USING fts5(
    content,
    content = 'nodes',
    content_rowid = 'id',
    tokenize = 'unicode61 remove_diacritics 2'
);

CREATE TRIGGER nodes_fts_insert AFTER INSERT ON nodes BEGIN
    INSERT INTO nodes_fts(rowid, content) VALUES (new.id, new.content);
END;

CREATE TRIGGER nodes_fts_delete AFTER DELETE ON nodes BEGIN
    INSERT INTO nodes_fts(nodes_fts, rowid, content) VALUES ('delete', old.id, old.content);
END;

CREATE TRIGGER nodes_fts_update AFTER UPDATE OF content ON nodes BEGIN
    INSERT INTO nodes_fts(nodes_fts, rowid, content) VALUES ('delete', old.id, old.content);
    INSERT INTO nodes_fts(rowid, content) VALUES (new.id, new.content);
END;
"""

# Image nodes keep their file path here, so content holds only the caption and the
# full-text index never sees folder or file names.
_M0002_IMAGE_PATH: Final = """
ALTER TABLE nodes ADD COLUMN image_path TEXT
    CHECK (image_path IS NULL OR type = 'image');
"""

MIGRATIONS: Final[tuple[str, ...]] = (_M0001_INITIAL, _M0002_IMAGE_PATH)


class SchemaTooNewError(RuntimeError):
    """The database was written by a newer version of the app."""


def current_version(conn: sqlite3.Connection) -> int:
    """The highest migration applied to ``conn``, or 0 for a new database."""
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations ("
        " version INTEGER PRIMARY KEY,"
        f" applied_at TEXT NOT NULL DEFAULT ({_NOW}))"
    )
    row = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()
    return int(row[0] or 0)


def migrate(conn: sqlite3.Connection, migrations: Sequence[str] = MIGRATIONS) -> int:
    """Apply every migration ``conn`` has not had yet, in order. Returns how many ran.

    Each migration and its version row commit together, or not at all.
    ``conn`` must be in autocommit mode (``isolation_level=None``).
    """
    if conn.isolation_level is not None:
        raise ValueError("migrate() needs a connection opened with isolation_level=None")
    version = current_version(conn)
    if version > len(migrations):
        raise SchemaTooNewError(
            f"database schema is version {version}, but this app only knows "
            f"{len(migrations)}; update Notes Helper to open it"
        )
    applied = 0
    for number, sql in enumerate(migrations, start=1):
        if number <= version:
            continue
        try:
            conn.executescript(
                f"BEGIN;\n{sql}\n;"
                f"INSERT INTO schema_migrations(version) VALUES ({number});\nCOMMIT;"
            )
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        applied += 1
    return applied

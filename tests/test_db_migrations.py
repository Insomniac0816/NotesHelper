"""Migration runner and schema version table. All tests use an in-memory database."""

import sqlite3
from pathlib import Path

import pytest

from notes_helper.db import SchemaTooNewError, connect, migrate
from notes_helper.db.migrations import MIGRATIONS, current_version


def _bare() -> sqlite3.Connection:
    return sqlite3.connect(":memory:", isolation_level=None)


def _tables(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    return {name for (name,) in rows}


def test_connect_creates_latest_schema() -> None:
    conn = connect()
    assert current_version(conn) == len(MIGRATIONS)
    assert {"notebooks", "notes", "nodes", "nodes_fts", "schema_migrations"} <= _tables(conn)
    assert conn.execute("PRAGMA foreign_keys").fetchone() == (1,)


def test_migrate_is_idempotent() -> None:
    conn = connect()
    assert migrate(conn) == 0
    versions = [v for (v,) in conn.execute("SELECT version FROM schema_migrations")]
    assert versions == list(range(1, len(MIGRATIONS) + 1))


def test_applies_only_new_migrations_in_order() -> None:
    conn = _bare()
    first = ["CREATE TABLE a(x)"]
    assert migrate(conn, first) == 1
    assert migrate(conn, [*first, "CREATE TABLE b(x)", "ALTER TABLE b ADD COLUMN y"]) == 2
    assert current_version(conn) == 3
    assert {"a", "b"} <= _tables(conn)


def test_failed_migration_rolls_back_and_keeps_version() -> None:
    conn = _bare()
    migrate(conn, ["CREATE TABLE a(x)"])
    broken = ["CREATE TABLE a(x)", "CREATE TABLE b(x); INSERT INTO nowhere VALUES (1)"]
    with pytest.raises(sqlite3.OperationalError):
        migrate(conn, broken)
    assert not conn.in_transaction
    assert current_version(conn) == 1
    assert "b" not in _tables(conn)


def test_refuses_database_from_newer_app() -> None:
    conn = _bare()
    migrate(conn, ["CREATE TABLE a(x)", "CREATE TABLE b(x)"])
    with pytest.raises(SchemaTooNewError):
        migrate(conn, ["CREATE TABLE a(x)"])


def test_needs_autocommit_connection() -> None:
    with pytest.raises(ValueError, match="isolation_level"):
        migrate(sqlite3.connect(":memory:"))


def test_file_database_reopens_without_migrating_again(tmp_path: Path) -> None:
    # The one test that needs a file: it checks the schema survives a reopen.
    path = tmp_path / "notes.db"
    connect(path).close()
    conn = connect(path)
    assert migrate(conn) == 0
    assert conn.execute("PRAGMA journal_mode").fetchone() == ("wal",)
    conn.close()


def test_upgrade_from_version_1_keeps_nodes_and_index() -> None:
    conn = _bare()
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn, MIGRATIONS[:1])
    conn.executescript(
        "INSERT INTO notebooks(name) VALUES ('A');"
        "INSERT INTO notes(notebook_id, title) VALUES (1, 'N');"
        "INSERT INTO nodes(note_id, position, type, content) VALUES (1, 0, 'line', 'cache');"
    )
    assert migrate(conn) == len(MIGRATIONS) - 1
    row = conn.execute("SELECT content, image_path FROM nodes").fetchone()
    assert row == ("cache", None)
    hits = conn.execute("SELECT rowid FROM nodes_fts WHERE nodes_fts MATCH 'cache'").fetchall()
    assert hits == [(1,)]
    conn.execute("INSERT INTO nodes_fts(nodes_fts, rank) VALUES ('integrity-check', 1)")


def test_upgrade_numbers_existing_notes_in_the_order_they_were_made() -> None:
    conn = _bare()
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn, MIGRATIONS[:4])
    conn.executescript(
        "INSERT INTO notebooks(name) VALUES ('A'), ('B');"
        "INSERT INTO notes(notebook_id, title) VALUES (1, 'a1'), (2, 'b1'), (1, 'a2'), (1, 'a3');"
    )
    migrate(conn)
    rows = conn.execute("SELECT title, position FROM notes ORDER BY id").fetchall()
    assert rows == [("a1", 0), ("b1", 0), ("a2", 1), ("a3", 2)]


def test_upgrade_adds_a_card_colour_to_every_notebook(tmp_path: Path) -> None:
    """Task 7.9: notebooks made before get no card colour; one set survives a restart."""
    path = tmp_path / "library.db"
    conn = sqlite3.connect(path, isolation_level=None)
    migrate(conn, MIGRATIONS[:10])
    conn.execute("INSERT INTO notebooks(name) VALUES ('Old')")
    assert migrate(conn) == len(MIGRATIONS) - 10
    assert conn.execute("SELECT card_colour FROM notebooks").fetchall() == [(None,)]
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("UPDATE notebooks SET card_colour = 'blue'")
    conn.execute("UPDATE notebooks SET card_colour = '#3b82f6'")
    conn.close()
    reopened = connect(path)
    try:
        rows = reopened.execute("SELECT name, card_colour FROM notebooks").fetchall()
        assert [tuple(row) for row in rows] == [("Old", "#3b82f6")]
    finally:
        reopened.close()


def test_upgrade_leaves_notebooks_unbookmarked(tmp_path: Path) -> None:
    """Task 8.14: notebooks made before are not bookmarked."""
    conn = sqlite3.connect(tmp_path / "library.db", isolation_level=None)
    migrate(conn, MIGRATIONS[:12])
    conn.execute("INSERT INTO notebooks(name) VALUES ('Old')")
    assert migrate(conn) == len(MIGRATIONS) - 12
    assert conn.execute("SELECT pinned_at FROM notebooks").fetchall() == [(None,)]
    conn.close()


def test_upgrade_adds_empty_tag_tables(tmp_path: Path) -> None:
    """Task 8.15: notebooks made before have no tags; a tag link goes with its notebook."""
    conn = sqlite3.connect(tmp_path / "library.db", isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn, MIGRATIONS[:13])
    conn.execute("INSERT INTO notebooks(name) VALUES ('Old')")
    assert migrate(conn) == len(MIGRATIONS) - 13
    assert conn.execute("SELECT COUNT(*) FROM tags").fetchone() == (0,)
    conn.execute("INSERT INTO tags(name, colour) VALUES ('Sem 2', 'tag_blue')")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO tags(name, colour) VALUES ('SEM 2', 'tag_red')")
    conn.execute("INSERT INTO notebook_tags VALUES (1, 1)")
    conn.execute("DELETE FROM notebooks")
    assert conn.execute("SELECT COUNT(*) FROM notebook_tags").fetchone() == (0,)
    conn.close()

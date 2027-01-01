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


def _dump(conn: sqlite3.Connection) -> dict[str, list[tuple[object, ...]]]:
    """Every row of every table, except the list of migrations."""
    names = sorted(_tables(conn) - {"schema_migrations"})
    return {n: sorted(conn.execute(f'SELECT * FROM "{n}"').fetchall(), key=repr) for n in names}


def _version_17(path: Path) -> sqlite3.Connection:
    """A library as task 8.9 left it: a PDF's note, a blank note, a board, a card, history."""
    conn = sqlite3.connect(path, isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn, MIGRATIONS[:17])
    conn.executescript(
        "INSERT INTO notebooks(name) VALUES ('Physics');"
        "INSERT INTO notes(notebook_id, title, source_pdf, position) VALUES"
        " (1, 'Waves', 'notes/1/source.pdf', 0), (1, 'Mine', NULL, 1), (1, 'Map', NULL, 2);"
        "INSERT INTO nodes(note_id, parent_id, position, type, content, source_page, style)"
        " VALUES (1, NULL, 0, 'chapter', 'Waves', 1, '{}'),"
        " (1, 1, 0, 'line', 'A crest', 2, '{\"card\": true}'),"
        " (2, NULL, 0, 'line', 'My own words', NULL, '{}'), (3, NULL, 0, 'line', 'x', NULL, '{}');"
        "INSERT INTO boards(note_id) VALUES (3);"
        "INSERT INTO board_cards(node_id, x, y, source_id) VALUES (4, 1.5, 2.5, 2);"
        "INSERT INTO placed_rows(id, note_id, note_title, type, content)"
        " VALUES (2, 1, 'Waves', 'line', 'A crest');"
    )
    return conn


def test_upgrade_renames_the_source_file_and_changes_nothing_else(tmp_path: Path) -> None:
    """Task 8.5: ``source_pdf`` is now ``source_file``; every value and row stays."""
    path = tmp_path / "library.db"
    conn = _version_17(path)
    before = _dump(conn)
    conn.close()

    conn = connect(path)  # as the app opens it
    try:
        assert current_version(conn) == len(MIGRATIONS)
        columns = [row[1] for row in conn.execute("PRAGMA table_info(notes)")]
        assert "source_file" in columns and "source_pdf" not in columns
        after = _dump(conn)
        # Columns added since: no initials (task 9.6) or font (9.8) of their own, and neither a
        # notebook nor a note is in the bin (10.2).
        before["notebooks"] = [(*row, None, None, None) for row in before["notebooks"]]
        before["notes"] = [(*row, None) for row in before["notes"]]
        assert {name: after[name] for name in before} == before
        files = conn.execute("SELECT source_file FROM notes ORDER BY id").fetchall()
        assert [tuple(row) for row in files] == [("notes/1/source.pdf",), (None,), (None,)]
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        conn.execute("INSERT INTO nodes_fts(nodes_fts, rank) VALUES ('integrity-check', 1)")
        hits = conn.execute("SELECT rowid FROM nodes_fts WHERE nodes_fts MATCH 'crest'").fetchall()
        assert [tuple(row) for row in hits] == [(2,)]
        conn.execute("UPDATE notes SET title = 'Ripples' WHERE id = 1")
        conn.execute("DELETE FROM notes WHERE id = 1")  # the triggers on ``notes`` still run
        kept = conn.execute("SELECT note_title, content FROM placed_rows").fetchone()
        assert tuple(kept) == ("Ripples", "A crest")
    finally:
        conn.close()


def test_a_failed_rename_leaves_the_library_as_it_was(tmp_path: Path) -> None:
    conn = _version_17(tmp_path / "library.db")
    before = _dump(conn)
    broken = [*MIGRATIONS[:17], MIGRATIONS[17] + "INSERT INTO nowhere VALUES (1);"]
    with pytest.raises(sqlite3.OperationalError):
        migrate(conn, broken)
    assert current_version(conn) == 17 and _dump(conn) == before
    assert "source_pdf" in [row[1] for row in conn.execute("PRAGMA table_info(notes)")]
    assert migrate(conn) == len(MIGRATIONS) - 17  # and it works the next time
    conn.close()

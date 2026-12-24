"""Backup and restore of the whole library (task 5.4): the zip, its checks, the swap at
start, and automatic backups. No Qt."""

from __future__ import annotations

import json
import re
import sqlite3
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from notes_helper.core.model import NodeType, Style
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.db.backup import (
    ALL_ASIDE,
    DATABASE,
    FORMAT_VERSION,
    MANIFEST,
    MOVED_ASIDE,
    NOT_A_BACKUP,
    PLAIN_FORMAT,
    READY,
    SETTINGS,
    STAGING,
    TOO_NEW,
    BackupCancelledError,
    BackupError,
    Manifest,
    Schedule,
    apply_pending_restore,
    backup_due,
    backup_file_name,
    backups_in,
    create_backup,
    prune_backups,
    read_manifest,
    restore_pending,
    run_automatic_backup,
    stage_restore,
)
from notes_helper.db.files import note_dir
from notes_helper.db.migrations import MIGRATIONS

TABLES = (
    "notebooks",
    "notes",
    "nodes",
    "cover_images",
    "note_drafts",
    "note_versions",
    "schema_migrations",
)


def _make_library(folder: Path) -> Path:
    """A library with two notebooks, a note with a kept PDF, a picture, styles, a draft,
    a cover and a wallpaper. Returns the data folder."""
    folder.mkdir(parents=True, exist_ok=True)
    conn = connect(folder / DATABASE)
    try:
        repo = Repository(conn)
        repo.add_cover_image("cover.jpg", "hash")
        physics = repo.create_notebook("Physics", "cover.jpg")
        repo.create_notebook("History", "#336699")
        note = repo.create_note(physics.id, "Waves", source_file=None)
        files = note_dir(folder, note.id)
        (files / "images").mkdir(parents=True)
        (files / "source.pdf").write_bytes(b"%PDF-1.4 lecture")
        (files / "images" / "fig.png").write_bytes(b"\x89PNG picture")
        repo.update_note(note.id, source_file=f"notes/{note.id}/source.pdf")
        top = repo.add_node(note.id, NodeType.CHAPTER, "Waves", source_page=1)
        repo.add_node(
            note.id, NodeType.LINE, "Amplitude", parent_id=top.id, style=Style(colour="red")
        )
        repo.add_node(
            note.id,
            NodeType.IMAGE,
            "A wave",
            parent_id=top.id,
            image_path=f"notes/{note.id}/images/fig.png",
        )
        version = repo.add_version(note.id)  # version history (task 6.1)
        repo.rename_version(version.id, "Before the exam")
        blank = repo.create_note(physics.id, "Own notes")
        repo.add_node(blank.id, NodeType.LINE, "Written by me")
        repo.save_draft(blank.id, "Own notes", Tree.from_forest(repo.load_tree(blank.id)))
    finally:
        conn.close()
    (folder / "covers").mkdir()
    (folder / "covers" / "cover.jpg").write_bytes(b"jpeg cover")
    (folder / "wallpapers").mkdir()
    (folder / "wallpapers" / "sky.webp").write_bytes(b"webp sky")
    (folder / SETTINGS).write_text("[appearance]\ntheme=light\n", encoding="utf-8")
    return folder


def _rows(folder: Path) -> dict[str, list[tuple[object, ...]]]:
    conn = sqlite3.connect(folder / DATABASE)
    try:
        return {
            t: conn.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall()
            for t in TABLES
            if t != "schema_migrations"
        }
    finally:
        conn.close()


def _files(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for top in ("notes", "covers", "wallpapers")
        for p in sorted((folder / top).rglob("*"))
        if p.is_file()
    }


def _restore(zip_path: Path, library: Path) -> None:
    stage_restore(zip_path, library)
    result = apply_pending_restore(library)
    assert result is not None and result.restored is not None, result


# The zip


def test_a_backup_holds_the_whole_library(tmp_path: Path) -> None:
    library = _make_library(tmp_path / "lib")
    made = create_backup(library, tmp_path / "b.zip", app_version="1.2.3")
    with zipfile.ZipFile(made) as archive:
        names = set(archive.namelist())
        manifest = Manifest.from_json(archive.read(MANIFEST).decode())
        assert archive.getinfo("wallpapers/sky.webp").compress_type == zipfile.ZIP_STORED
        assert archive.getinfo(SETTINGS).compress_type == zipfile.ZIP_DEFLATED
    assert {MANIFEST, DATABASE, SETTINGS, "covers/cover.jpg", "wallpapers/sky.webp"} <= names
    assert {n for n in names if n.startswith("notes/")} == {
        f"notes/{p}" for p in ("1/source.pdf", "1/images/fig.png")
    }
    assert manifest.format == PLAIN_FORMAT and manifest.schema == len(MIGRATIONS)  # no themes
    assert manifest.app_version == "1.2.3" and manifest.created_at.endswith("Z")
    assert read_manifest(made) == manifest
    assert not list(tmp_path.glob("*.part"))


def test_a_backup_is_consistent_while_the_app_writes(tmp_path: Path) -> None:
    library = _make_library(tmp_path / "lib")
    conn = connect(library / DATABASE)  # the app's own connection, in WAL mode
    try:
        repo = Repository(conn)
        repo.create_notebook("Unsaved to the main file yet")  # sits in the -wal file
        made = create_backup(library, tmp_path / "b.zip")
    finally:
        conn.close()
    with zipfile.ZipFile(made) as archive:
        archive.extract(DATABASE, tmp_path / "out")
    names = [
        r[0]
        for r in sqlite3.connect(tmp_path / "out" / DATABASE).execute("SELECT name FROM notebooks")
    ]
    assert "Unsaved to the main file yet" in names


def test_round_trip_gives_identical_notebooks(tmp_path: Path) -> None:
    library = _make_library(tmp_path / "lib")
    rows, files = _rows(library), _files(library)
    settings = (library / SETTINGS).read_text(encoding="utf-8")
    made = create_backup(library, tmp_path / "b.zip")

    conn = connect(library / DATABASE)  # the student carries on, then restores
    try:
        repo = Repository(conn)
        repo.create_notebook("Made after the backup")
        repo.delete_notebook(2)
    finally:
        conn.close()
    (library / "covers" / "new.png").write_bytes(b"new")
    (library / SETTINGS).write_text("[appearance]\ntheme=dark\n", encoding="utf-8")

    _restore(made, library)
    assert _rows(library) == rows
    assert rows["note_versions"]  # the version history comes back too
    assert _files(library) == files
    assert (library / SETTINGS).read_text(encoding="utf-8") == settings
    assert not (library / STAGING).exists() and not (library / MOVED_ASIDE).exists()
    conn = connect(library / DATABASE)  # and the app opens it
    try:
        assert [b.name for b in Repository(conn).list_notebooks()] == ["Physics", "History"]
    finally:
        conn.close()


def test_restore_into_a_new_install(tmp_path: Path) -> None:
    library = _make_library(tmp_path / "lib")
    made = create_backup(library, tmp_path / "b.zip")
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    connect(fresh / DATABASE).close()
    _restore(made, fresh)
    assert _rows(fresh) == _rows(library) and _files(fresh) == _files(library)


def test_an_older_backup_is_brought_up_to_date(tmp_path: Path) -> None:
    old = tmp_path / "old"
    old.mkdir()
    conn = sqlite3.connect(old / DATABASE, isolation_level=None)
    from notes_helper.db.migrations import migrate

    migrate(conn, MIGRATIONS[:3])
    conn.execute("INSERT INTO notebooks(name) VALUES ('Old physics')")
    conn.close()
    made = create_backup(old, tmp_path / "old.zip")
    assert read_manifest(made).schema == 3

    library = _make_library(tmp_path / "lib")
    _restore(made, library)
    conn = connect(library / DATABASE)
    try:
        assert [b.name for b in Repository(conn).list_notebooks()] == ["Old physics"]
    finally:
        conn.close()
    assert _files(library) == {}  # the old library had no files


# Refusing bad zips, leaving the library alone


def _zip(path: Path, entries: dict[str, bytes | str]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return path


def _manifest(**changes: object) -> str:
    data: dict[str, object] = {
        "app": "Notes Helper",
        "format": FORMAT_VERSION,
        "schema": len(MIGRATIONS),
        "app_version": "",
        "created_at": "",
    }
    data.update(changes)
    return json.dumps(data)


def _valid_database(tmp_path: Path) -> bytes:
    path = tmp_path / "valid.db"
    connect(path).close()
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA journal_mode = DELETE")
    conn.close()
    return path.read_bytes()


def _assert_untouched(library: Path, rows: object, files: object) -> None:
    assert _rows(library) == rows and _files(library) == files
    assert not restore_pending(library)
    assert not (library / STAGING).exists()


@pytest.mark.parametrize(
    ("case", "message"),
    [
        ("not a zip", NOT_A_BACKUP),
        ("no manifest", NOT_A_BACKUP),
        ("someone else's manifest", NOT_A_BACKUP),
        ("newer format", TOO_NEW),
        ("newer schema", TOO_NEW),
        ("no database", "files are missing"),
        ("corrupt database", "corrupt"),
        ("not our database", "not a Notes Helper library"),
        ("unsafe name", "unsafe file name"),
        ("unexpected file", "unexpected file"),
        ("truncated", NOT_A_BACKUP),
        ("bad checksum", "can't be read"),
    ],
)
def test_a_corrupt_zip_fails_safely(tmp_path: Path, case: str, message: str) -> None:
    library = _make_library(tmp_path / "lib")
    rows, files = _rows(library), _files(library)
    good = create_backup(library, tmp_path / "good.zip")
    db = _valid_database(tmp_path)
    path = tmp_path / "bad.zip"
    if case == "not a zip":
        path.write_bytes(b"%PDF-1.4 not a zip at all")
    elif case == "no manifest":
        _zip(path, {DATABASE: db, SETTINGS: ""})
    elif case == "someone else's manifest":
        _zip(path, {MANIFEST: '{"app": "Other"}', DATABASE: db, SETTINGS: ""})
    elif case == "newer format":
        _zip(path, {MANIFEST: _manifest(format=FORMAT_VERSION + 1), DATABASE: db, SETTINGS: ""})
    elif case == "newer schema":
        _zip(path, {MANIFEST: _manifest(schema=len(MIGRATIONS) + 1), DATABASE: db, SETTINGS: ""})
    elif case == "no database":
        _zip(path, {MANIFEST: _manifest(), SETTINGS: ""})
    elif case == "corrupt database":
        _zip(path, {MANIFEST: _manifest(), DATABASE: db[:2048] + b"\0" * 4096, SETTINGS: ""})
    elif case == "not our database":
        other = tmp_path / "other.db"
        sqlite3.connect(other).execute("CREATE TABLE t(x)").connection.close()
        _zip(path, {MANIFEST: _manifest(), DATABASE: other.read_bytes(), SETTINGS: ""})
    elif case == "unsafe name":
        _zip(path, {MANIFEST: _manifest(), DATABASE: db, SETTINGS: "", "../evil.txt": "x"})
    elif case == "unexpected file":
        _zip(path, {MANIFEST: _manifest(), DATABASE: db, SETTINGS: "", "run.exe": "x"})
    elif case == "truncated":
        data = good.read_bytes()
        path.write_bytes(data[: len(data) // 2])
    elif case == "bad checksum":
        flipped = bytearray(good.read_bytes())
        start = flipped.find(b"jpeg cover")  # a stored file: its bytes are in the zip as is
        flipped[start] ^= 0xFF
        path.write_bytes(bytes(flipped))
    with pytest.raises(BackupError, match=re.escape(message.split("{")[0][:30])):
        stage_restore(path, library)
    _assert_untouched(library, rows, files)
    assert apply_pending_restore(library) is None  # nothing waits for the next start
    _assert_untouched(library, rows, files)
    assert not (tmp_path / "evil.txt").exists()


def test_a_cancelled_restore_check_keeps_nothing(tmp_path: Path) -> None:
    library = _make_library(tmp_path / "lib")
    made = create_backup(library, tmp_path / "b.zip")
    with pytest.raises(BackupCancelledError):
        stage_restore(made, library, is_cancelled=lambda: True)
    assert not (library / STAGING).exists()


# The swap at start


def test_a_failed_swap_puts_everything_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    library = _make_library(tmp_path / "lib")
    rows, files = _rows(library), _files(library)
    made = create_backup(library, tmp_path / "b.zip")
    (library / "covers" / "only-now.png").write_bytes(b"x")
    rows_now, files_now = _rows(library), _files(library)
    del rows, files
    stage_restore(made, library)

    import notes_helper.db.backup as backup

    real_move = backup._move
    calls = {"n": 0}

    def flaky(source: Path, target: Path, attempts: int = 20) -> None:
        calls["n"] += 1
        if source.parent.name == STAGING and source.name == "covers":
            raise PermissionError("locked")
        real_move(source, target, attempts)

    monkeypatch.setattr(backup, "_move", flaky)
    result = apply_pending_restore(library)
    assert result is not None and result.restored is None and "locked" in result.error
    assert _rows(library) == rows_now and _files(library) == files_now
    assert not (library / MOVED_ASIDE).exists() and not (library / STAGING).exists()


@pytest.mark.parametrize("all_aside", [False, True])
def test_a_swap_stopped_half_way_is_undone_at_the_next_start(
    tmp_path: Path, all_aside: bool
) -> None:
    library = _make_library(tmp_path / "lib")
    made = create_backup(library, tmp_path / "b.zip")
    (library / "covers" / "only-now.png").write_bytes(b"x")
    rows, files = _rows(library), _files(library)
    stage_restore(made, library)
    aside = library / MOVED_ASIDE
    aside.mkdir()
    (library / DATABASE).replace(aside / DATABASE)  # the app stopped here...
    if all_aside:
        for name in ("covers", "notes", "wallpapers", SETTINGS):
            (library / name).replace(aside / name)
        (aside / ALL_ASIDE).touch()
        (library / STAGING / "covers").replace(library / "covers")  # ...or here
    result = apply_pending_restore(library)
    assert result is not None and result.restored is None and "interrupted" in result.error
    assert _rows(library) == rows and _files(library) == files
    assert not aside.exists() and not (library / STAGING).exists()


def test_leftovers_of_a_finished_restore_are_cleared(tmp_path: Path) -> None:
    library = _make_library(tmp_path / "lib")
    (library / MOVED_ASIDE / "covers").mkdir(parents=True)  # stopped while deleting the old
    (library / STAGING).mkdir()  # a check that never finished
    rows = _rows(library)
    assert apply_pending_restore(library) is None
    assert not (library / MOVED_ASIDE).exists() and not (library / STAGING).exists()
    assert _rows(library) == rows


def test_before_swap_runs_only_when_restoring(tmp_path: Path) -> None:
    library = _make_library(tmp_path / "lib")
    seen: list[bool] = []
    assert apply_pending_restore(library, before_swap=lambda: seen.append(True)) is None
    stage_restore(create_backup(library, tmp_path / "b.zip"), library)
    assert (library / STAGING / READY).is_file()
    apply_pending_restore(library, before_swap=lambda: seen.append((library / SETTINGS).exists()))
    assert seen == [True]  # the current settings are still there when it runs


# Automatic backups


def test_when_a_backup_is_due() -> None:
    now = datetime(2026, 12, 15, 12, 0)
    assert not backup_due(Schedule.OFF, None, now)
    assert backup_due(Schedule.DAILY, None, now)
    assert not backup_due(Schedule.DAILY, now - timedelta(hours=23), now)
    assert backup_due(Schedule.DAILY, now - timedelta(days=1), now)
    assert not backup_due(Schedule.WEEKLY, now - timedelta(days=6), now)
    assert backup_due(Schedule.WEEKLY, now - timedelta(days=7), now)
    assert backup_due(Schedule.WEEKLY, now + timedelta(days=3), now)  # the clock went back


def test_only_the_last_n_backups_are_kept(tmp_path: Path) -> None:
    library = _make_library(tmp_path / "lib")
    folder = tmp_path / "backups"
    folder.mkdir()
    (folder / "My essay.zip").write_bytes(b"not ours")
    (folder / "notes.txt").write_text("not ours")
    start = datetime(2026, 12, 1, 9, 0)
    made = [
        run_automatic_backup(library, folder, 3, now=start + timedelta(days=day))
        for day in range(5)
    ]
    assert [p.name for p in backups_in(folder)] == [p.name for p in made[-3:]]
    assert made[0].name == backup_file_name(start) == "Notes Helper backup 2026-12-01 090000.zip"
    assert (folder / "My essay.zip").exists() and (folder / "notes.txt").exists()
    assert not list(folder.glob("*.part"))

    again = run_automatic_backup(library, folder, 3, now=start + timedelta(days=4))
    assert again.name == "Notes Helper backup 2026-12-05 090000 2.zip"  # same second
    assert [p.name for p in backups_in(folder)][-1] == again.name
    assert len(backups_in(folder)) == 3
    assert prune_backups(folder, 1) and len(backups_in(folder)) == 1


def test_an_automatic_backup_needs_its_folder(tmp_path: Path) -> None:
    library = _make_library(tmp_path / "lib")
    with pytest.raises(BackupError, match="can't be found"):
        run_automatic_backup(library, tmp_path / "unplugged drive", 5)


def test_a_cancelled_backup_leaves_no_zip(tmp_path: Path) -> None:
    library = _make_library(tmp_path / "lib")
    with pytest.raises(BackupCancelledError):
        create_backup(library, tmp_path / "b.zip", is_cancelled=lambda: True)
    assert list(tmp_path.glob("b.zip*")) == []


def test_a_backup_keeps_card_colours(tmp_path: Path) -> None:
    """Task 7.9: a notebook card's colour is notebook data, so a restore brings it back."""
    library = _make_library(tmp_path / "lib")
    conn = connect(library / DATABASE)
    try:
        Repository(conn).update_notebook(1, card_colour="#3B82F6")
    finally:
        conn.close()
    made = create_backup(library, tmp_path / "b.zip")
    conn = connect(library / DATABASE)
    try:
        Repository(conn).update_notebook(1, card_colour=None)
    finally:
        conn.close()
    _restore(made, library)
    conn = connect(library / DATABASE)
    try:
        notebook = Repository(conn).get_notebook(1)
        assert notebook is not None and notebook.card_colour == "#3b82f6"
    finally:
        conn.close()

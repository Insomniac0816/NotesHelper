"""Task 5.10: hardening from docs/edge-cases.md."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

from PySide6.QtCore import QLockFile, Qt
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import bring_to_front
from notes_helper.core.model import NodeType
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.db.cleanup import Leftovers
from notes_helper.db.connection import BUSY_TIMEOUT_SECONDS
from notes_helper.db.files import IMAGES_DIR, note_dir
from notes_helper.single_instance import LOCK_NAME, SingleInstance, server_name

# Database busy timeout


def test_every_connection_waits_ten_seconds_for_a_lock(tmp_path: Path) -> None:
    conn = connect(tmp_path / "library.db")
    assert BUSY_TIMEOUT_SECONDS == 10
    assert conn.execute("PRAGMA busy_timeout").fetchone()[0] == 10_000
    conn.close()


def test_two_connections_writing_at_once_wait_instead_of_failing(tmp_path: Path) -> None:
    path = tmp_path / "library.db"
    first = connect(path)
    first.execute("BEGIN IMMEDIATE")  # holds the write lock, as a long import save would
    Repository(first).create_notebook("Physics")
    errors: list[BaseException] = []
    written = threading.Event()

    def write_too() -> None:
        try:
            second = connect(path)  # a background backup or import has its own
            Repository(second).create_notebook("Chemistry")
            second.close()
            written.set()
        except BaseException as error:  # reported below
            errors.append(error)

    worker = threading.Thread(target=write_too)
    worker.start()
    time.sleep(0.5)  # the other connection is still busy writing
    assert not written.is_set()  # still waiting for the lock
    first.execute("COMMIT")
    worker.join(BUSY_TIMEOUT_SECONDS)

    assert errors == [] and written.is_set()
    names = {nb.name for nb in Repository(first).list_notebooks()}
    assert names == {"Physics", "Chemistry"}
    first.close()


# One running copy


def test_a_second_launch_brings_the_first_window_forward_and_does_not_run(
    tmp_path: Path, qtbot: QtBot
) -> None:
    first = SingleInstance(tmp_path)
    assert first.claim()
    second = SingleInstance(tmp_path)
    try:
        assert not second.claim()  # the app returns before opening a window
        with qtbot.waitSignal(first.activated, timeout=3000):
            assert second.notify_running()
    finally:
        first.release()


def test_after_the_first_copy_quits_the_next_launch_runs(tmp_path: Path) -> None:
    first = SingleInstance(tmp_path)
    assert first.claim()
    first.release()  # quitting, or restarting after a restore
    later = SingleInstance(tmp_path)
    assert later.claim()
    later.release()


def test_a_lock_left_by_a_crash_is_taken_over(tmp_path: Path) -> None:
    lock = tmp_path / LOCK_NAME
    # A copy that takes the lock and dies without letting go of it.
    script = (
        "import os, sys\n"
        "from PySide6.QtCore import QLockFile\n"
        "lock = QLockFile(sys.argv[1])\n"
        "lock.setStaleLockTime(0)\n"
        "assert lock.tryLock(0)\n"
        "os._exit(0)\n"
    )
    subprocess.run([sys.executable, "-c", script, str(lock)], check=True, timeout=60)
    assert lock.is_file()

    copy = SingleInstance(tmp_path)
    assert copy.claim()
    copy.release()


def test_a_live_lock_is_never_stale_however_old(tmp_path: Path) -> None:
    first = SingleInstance(tmp_path)
    assert first.claim()
    try:
        other = QLockFile(str(tmp_path / LOCK_NAME))
        other.setStaleLockTime(0)
        assert not other.tryLock(0)
        assert other.error() == QLockFile.LockError.LockFailedError
    finally:
        first.release()


def test_each_data_folder_has_its_own_server_name(tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert server_name(tmp_path / "a") != server_name(tmp_path / "b")
    assert server_name(tmp_path / "a") == server_name(tmp_path / "a")


def test_bring_to_front_shows_a_minimised_window(qtbot: QtBot) -> None:
    window = QWidget()
    qtbot.addWidget(window)
    window.showMinimized()
    bring_to_front(window)
    assert window.isVisible()
    assert not window.windowState() & Qt.WindowState.WindowMinimized


# Unused pictures


def _picture(repo: Repository, library: Path, note_id: int, name: str) -> str:
    folder = note_dir(library, note_id) / IMAGES_DIR
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(b"\x89PNG")
    return f"notes/{note_id}/{IMAGES_DIR}/{name}"


def test_an_unused_picture_is_deleted_at_startup_and_used_ones_stay(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Physics").id, "Lecture")
    folder = note_dir(tmp_path, note.id)
    used = _picture(repo, tmp_path, note.id, "p1-1.png")
    repo.add_node(note.id, NodeType.IMAGE, "Diagram", image_path=used)
    gone = _picture(repo, tmp_path, note.id, "pasted-deleted.png")  # its block was deleted
    # A picture pasted in an edit session not saved yet: only the draft has it.
    drafted = _picture(repo, tmp_path, note.id, "pasted-draft.png")
    pasted = repo.add_node(note.id, NodeType.IMAGE, "", image_path=drafted)
    repo.save_draft(note.id, note.title, Tree.from_forest(repo.load_tree(note.id)))
    repo.delete_node(pasted.id)
    (folder / "source.pdf").write_bytes(b"%PDF")

    found = Leftovers(repo, tmp_path).remove()

    assert found == [tmp_path / gone]
    assert not (tmp_path / gone).exists()
    assert (tmp_path / used).is_file() and (tmp_path / drafted).is_file()
    assert (folder / "source.pdf").is_file()  # only the images folder is checked


def test_image_paths_lists_nodes_and_drafts(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Physics").id, "Lecture")
    repo.add_node(note.id, NodeType.IMAGE, "", image_path="notes/1/images/a.png")
    repo.add_node(note.id, NodeType.BLOCK, "text")
    draft = Tree.from_forest(repo.load_tree(note.id))
    repo.save_draft(note.id, note.title, draft)
    repo.add_node(note.id, NodeType.IMAGE, "", image_path="notes/1/images/b.png")
    assert repo.image_paths() == {"notes/1/images/a.png", "notes/1/images/b.png"}


# Search and the sandbox


def test_search_across_notes_can_leave_out_getting_started(tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    own = repo.create_note(repo.create_notebook("Physics").id, "Lecture")
    guide_book = repo.create_notebook("Getting started")
    guide = repo.create_note(guide_book.id, "Welcome")
    mine = repo.add_node(own.id, NodeType.BLOCK, "Search finds words")
    repo.add_node(guide.id, NodeType.BLOCK, "Search the note with Ctrl+F")

    assert len(repo.search("search")) == 2
    assert repo.search("search", skip_notebook=guide_book.id) == [mine]
    assert repo.search("search", guide.id, skip_notebook=guide_book.id) == []

"""The clean-up at the start, while the app is in use (task 9.2): it takes only what was
there and unused at the start, and stops when the app closes. What it removes at all is also
tested in ``test_hardening``, ``test_settings_store``, ``test_versions`` and
``test_board_store``."""

from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from contextlib import AbstractContextManager
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from notes_helper.core.board import Board, Card
from notes_helper.core.model import NodeType
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, cleanup, connect
from notes_helper.db.cleanup import Leftovers
from notes_helper.db.files import (
    IMAGES_DIR,
    STAGING_DIR,
    copy_picture,
    delete_note,
    duplicate_notebook,
    note_dir,
)
from notes_helper.error_log import ErrorLog
from notes_helper.ui.start_cleanup import StartCleanup


class Library:
    """A library with the app's own connection, ``repo``."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.db = folder / "library.db"
        self.repo = Repository(connect(self.db))
        self.book = self.repo.create_notebook("Physics").id
        self.note = self.repo.create_note(self.book, "Lecture").id

    def file(self, note_id: int, name: str = "a.png", data: bytes = b"a picture") -> Path:
        path = note_dir(self.folder, note_id) / IMAGES_DIR / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path

    def stored(self, path: Path) -> str:
        return path.relative_to(self.folder).as_posix()

    def show(self, note_id: int, path: Path) -> int:
        """A picture row showing ``path``."""
        stored = self.stored(path)
        return self.repo.add_node(note_id, NodeType.IMAGE, "Cell", image_path=stored).id

    def leftovers(self) -> Leftovers:
        """As at a start of the app: on a connection of its own."""
        return Leftovers(Repository(connect(self.db)), self.folder)

    def cleanup(self) -> StartCleanup:
        return StartCleanup(self.db, self.folder, ErrorLog(self.folder / "errors.log", "test"))


@pytest.fixture
def library(tmp_path: Path) -> Library:
    return Library(tmp_path)


def test_what_is_added_after_the_start_stays(library: Library) -> None:
    unused, orphan = library.file(library.note, "unused.png"), library.file(900)
    staging = library.folder / STAGING_DIR
    (staging / "import-old").mkdir(parents=True)
    (staging / "import-old" / "p1.png").write_bytes(b"old")
    leftovers = library.leftovers()

    pasted = library.file(library.note, "pasted-1.png")  # nothing refers to it yet
    late = library.file(900, "late.png")
    other = library.file(901)
    (staging / "import-new").mkdir()
    (staging / "import-new" / "p1.png").write_bytes(b"new")
    leftovers.remove()

    assert pasted.is_file() and late.is_file() and other.is_file()
    assert (staging / "import-new" / "p1.png").is_file()
    assert not unused.exists() and not orphan.exists() and not (staging / "import-old").exists()


def test_a_picture_deleted_after_the_start_can_still_be_undone(library: Library) -> None:
    path = library.file(library.note)
    row = library.show(library.note, path)
    leftovers = library.leftovers()
    library.repo.delete_node(row)  # no version has it, only the undo history
    leftovers.remove()
    assert path.is_file()
    library.leftovers().remove()  # the next start
    assert not path.exists()


def test_a_new_note_with_the_id_of_a_deleted_one_keeps_its_files(library: Library) -> None:
    new_id = library.note + 1
    left = library.file(new_id)  # of a deleted note
    date = left.stat().st_mtime_ns
    leftovers = library.leftovers()
    note = library.repo.create_note(library.book, "New")
    assert note.id == new_id
    shutil.rmtree(note_dir(library.folder, new_id))  # as an import does
    kept = library.file(new_id)
    os.utime(kept, ns=(date, date))  # as a copied file keeps its date
    assert kept == left
    leftovers.remove()
    assert kept.is_file()


def test_a_copy_with_the_same_size_and_date_is_kept(library: Library) -> None:
    """A duplicated notebook's files keep their dates, so only the database can tell."""
    path = library.file(library.note)
    library.show(library.note, path)
    copy = duplicate_notebook(library.repo, library.book, library.folder)
    (twin,) = library.repo.list_notes(copy.id)
    copied = library.folder / library.stored(path).replace(f"/{library.note}/", f"/{twin.id}/")
    for item in library.repo.load_tree(twin.id):
        library.repo.delete_node(item.node.id)
    for version in library.repo.list_versions(twin.id):
        library.repo._conn.execute("DELETE FROM note_versions WHERE id = ?", (version.id,))
    leftovers = library.leftovers()  # the copy's picture is unused now
    before = copied.stat()
    delete_note(library.repo, twin.id, library.folder)
    library.repo.delete_notebook(copy.id)
    duplicate_notebook(library.repo, library.book, library.folder)
    after = copied.stat()
    assert (before.st_size, before.st_mtime_ns) == (after.st_size, after.st_mtime_ns)
    leftovers.remove()
    assert copied.is_file()


def test_an_unused_file_a_board_takes_again_is_kept(library: Library) -> None:
    """ "Keep as my own card" finds the same picture in the board's folder. Until the board
    is saved, nothing in the database refers to it."""
    path = library.file(library.note)
    library.show(library.note, path)
    board = library.repo.create_board(library.book, "Map").note_id
    there = library.file(board)
    leftovers = library.leftovers()
    assert copy_picture(library.folder, library.stored(path), board) == library.stored(there)
    leftovers.remove()
    assert there.is_file()


def test_a_row_placed_again_keeps_its_last_text(library: Library) -> None:
    repo = library.repo
    row = repo.add_node(library.note, NodeType.LINE, "Mitochondria").id
    board = repo.create_board(library.book, "Map").note_id
    placed = Board("Map", (Card(-1, 0, 0, source=row),))
    repo.save_board(board, placed)
    repo.save_board(board, Board("Map"))
    repo._conn.execute("DELETE FROM note_versions")
    assert repo.unplaced_rows() == {row}
    leftovers = library.leftovers()
    repo.save_board(board, placed)
    leftovers.remove()
    repo.delete_node(row)
    assert repo.placed_rows([row])[row].content == "Mitochondria"


def test_a_forgotten_rows_picture_goes_in_the_same_start(library: Library) -> None:
    path = library.file(library.note)
    row = library.show(library.note, path)
    board = library.repo.create_board(library.book, "Map").note_id
    library.repo.save_board(board, Board("Map", (Card(-1, 0, 0, source=row),)))
    library.repo.delete_node(row)
    delete_note(library.repo, board, library.folder)
    library.leftovers().remove()
    assert not library.repo.unplaced_rows() and not path.exists()


def test_a_draft_keeps_its_pictures(library: Library) -> None:
    path = library.file(library.note)
    row = library.show(library.note, path)
    repo = library.repo
    repo.save_draft(library.note, "Lecture", Tree.from_forest(repo.load_tree(library.note)))
    repo.delete_node(row)
    library.leftovers().remove()
    assert path.is_file()


def test_only_the_versions_of_boards_are_read_for_placed_rows(library: Library) -> None:
    """A long history of notes must not slow this part down."""
    library.repo.add_version(library.note)
    # Such a version would keep row 7, if it were read.
    data = json.dumps({"title": "", "nodes": [], "board": {"cards": [[1, 0, 0, 7]]}})
    library.repo._conn.execute("UPDATE note_versions SET data = ?", (data,))
    library.repo._conn.execute(
        "INSERT INTO placed_rows(id, note_id, note_title, type, content)"
        " VALUES (7, ?, '', 'line', 'x')",
        (library.note,),
    )
    assert library.repo.unplaced_rows() == {7}


def test_it_stops_between_files_and_the_next_start_goes_on(library: Library) -> None:
    files = [library.file(library.note, f"{n}.png") for n in range(120)]
    asked = 0

    def stopped() -> bool:
        nonlocal asked
        asked += 1
        return sum(not file.exists() for file in files) >= 10

    assert len(library.leftovers().remove(stopped)) == 10
    assert sum(file.exists() for file in files) == 110 and asked
    library.repo.create_notebook("Not locked")  # no lock is left behind
    assert len(library.leftovers().remove()) == 110


def test_it_stops_while_a_statement_runs(library: Library) -> None:
    library.file(library.note)
    leftovers = library.leftovers()
    slow = "WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT MAX(i) FROM n"
    leftovers._repo.unplaced_rows = (  # type: ignore[method-assign]
        lambda: set(leftovers._repo._conn.execute(slow))
    )
    end = time.monotonic() + 0.2
    assert leftovers.remove(lambda: time.monotonic() > end) == []
    assert time.monotonic() < end + 5


# In the app


def test_the_worker_removes_and_says_when_it_is_done(qtbot: QtBot, library: Library) -> None:
    unused = library.file(library.note)
    job = library.cleanup()
    assert unused.is_file()  # only listed
    with qtbot.waitSignal(job.finished):
        job.start()
    assert not unused.exists()
    job.shutdown()


def test_closing_waits_for_the_worker(
    qtbot: QtBot, library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    library.file(library.note)
    running, ended = threading.Event(), threading.Event()

    def remove(_self: Leftovers, stopped: Callable[[], bool]) -> list[Path]:
        running.set()
        while not stopped():
            time.sleep(0.005)
        ended.set()
        return []

    monkeypatch.setattr(Leftovers, "remove", remove)
    job = library.cleanup()
    job.start()
    assert running.wait(5)
    job.shutdown()
    assert ended.is_set()


def test_closing_before_it_started_lets_go_of_the_library(qapp: object, library: Library) -> None:
    job = library.cleanup()
    job.shutdown()
    assert job._repo is not None
    with pytest.raises(sqlite3.ProgrammingError):
        job._repo.note_ids()


@pytest.mark.parametrize("where", ["_list", "remove"])
def test_an_error_is_only_logged(
    qtbot: QtBot, library: Library, monkeypatch: pytest.MonkeyPatch, where: str
) -> None:
    def fail(*_: object) -> None:
        raise OSError("the disk went away")

    monkeypatch.setattr(Leftovers, where, fail)
    job = library.cleanup()
    with qtbot.waitSignal(job.finished):  # so automatic backups still start
        job.start()
    job.shutdown()
    assert "the disk went away" in (library.folder / "errors.log").read_text(encoding="utf-8")


_START = """
import json, sys
from pathlib import Path
from PySide6.QtCore import QThread
from PySide6.QtWidgets import QApplication
from notes_helper import app
from notes_helper.db.cleanup import Leftovers
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.settings.backup import BackupManager

folder, events = Path(sys.argv[1]), []
unused = folder / "notes" / "1" / "images" / "a.png"
app.library_dir = lambda: folder
show, remove = MainWindow.showEvent, Leftovers.remove
fonts = app.load_fallback_fonts

def shown(self, event):
    show(self, event)
    events.append(["shown", unused.exists()])

def loaded():
    fonts()
    events.append(["fonts", unused.exists()])

def removed(self, stopped):
    ui = QThread.currentThread() is QApplication.instance().thread()
    events.append(["cleaning", "on the UI thread" if ui else "in a worker"])
    return remove(self, stopped)

def backups(self):
    events.append(["backups", unused.exists()])
    QApplication.quit()

MainWindow.showEvent, Leftovers.remove, BackupManager.start = shown, removed, backups
app.load_fallback_fonts = loaded
code = app.run(["test"])
print(json.dumps(events))
sys.exit(code)
"""


def test_the_window_shows_first_then_the_clean_up_then_backups(library: Library) -> None:
    library.file(library.note)
    library.repo._conn.close()
    done = subprocess.run(
        [sys.executable, "-c", _START, str(library.folder)],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    events = json.loads(done.stdout.splitlines()[-1])
    # The fonts first: found later, they froze the app just after its start.
    fonts, *rest = events
    assert fonts == ["fonts", True]
    assert rest == [["shown", True], ["cleaning", "in a worker"], ["backups", False]]


def test_pictures_go_in_small_groups(library: Library, monkeypatch: pytest.MonkeyPatch) -> None:
    """The app's own writes wait while a group goes, so it is never all of them."""
    for n in range(7):
        library.file(library.note, f"{n}.png")
    monkeypatch.setattr(cleanup, "BATCH", 3)
    leftovers = library.leftovers()
    locks: list[int] = []
    lock = leftovers._repo.write_lock

    def counted() -> AbstractContextManager[None]:
        locks.append(1)
        return lock()

    monkeypatch.setattr(leftovers._repo, "write_lock", counted)
    assert len(leftovers.remove()) == 7
    assert len(locks) == 3

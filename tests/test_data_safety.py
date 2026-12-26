"""Task 9.1, without the UI: the pictures boards show outlive the notes they came from, a
backup lists its files after it copied the database, and the error log stays small."""

from __future__ import annotations

import sys
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from notes_helper.core.board import Board, Card
from notes_helper.core.model import Node, NodeType
from notes_helper.db import Repository, backup, connect
from notes_helper.db.backup import create_backup
from notes_helper.db.cleanup import Leftovers
from notes_helper.db.files import (
    copy_picture,
    delete_note,
    delete_notebook,
    duplicate_notebook,
)
from notes_helper.error_log import ERROR_LOG_NAME, ErrorLog

PNG = b"\x89PNG the cell"


class Library:
    """A notebook with a note that has a picture row, placed on a saved board."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.repo = Repository(connect(folder / "library.db"))
        self.book = self.repo.create_notebook("Biology").id
        self.note = self.repo.create_note(self.book, "Cells").id
        self.picture = self.add_picture(self.note, "cell.png", PNG)
        self.board = self.place(self.book, self.picture.id)

    def add_picture(self, note_id: int, name: str, data: bytes) -> Node:
        stored = f"notes/{note_id}/images/{name}"
        path = self.folder / stored
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return self.repo.add_node(note_id, NodeType.IMAGE, "A cell", image_path=stored)

    def place(self, book: int, *sources: int) -> int:
        info = self.repo.create_board(book, "Map")
        cards = tuple(Card(-n - 1, n * 260.0, 0, source=s) for n, s in enumerate(sources))
        self.repo.save_board(info.note_id, Board("Map", cards))
        return info.note_id

    def shown(self, board_id: int) -> list[str]:
        """The path of the picture each card shows, own or placed."""
        board = self.repo.load_board(board_id)
        rows = self.repo.placed_rows(board.sources())
        paths = [
            c.image_path if c.source is None else rows[c.source].image_path for c in board.cards
        ]
        return [path for path in paths if path is not None]

    def files(self, board_id: int) -> list[bytes]:
        """What those pictures' files hold: this fails if one is gone."""
        return [(self.folder / path).read_bytes() for path in self.shown(board_id)]

    def restart(self) -> None:
        self.repo._conn.close()
        self.repo = Repository(connect(self.folder / "library.db"))
        Leftovers(self.repo, self.folder).remove()

    def keep(self, board_id: int, *, copy: bool = True) -> None:
        """ "Keep as my own card" on the first card, saved. ``copy`` False: as 1.3 did it."""
        board = self.repo.load_board(board_id)
        card = board.cards[0]
        assert card.source is not None
        row = self.repo.placed_rows([card.source])[card.source]
        assert row.deleted and row.image_path is not None
        if copy:
            path = copy_picture(self.folder, row.image_path, board_id)
            row = replace(row, image_path=path)
        self.repo.save_board(board_id, board.kept_own(card.id, row))


@pytest.fixture
def library(tmp_path: Path) -> Library:
    return Library(tmp_path)


# Pictures on a board


def test_a_kept_picture_outlives_its_row_note_and_notebook(library: Library) -> None:
    other = library.repo.create_notebook("Physics").id
    board = library.place(other, library.picture.id)
    library.repo.delete_node(library.picture.id)
    library.keep(board)
    assert library.shown(board) == [f"notes/{board}/images/cell.png"]
    delete_note(library.repo, library.note, library.folder)
    library.restart()
    assert library.files(board) == [PNG]
    delete_notebook(library.repo, library.book, library.folder)
    library.restart()
    assert library.files(board) == [PNG]


@pytest.mark.parametrize("whole", [False, True], ids=["note", "notebook"])
def test_a_placed_picture_outlives_its_note(library: Library, whole: bool) -> None:
    board = library.place(library.repo.create_notebook("Physics").id, library.picture.id)
    if whole:
        delete_notebook(library.repo, library.book, library.folder)
    else:
        delete_note(library.repo, library.note, library.folder)
    assert not (library.folder / "notes" / str(library.note)).exists()
    assert library.files(board) == [PNG]
    library.restart()
    assert library.files(board) == [PNG]


def test_a_picture_two_boards_show_outlives_the_board_that_holds_it(library: Library) -> None:
    second = library.place(library.book, library.picture.id)
    delete_note(library.repo, library.note, library.folder)
    (path,) = library.shown(second)
    holder = int(path.split("/")[1])
    assert holder in (library.board, second)
    delete_note(library.repo, holder, library.folder)
    left = second if holder == library.board else library.board
    assert library.shown(left) == [f"notes/{left}/images/cell.png"]
    library.restart()
    assert library.files(left) == [PNG]


def test_a_card_kept_before_the_fix_is_saved_too_with_its_versions(library: Library) -> None:
    """1.3 kept the path into the note's folder: while the note is there, nothing is lost."""
    library.repo.delete_node(library.picture.id)
    library.keep(library.board, copy=False)
    draft = library.repo.load_board(library.board)
    library.repo.save_board(library.board, Board("Emptied"))
    library.repo.save_board_draft(library.board, draft)
    _, kept, placed = library.repo.list_versions(library.board)
    delete_note(library.repo, library.note, library.folder)
    library.restart()
    found = library.repo.load_board_draft(library.board)
    assert found is not None and found.board.cards[0].image_path is not None
    assert (library.folder / found.board.cards[0].image_path).read_bytes() == PNG
    for version in (kept, placed):
        library.repo.restore_version(version.id)
        assert library.files(library.board) == [PNG]


def test_restoring_a_board_version_finds_the_kept_picture(library: Library) -> None:
    library.repo.delete_node(library.picture.id)
    library.keep(library.board)
    kept = library.repo.list_versions(library.board)[0]
    library.repo.save_board(library.board, Board("Emptied"))
    delete_note(library.repo, library.note, library.folder)
    library.restart()
    library.repo.restore_version(kept.id)
    assert library.files(library.board) == [PNG]


def test_pictures_with_one_name_stay_apart(library: Library) -> None:
    other = library.repo.create_note(library.book, "Energy").id
    second = library.add_picture(other, "cell.png", b"\x89PNG another")
    board = library.place(library.book, library.picture.id, second.id)
    delete_note(library.repo, library.board, library.folder)
    delete_note(library.repo, library.note, library.folder)
    delete_note(library.repo, other, library.folder)
    assert library.files(board) == [PNG, b"\x89PNG another"]


def test_keeping_twice_makes_one_copy_and_a_lost_file_stops_nothing(library: Library) -> None:
    stored = library.picture.image_path
    assert stored is not None
    first = copy_picture(library.folder, stored, library.board)
    assert copy_picture(library.folder, stored, library.board) == first
    assert copy_picture(library.folder, first, library.board) == first
    assert len(list((library.folder / first).parent.iterdir())) == 1
    (library.folder / stored).unlink()
    delete_note(library.repo, library.note, library.folder)
    assert library.repo.get_note(library.note) is None


def test_nothing_is_deleted_if_a_picture_cannot_be_copied(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_: object) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr("notes_helper.db.files.shutil.copyfile", full)
        with pytest.raises(OSError, match="disk full"):
            delete_note(library.repo, library.note, library.folder)
    assert library.repo.get_note(library.note) is not None
    assert library.files(library.board) == [PNG]


def test_deleting_a_notebook_deletes_its_boards_folders(library: Library) -> None:
    library.repo.delete_node(library.picture.id)
    library.keep(library.board)
    folder = library.folder / "notes" / str(library.board)
    assert folder.is_dir()
    delete_notebook(library.repo, library.book, library.folder)
    assert not folder.exists() and list((library.folder / "notes").iterdir()) == []


def test_a_copied_notebook_has_its_own_board_pictures(library: Library) -> None:
    """A card kept as the board's own, and one whose note is gone."""
    second = library.place(library.book, library.picture.id)
    library.repo.delete_node(library.picture.id)
    library.keep(library.board)
    delete_note(library.repo, library.note, library.folder)
    copy = duplicate_notebook(library.repo, library.book, library.folder)
    boards = [info.note_id for info in library.repo.list_boards(copy.id)]
    assert len(boards) == 2
    delete_notebook(library.repo, library.book, library.folder)
    library.restart()
    assert second not in boards
    for board in boards:
        assert library.files(board) == [PNG]
        assert int(library.shown(board)[0].split("/")[1]) in boards


# Backup


def test_a_backup_lists_its_files_after_copying_the_database(
    library: Library, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A note saved by an import in that moment is in the backup with its picture."""
    snapshot = backup.snapshot_database

    def import_first(db_path: Path, target: Path) -> int:
        note = library.repo.create_note(library.book, "Just imported")
        library.add_picture(note.id, "new.png", PNG)
        return snapshot(db_path, target)

    monkeypatch.setattr(backup, "snapshot_database", import_first)
    (library.folder / ERROR_LOG_NAME).write_text("--- an error")
    made = create_backup(library.folder, tmp_path / "b.zip")
    with zipfile.ZipFile(made) as archive:
        names = archive.namelist()
    assert any(name.endswith("/new.png") for name in names)
    assert ERROR_LOG_NAME not in names  # the error log stays out


# The error log


def _fail(log: ErrorLog, text: str) -> None:
    try:
        raise RuntimeError(text)
    except RuntimeError:
        kind, error, trace = sys.exc_info()
        assert kind is not None
        log.write(kind, error, trace)


def test_the_log_says_when_which_version_and_where(tmp_path: Path) -> None:
    log = ErrorLog(tmp_path / ERROR_LOG_NAME, "1.4.0")
    _fail(log, "Zelle: 细胞")
    text = log.path.read_text(encoding="utf-8")
    assert text.startswith("--- 20") and "Notes Helper 1.4.0" in text.splitlines()[0]
    assert "RuntimeError: Zelle: 细胞" in text and "in _fail" in text


def test_the_log_stays_under_its_limit_and_keeps_the_newest(tmp_path: Path) -> None:
    log = ErrorLog(tmp_path / ERROR_LOG_NAME, "1.4.0", limit=8_000)
    for number in range(200):
        _fail(log, f"error {number}.")
        assert log.path.stat().st_size <= 8_000
    text = log.path.read_text(encoding="utf-8")
    assert "error 199." in text and "error 198." in text and "error 0." not in text
    assert text.startswith("--- ")  # whole errors only
    _fail(log, "x" * 50_000 + " the end")
    assert log.path.stat().st_size <= 8_000
    assert "the end" in log.path.read_text(encoding="utf-8")
    assert [p.name for p in tmp_path.iterdir()] == [ERROR_LOG_NAME]


def test_an_error_that_repeats_at_once_is_written_once(tmp_path: Path) -> None:
    now = 0.0
    log = ErrorLog(tmp_path / ERROR_LOG_NAME, "1.4.0", clock=lambda: now)
    for _ in range(50):
        _fail(log, "drawing")
    assert log.path.read_text(encoding="utf-8").count("drawing") == 1
    now = 100.0
    _fail(log, "drawing")
    assert log.path.read_text(encoding="utf-8").count("drawing") == 2


def test_a_log_that_cannot_be_written_stops_nothing(tmp_path: Path) -> None:
    (tmp_path / ERROR_LOG_NAME).mkdir()
    _fail(ErrorLog(tmp_path / ERROR_LOG_NAME, "1.4.0"), "lost")

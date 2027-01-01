"""The bin (task 10.2), without the UI: what is in it comes back as it was, shows up nowhere else,
and is deleted for good, with its files, once its time is over."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from pytestqt.qtbot import QtBot

from notes_helper.core.bin import (
    BinItem,
    BinKind,
    bin_cutoff,
    day_text,
    days_left,
    empty_text,
    for_good_text,
    left_text,
    notebook_to_bin_text,
    restore_both_text,
    restored_text,
    to_bin_text,
    where_text,
)
from notes_helper.core.board import Board, Card, export_forest
from notes_helper.core.flashcards import Grade, Memory, Phase
from notes_helper.core.markdown import to_markdown
from notes_helper.core.marks import Link, Mark
from notes_helper.core.model import NodeType, Style
from notes_helper.core.tree import Tree
from notes_helper.db import NotFoundError, Repository, connect
from notes_helper.db.backup import apply_pending_restore, create_backup, stage_restore
from notes_helper.db.cleanup import Leftovers
from notes_helper.db.export import export_note
from notes_helper.db.files import (
    delete_expired,
    delete_notebook,
    duplicate_notebook,
    empty_bin,
    note_dir,
)
from notes_helper.db.migrations import MIGRATIONS, current_version, migrate
from notes_helper.error_log import ErrorLog
from notes_helper.ui.start_cleanup import StartCleanup

NOW = datetime(2027, 1, 1, 12, tzinfo=UTC)
PNG = b"\x89PNG the cell"


class Library:
    """Biology with a note that has one of everything, a note that links to it, and a board with a
    card placed from it; Physics with a note that links to it, and a board too."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.db = folder / "library.db"
        repo = self.repo = Repository(connect(self.db))
        self.book = repo.create_notebook("Biology", initials="BY", card_colour="#3b82f6").id
        self.tag = repo.create_tag("Exam soon", "tag_orange").id
        repo.set_notebook_tag(self.book, self.tag, True)
        self.first = repo.create_note(self.book, "Intro").id
        self.note = repo.create_note(self.book, "Cells").id
        self.last = repo.create_note(self.book, "Energy").id
        repo.update_note(self.note, source_file=f"notes/{self.note}/source.pdf")
        images = note_dir(folder, self.note) / "images"
        images.mkdir(parents=True)
        (images / "cell.png").write_bytes(PNG)
        (note_dir(folder, self.note) / "source.pdf").write_bytes(b"%PDF the lecture")
        self.card = repo.add_node(
            self.note, NodeType.HEADING, "Membrane", style=Style(card=True)
        ).id
        repo.add_node(self.note, NodeType.LINE, "Lets water through", parent_id=self.card)
        self.picture = repo.add_node(
            self.note,
            NodeType.IMAGE,
            "A cell",
            image_path=f"notes/{self.note}/images/cell.png",
        ).id
        self.energy = repo.add_node(self.last, NodeType.HEADING, "Mitochondria").id
        self.out = self.link(self.note, self.energy, "Mitochondria")
        self.into = self.link(self.last, self.card, "Membrane")
        self.other_book = repo.create_notebook("Physics").id
        self.other = repo.create_note(self.other_book, "Osmosis").id
        self.far = self.link(self.other, self.card, "Membrane")
        self.board = self.place(self.book, self.picture, self.card)
        self.other_board = self.place(self.other_book, self.picture)
        memory = Memory(Phase.REVIEW, 0, 5.0, 5.0, NOW + timedelta(days=3), NOW, NOW, 0)
        repo.record_review(self.card, Grade.GOOD, memory)
        repo.add_version(self.note)

    def link(self, note: int, target: int, text: str) -> int:
        mark = Mark(0, len(text), Link(target))
        return self.repo.add_node(note, NodeType.LINE, text, marks=(mark,)).id

    def place(self, book: int, *sources: int) -> int:
        info = self.repo.create_board(book, "Cell map")
        cards = tuple(Card(-n - 1, n * 260.0, 0, source=s) for n, s in enumerate(sources))
        self.repo.save_board(info.note_id, Board("Cell map", cards))
        return info.note_id

    def dump(self) -> dict[str, list[tuple[object, ...]]]:
        """Every table as it is stored, and every file."""
        conn = self.repo._conn
        names = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite%'"
                " AND name NOT LIKE 'nodes_fts%'"
            )
        ]
        found = {n: [tuple(r) for r in conn.execute(f"SELECT * FROM {n}")] for n in names}
        found["files"] = [
            (path.relative_to(self.folder).as_posix(), path.read_bytes())
            for path in sorted((self.folder / "notes").rglob("*"))
            if path.is_file()
        ]
        return found

    def restart(self) -> None:
        """The clean-up of a start, on a connection of its own as in the app."""
        repo = Repository(connect(self.db))
        Leftovers(repo, self.folder).remove()
        repo.close()

    def expire(self, days: int, now: datetime) -> set[int]:
        cutoff = bin_cutoff(days, now)
        assert cutoff is not None
        repo = Repository(connect(self.db))
        try:
            return delete_expired(repo, self.folder, cutoff)
        finally:
            repo.close()


@pytest.fixture
def library(tmp_path: Path) -> Library:
    return Library(tmp_path)


def _kinds(library: Library) -> list[tuple[BinKind, int]]:
    return [(item.kind, item.id) for item in library.repo.list_bin()]


# Restore


@pytest.mark.parametrize("what", ["note", "notebook", "board"])
def test_what_is_restored_is_exactly_as_it_was(library: Library, what: str) -> None:
    repo, before = library.repo, library.dump()
    views = _views(library)
    if what == "notebook":
        repo.bin_notebook(library.book)
    else:
        repo.bin_note(library.note if what == "note" else library.board)
    assert library.dump() != before and _views(library) != views
    library.restart()
    assert library.dump()["files"] == before["files"]
    if what == "notebook":
        repo.restore_notebook(library.book)
    else:
        repo.restore_note(library.note if what == "note" else library.board)
    assert repo.list_bin() == []
    after = library.dump()
    # Boards are numbered with the notes, so restoring a note may close the gap of one.
    assert {k: v for k, v in after.items() if k != "notes"} == {
        k: v for k, v in before.items() if k != "notes"
    }
    assert _views(library) == views


def _views(library: Library) -> dict[str, object]:
    """What the app shows, place by place."""
    repo = library.repo
    return {
        "home": repo.notebook_summaries(),
        "notebooks": repo.list_notebooks(),
        "sidebar": [repo.list_notes(b) for b in (library.book, library.other_book)],
        "search": repo.search_notes("membrane"),
        "rows": repo.search("water"),
        "cards": [(c.node_id, c.memory) for c in repo.list_cards(paused=True)],
        "card box": repo.card_texts(),
        "backlinks": [repo.backlinks(n) for n in (library.note, library.last)],
        "picker": repo.link_choices("m", library.other, here=False),
        "targets": repo.link_targets([library.card, library.energy]),
        "boards": [(b.note_id, b.cards) for b in repo.list_boards()],
        "placed": repo.placed_rows([library.picture, library.card]),
        "tags": repo.tag_notebook_count(library.tag),
        "versions": [v.id for v in repo.list_versions(library.note)],
    }


def test_a_note_goes_back_between_the_notes_it_was_between(library: Library) -> None:
    repo, book = library.repo, library.book
    fourth = repo.create_note(book, "Fourth").id
    order = [library.first, library.note, library.last, fourth]
    for gone in (library.note, library.last):
        repo.bin_note(gone)
    repo.restore_note(library.last)
    repo.restore_note(library.note)
    assert [n.id for n in repo.list_notes(book)] == order
    repo.bin_note(library.note)
    repo.move_note(fourth, 0)  # the others are numbered anew
    repo.restore_note(library.note)
    ids = [n.id for n in repo.list_notes(book)]
    assert ids == [fourth, library.note, library.first, library.last]
    repo.bin_note(library.note)
    assert repo.create_note(book, "New").id != library.note  # its id is not given away


def test_a_notebook_comes_back_without_what_was_deleted_before_it(library: Library) -> None:
    repo = library.repo
    repo.bin_note(library.first, NOW - timedelta(days=2))
    repo.bin_notebook(library.book, NOW)
    notebook, note = repo.list_bin()
    assert (notebook.kind, notebook.notes, notebook.boards, notebook.earlier) == (
        BinKind.NOTEBOOK,
        2,
        1,
        1,
    )
    assert note.notebook_gone and note.notebook == "Biology" and note.notes == 2
    repo.restore_notebook(library.book)
    assert [n.id for n in repo.list_notes(library.book)] == [library.note, library.last]
    assert _kinds(library) == [(BinKind.NOTE, library.first)]


def test_a_note_brings_its_notebook_back(library: Library) -> None:
    repo = library.repo
    repo.bin_note(library.first)
    repo.bin_note(library.board)
    repo.bin_notebook(library.book)
    repo.restore_note(library.first)
    ids = [n.id for n in repo.list_notes(library.book)]
    assert ids == [library.first, library.note, library.last]
    assert _kinds(library) == [(BinKind.BOARD, library.board)]


def test_a_restore_that_fails_changes_nothing(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = library.repo
    repo.bin_note(library.note)
    repo.bin_notebook(library.book)
    before = library.dump()
    real = Repository._set_deleted

    def fail(self: Repository, table: str, row_id: int, when: datetime | None) -> None:
        if table == "notes":
            raise sqlite3.OperationalError("disk full")
        real(self, table, row_id, when)

    monkeypatch.setattr(Repository, "_set_deleted", fail)
    with pytest.raises(sqlite3.OperationalError):
        repo.restore_note(library.note)
    assert library.dump() == before


# Hidden everywhere else. ``whole``: with its notebook

both = pytest.mark.parametrize("whole", [False, True], ids=["note", "notebook"])


def _bin(library: Library, whole: bool) -> Repository:
    if whole:
        library.repo.bin_notebook(library.book)
    else:
        library.repo.bin_note(library.note)
    return library.repo


@both
def test_home_and_its_counts(library: Library, whole: bool) -> None:
    repo = _bin(library, whole)
    found = {s.notebook.id: (s.notes, s.figures) for s in repo.notebook_summaries()}
    assert found == {library.other_book: (1, 0)} | ({} if whole else {library.book: (2, 0)})
    assert repo.tag_notebook_count(library.tag) == (0 if whole else 1)


def test_the_date_on_a_card_is_not_that_of_a_note_in_the_bin(library: Library) -> None:
    repo = library.repo
    later = "2030-01-01T00:00:00Z"
    repo._conn.execute("UPDATE notes SET updated_at = ? WHERE id = ?", (later, library.note))
    book = next(s for s in repo.notebook_summaries() if s.notebook.id == library.book)
    assert book.last_changed == later
    repo.bin_note(library.note)
    book = next(s for s in repo.notebook_summaries() if s.notebook.id == library.book)
    assert book.last_changed < later


@both
def test_the_sidebar_and_opening(library: Library, whole: bool) -> None:
    repo = _bin(library, whole)
    shown = [n.id for n in repo.list_notes(library.book)]
    assert shown == ([] if whole else [library.first, library.last])
    assert repo.get_note(library.note) is None
    assert (repo.get_notebook(library.book) is None) is whole


def test_the_notebook_lists_of_import_and_the_workshop(library: Library) -> None:
    repo = _bin(library, True)
    assert [b.id for b in repo.list_notebooks()] == [library.other_book]


@both
def test_search(library: Library, whole: bool) -> None:
    repo = _bin(library, whole)
    found = repo.search_notes("membrane")
    assert library.note not in {n.note_id for n in found.notes}
    assert found.total == sum(len(n.rows) for n in found.notes)
    assert repo.search("water") == [] and repo.search("water", library.note) == []
    assert repo.search("water", skip_notebook=library.other_book) == []


@both
def test_flashcards_and_the_card_box(library: Library, whole: bool) -> None:
    repo = _bin(library, whole)
    assert repo.list_cards() == [] and repo.list_cards(library.book, paused=True) == []
    assert library.card not in repo.card_texts()


@both
def test_the_link_picker(library: Library, whole: bool) -> None:
    repo = _bin(library, whole)
    for words in ("", "membrane"):
        found = repo.link_choices(words, library.other, here=False)
        assert library.note not in {t.note_id for t in found.targets}
        here = repo.link_choices(words, library.last, here=True)
        assert library.note not in {t.note_id for t in here.targets}


@both
def test_links_and_backlinks(library: Library, whole: bool) -> None:
    repo = _bin(library, whole)
    assert repo.link_targets([library.card]) == {}  # as for a deleted row
    assert repo.lost_in([library.card]) == {library.card: library.note}
    assert repo.backlinks(library.last) == {}
    node = repo.get_node(library.far)
    assert node is not None and node.marks == (Mark(0, 8, Link(library.card)),)  # the link stays


@both
def test_boards(library: Library, whole: bool) -> None:
    repo = _bin(library, whole)
    placed = repo.placed_rows([library.picture])[library.picture]
    assert placed.deleted and placed.content == "A cell"
    ids = {b.note_id for b in repo.list_boards()}
    assert ids == ({library.other_board} if whole else {library.board, library.other_board})
    assert (repo.get_board(library.board) is None) is whole
    repo.bin_note(library.other_board)
    assert (
        repo.list_boards(library.other_book) == [] and repo.get_board(library.other_board) is None
    )


@both
def test_export(library: Library, whole: bool, tmp_path: Path) -> None:
    repo = _bin(library, whole)
    with pytest.raises(NotFoundError):
        export_note(repo, library.note, library.folder, tmp_path)
    assert list(tmp_path.glob("*.md")) == []
    board = repo.load_board(library.other_board)
    forest = export_forest(board, repo.placed_rows(board.sources()))
    text = to_markdown(forest)
    assert "Cells (deleted from its note)" in text  # as for a deleted row
    repo.restore_note(library.note)
    forest = export_forest(board, repo.placed_rows(board.sources()))
    assert "deleted from its note" not in to_markdown(forest)
    export_note(repo, library.note, library.folder, tmp_path)
    assert "Lets water through" in (tmp_path / "Cells.md").read_text(encoding="utf-8")


def test_duplicate_copies_nothing_from_the_bin(library: Library) -> None:
    repo = _bin(library, False)
    copy = duplicate_notebook(repo, library.book, library.folder)
    notes = repo.list_notes(copy.id)
    assert [n.title for n in notes] == ["Intro", "Energy"]
    links = [i.node for i in repo.load_tree(notes[1].id) if i.node.marks]
    repo.restore_note(library.note)
    (mark,) = links[0].marks  # it leads nowhere, also now that the row is back
    assert isinstance(mark.format, Link) and repo.link_targets([mark.format.target]) == {}
    (board,) = repo.list_boards(copy.id)
    loaded = repo.load_board(board.note_id)
    rows = repo.placed_rows(loaded.sources())
    assert [r.deleted for r in rows.values()] == [True, True]


def test_a_link_follows_a_title_changed_while_its_note_was_in_the_bin(library: Library) -> None:
    repo = _bin(library, False)
    nodes = Tree.from_forest(repo.load_tree(library.last)).nodes()
    changed = [replace(n, content="Powerhouse") if n.id == library.energy else n for n in nodes]
    repo.save_tree(library.last, Tree(changed))
    repo.restore_note(library.note)
    node = repo.get_node(library.out)
    assert node is not None and node.content == "Powerhouse"


# For good


def test_the_start_leaves_the_files_of_the_bin_alone_until_it_is_emptied(library: Library) -> None:
    repo, folder = library.repo, note_dir(library.folder, library.note)
    repo.bin_notebook(library.book)
    library.restart()
    assert (folder / "images" / "cell.png").is_file() and (folder / "source.pdf").is_file()
    gone = empty_bin(repo, repo.list_bin(), library.folder)
    assert gone == {library.first, library.note, library.last, library.board}
    assert not folder.exists() and repo.list_bin() == []
    rows = repo.placed_rows([library.picture])
    path = rows[library.picture].image_path  # Physics' board has a copy of its own (task 9.1)
    assert path is not None and path.startswith(f"notes/{library.other_board}/")
    assert (library.folder / path).read_bytes() == PNG
    library.restart()
    assert (library.folder / path).is_file()


def test_a_notebook_takes_the_note_deleted_before_it(library: Library) -> None:
    repo = library.repo
    repo.bin_note(library.note)
    repo.bin_notebook(library.book)
    notebook = repo.list_bin()[0]
    empty_bin(repo, [notebook], library.folder)
    assert repo.list_bin() == [] and not note_dir(library.folder, library.note).exists()


def test_the_whole_bin_is_emptied_or_nothing(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = library.repo
    repo.bin_note(library.first)
    repo.bin_note(library.note)
    before = library.dump()

    def fail(*args: object) -> str:
        raise OSError("disk full")

    monkeypatch.setattr("notes_helper.db.files.copy_picture", fail)
    with pytest.raises(OSError, match="disk full"):
        empty_bin(repo, repo.list_bin(), library.folder)
    assert library.dump() == before


def test_only_what_is_past_its_time_goes(library: Library) -> None:
    repo = library.repo
    repo.bin_note(library.note, NOW - timedelta(days=30))
    repo.bin_note(library.first, NOW - timedelta(days=29))
    assert library.expire(90, NOW) == set()
    assert library.expire(30, NOW) == {library.note}
    assert _kinds(library) == [(BinKind.NOTE, library.first)]
    assert not note_dir(library.folder, library.note).exists()


def test_a_notebook_past_its_time_goes_after_the_note_deleted_before_it(library: Library) -> None:
    repo = library.repo
    repo.bin_note(library.note, NOW - timedelta(days=50))
    repo.bin_notebook(library.book, NOW - timedelta(days=40))
    gone = library.expire(30, NOW)
    assert gone == {library.first, library.note, library.last, library.board}
    assert repo.list_bin() == [] and [b.id for b in repo.list_notebooks()] == [library.other_book]


def test_what_is_restored_meanwhile_stays(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The app is in use while the start deletes: the student may be quicker."""
    library.repo.bin_note(library.note, NOW - timedelta(days=50))
    real = Repository.write_lock

    def late(self: Repository) -> object:
        if library.repo.list_bin():
            library.repo.restore_note(library.note)
        return real(self)

    monkeypatch.setattr(Repository, "write_lock", late)
    assert library.expire(30, NOW) == set()
    assert library.repo.get_note(library.note) is not None
    assert (note_dir(library.folder, library.note) / "source.pdf").is_file()


def test_one_that_fails_is_told_and_the_others_go(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    repo = library.repo
    repo.bin_note(library.note, NOW - timedelta(days=50))  # Physics' board shows its picture
    repo.bin_note(library.first, NOW - timedelta(days=40))

    def fail(*args: object) -> str:
        raise OSError("disk full")

    monkeypatch.setattr("notes_helper.db.files.copy_picture", fail)
    told: list[Exception] = []
    gone = delete_expired(repo, library.folder, NOW - timedelta(days=30), failed=told.append)
    assert gone == {library.first} and [str(e) for e in told] == ["disk full"]
    assert _kinds(library) == [(BinKind.NOTE, library.note)]
    assert (note_dir(library.folder, library.note) / "images" / "cell.png").is_file()


@pytest.mark.parametrize(("days", "stays"), [(30, False), (90, True), (0, True)])
def test_the_start_of_the_app_empties_the_bin(
    qtbot: QtBot, library: Library, days: int, stays: bool
) -> None:
    """Away from the UI thread; with "never" nothing goes."""
    library.repo.bin_note(library.note, datetime.now(UTC) - timedelta(days=31))
    log = ErrorLog(library.folder / "errors.log", "test")
    cleanup = StartCleanup(library.db, library.folder, log, bin_days=days)
    gone: list[object] = []
    threads: list[object] = []
    real = cleanup._empty_bin

    def watched(stopped: Callable[[], bool]) -> None:
        threads.append(threading.current_thread())
        real(stopped)

    cleanup._empty_bin = watched  # type: ignore[method-assign]
    cleanup.notes_gone.connect(gone.append)
    with qtbot.waitSignal(cleanup.finished):
        cleanup.start()
    cleanup.shutdown()
    assert threads and threads[0] is not threading.main_thread()
    assert bool(library.repo.list_bin()) is stays
    assert note_dir(library.folder, library.note).exists() is stays
    assert gone == ([] if stays else [{library.note}])
    assert not (library.folder / "errors.log").exists()


def test_an_old_guide_goes_at_once_with_its_notes_in_the_bin(library: Library) -> None:
    library.repo.bin_note(library.note)
    delete_notebook(library.repo, library.book, library.folder)
    assert library.repo.list_bin() == [] and not note_dir(library.folder, library.note).exists()


# Older libraries and backups


def test_a_library_of_1_4_0_opens_with_all_its_notes(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "library.db", isolation_level=None)
    migrate(conn, MIGRATIONS[:22])  # as 1.4.0 left it
    conn.execute("INSERT INTO notebooks(name) VALUES ('Physics')")
    conn.execute("INSERT INTO notes(notebook_id, title, position) VALUES (1, 'Waves', 0)")
    conn.execute("INSERT INTO notes(notebook_id, title, position) VALUES (1, 'Map', 1)")
    conn.execute("INSERT INTO boards(note_id) VALUES (2)")
    conn.execute("INSERT INTO nodes(note_id, position, type, content) VALUES (1, 0, 'line', 'A')")
    conn.close()
    conn = connect(tmp_path / "library.db")
    repo = Repository(conn)
    assert current_version(conn) == len(MIGRATIONS) >= 23
    (book,) = repo.notebook_summaries()
    assert (book.notebook.name, book.notes) == ("Physics", 1)
    assert [n.title for n in repo.list_notes(1)] == ["Waves"]
    assert [b.title for b in repo.list_boards()] == ["Map"]
    assert repo.list_bin() == [] and len(repo.search("A")) == 1
    conn.close()


def test_the_bin_survives_a_backup_and_a_restore(library: Library, tmp_path: Path) -> None:
    repo = library.repo
    repo.bin_note(library.note)
    before, files = repo.list_bin(), library.dump()["files"]
    saved = create_backup(library.folder, tmp_path / "backups", app_version="test")
    empty_bin(repo, repo.list_bin(), library.folder)
    repo.close()
    _restore(library.folder, saved)
    library.repo = Repository(connect(library.db))
    assert library.repo.list_bin() == before and library.dump()["files"] == files
    library.repo.restore_note(library.note)
    assert library.repo.get_note(library.note) is not None


def _restore(folder: Path, saved: Path) -> None:
    stage_restore(saved, folder)
    result = apply_pending_restore(folder)
    assert result is not None and result.restored is not None


# What it says


def _item(kind: BinKind = BinKind.NOTE, days: int = 0, **more: object) -> BinItem:
    fields: dict[str, object] = {"notebook": "Law"} | more
    return BinItem(kind, 1, "Offer", NOW - timedelta(days=days), **fields)  # type: ignore[arg-type]


def test_the_days_left() -> None:
    assert [days_left(_item(days=d), 30, NOW) for d in (0, 4, 27, 30, 45)] == [30, 26, 3, 0, 0]
    assert days_left(_item(days=400), 0, NOW) is None and left_text(None) == ""
    assert days_left(_item(days=-2), 30, NOW) == 30  # the clock was set back
    texts = [left_text(n) for n in (2, 1, 0)]
    assert texts == ["2 days left", "1 day left", "Goes at the next start"]
    assert bin_cutoff(0, NOW) is None and bin_cutoff(7, NOW) == NOW - timedelta(days=7)


def test_the_day_it_was_deleted() -> None:
    days = [day_text(NOW - timedelta(days=d), NOW) for d in (0, 1, 4, 400)]
    assert days == ["today", "yesterday", "28 Dec", "27 Nov 2025"]


def test_the_lines_and_questions() -> None:
    gone = _item(notebook_gone=True, notes=6, boards=1)
    book = _item(BinKind.NOTEBOOK, notes=6, boards=1, earlier=1)
    board = _item(BinKind.BOARD)
    assert where_text(_item(), NOW) == "Note in Law, deleted today"
    assert where_text(gone, NOW) == "Note in Law, which is in the bin too, deleted today"
    assert where_text(board, NOW) == "Concept map in Law, deleted today"
    assert where_text(book, NOW) == "Notebook with 6 notes and 1 concept map, deleted today"
    assert where_text(_item(BinKind.NOTEBOOK), NOW) == "Empty notebook, deleted today"
    assert to_bin_text("Offer", 30) == (
        "“Offer” goes to the bin on the Notebooks screen. You can get it back for 30 days."
    )
    assert to_bin_text("Offer", 0) == (
        "“Offer” goes to the bin on the Notebooks screen, and stays there until you empty it."
    )
    assert notebook_to_bin_text("Law", 6, 1, 30) == (
        "“Law” with its 6 notes and 1 concept map goes to the bin. You can get it back for 30 days."
    )
    assert notebook_to_bin_text("Law", 0, 0, 7) == (
        "“Law” goes to the bin. You can get it back for 7 days."
    )
    assert restore_both_text(gone) == (
        "“Offer” belongs to Law, which is in the bin. Both come back, with the 6 notes and 1 "
        "concept map Law had."
    )
    assert restored_text(_item()) == "“Offer” is back in Law."
    assert restored_text(gone) == "“Offer” is back, and so is Law."
    assert restored_text(book) == "“Offer” is back."
    assert for_good_text(_item(source_file="notes/1/source.pdf")) == (
        "“Offer” and its copy of the PDF will be deleted. This cannot be undone."
    )
    assert for_good_text(book) == (
        "“Offer” and its 6 notes and 1 concept map will be deleted. So will 1 item deleted from "
        "it before. This cannot be undone."
    )
    assert empty_text([gone, _item(), book, board]) == (
        "2 notes, 1 notebook and 1 concept map will be deleted for good. This cannot be undone."
    )
    assert empty_text([board]) == ("1 concept map will be deleted for good. This cannot be undone.")

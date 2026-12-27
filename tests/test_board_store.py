"""Concept map boards in the library (task 8.11): migration 16, storing, drafts, versions,
search, copying a notebook, and a placed row that is deleted, undone or restored."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from notes_helper.core.board import Arrow, Board, Card, Line
from notes_helper.core.history import DropBlock, EditSession, SetContent
from notes_helper.core.model import NodeType, Note
from notes_helper.core.tree import Tree
from notes_helper.db import connect, migrate
from notes_helper.db.cleanup import Leftovers
from notes_helper.db.files import duplicate_notebook
from notes_helper.db.migrations import MIGRATIONS
from notes_helper.db.repository import NotFoundError, Repository


@pytest.fixture
def repo() -> Repository:
    return Repository(connect())


@pytest.fixture
def note(repo: Repository) -> Note:
    book = repo.create_notebook("Biology")
    note = repo.create_note(book.id, "Lecture 1")
    top = repo.add_node(note.id, NodeType.HEADING, "Mitochondria", source_page=4)
    repo.add_node(note.id, NodeType.LINE, "They make ATP", parent_id=top.id)
    repo.add_node(note.id, NodeType.HEADING, "Ribosomes")
    repo.add_version(note.id)
    return note


def _tree(repo: Repository, note: Note) -> Tree:
    return Tree.from_forest(repo.load_tree(note.id))


def _id(repo: Repository, note: Note, text: str) -> int:
    return next(n.id for n in _tree(repo, note).walk() if n.content == text)


def _placed_board(repo: Repository, note: Note) -> tuple[int, int]:
    """A stored board with one own card joined to the placed row "Mitochondria"."""
    info = repo.create_board(note.notebook_id, "Cell energy")
    source = _id(repo, note, "Mitochondria")
    repo.save_board(
        info.note_id,
        Board(
            "Cell energy",
            (Card(-1, 10.5, 20, "Powerhouse"), Card(-2, 300, -40, source=source)),
            (Line(-1, -2, "is", Arrow.TO),),
        ),
    )
    return info.note_id, source


# Migration 16


def test_the_migration_keeps_every_row_and_its_children() -> None:
    conn = sqlite3.connect(":memory:", isolation_level=None)
    conn.execute("PRAGMA foreign_keys = ON")
    migrate(conn, MIGRATIONS[:15])
    conn.executescript(
        "INSERT INTO notebooks(name) VALUES ('A');"
        "INSERT INTO notes(notebook_id, title) VALUES (1, 'N');"
        "INSERT INTO nodes(id, note_id, parent_id, position, type, content, source_page, marks)"
        " VALUES (3, 1, NULL, 0, 'heading', 'cache', 2, '[]'), (9, 1, 3, 0, 'line', 'l1', 2, '[]');"
        "INSERT INTO nodes(id, note_id, position, type, content, graph)"
        " VALUES (12, 1, 1, 'image', 'curve', '{}');"
    )
    before = conn.execute("SELECT * FROM nodes ORDER BY id").fetchall()
    assert migrate(conn) == len(MIGRATIONS) - 15
    assert conn.execute("SELECT * FROM nodes ORDER BY id").fetchall() == before
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
    hits = conn.execute("SELECT rowid FROM nodes_fts WHERE nodes_fts MATCH 'cache'").fetchall()
    assert hits == [(3,)]
    conn.execute("DELETE FROM nodes WHERE id = 12")
    conn.execute("INSERT INTO nodes(note_id, position, type) VALUES (1, 1, 'line')")
    assert conn.execute("SELECT MAX(id) FROM nodes").fetchone() == (13,)  # 12 is never reused
    conn.execute("DELETE FROM nodes WHERE id = 3")
    assert conn.execute("SELECT id FROM nodes").fetchall() == [(13,)]


# Storing


def test_a_board_is_stored_and_read_back(repo: Repository, note: Note) -> None:
    board_id, source = _placed_board(repo, note)
    board = repo.load_board(board_id)
    own, placed = board.cards
    assert own.id > 0 and (own.x, own.y, own.text) == (10.5, 20, "Powerhouse")
    assert (placed.x, placed.y, placed.source, placed.text) == (300, -40, source, "")
    assert board.lines == (Line(own.id, placed.id, "is", Arrow.TO),)
    moved = board.moved_by([own.id], 1, 1).with_cards([Card(-1, 0, 0, "New")]).joined(-1, own.id)
    ids = repo.save_board(board_id, moved)
    assert repo.load_board(board_id) == moved.renumbered(ids)
    assert repo.save_board(board_id, moved.renumbered(ids).without([own.id])) == {}
    assert repo.load_board(board_id).lines == ()


def test_a_board_is_not_one_of_the_notes(repo: Repository, note: Note) -> None:
    board_id, _ = _placed_board(repo, note)
    assert [n.id for n in repo.list_notes(note.notebook_id)] == [note.id]
    (summary,) = repo.notebook_summaries()
    assert summary.notes == 1
    assert board_id in repo.note_ids()  # its files, if any, are not leftovers
    (info,) = repo.list_boards(note.notebook_id)
    assert (info.note_id, info.title, info.cards) == (board_id, "Cell energy", 2)
    assert repo.list_boards() == [info] and repo.is_board(board_id) and not repo.is_board(note.id)
    repo.delete_note(board_id)
    assert repo.list_boards() == []
    with pytest.raises(NotFoundError):
        repo.load_board(board_id)


def test_boards_do_not_shift_the_order_of_the_notes(repo: Repository, note: Note) -> None:
    repo.create_board(note.notebook_id, "Board")
    second = repo.create_note(note.notebook_id, "Lecture 2")
    assert [n.id for n in repo.move_note(second.id, 0)] == [second.id, note.id]


def test_search_finds_own_cards_on_the_board_and_a_placed_row_once(
    repo: Repository, note: Note
) -> None:
    board_id, _ = _placed_board(repo, note)
    (found,) = repo.search_notes("powerhouse").notes
    assert (found.note_id, found.board, found.title) == (board_id, True, "Cell energy")
    results = repo.search_notes("mitochondria")
    assert [(f.note_id, f.board) for f in results.notes] == [(note.id, False)]
    assert results.total == 1


def test_a_draft_of_a_board(repo: Repository, note: Note) -> None:
    board_id, _ = _placed_board(repo, note)
    assert repo.load_board_draft(board_id) is None
    board = repo.load_board(board_id).with_cards([Card(-1, 5, 6, "Draft")]).renamed("New name")
    repo.save_board_draft(board_id, board)
    draft = repo.load_board_draft(board_id)
    assert draft is not None and draft.board == board
    assert repo.load_board(board_id) != board
    repo.save_board(board_id, board)
    assert repo.load_board_draft(board_id) is None


def test_versions_of_a_board(repo: Repository, note: Note) -> None:
    board_id, source = _placed_board(repo, note)
    first = repo.load_board(board_id)
    (version,) = repo.list_versions(board_id)
    assert repo.version_board(version.id) == first
    repo.save_board(board_id, Board("Emptied"))
    latest, ids = repo.restore_version(version.id)
    assert set(ids) == set(first.ids())
    assert repo.load_board(board_id) == first.renumbered(ids)
    assert latest.restored_from is not None and len(repo.list_versions(board_id)) == 3
    (note_version,) = repo.list_versions(note.id)
    assert repo.version_board(note_version.id) is None
    assert repo.load_board(board_id).sources() == {source}


# A placed row follows its source


def _shown(repo: Repository, board_id: int) -> tuple[str, bool]:
    (row,) = repo.placed_rows(repo.load_board(board_id).sources()).values()
    return row.content, row.deleted


def test_a_placed_card_follows_edits_and_a_new_title(repo: Repository, note: Note) -> None:
    board_id, source = _placed_board(repo, note)
    session = EditSession(_tree(repo, note), title=note.title)
    session.push(SetContent(source, "Mitochondrion"))
    session.rename("Cells")
    repo.save_tree(note.id, session.save(), title=session.title)
    row = repo.placed_rows([source])[source]
    assert (row.content, row.note_title, row.source_page, row.deleted) == (
        "Mitochondrion",
        "Cells",
        4,
        False,
    )
    assert _shown(repo, board_id) == ("Mitochondrion", False)


def test_a_deleted_row_keeps_its_last_text(repo: Repository, note: Note) -> None:
    board_id, source = _placed_board(repo, note)
    repo.update_node(source, content="Last words")
    repo.delete_node(source)
    assert _shown(repo, board_id) == ("Last words", True)
    assert len(repo.load_board(board_id).lines) == 1
    new = repo.add_node(note.id, NodeType.LINE, "Another row")
    assert new.id != source  # so the card never shows a row that took its place
    assert _shown(repo, board_id) == ("Last words", True)


def test_a_child_row_goes_with_its_parent_and_with_its_note(repo: Repository, note: Note) -> None:
    info = repo.create_board(note.notebook_id, "B")
    child, other = _id(repo, note, "They make ATP"), _id(repo, note, "Ribosomes")
    repo.save_board(
        info.note_id, Board("B", (Card(-1, 0, 0, source=child), Card(-2, 0, 0, source=other)))
    )
    repo.delete_node(_id(repo, note, "Mitochondria"))
    rows = repo.placed_rows([child, other])
    assert (rows[child].deleted, rows[other].deleted) == (True, False)
    repo.update_note(note.id, title="Renamed")
    repo.delete_note(note.id)
    row = repo.placed_rows([other])[other]
    assert (row.deleted, row.content, row.note_title) == (True, "Ribosomes", "Renamed")


def _store(repo: Repository, note: Note, session: EditSession) -> None:
    session.renumber(repo.save_tree(note.id, session.save(), came_back=session.came_back))


def test_undoing_a_saved_deletion_links_the_card_again(repo: Repository, note: Note) -> None:
    board_id, source = _placed_board(repo, note)
    before = repo.load_board(board_id)
    session = EditSession(_tree(repo, note), title=note.title)
    session.push(DropBlock(source))
    _store(repo, note, session)
    assert _shown(repo, board_id) == ("Mitochondria", True)
    for text in ("Once", "Twice"):  # and again, with yet another id each time
        session.history.undo()
        _store(repo, note, session)
        now = _id(repo, note, "Mitochondria")
        assert now != source
        row = repo.placed_rows([source])[source]
        assert (row.node_id, row.deleted) == (now, False)
        session.history.redo()
        _store(repo, note, session)
        assert repo.placed_rows([source])[source].deleted, text
    assert repo.load_board(board_id) == before  # the board itself was never touched


def test_restoring_an_older_version_links_the_card_again(repo: Repository, note: Note) -> None:
    board_id, source = _placed_board(repo, note)
    (version,) = repo.list_versions(note.id)
    tree = _tree(repo, note)
    session = EditSession(tree, title=note.title)
    session.push(DropBlock(source))
    _store(repo, note, session)
    _, ids = repo.restore_version(version.id)
    row = repo.placed_rows([source])[source]
    assert (row.node_id, row.deleted) == (ids[source], False)
    repo.update_node(ids[source], content="Edited after it came back")
    assert _shown(repo, board_id) == ("Edited after it came back", False)
    # An older version of the board remembers the old id, and is right too.
    (board_version,) = repo.list_versions(board_id)
    old = repo.version_board(board_version.id)
    assert old is not None
    (shown,) = repo.placed_rows(old.sources()).values()
    assert shown.content == "Edited after it came back"


def test_a_row_of_another_note_does_not_take_a_card_over(repo: Repository, note: Note) -> None:
    _, source = _placed_board(repo, note)
    other = repo.create_note(note.notebook_id, "Lecture 2")
    repo.delete_node(source)
    session = EditSession(Tree(), note_id=other.id)
    ids = repo.save_tree(other.id, session.save(), came_back={source: -1})
    assert ids and repo.placed_rows([source])[source].deleted


# Copying a notebook, and tidying up


def test_a_copied_notebook_has_its_boards(repo: Repository, note: Note, tmp_path: Path) -> None:
    board_id, source = _placed_board(repo, note)
    lost = _id(repo, note, "Ribosomes")
    board = repo.load_board(board_id).with_cards([Card(-1, 1, 2, source=lost)])
    repo.save_board(board_id, board)
    repo.delete_node(lost)
    copy = duplicate_notebook(repo, note.notebook_id, tmp_path)
    (info,) = repo.list_boards(copy.id)
    copied = repo.load_board(info.note_id)
    assert [(c.x, c.y, c.text) for c in copied.cards] == [
        (c.x, c.y, c.text) for c in repo.load_board(board_id).cards
    ]
    assert [(ln.label, ln.arrow) for ln in copied.lines] == [("is", Arrow.TO)]
    (new_note,) = repo.list_notes(copy.id)
    placed, gone = (repo.placed_rows([c.source or 0])[c.source or 0] for c in copied.cards[1:])
    assert placed.note_id == new_note.id and placed.node_id != source and not placed.deleted
    assert gone.deleted and gone.content == "Ribosomes"
    repo.delete_notebook(note.notebook_id)
    Leftovers(repo, tmp_path).remove()
    assert repo.placed_rows([copied.cards[2].source or 0])  # the copy keeps its own text


def test_startup_forgets_only_what_no_board_shows(repo: Repository, note: Note) -> None:
    board_id, source = _placed_board(repo, note)
    (version,) = repo.list_versions(note.id)
    repo.delete_node(source)
    repo.restore_version(version.id)
    assert not repo.unplaced_rows()
    assert _shown(repo, board_id) == ("Mitochondria", False)
    repo.save_board(board_id, Board("Emptied"))  # a version still shows it
    assert not repo.unplaced_rows()
    repo.delete_note(board_id)
    assert len(repo.unplaced_rows()) == 2


def test_a_failed_save_changes_nothing(repo: Repository, note: Note) -> None:
    board_id, _ = _placed_board(repo, note)
    before = repo.load_board(board_id)
    with pytest.raises(ValueError):
        repo.save_board(board_id, before.with_cards([Card(999, 0, 0, "Unknown id")]))
    assert repo.load_board(board_id) == before and len(repo.list_versions(board_id)) == 1

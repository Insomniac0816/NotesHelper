"""Flashcards in the library (task 8.8): migration 17, finding the cards, storing and taking
back a grade, and what happens to a card when its row is deleted, undone, restored or copied."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from notes_helper.core.flashcards import Grade, Memory, review
from notes_helper.core.history import DropBlock, EditSession
from notes_helper.core.model import NodeType, Note, Style
from notes_helper.core.tree import Tree
from notes_helper.db import connect, migrate
from notes_helper.db.backup import apply_pending_restore, create_backup, stage_restore
from notes_helper.db.files import duplicate_notebook
from notes_helper.db.migrations import MIGRATIONS
from notes_helper.db.repository import NotFoundError, Repository

NOW = datetime(2026, 12, 24, 9, 30, 15, 123456, tzinfo=UTC)
CARD = Style(card=True)


@pytest.fixture
def repo() -> Repository:
    return Repository(connect())


def _question(repo: Repository, note: Note, text: str, answer: str | None = "Because") -> int:
    row = repo.add_node(note.id, NodeType.BLOCK, text, style=CARD)
    if answer is not None:
        repo.add_node(note.id, NodeType.LINE, answer, parent_id=row.id)
    return row.id


@pytest.fixture
def note(repo: Repository) -> Note:
    return repo.create_note(repo.create_notebook("Biology").id, "Cells")


def _tree(repo: Repository, note: Note) -> Tree:
    return Tree.from_forest(repo.load_tree(note.id))


def _store(repo: Repository, note: Note, session: EditSession) -> None:
    session.renumber(repo.save_tree(note.id, session.save(), came_back=session.came_back))


def _graded(repo: Repository, node_id: int, grade: Grade = Grade.EASY) -> Memory:
    memory = review(repo.card_memory(node_id), grade, NOW)
    repo.record_review(node_id, grade, memory)
    return memory


def _cards(repo: Repository, notebook_id: int | None = None) -> list[int]:
    return [card.node_id for card in repo.list_cards(notebook_id)]


# Migration 17


def test_upgrade_adds_empty_card_tables(tmp_path: Path) -> None:
    conn = sqlite3.connect(tmp_path / "library.db", isolation_level=None)
    migrate(conn, MIGRATIONS[:16])
    conn.executescript(
        "INSERT INTO notebooks(name) VALUES ('Old');"
        "INSERT INTO notes(notebook_id, title) VALUES (1, 'a');"
        "INSERT INTO nodes(note_id, position, type, content) VALUES (1, 0, 'line', 'kept');"
    )
    assert migrate(conn) == len(MIGRATIONS) - 16
    assert conn.execute("SELECT content, style FROM nodes").fetchall() == [("kept", "{}")]
    for table in ("cards", "card_rows", "card_reviews"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone() == (0,)
    conn.close()


def test_finding_the_cards_uses_the_index() -> None:
    conn = connect()
    plan = conn.execute(
        "EXPLAIN QUERY PLAN SELECT nodes.id FROM nodes JOIN notes ON notes.id = nodes.note_id"
        " WHERE json_extract(style, '$.card') = 1"
    ).fetchall()
    assert any("nodes_cards" in str(tuple(row)) for row in plan)


# Finding cards


def test_cards_come_in_reading_order(repo: Repository, note: Note) -> None:
    second = _question(repo, note, "Second")
    inner = repo.add_node(note.id, NodeType.LINE, "Inner", parent_id=second, style=CARD)
    repo.add_node(note.id, NodeType.LINE, "Its answer", parent_id=inner.id)
    first = repo.add_node(note.id, NodeType.LINE, "First", position=0, style=CARD)
    repo.add_node(note.id, NodeType.LINE, "Answer", parent_id=first.id)
    repo.update_node(second, position=5)
    other = repo.create_note(note.notebook_id, "Later note")
    last = _question(repo, other, "Last")
    assert _cards(repo) == [first.id, second, inner.id, last]
    card = repo.list_cards()[0]
    assert (card.note_id, card.notebook_id, card.memory) == (note.id, note.notebook_id, None)


def test_a_row_without_an_answer_is_skipped_until_it_has_one(repo: Repository, note: Note) -> None:
    row = _question(repo, note, "Why?", answer=None)
    assert _cards(repo) == []
    repo.add_node(note.id, NodeType.LINE, "Because", parent_id=row)
    assert _cards(repo) == [row]


def test_cards_of_one_notebook_and_without_the_guide(repo: Repository, note: Note) -> None:
    mine = _question(repo, note, "Mine")
    guide = repo.create_note(repo.create_notebook("Getting started").id, "Guide")
    theirs = _question(repo, guide, "Theirs")
    assert _cards(repo) == [mine, theirs]
    assert _cards(repo, guide.notebook_id) == [theirs]
    assert [c.node_id for c in repo.list_cards(without={guide.notebook_id})] == [mine]


# Grades


def test_a_grade_is_stored_and_survives_a_restart(tmp_path: Path) -> None:
    path = tmp_path / "library.db"
    conn = connect(path)
    repo = Repository(conn)
    note = repo.create_note(repo.create_notebook("Biology").id, "Cells")
    row = _question(repo, note, "Why?")
    first = _graded(repo, row)
    later = review(first, Grade.MISSED, first.due)
    repo.record_review(row, Grade.MISSED, later)
    conn.close()
    again = Repository(connect(path))
    assert again.card_memory(row) == later and later.lapses == 1
    assert again.list_cards()[0].memory == later
    assert [grade for _, grade in again.card_grades(row)] == [Grade.EASY, Grade.MISSED]


def test_cards_and_their_log_survive_a_backup(tmp_path: Path) -> None:
    library = tmp_path / "library"
    library.mkdir()
    conn = connect(library / "library.db")
    repo = Repository(conn)
    note = repo.create_note(repo.create_notebook("Biology").id, "Cells")
    row = _question(repo, note, "Why?")
    memory = _graded(repo, row)
    zip_path = create_backup(library, tmp_path / "b.zip")
    repo.record_review(row, Grade.MISSED, review(memory, Grade.MISSED, memory.due))
    conn.close()
    stage_restore(zip_path, library)
    result = apply_pending_restore(library)
    assert result is not None and not result.error
    conn = connect(library / "library.db")
    again = Repository(conn)
    assert again.list_cards()[0].memory == memory
    assert [grade for _, grade in again.card_grades(row)] == [Grade.EASY]
    conn.close()


def test_undo_takes_back_the_last_grade(repo: Repository, note: Note) -> None:
    row = _question(repo, note, "Why?")
    first = _graded(repo, row, Grade.GOOD)
    _graded(repo, row, Grade.GOOD)
    repo.undo_review(row, first)
    assert repo.card_memory(row) == first and len(repo.card_grades(row)) == 1
    repo.undo_review(row, None)
    assert repo.card_memory(row) is None and repo.card_grades(row) == []
    with pytest.raises(NotFoundError):
        repo.undo_review(row, None)


def test_moving_a_date_changes_nothing_else(repo: Repository, note: Note) -> None:
    one, two = _question(repo, note, "One?"), _question(repo, note, "Two?")
    memory, other = _graded(repo, one), _graded(repo, two)
    grades = repo.card_grades(one)
    later = memory.due + timedelta(days=5)
    repo.move_due({one: later})
    assert repo.card_memory(one) == replace(memory, due=later)
    assert repo.card_memory(two) == other and repo.card_grades(one) == grades
    repo.move_due({one: memory.due})
    assert repo.card_memory(one) == memory


def test_dates_are_moved_all_or_none(repo: Repository, note: Note) -> None:
    one, new = _question(repo, note, "One?"), _question(repo, note, "New?")
    memory = _graded(repo, one)
    with pytest.raises(NotFoundError):
        repo.move_due({one: memory.due + timedelta(days=5), new: NOW})
    assert repo.card_memory(one) == memory


def test_a_row_that_is_gone_cannot_be_graded(repo: Repository, note: Note) -> None:
    with pytest.raises(NotFoundError):
        repo.record_review(999, Grade.GOOD, review(None, Grade.GOOD, NOW))


# Its row changes


def test_editing_and_moving_a_row_keeps_its_dates(repo: Repository, note: Note) -> None:
    row = _question(repo, note, "Why?")
    memory = _graded(repo, row)
    parent = repo.add_node(note.id, NodeType.HEADING, "Part 2")
    repo.update_node(row, content="Why not?", parent_id=parent.id)
    assert repo.list_cards()[0].memory == memory


def test_no_card_for_a_while_goes_on_from_the_old_dates(repo: Repository, note: Note) -> None:
    row = _question(repo, note, "Why?")
    memory = _graded(repo, row)
    repo.update_node(row, style=Style())
    assert _cards(repo) == []
    repo.update_node(row, style=CARD)
    assert repo.list_cards()[0].memory == memory


def test_deleted_then_undone_past_a_save_and_again(repo: Repository, note: Note) -> None:
    row = _question(repo, note, "Why?")
    _question(repo, note, "Another")
    memory = _graded(repo, row)
    session = EditSession(_tree(repo, note), title=note.title)
    session.push(DropBlock(row))
    _store(repo, note, session)
    assert row not in _cards(repo) and repo.card_memory(row) == memory
    session.history.undo()
    _store(repo, note, session)
    back = _cards(repo)[0]
    assert back != row and repo.list_cards()[0].memory == memory
    session.history.redo()
    _store(repo, note, session)
    session.history.undo()
    _store(repo, note, session)
    assert repo.list_cards()[0].memory == memory and _cards(repo)[0] not in (row, back)


def test_an_older_version_brings_a_card_back_with_its_dates(repo: Repository, note: Note) -> None:
    row = _question(repo, note, "Why?")
    version = repo.add_version(note.id)
    memory = _graded(repo, row)
    for _ in range(2):  # the second time from an id two lives back
        repo.delete_node(repo.list_cards()[0].node_id)
        assert _cards(repo) == []
        repo.restore_version(version.id)
        assert [card.memory for card in repo.list_cards()] == [memory]
    # A grade given since goes to the same card.
    now = _cards(repo)[0]
    better = review(memory, Grade.GOOD, NOW + timedelta(days=9))
    repo.record_review(now, Grade.GOOD, better)
    assert len(repo.card_grades(now)) == 2


def test_a_copied_notebook_has_the_cards_as_new_ones(
    repo: Repository, note: Note, tmp_path: Path
) -> None:
    row = _question(repo, note, "Why?")
    memory = _graded(repo, row)
    copy = duplicate_notebook(repo, note.notebook_id, tmp_path)
    assert [card.memory for card in repo.list_cards(copy.id)] == [None]
    assert [card.memory for card in repo.list_cards(note.notebook_id)] == [memory]

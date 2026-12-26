"""What the Card box stores (task 9.12): paused cards (migration 19), cards that start again
as new, and what becomes of both when a row is deleted, undone or copied."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from notes_helper.core.flashcards import Grade, Memory, review
from notes_helper.core.history import DropBlock, EditSession
from notes_helper.core.model import NodeType, Note, Style
from notes_helper.core.tree import Tree
from notes_helper.db import connect, migrate
from notes_helper.db.migrations import MIGRATIONS
from notes_helper.db.repository import NotFoundError, Repository

NOW = datetime(2026, 12, 24, 9, 30, tzinfo=UTC)


@pytest.fixture
def repo() -> Repository:
    return Repository(connect())


@pytest.fixture
def note(repo: Repository) -> Note:
    return repo.create_note(repo.create_notebook("Biology").id, "Cells")


def question(repo: Repository, note: Note, text: str) -> int:
    row = repo.add_node(note.id, NodeType.BLOCK, text, style=Style(card=True))
    repo.add_node(note.id, NodeType.LINE, "Because", parent_id=row.id)
    return row.id


def graded(repo: Repository, node_id: int) -> Memory:
    memory = review(repo.card_memory(node_id), Grade.EASY, NOW)
    repo.record_review(node_id, Grade.EASY, memory)
    return memory


def listed(repo: Repository, *, paused: bool = False) -> dict[int, bool]:
    return {c.node_id: c.paused for c in repo.list_cards(paused=paused)}


def store(repo: Repository, note: Note, session: EditSession) -> None:
    session.renumber(repo.save_tree(note.id, session.save(), came_back=session.came_back))


def test_an_older_library_gets_the_table() -> None:
    conn = sqlite3.connect(":memory:", isolation_level=None)
    migrate(conn, MIGRATIONS[:18])
    conn.executescript(
        "INSERT INTO notebooks(name) VALUES ('Old');"
        "INSERT INTO notes(notebook_id, title) VALUES (1, 'a');"
        "INSERT INTO nodes(note_id, position, type, content) VALUES (1, 0, 'line', 'kept');"
    )
    assert migrate(conn) == len(MIGRATIONS) - 18
    assert conn.execute("SELECT content FROM nodes").fetchall() == [("kept",)]
    assert conn.execute("SELECT COUNT(*) FROM paused_cards").fetchone() == (0,)
    conn.close()


def test_a_paused_card_is_listed_only_when_asked_for(repo: Repository, note: Note) -> None:
    one, two = question(repo, note, "One"), question(repo, note, "Two")
    memory = graded(repo, one)
    repo.pause_cards([one], True)
    repo.pause_cards([one], True)  # again: no harm
    assert listed(repo) == {two: False}
    assert listed(repo, paused=True) == {one: True, two: False}
    assert repo.card_memory(one) == memory  # its date stays
    repo.pause_cards([one], False)
    assert listed(repo) == {one: False, two: False}
    with pytest.raises(NotFoundError):
        repo.pause_cards([9999], True)


def test_a_card_starts_again_as_new_and_back(repo: Repository, note: Note) -> None:
    one, two = question(repo, note, "One"), question(repo, note, "Two")
    memory = graded(repo, one)
    links = repo.forget_cards([one, two])
    assert repo.card_memory(one) is None
    repo.remember_cards(links)
    assert repo.card_memory(one) == memory
    assert repo.card_memory(two) is None


def test_a_forgotten_card_learns_afresh(repo: Repository, note: Note) -> None:
    one = question(repo, note, "One")
    graded(repo, one)
    repo.forget_cards([one])
    again = review(None, Grade.EASY, NOW + timedelta(days=1))
    repo.record_review(one, Grade.EASY, again)
    assert repo.card_memory(one) == again


@pytest.mark.parametrize("resumed", [False, True])
def test_a_paused_row_that_undo_brings_back_is_still_paused(
    repo: Repository, note: Note, resumed: bool
) -> None:
    one = question(repo, note, "One")
    graded(repo, one)
    repo.pause_cards([one], True)
    session = EditSession(Tree.from_forest(repo.load_tree(note.id)), title=note.title)
    session.push(DropBlock(one))
    store(repo, note, session)
    assert listed(repo, paused=True) == {}
    session.history.undo()
    store(repo, note, session)
    (back,) = listed(repo, paused=True)
    assert back != one
    assert listed(repo, paused=True) == {back: True}
    if resumed:
        repo.pause_cards([back], False)
        assert listed(repo) == {back: False}


def test_the_texts_are_one_line_with_the_notes_title(repo: Repository, note: Note) -> None:
    one = question(repo, note, "One\nmore")
    repo.add_node(note.id, NodeType.LINE, "No card")
    (node_id, (text, title)), *others = repo.card_texts().items()
    assert not others
    assert (node_id, title) == (one, "Cells")
    assert "\n" not in text and text.startswith("One")

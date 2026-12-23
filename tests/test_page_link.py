"""Linking rows to a PDF page (task 8.16), without Qt: the command and its undo, one row and
several, children untouched, the page typed, and what the row's menu offers."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest

from notes_helper.core.editing import edit_summary
from notes_helper.core.history import EditSession, SetSourcePage
from notes_helper.core.model import NodeType
from notes_helper.core.page_link import (
    CHANGE_LABEL,
    CHANGE_STEP,
    LINK_LABEL,
    LINK_STEP,
    UNLINK_STEP,
    LinkChoices,
    link_choices,
    page_from_text,
    popup_title,
    range_error,
    set_page,
)
from notes_helper.core.tree import Tree, TreeError, set_source_page
from notes_helper.db import Repository, connect


@pytest.fixture
def repo(tmp_path: Path) -> Iterator[Repository]:
    connection = connect(tmp_path / "library.db")
    yield Repository(connection)
    connection.close()


class Note:
    """Block "Location" (page 3) with a line typed by the student, one from page 4 and one
    from page 5."""

    def __init__(self, repo: Repository) -> None:
        self.repo = repo
        book = repo.create_notebook("Memory")
        self.id = repo.create_note(book.id, "Memory").id
        self.block = repo.add_node(self.id, NodeType.BLOCK, "Location", source_page=3).id
        self.typed, self.four, self.five = (
            repo.add_node(self.id, NodeType.LINE, text, parent_id=self.block, source_page=page).id
            for text, page in (("typed", None), ("four", 4), ("five", 5))
        )
        self.tree = Tree.from_forest(repo.load_tree(self.id))
        self.session = EditSession(self.tree, title="Memory", note_id=self.id)

    def set_page(self, ids: tuple[int, ...], page: int | None) -> str:
        commands, label = set_page(self.session.tree, ids, page)
        if commands:
            self.session.push_all(label, commands)
        return label

    def pages(self, tree: Tree | None = None) -> list[int | None]:
        """The pages of the block, "typed", "four" and "five"."""
        return [n.source_page for n in (self.session.tree if tree is None else tree).walk()]


@pytest.fixture
def note(repo: Repository) -> Note:
    return Note(repo)


# The command


def test_a_typed_row_is_linked_and_undo_and_redo_follow(note: Note) -> None:
    assert note.set_page((note.typed,), 12) == LINK_STEP
    assert note.pages() == [3, 12, 4, 5]
    assert note.session.changed
    assert note.session.history.undo_label == LINK_STEP
    note.session.history.undo()
    assert note.pages() == [3, None, 4, 5] and not note.session.changed
    note.session.history.redo()
    assert note.pages() == [3, 12, 4, 5]


def test_a_block_is_linked_without_its_children(note: Note) -> None:
    assert note.set_page((note.block,), 9) == CHANGE_STEP
    assert note.pages() == [9, None, 4, 5]
    assert note.set_page((note.block,), None) == UNLINK_STEP
    assert note.pages() == [None, None, 4, 5]


def test_several_rows_are_one_undo_step(note: Note) -> None:
    assert note.set_page((note.five, note.block, note.typed), 7) == LINK_STEP
    assert note.pages() == [7, 7, 4, 7]
    note.session.history.undo()
    assert note.pages() == [3, None, 4, 5]
    assert not note.session.history.can_undo

    assert note.set_page((note.typed, note.four, note.five), None) == UNLINK_STEP
    assert note.pages() == [3, None, None, None]
    note.session.history.undo()
    assert note.pages() == [3, None, 4, 5]
    assert not note.session.history.can_undo


def test_rows_with_that_page_already_are_no_step(note: Note) -> None:
    assert set_page(note.tree, (note.four,), 4)[0] == []
    assert set_page(note.tree, (note.typed,), None)[0] == []
    assert set_page(note.tree, (999,), 4)[0] == []  # a row that is gone
    commands, label = set_page(note.tree, (note.four, note.five), 4)
    assert commands == [SetSourcePage(note.five, 4, label=CHANGE_STEP)] and label == CHANGE_STEP


def test_a_page_below_one_is_refused(note: Note) -> None:
    with pytest.raises(TreeError):
        set_source_page(note.tree, note.typed, 0)
    assert set_source_page(note.tree, note.four, 4) is note.tree


# An edit like any other


def test_a_link_counts_as_an_edit_of_its_row_alone(note: Note) -> None:
    note.set_page((note.block,), 9)
    summary = edit_summary(note.tree, note.session.tree)
    assert summary.marked == {note.block}
    assert summary.text == "1 edited"


def test_cancel_takes_it_back_and_save_draft_and_versions_keep_it(note: Note) -> None:
    repo, session = note.repo, note.session
    repo.add_version(note.id)
    note.set_page((note.typed,), 12)
    assert note.pages(session.cancel()) == [3, None, 4, 5]
    assert note.pages() == [3, None, 4, 5]

    note.set_page((note.typed, note.four), 12)
    repo.save_draft(note.id, session.title, session.tree)
    draft = repo.load_draft(note.id)
    assert draft is not None and note.pages(Tree(draft.nodes)) == [3, 12, 12, 5]

    repo.save_tree(note.id, session.save())  # and a version of it
    assert note.pages(Tree.from_forest(repo.load_tree(note.id))) == [3, 12, 12, 5]
    new, old = repo.list_versions(note.id)
    assert note.pages(repo.version_tree(new.id)) == [3, 12, 12, 5]
    repo.restore_version(old.id)
    assert note.pages(Tree.from_forest(repo.load_tree(note.id))) == [3, None, 4, 5]


# The page typed


@pytest.mark.parametrize(
    ("text", "page"),
    [("1", 1), ("48", 48), (" 12 ", 12), ("007", 7), ("\uff11\uff12", 12)],
)
def test_pages_in_range(text: str, page: int) -> None:
    assert page_from_text(text, 48) == page


@pytest.mark.parametrize("text", ["", " ", "0", "49", "-3", "+3", "1.5", "1_0", "x", "12a", "²"])
def test_anything_else_is_refused(text: str) -> None:
    assert page_from_text(text, 48) is None


def test_the_words_shown() -> None:
    assert range_error(48) == "Enter a page from 1 to 48"
    assert popup_title(1, change=False) == "Link to PDF page"
    assert popup_title(3, change=False) == "Link 3 rows to PDF page"
    assert popup_title(1, change=True) == "Change page"
    assert popup_title(3, change=True) == "Change page of 3 rows"


# What the menu offers


def test_the_choices_follow_the_rows_picked() -> None:
    assert link_choices([None]) == LinkChoices(LINK_LABEL, unlink=False)
    assert link_choices([None, None]) == LinkChoices(LINK_LABEL, unlink=False)
    assert link_choices([4]) == LinkChoices(CHANGE_LABEL, unlink=True)
    assert link_choices([4, 5]) == LinkChoices(CHANGE_LABEL, unlink=True)
    assert link_choices([None, 5]) == LinkChoices(LINK_LABEL, unlink=True)

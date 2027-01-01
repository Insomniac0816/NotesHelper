"""Task 8.8: making a row a flashcard in a note, in edit mode and while reading. Real clicks
and keys, and where the focus ends up."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.history import EditSession
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.toolbar import (
    CARD_LABEL,
    NO_ANSWER_TEXT,
    NO_CARD_LABEL,
    card_state,
    is_card,
    set_card,
)
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui import shortcuts
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.reader_cards import PICK_A_CARD_TEXT
from notes_helper.ui.reader.reader_screen import ReaderScreen

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
CARD_KEYS = shortcuts.tip_text("Ctrl+Shift+D")  # as this system writes it

# The commands


def _node(id: int, parent: int | None, position: int, type: NodeType, text: str) -> Node:
    return Node(id, 1, parent, position, type, text, Style(), None, None)


def _tree() -> Tree:
    """1 heading > 2 block > 3 line, 4 line; 5 block with nothing under it."""
    return Tree(
        [
            _node(1, None, 0, NodeType.HEADING, "Glycolysis"),
            _node(2, 1, 0, NodeType.BLOCK, "What does it make?"),
            _node(3, 2, 0, NodeType.LINE, "2 pyruvate"),
            _node(4, 2, 1, NodeType.LINE, "2 ATP"),
            _node(5, 1, 1, NodeType.BLOCK, "Alone"),
        ]
    )


def _apply(tree: Tree, ids: tuple[int, ...], card: bool) -> Tree:
    for command in set_card(tree, ids, card):
        tree = command.apply(tree)
    return tree


def test_only_rows_with_an_answer_become_cards() -> None:
    tree = _tree()
    assert card_state(tree, (3, 5)) is None and card_state(tree, (2, 3)) is False
    made = _apply(tree, (1, 2, 3, 5), True)
    assert [i for i in range(1, 6) if is_card(made, i)] == [1, 2]
    assert made[3].style.card is None and made[5].style.card is None
    assert card_state(made, (1, 2, 3)) is True
    assert not set_card(made, (1, 2, 3), True)  # nothing left to change


def test_a_mixed_selection_is_made_cards_and_then_none() -> None:
    made = _apply(_tree(), (2,), True)
    assert card_state(made, (1, 2)) is False
    assert _apply(_apply(made, (1, 2), True), (1, 2), False) == _tree()


def test_several_cards_are_one_undo_step() -> None:
    session = EditSession(_tree(), title="T")
    session.push_all(CARD_LABEL, set_card(session.tree, (1, 2), True))
    assert session.history.undo_label == CARD_LABEL
    session.history.undo()
    assert session.tree == _tree() and not session.history.can_undo


# In a note


@dataclass
class App:
    window: MainWindow
    reader: ReaderScreen
    repo: Repository
    book: int
    note: int
    heading: int
    question: int
    answer: int
    alone: int

    def stored(self, node_id: int) -> bool:
        node = self.repo.get_node(node_id)
        assert node is not None
        return node.style.card is True

    def click(self, node_id: int) -> None:
        row = self.reader.note_view.row(node_id)
        assert row is not None
        QTest.mouseClick(row, LEFT, pos=QPoint(60, row.height() // 2))

    def press(self) -> None:
        focus = QApplication.focusWidget()
        assert focus is not None
        QTest.keyClick(focus, Qt.Key.Key_D, CTRL | SHIFT)

    def marked(self, node_id: int) -> bool:
        row = self.reader.note_view.row(node_id)
        assert row is not None
        return row.is_card and not row.card_rect().isEmpty()

    def focus_on(self, node_id: int) -> bool:
        row = self.reader.note_view.row(node_id)
        focus = QApplication.focusWidget()
        return row is not None and focus is not None and (row is focus or row.isAncestorOf(focus))


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> Iterator[App]:
    db_path = tmp_path / "library.db"
    repo = Repository(connect(db_path))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MainWindow(
        ImportScreen(repo, db_path, tmp_path),
        notebooks_screen=NotebooksScreen(repo, tmp_path, settings=settings),
    )
    qtbot.addWidget(window)
    window.resize(1280, 800)
    book = repo.create_notebook("Biology")
    note = repo.create_note(book.id, "Cells")
    chapter = repo.add_node(note.id, NodeType.CHAPTER, "Cellular respiration")
    heading = repo.add_node(note.id, NodeType.HEADING, "Glycolysis", parent_id=chapter.id)
    question = repo.add_node(
        note.id, NodeType.BLOCK, "What does glycolysis make?", parent_id=heading.id
    )
    answer = repo.add_node(note.id, NodeType.LINE, "2 pyruvate", parent_id=question.id)
    alone = repo.add_node(note.id, NodeType.BLOCK, "ATP is energy", parent_id=heading.id)
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    window.open_notebook(book.id, note.id)
    reader = window.reader
    assert reader is not None
    yield App(window, reader, repo, book.id, note.id, heading.id, question.id, answer.id, alone.id)
    reader.leave_edit_mode()
    window.close()


def _menu_action(menu: QMenu, name: str) -> str | None:
    return next((a.text() for a in menu.actions() if a.objectName() == name), None)


def test_the_key_is_on_the_shortcuts_card_and_clashes_with_nothing() -> None:
    assert shortcuts.shortcut("flashcard").keys == ("Ctrl+Shift+D",)
    assert shortcuts.default_clashes() == []


def test_the_key_makes_a_card_while_reading_and_takes_it_off(app: App) -> None:
    app.click(app.question)
    versions = len(app.repo.list_versions(app.note))
    app.press()
    assert app.stored(app.question) and app.marked(app.question)
    assert app.focus_on(app.question) and not app.reader.is_editing()
    assert len(app.repo.list_versions(app.note)) == versions  # too small for its own
    assert [c.node_id for c in app.repo.list_cards(app.book)] == [app.question]
    app.press()
    assert not app.stored(app.question) and not app.marked(app.question)
    assert app.focus_on(app.question)


def test_a_row_with_no_answer_says_what_to_do(app: App) -> None:
    app.click(app.alone)
    app.press()
    notice = app.reader.card_notice
    assert notice.isVisible() and notice.label.text() == NO_ANSWER_TEXT
    assert not app.stored(app.alone) and app.focus_on(app.alone)
    app.click(app.question)
    app.press()
    assert not notice.isVisible() and app.stored(app.question)


def test_with_no_row_in_use_it_asks_for_one(app: App) -> None:
    app.reader.note_view.setFocus()
    app.press()
    assert app.reader.card_notice.label.text() == PICK_A_CARD_TEXT
    assert app.reader.note_view.isAncestorOf(app.window.focusWidget())


def test_edit_mode_makes_every_selected_row_a_card_in_one_step(app: App, qtbot: QtBot) -> None:
    reader = app.reader
    assert reader.enter_edit_mode() and reader.editor is not None
    reader.note_view.select_nodes([app.heading, app.question, app.alone])
    row = reader.note_view.row(app.heading)
    assert row is not None
    row.setFocus()
    app.press()
    assert app.marked(app.heading) and app.marked(app.question) and not app.marked(app.alone)
    assert not app.stored(app.question)  # not before Done
    reader.editing.undo()
    assert not app.marked(app.heading) and not app.marked(app.question)
    reader.editing.redo()
    assert reader.save_edits()
    assert app.stored(app.heading) and app.stored(app.question)


def test_typing_goes_on_after_the_key(app: App) -> None:
    reader = app.reader
    assert reader.enter_edit_mode()
    reader.note_view.edit(app.question, 4)
    inline = reader.note_view.editor
    assert inline is not None and inline.hasFocus()
    app.press()
    assert app.marked(app.question)
    now = reader.note_view.editor
    assert now is not None and now.hasFocus() and now.isVisible()
    QTest.keyClicks(now, "X")
    assert reader.editor is not None
    assert "X" in reader.editor.tree[app.question].content
    row = reader.note_view.row(app.question)
    assert row is not None and row.card_rect().left() >= row.editor_rect().right()


def test_a_card_made_while_reading_can_be_undone_when_editing(app: App) -> None:
    reader = app.reader
    assert reader.enter_edit_mode()
    reader.note_view.edit(app.answer, 0)
    assert reader.note_view.editor is not None
    QTest.keyClicks(reader.note_view.editor, "X")
    assert reader.save_edits()
    app.click(app.question)
    app.press()
    assert app.stored(app.question)
    assert reader.enter_edit_mode() and reader.editor is not None
    reader.editing.undo()  # the card
    assert not app.marked(app.question)
    assert reader.editor.tree[app.answer].content == "X2 pyruvate"
    reader.editing.undo()  # and the edit before it is still there to undo
    assert reader.editor.tree[app.answer].content == "2 pyruvate"


def test_the_row_menu_makes_drills_and_removes(app: App, qtbot: QtBot) -> None:
    view = app.reader.note_view
    row, heading = view.row(app.question), view.row(app.heading)
    assert row is not None and heading is not None
    menu = view.menus.row_menu(row)
    assert _menu_action(menu, "makeCard") == f"{CARD_LABEL}\t{CARD_KEYS}"
    assert _menu_action(menu, "drillBranch") is None
    next(a for a in menu.actions() if a.objectName() == "makeCard").trigger()
    qtbot.waitUntil(lambda: app.stored(app.question))
    assert app.focus_on(app.question)
    row = view.row(app.question)
    assert row is not None
    assert _menu_action(view.menus.row_menu(row), "makeCard") == f"{NO_CARD_LABEL}\t{CARD_KEYS}"
    menu = view.menus.row_menu(heading)
    assert _menu_action(menu, "drillBranch") == "Drill this branch\t1 card"
    asked: list[tuple[object, ...]] = []
    app.reader.drill_requested.disconnect()
    app.reader.drill_requested.connect(lambda *what: asked.append(what))
    next(a for a in menu.actions() if a.objectName() == "drillBranch").trigger()
    qtbot.waitUntil(lambda: bool(asked))
    assert asked == [(app.book, app.note, app.heading)]


def test_the_header_menu_offers_drills_only_with_cards(app: App, qtbot: QtBot) -> None:
    reader = app.reader

    def drills() -> list[str]:
        reader.more.open_header_menu()
        texts = [a.text() for a in reader.more_menu.actions() if a.text().startswith("Drill")]
        reader.more_menu.close()
        return texts

    assert drills() == []
    app.click(app.question)
    app.press()
    other = app.repo.create_note(app.book, "Other")
    block = app.repo.add_node(other.id, NodeType.BLOCK, "Q", parent_id=None)
    app.repo.add_node(other.id, NodeType.LINE, "A", parent_id=block.id)
    tree = _apply(Tree.from_forest(app.repo.load_tree(other.id)), (block.id,), True)
    app.repo.save_tree(other.id, tree)
    assert drills() == ["Drill this note\t1 card", "Drill this notebook\t2 cards"]


def test_an_old_version_offers_no_cards(app: App) -> None:
    reader = app.reader
    version = app.repo.add_version(app.note)
    assert reader.versions.view_version(version.id)
    row = reader.note_view.row(app.question)
    assert row is not None
    assert _menu_action(reader.note_view.menus.row_menu(row), "makeCard") is None
    assert not reader.cards.toggle_card([app.question])


def test_the_mark_follows_the_text_and_leaves_room(app: App) -> None:
    app.click(app.question)
    app.press()
    row: QWidget | None = app.reader.note_view.row(app.question)
    assert row is not None
    rect = app.reader.note_view.row(app.question).card_rect()  # type: ignore[union-attr]
    assert rect.right() <= row.width() and rect.top() >= 0 and rect.bottom() <= row.height()
    assert "flashcard" in row.accessibleDescription()

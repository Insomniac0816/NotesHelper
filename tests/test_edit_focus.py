"""Edit mode polish (task 5.9): the focus stays in the note after toolbar actions, the
edit bar has its own surface, and the edit button shows a checkmark while editing.

The reader sits in a window behind a focusable "Home" button, standing in for the side
rail: before the fix, a redraw sent the focus there.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.model import NodeType, Style
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings.store import CONFIRM_DELETE
from notes_helper.ui.theme import DARK, LIGHT
from notes_helper.ui.theme.qss import build_qss
from notes_helper.ui.theme.tokens import ThemeTokens
from notes_helper.ui.themed import ICON_PROPERTY
from test_reader_screen import _lecture

CACHE = "Cache is another form of internal memory"
LINE = "Internal memory is often main memory"
REGISTERS = "Registers are local memory"


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


class Window:
    def __init__(self, qtbot: QtBot, tmp_path: Path) -> None:
        self.repo = Repository(connect(tmp_path / "library.db"))
        self.settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        self.settings.setValue(CONFIRM_DELETE.key, False)  # deletes act at once
        self.widget = QWidget()
        row = QHBoxLayout(self.widget)
        self.home = QPushButton("Home")  # first in the focus chain, like the rail
        self.reader = ReaderScreen(self.repo, tmp_path, settings=self.settings)
        row.addWidget(self.home)
        row.addWidget(self.reader, 1)
        qtbot.addWidget(self.widget)
        self.widget.resize(1500, 800)
        self.widget.show()
        qtbot.waitExposed(self.widget)
        self.widget.activateWindow()
        qtbot.waitUntil(self.widget.isActiveWindow)
        book = self.repo.create_notebook("General Notes")
        self.ids = _lecture(self.repo, book.id)
        assert self.reader.show_notebook(book.id, self.ids["note"])
        assert self.reader.enter_edit_mode()

    @property
    def editor(self) -> NoteEditor:
        editor = self.reader.editor
        assert editor is not None
        return editor

    def focused(self) -> QWidget:
        focused = self.widget.focusWidget()
        assert focused is not None
        return focused

    def type_in(self, text: str) -> int:
        """Edit the node with ``text``, the cursor at its end. Its id."""
        node_id = self.ids[text]
        assert self.reader.note_view.edit(node_id)
        return node_id

    def assert_editing(self, node_id: int) -> None:
        view = self.reader.note_view
        assert view.editor is not None and self.focused() is view.editor
        assert view.editing_row is not None and view.editing_row.node_id == node_id

    def assert_on_row(self, node_id: int) -> None:
        focused = self.focused()
        assert isinstance(focused, NodeRow) and focused.node_id == node_id


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Window:
    return Window(qtbot, tmp_path)


def test_style_changes_keep_the_cursor_in_the_text(window: Window) -> None:
    node_id = window.type_in(CACHE)
    editor = window.reader.note_view.editor
    assert editor is not None
    cursor = editor.textCursor()
    cursor.setPosition(5)
    editor.setTextCursor(cursor)
    bar = window.reader.toolbar

    bar.swatches["red"].click()
    assert window.editor.tree[node_id].style.colour == "red"
    window.assert_editing(node_id)
    assert editor.textCursor().position() == 5

    bar.size_chosen.emit("huge")
    window.assert_editing(node_id)
    bar.type_chosen.emit(NodeType.HEADING)
    window.assert_editing(node_id)
    assert window.focused() is not window.home


def test_undo_works_at_once_after_a_colour_change(window: Window) -> None:
    node_id = window.type_in(CACHE)
    window.reader.toolbar.swatches["blue"].click()
    assert window.editor.tree[node_id].style == Style(colour="blue")
    QTest.keyClick(window.focused(), Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    assert window.editor.tree[node_id].style == Style()
    window.assert_editing(node_id)  # a style-only undo keeps the focus too
    QTest.keyClick(window.focused(), Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier)
    assert window.editor.tree[node_id].style == Style(colour="blue")
    window.assert_editing(node_id)


def test_space_after_a_toolbar_action_types_in_the_note(window: Window) -> None:
    node_id = window.type_in(CACHE)
    window.reader.toolbar.size_chosen.emit("large")
    QTest.keyClick(window.focused(), Qt.Key.Key_Space)
    QTest.keyClick(window.focused(), Qt.Key.Key_X)
    window.editor.stop_editing()
    assert window.editor.tree[node_id].content == CACHE + " x"


def test_a_focused_row_keeps_the_focus(window: Window) -> None:
    node_id = window.type_in(CACHE)
    window.editor.stop_editing()  # the row keeps the focus, not typing
    window.assert_on_row(node_id)
    window.reader.toolbar.swatches["green"].click()
    window.assert_on_row(node_id)
    assert window.reader.tools.selected_ids() == (node_id,)


@pytest.mark.parametrize("action", ["remove_line_clicked", "drop_block_clicked"])
def test_deleting_the_focused_row_focuses_a_neighbour(window: Window, action: str) -> None:
    node_id = window.type_in(LINE)
    getattr(window.reader.toolbar, action).emit()
    assert node_id not in window.editor.tree
    focused = window.focused()
    assert isinstance(focused, NodeRow) and focused.node_id in window.editor.tree
    assert (
        window.reader.tools.selected_ids() == ()
    )  # the neighbour has the focus, not the selection


def test_closing_a_popover_gives_the_note_the_focus(window: Window, qtbot: QtBot) -> None:
    node_id = window.type_in(CACHE)
    bar = window.reader.toolbar
    for button, popover in (
        (bar.colour_button, bar.colour_popover),
        (bar.insert_button, bar.insert_popover),
        (bar.delete_button, bar.delete_popover),
    ):
        button.click()
        qtbot.waitUntil(popover.isVisible)
        window.home.setFocus()  # wherever the focus went meanwhile
        popover.close_button.click()
        assert not popover.isVisible()
        window.assert_editing(node_id)


def test_popover_items_and_swatches_never_take_the_focus(window: Window) -> None:
    bar = window.reader.toolbar
    items = [*bar.insert_popover.buttons(), *bar.delete_popover.buttons(), *bar.swatches.values()]
    assert items
    for item in items:
        assert item.focusPolicy() == Qt.FocusPolicy.NoFocus


def test_edit_button_shows_a_checkmark_while_editing(window: Window) -> None:
    button = window.reader.edit_button
    assert str(button.property(ICON_PROPERTY)).startswith("check|")
    assert window.reader.save_edits()
    assert str(button.property(ICON_PROPERTY)).startswith("edit|")
    assert window.reader.enter_edit_mode()
    assert str(button.property(ICON_PROPERTY)).startswith("check|")
    assert window.reader.leave_edit_mode()
    assert str(button.property(ICON_PROPERTY)).startswith("edit|")


@pytest.mark.parametrize("tokens", [DARK, LIGHT])
def test_edit_bar_has_its_own_surface(tokens: ThemeTokens) -> None:
    assert tokens.toolbar_bg not in (tokens.surface, tokens.surface_sunken, tokens.surface_raised)
    assert tokens.toolbar_border != tokens.border
    qss = build_qss(tokens)
    bar = qss[qss.index("QFrame#editBar {") :].split("}", 1)[0]
    assert f"background-color: {tokens.toolbar_bg};" in bar
    assert f"border: 1px solid {tokens.toolbar_border};" in bar


@pytest.mark.parametrize("leave", ["save_edits", "leave_edit_mode"])
def test_editing_guide_closes_with_edit_mode(window: Window, leave: str) -> None:
    reader = window.reader
    reader.guide.set_editing_guide_open(True)
    assert reader.guide.is_editing_guide_open()
    assert getattr(reader, leave)()
    assert not reader.guide.is_editing_guide_open()  # not editing: no guide
    assert reader.enter_edit_mode()
    assert reader.guide.is_editing_guide_open()  # back as the student left it


def test_help_menu_guide_shows_while_reading_until_editing_ends(window: Window) -> None:
    reader = window.reader
    assert reader.save_edits()
    reader.guide.set_editing_guide_open(True)  # Help > Editing guide while reading
    assert reader.guide.is_editing_guide_open()
    assert reader.enter_edit_mode() and reader.guide.is_editing_guide_open()
    assert reader.save_edits()
    assert not reader.guide.is_editing_guide_open()

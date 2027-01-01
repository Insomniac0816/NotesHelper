"""Inline formatting in edit mode (task 6.4), driven with real keys and clicks: the format
keys and the Format menu over selected text and over selected rows, one undo step each,
the focus staying in the note, and the rows drawing what the editor shows."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.marks import Format, Mark
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.shortcuts import tip_text
from notes_helper.ui.text_formats import from_qt, read_marks, to_qt
from notes_helper.ui.theme import DARK
from test_pill import _choose_in_popup
from test_reader_screen import _lecture

CACHE = "Cache is another form of internal memory"
LINE = "Internal memory is often main memory"
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
# A word to the left is Ctrl+Left on Windows and Option+Left on macOS (Cmd+Left goes to the
# start of the line there).
WORD = Qt.KeyboardModifier.AltModifier if sys.platform == "darwin" else CTRL
LEFT = Qt.MouseButton.LeftButton
B, IT, C, M = Format.BOLD, Format.ITALIC, Format.CODE, Format.MATH


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


class Window:
    def __init__(self, qtbot: QtBot, tmp_path: Path) -> None:
        self.repo = Repository(connect(tmp_path / "library.db"))
        settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        self.reader = ReaderScreen(self.repo, tmp_path, settings=settings)
        qtbot.addWidget(self.reader)
        self.reader.resize(1500, 800)
        self.reader.show()
        qtbot.waitExposed(self.reader)
        self.reader.activateWindow()
        qtbot.waitUntil(self.reader.isActiveWindow)
        book = self.repo.create_notebook("General Notes")
        self.ids = _lecture(self.repo, book.id)
        assert self.reader.show_notebook(book.id, self.ids["note"])
        assert self.reader.enter_edit_mode()

    @property
    def editor(self) -> NoteEditor:
        editor = self.reader.editor
        assert editor is not None
        return editor

    @property
    def text_box(self) -> InlineEditor:
        box = self.reader.note_view.editor
        assert box is not None
        return box

    def focused(self) -> QWidget:
        focused = QApplication.focusWidget()
        assert focused is not None
        return focused

    def type_in(self, name: str) -> int:
        node_id = self.ids[name]
        assert self.reader.note_view.edit(node_id)
        return node_id

    def select_last_word(self) -> None:
        QTest.keyClick(self.focused(), Qt.Key.Key_End)
        QTest.keyClick(self.focused(), Qt.Key.Key_Left, WORD | SHIFT)

    def assert_editing(self, node_id: int) -> None:
        view = self.reader.note_view
        assert self.focused() is view.editor
        assert view.editing_row is not None and view.editing_row.node_id == node_id

    def row(self, name: str) -> NodeRow:
        row = self.reader.note_view.row(self.ids[name])
        assert row is not None
        return row


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Window:
    return Window(qtbot, tmp_path)


def test_ctrl_b_bolds_the_selected_text_as_one_undo_step(window: Window) -> None:
    node_id = window.type_in(CACHE)
    window.select_last_word()
    QTest.keyClick(window.focused(), Qt.Key.Key_B, CTRL)
    word = (Mark(len(CACHE) - 6, len(CACHE), B),)
    assert window.editor.tree[node_id].marks == word
    assert window.editor.tree[node_id].content == CACHE
    assert window.editor.session.history.undo_label == "Bold"
    window.assert_editing(node_id)
    assert window.text_box.textCursor().selectedText() == "memory"  # still selected
    assert read_marks(window.text_box.document()) == word  # the editor shows it
    assert window.row(CACHE).marks == word  # and so does the row under it

    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)
    assert window.editor.tree[node_id].marks == ()
    window.assert_editing(node_id)
    assert read_marks(window.text_box.document()) == ()


def test_the_four_keys_toggle_their_format(window: Window) -> None:
    node_id = window.type_in(LINE)
    window.select_last_word()
    start = len(LINE) - 6
    for key, mods, fmt in (
        (Qt.Key.Key_I, CTRL, IT),
        (Qt.Key.Key_C, CTRL | SHIFT, C),
        (Qt.Key.Key_E, CTRL | SHIFT, M),
    ):
        QTest.keyClick(window.focused(), key, mods)
        assert Mark(start, len(LINE), fmt) in window.editor.tree[node_id].marks
    # A formula is not code: the formula took its place.
    assert window.editor.tree[node_id].marks == (
        Mark(start, len(LINE), IT),
        Mark(start, len(LINE), M),
    )
    QTest.keyClick(window.focused(), Qt.Key.Key_I, CTRL)  # again: off
    assert window.editor.tree[node_id].marks == (Mark(start, len(LINE), M),)
    window.assert_editing(node_id)


def test_with_nothing_selected_the_key_formats_what_is_typed_next(window: Window) -> None:
    node_id = window.type_in(CACHE)
    QTest.keyClick(window.focused(), Qt.Key.Key_End)
    QTest.keyClick(window.focused(), Qt.Key.Key_B, CTRL)
    assert window.editor.tree[node_id].marks == ()  # nothing to undo yet
    QTest.keyClicks(window.focused(), " now")
    end = len(CACHE) + 4
    assert window.editor.tree[node_id].content == CACHE + " now"
    assert window.editor.tree[node_id].marks == (Mark(len(CACHE), end, B),)
    QTest.keyClick(window.focused(), Qt.Key.Key_B, CTRL)  # bold off for what follows
    QTest.keyClicks(window.focused(), "!")
    assert window.editor.tree[node_id].marks == (Mark(len(CACHE), end, B),)
    window.assert_editing(node_id)


def test_typing_inside_formatted_text_keeps_its_format_and_undo_splits(
    window: Window,
) -> None:
    node_id = window.type_in(CACHE)
    window.select_last_word()
    QTest.keyClick(window.focused(), Qt.Key.Key_B, CTRL)
    QTest.keyClick(window.focused(), Qt.Key.Key_End)
    QTest.keyClick(window.focused(), Qt.Key.Key_Left)
    QTest.keyClicks(window.focused(), "xy")  # "memoxyry"
    marks = window.editor.tree[node_id].marks
    assert marks == (Mark(len(CACHE) - 6, len(CACHE) + 2, B),)
    assert window.editor.session.history.undo_label == "Typing"
    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)
    assert window.editor.tree[node_id].content == CACHE
    assert window.editor.session.history.undo_label == "Bold"  # a step of its own


def test_enter_and_backspace_carry_the_formatting(window: Window) -> None:
    node_id = window.type_in(CACHE)
    window.select_last_word()
    QTest.keyClick(window.focused(), Qt.Key.Key_B, CTRL)
    QTest.keyClick(window.focused(), Qt.Key.Key_End)
    for _ in range(3):
        QTest.keyClick(window.focused(), Qt.Key.Key_Left)
    QTest.keyClick(window.focused(), Qt.Key.Key_Return)  # "...mem" | "ory"
    tree = window.editor.tree
    new = next(n for n in tree.walk() if n.content == "ory")
    assert new.marks == (Mark(0, 3, B),)
    assert tree[node_id].marks == (Mark(len(CACHE) - 6, len(CACHE) - 3, B),)
    assert read_marks(window.text_box.document()) == (Mark(0, 3, B),)
    QTest.keyClick(window.focused(), Qt.Key.Key_Backspace)  # join them again
    assert window.editor.tree[node_id].marks == (Mark(len(CACHE) - 6, len(CACHE), B),)


def test_the_format_menu_acts_like_the_keys(qtbot: QtBot, window: Window) -> None:
    node_id = window.type_in(CACHE)
    window.select_last_word()
    bar = window.reader.toolbar
    seen: list[str] = []
    _choose_in_popup("format_code", seen)
    QTest.mouseClick(bar.format_button, LEFT)
    # The dropdown opens once the click is handled, then the choice is made in it.
    qtbot.waitUntil(lambda: bool(window.editor.tree[node_id].marks))
    assert seen == [
        f"Bold\t{tip_text('Ctrl+B')}",
        f"Italic\t{tip_text('Ctrl+I')}",
        f"Code\t{tip_text('Ctrl+Shift+C')}",
        f"Formula\t{tip_text('Ctrl+Shift+E')}",
        f"Subscript\t{tip_text('Ctrl+=')}",  # task 7.20
        f"Superscript\t{tip_text('Ctrl+Shift+=')}",
        f"Symbol\u2026\t{tip_text('Ctrl+Shift+G')}",  # task 7.22
        f"Link to a heading\u2026\t{tip_text('Ctrl+K')}",  # task 9.9
        f"Equation\u2026\t{tip_text('Ctrl+Shift+Q')}",  # task 7.24
        "Size",  # 8.30: Size and Text colour are here at every width
        "Text colour",
        f"Highlight\t{tip_text('Ctrl+Shift+H')}",
        "Hide in study mode",  # task 6.17: off here, with no highlight at the cursor
        "Callout",  # task 8.13
    ]
    assert window.editor.tree[node_id].marks == (Mark(len(CACHE) - 6, len(CACHE), C),)
    assert window.editor.session.history.undo_label == "Code"
    window.assert_editing(node_id)  # the menu gave the focus back to the text
    assert window.text_box.textCursor().selectedText() == "memory"


def test_formatting_selected_rows_formats_their_whole_text(window: Window) -> None:
    QTest.mouseClick(
        window.row(CACHE), LEFT, Qt.KeyboardModifier.NoModifier, _middle(window, CACHE)
    )
    window.reader.note_view.close_editor()
    QTest.mouseClick(window.row(LINE), LEFT, CTRL, _middle(window, LINE))
    window.reader.note_view.close_editor()
    assert set(window.reader.tools.selected_ids()) == {window.ids[CACHE], window.ids[LINE]}
    focused = window.focused()
    assert isinstance(focused, NodeRow)
    QTest.keyClick(focused, Qt.Key.Key_I, CTRL)
    tree = window.editor.tree
    assert tree[window.ids[CACHE]].marks == (Mark(0, len(CACHE), IT),)
    assert tree[window.ids[LINE]].marks == (Mark(0, len(LINE), IT),)
    after = window.focused()
    assert isinstance(after, NodeRow) and after.node_id == focused.node_id  # focus kept
    QTest.keyClick(after, Qt.Key.Key_Z, CTRL)  # one step for both
    assert window.editor.tree[window.ids[CACHE]].marks == ()
    assert window.editor.tree[window.ids[LINE]].marks == ()


def _middle(window: Window, name: str) -> QPoint:
    centre = window.row(name).outline_rect().center()
    return QPoint(round(centre.x()), round(centre.y()))


def test_formatting_survives_save_and_shows_after_reopening(window: Window) -> None:
    node_id = window.type_in(CACHE)
    window.select_last_word()
    QTest.keyClick(window.focused(), Qt.Key.Key_E, CTRL | SHIFT)
    QTest.keyClick(window.focused(), Qt.Key.Key_S, CTRL)
    assert window.reader.editor is None  # saved, out of edit mode
    (root,) = [n for n in window.repo.load_tree(window.ids["note"])]
    stored = next(i.node for i in root.walk() if i.node.id == node_id)
    assert stored.marks == (Mark(len(CACHE) - 6, len(CACHE), M),)
    assert window.row(CACHE).marks == stored.marks  # the reading view draws it


def test_qt_and_python_positions_agree_past_an_emoji() -> None:
    text = "a😀b"
    assert [to_qt(text, i) for i in range(4)] == [0, 1, 3, 4]
    assert [from_qt(text, q) for q in (0, 1, 3, 4)] == [0, 1, 2, 3]

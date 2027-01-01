"""Highlighting while reading (task 9.28), with real drags, clicks and keys.

A small note with a table, an equation and a picture, and the long note of
``test_rows_near_view``. Checks: a drag selects part of a row or several rows, the small icon comes
only then, and its bar, the key and Keep highlighting store what they should, still there when the
library is opened again; a plain click does what it did; undo takes back one drag and never an
edit; copy gives the text; study mode, edit mode and old versions have none of it; a failed save
changes nothing; and the focus stays on the note, and the page where it was.
"""

from __future__ import annotations

import sqlite3
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QSettings, Qt
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.marks import Format, Mark
from notes_helper.core.model import NodeType
from notes_helper.core.table import Table
from notes_helper.db import Repository, connect
from notes_helper.ui.reader.highlight_popup import (
    NO_HIGHLIGHT_TEXT,
    ONLY_COPY_TEXT,
    SHADOW,
    ReadingMarker,
)
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.note_view import NoteView
from notes_helper.ui.reader.reader_screen import ReaderScreen
from test_reader_screen import _reader
from test_reader_screen import _theme as _theme
from test_rows_near_view import Long
from test_rows_near_view import built as built
from test_rows_near_view import note as note

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton
YELLOW, GREEN = Format.HIGHLIGHT_YELLOW, Format.HIGHLIGHT_GREEN
BLUE = Format.HIGHLIGHT_BLUE
BYTES = "Internal memory capacity is expressed in bytes"
WORDS = "Common word lengths are 8, 16 and 32 bits"
OUTER = "External memory capacity is expressed in bytes"


class Pointer:
    """The left button held from one place to others, without a jump between them."""

    def __init__(self, widget: QWidget, at: QPoint) -> None:
        self.widget = widget  # it gets every move until the button is let go
        self.at = widget.mapToGlobal(at)
        QTest.mousePress(widget, LEFT, NONE, at)

    def _send(self, kind: QEvent.Type) -> None:
        up = kind == QEvent.Type.MouseButtonRelease
        event = QMouseEvent(
            kind,
            QPointF(self.widget.mapFromGlobal(self.at)),
            QPointF(self.at),
            LEFT if up else Qt.MouseButton.NoButton,
            Qt.MouseButton.NoButton if up else LEFT,
            NONE,
        )
        QApplication.sendEvent(self.widget, event)

    def to(self, widget: QWidget, at: QPoint) -> None:
        start, end = self.at, widget.mapToGlobal(at)
        for step in range(1, 6):
            self.at = start + (end - start) * step / 5
            self._send(QEvent.Type.MouseMove)

    def up(self) -> None:
        self._send(QEvent.Type.MouseButtonRelease)


class Notes:
    """The reader on the small note. ``ids``: node ids by text."""

    def __init__(self, qtbot: QtBot, folder: Path) -> None:
        self.qtbot, self.folder = qtbot, folder
        self.repo = Repository(connect(folder / "library.db"))
        book = self.repo.create_notebook("Computing")
        note = self.repo.create_note(book.id, "Memory")
        self.note_id, self.book_id = note.id, book.id
        self.ids: dict[str, int] = {}

        def add(kind: NodeType, text: str, parent: str | None, **more: object) -> None:
            parent_id = self.ids[parent] if parent else None
            node = self.repo.add_node(note.id, kind, text, parent_id=parent_id, **more)  # type: ignore[arg-type]
            self.ids[text] = node.id

        add(NodeType.CHAPTER, "Memory", None)
        add(NodeType.BLOCK, "Capacity", "Memory")
        for line in (BYTES, WORDS, OUTER):
            add(NodeType.LINE, line, "Capacity")
        add(NodeType.BLOCK, "Unit of transfer", "Memory")
        add(NodeType.LINE, "🙂 For internal memory", "Unit of transfer")
        add(NodeType.EQUATION, "E=mc^2", "Unit of transfer")
        add(NodeType.IMAGE, "A caption", "Unit of transfer", image_path="none.png")
        table = Table((("Name", "Size"), ("Cache", "64 KB"), ("Main", "16 GB")), header=True)
        add(NodeType.TABLE, table.to_json(), "Unit of transfer")
        self.ids["table"] = self.ids[table.to_json()]
        add(NodeType.LINE, "External memory moves blocks", "Unit of transfer")
        self.reader = self._open()

    def _open(self) -> ReaderScreen:
        settings = QSettings(str(self.folder / "settings.ini"), QSettings.Format.IniFormat)
        reader = _reader(self.qtbot, self.repo, self.folder, settings)
        assert reader.show_notebook(self.book_id, self.note_id)
        QTest.qWait(30)
        return reader

    def reopen(self) -> None:
        """The app is closed and opened again: a new window on the library file."""
        self.reader.close()
        self.repo = Repository(connect(self.folder / "library.db"))
        self.reader = self._open()

    @property
    def view(self) -> NoteView:
        return self.reader.note_view

    def page(self) -> QWidget:
        """What the rows lie on: seen beside them."""
        page = self.view.widget()
        assert page is not None
        return page

    @property
    def marker(self) -> ReadingMarker:
        return self.reader.marker

    def row(self, text: str) -> NodeRow:
        row = self.view.row(self.ids[text])
        assert row is not None
        return row

    def at(self, text: str, index: int) -> QPoint:
        """The middle of the line, just after character ``index`` - 1."""
        return self.row(text).caret_rect(index).center().toPoint()

    def drag(self, start: str, i: int, end: str, j: int) -> None:
        pointer = Pointer(self.row(start), self.at(start, i))
        pointer.to(self.row(end), self.at(end, j))
        pointer.up()

    def marks(self, text: str) -> tuple[Mark, ...]:
        """As stored in the library."""
        node = self.repo.get_node(self.ids[text])
        assert node is not None
        return tuple(node.marks)

    def shown(self, text: str) -> tuple[Mark, ...]:
        return tuple(self.row(text).marks)

    def pick(self, colour: Format | None) -> None:
        QTest.mouseClick(self.marker.icon, LEFT)
        assert self.marker.bar.isVisible()
        QTest.mouseClick(self.marker.bar.swatches[colour], LEFT)

    def key(self, key: Qt.Key, modifiers: Qt.KeyboardModifier = NONE) -> None:
        focused = QApplication.focusWidget()
        assert focused is not None
        QTest.keyClick(focused, key, modifiers)

    def assert_quiet(self) -> None:
        """Nothing is selected, nothing floats over the note, the keyboard is on the note."""
        assert not self.view.text_select.active
        assert self.marker.icon.isHidden() and self.marker.bar.isHidden()
        assert all(row.text_part is None for row in self.view.rows())
        self.assert_focus()

    def assert_focus(self) -> None:
        focused = QApplication.focusWidget()
        assert focused is self.view or isinstance(focused, NodeRow)


@pytest.fixture
def notes(qtbot: QtBot, tmp_path: Path) -> Notes:
    return Notes(qtbot, tmp_path)


def whole(text: str, colour: Format = YELLOW) -> tuple[Mark, ...]:
    return (Mark(0, len(text), colour),)


# Selecting and the icon


def test_part_of_a_row_from_the_icon(notes: Notes) -> None:
    top = notes.view.verticalScrollBar().value()
    notes.drag(BYTES, 9, BYTES, 24)
    assert notes.row(BYTES).text_part == (9, 24)
    assert notes.marker.icon.isVisible() and notes.marker.bar.isHidden()
    notes.assert_focus()
    end = notes.row(BYTES).caret_rect(24)
    place = notes.row(BYTES).mapTo(notes.view.viewport(), end.topLeft().toPoint())
    icon = notes.marker.icon.geometry()
    assert abs(icon.center().x() - place.x()) <= 1  # just above where the text ends
    assert 0 <= place.y() - (icon.bottom() + 1 - SHADOW) <= 5
    line = QRect(0, place.y(), 2000, round(end.height()))
    QTest.mouseClick(notes.marker.icon, LEFT)
    bar = notes.marker.bar.geometry().adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
    assert not bar.intersects(line)  # nor does the bar cover the text selected
    assert not bar.intersects(icon.adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW))
    QTest.mouseClick(notes.marker.icon, LEFT)
    assert notes.marker.bar.isHidden()
    notes.pick(GREEN)
    assert notes.marks(BYTES) == notes.shown(BYTES) == (Mark(9, 24, GREEN),)
    notes.assert_quiet()
    assert notes.view.verticalScrollBar().value() == top
    notes.reopen()
    assert notes.shown(BYTES) == (Mark(9, 24, GREEN),)


def test_several_rows_by_key(notes: Notes) -> None:
    notes.drag(BYTES, 9, OUTER, 8)
    parts = [notes.row(t).text_part for t in (BYTES, WORDS, OUTER)]
    assert parts == [(9, len(BYTES)), (0, len(WORDS)), (0, 8)]
    notes.key(Qt.Key.Key_H, CTRL | SHIFT)
    expected = {
        BYTES: (Mark(9, len(BYTES), YELLOW),),
        WORDS: whole(WORDS),
        OUTER: (Mark(0, 8, YELLOW),),
    }
    for text, marks in expected.items():
        assert notes.marks(text) == notes.shown(text) == marks
    notes.assert_quiet()
    notes.drag(OUTER, 8, BYTES, 9)  # upwards: the same text, so now it comes off
    notes.key(Qt.Key.Key_H, CTRL | SHIFT)
    assert not any(notes.marks(t) or notes.shown(t) for t in expected)
    notes.drag(WORDS, 0, WORDS, 6)
    notes.key(Qt.Key.Key_H, CTRL | SHIFT)
    notes.reopen()
    assert notes.shown(WORDS) == (Mark(0, 6, YELLOW),)


def test_the_key_with_nothing_selected_takes_the_row_in_use(notes: Notes) -> None:
    QTest.mouseClick(notes.row(WORDS), LEFT, NONE, notes.at(WORDS, 5))
    notes.key(Qt.Key.Key_H, CTRL | SHIFT)
    assert notes.marks(WORDS) == notes.shown(WORDS) == whole(WORDS)
    assert notes.row(WORDS).hasFocus()
    notes.key(Qt.Key.Key_H, CTRL | SHIFT)
    assert notes.marks(WORDS) == notes.shown(WORDS) == ()
    assert notes.row(WORDS).hasFocus()


def test_a_plain_click_does_what_it_did(notes: Notes) -> None:
    row = notes.row(WORDS)
    QTest.mouseClick(row, LEFT, NONE, notes.at(WORDS, 5))
    assert row.hasFocus()
    notes.assert_quiet()
    pointer = Pointer(row, notes.at(WORDS, 5))  # a hand that is not quite still
    pointer.to(row, notes.at(WORDS, 5) + QPoint(3, 2))
    pointer.up()
    notes.assert_quiet()
    block = notes.row("Capacity")
    QTest.mouseClick(block, LEFT, NONE, block.chevron_rect().center().toPoint())
    assert notes.view.is_hidden(notes.ids[WORDS]) and block.hasFocus()
    notes.assert_quiet()


@pytest.mark.parametrize("how", ["escape", "click", "beside", "sidebar", "drag"])
def test_what_takes_the_icon_away(notes: Notes, how: str) -> None:
    notes.drag(BYTES, 0, WORDS, 6)
    QTest.mouseClick(notes.marker.icon, LEFT)
    assert notes.marker.bar.isVisible()
    if how == "escape":
        notes.key(Qt.Key.Key_Escape)
    elif how == "click":
        QTest.mouseClick(notes.row(OUTER), LEFT, NONE, notes.at(OUTER, 30))
        assert notes.row(OUTER).hasFocus()
    elif how == "beside":
        port = notes.view.viewport()
        content = notes.page()
        QTest.mouseClick(content, LEFT, NONE, QPoint(4, port.height() // 2))
    elif how == "sidebar":
        QTest.mouseClick(notes.reader.sidebar, LEFT, NONE, QPoint(5, 5))
    else:
        pointer = Pointer(notes.row(OUTER), notes.at(OUTER, 0))
        assert notes.marker.icon.isHidden() and notes.marker.bar.isHidden()
        pointer.to(notes.row(OUTER), notes.at(OUTER, 8))
        assert notes.marker.icon.isHidden()  # not before it is let go
        pointer.up()
        assert notes.marker.icon.isVisible()
        assert notes.view.text_select.text() == OUTER[:8]
        notes.key(Qt.Key.Key_Escape)
    notes.assert_quiet()
    assert not notes.marks(BYTES) and not notes.marks(OUTER)


def test_escape_stops_a_drag(notes: Notes) -> None:
    pointer = Pointer(notes.row(BYTES), notes.at(BYTES, 0))
    pointer.to(notes.row(WORDS), notes.at(WORDS, 6))
    assert notes.view.text_select.dragging
    notes.key(Qt.Key.Key_Escape)
    notes.assert_quiet()
    pointer.to(notes.row(OUTER), notes.at(OUTER, 6))  # still held: it does not start again
    pointer.up()
    notes.assert_quiet()


def test_a_drag_from_beside_the_rows(notes: Notes) -> None:
    content = notes.page()
    start = notes.row(BYTES).mapTo(content, QPoint(0, 4))
    pointer = Pointer(content, QPoint(3, start.y()))
    pointer.to(notes.row(WORDS), notes.at(WORDS, 6))
    pointer.up()
    assert notes.view.text_select.text() == f"{BYTES}\n{WORDS[:6]}"
    notes.key(Qt.Key.Key_Escape)
    notes.assert_quiet()


def test_the_bar_from_the_keyboard(notes: Notes) -> None:
    notes.drag(WORDS, 0, WORDS, 6)
    row = notes.row(WORDS)
    notes.key(Qt.Key.Key_Tab)
    assert notes.marker.icon.hasFocus()
    notes.key(Qt.Key.Key_Return)
    bar = notes.marker.bar
    assert bar.isVisible() and bar.swatches[YELLOW].hasFocus()
    notes.key(Qt.Key.Key_Left)
    assert bar.copy_button.hasFocus()
    notes.key(Qt.Key.Key_Right)
    notes.key(Qt.Key.Key_Tab)
    assert bar.swatches[GREEN].hasFocus()
    notes.key(Qt.Key.Key_Return)
    assert notes.marks(WORDS) == (Mark(0, 6, GREEN),)
    notes.assert_quiet()
    assert row.hasFocus()
    notes.drag(WORDS, 0, WORDS, 6)
    notes.key(Qt.Key.Key_Tab)
    notes.key(Qt.Key.Key_Space)
    notes.key(Qt.Key.Key_Escape)
    notes.assert_quiet()
    assert row.hasFocus()


def test_no_highlight(notes: Notes) -> None:
    notes.drag(BYTES, 0, WORDS, len(WORDS))
    notes.pick(BLUE)
    notes.drag(BYTES, 9, BYTES, 15)
    QTest.mouseClick(notes.marker.icon, LEFT)
    assert notes.marker.bar.swatches[None].toolTip() == NO_HIGHLIGHT_TEXT
    QTest.mouseClick(notes.marker.bar.swatches[None], LEFT)
    assert notes.marks(BYTES) == (Mark(0, 9, BLUE), Mark(15, len(BYTES), BLUE))
    assert notes.marks(WORDS) == whole(WORDS, BLUE)
    notes.assert_quiet()


# Keep highlighting


@pytest.mark.parametrize("stop", ["escape", "escape beside", "stop"])
def test_keep_highlighting(notes: Notes, stop: str) -> None:
    notes.drag(BYTES, 0, BYTES, 8)
    notes.pick(GREEN)
    notes.drag(BYTES, 9, BYTES, 15)
    QTest.mouseClick(notes.marker.icon, LEFT)
    QTest.mouseClick(notes.marker.bar.keep_button, LEFT)
    assert notes.marks(BYTES) == (Mark(0, 8, GREEN), Mark(9, 15, GREEN))  # what was selected
    pill = notes.marker.pill
    assert pill.isVisible()
    notes.assert_quiet()
    notes.drag(WORDS, 0, WORDS, 6)
    assert notes.marks(WORDS) == notes.shown(WORDS) == (Mark(0, 6, GREEN),)
    notes.assert_quiet()
    notes.drag(WORDS, 12, OUTER, 8)
    assert notes.marks(WORDS) == (Mark(0, 6, GREEN), Mark(12, len(WORDS), GREEN))
    assert notes.marks(OUTER) == (Mark(0, 8, GREEN),)
    notes.assert_quiet()
    if stop == "escape":
        notes.key(Qt.Key.Key_Escape)
    elif stop == "escape beside":
        notes.reader.title_label.setFocus()
        notes.key(Qt.Key.Key_Escape)
        notes.view.setFocus()
    else:
        QTest.mouseClick(pill.stop_button, LEFT)
    assert pill.isHidden() and not notes.marker.keeping
    notes.assert_focus()
    notes.drag(OUTER, 9, OUTER, 15)
    assert notes.marker.icon.isVisible()  # as usual again
    assert notes.marks(OUTER) == (Mark(0, 8, GREEN),)


@pytest.mark.parametrize("what", ["edit", "version", "study"])
def test_what_ends_keep_highlighting(notes: Notes, what: str) -> None:
    notes.drag(BYTES, 0, BYTES, 8)
    QTest.mouseClick(notes.marker.icon, LEFT)
    QTest.mouseClick(notes.marker.bar.keep_button, LEFT)
    assert notes.marker.pill.isVisible()
    if what == "edit":
        notes.key(Qt.Key.Key_E, CTRL)
        assert notes.reader.is_editing()
    elif what == "version":
        version = notes.repo.add_version(notes.note_id)
        assert notes.reader.versions.view_version(version.id)
    else:
        notes.reader.enter_edit_mode()
        assert notes.reader.text_tools.toggle_hidden([notes.ids[BYTES]])
        assert notes.reader.save_edits() and notes.reader.study.set_study_mode(True)
    assert notes.marker.pill.isHidden() and not notes.marker.keeping


# Undo


def test_undo_takes_back_one_drag_and_never_an_edit(notes: Notes) -> None:
    assert notes.reader.enter_edit_mode()
    assert notes.view.edit(notes.ids[OUTER], 0)
    notes.key(Qt.Key.Key_X)
    notes.key(Qt.Key.Key_S, CTRL)
    assert not notes.reader.is_editing()
    edited = notes.repo.get_node(notes.ids[OUTER])
    assert edited is not None and edited.content.lower() == "x" + OUTER.lower()
    versions = len(notes.repo.list_versions(notes.note_id))
    notes.drag(BYTES, 9, WORDS, 6)
    notes.pick(YELLOW)
    notes.drag(WORDS, 0, WORDS, len(WORDS))
    notes.pick(GREEN)
    assert len(notes.repo.list_versions(notes.note_id)) == versions  # none of its own
    top = notes.view.verticalScrollBar().value()

    def state() -> tuple[tuple[Mark, ...], tuple[Mark, ...]]:
        assert (notes.marks(BYTES), notes.marks(WORDS)) == (notes.shown(BYTES), notes.shown(WORDS))
        return notes.marks(BYTES), notes.marks(WORDS)

    type State = tuple[tuple[Mark, ...], tuple[Mark, ...]]
    first: State = (Mark(9, len(BYTES), YELLOW),), (Mark(0, 6, YELLOW),)
    second: State = first[0], whole(WORDS, GREEN)
    plain: State = (), ()
    assert state() == second
    for expected in (first, plain, plain):  # the last one finds nothing to undo
        notes.key(Qt.Key.Key_Z, CTRL)
        assert state() == expected
        notes.assert_quiet()
    assert notes.repo.get_node(notes.ids[OUTER]) == edited
    for expected in (first, second, second):
        notes.key(Qt.Key.Key_Y, CTRL)
        assert state() == expected
        notes.assert_quiet()
    assert notes.view.verticalScrollBar().value() == top
    # The steps are in the history of the next edit too, and the edit before them.
    assert notes.reader.enter_edit_mode()
    editor = notes.reader.editor
    assert editor is not None
    for _ in range(3):
        notes.reader.editing.undo()
    assert editor.tree[notes.ids[BYTES]].marks == ()
    assert editor.tree[notes.ids[OUTER]].content == OUTER


def test_undo_stops_at_a_flashcard(notes: Notes) -> None:
    notes.drag(BYTES, 0, BYTES, 8)
    notes.pick(YELLOW)
    assert notes.reader.cards.toggle_card([notes.ids["Capacity"]])
    notes.drag(WORDS, 0, WORDS, 6)
    notes.pick(YELLOW)
    for _ in range(3):
        notes.key(Qt.Key.Key_Z, CTRL)
    assert notes.marks(WORDS) == () and notes.marks(BYTES) == (Mark(0, 8, YELLOW),)
    card = notes.repo.get_node(notes.ids["Capacity"])
    assert card is not None and card.style.card


def test_undo_does_nothing_after_the_note_is_opened_again(notes: Notes) -> None:
    other = notes.repo.create_note(notes.book_id, "Other")
    notes.repo.add_node(other.id, NodeType.CHAPTER, "Other")
    notes.drag(BYTES, 0, BYTES, 8)
    notes.pick(YELLOW)
    for note_id in (other.id, notes.note_id):
        assert notes.reader.show_notebook(notes.book_id, note_id)
        QTest.qWait(30)
    notes.view.setFocus()
    notes.key(Qt.Key.Key_Z, CTRL)
    assert notes.marks(BYTES) == (Mark(0, 8, YELLOW),)


# Copy


def test_copy_by_key_and_from_the_bar(notes: Notes) -> None:
    clipboard = QGuiApplication.clipboard()
    notes.drag(BYTES, 9, OUTER, 8)
    notes.key(Qt.Key.Key_C, CTRL)
    text = f"{BYTES[9:]}\n{WORDS}\n{OUTER[:8]}"
    assert clipboard.text() == text
    assert notes.view.text_select.active and notes.marker.icon.isVisible()
    clipboard.clear()
    QTest.mouseClick(notes.marker.icon, LEFT)
    QTest.mouseClick(notes.marker.bar.copy_button, LEFT)
    assert clipboard.text() == text
    assert notes.marker.bar.isHidden() and notes.marker.icon.isVisible()
    notes.assert_focus()


# Tables, equations, pictures, emoji


def test_a_table_an_equation_and_a_picture(notes: Notes) -> None:
    first, last = "🙂 For internal memory", "External memory moves blocks"
    notes.drag(first, 2, last, 8)
    assert notes.row("A caption").text_part is None
    assert notes.row("E=mc^2").text_part == (0, 6)
    table = notes.row("table")
    assert table.text_part == (0, len(table.text))
    notes.key(Qt.Key.Key_C, CTRL)
    copied = "For internal memory\nE=mc^2\nName\tSize\nCache\t64 KB\nMain\t16 GB\nExternal"
    assert QGuiApplication.clipboard().text() == copied
    before = notes.repo.get_node(notes.ids["table"])
    notes.pick(YELLOW)
    assert notes.marks(first) == (Mark(2, len(first), YELLOW),)
    assert notes.marks("E=mc^2") == notes.shown("E=mc^2") == whole("E=mc^2")
    assert notes.marks(last) == (Mark(0, 8, YELLOW),)
    assert notes.marks("A caption") == ()
    assert notes.repo.get_node(notes.ids["table"]) == before
    notes.assert_quiet()


def test_inside_one_cell(notes: Notes) -> None:
    table = notes.row("table")
    start = table.text.index("64 KB")
    pointer = Pointer(table, table.caret_rect(start).center().toPoint() + QPoint(1, 0))
    pointer.to(table, table.caret_rect(start + 5).center().toPoint())
    pointer.up()
    assert notes.view.text_select.text() == "64 KB"
    QTest.mouseClick(notes.marker.icon, LEFT)
    bar = notes.marker.bar
    assert not bar.swatches[YELLOW].isEnabled() and not bar.keep_button.isEnabled()
    assert bar.swatches[YELLOW].toolTip() == ONLY_COPY_TEXT
    QTest.mouseClick(bar.copy_button, LEFT)
    assert QGuiApplication.clipboard().text() == "64 KB"
    before = notes.repo.get_node(notes.ids["table"])
    notes.key(Qt.Key.Key_H, CTRL | SHIFT)
    assert notes.repo.get_node(notes.ids["table"]) == before
    notes.assert_focus()


def test_only_a_picture_shows_no_icon(notes: Notes) -> None:
    row = notes.row("A caption")
    pointer = Pointer(row, QPoint(40, 10))
    pointer.to(row, QPoint(200, 60))
    pointer.up()
    notes.assert_quiet()


# Where there is none of it


def _try_a_drag(notes: Notes) -> None:
    notes.drag(BYTES, 0, WORDS, 6)
    assert notes.marker.icon.isHidden() and not notes.view.text_select.active
    assert all(row.text_part is None for row in notes.view.rows())


def test_not_in_study_mode(notes: Notes) -> None:
    notes.drag(OUTER, 0, OUTER, 8)
    notes.pick(YELLOW)
    assert notes.reader.enter_edit_mode()
    assert notes.reader.text_tools.toggle_hidden([notes.ids[OUTER]])
    assert notes.reader.save_edits()
    notes.drag(BYTES, 0, WORDS, 6)
    assert notes.marker.icon.isVisible()
    assert notes.reader.study.set_study_mode(True)
    assert notes.marker.icon.isHidden() and not notes.view.text_select.active
    _try_a_drag(notes)
    before = notes.marks(BYTES)
    notes.view.focus_row(notes.row(BYTES))
    notes.key(Qt.Key.Key_H, CTRL | SHIFT)
    assert notes.marks(BYTES) == before
    assert notes.reader.study.set_study_mode(False)
    notes.drag(BYTES, 0, WORDS, 6)
    assert notes.marker.icon.isVisible()


def test_not_in_an_old_version(notes: Notes) -> None:
    version = notes.repo.add_version(notes.note_id)
    assert notes.reader.versions.view_version(version.id)
    _try_a_drag(notes)
    notes.view.focus_row(notes.row(BYTES))
    notes.key(Qt.Key.Key_H, CTRL | SHIFT)
    assert notes.marks(BYTES) == ()
    notes.reader.versions.view_current()
    QTest.qWait(30)
    notes.drag(BYTES, 0, WORDS, 6)
    assert notes.marker.icon.isVisible()


def test_edit_mode_is_as_it_was(notes: Notes) -> None:
    notes.drag(BYTES, 0, WORDS, 6)
    notes.key(Qt.Key.Key_E, CTRL)
    assert notes.reader.is_editing() and notes.marker.icon.isHidden()
    _try_a_drag(notes)


# A save that fails


def test_a_failed_save_changes_nothing(notes: Notes, monkeypatch: pytest.MonkeyPatch) -> None:
    notes.drag(BYTES, 0, BYTES, 8)
    notes.pick(YELLOW)
    notes.drag(WORDS, 0, WORDS, 6)

    def fail(*_: object, **__: object) -> None:
        raise sqlite3.OperationalError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr(notes.repo, "save_tree", fail)
        notes.pick(YELLOW)
        assert notes.shown(WORDS) == notes.marks(WORDS) == ()
        assert "disk full" in notes.reader.card_notice.label.text()
        assert notes.view.text_select.text() == WORDS[:6]  # to try again
        notes.key(Qt.Key.Key_Escape)
        notes.key(Qt.Key.Key_Z, CTRL)
        assert notes.shown(BYTES) == notes.marks(BYTES) == (Mark(0, 8, YELLOW),)
        notes.assert_focus()
    notes.key(Qt.Key.Key_Z, CTRL)
    assert notes.shown(BYTES) == notes.marks(BYTES) == ()
    assert not notes.reader.card_notice.isVisible()


# The long note: rows not made, scrolling


def test_a_drag_scrolls_and_takes_rows_not_made_before(note: Long) -> None:
    note.wheel_to("Line 3.4.5")
    first = note.row("Line 3.4.5")
    view, bar = note.view, note.view.verticalScrollBar()
    pointer = Pointer(first, first.caret_rect(5).center().toPoint())
    was = bar.value()
    pointer.to(view.viewport(), QPoint(300, view.viewport().height() - 2))
    for _ in range(400):
        QTest.qWait(5)
        if bar.value() > was + 2500:
            break
    assert bar.value() > was + 2500
    pointer.to(view.viewport(), QPoint(300, view.viewport().height() // 2))
    stopped = bar.value()
    QTest.qWait(60)
    assert bar.value() == stopped
    pointer.up()
    spans = view.text_select.spans()
    chosen = [s.node_id for s in spans]
    start = note.order.index(note.ids["Line 3.4.5"])
    assert chosen == note.order[start : start + len(chosen)] and len(chosen) > 20
    assert spans[0].start == 5
    icon = note.reader.marker.icon
    assert icon.isVisible()
    top = bar.value()
    note.key(Qt.Key.Key_H, CTRL | SHIFT)
    assert bar.value() == top
    for span in spans:
        node = note.setup.repo.get_node(span.node_id)
        assert node is not None and Mark(span.start, span.end, YELLOW) in node.marks
    note.key(Qt.Key.Key_Z, CTRL)
    assert bar.value() == top
    node = note.setup.repo.get_node(chosen[0])
    assert node is not None and node.marks == ()


def test_the_icon_follows_the_text_as_the_page_scrolls(note: Long) -> None:
    note.wheel_to("Line 3.4.5")
    row = note.row("Line 3.4.5")
    pointer = Pointer(row, row.caret_rect(0).center().toPoint())
    pointer.to(row, row.caret_rect(8).center().toPoint())
    pointer.up()
    icon, port = note.reader.marker.icon, note.view.viewport()

    def beside() -> int:
        return icon.y() - row.mapTo(port, QPoint(0, 0)).y()

    was = beside()
    note.wheel(-1)
    assert icon.isVisible() and beside() == was
    for _ in range(12):
        note.wheel(-1)
    assert not icon.isVisible() and note.view.text_select.active
    for _ in range(13):
        note.wheel(1)
    assert icon.isVisible() and beside() == was
    assert port.rect().contains(QRect(icon.geometry()))


@pytest.mark.parametrize("room", [2, 45, 95])
def test_the_icon_and_the_bar_at_the_top_edge(note: Long, room: int) -> None:
    """Both are under the text without room for both above it, and never over it."""
    note.wheel_to("Line 3.4.5")
    row, port = note.row("Line 3.4.5"), note.view.viewport()
    bar = note.view.verticalScrollBar()
    text = row.mapTo(port, row.caret_rect(0).topLeft().toPoint()).y()
    bar.setValue(bar.value() + text - room)
    QTest.qWait(30)
    pointer = Pointer(row, row.caret_rect(0).center().toPoint())
    pointer.to(row, row.caret_rect(8).center().toPoint())
    pointer.up()
    marker = note.reader.marker
    QTest.mouseClick(marker.icon, LEFT)
    end = row.caret_rect(8)
    top = row.mapTo(port, end.topLeft().toPoint()).y()
    line = QRect(0, top, 2000, round(end.height()))
    for widget in (marker.icon, marker.bar):
        body = widget.geometry().adjusted(SHADOW, SHADOW, -SHADOW, -SHADOW)
        assert widget.isVisible() and port.rect().contains(body)
        assert not body.intersects(line)
    assert (marker.icon.y() > top) == (room < 95)


def test_the_pill_fits_a_narrow_note(notes: Notes) -> None:
    pill = notes.marker.pill
    pill.show_colour(GREEN)
    wide = pill.width()
    notes.view.setFixedWidth(wide - 20)
    assert pill.width() < wide
    assert notes.view.rect().contains(pill.geometry())
    assert pill.rect().contains(pill.stop_button.geometry())


def test_undo_reaches_a_row_outside_focus_mode(note: Long) -> None:
    note.wheel_to("Line 1.1.3")
    row = note.row("Line 1.1.3")
    pointer = Pointer(row, row.caret_rect(0).center().toPoint())
    pointer.to(row, row.caret_rect(8).center().toPoint())
    pointer.up()
    note.key(Qt.Key.Key_H, CTRL | SHIFT)
    assert note.reader.outliner.focus_on_section(note.ids["Section 5"])
    note.key(Qt.Key.Key_Z, CTRL)
    node = note.setup.repo.get_node(note.ids["Line 1.1.3"])
    assert node is not None and node.marks == ()
    assert note.reader.focus_mode.step_out()
    QTest.qWait(30)
    row = note.view.row(note.ids["Line 1.1.3"])  # type: ignore[assignment]
    assert row.marks == ()


def test_a_highlight_on_the_long_note_is_not_felt(note: Long) -> None:
    """Over a thousand rows. Nearly all of it is storing the note."""
    note.wheel_to("Item 100")
    note.view.rows()  # the worst case: every row was scrolled past
    row = note.row("Item 100")
    times = []
    for _ in range(5):
        pointer = Pointer(row, row.caret_rect(0).center().toPoint())
        pointer.to(row, row.caret_rect(8).center().toPoint())
        pointer.up()
        start = time.perf_counter()
        note.key(Qt.Key.Key_H, CTRL | SHIFT)
        times.append(time.perf_counter() - start)
    print("highlight ms:", [round(t * 1000) for t in times])
    assert min(times) < 0.2

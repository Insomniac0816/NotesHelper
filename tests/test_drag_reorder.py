"""Drag to reorder in the reader (task 4.5).

Checks the "Done when" list: invalid drops are refused with no change, and one drag is
one undo step. Also: the drag starts on the handle, the indicator shows before, after or
inside, a selection moves together, Escape cancels, the page scrolls near its edges, and
Ctrl/Cmd+Shift+Up/Down move the selection from the keyboard.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.toolbar import DropPlace
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.reader.node_row import NodeRow, handle_tip
from notes_helper.ui.reader.note_view import DRAG_SCROLL_MAX, drag_scroll_step
from notes_helper.ui.theme import DARK
from test_reader_screen import WAIT_MS, Setup, _lecture, _open, _reader

CHAPTER = "Chapter 4 Memory"
HEADING = "1. Key Characteristics of Computer Memory"
LOCATION = "Location"
REFERS = "Refers to whether memory is internal or external"
LINE = "Internal memory is often main memory"
REGISTERS = "Registers are local memory"
CACHE = "Cache is another form of internal memory"
CAPACITY = "Capacity"
BYTES = "Expressed in bytes or words"

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NO_MODS = Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Setup:
    repo = Repository(connect(tmp_path / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    return Setup(repo, tmp_path, settings, _reader(qtbot, repo, tmp_path, settings))


def _start(setup: Setup) -> tuple[dict[str, int], NoteEditor]:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup, ids)
    assert setup.reader.enter_edit_mode()
    editor = setup.reader.editor
    assert editor is not None
    return ids, editor


def _row(setup: Setup, node_id: int) -> NodeRow:
    row = setup.reader.note_view.row(node_id)
    assert row is not None
    return row


def _click(setup: Setup, node_id: int, mods: Qt.KeyboardModifier = NO_MODS) -> None:
    row = _row(setup, node_id)
    center = row.outline_rect().center()
    QTest.mouseClick(row, LEFT, mods, QPoint(round(center.x()), round(center.y())))


def _grab(setup: Setup, node_id: int) -> NodeRow:
    """Press the row's drag handle; nothing moves yet."""
    row = _row(setup, node_id)
    center = row.handle_rect().center()
    QTest.mousePress(row, LEFT, NO_MODS, QPoint(round(center.x()), round(center.y())))
    return row


def _point(source: NodeRow, target: NodeRow, part: float) -> QPoint:
    """``part`` of the way down ``target``, in ``source``'s coordinates (the source row
    keeps the mouse while dragging)."""
    y = min(round(target.height() * part), target.height() - 1)
    return source.mapFromGlobal(target.mapToGlobal(QPoint(target.width() // 2, y)))


def _drag_to(setup: Setup, source: NodeRow, target_id: int, part: float) -> None:
    QTest.mouseMove(source, _point(source, _row(setup, target_id), part))


def _drag(setup: Setup, source_id: int, target_id: int, part: float) -> None:
    """Drag ``source_id`` by its handle to ``part`` of the way down ``target_id``'s row
    and let go."""
    source = _grab(setup, source_id)
    target = _row(setup, target_id)
    _drag_to(setup, source, target_id, part)
    QTest.mouseRelease(source, LEFT, NO_MODS, _point(source, target, part))


def _children(editor: NoteEditor, parent: int) -> list[int]:
    return [n.id for n in editor.tree.children(parent)]


# Dragging


def test_one_drag_is_one_undo_step(setup: Setup) -> None:
    ids, editor = _start(setup)
    before = editor.tree
    _drag(setup, ids[CACHE], ids[REFERS], 0.1)  # top quarter: before
    assert _children(editor, ids[LOCATION]) == [ids[CACHE], ids[REFERS], ids[LINE]]
    assert editor.session.history.undo_label == "Move"

    focused = _row(setup, ids[CACHE])
    assert QApplication.focusWidget() is focused  # the moved row keeps going
    QTest.keyClick(focused, Qt.Key.Key_Z, CTRL)
    assert editor.tree == before
    assert not editor.can_undo


def test_dragging_a_selection_moves_all_of_it_in_order(setup: Setup) -> None:
    ids, editor = _start(setup)
    before = editor.tree
    _click(setup, ids[CACHE])
    _click(setup, ids[LINE], CTRL)
    _drag(setup, ids[LINE], ids[CAPACITY], 0.5)  # the middle: inside, as the last children
    assert _children(editor, ids[CAPACITY])[-2:] == [ids[LINE], ids[CACHE]]
    assert _children(editor, ids[LINE]) == [ids[REGISTERS]]  # its subtree came along
    assert _children(editor, ids[LOCATION]) == [ids[REFERS]]
    assert setup.reader.selected_ids() == (ids[LINE], ids[CACHE])
    editor.undo()  # one step for the whole selection
    assert editor.tree == before


def test_dragging_an_unselected_row_moves_it_alone(setup: Setup) -> None:
    ids, editor = _start(setup)
    _click(setup, ids[REFERS])
    source = _grab(setup, ids[CACHE])
    assert setup.reader.selected_ids() == (ids[CACHE],)  # the pressed row is the selection
    _drag_to(setup, source, ids[REGISTERS], 0.9)
    view = setup.reader.note_view
    assert view.drag_ids == (ids[CACHE],)
    QTest.mouseRelease(source, LEFT, NO_MODS, _point(source, _row(setup, ids[REGISTERS]), 0.9))
    assert _children(editor, ids[LINE]) == [ids[REGISTERS], ids[CACHE]]  # re-parented
    assert _children(editor, ids[LOCATION]) == [ids[REFERS], ids[LINE]]


def test_indicator_shows_before_after_and_inside(setup: Setup) -> None:
    ids, _ = _start(setup)
    view = setup.reader.note_view
    indicator = view.drop_indicator
    source = _grab(setup, ids[CACHE])
    viewport = view.viewport()
    target = _row(setup, ids[REFERS])
    top = target.mapTo(viewport, QPoint(0, 0)).y()

    _drag_to(setup, source, ids[REFERS], 0.1)
    assert view.dragging
    assert view.drop_target is not None
    assert (view.drop_target.node_id, view.drop_target.place) == (ids[REFERS], DropPlace.BEFORE)
    assert indicator.isVisible() and not indicator.ring
    assert indicator.geometry().center().y() == pytest.approx(top, abs=1)

    _drag_to(setup, source, ids[REFERS], 0.5)
    assert view.drop_target.place is DropPlace.INSIDE
    assert indicator.isVisible() and indicator.ring
    assert indicator.geometry().contains(target.mapTo(viewport, target.rect().center()))

    _drag_to(setup, source, ids[REFERS], 0.9)
    assert view.drop_target.place is DropPlace.AFTER
    assert not indicator.ring
    assert indicator.geometry().center().y() == pytest.approx(top + target.height(), abs=1)
    assert source.cursor().shape() == Qt.CursorShape.ClosedHandCursor

    QTest.keyClick(source, Qt.Key.Key_Escape)
    assert not view.dragging and not indicator.isVisible()


def test_after_an_open_parent_means_its_first_child(setup: Setup) -> None:
    ids, editor = _start(setup)
    view = setup.reader.note_view
    source = _grab(setup, ids[BYTES])
    _drag_to(setup, source, ids[LOCATION], 0.9)
    assert view.drop_target is not None
    assert (view.drop_target.node_id, view.drop_target.place) == (ids[REFERS], DropPlace.BEFORE)
    QTest.mouseRelease(source, LEFT, NO_MODS, _point(source, _row(setup, ids[LOCATION]), 0.9))
    assert _children(editor, ids[LOCATION])[0] == ids[BYTES]


def test_after_a_collapsed_parent_carries_on_after_its_block(setup: Setup) -> None:
    ids, editor = _start(setup)
    view = setup.reader.note_view
    view.collapse(ids[LINE])
    _drag(setup, ids[REFERS], ids[LINE], 0.9)
    assert _children(editor, ids[LOCATION]) == [ids[LINE], ids[REFERS], ids[CACHE]]
    assert _children(editor, ids[LINE]) == [ids[REGISTERS]]


def test_invalid_drops_are_refused_with_no_change(setup: Setup) -> None:
    ids, editor = _start(setup)
    before = editor.tree
    view = setup.reader.note_view
    # Into its own subtree: no indicator, a "no" cursor, and letting go changes nothing.
    source = _grab(setup, ids[LOCATION])
    _drag_to(setup, source, ids[REFERS], 0.5)
    assert view.drop_target is not None and not view.drop_target.allowed
    assert not view.drop_indicator.isVisible()
    assert source.cursor().shape() == Qt.CursorShape.ForbiddenCursor
    QTest.mouseRelease(source, LEFT, NO_MODS, _point(source, _row(setup, ids[REFERS]), 0.5))
    assert not view.dragging
    # Onto itself, and to where it already is (before the next sibling).
    _drag(setup, ids[CACHE], ids[CACHE], 0.5)
    _drag(setup, ids[REFERS], ids[LINE], 0.1)
    assert editor.tree == before
    assert not editor.can_undo
    assert not view.changed_ids


def test_escape_cancels_the_drag(setup: Setup) -> None:
    ids, editor = _start(setup)
    before = editor.tree
    view = setup.reader.note_view
    source = _grab(setup, ids[CACHE])
    _drag_to(setup, source, ids[CAPACITY], 0.5)
    assert view.drop_target is not None and view.drop_target.allowed
    QTest.keyClick(source, Qt.Key.Key_Escape)
    assert not view.dragging
    QTest.mouseRelease(source, LEFT, NO_MODS, _point(source, _row(setup, ids[CAPACITY]), 0.5))
    assert editor.tree == before


def test_a_short_press_on_the_handle_moves_nothing(setup: Setup) -> None:
    ids, editor = _start(setup)
    before = editor.tree
    source = _grab(setup, ids[CACHE])
    assert setup.reader.selected_ids() == (ids[CACHE],)
    assert setup.reader.note_view.editor is None or not source.editor_active
    QTest.mouseMove(source, source.handle_rect().center().toPoint() + QPoint(2, 0))
    assert not setup.reader.note_view.dragging
    QTest.mouseRelease(source, LEFT, NO_MODS, source.handle_rect().center().toPoint())
    assert editor.tree == before


def test_no_drag_when_reading(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup, ids)
    row = _row(setup, ids[CACHE])
    assert not row.handles
    _drag(setup, ids[CACHE], ids[REFERS], 0.1)
    assert not setup.reader.note_view.dragging


def test_handle_names_the_keys() -> None:
    tip = handle_tip()
    assert "Drag" in tip and ("Up" in tip or "↑" in tip) and ("Down" in tip or "↓" in tip)


# Auto-scroll


def test_scroll_step_grows_towards_the_edges() -> None:
    assert drag_scroll_step(300, 600) == 0
    assert drag_scroll_step(40, 600) < 0
    assert drag_scroll_step(0, 600) == -DRAG_SCROLL_MAX
    assert drag_scroll_step(-50, 600) == -DRAG_SCROLL_MAX  # past the edge: full speed
    assert drag_scroll_step(560, 600) > 0
    assert drag_scroll_step(700, 600) == DRAG_SCROLL_MAX
    assert drag_scroll_step(10, 0) == 0
    assert 0 < drag_scroll_step(590, 600) <= DRAG_SCROLL_MAX
    assert drag_scroll_step(20, 600) < drag_scroll_step(40, 600)  # faster nearer the edge


def test_dragging_near_the_bottom_edge_scrolls_the_page(qtbot: QtBot, setup: Setup) -> None:
    ids, _ = _start(setup)
    setup.reader.resize(1400, 420)  # the note no longer fits
    view = setup.reader.note_view
    bar = view.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 0, timeout=WAIT_MS)
    qtbot.wait(100)  # the window settles at its minimum height (the edit bar's wrapping)
    bar.setValue(0)
    source = _grab(setup, ids[REFERS])
    viewport = view.viewport()
    bottom = viewport.mapToGlobal(QPoint(viewport.width() // 2, viewport.height() - 2))
    QTest.mouseMove(source, source.mapFromGlobal(bottom))
    qtbot.waitUntil(lambda: bar.value() == bar.maximum(), timeout=WAIT_MS)
    assert view.drop_target is not None  # the target follows the page under the pointer
    QTest.keyClick(source, Qt.Key.Key_Escape)


# Keyboard


def test_keys_move_the_selection_up_and_down(setup: Setup) -> None:
    ids, editor = _start(setup)
    before = editor.tree
    _click(setup, ids[CACHE])
    text_box = setup.reader.note_view.editor
    assert text_box is not None
    QTest.keyClick(text_box, Qt.Key.Key_Escape)  # stop typing
    row = _row(setup, ids[CACHE])
    assert QApplication.focusWidget() is row
    QTest.keyClick(row, Qt.Key.Key_Up, CTRL | SHIFT)
    assert _children(editor, ids[LOCATION]) == [ids[REFERS], ids[CACHE], ids[LINE]]
    assert editor.session.history.undo_label == "Move up"
    # The moved row keeps the focus, so the key can be pressed again.
    row = _row(setup, ids[CACHE])
    assert QApplication.focusWidget() is row
    QTest.keyClick(row, Qt.Key.Key_Up, CTRL | SHIFT)
    assert _children(editor, ids[LOCATION]) == [ids[CACHE], ids[REFERS], ids[LINE]]
    row = _row(setup, ids[CACHE])
    QTest.keyClick(row, Qt.Key.Key_Up, CTRL | SHIFT)  # first already: nothing
    assert _children(editor, ids[LOCATION]) == [ids[CACHE], ids[REFERS], ids[LINE]]
    QTest.keyClick(row, Qt.Key.Key_Down, CTRL | SHIFT)
    QTest.keyClick(_row(setup, ids[CACHE]), Qt.Key.Key_Down, CTRL | SHIFT)
    assert editor.tree == before
    for _ in range(4):
        editor.undo()
    assert editor.tree == before
    assert not editor.can_undo


def test_keys_move_a_selection_of_blocks_as_one_step(setup: Setup) -> None:
    ids, editor = _start(setup)
    before = editor.tree
    _click(setup, ids[REFERS])
    _click(setup, ids[LINE], CTRL)
    QTest.keyClick(_row(setup, ids[LINE]), Qt.Key.Key_Down, CTRL | SHIFT)
    assert _children(editor, ids[LOCATION]) == [ids[CACHE], ids[REFERS], ids[LINE]]
    assert _children(editor, ids[LINE]) == [ids[REGISTERS]]
    assert setup.reader.selected_ids() == (ids[REFERS], ids[LINE])
    editor.undo()
    assert editor.tree == before


def test_keys_move_the_node_being_typed_in(setup: Setup) -> None:
    ids, editor = _start(setup)
    view = setup.reader.note_view
    assert view.edit(ids[CACHE], 3)
    text_box = view.editor
    assert text_box is not None and QApplication.focusWidget() is text_box
    QTest.keyClick(text_box, Qt.Key.Key_Up, CTRL | SHIFT)
    assert _children(editor, ids[LOCATION]) == [ids[REFERS], ids[CACHE], ids[LINE]]
    assert view.editing_row is not None and view.editing_row.node_id == ids[CACHE]
    assert view.editor is not None and view.editor.textCursor().position() == 3

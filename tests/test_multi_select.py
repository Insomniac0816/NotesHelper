"""Multi-select in edit mode (task 4.3).

Checks the "Done when" list: Shift+click selects a range in the order rows are shown,
and selecting a parent selects its children for moves, not for text edits. Also: plain
click, Ctrl/Cmd+click, Escape, Shift+Up/Down and the toolbar count.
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
from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.row_look import Outline
from notes_helper.ui.reader.state import SELECT_BLOCKS_SETTING
from notes_helper.ui.settings.store import CONFIRM_DELETE
from notes_helper.ui.theme import DARK, LIGHT, ThemeTokens
from test_reader_screen import Setup, _lecture, _open, _reader

HEADING = "1. Key Characteristics of Computer Memory"
LOCATION = "Location"
REFERS = "Refers to whether memory is internal or external"
LINE = "Internal memory is often main memory"
REGISTERS = "Registers are local memory"
CACHE = "Cache is another form of internal memory"
CAPACITY = "Capacity"

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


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


def _click(setup: Setup, node_id: int, mods: Qt.KeyboardModifier | None = None) -> None:
    row = setup.reader.note_view.row(node_id)
    assert row is not None
    point = QPoint(round(row.outline_rect().center().x()), round(row.outline_rect().center().y()))
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, mods or Qt.KeyboardModifier.NoModifier, point)


def test_click_ctrl_click_and_escape(setup: Setup) -> None:
    ids, _ = _start(setup)
    view, bar = setup.reader.note_view, setup.reader.toolbar
    _click(setup, ids[CACHE])
    assert setup.reader.tools.selected_ids() == (ids[CACHE],)
    assert view.editing_row is view.row(ids[CACHE])

    _click(setup, ids[REFERS], CTRL)
    assert setup.reader.tools.selected_ids() == (ids[REFERS], ids[CACHE])  # reading order
    assert setup.reader.selection_count.isVisible()
    assert setup.reader.selection_count.text() == "2 selected"
    assert view.editing_row is None  # Ctrl+click does not edit text
    row = view.row(ids[REFERS])
    assert row is not None and row.selected and row.hasFocus()

    _click(setup, ids[CACHE], CTRL)  # again: removed
    assert setup.reader.tools.selected_ids() == (ids[REFERS],)

    QTest.keyClick(row, Qt.Key.Key_Escape)
    assert setup.reader.tools.selected_ids() == ()
    assert not setup.reader.selection_count.isVisible()
    assert not any(c.isEnabled() for c in bar.selection_controls)

    _click(setup, ids[CAPACITY])
    assert setup.reader.tools.selected_ids() == (ids[CAPACITY],)


def test_three_states_look_different_after_two_escapes(setup: Setup) -> None:
    """Typing is a solid accent outline; Escape leaves a muted focus ring on the row;
    a second Escape clears the selection but keeps the keyboard focus and its ring."""
    ids, _ = _start(setup)
    view = setup.reader.note_view
    _click(setup, ids[CACHE])
    row = _row(setup, ids[CACHE])
    assert row.outline is Outline.TYPING and row.selected
    editor = view.editor
    assert editor is not None
    QTest.keyClick(editor, Qt.Key.Key_Escape)  # stop typing
    assert (row.hasFocus(), row.outline, row.selected) == (True, Outline.FOCUS, True)
    QTest.keyClick(row, Qt.Key.Key_Escape)  # clear the selection
    assert (row.hasFocus(), row.outline, row.selected) == (True, Outline.FOCUS, False)
    assert _row(setup, ids[REFERS]).outline is Outline.IDLE
    QTest.keyClick(row, Qt.Key.Key_Down)  # the keyboard carries on from here
    assert setup.reader.tools.selected_ids() == (ids[CAPACITY],)


@pytest.mark.parametrize("tokens", [DARK, LIGHT], ids=["dark", "light"])
def test_focus_ring_colour_differs_from_idle_and_typing(tokens: ThemeTokens) -> None:
    assert len({tokens.border, tokens.text_muted, tokens.accent}) == 3


def test_shift_click_range_follows_visual_order(setup: Setup) -> None:
    ids, _ = _start(setup)
    view = setup.reader.note_view
    view.collapse(ids[LINE])  # Registers is hidden: not part of a range
    _click(setup, ids[CACHE])
    _click(setup, ids[REFERS], SHIFT)  # upwards
    assert setup.reader.tools.selected_ids() == (ids[REFERS], ids[LINE], ids[CACHE])
    _click(setup, ids[CAPACITY], SHIFT)  # the anchor stays on Cache
    assert setup.reader.tools.selected_ids() == (ids[CACHE], ids[CAPACITY])
    assert view.row(ids[CAPACITY]) is not None and view.editing_row is None


def test_shift_arrows_extend_the_selection(setup: Setup) -> None:
    ids, _ = _start(setup)
    view = setup.reader.note_view
    view.collapse(ids[LINE])
    row = view.row(ids[REFERS])
    assert row is not None
    view.focus_row(row)
    QTest.keyClick(row, Qt.Key.Key_Down, SHIFT)
    QTest.keyClick(_row(setup, ids[LINE]), Qt.Key.Key_Down, SHIFT)
    assert setup.reader.tools.selected_ids() == (ids[REFERS], ids[LINE], ids[CACHE])
    QTest.keyClick(_row(setup, ids[CACHE]), Qt.Key.Key_Up)  # a plain arrow: one row again
    assert setup.reader.tools.selected_ids() == (ids[LINE],)


def test_selecting_a_parent_moves_its_children_but_restyles_it_alone(setup: Setup) -> None:
    setup.settings.setValue(CONFIRM_DELETE.key, False)  # Drop block acts at once
    ids, editor = _start(setup)
    bar = setup.reader.toolbar
    _click(setup, ids[LINE])
    _click(setup, ids[CACHE], CTRL)

    bar.colour_chosen.emit("red")
    assert editor.tree[ids[LINE]].style.colour == "red"
    assert editor.tree[ids[REGISTERS]].style.colour is None  # the child is not restyled

    bar.indent_clicked.emit()  # one undo step, children carried along
    assert editor.tree[ids[LINE]].parent_id == ids[REFERS]
    assert editor.tree[ids[REGISTERS]].parent_id == ids[LINE]
    assert editor.tree[ids[CACHE]].parent_id == ids[REFERS]
    assert setup.reader.tools.selected_ids() == (ids[LINE], ids[CACHE])  # kept after the redraw
    editor.undo()
    assert editor.tree[ids[LINE]].parent_id == ids[LOCATION]
    assert editor.tree[ids[CACHE]].parent_id == ids[LOCATION]

    bar.drop_block_clicked.emit()
    assert ids[REGISTERS] not in editor.tree
    assert setup.reader.tools.selected_ids() == ()


def test_type_change_skips_unselected_children(setup: Setup) -> None:
    ids, editor = _start(setup)
    _click(setup, ids[LOCATION])
    _click(setup, ids[CAPACITY], CTRL)
    setup.reader.toolbar.type_chosen.emit(NodeType.HEADING)
    assert editor.tree[ids[LOCATION]].type is NodeType.HEADING
    assert editor.tree[ids[REFERS]].type is NodeType.LINE
    assert setup.reader.selection_count.text() == "2 selected"


def test_selection_is_not_shown_outside_edit_mode(setup: Setup) -> None:
    ids, _ = _start(setup)
    _click(setup, ids[CACHE])
    assert setup.reader.save_edits()
    row = setup.reader.note_view.row(ids[CACHE])
    assert row is not None and not row.selected
    assert setup.reader.tools.selected_ids() == ()


def test_parent_highlights_its_row_alone_with_the_setting_off(setup: Setup) -> None:
    setup.settings.setValue(SELECT_BLOCKS_SETTING, False)
    ids, _ = _start(setup)
    _click(setup, ids[LOCATION])
    assert _row(setup, ids[LOCATION]).selected
    assert all(_row(setup, ids[n]).band is None for n in (LOCATION, REFERS, LINE, CACHE))


def test_selecting_a_parent_tints_the_whole_block_by_default(setup: Setup) -> None:
    ids, editor = _start(setup)
    view = setup.reader.note_view
    _click(setup, ids[LOCATION])
    root = _row(setup, ids[LOCATION])
    block = [_row(setup, ids[n]) for n in (LOCATION, REFERS, LINE, REGISTERS, CACHE)]
    assert all(row.band is root for row in block)
    assert all(row.in_block for row in block[1:]) and not root.in_block
    assert _row(setup, ids[CAPACITY]).band is None
    # One band: rounded at the parent's top and the last child's bottom, joined between.
    assert block[0].band_rect().top() >= 0 > block[1].band_rect().top()
    assert block[-1].band_rect().bottom() <= block[-1].height() < block[-2].band_rect().bottom()
    assert "in a selected block" in block[2].accessibleDescription()

    view.toggle(ids[LOCATION])  # collapsed: the band is the parent's row alone
    assert root.band is root and root.band_rect() == root.outline_rect()
    view.toggle(ids[LOCATION])
    assert _row(setup, ids[CACHE]).band is root

    view.set_select_blocks(False)  # takes effect at once
    assert all(row.band is None for row in block) and root.selected
    view.set_select_blocks(True)

    # Only the look changes: the selection, and what text edits act on, are the parent.
    assert setup.reader.tools.selected_ids() == (ids[LOCATION],)
    setup.reader.toolbar.colour_chosen.emit("red")  # redraws the rows
    assert editor.tree[ids[LOCATION]].style.colour == "red"
    assert editor.tree[ids[REFERS]].style.colour is None
    assert _row(setup, ids[CACHE]).band is _row(setup, ids[LOCATION])  # kept after redraw


def _open_lecture(setup: Setup) -> dict[str, int]:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup, ids)
    return ids


def test_reading_a_clicked_heading_frames_its_subtopics(setup: Setup) -> None:
    ids = _open_lecture(setup)
    view = setup.reader.note_view
    _click(setup, ids[LOCATION])
    root = _row(setup, ids[LOCATION])
    assert root.hasFocus() and not root.editing
    block = [_row(setup, ids[n]) for n in (LOCATION, REFERS, LINE, REGISTERS, CACHE)]
    assert all(row.band is root for row in block)
    assert _row(setup, ids[CAPACITY]).band is None
    # One frame: open between the rows it joins, closed at the heading's top and the
    # last subtopic's bottom.
    assert block[0].band_rect().top() >= 0 > block[1].band_rect().top()
    assert block[-1].band_rect().bottom() <= block[-1].height() < block[-2].band_rect().bottom()
    assert "in the focused block" in block[1].accessibleDescription()

    _click(setup, ids[CAPACITY])  # the frame moves with the focus
    assert all(row.band is None for row in block)
    assert _row(setup, ids[CAPACITY]).band is _row(setup, ids[CAPACITY])
    setup.reader.search.setFocus()
    QApplication.processEvents()
    assert _row(setup, ids[CAPACITY]).band is None  # no focus, no frame

    view.set_select_blocks(False)  # the one setting: the heading's own ring alone
    _click(setup, ids[LOCATION])
    assert root.hasFocus() and all(row.band is None for row in block)


def test_one_setting_turns_off_blocks_when_reading_and_editing(setup: Setup) -> None:
    setup.settings.setValue(SELECT_BLOCKS_SETTING, False)
    ids = _open_lecture(setup)
    _click(setup, ids[LOCATION])
    assert _row(setup, ids[REFERS]).band is None
    assert setup.reader.enter_edit_mode()
    _click(setup, ids[LOCATION])
    assert _row(setup, ids[REFERS]).band is None

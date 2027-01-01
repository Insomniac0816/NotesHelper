"""Move under... in the reader (task 4.4).

Checks the "Done when" list: one undo step reverses the whole move, and it works from
the keyboard (Ctrl/Cmd+Shift+M, type to search, arrows, Enter, Escape). Also: the
toolbar button, parents that would make a cycle are hidden, and the selection keeps its
relative order.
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
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.move_picker import (
    INDENT,
    NO_MATCH_TEXT,
    MovePickerPopup,
    message_text,
)
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.overlay import PopupOverlay
from notes_helper.ui.reader.edit_tools import MOVE_UNDER_KEYS
from notes_helper.ui.reader.reader_screen import native_keys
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


def _click(setup: Setup, node_id: int, mods: Qt.KeyboardModifier | None = None) -> None:
    row = setup.reader.note_view.row(node_id)
    assert row is not None
    rect = row.outline_rect()
    point = QPoint(round(rect.center().x()), round(rect.center().y()))
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, mods or Qt.KeyboardModifier.NoModifier, point)


def _picker(setup: Setup) -> MovePickerPopup:
    overlays = setup.reader.window().findChildren(PopupOverlay)
    assert len(overlays) == 1
    popup = overlays[0].popup
    assert isinstance(popup, MovePickerPopup)
    return popup


def _closed(qtbot: QtBot, setup: Setup) -> None:
    window = setup.reader.window()
    qtbot.waitUntil(lambda: not window.findChildren(PopupOverlay), timeout=WAIT_MS)


def test_button_sits_after_outdent_and_needs_a_selection(setup: Setup) -> None:
    ids, _ = _start(setup)
    bar = setup.reader.toolbar
    controls = bar.selection_controls
    assert controls.index(bar.move_under_button) == controls.index(bar.outdent_button) + 1
    assert native_keys(MOVE_UNDER_KEYS[0]) in bar.move_under_button.toolTip()
    assert bar.move_under_button.accessibleName() == "Move under…"
    assert not bar.move_under_button.isEnabled()
    assert setup.reader.tools.move_under() is None  # nothing selected: no picker

    _click(setup, ids[CACHE])
    assert bar.move_under_button.isEnabled()


def test_keyboard_moves_the_selection_in_order_as_one_undo_step(qtbot: QtBot, setup: Setup) -> None:
    ids, editor = _start(setup)
    before = editor.tree
    # Picked bottom first: they still land in reading order, LINE carrying REGISTERS.
    _click(setup, ids[CACHE])
    _click(setup, ids[LINE], CTRL)
    view = setup.reader.note_view
    clicked = view.row(ids[LINE])
    assert clicked is not None and QApplication.focusWidget() is clicked
    QTest.keyClick(clicked, Qt.Key.Key_M, CTRL | SHIFT)
    popup = _picker(setup)
    assert QApplication.focusWidget() is popup.search

    QTest.keyClicks(popup.search, "capac")
    assert popup.shown_ids() == [ids[CAPACITY]]
    QTest.keyClick(popup.search, Qt.Key.Key_Return)
    _closed(qtbot, setup)

    tree = editor.tree
    assert [n.id for n in tree.children(ids[CAPACITY])][-2:] == [ids[LINE], ids[CACHE]]
    assert [n.id for n in tree.children(ids[LINE])] == [ids[REGISTERS]]
    assert [n.id for n in tree.children(ids[LOCATION])] == [ids[REFERS]]
    assert editor.session.history.undo_label == "Move under"

    # Focus is on the first moved row, so the keyboard carries on with no click.
    focused = view.row(ids[LINE])
    assert focused is not None and QApplication.focusWidget() is focused
    assert setup.reader.tools.selected_ids() == (ids[LINE], ids[CACHE])
    QTest.keyClick(focused, Qt.Key.Key_Z, CTRL)  # one undo puts everything back
    assert editor.tree == before
    assert not editor.can_undo


def test_parents_that_would_make_a_cycle_are_hidden(setup: Setup) -> None:
    ids, _ = _start(setup)
    _click(setup, ids[LOCATION])
    popup = setup.reader.tools.move_under()
    assert popup is not None
    shown = popup.shown_ids()
    for inside in (LOCATION, REFERS, LINE, REGISTERS, CACHE):
        assert ids[inside] not in shown
    for picture in ("Memory hierarchy", "A diagram on its own"):
        assert ids[picture] not in shown
    assert shown == [ids[CHAPTER], ids["CS1234:"], ids[HEADING], ids[CAPACITY], ids[BYTES]]
    texts = [popup.list.item(i).text() for i in range(popup.list.count())]
    assert texts[3] == INDENT * 2 + CAPACITY  # indented as in the note
    popup.reject()


def test_arrows_pick_and_escape_changes_nothing(qtbot: QtBot, setup: Setup) -> None:
    ids, editor = _start(setup)
    before = editor.tree
    _click(setup, ids[BYTES])
    popup = setup.reader.tools.move_under()
    assert popup is not None
    assert popup.current_id() == popup.shown_ids()[0]
    QTest.keyClick(popup.search, Qt.Key.Key_Down)
    QTest.keyClick(popup.search, Qt.Key.Key_Down)
    assert popup.current_id() == popup.shown_ids()[2]
    assert QApplication.focusWidget() is popup.search  # typing still searches
    QTest.keyClick(popup.search, Qt.Key.Key_Escape)
    _closed(qtbot, setup)
    assert popup.chosen_id is None
    assert editor.tree == before
    assert not editor.can_undo


def test_no_match_disables_move(setup: Setup) -> None:
    ids, editor = _start(setup)
    before = editor.tree
    _click(setup, ids[CACHE])
    popup = setup.reader.tools.move_under()
    assert popup is not None
    QTest.keyClicks(popup.search, "zzz nothing")
    assert popup.shown_ids() == []
    assert not popup.move_button.isEnabled()
    assert popup.empty_label.isVisibleTo(popup) and popup.empty_label.text() == NO_MATCH_TEXT
    QTest.keyClick(popup.search, Qt.Key.Key_Return)  # nothing to pick: stays open
    assert not popup.finished
    popup.reject()
    assert editor.tree == before


def test_button_and_double_click_open_a_collapsed_parent(qtbot: QtBot, setup: Setup) -> None:
    ids, editor = _start(setup)
    view = setup.reader.note_view
    view.collapse(ids[CAPACITY])
    _click(setup, ids[REFERS])
    setup.reader.toolbar.move_under_button.click()
    popup = _picker(setup)
    row = popup.shown_ids().index(ids[CAPACITY])
    item = popup.list.item(row)
    rect = popup.list.visualItemRect(item)
    # Qt's item views take a double-click only on the item the first click pressed.
    QTest.mouseClick(popup.list.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    QTest.mouseDClick(popup.list.viewport(), Qt.MouseButton.LeftButton, pos=rect.center())
    _closed(qtbot, setup)
    assert editor.tree[ids[REFERS]].parent_id == ids[CAPACITY]
    assert not view.is_hidden(ids[REFERS])  # the parent opened to show it
    assert setup.reader.tools.selected_ids() == (ids[REFERS],)


def test_the_message_fits_one_row_and_several() -> None:
    end = " go to the end of the parent you pick."
    assert message_text(1) == "The selected node and everything under it" + end
    assert message_text(3) == "The 3 selected nodes and everything under them" + end

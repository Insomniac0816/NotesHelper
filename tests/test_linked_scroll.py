"""Live linked scrolling in Split (task 8.6), with real clicks, keys and wheel turns.

Checks: the Link button and Ctrl/Cmd+Shift+L turn it on and off, in Split only, and the
state is kept with the settings, off at first, the same as the switch in Settings; turning
the pane's page scrolls the note to that page's first row and scrolling the note turns the
pane, in Single page and Continuous, with 6.12's rules for pages with no rows, collapsed
parents and focus mode; one scroll moves the other side once, also with smooth scrolling;
nothing follows while a row is typed in or dragged, nor afterwards until the next scroll;
the focus stays where it is, and a page turned from the note leaves the note in place.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea
from pytestqt.qtbot import QtBot

from notes_helper.core.settings_defs import Motion
from notes_helper.ui import motion
from notes_helper.ui.reader.linked_scroll import FOLLOW_MS
from notes_helper.ui.reader.pdf_place import PdfMode, ScrollMode
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.shortcuts import tip_text
from test_reader_screen import Setup
from test_reader_screen import _theme as _theme
from test_reader_screen import setup as setup
from test_view_sync import _click_mode, _focused, _scroll_note, _top, _turn_to
from test_view_sync import lecture as lecture

LINK_KEYS = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
SETTLE_MS = 3 * FOLLOW_MS

Lecture = tuple[Setup, dict[str, int]]


class Moves:
    """Every page the pane turned to and every value the note's bar took."""

    def __init__(self, reader: ReaderScreen) -> None:
        self.pages: list[int] = []
        self.values: list[int] = []
        reader.pdf_pane.page_turned.connect(self.pages.append)
        reader.note_view.verticalScrollBar().valueChanged.connect(self.values.append)

    def clear(self) -> None:
        self.pages.clear()
        self.values.clear()


def _click_link(reader: ReaderScreen) -> None:
    QTest.mouseClick(reader.pdf_pane.link_button, Qt.MouseButton.LeftButton)


def _wheel(area: QScrollArea, notches: int) -> None:
    """Turn the wheel over ``area``; below 0 is down the page."""
    at = QPointF(area.viewport().rect().center())
    event = QWheelEvent(
        at,
        QPointF(area.viewport().mapToGlobal(at.toPoint())),
        QPoint(),
        QPoint(0, 120 * notches),
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(area.viewport(), event)


@pytest.fixture
def linked(qtbot: QtBot, lecture: Lecture) -> Lecture:
    """Split, the link on, the note at its top and the pane on page 1."""
    setup, _ids = lecture
    reader = setup.reader
    _click_mode(qtbot, reader, PdfMode.SPLIT)
    _click_link(reader)
    assert reader.pdf.scroll_linked()
    qtbot.wait(SETTLE_MS)
    assert reader.pdf_pane.page == 1
    return lecture


@pytest.fixture
def full_motion() -> Iterator[None]:
    motion.set_override(Motion.FULL)
    yield
    motion.finish_all()
    motion.set_override(Motion.OFF)


# The toggle


def test_the_button_shows_in_split_only_and_is_off_at_first(qtbot: QtBot, lecture: Lecture) -> None:
    setup, _ids = lecture
    reader, button = setup.reader, setup.reader.pdf_pane.link_button
    for mode in (PdfMode.PDF, PdfMode.SPLIT):
        _click_mode(qtbot, reader, mode)
        assert button.isVisibleTo(reader) is (mode is PdfMode.SPLIT)
    assert button.isEnabled() and not button.isChecked()
    assert not reader.pdf.scroll_linked()
    assert tip_text("Ctrl+Shift+L") in button.toolTip()


def test_the_button_and_the_key_toggle_it_and_keep_the_focus(
    qtbot: QtBot, lecture: Lecture
) -> None:
    setup, ids = lecture
    reader, pane = setup.reader, setup.reader.pdf_pane
    _click_mode(qtbot, reader, PdfMode.SPLIT)
    row = reader.note_view.row(ids["Line 1.2"])
    assert row is not None
    reader.note_view.focus_row(row)
    _click_link(reader)
    assert reader.prefs.get(store.LINK_SCROLL) and pane.link_button.isChecked()
    assert _focused(reader) == ids["Line 1.2"]
    QTest.keyClick(row, Qt.Key.Key_L, LINK_KEYS)
    assert not reader.prefs.get(store.LINK_SCROLL) and not pane.link_button.isChecked()
    assert _focused(reader) == ids["Line 1.2"]
    pane.focus_page()  # from the PDF's side too
    QTest.keyClick(pane.area, Qt.Key.Key_L, LINK_KEYS)
    assert reader.prefs.get(store.LINK_SCROLL) and pane.link_button.isChecked()
    assert QApplication.focusWidget() is pane.area


def test_the_key_does_nothing_outside_split(qtbot: QtBot, lecture: Lecture) -> None:
    setup, _ids = lecture
    reader = setup.reader
    reader.note_view.setFocus()
    QTest.keyClick(reader.note_view, Qt.Key.Key_L, LINK_KEYS)
    assert not reader.prefs.get(store.LINK_SCROLL)


def test_the_settings_switch_and_the_button_are_one_value(qtbot: QtBot, lecture: Lecture) -> None:
    setup, _ids = lecture
    reader = setup.reader
    _click_mode(qtbot, reader, PdfMode.SPLIT)
    reader.prefs.set(store.LINK_SCROLL, True)  # what the switch does
    assert reader.pdf_pane.link_button.isChecked() and reader.pdf.scroll_linked()
    reader.prefs.set(store.LINK_SCROLL, False)
    assert not reader.pdf_pane.link_button.isChecked() and not reader.pdf.scroll_linked()


def test_turning_it_on_brings_the_pdf_to_the_note(qtbot: QtBot, lecture: Lecture) -> None:
    setup, ids = lecture
    reader = setup.reader
    _click_mode(qtbot, reader, PdfMode.SPLIT)
    _scroll_note(reader, ids["Line 4.3"])
    qtbot.wait(SETTLE_MS)
    assert reader.pdf_pane.page == 1  # off: nothing follows
    _click_link(reader)
    assert reader.pdf_pane.page == 4
    assert _top(reader) == ids["Line 4.3"]


def test_off_neither_side_follows(qtbot: QtBot, linked: Lecture) -> None:
    setup, ids = linked
    reader = setup.reader
    _click_link(reader)
    _turn_to(reader, 4)
    qtbot.wait(SETTLE_MS)
    assert reader.note_view.verticalScrollBar().value() == 0
    _scroll_note(reader, ids["Line 2.5"])
    qtbot.wait(SETTLE_MS)
    assert reader.pdf_pane.page == 4


# Following


def test_paging_scrolls_the_note_once_and_keeps_the_focus(qtbot: QtBot, linked: Lecture) -> None:
    setup, ids = linked
    reader, pane = setup.reader, setup.reader.pdf_pane
    moves = Moves(reader)
    pane.focus_page()
    QTest.keyClick(pane.area, Qt.Key.Key_PageDown)
    qtbot.wait(SETTLE_MS)
    assert _top(reader) == ids["Page 2"]
    assert moves.pages == [2] and len(moves.values) == 1
    assert QApplication.focusWidget() is pane.area
    moves.clear()
    QTest.mouseClick(pane.next_button, Qt.MouseButton.LeftButton)
    qtbot.wait(SETTLE_MS)
    assert _top(reader) == ids["Page 2"]  # page 3 has no rows: page 2 stands for it
    assert moves.pages == [3] and moves.values == []
    _turn_to(reader, 5)
    qtbot.wait(SETTLE_MS)
    assert _top(reader) == ids["Page 5"] and pane.page == 5


@pytest.mark.parametrize("mode", list(ScrollMode))
def test_scrolling_the_note_turns_the_pane_once(
    qtbot: QtBot, linked: Lecture, mode: ScrollMode
) -> None:
    setup, ids = linked
    reader, pane = setup.reader, setup.reader.pdf_pane
    pane.set_scroll_mode(mode)
    row = reader.note_view.row(ids["Line 1.1"])
    assert row is not None
    reader.note_view.focus_row(row)
    qtbot.wait(SETTLE_MS)
    moves = Moves(reader)
    _scroll_note(reader, ids["Line 4.2"])
    qtbot.wait(SETTLE_MS)
    assert pane.page == 4 and moves.pages == [4]
    # Not moved back. A pixel is the rows made on the way, not as tall as expected (9.10).
    assert max(moves.values) - min(moves.values) <= 1 and _top(reader) == ids["Line 4.2"]
    assert _focused(reader) == ids["Line 1.1"]


def test_the_wheel_over_the_note_turns_the_pane(qtbot: QtBot, linked: Lecture) -> None:
    setup, ids = linked
    reader = setup.reader
    _scroll_note(reader, ids["Line 1.12"])
    qtbot.wait(SETTLE_MS)
    assert reader.pdf_pane.page == 1
    for _ in range(3):
        _wheel(reader.note_view, -1)
    top = _top(reader)
    qtbot.waitUntil(lambda: reader.pdf_pane.page == 2)
    assert _top(reader) == top


def test_the_wheel_over_the_strip_scrolls_the_note(qtbot: QtBot, linked: Lecture) -> None:
    setup, ids = linked
    reader, pane = setup.reader, setup.reader.pdf_pane
    pane.set_scroll_mode(ScrollMode.CONTINUOUS)
    qtbot.wait(SETTLE_MS)
    moves = Moves(reader)
    for _ in range(100):
        if pane.page != 1:
            break
        _wheel(pane.area, -1)
    value = pane.area.verticalScrollBar().value()
    qtbot.wait(SETTLE_MS)
    assert pane.page == 2 and moves.pages == [2]
    assert _top(reader) == ids["Page 2"] and len(moves.values) == 1
    assert pane.area.verticalScrollBar().value() == value  # the strip was not pulled


@pytest.mark.parametrize("mode", list(ScrollMode))
def test_no_loop_with_smooth_scrolling(
    qtbot: QtBot, linked: Lecture, full_motion: None, mode: ScrollMode
) -> None:
    """The smooth scroll passes the pages between: none of them turns the pane."""
    setup, ids = linked
    reader, pane = setup.reader, setup.reader.pdf_pane
    pane.set_scroll_mode(mode)
    qtbot.wait(SETTLE_MS)
    moves, bar = Moves(reader), reader.note_view.verticalScrollBar()
    pane.focus_page()
    QTest.keyClick(pane.area, Qt.Key.Key_End)
    assert motion.is_running(bar, "scroll")
    qtbot.waitUntil(lambda: not motion.running() and not pane.jumping)
    qtbot.wait(SETTLE_MS)
    assert len(moves.values) > 1 and bar.value() > 0
    assert pane.page == 8 and moves.pages == [8]
    # The note's own smooth jump (a search match, an outline entry) counts where it ends.
    view = reader.note_view
    moves.clear()
    assert view.jump_to(ids["Page 2"], lambda: view.scroll_to(ids["Page 2"]))
    assert motion.is_running(bar, "scroll")
    qtbot.waitUntil(lambda: not motion.running())
    qtbot.wait(SETTLE_MS)
    qtbot.waitUntil(lambda: not pane.jumping)
    assert pane.page == 2 and moves.pages == [2]
    assert _top(reader) == ids["Page 2"]


def test_near_the_end_the_pane_stays_on_the_page_turned_to(qtbot: QtBot, linked: Lecture) -> None:
    """Page 8 has no rows, and page 7's row cannot reach the top of a note that ends."""
    setup, _ids = linked
    reader, pane = setup.reader, setup.reader.pdf_pane
    moves = Moves(reader)
    _turn_to(reader, 8)
    qtbot.wait(SETTLE_MS)
    assert pane.page == 8 and moves.pages == [8]


def test_a_collapsed_parent_stands_for_its_rows_and_stays_collapsed(
    qtbot: QtBot, linked: Lecture
) -> None:
    setup, ids = linked
    reader = setup.reader
    reader.note_view.collapse(ids["Page 5"])
    collapsed = reader.note_view.collapsed
    qtbot.wait(SETTLE_MS)
    _turn_to(reader, 7)
    qtbot.wait(SETTLE_MS)
    assert _top(reader) == ids["Page 5"]
    assert reader.note_view.collapsed == collapsed and reader.pdf_pane.page == 7


def test_focus_mode_keeps_the_note_inside_the_branch(qtbot: QtBot, linked: Lecture) -> None:
    setup, ids = linked
    reader = setup.reader
    assert reader.focus_mode.hoist(ids["Page 6"])
    qtbot.wait(SETTLE_MS)
    _scroll_note(reader, ids["Line 6.3"])
    qtbot.wait(SETTLE_MS)
    assert reader.pdf_pane.page == 6
    _turn_to(reader, 2)
    qtbot.wait(SETTLE_MS)
    assert _top(reader) == ids["Line 6.3"] and reader.pdf_pane.page == 2
    _scroll_note(reader, ids["Line 6.6"])
    qtbot.wait(SETTLE_MS)
    assert reader.pdf_pane.page == 6


def test_a_page_shown_from_the_note_leaves_the_note_in_place(qtbot: QtBot, linked: Lecture) -> None:
    """A page tag, and Go to selected: the row asked about stays under the pointer."""
    setup, ids = linked
    reader, pane = setup.reader, setup.reader.pdf_pane
    _scroll_note(reader, ids["Line 2.9"])
    qtbot.wait(SETTLE_MS)
    top = _top(reader)
    reader.pdf.open_page(ids["Page 4"])
    qtbot.wait(SETTLE_MS)
    assert pane.page == 4 and _top(reader) == top
    row = reader.note_view.row(ids["Line 2.10"])
    assert row is not None
    reader.note_view.focus_row(row)
    QTest.mouseClick(pane.go_button, Qt.MouseButton.LeftButton)
    qtbot.wait(SETTLE_MS)
    assert pane.page == 2 and _top(reader) == top


def test_resizing_moves_neither_side(qtbot: QtBot, linked: Lecture) -> None:
    setup, _ids = linked
    reader, pane = setup.reader, setup.reader.pdf_pane
    _turn_to(reader, 8)
    qtbot.wait(SETTLE_MS)
    moves = Moves(reader)
    for share in (0.35, 0.65, 0.5):
        reader.pdf.set_split_share(share)
        qtbot.wait(SETTLE_MS)
    assert pane.page == 8 and moves.pages == []


def test_an_old_version_is_not_followed(qtbot: QtBot, linked: Lecture) -> None:
    setup, ids = linked
    reader = setup.reader
    version = setup.repo.add_version(ids["note"])
    assert reader.versions.view_version(version.id)
    qtbot.wait(SETTLE_MS)
    value = reader.note_view.verticalScrollBar().value()
    _turn_to(reader, 5)
    qtbot.wait(SETTLE_MS)
    assert reader.note_view.verticalScrollBar().value() == value


# Pauses


def test_typing_in_a_row_pauses_it_until_the_next_scroll(qtbot: QtBot, linked: Lecture) -> None:
    setup, ids = linked
    reader, pane, view = setup.reader, setup.reader.pdf_pane, setup.reader.note_view
    assert reader.enter_edit_mode()
    qtbot.wait(SETTLE_MS)
    row = view.row(ids["Line 1.2"])
    assert row is not None
    view.edit_row(row, None)
    assert view.editor is not None
    QTest.keyClicks(view.editor, "abc")
    value = view.verticalScrollBar().value()
    QTest.mouseClick(pane.next_button, Qt.MouseButton.LeftButton)
    qtbot.wait(SETTLE_MS)
    assert pane.page == 2
    assert view.verticalScrollBar().value() == value  # the note did not jump
    assert QApplication.focusWidget() is view.editor
    _scroll_note(reader, ids["Line 4.2"])
    view.close_editor()  # no catching up: the scroll was made while typing
    _scroll_note(reader, ids["Line 4.2"])
    qtbot.wait(SETTLE_MS)
    assert pane.page == 2
    _scroll_note(reader, ids["Line 5.2"])
    qtbot.wait(SETTLE_MS)
    assert pane.page == 5
    _turn_to(reader, 4)
    qtbot.wait(SETTLE_MS)
    assert _top(reader) == ids["Page 4"]


def test_dragging_rows_pauses_it(qtbot: QtBot, linked: Lecture) -> None:
    setup, ids = linked
    reader, pane, view = setup.reader, setup.reader.pdf_pane, setup.reader.note_view
    assert reader.enter_edit_mode()
    qtbot.wait(SETTLE_MS)
    row = view.row(ids["Line 1.2"])
    assert row is not None
    view.grab_row(row)
    view.drag_row(row, QPointF(row.mapToGlobal(QPoint(10, 30))))
    assert view.drag.dragging
    _scroll_note(reader, ids["Line 4.2"])
    qtbot.wait(SETTLE_MS)
    assert pane.page == 1
    value = view.verticalScrollBar().value()
    pane.show_page(5)
    assert view.verticalScrollBar().value() == value
    _scroll_note(reader, ids["Line 2.2"])
    view.cancel_drag()  # right after a scroll: still nothing to catch up
    qtbot.wait(SETTLE_MS)
    assert not view.drag.dragging and pane.page == 5
    _scroll_note(reader, ids["Line 4.4"])
    qtbot.wait(SETTLE_MS)
    assert pane.page == 4

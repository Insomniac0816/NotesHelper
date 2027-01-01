"""Edit and Done leave the student where they were reading (task 9.27).

The long note of ``test_rows_near_view``, scrolled with the wheel, then Edit and Done by button
and by key. Checks: the page stays where it is, also in Split and in focus mode, whether a row
was clicked before scrolling or not; the focus is on a row in view, which is not selected; a row
still in view keeps it; the place is there after the app is opened again; and undo and delete do
not go back to the top.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.pdf_place import PdfMode
from test_original_pdf import _ready
from test_reader_screen import WAIT_MS, _reader
from test_reader_screen import _theme as _theme
from test_rows_near_view import CTRL, LEFT, Long
from test_rows_near_view import built as built
from test_rows_near_view import note as note

HOW = pytest.mark.parametrize("how", ["button", "key"])
CLICKED = pytest.mark.parametrize("clicked", [False, True])


def _press(note: Long, how: str) -> None:
    """Edit or Done, as the student presses it."""
    if how == "button":
        QTest.mouseClick(note.reader.edit_button, LEFT)
    else:
        note.key(Qt.Key.Key_E, CTRL)
    QTest.qWait(30)  # the edit bar came or went, and the page with it


def _top(note: Long) -> int:
    """Which row is at the top of the view, counted from the start of the note."""
    place = note.view.scroll_position()
    assert place is not None
    return note.order.index(place[0])


def _assert_focus_in_view(note: Long) -> NodeRow:
    row = QApplication.focusWidget()
    assert isinstance(row, NodeRow)
    top = row.mapTo(note.view.viewport(), QPoint(0, 0)).y()
    assert top < note.view.viewport().height() and top + row.height() > 0
    note.assert_full()
    return row


def _assert_place(note: Long, was: int) -> None:
    """The row at the top is the one that was. Rows are lower while reading, so the same
    place can be just past its end."""
    assert 0 <= _top(note) - was <= 1


def _assert_kept(note: Long, was: int) -> None:
    _assert_place(note, was)
    _assert_focus_in_view(note)


@HOW
@CLICKED
def test_edit_and_done_stay_where_the_student_reads(note: Long, how: str, clicked: bool) -> None:
    if clicked:
        note.click("Line 1.1.3")
    note.wheel_to("Line 6.4.5")
    was = _top(note)
    _press(note, how)
    assert note.reader.is_editing()
    _assert_kept(note, was)
    assert not note.view.selected_ids  # so Delete does nothing to it
    note.wheel_to("Line 7.4.5")
    was = _top(note)
    _press(note, how)
    assert not note.reader.is_editing()
    _assert_kept(note, was)


def test_done_after_a_change_stays_where_the_student_reads(note: Long) -> None:
    note.wheel_to("Line 2.4.5")
    _press(note, "key")
    note.wheel_to("Line 2.4.5")
    note.click("Line 2.4.5")
    note.type("more ")
    note.wheel_to("Line 6.4.5")
    was = _top(note)
    _press(note, "button")
    assert note.reader.editing.says_saved()
    _assert_kept(note, was)


def test_edit_and_done_stay_in_split(note: Long, qtbot: QtBot) -> None:
    assert note.reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    _ready(qtbot, note.reader)
    note.wheel_to("Line 6.4.5")
    was = _top(note)
    _press(note, "button")
    _assert_kept(note, was)
    was = _top(note)
    _press(note, "button")
    _assert_kept(note, was)


def test_edit_and_done_stay_in_focus_mode(note: Long) -> None:
    assert note.reader.outliner.focus_on_section(note.ids["Section 5"])
    note.wheel_to("Item 100")
    was = _top(note)
    _press(note, "key")
    assert note.view.hoist == note.ids["Section 5"]
    _assert_kept(note, was)
    _press(note, "key")
    _assert_kept(note, was)


@HOW
def test_a_row_in_view_keeps_the_focus(note: Long, how: str) -> None:
    note.wheel_to("Line 6.4.5")
    note.click("Line 6.4.5")
    _press(note, how)
    note.assert_on("Line 6.4.5")
    note.key(Qt.Key.Key_Down)
    note.assert_on("Line 6.4.6")
    _press(note, how)
    note.assert_on("Line 6.4.6")
    _assert_focus_in_view(note)


def test_the_edit_bar_does_not_cover_the_row_with_the_focus(note: Long) -> None:
    """The view is lower in edit mode: the last row in it may be out of view then."""
    note.wheel_to("Line 6.4.5")
    last = note.top_rows()[-1]
    QTest.mouseClick(last, LEFT, pos=QPoint(60, 4))
    node_id = last.node_id
    was = _top(note)
    _press(note, "button")
    assert _assert_focus_in_view(note).node_id == node_id
    assert 0 <= _top(note) - was < 12  # only as far as it takes to see that row


def test_the_place_is_there_after_the_app_opens_again(note: Long, qtbot: QtBot) -> None:
    note.wheel_to("Line 6.4.5")
    _press(note, "button")
    _press(note, "button")
    place = note.view.scroll_position()
    assert place is not None and note.order.index(place[0]) > 100
    note.reader.shutdown()
    setup = note.setup
    again = _reader(qtbot, setup.repo, setup.folder, setup.settings)
    again.show_notebook(setup.repo.list_notebooks()[0].id)
    again.open_note(note.ids["note"])
    qtbot.waitUntil(lambda: again.note_view.scroll_position() == place, timeout=WAIT_MS)


def test_undo_and_delete_never_go_to_the_top(note: Long) -> None:
    note.wheel_to("Line 6.4.5")
    _press(note, "key")
    note.wheel_to("Line 6.4.5")
    note.click("Line 6.4.5")
    was = _top(note)
    editor = note.reader.editor
    assert editor is not None and editor.drop_blocks([note.ids["Line 6.4.5"]])
    assert note.ids["Line 6.4.5"] not in editor.tree
    _assert_kept(note, was)
    note.assert_on("Line 6.4.6")
    note.key(Qt.Key.Key_Z, CTRL)
    note.assert_on("Line 6.4.5")  # what came back, still in view
    _assert_place(note, was)


def test_a_change_with_the_focus_on_the_page_stays(note: Long) -> None:
    """The page itself has the focus, so there is no row to go back to."""
    note.wheel_to("Line 6.4.5")
    _press(note, "key")
    editor = note.reader.editor
    assert editor is not None
    was = _top(note)
    note.view.setFocus()
    assert editor.drop_blocks([note.ids["Line 6.4.4"]])
    _assert_kept(note, was)

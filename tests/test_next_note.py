"""Previous and Next note (task 6.8): the order, the bar at the end of a note, the PDF only
toolbar buttons and the keys, driven with real clicks and keys, checking where the focus
ends up."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.model import Note
from notes_helper.core.note_order import neighbour_note
from notes_helper.ui import shortcuts
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.shortcuts import tip_text
from test_original_pdf import _kept_pdf, _ready
from test_reader_screen import Setup, _lecture
from test_reader_screen import _theme as _theme
from test_reader_screen import setup as setup

CTRL = Qt.KeyboardModifier.ControlModifier
LEFT = Qt.MouseButton.LeftButton
TITLES = ("Memory", "Caches", "Virtual memory")


def _note(note_id: int) -> Note:
    return Note(note_id, 1, f"N{note_id}", None, "", "")


# Order


def test_neighbour_note_follows_the_order_without_wrapping() -> None:
    notes = [_note(5), _note(2), _note(9)]
    assert neighbour_note(notes, 2, 1) == notes[2]
    assert neighbour_note(notes, 2, -1) == notes[0]
    assert neighbour_note(notes, 9, 1) is None
    assert neighbour_note(notes, 5, -1) is None
    assert neighbour_note(notes, 7, 1) is None  # not one of them
    assert neighbour_note([notes[0]], 5, 1) is None


# The reader


@pytest.fixture
def notes(setup: Setup) -> Iterator[list[dict[str, int]]]:
    book = setup.repo.create_notebook("General Notes")
    ids = [_lecture(setup.repo, book.id, title) for title in TITLES]
    assert setup.reader.show_notebook(book.id, ids[0]["note"])
    setup.reader.activateWindow()
    yield ids


def _focused() -> QWidget:
    focused = QApplication.focusWidget()
    assert focused is not None
    return focused


def _assert_on_first_row(setup: Setup, note_id: int) -> None:
    assert setup.reader.note_id == note_id
    focused = _focused()
    rows = setup.reader.note_view.visible_rows()
    assert isinstance(focused, NodeRow) and focused is rows[0]


def _titles(setup: Setup) -> tuple[str | None, str | None]:
    """The bar's titles, read afresh (an attribute read would be narrowed by mypy)."""
    return setup.reader.note_view.note_nav.titles


def test_the_bar_names_the_notes_either_side(setup: Setup, notes: list[dict[str, int]]) -> None:
    nav = setup.reader.note_view.note_nav
    assert nav.isVisible()
    assert _titles(setup) == (None, "Caches")
    assert not nav.previous_button.isVisible() and nav.next_button.isVisible()
    assert nav.next_button.text() == "Next: Caches"
    assert nav.next_button.toolTip() == f"Next note: Caches ({tip_text('Ctrl+PgDown')})"
    setup.reader.open_note(notes[1]["note"])
    assert _titles(setup) == ("Memory", "Virtual memory")
    setup.reader.open_note(notes[2]["note"])
    assert _titles(setup) == ("Caches", None)
    assert not nav.next_button.isVisible()  # none on the last note


def test_clicking_next_opens_it_at_the_top_with_the_focus_on_it(
    setup: Setup, notes: list[dict[str, int]]
) -> None:
    view = setup.reader.note_view
    view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())
    QTest.mouseClick(view.note_nav.next_button, LEFT)
    _assert_on_first_row(setup, notes[1]["note"])
    assert view.verticalScrollBar().value() == 0
    QTest.mouseClick(view.note_nav.previous_button, LEFT)
    _assert_on_first_row(setup, notes[0]["note"])


def test_the_keys_go_on_and_back(setup: Setup, notes: list[dict[str, int]]) -> None:
    view = setup.reader.note_view
    view.focus_row(view.visible_rows()[3])
    QTest.keyClick(_focused(), Qt.Key.Key_PageDown, CTRL)
    _assert_on_first_row(setup, notes[1]["note"])
    QTest.keyClick(_focused(), Qt.Key.Key_PageDown, CTRL)
    _assert_on_first_row(setup, notes[2]["note"])
    QTest.keyClick(_focused(), Qt.Key.Key_PageDown, CTRL)  # the last: nothing
    _assert_on_first_row(setup, notes[2]["note"])
    QTest.keyClick(_focused(), Qt.Key.Key_PageUp, CTRL)
    _assert_on_first_row(setup, notes[1]["note"])


def test_enter_on_the_button_opens_the_note(setup: Setup, notes: list[dict[str, int]]) -> None:
    button = setup.reader.note_view.note_nav.next_button
    button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(button, Qt.Key.Key_Return)
    _assert_on_first_row(setup, notes[1]["note"])


def test_the_bar_is_hidden_in_focus_mode_edit_mode_and_a_version(
    setup: Setup, notes: list[dict[str, int]]
) -> None:
    reader = setup.reader
    nav = reader.note_view.note_nav
    assert reader.focus_mode.hoist(notes[0]["Location"])
    assert not nav.isVisible()
    assert reader.focus_mode.hoist(None)
    assert nav.isVisible()

    assert reader.enter_edit_mode()
    assert not nav.isVisible()
    assert reader.save_edits()
    assert nav.isVisible()

    version = setup.repo.add_version(notes[0]["note"])
    assert reader.versions.view_version(version.id)
    assert not nav.isVisible()
    assert not reader.note_list.next_note()  # nor the key
    reader.versions.view_current()
    assert nav.isVisible()


def test_the_keys_do_nothing_in_edit_mode(setup: Setup, notes: list[dict[str, int]]) -> None:
    reader = setup.reader
    assert reader.enter_edit_mode()
    location = notes[0]["Location"]
    assert reader.note_view.edit(location)
    QTest.keyClicks(_focused(), "!")
    editor = reader.note_view.editor
    QTest.keyClick(_focused(), Qt.Key.Key_PageDown, CTRL)
    QTest.keyClick(_focused(), Qt.Key.Key_PageUp, CTRL)
    assert reader.note_id == notes[0]["note"]  # still here, still editing
    assert reader.editor is not None
    assert _focused() is editor  # typing goes on
    assert any(n.content == "Location!" for n in reader.editor.tree.walk())


def test_moving_a_note_in_the_sidebar_changes_the_bar(
    setup: Setup, notes: list[dict[str, int]]
) -> None:
    setup.reader.note_list.move_note(notes[2]["note"], 1)  # Memory, Virtual memory, Caches
    assert setup.reader.note_view.note_nav.titles == (None, "Virtual memory")


def test_the_keys_are_on_the_shortcuts_table() -> None:
    names = {s.name: s for s in shortcuts.SHORTCUTS}
    assert names["note_previous"].keys == ("Ctrl+PgUp",)
    assert names["note_next"].keys == ("Ctrl+PgDown",)
    assert not names["note_next"].widget


# PDF only


def test_pdf_only_has_the_buttons_and_opens_the_first_page(
    qtbot: QtBot, setup: Setup, notes: list[dict[str, int]]
) -> None:
    reader = setup.reader
    for ids in notes:
        _kept_pdf(setup, ids["note"])
    book = setup.repo.list_notebooks()[0]
    reader.show_notebook(book.id, notes[1]["note"])  # read again: the notes have PDFs now
    reader.open_note(notes[0]["note"])
    _ready(qtbot, reader)
    pane = reader.pdf_pane
    assert not pane.note_next_button.isVisible()  # Notes only: not on a hidden toolbar
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    assert not pane.note_next_button.isVisible()  # Split: the bar in the note does it
    reader.pdf.set_pdf_mode(PdfMode.PDF)
    assert pane.note_next_button.isVisible() and pane.note_next_button.isEnabled()
    assert not pane.note_previous_button.isEnabled()  # the first note
    assert pane.note_next_button.toolTip() == f"Next note: Caches ({tip_text('Ctrl+PgDown')})"
    pane.show_page(3)

    QTest.mouseClick(pane.note_next_button, LEFT)
    assert reader.note_id == notes[1]["note"]
    assert reader.pdf.effective_pdf_mode() is PdfMode.PDF
    _ready(qtbot, reader)
    qtbot.waitUntil(lambda: pane.place.page == 1)  # the note's first source page
    assert pane.note_previous_button.isEnabled()

    pane.focus_page()
    QTest.keyClick(_focused(), Qt.Key.Key_PageDown, CTRL)  # the key works from the page
    assert reader.note_id == notes[2]["note"]
    assert pane.has_focus_inside()
    assert not pane.note_next_button.isEnabled()  # the last note


def test_pdf_only_hides_the_buttons_while_editing(
    qtbot: QtBot, setup: Setup, notes: list[dict[str, int]]
) -> None:
    reader = setup.reader
    _kept_pdf(setup, notes[0]["note"])
    book = setup.repo.list_notebooks()[0]
    reader.show_notebook(book.id, notes[1]["note"])
    reader.open_note(notes[0]["note"])
    _ready(qtbot, reader)
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    assert reader.enter_edit_mode()
    reader.pdf.set_pdf_mode(PdfMode.PDF)  # edit mode carries on, hidden
    assert not reader.pdf_pane.note_next_button.isVisible()
    assert not reader.note_list.next_note()
    assert reader.save_edits()
    assert reader.pdf_pane.note_next_button.isVisible()

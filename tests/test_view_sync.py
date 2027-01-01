"""Sync the note and the PDF pane on a view switch (task 6.12).

Checks: turning the PDF in PDF only, then showing the note, puts the note at that page's
first row with the focus on it, and with no page turned the note keeps its place;
scrolling the note in Notes only, then showing the pane, turns the pane to the top row's
page, and with no scroll the pane keeps its place; a page with no rows, a row with no page,
a row under a collapsed parent, focus mode, edit mode and an old version follow the task's
rules; with the setting off neither side moves. Views are switched with real input.
"""

from __future__ import annotations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.core.model import Node, NodeType, Style, TreeNode
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.pdf_place import PdfMode, ScrollMode
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.reader.view_sync import (
    first_node_on,
    nearest_page,
    page_near_row,
    shown_node,
)
from notes_helper.ui.settings import store
from test_original_pdf import _kept_pdf, _ready
from test_reader_screen import Setup, _open
from test_reader_screen import _theme as _theme
from test_reader_screen import setup as setup

CTRL = Qt.KeyboardModifier.ControlModifier
LINES = 12  # lines under each page's heading: the note is much taller than the window


# Pure parts


def _item(node_id: int, page: int | None) -> TreeNode:
    node = Node(
        id=node_id,
        note_id=1,
        parent_id=None,
        position=node_id,
        type=NodeType.LINE,
        content=str(node_id),
        style=Style(),
        source_page=page,
        image_path=None,
    )
    return TreeNode(node)


def test_a_page_with_no_rows_stands_for_the_nearest_earlier_page_else_later() -> None:
    pages = [2, 2, 4, 6]
    assert nearest_page(pages, 4) == 4
    assert nearest_page(pages, 5) == 4
    assert nearest_page(pages, 9) == 6
    assert nearest_page(pages, 1) == 2
    assert nearest_page([], 3) is None


def test_the_first_node_in_tree_order_from_the_page() -> None:
    nodes = [_item(1, 3), _item(2, None), _item(3, 2), _item(4, 3), _item(5, 5)]
    assert first_node_on(nodes, 3) == 1  # tree order, not page order
    assert first_node_on(nodes, 2) == 3
    assert first_node_on(nodes, 4) is None
    assert first_node_on([_item(1, None)], 1) is None


def test_a_hidden_node_goes_to_its_nearest_shown_ancestor() -> None:
    parents: dict[int, int | None] = {1: None, 2: 1, 3: 2}
    assert shown_node(3, parents, lambda i: True) == 3
    assert shown_node(3, parents, lambda i: i == 1) == 1
    assert shown_node(3, parents, lambda i: False) is None


def test_a_row_with_no_page_uses_the_nearest_row_above_else_below() -> None:
    pages = [None, 2, None, 4, None]
    assert page_near_row(pages, 3) == 4
    assert page_near_row(pages, 2) == 2
    assert page_near_row(pages, 4) == 4
    assert page_near_row(pages, 0) == 2  # nothing above: below
    assert page_near_row([None, None], 1) is None
    assert page_near_row(pages, 9) is None


# The reader


def _long_lecture(setup: Setup) -> dict[str, int]:
    """Pages 1, 2, 4, 5 and 6 each have a heading and lines; page 3 has no rows (a removed
    contents page), and neither has page 8. A line from page 7 sits at the end of page 5's
    heading, and a line the student wrote follows it."""
    book = setup.repo.create_notebook("General Notes")
    note = setup.repo.create_note(book.id, "Lecture")
    ids: dict[str, int] = {"note": note.id}

    def add(text: str, parent: str | None, page: int | None, kind: NodeType) -> None:
        parent_id = ids[parent] if parent else None
        node = setup.repo.add_node(note.id, kind, text, parent_id=parent_id, source_page=page)
        ids[text] = node.id

    add("Lecture", None, 1, NodeType.CHAPTER)
    for page in (1, 2, 4, 5, 6):
        add(f"Page {page}", "Lecture", page, NodeType.HEADING)
        for n in range(1, (LINES if page != 6 else 3 * LINES) + 1):
            add(f"Line {page}.{n}", f"Page {page}", page, NodeType.LINE)
        if page == 5:
            add("From page 7", "Page 5", 7, NodeType.LINE)
            add("My own note", "Page 5", None, NodeType.LINE)
    _kept_pdf(setup, note.id)
    return ids


@pytest.fixture
def lecture(setup: Setup, qtbot: QtBot) -> tuple[Setup, dict[str, int]]:
    ids = _long_lecture(setup)
    _open(setup, ids)
    _ready(qtbot, setup.reader)
    qtbot.wait(20)  # the scroll is restored once the layout has settled
    return setup, ids


def _click_mode(qtbot: QtBot, reader: ReaderScreen, mode: PdfMode) -> None:
    QTest.mouseClick(reader.mode_buttons[mode], Qt.MouseButton.LeftButton)
    qtbot.wait(20)  # the note settles after a timer
    assert reader.pdf.effective_pdf_mode() is mode


def _cycle(qtbot: QtBot, reader: ReaderScreen) -> None:
    """Ctrl/Cmd+\\ from where the focus is."""
    focus = QApplication.focusWidget() or reader
    QTest.keyClick(focus, Qt.Key.Key_Backslash, CTRL)
    qtbot.wait(20)


def _turn_to(reader: ReaderScreen, page: int) -> None:
    pane = reader.pdf_pane
    pane.focus_page()
    pane.page_box.setText(str(page))
    QTest.keyClick(pane.page_box, Qt.Key.Key_Return)
    assert pane.page == page


def _top(reader: ReaderScreen) -> int:
    row = reader.note_view.row_at_top()
    assert row is not None
    return row.node_id


def _focused(reader: ReaderScreen) -> int | None:
    focus = QApplication.focusWidget()
    while focus is not None and not isinstance(focus, NodeRow):
        focus = focus.parentWidget()
    return focus.node_id if focus is not None else None


def _scroll_note(reader: ReaderScreen, node_id: int) -> None:
    assert reader.note_view.scroll_to(node_id)
    assert _top(reader) == node_id


def test_turning_the_pdf_in_pdf_only_moves_the_note_to_that_page(
    qtbot: QtBot, lecture: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = lecture
    reader = setup.reader
    _click_mode(qtbot, reader, PdfMode.PDF)
    _turn_to(reader, 4)
    _click_mode(qtbot, reader, PdfMode.NOTES)
    assert _top(reader) == ids["Page 4"]
    assert _focused(reader) == ids["Page 4"]
    # To Split, with the key this time: PDF only, then on round to Split.
    _click_mode(qtbot, reader, PdfMode.PDF)
    _turn_to(reader, 5)
    _cycle(qtbot, reader)  # PDF only -> Notes only
    _cycle(qtbot, reader)  # Notes only -> Split
    assert reader.pdf.effective_pdf_mode() is PdfMode.SPLIT
    assert _top(reader) == ids["Page 5"]
    assert _focused(reader) == ids["Page 5"]
    assert reader.pdf_pane.page == 5  # the note did not move: the pane stays


def test_a_quick_look_at_the_pdf_keeps_the_note_where_it_was(
    qtbot: QtBot, lecture: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = lecture
    reader = setup.reader
    _scroll_note(reader, ids["Line 2.5"])
    _click_mode(qtbot, reader, PdfMode.PDF)
    _click_mode(qtbot, reader, PdfMode.NOTES)
    assert _top(reader) == ids["Line 2.5"]


def test_scrolling_the_note_in_notes_only_turns_the_pane(
    qtbot: QtBot, lecture: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = lecture
    reader = setup.reader
    pane = reader.pdf_pane
    _click_mode(qtbot, reader, PdfMode.SPLIT)
    _turn_to(reader, 2)
    reader.note_view.setFocus()
    _click_mode(qtbot, reader, PdfMode.NOTES)
    _cycle(qtbot, reader)  # Notes only -> Split, the note not scrolled
    assert reader.pdf.effective_pdf_mode() is PdfMode.SPLIT
    assert pane.page == 2
    _click_mode(qtbot, reader, PdfMode.NOTES)
    _scroll_note(reader, ids["Line 5.3"])
    _cycle(qtbot, reader)  # -> Split
    assert pane.page == 5
    _click_mode(qtbot, reader, PdfMode.NOTES)
    _scroll_note(reader, ids["Line 4.2"])
    _click_mode(qtbot, reader, PdfMode.PDF)
    assert pane.page == 4


def test_a_page_with_no_rows_goes_to_the_nearest_earlier_page(
    qtbot: QtBot, lecture: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = lecture
    reader = setup.reader
    _click_mode(qtbot, reader, PdfMode.PDF)
    _turn_to(reader, 3)  # a removed contents page
    _click_mode(qtbot, reader, PdfMode.NOTES)
    assert _top(reader) == ids["Page 2"] and _focused(reader) == ids["Page 2"]
    _click_mode(qtbot, reader, PdfMode.PDF)
    _turn_to(reader, 8)
    _click_mode(qtbot, reader, PdfMode.NOTES)
    assert _focused(reader) == ids["From page 7"]


def test_a_top_row_with_no_page_uses_the_row_above(
    qtbot: QtBot, lecture: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = lecture
    reader = setup.reader
    _scroll_note(reader, ids["My own note"])
    _click_mode(qtbot, reader, PdfMode.SPLIT)
    assert reader.pdf_pane.page == 7  # "From page 7" is just above it


def test_a_row_under_a_collapsed_parent_focuses_the_shown_ancestor(
    qtbot: QtBot, lecture: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = lecture
    reader = setup.reader
    reader.note_view.collapse(ids["Page 5"])
    collapsed = reader.note_view.collapsed
    _click_mode(qtbot, reader, PdfMode.PDF)
    _turn_to(reader, 7)
    _click_mode(qtbot, reader, PdfMode.SPLIT)
    assert _top(reader) == ids["Page 5"] and _focused(reader) == ids["Page 5"]
    assert reader.note_view.collapsed == collapsed


def test_focus_mode_stays_inside_the_hoisted_branch(
    qtbot: QtBot, lecture: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = lecture
    reader = setup.reader
    assert reader.focus_mode.hoist(ids["Page 6"])
    qtbot.wait(20)
    _scroll_note(reader, ids["Line 6.3"])
    _click_mode(qtbot, reader, PdfMode.PDF)
    _turn_to(reader, 2)  # outside the branch
    _click_mode(qtbot, reader, PdfMode.NOTES)
    assert reader.note_view.hoist == ids["Page 6"]
    assert _top(reader) == ids["Line 6.3"]  # the note did not move
    _scroll_note(reader, ids["Line 6.6"])
    _click_mode(qtbot, reader, PdfMode.PDF)
    assert reader.pdf_pane.page == 6  # the note moved: the pane follows
    _turn_to(reader, 5)
    _turn_to(reader, 6)  # back where it was hidden: no sync
    _click_mode(qtbot, reader, PdfMode.NOTES)
    assert _top(reader) == ids["Line 6.6"]


def test_edit_mode_keeps_its_session_and_history(
    qtbot: QtBot, lecture: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = lecture
    reader = setup.reader
    _click_mode(qtbot, reader, PdfMode.SPLIT)
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None and not editor.can_undo
    _click_mode(qtbot, reader, PdfMode.PDF)
    _turn_to(reader, 6)
    _click_mode(qtbot, reader, PdfMode.SPLIT)
    assert reader.editor is editor and reader.is_editing() and not editor.can_undo
    assert _top(reader) == ids["Page 6"] and _focused(reader) == ids["Page 6"]


def test_with_the_setting_off_neither_side_moves(
    qtbot: QtBot, lecture: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = lecture
    reader = setup.reader
    prefs = reader.prefs
    assert prefs.get(store.SYNC_VIEWS)  # on unless turned off
    prefs.set(store.SYNC_VIEWS, False)  # Settings > Reader > Original PDF (task 6.15)
    _scroll_note(reader, ids["Line 2.5"])
    _click_mode(qtbot, reader, PdfMode.PDF)
    page = reader.pdf_pane.page
    _turn_to(reader, 5 if page != 5 else 4)
    turned = reader.pdf_pane.page
    _click_mode(qtbot, reader, PdfMode.NOTES)
    assert _top(reader) == ids["Line 2.5"]
    _scroll_note(reader, ids["Line 6.4"])
    _click_mode(qtbot, reader, PdfMode.SPLIT)
    assert reader.pdf_pane.page == turned


def test_no_sync_while_viewing_an_old_version(
    qtbot: QtBot, lecture: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = lecture
    reader = setup.reader
    version = setup.repo.add_version(ids["note"])
    assert reader.versions.view_version(version.id)
    qtbot.wait(20)
    top = _top(reader)
    _click_mode(qtbot, reader, PdfMode.PDF)
    _turn_to(reader, 6)
    _click_mode(qtbot, reader, PdfMode.NOTES)
    assert _top(reader) == top


@pytest.mark.parametrize("to", [PdfMode.SPLIT, PdfMode.NOTES])
def test_a_page_late_in_the_strip_is_kept_on_a_switch(
    qtbot: QtBot, lecture: tuple[Setup, dict[str, int]], to: PdfMode
) -> None:
    """Continuous scrolling, PDF only, a page in the second half of the PDF: the switch
    narrows the strip, which must not make the pane (and so the note) read the last page."""
    setup, ids = lecture
    reader = setup.reader
    pane = reader.pdf_pane
    pane.set_scroll_mode(ScrollMode.CONTINUOUS)
    _click_mode(qtbot, reader, PdfMode.PDF)
    _turn_to(reader, 6)
    qtbot.waitUntil(lambda: not pane.jumping)  # the smooth scroll to the page ends
    _click_mode(qtbot, reader, to)
    assert pane.page == 6
    assert pane.page_box.text() == "6"
    assert _top(reader) == ids["Page 6"]
    assert _focused(reader) == ids["Page 6"]

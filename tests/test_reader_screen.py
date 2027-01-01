"""The reader (ui/reader/), tasks 3.2 and 3.3.

Checks: an empty notebook opens on the PDF drop zone (task 5.3); the header shows the open
note's reading time with the counts on hover, which change after Save and not on collapse;
collapsing hides a subtree behind a [+N] badge, with Collapse All and Expand All from buttons
and keys; a page tag opens the right page; a block spanning two pages stays one block; a
long note opens and scrolls quickly.

Search (3.3): every match is highlighted and counted; Enter, Shift+Enter and the buttons
step through them, wrapping; going to a match opens the collapsed nodes above it and
scrolls it into view; a blank search clears the highlights; the search follows the note
when it is read again with changed text (how edits arrive, task 4.1).
"""

from __future__ import annotations

import time
from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QFocusEvent,
    QImage,
)
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolTip
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.model import NodeType
from notes_helper.core.reading import reading_stats
from notes_helper.db import Repository, connect
from notes_helper.db.files import note_dir
from notes_helper.ui.overlay import ConfirmPopup, PopupOverlay
from notes_helper.ui.reader.notebook_title import (
    READING_TIP,
    RENAME_BLOCKED_TIP,
    RENAME_NOTEBOOK_TIP,
)
from notes_helper.ui.reader.page_preview import PagePreviewPopup
from notes_helper.ui.reader.page_rows import Card
from notes_helper.ui.reader.picture_row import ImageRow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.reader.row_look import RowKind
from notes_helper.ui.reader.sidebar import NOTE_MIME
from notes_helper.ui.reader.state import TEXT_SIZE_SETTING, ReaderState
from notes_helper.ui.theme import DARK
from pdf_builder import PageSpec, build_pdf
from window_size import resize_fully

WAIT_MS = 5_000


@dataclass
class Setup:
    repo: Repository
    folder: Path
    settings: QSettings
    reader: ReaderScreen


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


def _reader(qtbot: QtBot, repo: Repository, folder: Path, settings: QSettings) -> ReaderScreen:
    reader = ReaderScreen(repo, folder, settings=settings)
    qtbot.addWidget(reader)
    # The edit toolbar on one row, as before Split (5.8) let it wrap; 1500 since the Format
    # dropdown (6.4) made it wider.
    reader.resize(1500, 800)
    reader.show()
    qtbot.waitExposed(reader)
    resize_fully(reader, 1500, 800)
    return reader


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Setup:
    repo = Repository(connect(tmp_path / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    return Setup(repo, tmp_path, settings, _reader(qtbot, repo, tmp_path, settings))


def _lecture(repo: Repository, notebook_id: int, title: str = "Chapter 4 Memory") -> dict[str, int]:
    """A note shaped like the mockup. Returns node ids by content."""
    note = repo.create_note(notebook_id, title)
    ids: dict[str, int] = {"note": note.id}

    def add(kind: NodeType, text: str, parent: str | None = None, page: int | None = 1) -> None:
        node = repo.add_node(
            note.id,
            kind,
            text,
            parent_id=ids[parent] if parent else None,
            source_page=page,
            image_path=f"notes/{note.id}/images/a.png" if kind is NodeType.IMAGE else None,
        )
        ids[text] = node.id

    add(NodeType.CHAPTER, title)
    add(NodeType.LINE, "CS1234:", title)
    add(NodeType.HEADING, "1. Key Characteristics of Computer Memory", title, 2)
    heading = "1. Key Characteristics of Computer Memory"
    add(NodeType.BLOCK, "Location", heading, 3)
    add(NodeType.LINE, "Refers to whether memory is internal or external", "Location", 3)
    add(NodeType.LINE, "Internal memory is often main memory", "Location", 3)
    add(NodeType.LINE, "Registers are local memory", "Internal memory is often main memory", 4)
    add(NodeType.LINE, "Cache is another form of internal memory", "Location", 4)
    add(NodeType.BLOCK, "Capacity", heading, 5)
    add(NodeType.LINE, "Expressed in bytes or words", "Capacity", 5)
    add(NodeType.IMAGE, "Memory hierarchy", "Capacity", 5)
    add(NodeType.IMAGE, "A diagram on its own", heading, 6)
    return ids


def _open(setup: Setup, ids: dict[str, int] | None = None) -> None:
    notebook = setup.repo.list_notebooks()[0]
    assert setup.reader.show_notebook(notebook.id, ids["note"] if ids else None)


# Empty notebook


def test_empty_notebook_opens_on_the_drop_zone(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    assert setup.reader.show_notebook(book.id)
    reader = setup.reader
    assert reader.is_empty()
    assert reader.drop_zone.isVisible() and reader.empty_new_button.isVisible()
    assert not reader.note_view.isVisible()
    assert reader.sidebar.entry_texts() == []
    assert reader.sidebar.title_label.text() == "Notes"
    assert reader.title_label.full_text == "General Notes"
    for widget in (reader.search, reader.reading_pill, reader.edit_button):
        assert not widget.isEnabled()
    assert reader.add_button.isEnabled()
    assert reader.note is None


def test_missing_notebook_is_refused(setup: Setup) -> None:
    assert not setup.reader.show_notebook(999)


# Header and reading time


def test_header_shows_the_notebook_name_and_the_open_notes_reading_time(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup)
    reader = setup.reader
    assert reader.title_label.full_text == "General Notes"  # the subject, not the note
    stats = reading_stats(setup.repo.load_tree(ids["note"]))
    assert reader.stats == stats
    assert reader.reading_pill.text() == "<1 min read"
    assert reader.reading_pill.toolTip() == f"{READING_TIP}\n{stats.detail}"
    assert stats.sections == 4 and stats.figures == 2
    assert reader.search.isEnabled()
    # No Back (the side rail goes back) and no Delete (each note's menu has it).
    assert not hasattr(reader, "back_button") and not hasattr(reader, "delete_button")


def test_focusing_the_pill_shows_the_detail(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    _lecture(setup.repo, book.id)
    _open(setup)
    pill = setup.reader.reading_pill
    # Sent directly: a test window is not always the active one, so setFocus() may not land.
    QApplication.sendEvent(pill, QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason))
    qtbot.waitUntil(QToolTip.isVisible, timeout=WAIT_MS)
    assert QToolTip.text() == f"{READING_TIP}\n{pill.stats.detail}"
    assert pill.accessibleDescription() == pill.stats.detail


def test_reading_time_changes_after_save_not_on_collapse(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup)
    reader = setup.reader
    before = reader.stats
    reader.collapse_all()
    assert reader.stats == before and reader.reading_pill.text() == before.label
    # An edit is saved (task 4.1 calls reload_note() after Save).
    long_text = " ".join(["word"] * 400)
    setup.repo.add_node(ids["note"], NodeType.LINE, long_text, parent_id=ids["Location"])
    assert reader.stats == before  # nothing changes until the note is saved
    reader.reload_note()
    assert reader.stats.words == before.words + 400
    assert reader.reading_pill.text() == "~4 min read"
    assert reader.note_view.collapsed  # collapsed nodes stay collapsed after Save


# Sidebar


def test_sidebar_lists_note_titles_only(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("Computer Organization")
    first = _lecture(setup.repo, book.id, "Chapter 4 Memory")
    second = _lecture(setup.repo, book.id, "Chapter 10 Parallelism")
    # A second chapter inside a note is not listed: jumping to it is for the branch viewer.
    setup.repo.add_node(second["note"], NodeType.CHAPTER, "Chapter 11 Multicore")
    _open(setup)
    sidebar = setup.reader.sidebar
    assert sidebar.title_label.text() == "Notes"
    assert sidebar.entry_texts() == ["Chapter 4 Memory", "Chapter 10 Parallelism"]
    assert setup.reader.note_id == first["note"]
    assert sidebar.note_entries()[first["note"]].property("current")

    QTest.mouseClick(sidebar.note_entries()[second["note"]], Qt.MouseButton.LeftButton)
    assert setup.reader.note_id == second["note"]
    assert setup.reader.title_label.full_text == "Computer Organization"
    assert sidebar.note_entries()[second["note"]].property("current")
    assert not sidebar.note_entries()[first["note"]].property("current")
    # Scrolling through the note keeps the note highlighted.
    view = setup.reader.note_view
    view.verticalScrollBar().setValue(view.verticalScrollBar().maximum())
    assert sidebar.current_entry() is sidebar.note_entries()[second["note"]]


def test_sidebar_collapses_and_remembers(qtbot: QtBot, setup: Setup) -> None:
    sidebar = setup.reader.sidebar
    assert sidebar.is_open
    QTest.mouseClick(sidebar.toggle_button, Qt.MouseButton.LeftButton)
    assert not sidebar.is_open and not sidebar.title_label.isVisible()
    assert sidebar.toggle_button.toolTip() == "Show notes"
    again = _reader(qtbot, setup.repo, setup.folder, setup.settings)
    assert not again.sidebar.is_open


# Cards


def test_nodes_are_drawn_as_in_the_mockup(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup)
    view = setup.reader.note_view

    def kind(name: str) -> RowKind:
        row = view.row(ids[name])
        assert row is not None
        return row.kind

    assert kind("Chapter 4 Memory") is RowKind.CHAPTER
    assert kind("CS1234:") is RowKind.CHIP
    assert kind("1. Key Characteristics of Computer Memory") is RowKind.HEADING
    assert kind("Location") is RowKind.BLOCK_TITLE
    assert kind("Refers to whether memory is internal or external") is RowKind.LINE
    location = view.card(ids["Location"])
    assert isinstance(location, Card)
    inside = [view.row(ids[n]) for n in ("Location", "Registers are local memory")]
    assert all(row is not None and row.parentWidget() is location for row in inside)
    lines = [view.row(ids[n]) for n in ("Internal memory is often main memory",)]
    nested = view.row(ids["Registers are local memory"])
    assert nested is not None and lines[0] is not None
    assert nested.mapTo(location, QPoint(0, 0)).y() > lines[0].mapTo(location, QPoint(0, 0)).y()
    image_in_block = view.row(ids["Memory hierarchy"])
    assert isinstance(image_in_block, ImageRow)
    assert image_in_block.parentWidget() is view.card(ids["Capacity"])
    assert view.card(ids["A diagram on its own"]) is not None  # a picture card of its own


def test_text_size_comes_from_settings(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    setup.settings.setValue(TEXT_SIZE_SETTING, 20)
    _open(setup)
    row = setup.reader.note_view.row(ids["Cache is another form of internal memory"])
    assert row is not None and row._font.pixelSize() == 20
    title = setup.reader.note_view.row(ids["Chapter 4 Memory"])
    assert title is not None and title._font.pixelSize() == 40


def test_pictures_load_when_first_drawn(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    picture = QImage(300, 120, QImage.Format.Format_RGB32)
    picture.fill(QColor("#336699"))
    folder = note_dir(setup.folder, ids["note"]) / "images"
    folder.mkdir(parents=True)
    assert picture.save(str(folder / "a.png"))
    _open(setup)
    view = setup.reader.note_view
    row = view.row(ids["A diagram on its own"])
    assert isinstance(row, ImageRow) and row.image_found and not row.loaded
    assert row.picture_size(2000).height() == 120  # never larger than the picture
    view.ensureWidgetVisible(row)
    row.repaint()
    assert row.loaded


# Collapse


def test_collapsing_hides_the_subtree_behind_a_badge(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup)
    view = setup.reader.note_view
    location = view.row(ids["Location"])
    assert location is not None and location.badge() == ""
    QTest.mouseClick(
        location, Qt.MouseButton.LeftButton, pos=location.chevron_rect().center().toPoint()
    )
    assert location.collapsed and location.badge() == "[+4]"
    under = ["Refers to whether memory is internal or external", "Registers are local memory"]
    for name in under:
        assert view.is_hidden(ids[name])
        row = view.row(ids[name])
        assert row is not None and not row.isVisible()
    assert view.row(ids["Capacity"]) is not None and not view.is_hidden(ids["Capacity"])
    # The badge expands again.
    QTest.mouseClick(
        location, Qt.MouseButton.LeftButton, pos=location.badge_rect().center().toPoint()
    )
    assert not location.collapsed and not view.is_hidden(ids["Registers are local memory"])


def test_collapsing_a_heading_hides_its_cards(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup)
    view = setup.reader.note_view
    heading = ids["1. Key Characteristics of Computer Memory"]
    view.collapse(heading)
    card = view.card(ids["Location"])
    assert card is not None and not card.isVisible()
    row = view.row(heading)
    assert row is not None and row.badge() == "[+9]"


def test_keyboard_collapses_expands_and_moves(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup)
    view = setup.reader.note_view
    location = view.row(ids["Location"])
    assert location is not None
    view.focus_row(location)
    QTest.keyClick(location, Qt.Key.Key_Space)
    assert location.collapsed
    QTest.keyClick(location, Qt.Key.Key_Right)
    assert not location.collapsed
    QTest.keyClick(location, Qt.Key.Key_Left)
    assert location.collapsed
    QTest.keyClick(location, Qt.Key.Key_Down)
    capacity = view.row(ids["Capacity"])
    assert capacity is not None and capacity.hasFocus()  # hidden rows are skipped
    QTest.keyClick(capacity, Qt.Key.Key_Left)  # collapse
    QTest.keyClick(capacity, Qt.Key.Key_Left)  # then go to the parent
    heading = view.row(ids["1. Key Characteristics of Computer Memory"])
    assert heading is not None and heading.hasFocus()


def test_collapse_all_and_expand_all(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup)
    reader, view = setup.reader, setup.reader.note_view
    reader.collapse_all_action.trigger()  # in ⋮: clicked for real in test_reader_header
    assert [row.node_id for row in view.visible_rows()] == [ids["Chapter 4 Memory"]]
    reader.expand_all_action.trigger()
    assert view.collapsed == set() and len(view.visible_rows()) == len(view.rows())

    view.setFocus()
    shift_ctrl = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    QTest.keyClick(view, Qt.Key.Key_BracketLeft, shift_ctrl)
    assert len(view.visible_rows()) == 1
    QTest.keyClick(view, Qt.Key.Key_BracketRight, shift_ctrl)
    assert view.collapsed == set()
    # Windows sends Ctrl+Shift+[ as Ctrl+Shift+{ with the key's native code, which matches
    # two of the bound forms: Qt reports that as ambiguous. Test events carry no native
    # code, so the ambiguous signal is raised directly.
    collapse, expand = reader._shortcuts[:2]  # then Save, Undo and Redo
    collapse.activatedAmbiguously.emit()
    assert len(view.visible_rows()) == 1
    expand.activatedAmbiguously.emit()
    assert view.collapsed == set()
    # Shift+[ types "{" on most layouts.
    QTest.keyClick(view, Qt.Key.Key_BraceLeft, Qt.KeyboardModifier.ControlModifier)
    assert len(view.visible_rows()) == 1
    QTest.keyClick(view, Qt.Key.Key_BraceRight, Qt.KeyboardModifier.ControlModifier)
    assert view.collapsed == set()


def test_collapse_state_is_kept_in_settings_not_the_database(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup)
    before = [item.node for top in setup.repo.load_tree(ids["note"]) for item in top.walk()]
    setup.reader.note_view.collapse(ids["Location"])
    after = [item.node for top in setup.repo.load_tree(ids["note"]) for item in top.walk()]
    assert before == after
    assert ReaderState(setup.settings).collapsed(ids["note"]) == {ids["Location"]}
    again = _reader(qtbot, setup.repo, setup.folder, setup.settings)
    again.show_notebook(book.id)
    row = again.note_view.row(ids["Location"])
    assert row is not None and row.collapsed and row.badge() == "[+4]"


# Page tags


@pytest.fixture
def pdf_setup(setup: Setup) -> tuple[Setup, dict[str, int]]:
    """The lecture with a kept PDF whose pages have different sizes: page n is 300 + n
    points wide."""
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    folder = note_dir(setup.folder, ids["note"])
    folder.mkdir(parents=True)
    pages = [PageSpec(width=300 + n, height=400) for n in range(1, 7)]
    build_pdf(folder / "source.pdf", pages)
    setup.repo.update_note(ids["note"], source_file=f"notes/{ids['note']}/source.pdf")
    _open(setup)
    return setup, ids


def _preview(setup: Setup) -> PagePreviewPopup:
    overlays = setup.reader.findChildren(PopupOverlay) or setup.reader.window().findChildren(
        PopupOverlay
    )
    assert overlays
    popup = overlays[-1].popup
    assert isinstance(popup, PagePreviewPopup)
    return popup


def test_page_tag_shows_on_hover_or_focus_and_opens_the_page(
    qtbot: QtBot, pdf_setup: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = pdf_setup
    view = setup.reader.note_view
    row = view.row(ids["Registers are local memory"])
    assert row is not None and row.page_tag() == "p. 4"
    assert not row.tag_visible()
    view.focus_row(row)
    assert row.tag_visible()
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=row.tag_rect().center().toPoint())
    popup = _preview(setup)
    assert popup.page == 4
    image = popup.page_view.image
    assert image is not None
    assert round(image.width() / 2.0) == 304  # page 4 is 304 points wide
    popup.reject()


def test_enter_opens_the_page_of_the_focused_row(
    qtbot: QtBot, pdf_setup: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = pdf_setup
    row = setup.reader.note_view.row(ids["Capacity"])
    assert row is not None
    setup.reader.note_view.focus_row(row)
    QTest.keyClick(row, Qt.Key.Key_Return)
    popup = _preview(setup)
    assert popup.page == 5
    QTest.keyClick(popup, Qt.Key.Key_Escape)
    assert popup.finished


def test_a_block_spanning_two_pages_is_one_block(
    pdf_setup: tuple[Setup, dict[str, int]],
) -> None:
    setup, ids = pdf_setup
    view = setup.reader.note_view
    card = view.card(ids["Location"])
    names = [
        "Refers to whether memory is internal or external",  # page 3
        "Cache is another form of internal memory",  # page 4
    ]
    rows = [view.row(ids[name]) for name in names]
    assert all(row is not None and row.parentWidget() is card for row in rows)
    assert [row.page_tag() for row in rows if row is not None] == ["p. 3", "p. 4"]
    assert len([c for c in view.findChildren(Card)]) == 3  # Location, Capacity, the diagram


def test_a_missing_pdf_shows_a_message(
    qtbot: QtBot, pdf_setup: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = pdf_setup
    setup.reader.pdf.pdf_pages.close()  # the PDF pane's worker holds it open (task 5.8)
    (note_dir(setup.folder, ids["note"]) / "source.pdf").unlink()
    setup.reader.reload_note()
    popup = setup.reader.pdf.open_page(ids["Capacity"])
    assert popup is not None
    assert popup.page_view.image is None and popup.page_view.message
    popup.reject()


def test_a_note_without_a_pdf_has_no_page_tags(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)  # no source_file, like a blank note
    _open(setup)
    row = setup.reader.note_view.row(ids["Capacity"])
    assert row is not None and row.page is None and row.page_tag() == ""
    assert setup.reader.pdf.open_page(ids["Capacity"]) is None


# Scroll position


def _long_note(repo: Repository, notebook_id: int, title: str, sections: int) -> int:
    note = repo.create_note(notebook_id, title)
    top = repo.add_node(note.id, NodeType.CHAPTER, title, source_page=1)
    for n in range(sections):
        block = repo.add_node(
            note.id, NodeType.BLOCK, f"Block {n}", parent_id=top.id, source_page=n + 1
        )
        for k in range(5):
            text = f"Line {k} of block {n}: some words to read about memory and caches"
            repo.add_node(note.id, NodeType.LINE, text, parent_id=block.id, source_page=n + 1)
    return note.id


def test_opens_on_the_first_chapter_and_remembers_the_place(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("Computer Organization")
    first = _long_note(setup.repo, book.id, "Chapter 4", 40)
    second = _long_note(setup.repo, book.id, "Chapter 5", 40)
    reader = setup.reader
    reader.show_notebook(book.id)
    view = reader.note_view
    qtbot.waitUntil(lambda: view.verticalScrollBar().maximum() > 0, timeout=WAIT_MS)
    assert view.verticalScrollBar().value() == 0  # the first chapter is at the top
    target = view.rows()[60]
    view.scroll_to(target.node_id, 5)
    reader.open_note(second)
    assert reader.note_id == second
    reader.open_note(first)
    qtbot.waitUntil(lambda: view.scroll_position() == (target.node_id, 5), timeout=WAIT_MS)
    reader.shutdown()
    # Still there after a restart.
    again = _reader(qtbot, setup.repo, setup.folder, setup.settings)
    again.show_notebook(book.id)
    qtbot.waitUntil(
        lambda: again.note_view.scroll_position() == (target.node_id, 5), timeout=WAIT_MS
    )


def test_a_notebook_reopens_on_the_note_it_was_left_on(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("Computer Organization")
    _long_note(setup.repo, book.id, "Chapter 4", 40)
    second = _long_note(setup.repo, book.id, "Chapter 5", 40)
    reader = setup.reader
    reader.show_notebook(book.id)
    view = reader.note_view
    reader.open_note(second)
    qtbot.waitUntil(lambda: view.verticalScrollBar().maximum() > 0, timeout=WAIT_MS)
    target = view.rows()[60]
    view.scroll_to(target.node_id, 5)
    qtbot.waitUntil(lambda: view.scroll_position() == (target.node_id, 5), timeout=WAIT_MS)
    other = setup.repo.create_notebook("Other")
    _long_note(setup.repo, other.id, "Elsewhere", 5)
    reader.show_notebook(other.id)
    reader.show_notebook(book.id)
    assert reader.note_id == second
    qtbot.waitUntil(lambda: view.scroll_position() == (target.node_id, 5), timeout=WAIT_MS)
    reader.shutdown()
    # Still there after a restart.
    again = _reader(qtbot, setup.repo, setup.folder, setup.settings)
    again.show_notebook(book.id)
    assert again.note_id == second
    qtbot.waitUntil(
        lambda: again.note_view.scroll_position() == (target.node_id, 5), timeout=WAIT_MS
    )


def test_a_139_section_note_opens_and_scrolls_quickly(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    note = _long_note(setup.repo, book.id, "Chapter 4", 138)  # + the chapter: 139 sections
    reader = setup.reader
    start = time.perf_counter()
    reader.show_notebook(book.id, note)
    QApplication.processEvents()
    opened = time.perf_counter() - start
    assert reader.stats.sections == 139
    view = reader.note_view
    bar = view.verticalScrollBar()
    assert bar.maximum() > 20 * view.viewport().height()
    steps = 0
    start = time.perf_counter()
    for value in range(0, bar.maximum(), view.viewport().height() // 3):
        bar.setValue(value)
        view.viewport().repaint()
        steps += 1
    per_step = (time.perf_counter() - start) / steps
    # Generous bounds for slow CI machines; on a laptop these are ~0.2 s and ~5 ms.
    assert opened < 3.0
    assert per_step < 0.05, f"{per_step * 1000:.1f} ms a scroll step"


# Delete


def test_delete_asks_then_opens_the_next_note(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    first = _lecture(setup.repo, book.id, "Chapter 4")
    second = _lecture(setup.repo, book.id, "Chapter 5")
    folder = note_dir(setup.folder, first["note"])
    folder.mkdir(parents=True)
    (folder / "source.pdf").write_bytes(b"%PDF-1.4")
    reader = setup.reader
    reader.show_notebook(book.id)
    reader.note_view.collapse(first["Location"])

    popup = reader.note_list.delete_note()
    assert isinstance(popup, ConfirmPopup)
    assert "Chapter 4" in popup.message_label.text()
    popup.reject()  # Cancel deletes nothing
    assert [n.id for n in setup.repo.list_notes(book.id)] == [first["note"], second["note"]]
    qtbot.waitUntil(lambda: not reader.window().findChildren(PopupOverlay), timeout=WAIT_MS)

    popup = reader.note_list.delete_note()
    assert popup is not None
    popup.confirm_button.click()
    assert [n.id for n in setup.repo.list_notes(book.id)] == [second["note"]]
    assert folder.exists()  # in the bin (task 10.2), with its reading place
    assert ReaderState(setup.settings).collapsed(first["note"]) == {first["Location"]}
    assert reader.note_id == second["note"]
    assert reader.sidebar.entry_texts() == ["Chapter 5"]
    qtbot.waitUntil(lambda: not reader.window().findChildren(PopupOverlay), timeout=WAIT_MS)

    popup = reader.note_list.delete_note()
    assert popup is not None
    popup.confirm_button.click()
    assert setup.repo.list_notes(book.id) == []
    assert reader.is_empty() and reader.drop_zone.isVisible()
    assert reader.sidebar.note_entries() == {}  # no note menu left to delete from


# Settings


def test_reader_state_round_trips_through_the_settings_file(tmp_path: Path) -> None:
    path = str(tmp_path / "settings.ini")
    state = ReaderState(QSettings(path, QSettings.Format.IniFormat))
    state.set_collapsed(1, {3, 7, 12})
    state.set_scroll(1, 42, 17)
    state.set_sidebar_open(False)
    del state
    again = ReaderState(QSettings(path, QSettings.Format.IniFormat))
    assert again.collapsed(1) == {3, 7, 12}
    assert again.scroll(1) == (42, 17)
    assert not again.sidebar_open()
    again.set_collapsed(1, set())
    again.forget_note(1)
    assert again.collapsed(1) == set() and again.scroll(1) is None


def test_reader_state_without_settings_keeps_values_in_memory() -> None:
    state = ReaderState()
    assert state.text_size() == 16 and state.sidebar_open()
    state.set_collapsed(5, {1})
    assert state.collapsed(5) == {1}


# Note order


def _three_chapters(setup: Setup) -> tuple[int, list[int]]:
    """Chapters 10 and 11 uploaded first, then Chapter 4, which belongs before them."""
    book = setup.repo.create_notebook("Computer Organization")
    ids = [_lecture(setup.repo, book.id, f"Chapter {n}")["note"] for n in (10, 11, 4)]
    setup.reader.show_notebook(book.id)
    return book.id, ids


def _drag(setup: Setup, note_id: int, y: int, *, drop: bool = True) -> None:
    host = setup.reader.sidebar._list_host
    mime = QMimeData()
    mime.setData(NOTE_MIME, str(note_id).encode())
    point = QPointF(20, y)
    actions = Qt.DropAction.MoveAction
    buttons, mods = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    enter = QDragEnterEvent(point, actions, mime, buttons, mods)
    QApplication.sendEvent(host, enter)
    assert enter.isAccepted()
    move = QDragMoveEvent(point, actions, mime, buttons, mods)
    QApplication.sendEvent(host, move)
    assert host.indicator.isVisible()  # the line shows where the note would land
    if drop:
        QApplication.sendEvent(host, QDropEvent(point, actions, mime, buttons, mods))
        assert not host.indicator.isVisible()


def test_dragging_a_note_puts_it_where_the_line_shows(setup: Setup) -> None:
    book, (ch10, ch11, ch4) = _three_chapters(setup)
    sidebar = setup.reader.sidebar
    open_note = setup.reader.note_id
    top = sidebar.note_entries()[ch10].y()
    _drag(setup, ch4, top + 2)  # onto the top half of Chapter 10: before it
    assert sidebar.note_order() == [ch4, ch10, ch11]
    assert [n.id for n in setup.repo.list_notes(book)] == [ch4, ch10, ch11]
    assert sidebar.entry_texts() == ["Chapter 4", "Chapter 10", "Chapter 11"]
    assert setup.reader.note_id == open_note  # the page does not change
    # Dropped below the last note: to the end.
    last = sidebar.note_entries()[ch11]
    _drag(setup, ch4, last.geometry().bottom() + 30)
    assert sidebar.note_order() == [ch10, ch11, ch4]


def test_dropping_a_note_where_it_is_changes_nothing(setup: Setup) -> None:
    book, (ch10, ch11, ch4) = _three_chapters(setup)
    before = setup.repo.get_notebook(book)
    entry = setup.reader.sidebar.note_entries()[ch11]
    _drag(setup, ch11, entry.y() + 2)  # before itself
    _drag(setup, ch11, entry.geometry().bottom())  # just after itself
    assert setup.reader.sidebar.note_order() == [ch10, ch11, ch4]
    assert setup.repo.get_notebook(book) == before


def test_other_drags_are_refused(setup: Setup) -> None:
    _three_chapters(setup)
    host = setup.reader.sidebar._list_host
    mime = QMimeData()
    mime.setData(NOTE_MIME, b"9999")  # not a note of this notebook
    enter = QDragEnterEvent(
        QPointF(20, 20),
        Qt.DropAction.MoveAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(host, enter)
    assert not enter.isAccepted()


def test_alt_up_and_down_move_a_note(qtbot: QtBot, setup: Setup) -> None:
    book, (ch10, ch11, ch4) = _three_chapters(setup)
    sidebar = setup.reader.sidebar
    sidebar.note_entries()[ch4].setFocus()
    QTest.keyClick(sidebar.note_entries()[ch4], Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    entry = sidebar.note_entries()[ch4]
    assert sidebar.note_order() == [ch10, ch4, ch11]
    assert entry.hasFocus()  # the moved note keeps the focus, so it can move again
    QTest.keyClick(entry, Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    QTest.keyClick(sidebar.note_entries()[ch4], Qt.Key.Key_Up, Qt.KeyboardModifier.AltModifier)
    assert sidebar.note_order() == [ch4, ch10, ch11]  # already first: stays
    QTest.keyClick(sidebar.note_entries()[ch4], Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    assert [n.id for n in setup.repo.list_notes(book)] == [ch10, ch4, ch11]


def test_a_drag_starts_a_move_not_a_click(
    qtbot: QtBot, setup: Setup, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, (ch10, _ch11, ch4) = _three_chapters(setup)
    sidebar = setup.reader.sidebar
    started: list[int] = []
    monkeypatch.setattr(sidebar, "start_drag", lambda entry: started.append(entry.note_id))
    entry = sidebar.note_entries()[ch4]
    QTest.mousePress(entry, Qt.MouseButton.LeftButton, pos=QPoint(10, 10))
    QTest.mouseMove(entry, QPoint(10, 10 + QApplication.startDragDistance() + 4))
    QTest.mouseRelease(entry, Qt.MouseButton.LeftButton, pos=QPoint(10, 30))
    assert started == [ch4]
    assert setup.reader.note_id == ch10  # the drag did not open the note


def test_a_single_note_cannot_be_dragged(setup: Setup) -> None:
    book = setup.repo.create_notebook("Computer Organization")
    _lecture(setup.repo, book.id)
    setup.reader.show_notebook(book.id)
    assert not setup.reader.sidebar.can_reorder()


def test_long_titles_wrap_left_aligned_and_open_from_the_keyboard(setup: Setup) -> None:
    book = setup.repo.create_notebook("Computer Organization")
    short = _lecture(setup.repo, book.id, "Chapter 4")
    long_title = "Chapter 10 Parallel Processing and Multicore Computer Architectures"
    long = _lecture(setup.repo, book.id, long_title)
    setup.reader.show_notebook(book.id)
    sidebar = setup.reader.sidebar
    entries = sidebar.note_entries()
    entry, one_line = entries[long["note"]], entries[short["note"]]
    assert entry.text() == long_title  # the whole title, never cut
    assert entry.label.wordWrap() and entry.label.alignment() & Qt.AlignmentFlag.AlignLeft
    assert entry.width() <= sidebar.list_scroll.viewport().width()
    assert entry.height() > one_line.height() * 1.5  # it wraps onto more lines
    entry.setFocus()
    QTest.keyClick(entry, Qt.Key.Key_Return)
    assert setup.reader.note_id == long["note"]


# Search (task 3.3)

MEMORY_MATCHES = 8  # "memory" in the lecture, the picture's caption included


def _lit(setup: Setup) -> dict[int, list[tuple[int, int]]]:
    """The highlighted spans, by node id."""
    return {row.node_id: row.highlights for row in setup.reader.note_view.rows() if row.highlights}


def _search(setup: Setup, text: str) -> None:
    setup.reader.search.setFocus()
    setup.reader.search.selectAll()
    QTest.keyClicks(setup.reader.search, text)


def test_typing_highlights_every_match_and_counts_them(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup)
    reader, view = setup.reader, setup.reader.note_view
    assert not reader.match_count.isVisible()
    assert not reader.next_button.isEnabled() and not reader.previous_button.isEnabled()
    _search(setup, "MEMORY")
    lit = _lit(setup)
    assert sum(len(spans) for spans in lit.values()) == MEMORY_MATCHES
    assert lit[ids["Internal memory is often main memory"]] == [(9, 6), (30, 6)]
    assert lit[ids["Memory hierarchy"]] == [(0, 6)]  # a picture's caption
    assert ids["Capacity"] not in lit
    # The first match from the top of the page is the current one.
    assert view.current_match == 0
    chapter = view.row(ids["Chapter 4 Memory"])
    assert chapter is not None and chapter.current_highlight == 0
    assert reader.match_count.isVisible() and reader.match_count.text() == "1 of 8"
    assert reader.next_button.isEnabled() and reader.previous_button.isEnabled()


def test_enter_shift_enter_and_buttons_step_through_matches(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    _lecture(setup.repo, book.id)
    _open(setup)
    reader, view = setup.reader, setup.reader.note_view
    _search(setup, "memory")
    search = reader.search
    QTest.keyClick(search, Qt.Key.Key_Return)
    assert view.current_match == 1 and reader.match_count.text() == "2 of 8"
    QTest.keyClick(search, Qt.Key.Key_Enter)  # the keypad's Enter too
    assert view.current_match == 2
    QTest.keyClick(search, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClick(search, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert view.current_match == 0
    QTest.keyClick(search, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    assert view.current_match == MEMORY_MATCHES - 1  # wraps to the last
    assert reader.match_count.text() == "8 of 8"
    QTest.keyClick(search, Qt.Key.Key_Return)
    assert view.current_match == 0  # and back to the first
    QTest.mouseClick(reader.next_button, Qt.MouseButton.LeftButton)
    assert view.current_match == 1
    QTest.mouseClick(reader.previous_button, Qt.MouseButton.LeftButton)
    QTest.mouseClick(reader.previous_button, Qt.MouseButton.LeftButton)
    assert view.current_match == MEMORY_MATCHES - 1
    assert search.text() == "memory"  # Enter never types into the field


def test_going_to_a_match_opens_collapsed_nodes_and_scrolls_to_it(
    qtbot: QtBot, setup: Setup
) -> None:
    book = setup.repo.create_notebook("General Notes")
    note = _long_note(setup.repo, book.id, "Chapter 4", 40)
    reader = setup.reader
    reader.show_notebook(book.id, note)
    view = reader.note_view
    qtbot.waitUntil(lambda: view.verticalScrollBar().maximum() > 0, timeout=WAIT_MS)
    view.collapse_all()
    target = next(row for row in view.rows() if row.text.startswith("Line 3 of block 30:"))
    block = next(row for row in view.rows() if row.text == "Block 30")
    assert view.is_hidden(target.node_id)

    _search(setup, "line 3 of block 30:")
    assert reader.match_count.text() == "1 of 1"
    assert not view.is_hidden(target.node_id) and target.isVisible()
    # Only what hid the match opened, and that is remembered like any expand.
    assert block.node_id not in view.collapsed
    others = {row.node_id for row in view.rows() if row.text.startswith("Block ")}
    assert others - {block.node_id} <= view.collapsed
    assert block.node_id not in ReaderState(setup.settings).collapsed(note)
    # In view, clear of the edges.
    top = view.row_y(target) - view.verticalScrollBar().value()
    assert top > 0 and top + target.height() < view.viewport().height()

    # A match further down, out of sight, comes into view too.
    view.scroll_to_top()
    _search(setup, "line 4 of block 39:")
    row = next(r for r in view.rows() if r.text.startswith("Line 4 of block 39:"))
    top = view.row_y(row) - view.verticalScrollBar().value()
    assert top > 0 and top + row.height() < view.viewport().height()


def test_matches_start_from_the_page_in_view(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    note = _long_note(setup.repo, book.id, "Chapter 4", 40)
    reader = setup.reader
    reader.show_notebook(book.id, note)
    view = reader.note_view
    qtbot.waitUntil(lambda: view.verticalScrollBar().maximum() > 0, timeout=WAIT_MS)
    block = next(row for row in view.rows() if row.text == "Block 20")
    view.scroll_to(block.node_id)
    _search(setup, "Line 0 of")
    assert reader.match_count.text() == "21 of 40"
    current = view.matches[view.current_match or 0]
    assert current.node_id == block.item.children[0].node.id


def test_blank_search_clears_the_highlights(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    _lecture(setup.repo, book.id)
    _open(setup)
    reader = setup.reader
    for clear in ("", "   "):
        _search(setup, "memory")
        assert _lit(setup)
        reader.search.setText(clear)
        assert _lit(setup) == {}
        assert all(row.current_highlight is None for row in reader.note_view.rows())
        assert not reader.match_count.isVisible()
        assert not reader.next_button.isEnabled() and not reader.previous_button.isEnabled()
    # Escape clears the search as well.
    _search(setup, "memory")
    QTest.keyClick(reader.search, Qt.Key.Key_Escape)
    assert reader.search.text() == "" and _lit(setup) == {}


def test_no_matches_says_so(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    _lecture(setup.repo, book.id)
    _open(setup)
    reader = setup.reader
    _search(setup, "flip-flop")
    assert reader.match_count.text() == "No matches"
    assert not reader.next_button.isEnabled()
    QTest.keyClick(reader.search, Qt.Key.Key_Return)  # nothing to go to
    assert reader.note_view.current_match is None


def test_search_stays_when_another_note_opens(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    first = _lecture(setup.repo, book.id)
    second = _lecture(setup.repo, book.id, "Chapter 5 Cache")
    _open(setup, first)
    reader, view = setup.reader, setup.reader.note_view
    _search(setup, "cache")
    reader.open_note(second["note"])
    assert reader.search.text() == "cache"
    assert set(_lit(setup)) == {
        second["Chapter 5 Cache"],
        second["Cache is another form of internal memory"],
    }
    # Nothing chosen in the new note until Enter, which starts from the page in view.
    assert view.current_match is None and reader.match_count.text() == "2 matches"
    QTest.keyClick(reader.search, Qt.Key.Key_Return)
    assert view.current_match == 0 and reader.match_count.text() == "1 of 2"


def test_search_follows_changed_text_when_the_note_is_read_again(setup: Setup) -> None:
    """Edits reach the reader as a reload after Save (task 4.1) or, while editing, as a
    changed tree on the page and ``refresh_search``."""
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup)
    reader, view = setup.reader, setup.reader.note_view
    _search(setup, "cache")
    assert reader.match_count.text() == "1 of 1"
    cache_line = ids["Cache is another form of internal memory"]

    setup.repo.update_node(ids["Location"], content="Location of the cache")
    reader.reload_note()
    assert set(_lit(setup)) == {ids["Location"], cache_line}
    # The current match is still the one it was, not the new one above it.
    current = view.matches[view.current_match or 0]
    assert current.node_id == cache_line and reader.match_count.text() == "2 of 2"

    # Text changed on the page itself.
    row = view.row(ids["Capacity"])
    assert row is not None
    row.item.node = replace(row.item.node, content="Capacity of a cache")
    reader.finder.refresh_search()
    assert set(_lit(setup)) == {ids["Location"], cache_line, ids["Capacity"]}
    assert view.matches[view.current_match or 0].node_id == cache_line
    assert reader.match_count.text() == "2 of 3"  # Capacity comes after it


def test_current_match_is_painted_in_its_own_colour(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup)
    _search(setup, "registers")
    row = setup.reader.note_view.row(ids["Registers are local memory"])
    assert row is not None and row.current_highlight == 0

    def share(colour: str) -> float:
        image = row.grab().toImage()
        ratio = image.devicePixelRatio()
        rect = row.span_rect(0, len("Registers"))
        target, hits, total = QColor(colour), 0, 0
        for x in range(int(rect.left() * ratio) + 1, int(rect.right() * ratio) - 1):
            for y in range(int(rect.top() * ratio) + 1, int(rect.bottom() * ratio) - 1):
                total += 1
                hits += image.pixelColor(x, y) == target
        return hits / max(total, 1)

    assert share(DARK.match_current_bg) > 0.4
    setup.reader.search.setText("local")  # another match is current: this one is not lit
    assert share(DARK.match_current_bg) == 0.0


def test_a_caption_match_sits_under_the_picture(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup)
    row = setup.reader.note_view.row(ids["Memory hierarchy"])
    assert isinstance(row, ImageRow)
    rect = row.span_rect(0, len("Memory"))
    assert rect.top() >= row.picture_size(row.width()).height()
    assert rect.width() > 0


def test_stepping_on_closes_what_only_the_last_match_needed(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    note = _long_note(setup.repo, book.id, "Chapter 4", 5)
    reader = setup.reader
    reader.show_notebook(book.id, note)
    view = reader.note_view
    view.collapse_all()
    blocks = [row.node_id for row in view.rows() if row.text.startswith("Block ")]
    chapter = view.rows()[0].node_id

    _search(setup, "Line 2 of")
    assert view.collapsed == set(blocks[1:])  # the chapter and block 0 opened for the match
    QTest.keyClick(reader.search, Qt.Key.Key_Return)
    assert view.collapsed == {blocks[0], *blocks[2:]}  # block 0 closed again, block 1 open
    assert view.peek == {chapter, blocks[1]}

    # Collapsing or expanding anything keeps what is open: the peek ends.
    view.collapse(blocks[4])
    QTest.keyClick(reader.search, Qt.Key.Key_Return)
    assert blocks[1] not in view.collapsed and blocks[2] not in view.collapsed

    # So does ending the search: the last match stays in view.
    QTest.keyClick(reader.search, Qt.Key.Key_Return)
    assert view.peek == {blocks[3]}
    reader.search.clear()
    assert view.peek == set() and blocks[3] not in view.collapsed
    assert blocks[3] not in ReaderState(setup.settings).collapsed(note)


def test_the_row_holding_the_current_match_is_tinted(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup)
    reader, view = setup.reader, setup.reader.note_view

    def tinted() -> list[int]:
        return [row.node_id for row in view.rows() if row.holds_current_match]

    def bar_colour(node_id: int) -> QColor:
        row = view.row(node_id)
        assert row is not None
        image = row.grab().toImage()
        ratio = image.devicePixelRatio()
        area = row.match_tint_rect()
        return image.pixelColor(int((area.left() + 1.5) * ratio), int(area.center().y() * ratio))

    refers = ids["Refers to whether memory is internal or external"]
    internal = ids["Internal memory is often main memory"]
    assert tinted() == []
    _search(setup, "internal")
    assert tinted() == [refers]  # only the current match's row, not every match's
    assert bar_colour(refers) == QColor(DARK.accent)
    refers_row = view.row(refers)
    assert refers_row is not None
    assert "current search match" in refers_row.accessibleDescription()
    QTest.keyClick(reader.search, Qt.Key.Key_Return)
    assert tinted() == [internal]
    QTest.keyClick(reader.search, Qt.Key.Key_Return)
    assert tinted() == [ids["Cache is another form of internal memory"]]
    assert bar_colour(internal) != QColor(DARK.accent)

    reader.search.clear()
    assert tinted() == []
    _search(setup, "internal")
    QTest.keyClick(reader.search, Qt.Key.Key_Escape)
    assert tinted() == []


# Renaming the notebook in the header; each note's ⋮ menu (Rename, Delete note)


def test_double_click_renames_the_notebook_in_place(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    _lecture(setup.repo, book.id)
    _open(setup)
    reader = setup.reader
    title = reader.title_label
    assert RENAME_NOTEBOOK_TIP in title.toolTip()
    QTest.mouseDClick(title, Qt.MouseButton.LeftButton)
    field = reader.name_edit
    assert field.isVisible() and not title.isVisible()
    assert field.text() == "General Notes" and field.selectedText() == "General Notes"
    QTest.keyClicks(field, "Biology 101")
    with qtbot.waitSignal(reader.notebook_renamed) as renamed:
        QTest.keyClick(field, Qt.Key.Key_Return)
    assert renamed.args == [book.id]
    assert not field.isVisible() and title.isVisible()
    assert title.full_text == "Biology 101"
    assert reader.sidebar.title_label.text() == "Notes"
    stored = setup.repo.get_notebook(book.id)
    assert stored is not None and stored.name == "Biology 101"
    assert reader.note_id is not None and not reader.is_editing()  # the note is untouched


def test_escape_or_a_blank_name_keeps_the_notebook_name(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    setup.reader.show_notebook(book.id)  # an empty notebook can be renamed too
    reader = setup.reader
    title = reader.title_label
    title.setFocus()
    QTest.keyClick(title, Qt.Key.Key_F2)  # the keyboard way in (Enter works too)
    field = reader.name_edit
    assert field.isVisible()
    QTest.keyClicks(field, "Oops")
    QTest.keyClick(field, Qt.Key.Key_Escape)
    assert not field.isVisible() and title.full_text == "General Notes"
    QTest.keyClick(title, Qt.Key.Key_Return)
    assert field.isVisible()
    QTest.keyClicks(field, "   ")
    QTest.keyClick(field, Qt.Key.Key_Return)
    assert title.full_text == "General Notes"
    stored = setup.repo.get_notebook(book.id)
    assert stored is not None and stored.name == "General Notes"


def test_the_notebook_cannot_be_renamed_while_a_note_is_edited(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    _lecture(setup.repo, book.id)
    _open(setup)
    reader = setup.reader
    title = reader.title_label
    assert reader.enter_edit_mode()
    assert not title.renamable and RENAME_BLOCKED_TIP in title.toolTip()
    QTest.mouseDClick(title, Qt.MouseButton.LeftButton)
    assert not reader.name_edit.isVisible()
    assert not reader.note_list.start_notebook_rename()
    assert reader.save_edits()
    assert title.renamable and RENAME_NOTEBOOK_TIP in title.toolTip()


def test_each_note_has_a_menu_with_rename_and_delete(setup: Setup) -> None:
    book = setup.repo.create_notebook("Computer Organization")
    first = _lecture(setup.repo, book.id, "Chapter 4")
    second = _lecture(setup.repo, book.id, "Chapter 5")
    _open(setup)
    entries = setup.reader.sidebar.note_entries()
    # The open note shows its ⋮ button; the others show it under the mouse or the focus.
    assert entries[first["note"]].menu_button.isVisible()
    assert not entries[second["note"]].menu_button.isVisible()
    entries[second["note"]].setFocus()
    QApplication.sendEvent(
        entries[second["note"]], QFocusEvent(QEvent.Type.FocusIn, Qt.FocusReason.TabFocusReason)
    )
    assert entries[second["note"]].menu_button.isVisible()
    menu = entries[second["note"]].open_menu()
    assert menu is not None
    assert [b.text() for b in menu.buttons.values()] == [
        "Rename",
        "Export…",
        "Outline",
        "Delete note",
    ]
    assert entries[second["note"]].menu_button.property("open") is True
    menu.close()
    assert entries[second["note"]].menu is None


def test_right_click_opens_a_notes_menu_at_the_pointer(setup: Setup) -> None:
    book = setup.repo.create_notebook("Computer Organization")
    _lecture(setup.repo, book.id, "Chapter 4")
    second = _lecture(setup.repo, book.id, "Chapter 5")
    _open(setup)
    entry = setup.reader.sidebar.note_entries()[second["note"]]
    local = QPoint(30, entry.height() // 2)
    point = entry.mapToGlobal(local)
    QApplication.sendEvent(entry, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, local, point))
    menu = entry.menu
    assert menu is not None and menu.pos() == point
    assert list(menu.buttons) == ["rename", "export", "outline", "delete"]
    menu.close()
    # The Menu key opens it under the ⋮ button instead.
    QApplication.sendEvent(
        entry, QContextMenuEvent(QContextMenuEvent.Reason.Keyboard, local, point)
    )
    menu = entry.menu
    assert menu is not None
    assert menu.pos() == entry.menu_button.mapToGlobal(QPoint(0, entry.menu_button.height() + 6))
    menu.close()


def test_deleting_another_note_from_its_menu_keeps_the_edit(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("Computer Organization")
    first = _lecture(setup.repo, book.id, "Chapter 4")
    second = _lecture(setup.repo, book.id, "Chapter 5")
    _open(setup)
    reader = setup.reader
    assert reader.enter_edit_mode()
    assert reader.note_list.rename_note("Chapter 4 Memory")  # an edit in progress
    menu = reader.sidebar.note_entries()[second["note"]].open_menu()
    assert menu is not None
    menu.buttons["delete"].click()
    popup = reader.window().findChild(ConfirmPopup)
    assert isinstance(popup, ConfirmPopup) and "Chapter 5" in popup.message_label.text()
    popup.confirm_button.click()
    assert [n.id for n in setup.repo.list_notes(book.id)] == [first["note"]]
    assert reader.is_editing() and reader.note_id == first["note"]
    assert reader.editor is not None and reader.editor.title == "Chapter 4 Memory"
    assert reader.sidebar.entry_texts() == ["Chapter 4 Memory"]
    qtbot.waitUntil(lambda: not reader.window().findChildren(PopupOverlay), timeout=WAIT_MS)

    # Deleting the open note from its menu works as before: the notebook is left empty.
    menu = reader.sidebar.note_entries()[first["note"]].open_menu()
    assert menu is not None
    menu.buttons["delete"].click()
    popup = reader.window().findChild(ConfirmPopup)
    assert isinstance(popup, ConfirmPopup)
    popup.confirm_button.click()
    assert reader.is_empty() and not reader.is_editing()


def test_rename_from_the_menu_edits_that_note_with_its_title_ready(setup: Setup) -> None:
    book = setup.repo.create_notebook("Computer Organization")
    _lecture(setup.repo, book.id, "Chapter 4")
    second = _lecture(setup.repo, book.id, "Chapter 5")
    _open(setup)
    reader = setup.reader
    menu = reader.sidebar.note_entries()[second["note"]].open_menu()
    assert menu is not None
    menu.buttons["rename"].click()
    # It opens, in edit mode, so the rename is one undo step.
    assert reader.note_id == second["note"] and reader.is_editing()
    field = reader.sidebar.rename_field()
    assert field is not None and field.isVisible()
    assert field.text() == "Chapter 5" and field.textCursor().selectedText() == "Chapter 5"
    field.selectAll()
    QTest.keyClicks(field, "Chapter 5 Pipelines")
    QTest.keyClick(field, Qt.Key.Key_Return)
    assert reader.editor is not None and reader.editor.title == "Chapter 5 Pipelines"
    reader.editing.undo()
    assert reader.save_edits()
    assert reader.sidebar.entry_texts() == ["Chapter 4", "Chapter 5"]


def test_f2_renames_the_open_note_and_opens_a_collapsed_sidebar(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    _lecture(setup.repo, book.id)
    _open(setup)
    reader = setup.reader
    sidebar = reader.sidebar
    QTest.mouseClick(sidebar.toggle_button, Qt.MouseButton.LeftButton)
    assert not sidebar.is_open
    assert reader.enter_edit_mode()
    assert not sidebar.is_open  # entering edit mode does not move the page
    assert reader.save_edits()

    QTest.keyClick(reader, Qt.Key.Key_F2)
    assert reader.is_editing() and sidebar.is_open
    field = sidebar.rename_field()
    assert field is not None and field.isVisible()
    assert ReaderState(setup.settings).sidebar_open()  # opened on purpose, so it stays


def test_the_title_field_wraps_and_joins_pasted_lines(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    _lecture(setup.repo, book.id, "Chapter 4")
    _open(setup)
    reader = setup.reader
    assert reader.enter_edit_mode()
    field = reader.sidebar.rename_field()
    assert field is not None
    one_line = field.height()
    field.selectAll()
    QTest.keyClicks(field, "Chapter 10 Parallel Processing and Multicore Computer Architectures")
    assert field.height() > one_line * 1.5  # it grows instead of scrolling
    assert field.width() <= reader.sidebar.list_scroll.viewport().width()
    field.selectAll()
    paste = QMimeData()
    paste.setText("Memory\nSystems\n")
    field.insertFromMimeData(paste)
    assert field.text() == "Memory Systems"

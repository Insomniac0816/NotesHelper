"""The original PDF in the app (task 5.8): Notes only, Split and PDF only, the PDF pane,
its worker thread, the view settings it keeps, and Open in PDF viewer.

Continuous scroll: only the pages in view and one either side are drawn, the page box
follows the strip, jumps land on the page, and zooming keeps the place being read.

Checks: every page of the kept PDF can be reached in Split and in PDF only, reading and
editing, pages no node came from included; editing in Split works as in Notes only and
keys pressed in the pane never change the note; a page tag shows its page in the pane while
it shows, the pop-up otherwise; Go to selected; pages are drawn at zoom x pixel ratio on a
worker thread; the mode, divider, page and zoom survive a restart; Open in PDF viewer opens
a read-only copy; a blank note shows no PDF controls and a missing PDF disables them.
"""

from __future__ import annotations

import hashlib
import itertools
import math
import os
import stat
import threading
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.model import NodeType
from notes_helper.core.settings_defs import Motion
from notes_helper.db.files import empty_bin, note_dir
from notes_helper.importer import render
from notes_helper.importer.render import PageRenderer
from notes_helper.ui import motion, shortcuts
from notes_helper.ui.page_view import PageImages
from notes_helper.ui.reader.page_preview import PDF_MISSING_MESSAGE, PagePreviewPopup
from notes_helper.ui.reader.pdf_copy import (
    DEFAULT_NAME,
    make_copy,
    remove_old_copies,
    safe_file_name,
)
from notes_helper.ui.reader.pdf_pages import Load, PdfPages
from notes_helper.ui.reader.pdf_pane import PdfPane
from notes_helper.ui.reader.pdf_place import (
    MAX_ZOOM,
    MIN_ZOOM,
    NOTE_WIDER,
    PDF_WIDER,
    POINT_PX,
    Fit,
    PdfMode,
    PdfPlace,
    ScrollMode,
    fit_page_zoom,
    fit_width_zoom,
    next_mode,
    page_at,
    pages_between,
    strip_tops,
    with_buffer,
    zoom_in,
    zoom_out,
)
from notes_helper.ui.reader.pdf_side import PDF_UNREADABLE_MESSAGE, first_source_page
from notes_helper.ui.reader.reader_screen import PANE_GAP, ReaderScreen
from notes_helper.ui.reader.state import ReaderState
from notes_helper.ui.shortcuts import SHORTCUTS, Group
from notes_helper.ui.theme import DARK, LIGHT, ThemeTokens
from pdf_builder import PageSpec, build_pdf
from screen_fit import needs_window
from test_reader_screen import WAIT_MS, Setup, _lecture, _open, _reader
from test_reader_screen import _theme as _theme
from test_reader_screen import setup as setup

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
PAGES = 8  # the lecture's nodes come from pages 1 to 6; pages 7 and 8 have none


def _kept_pdf(setup: Setup, note_id: int, pages: int = PAGES) -> Path:
    folder = note_dir(setup.folder, note_id)
    folder.mkdir(parents=True, exist_ok=True)
    specs = [
        PageSpec(width=300 + n, height=400).text(f"Slide {n}", 40, 60) for n in range(1, pages + 1)
    ]
    path = build_pdf(folder / "source.pdf", specs)
    setup.repo.update_note(note_id, source_file=f"notes/{note_id}/source.pdf")
    return path


def _ready(qtbot: QtBot, reader: ReaderScreen) -> None:
    qtbot.waitUntil(lambda: reader.pdf.pdf_pages.load is Load.READY, timeout=WAIT_MS)


def _sharp(qtbot: QtBot, reader: ReaderScreen) -> None:
    qtbot.waitUntil(reader.pdf_pane.is_sharp, timeout=WAIT_MS)


@pytest.fixture
def pdf(setup: Setup, qtbot: QtBot) -> tuple[Setup, dict[str, int]]:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _kept_pdf(setup, ids["note"])
    _open(setup, ids)
    _ready(qtbot, setup.reader)
    return setup, ids


def _fit(pane: PdfPane) -> Fit:
    """The pane's fit, read afresh (a plain attribute read would be narrowed by mypy)."""
    return pane.fit


def _scroll_mode(pane: PdfPane) -> ScrollMode:
    """The pane's scroll mode, read afresh (as ``_fit``)."""
    return pane.scroll_mode


def _key(widget: object, key: Qt.Key, mods: Qt.KeyboardModifier = NONE) -> None:
    QTest.keyClick(widget, key, mods)  # type: ignore[call-overload]


# Pure parts


def test_place_round_trips_through_the_settings_text() -> None:
    for place in (PdfPlace(), PdfPlace(14, Fit.PAGE), PdfPlace(3, Fit.NONE, 150)):
        assert PdfPlace.decode(place.encode()) == place
    assert PdfPlace.decode(None) is None
    assert PdfPlace.decode("x:width") is None
    assert PdfPlace.decode("4:999") == PdfPlace(4, Fit.NONE, MAX_ZOOM)  # kept in range
    assert PdfPlace.decode("0:width") == PdfPlace(1, Fit.WIDTH)


def test_zoom_steps_stay_between_50_and_400_percent() -> None:
    assert zoom_in(100) == 110 and zoom_out(100) == 90
    assert zoom_in(103) == 110 and zoom_out(103) == 100  # from a fitted zoom
    assert zoom_in(MAX_ZOOM) == MAX_ZOOM and zoom_out(MIN_ZOOM) == MIN_ZOOM
    assert zoom_in(20) == MIN_ZOOM  # a tiny fitted page zooms in to the range


def test_fits() -> None:
    page = (600.0, 800.0)
    assert fit_width_zoom(page, 600 * POINT_PX) == pytest.approx(100)
    assert fit_page_zoom(page, 600 * POINT_PX, 400 * POINT_PX) == pytest.approx(50)
    assert fit_page_zoom(page, 300 * POINT_PX, 4000) == pytest.approx(50)


def test_modes_step_round() -> None:
    assert next_mode(PdfMode.NOTES) is PdfMode.SPLIT
    assert next_mode(PdfMode.SPLIT) is PdfMode.PDF
    assert next_mode(PdfMode.PDF) is PdfMode.NOTES


def test_first_source_page(setup: Setup) -> None:
    book = setup.repo.create_notebook("B")
    ids = _lecture(setup.repo, book.id)
    assert first_source_page(setup.repo.load_tree(ids["note"])) == 1
    blank = setup.repo.create_note(book.id, "Blank")
    setup.repo.add_node(blank.id, NodeType.BLOCK, "typed", source_page=None)
    assert first_source_page(setup.repo.load_tree(blank.id)) is None


def test_the_new_keys_are_in_the_shortcuts_table() -> None:
    pdf_keys = {s.name for s in SHORTCUTS if s.group is Group.PDF}
    assert pdf_keys == {
        "pdf_mode",
        "pdf_focus",
        "pdf_page_previous",
        "pdf_page_next",
        "pdf_first_page",
        "pdf_last_page",
        "pdf_zoom_in",
        "pdf_zoom_out",
        "pdf_fit_width",
        "pdf_crop",  # task 8.2
        "pdf_link",  # task 8.6
    }
    assert shortcuts.can_record("pdf_mode")  # a QShortcut on the reader
    assert shortcuts.shown_forms(shortcuts.shortcut("pdf_zoom_in")) == ["Ctrl+=", "Ctrl++"]


# Drawing pages


def test_page_sizes_follow_rotation_and_the_cache_keys_by_scale(tmp_path: Path) -> None:
    path = build_pdf(tmp_path / "a.pdf", [PageSpec(300, 400, rotation=90), PageSpec(301, 400)])
    renderer = PageRenderer(path)
    assert renderer.page_sizes() == [(400.0, 300.0), (301.0, 400.0)]
    renderer.close()
    pages = PageImages(path)
    small, large = pages.image(2, 1.0), pages.image(2, 2.0)
    assert small is not None and large is not None
    assert (small.width(), large.width()) == (301, 602)
    assert pages.image(2, 1.0) is small  # cached by page and scale
    pages.close()


def test_pages_are_drawn_on_a_worker_thread(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    threads: list[int] = []
    original = PageRenderer.render

    def spy(self: PageRenderer, number: int, scale: float) -> render.RenderedPage:
        threads.append(threading.get_ident())
        return original(self, number, scale)

    monkeypatch.setattr(PageRenderer, "render", spy)
    path = build_pdf(tmp_path / "a.pdf", [PageSpec(300, 400) for _ in range(3)])
    pages = PdfPages()
    try:
        with qtbot.waitSignal(pages.opened, timeout=WAIT_MS):
            pages.open(path)
        assert pages.page_count == 3 and pages.page_size(1) == (300.0, 400.0)
        with qtbot.waitSignal(pages.drawn, timeout=WAIT_MS):
            pages.request(2, 1.5)
        drawing = pages.drawing(2)
        assert drawing is not None and drawing[0] == 1.5 and drawing[1].width() == 450
        assert threads and threading.get_ident() not in threads
    finally:
        pages.shutdown()
    assert not pages.running


def test_paging_fast_draws_only_the_page_stopped_on(qtbot: QtBot, tmp_path: Path) -> None:
    path = build_pdf(tmp_path / "long.pdf", [PageSpec(300, 400) for _ in range(200)])
    pages = PdfPages()
    drawn: list[int] = []
    pages.drawn.connect(drawn.append)
    try:
        with qtbot.waitSignal(pages.opened, timeout=WAIT_MS):
            pages.open(path)
        for number in range(1, 201):  # one request per page, as fast as keys can go
            pages.request(number, 1.0)
        qtbot.waitUntil(lambda: pages.drawing(200) is not None, timeout=WAIT_MS)
        assert len(drawn) < 200  # the older requests were skipped
    finally:
        pages.shutdown()


def test_a_missing_or_unreadable_pdf_fails(qtbot: QtBot, tmp_path: Path) -> None:
    pages = PdfPages()
    try:
        with qtbot.waitSignal(pages.failed, timeout=WAIT_MS):
            pages.open(tmp_path / "gone.pdf")
        assert pages.load is Load.FAILED and not pages.running  # no thread for nothing
        broken = tmp_path / "broken.pdf"
        broken.write_bytes(b"not a pdf")
        with qtbot.waitSignal(pages.failed, timeout=WAIT_MS):
            pages.open(broken)
        assert pages.load is Load.FAILED
    finally:
        pages.shutdown()


# Modes


def test_three_mode_buttons_and_the_key_step_through_the_modes(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, _ids = pdf
    reader = setup.reader
    assert reader.view_modes.isVisible()
    assert reader.pdf.effective_pdf_mode() is PdfMode.NOTES and not reader.pdf_pane.isVisible()
    QTest.mouseClick(reader.mode_buttons[PdfMode.SPLIT], Qt.MouseButton.LeftButton)
    assert reader.pdf_pane.isVisible() and reader.note_panel.isVisible()
    assert reader.mode_buttons[PdfMode.SPLIT].isChecked()
    reader.note_view.setFocus()
    _key(reader.note_view, Qt.Key.Key_Backslash, CTRL)
    assert reader.pdf.pdf_mode is PdfMode.PDF
    assert reader.pdf_pane.isVisible() and not reader.note_panel.isVisible()
    assert reader.sidebar.isVisible()
    assert not reader.search.isEnabled() and not reader.edit_button.isEnabled()
    _key(reader.pdf_pane.area, Qt.Key.Key_Backslash, CTRL)
    assert reader.pdf.effective_pdf_mode() is PdfMode.NOTES and not reader.pdf_pane.isVisible()
    assert reader.search.isEnabled()


def test_every_page_can_be_reached_in_split_and_pdf_only_reading_and_editing(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, _ids = pdf
    reader = setup.reader
    pane = reader.pdf_pane
    for editing in (False, True):
        if editing:
            assert reader.enter_edit_mode()
        for mode in (PdfMode.SPLIT, PdfMode.PDF):
            assert reader.pdf.set_pdf_mode(mode)
            pane.focus_page()
            _key(pane.area, Qt.Key.Key_Home)
            seen = [pane.page]
            for _ in range(PAGES - 1):
                _key(pane.area, Qt.Key.Key_Right)
                seen.append(pane.page)
            assert seen == list(range(1, PAGES + 1))  # 7 and 8 have no nodes
            _sharp(qtbot, reader)
            _key(pane.area, Qt.Key.Key_PageUp)
            assert pane.page == PAGES - 1
            _key(pane.area, Qt.Key.Key_End)
            assert pane.page == PAGES
            pane.page_box.setText("3")
            _key(pane.page_box, Qt.Key.Key_Return)
            assert pane.page == 3 and pane.page_box.text() == "3"
            assert pane.count_label.text() == f"of {PAGES}"
    assert reader.is_editing()


def test_pdf_only_and_back_keeps_the_note_as_it_was(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = pdf
    reader = setup.reader
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    reader.note_view.collapse(ids["Location"])
    collapsed = set(reader.note_view.collapsed)
    row = reader.note_view.row(ids["Capacity"])
    assert row is not None
    reader.note_view.focus_row(row)
    selected = reader.tools.selected_ids()
    reader.pdf.set_pdf_mode(PdfMode.PDF)
    assert not reader.note_panel.isVisible()
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    assert reader.editor is editor and reader.edit_bar.isVisible()
    assert reader.tools.selected_ids() == selected
    assert set(reader.note_view.collapsed) == collapsed


def test_a_chapter_clicked_in_pdf_only_shows_its_first_source_page(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = pdf
    reader = setup.reader
    book = setup.repo.list_notebooks()[0]
    other = setup.repo.create_note(book.id, "Chapter 5")
    setup.repo.add_node(other.id, NodeType.CHAPTER, "Chapter 5", source_page=4)
    _kept_pdf(setup, other.id)
    _open(setup, ids)
    _ready(qtbot, reader)
    reader.pdf.set_pdf_mode(PdfMode.PDF)
    reader.sidebar.note_requested.emit(other.id)
    assert reader.note_id == other.id
    _ready(qtbot, reader)
    assert reader.pdf_pane.page == 4


# Editing in Split


def test_editing_in_split_works_and_keys_in_the_pane_never_change_the_note(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = pdf
    reader = setup.reader
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    node = ids["Expressed in bytes or words"]
    assert reader.note_view.edit(node)
    box = reader.note_view.editor
    assert box is not None
    QTest.keyClicks(box, " too")
    assert editor.tree[node].content.endswith(" too")
    _key(box, Qt.Key.Key_Z, CTRL)  # undo works as in Notes only
    assert editor.tree[node].content.endswith(" ")
    before = editor.tree
    can_undo = editor.can_undo
    reader.pdf_pane.focus_page()
    assert reader.pdf_pane.has_focus_inside()
    for key, mods in (
        (Qt.Key.Key_Z, CTRL),
        (Qt.Key.Key_Y, CTRL),
        (Qt.Key.Key_V, CTRL),
        (Qt.Key.Key_Up, CTRL | SHIFT),
        (Qt.Key.Key_2, CTRL | SHIFT),  # the type switch (task 8.3)
        (Qt.Key.Key_Delete, NONE),
        (Qt.Key.Key_Backspace, NONE),
        (Qt.Key.Key_A, NONE),
        (Qt.Key.Key_F2, NONE),
        (Qt.Key.Key_Return, NONE),
    ):
        _key(QApplication.focusWidget(), key, mods)
    assert editor.tree == before and editor.can_undo == can_undo
    assert reader.editor is editor
    _key(reader.pdf_pane.area, Qt.Key.Key_S, CTRL)  # Save still saves from the pane
    assert not reader.is_editing()
    stored = {
        n.node.id: n.node.content for r in setup.repo.load_tree(ids["note"]) for n in r.walk()
    }
    assert stored[node].endswith(" ")


def test_tab_moves_between_the_note_and_the_pane(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = pdf
    reader = setup.reader
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    row = reader.note_view.row(ids["Capacity"])
    assert row is not None
    reader.note_view.focus_row(row)
    _key(row, Qt.Key.Key_Tab)
    assert QApplication.focusWidget() is reader.pdf_pane.area
    _key(reader.pdf_pane.area, Qt.Key.Key_Backtab, SHIFT)
    focus = QApplication.focusWidget()
    assert focus is not None and reader.note_view.isAncestorOf(focus)


# Page tags and Go to selected


def test_a_page_tag_shows_its_page_in_the_pane_and_the_pop_up_otherwise(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = pdf
    reader = setup.reader
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    qtbot.wait(50)  # the note laid out again, narrower
    row = reader.note_view.row(ids["Registers are local memory"])
    assert row is not None and row.page == 4
    reader.note_view.focus_row(row)
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=row.tag_rect().center().toPoint())
    assert reader.pdf_pane.page == 4
    assert not reader.window().findChildren(PagePreviewPopup)
    reader.pdf.set_pdf_mode(PdfMode.NOTES)
    popup = reader.pdf.open_page(ids["Capacity"])
    assert isinstance(popup, PagePreviewPopup) and popup.page == 5
    popup.reject()


def test_leaving_the_reader_closes_the_pop_ups_pdf(
    pdf: tuple[Setup, dict[str, int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    """At once and with the lock, not whenever Python frees it (task 9.20)."""
    setup, ids = pdf
    reader = setup.reader
    opened: list[PageRenderer] = []
    closed: list[PageRenderer] = []
    start, end = PageRenderer.__init__, PageRenderer.close

    def init(self: PageRenderer, path: Path) -> None:
        start(self, path)
        opened.append(self)

    def close(self: PageRenderer) -> None:
        end(self)
        closed.append(self)

    monkeypatch.setattr(PageRenderer, "__init__", init)
    monkeypatch.setattr(PageRenderer, "close", close)
    reader.pdf.set_pdf_mode(PdfMode.NOTES)
    popup = reader.pdf.open_page(ids["Capacity"])
    assert popup is not None
    popup.reject()
    assert opened and opened[0] not in closed  # kept, for the next page looked at
    reader.hide()
    assert opened[0] in closed


def test_go_to_selected_shows_the_selected_rows_page(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = pdf
    reader = setup.reader
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    pane = reader.pdf_pane
    row = reader.note_view.row(ids["Capacity"])
    assert row is not None
    reader.note_view.focus_row(row)
    assert pane.go_button.isEnabled()
    QTest.mouseClick(pane.go_button, Qt.MouseButton.LeftButton)
    assert pane.page == 5
    # A row the student wrote has no page: the button is off.
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    reader.note_view.focus_row(reader.note_view.row(ids["Capacity"]))  # type: ignore[arg-type]
    new = editor.insert((ids["Capacity"],), NodeType.BLOCK)
    assert new is not None
    new_row = reader.note_view.row(new)
    assert new_row is not None
    reader.note_view.focus_row(new_row)
    assert reader.pdf.selected_source_page() is None
    assert not pane.go_button.isEnabled()


# Zoom and sharpness


def test_zoom_fits_and_keys(qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]) -> None:
    setup, _ids = pdf
    reader = setup.reader
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    pane = reader.pdf_pane
    assert _fit(pane) is Fit.WIDTH and pane.fit_width_button.isChecked()  # the default
    width_zoom = pane.zoom
    pane.focus_page()
    _key(pane.area, Qt.Key.Key_Equal, CTRL)
    assert _fit(pane) is Fit.NONE and pane.zoom == zoom_in(width_zoom)
    zoomed = pane.zoom
    _key(pane.area, Qt.Key.Key_Minus, CTRL)
    assert pane.zoom == zoom_out(zoomed)
    _key(pane.area, Qt.Key.Key_Plus, CTRL)  # Ctrl++ (the keypad's +, or Shift+=)
    assert pane.zoom == zoomed
    _key(pane.area, Qt.Key.Key_0, CTRL)
    assert _fit(pane) is Fit.WIDTH and pane.zoom == pytest.approx(width_zoom)
    QTest.mouseClick(pane.fit_page_button, Qt.MouseButton.LeftButton)
    assert _fit(pane) is Fit.PAGE and pane.zoom <= width_zoom
    for _ in range(20):
        QTest.mouseClick(pane.zoom_in_button, Qt.MouseButton.LeftButton)
    assert pane.zoom == MAX_ZOOM and not pane.zoom_in_button.isEnabled()
    for _ in range(20):
        pane.zoom_out()
    assert pane.zoom == MIN_ZOOM and not pane.zoom_out_button.isEnabled()
    wheel = QWheelEvent(
        QPointF(10, 10),
        QPointF(pane.area.mapToGlobal(QPoint(10, 10))),
        QPoint(0, 0),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        CTRL,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(pane.area.viewport(), wheel)  # where the wheel arrives
    assert pane.zoom == zoom_in(MIN_ZOOM)


def test_pages_are_drawn_at_zoom_times_the_pixel_ratio(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, _ids = pdf
    reader = setup.reader
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    pane = reader.pdf_pane
    for action in (pane.fit_width, pane.fit_page, pane.zoom_in):
        action()
        _sharp(qtbot, reader)
        ratio = pane.area.devicePixelRatioF()
        assert pane.scale() == pytest.approx(pane.zoom / 100 * POINT_PX * ratio)
        assert pane.canvas.drawing_scale(pane.page) == pytest.approx(pane.scale(), abs=0.001)
        drawing = reader.pdf.pdf_pages.drawing(pane.page)
        assert drawing is not None
        page_width = reader.pdf.pdf_pages.page_size(pane.page)[0]  # type: ignore[index]
        # Pixels, not scaled up; pdfium rounds the size up.
        assert drawing[1].width() == math.ceil(page_width * drawing[0])


# Remembered


def test_mode_divider_page_and_zoom_survive_a_restart(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = pdf
    reader = setup.reader
    needs_window(reader, 1500, 800)
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    reader.pdf_pane.preset_requested.emit(NOTE_WIDER)
    assert reader.pdf.split_share() == pytest.approx(NOTE_WIDER, abs=0.05)
    reader.pdf_pane.show_page(6)
    reader.pdf_pane.set_zoom(150)
    reader.shutdown()
    setup.settings.sync()

    settings = QSettings(setup.settings.fileName(), QSettings.Format.IniFormat)
    state = ReaderState(settings)
    assert state.pdf_mode() is PdfMode.SPLIT
    assert state.split_share() == pytest.approx(NOTE_WIDER, abs=0.05)
    assert state.pdf_place(ids["note"]) == PdfPlace(6, Fit.NONE, 150)
    again = _reader(qtbot, setup.repo, setup.folder, settings)
    _open(Setup(setup.repo, setup.folder, settings, again), ids)
    _ready(qtbot, again)
    assert again.pdf.effective_pdf_mode() is PdfMode.SPLIT
    assert again.pdf_pane.page == 6 and again.pdf_pane.zoom == 150
    assert again.pdf.split_share() == pytest.approx(NOTE_WIDER, abs=0.05)
    again.pdf_pane.preset_requested.emit(PDF_WIDER)
    assert again.pdf.split_share() == pytest.approx(PDF_WIDER, abs=0.05)


def test_dragging_the_divider_is_remembered_and_neither_side_closes(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, _ids = pdf
    reader = setup.reader
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    needs_window(reader, 1500, 800)
    splitter = reader.splitter
    assert not splitter.childrenCollapsible()
    total = sum(splitter.sizes())
    splitter.moveSplitter(5, 1)  # all the way left: the note keeps its minimum width
    assert splitter.sizes()[0] >= reader.note_panel.minimumSizeHint().width() - 1
    assert reader.state.split_share() == pytest.approx(splitter.sizes()[0] / total, abs=0.01)
    splitter.moveSplitter(total, 1)
    assert splitter.sizes()[1] >= reader.pdf_pane.minimumWidth()


# No PDF, or a missing one


def test_a_blank_note_shows_no_pdf_controls_and_the_mode_comes_back(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = pdf
    reader = setup.reader
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    note = reader.note_list.new_note()
    assert note is not None and reader.note_id == note.id
    assert not reader.view_modes.isVisible() and not reader.pdf_pane.isVisible()
    assert reader.pdf.effective_pdf_mode() is PdfMode.NOTES and reader.pdf.pdf_mode is PdfMode.SPLIT
    assert not reader.pdf.cycle_pdf_mode()
    row = next(iter(reader.note_view.rows()))
    assert row.page_tag() == ""
    reader.open_note(ids["note"])  # leaves the untouched blank note, which goes
    _ready(qtbot, reader)
    assert reader.pdf_pane.isVisible() and reader.view_modes.isVisible()


def test_a_missing_pdf_disables_the_controls_and_the_note_still_opens(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = pdf
    reader = setup.reader
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    reader.shutdown()  # let go of the file, so Windows lets it be deleted
    (note_dir(setup.folder, ids["note"]) / "source.pdf").unlink()
    reader.reload_note()
    assert reader.note_id == ids["note"] and reader.note_view.row(ids["Capacity"]) is not None
    assert reader.view_modes.isVisible()
    assert not any(b.isEnabled() for b in reader.mode_buttons.values())
    assert reader.pdf.pdf_problem() == PDF_MISSING_MESSAGE
    assert PDF_MISSING_MESSAGE in reader.mode_buttons[PdfMode.SPLIT].toolTip()
    assert not reader.pdf_pane.isVisible() and reader.pdf.effective_pdf_mode() is PdfMode.NOTES
    assert not reader.pdf.set_pdf_mode(PdfMode.PDF)


def test_an_unreadable_pdf_disables_the_controls(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    folder = note_dir(setup.folder, ids["note"])
    folder.mkdir(parents=True)
    (folder / "source.pdf").write_bytes(b"%PDF- not really")
    setup.repo.update_note(ids["note"], source_file=f"notes/{ids['note']}/source.pdf")
    setup.reader.state.set_pdf_mode(PdfMode.SPLIT)
    _open(setup, ids)
    qtbot.waitUntil(lambda: setup.reader.pdf.pdf_pages.load is Load.FAILED, timeout=WAIT_MS)
    assert setup.reader.pdf.pdf_problem() == PDF_UNREADABLE_MESSAGE
    assert not setup.reader.pdf_pane.isVisible()


# Open in PDF viewer


def test_open_in_pdf_viewer_opens_a_read_only_copy(
    qtbot: QtBot,
    pdf: tuple[Setup, dict[str, int]],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup, ids = pdf
    reader = setup.reader
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path / "temp"))
    (tmp_path / "temp").mkdir()
    opened: list[QUrl] = []
    reader.url_opener = opened.append
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    kept = note_dir(setup.folder, ids["note"]) / "source.pdf"
    digest = hashlib.sha256(kept.read_bytes()).hexdigest()
    reader.pdf_pane.open_viewer_action.trigger()
    assert len(opened) == 1
    copy = Path(opened[0].toLocalFile())
    assert copy.name == "Chapter 4 Memory.pdf" and copy.parent != kept.parent
    assert not os.access(copy, os.W_OK)
    with pytest.raises(PermissionError):
        copy.write_bytes(b"annotated")
    os.chmod(copy, stat.S_IREAD | stat.S_IWRITE)  # a viewer that saves anyway
    copy.write_bytes(b"annotated")
    assert hashlib.sha256(kept.read_bytes()).hexdigest() == digest


def test_copies_have_safe_names_and_old_ones_go(tmp_path: Path) -> None:
    assert safe_file_name('Week 3: "Memory" / Cache?') == "Week 3_ _Memory_ _ Cache_"
    assert safe_file_name("   ") == DEFAULT_NAME
    assert safe_file_name("CON") == "_CON"
    assert safe_file_name("notes. ") == "notes"
    assert len(safe_file_name("x" * 300)) == 100
    source = build_pdf(tmp_path / "s.pdf", [PageSpec()])
    folder = tmp_path / "copies"
    first = make_copy(source, "Lecture", folder)
    second = make_copy(source, "Lecture", folder)  # the old copy is replaced
    assert first == second == folder / "Lecture.pdf"
    assert remove_old_copies(folder) == 1
    assert not any(folder.iterdir())
    assert remove_old_copies(tmp_path / "none") == 0


def test_a_new_reader_state_forgets_a_deleted_notes_place() -> None:
    state = ReaderState()
    state.set_pdf_place(7, PdfPlace(3))
    assert state.has_pdf_place(7)
    state.forget_note(7)
    assert not state.has_pdf_place(7) and state.pdf_place(7) == PdfPlace()


def test_the_settings_text_keeps_the_mode(repo_free_settings: QSettings) -> None:
    state = ReaderState(repo_free_settings)
    state.set_pdf_mode(PdfMode.PDF)
    state.set_split_share(0.99)  # kept off the edge
    assert ReaderState(repo_free_settings).pdf_mode() is PdfMode.PDF
    assert ReaderState(repo_free_settings).split_share() == pytest.approx(0.85)


@pytest.fixture
def repo_free_settings(tmp_path: Path) -> QSettings:
    return QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)


def test_the_pdf_is_let_go_of_so_the_open_note_can_be_deleted(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = pdf
    reader = setup.reader
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    _sharp(qtbot, reader)  # the worker has the file open
    folder = note_dir(setup.folder, ids["note"])
    popup = reader.note_list.delete_note()
    assert popup is not None
    popup.confirm_button.click()
    empty_bin(setup.repo, setup.repo.list_bin(), setup.folder)
    assert not folder.exists()  # Windows deletes no file still open


def test_leaving_the_reader_lets_go_of_the_pdf_and_coming_back_opens_it(
    qtbot: QtBot, pdf: tuple[Setup, dict[str, int]]
) -> None:
    setup, _ids = pdf
    reader = setup.reader
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    reader.hide()
    assert reader.pdf.pdf_pages.load is Load.CLOSED
    reader.show()
    _ready(qtbot, reader)
    assert reader.pdf_pane.isVisible()


# Continuous scroll

STRIP_PAGES = 30


def _top(pane: PdfPane, page: int) -> int:
    slot = pane.canvas.slot(page)
    assert slot is not None
    return slot.top()


def _height(pane: PdfPane, page: int) -> int:
    slot = pane.canvas.slot(page)
    assert slot is not None
    return slot.height()


def _scroll_middle_to(pane: PdfPane, page: int, offset: float) -> None:
    """Scroll the strip as the student would, so the middle of the view is ``offset`` of
    the way down ``page``."""
    middle = _top(pane, page) + offset * _height(pane, page)
    pane.area.verticalScrollBar().setValue(round(middle - pane.area.viewport().height() / 2))


def _near(pane: PdfPane, page: int, offset: float, within: float = 0.01) -> None:
    """The middle of the view is ``offset`` of the way down ``page``."""
    shown, shown_offset = pane.page_offset()
    assert shown == page and shown_offset == pytest.approx(offset, abs=within)


def _landed(qtbot: QtBot, pane: PdfPane) -> None:
    qtbot.waitUntil(lambda: not pane.jumping, timeout=WAIT_MS)


@pytest.fixture
def strip(setup: Setup, qtbot: QtBot) -> tuple[Setup, dict[str, int]]:
    """The lecture with a 30-page PDF, in PDF only and Continuous."""
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _kept_pdf(setup, ids["note"], STRIP_PAGES)
    _open(setup, ids)
    _ready(qtbot, setup.reader)
    setup.reader.pdf.set_pdf_mode(PdfMode.PDF)
    QTest.mouseClick(setup.reader.pdf_pane.scroll_button, Qt.MouseButton.LeftButton)
    assert setup.reader.pdf_pane.scroll_mode is ScrollMode.CONTINUOUS
    qtbot.wait(50)
    return setup, ids


def test_the_strip_helpers() -> None:
    heights = [100, 200, 100]
    tops = strip_tops(heights, gap=10, margin=5)
    assert tops == [5, 115, 325]
    assert page_at(tops, heights, 0) == 1  # above the first page
    assert page_at(tops, heights, 110) == 1  # in the gap: the page above
    assert page_at(tops, heights, 115) == 2
    assert page_at(tops, heights, 9999) == 3
    assert pages_between(tops, heights, 0, 50) == [1]
    assert pages_between(tops, heights, 106, 120) == [2]  # from the gap below page 1
    assert pages_between(tops, heights, 50, 330) == [1, 2, 3]
    assert pages_between(tops, heights, 200, 320) == [2]  # down to the gap above page 3
    assert with_buffer([4, 5], 30) == [3, 4, 5, 6]
    assert with_buffer([1], 30) == [1, 2] and with_buffer([30], 30) == [29, 30]
    assert with_buffer([], 30) == [] and page_at([], [], 5) == 1


def test_the_scroll_mode_is_a_toggle_and_is_kept(
    qtbot: QtBot, strip: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = strip
    pane = setup.reader.pdf_pane
    assert pane.scroll_button.isChecked() and pane.scroll_button.isEnabled()
    pane.show_page(9)
    _landed(qtbot, pane)
    setup.reader.shutdown()
    setup.settings.sync()

    settings = QSettings(setup.settings.fileName(), QSettings.Format.IniFormat)
    assert ReaderState(settings).pdf_scroll_mode() is ScrollMode.CONTINUOUS
    again = _reader(qtbot, setup.repo, setup.folder, settings)
    _open(Setup(setup.repo, setup.folder, settings, again), ids)
    _ready(qtbot, again)
    pane = again.pdf_pane
    assert pane.scroll_mode is ScrollMode.CONTINUOUS and pane.scroll_button.isChecked()
    qtbot.waitUntil(lambda: pane.area.verticalScrollBar().value() == pane.page_top(9))
    qtbot.wait(100)  # the view settles at its size
    assert pane.area.verticalScrollBar().value() == pane.page_top(9)
    assert pane.page == 9
    # Back to one page at a time: the same page, alone.
    QTest.mouseClick(pane.scroll_button, Qt.MouseButton.LeftButton)
    assert _scroll_mode(pane) is ScrollMode.SINGLE and pane.page == 9
    assert [page for page, _ in pane.canvas.slots] == [9]
    assert ReaderState(settings).pdf_scroll_mode() is ScrollMode.SINGLE


def test_the_strip_lays_out_every_page_but_draws_only_those_in_view(
    qtbot: QtBot, strip: tuple[Setup, dict[str, int]], monkeypatch: pytest.MonkeyPatch
) -> None:
    setup, _ids = strip
    reader = setup.reader
    pane, pages = reader.pdf_pane, reader.pdf.pdf_pages
    asked: list[int] = []
    original = pages.request

    def spy(page: int, scale: float, then: object = ()) -> None:
        asked.extend([page, *then])  # type: ignore[misc]
        original(page, scale, then)  # type: ignore[arg-type]

    monkeypatch.setattr(pages, "request", spy)
    # Every page has its slot, in order, 12 px apart; the canvas is the strip's height.
    slots = pane.canvas.slots
    assert [page for page, _ in slots] == list(range(1, STRIP_PAGES + 1))
    for (_, above), (_, below) in itertools.pairwise(slots):
        assert below.top() - above.bottom() - 1 == 12
    assert pane.canvas.height() > 20 * pane.area.viewport().height()

    pane.fit_page()  # whole pages, so the view can hold two
    _sharp(qtbot, reader)
    _scroll_middle_to(pane, 14, 1.0)  # the end of page 14 and the start of 15 in view
    _sharp(qtbot, reader)
    assert pane.visible_pages() == [14, 15]
    assert pane.wanted_pages() == [13, 14, 15, 16]
    assert set(asked[-4:]) == {13, 14, 15, 16}
    # Nothing far from the view was asked for or drawn.
    assert all(page <= 3 or 13 <= page <= 16 for page in asked), asked
    assert pages.drawing(8) is None and pages.drawing(25) is None
    for page in (14, 15):
        drawn = pages.drawing_at(page, pane.scale())
        assert drawn is not None and pane.canvas.drawing_scale(page) == pytest.approx(
            pane.scale(), abs=0.001
        )


def test_scrolling_the_strip_moves_the_page_box(
    qtbot: QtBot, strip: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = strip
    pane = setup.reader.pdf_pane
    places: list[int] = []
    pane.place_changed.connect(lambda: places.append(pane.page))
    _scroll_middle_to(pane, 5, 0.5)
    assert pane.page == 5 and pane.page_box.text() == "5" and places == [5]
    assert pane.previous_button.isEnabled() and pane.next_button.isEnabled()
    _scroll_middle_to(pane, 5, 0.9)
    assert places == [5]  # still page 5
    _scroll_middle_to(pane, 6, 0.1)
    assert pane.page == 6 and pane.page_box.text() == "6"
    pane.area.verticalScrollBar().setValue(pane.area.verticalScrollBar().maximum())
    assert pane.page == STRIP_PAGES and not pane.next_button.isEnabled()
    pane.area.verticalScrollBar().setValue(0)
    assert pane.page == 1 and not pane.previous_button.isEnabled()
    _scroll_middle_to(pane, 17, 0.5)
    setup.reader.shutdown()
    assert ReaderState(setup.settings).pdf_place(ids["note"]).page == 17


@pytest.mark.parametrize("animated", [True, False])
def test_paging_in_the_strip_scrolls_to_the_page(
    qtbot: QtBot, strip: tuple[Setup, dict[str, int]], animated: bool
) -> None:
    setup, _ids = strip
    pane = setup.reader.pdf_pane
    bar = pane.area.verticalScrollBar()
    motion.set_override(Motion.FULL if animated else Motion.OFF)  # task 7.8
    try:
        assert pane.show_page(12)
        assert pane.page == 12 and pane.page_box.text() == "12"
        assert pane.jumping is animated  # smooth, unless animations are off
        _landed(qtbot, pane)
        assert bar.value() == pane.page_top(12)
        assert pane.page_top(12) > _top(pane, 11) + _height(pane, 11) + 3  # page 11 is out
        QTest.mouseClick(pane.next_button, Qt.MouseButton.LeftButton)
        _landed(qtbot, pane)
        assert pane.page == 13 and bar.value() == pane.page_top(13)
        pane.focus_page()
        _key(pane.area, Qt.Key.Key_PageUp)
        _landed(qtbot, pane)
        assert pane.page == 12 and bar.value() == pane.page_top(12)
        pane.page_box.setText("25")
        _key(pane.page_box, Qt.Key.Key_Return)
        _landed(qtbot, pane)
        assert pane.page == 25 and bar.value() == pane.page_top(25)
        _key(pane.area, Qt.Key.Key_End)
        _landed(qtbot, pane)
        # The last page's top; it is taller than the view, so the strip can go that far.
        assert pane.page == STRIP_PAGES and bar.value() == pane.page_top(STRIP_PAGES)
        _key(pane.area, Qt.Key.Key_Home)
        _landed(qtbot, pane)
        assert pane.page == 1 and bar.value() == 0
        _sharp(qtbot, setup.reader)
    finally:
        motion.set_override(Motion.OFF)


def test_page_tags_chapters_and_go_to_selected_scroll_the_strip(
    qtbot: QtBot, strip: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = strip
    reader = setup.reader
    pane = reader.pdf_pane
    bar = pane.area.verticalScrollBar()
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    qtbot.wait(50)
    row = reader.note_view.row(ids["Registers are local memory"])
    assert row is not None and row.page == 4
    reader.note_view.focus_row(row)
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, pos=row.tag_rect().center().toPoint())
    _landed(qtbot, pane)
    assert pane.page == 4 and bar.value() == pane.page_top(4)
    capacity = reader.note_view.row(ids["Capacity"])
    assert capacity is not None
    reader.note_view.focus_row(capacity)
    QTest.mouseClick(pane.go_button, Qt.MouseButton.LeftButton)
    _landed(qtbot, pane)
    assert pane.page == 5 and bar.value() == pane.page_top(5)
    # A chapter clicked in PDF only: its first source page, in the strip.
    book = setup.repo.list_notebooks()[0]
    other = setup.repo.create_note(book.id, "Chapter 5")
    setup.repo.add_node(other.id, NodeType.CHAPTER, "Chapter 5", source_page=7)
    _kept_pdf(setup, other.id, STRIP_PAGES)
    _open(setup, ids)  # the sidebar lists the new note
    _ready(qtbot, reader)
    reader.pdf.set_pdf_mode(PdfMode.PDF)
    reader.sidebar.note_requested.emit(other.id)
    assert reader.note_id == other.id
    _ready(qtbot, reader)
    qtbot.waitUntil(lambda: bar.value() == pane.page_top(7), timeout=WAIT_MS)
    assert pane.page == 7


def test_zooming_the_strip_keeps_the_place_being_read(
    qtbot: QtBot, strip: tuple[Setup, dict[str, int]]
) -> None:
    setup, _ids = strip
    pane = setup.reader.pdf_pane
    _scroll_middle_to(pane, 7, 0.3)
    _near(pane, 7, 0.3)
    for change in (pane.zoom_in, pane.zoom_out, pane.zoom_out, pane.fit_page, pane.fit_width):
        before = pane.zoom
        change()
        assert pane.zoom != pytest.approx(before) or change is pane.fit_width
        assert pane.page == 7, change
        _near(pane, 7, 0.3)
    _key(pane.area, Qt.Key.Key_Equal, CTRL)
    _near(pane, 7, 0.3)
    # Resizing the pane (the divider) keeps it too.
    setup.reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    qtbot.wait(50)
    _near(pane, 7, 0.3)
    _sharp(qtbot, setup.reader)


def test_a_page_late_in_the_strip_stays_when_the_strip_gets_shorter(
    qtbot: QtBot, strip: tuple[Setup, dict[str, int]]
) -> None:
    """Zooming out or narrowing the pane shortens the strip, and Qt pulls the scroll bar
    back into range: that is not the student scrolling, so the page box keeps its page."""
    setup, _ids = strip
    pane = setup.reader.pdf_pane
    page = STRIP_PAGES - 4
    places: list[int] = []
    pane.place_changed.connect(lambda: places.append(pane.page))
    _scroll_middle_to(pane, page, 0.3)
    assert places == [page]
    for change in (pane.zoom_out, pane.zoom_out, pane.fit_page):
        change()
        assert pane.page == page and pane.page_box.text() == str(page), change
        _near(pane, page, 0.3)
    pane.fit_width()
    setup.reader.pdf.set_pdf_mode(PdfMode.SPLIT)  # the pane is narrower: the strip shorter
    qtbot.wait(50)
    assert pane.page == page and pane.page_box.text() == str(page)
    _near(pane, page, 0.3)
    assert set(places) == {page}  # zoom and fit tell it too: never another page


@pytest.mark.parametrize("tokens", [DARK, LIGHT], ids=["dark", "light"])
def test_split_puts_the_same_gap_before_the_pdf_as_after_the_sidebar(
    qtbot: QtBot, qapp: QApplication, pdf: tuple[Setup, dict[str, int]], tokens: ThemeTokens
) -> None:
    setup, _ids = pdf
    reader = setup.reader
    apply_theme(qapp, tokens)
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)

    def left(widget: QWidget) -> int:
        return widget.mapTo(reader, QPoint(0, 0)).x()

    for width in (1100, 1300, 1500):  # 1078 is the narrowest the reader goes
        reader.resize(width, 800)
        qtbot.wait(50)
        assert reader.width() == width
        after_sidebar = left(reader.note_panel) - (left(reader.sidebar) + reader.sidebar.width())
        before_pdf = left(reader.pdf_pane) - (left(reader.note_panel) + reader.note_panel.width())
        assert after_sidebar == before_pdf == PANE_GAP, width

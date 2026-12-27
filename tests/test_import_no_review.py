"""Imports with "Review before saving" off, the default: saved as soon as they are read, with
what was left out said above the new note, or in the summary after several PDFs."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from import_helpers import LECTURE_REMOVED, LECTURE_TITLE, files_in, lecture_pdf, scanned_pdf
from notes_helper.db import Repository, connect
from notes_helper.importer.items import SCANNED_MESSAGE
from notes_helper.importer.pipeline import (
    ImportDraft,
    ImportOutcome,
    ImportProgress,
    read_file,
    save_draft,
)
from notes_helper.ui.help.guide_notebook import guide_id
from notes_helper.ui.help.tips import EDIT_TIP, left_out_notice, read_notice
from notes_helper.ui.library.import_screen import (
    CANCELLED_MESSAGE,
    CROP_BACK_TEXT,
    ImportScreen,
)
from notes_helper.ui.library.import_worker import UNEXPECTED_MESSAGE, PendingImport
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.side_rail import NOTEBOOKS

WAIT_MS = 120_000  # a scan takes up to 40 s to read on a slow test Mac
SCAN = Path(__file__).parent / "data" / "scan-en-zh.pdf"  # four pages, pictures only


@dataclass
class App:
    window: MainWindow
    repo: Repository
    folder: Path
    prefs: AppSettings
    reviews: list[PendingImport]  # every draft handed on for review
    gate: Gate

    @property
    def screen(self) -> ImportScreen:
        screen = self.window.import_screen
        assert screen is not None
        return screen

    @property
    def reader(self) -> ReaderScreen:
        reader = self.window.reader
        assert reader is not None
        return reader


class Gate:
    """Reads and saves PDFs for real, but holds the file named ``hold`` at ``stage`` until
    it is let go or cancelled, and fails to save the file named ``broken``."""

    def __init__(self) -> None:
        self.hold = ""
        self.stage = "read"
        self.broken = ""
        self.waiting = threading.Event()
        self.release = threading.Event()

    def _wait(self, name: str, stage: str, is_cancelled: Callable[[], bool] | None) -> None:
        if name != self.hold or stage != self.stage:
            return
        assert is_cancelled is not None
        self.waiting.set()
        deadline = time.monotonic() + WAIT_MS / 1000
        while not (self.release.is_set() or is_cancelled()) and time.monotonic() < deadline:
            time.sleep(0.01)

    def read(
        self,
        path: Path,
        library_dir: Path,
        *,
        progress: ImportProgress | None = None,
        is_cancelled: Callable[[], bool] | None = None,
        keep: Collection[str] = (),
    ) -> ImportDraft:
        self._wait(path.name, "read", is_cancelled)
        return read_file(path, library_dir, progress=progress, is_cancelled=is_cancelled, keep=keep)

    def save(
        self,
        draft: ImportDraft,
        repo: Repository,
        notebook: int | str,
        library_dir: Path,
        *,
        progress: ImportProgress | None = None,
        is_cancelled: Callable[[], bool] | None = None,
    ) -> ImportOutcome:
        self._wait(draft.path.name, "save", is_cancelled)
        if draft.path.name == self.broken:
            raise RuntimeError("disk full")
        return save_draft(
            draft, repo, notebook, library_dir, progress=progress, is_cancelled=is_cancelled
        )


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> Iterator[App]:
    db_path = tmp_path / "library.db"
    conn = connect(db_path)
    repo = Repository(conn)
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    prefs = AppSettings(settings)
    gate = Gate()
    screen = ImportScreen(repo, db_path, tmp_path / "library", read_fn=gate.read, prefs=prefs)
    window = MainWindow(
        screen,
        save_fn=gate.save,
        notebooks_screen=NotebooksScreen(repo, tmp_path / "library", settings=settings),
        prefs=prefs,
    )
    reviews: list[PendingImport] = []
    screen.drafted.connect(reviews.append)
    qtbot.addWidget(window)
    window.resize(1400, 860)
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    yield App(window, repo, tmp_path, prefs, reviews, gate)
    window.close()
    conn.close()


def click(widget: QWidget) -> None:
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def start(app: App, *paths: Path) -> int:
    """Choose ``paths`` for a notebook of their own, and click Import. Its id."""
    book = app.repo.create_notebook("Computer")
    app.window.show_import(book.id)
    assert app.screen.set_pdfs(paths)
    click(app.screen.import_button)
    return book.id


def import_one(qtbot: QtBot, app: App, pdf: Path) -> int:
    with qtbot.waitSignal(app.screen.imported, timeout=WAIT_MS):
        return start(app, pdf)


def lectures(app: App, count: int) -> list[Path]:
    return [lecture_pdf(app.folder / "in", f"Lecture {n}.pdf") for n in range(1, count + 1)]


def titles(app: App, notebook_id: int) -> list[str]:
    return [note.title for note in app.repo.list_notes(notebook_id)]


def assert_focus_on_note(app: App) -> None:
    focus = app.window.focusWidget()
    view = app.reader.note_view
    assert focus is not None and (focus is view or view.isAncestorOf(focus))


def top(app: App, widget: QWidget) -> int:
    return widget.mapTo(app.window, QPoint(0, 0)).y()


# One PDF


def test_one_pdf_opens_its_note_and_says_what_was_left_out(qtbot: QtBot, app: App) -> None:
    assert not app.prefs.get(store.REVIEW_IMPORTS)  # off by default
    book = import_one(qtbot, app, lecture_pdf(app.folder / "in"))

    reader, banner = app.reader, app.reader.left_out_banner
    assert app.reviews == [] and app.window.review_screen is None
    assert app.window.current_page() is reader
    assert titles(app, book) == [LECTURE_TITLE]
    assert reader.note_id == app.repo.list_notes(book)[0].id
    assert banner.isVisible()
    assert banner.label.text() == left_out_notice(LECTURE_REMOVED)
    assert banner.label.text().startswith("4 items were left out")
    assert top(app, banner) < top(app, reader.note_view)
    assert reader.note_view.verticalScrollBar().value() == 0
    assert_focus_on_note(app)
    assert not (app.folder / "library" / ".importing").exists()  # no draft left behind


def test_dismissing_the_message_keeps_the_focus_on_the_note(qtbot: QtBot, app: App) -> None:
    import_one(qtbot, app, lecture_pdf(app.folder / "in"))
    click(app.reader.left_out_banner.dismiss_button)
    assert not app.reader.left_out_banner.isVisible()
    assert_focus_on_note(app)


def test_the_editing_tip_goes_above_the_message(qtbot: QtBot, app: App) -> None:
    import_one(qtbot, app, lecture_pdf(app.folder / "in"))
    reader = app.reader
    click(reader.edit_button)
    assert reader.is_editing()
    tip, banner = reader.toolbar.tip_banner, reader.left_out_banner
    assert tip.isVisible() and tip.tip is EDIT_TIP and banner.isVisible()
    qtbot.waitUntil(lambda: top(app, tip) + tip.height() <= top(app, banner))
    assert top(app, reader.toolbar.undo_button) < top(app, tip)
    assert top(app, banner) + banner.height() <= top(app, reader.note_view)
    assert_focus_on_note(app)
    click(banner.dismiss_button)
    assert tip.isVisible() and not banner.isVisible() and reader.is_editing()
    assert_focus_on_note(app)


def test_no_message_when_nothing_was_left_out(qtbot: QtBot, app: App) -> None:
    app.prefs.set(store.REMOVE_PAGE_NUMBERS, False)  # all this PDF has to leave out
    import_one(qtbot, app, lecture_pdf(app.folder / "in"))
    assert app.window.current_page() is app.reader
    assert not app.reader.left_out_banner.isVisible()


def test_the_message_goes_with_its_note(qtbot: QtBot, app: App) -> None:
    book = import_one(qtbot, app, lecture_pdf(app.folder / "in"))
    reader = app.reader
    imported = reader.note_id
    assert imported is not None
    other = app.repo.create_note(book, "Other")
    app.window.open_notebook(book, imported)  # the same note again: still there
    assert reader.left_out_banner.isVisible()
    reader.open_note(other.id)
    assert not reader.left_out_banner.isVisible()
    reader.open_note(imported)
    assert not reader.left_out_banner.isVisible()


def test_a_failed_save_says_why_and_keeps_nothing(qtbot: QtBot, app: App) -> None:
    app.gate.broken = "lecture.pdf"
    book = start(app, lecture_pdf(app.folder / "in"))
    qtbot.waitUntil(lambda: not app.screen.is_importing(), timeout=WAIT_MS)
    assert app.window.current_page() is app.screen
    assert app.screen.status_label.text() == UNEXPECTED_MESSAGE.format(error="disk full")
    assert titles(app, book) == [] and files_in(app.folder / "library") == []
    assert app.screen.import_button.isEnabled()  # to try again


@pytest.mark.parametrize("stage", ["read", "save"])
def test_cancel_keeps_nothing_of_one_pdf(stage: str, qtbot: QtBot, app: App) -> None:
    app.gate.hold, app.gate.stage = "lecture.pdf", stage
    book = start(app, lecture_pdf(app.folder / "in"))
    qtbot.waitUntil(app.gate.waiting.is_set, timeout=WAIT_MS)
    click(app.screen.cancel_button)
    qtbot.waitUntil(lambda: not app.screen.is_importing(), timeout=WAIT_MS)
    assert app.window.current_page() is app.screen
    assert app.screen.status_label.text() == CANCELLED_MESSAGE
    assert titles(app, book) == [] and files_in(app.folder / "library") == []


# Several PDFs


def test_several_pdfs_end_on_the_summary(qtbot: QtBot, app: App) -> None:
    scan = scanned_pdf(app.folder / "in")
    with qtbot.waitSignal(app.screen.batch_finished, timeout=WAIT_MS):
        book = start(app, *lectures(app, 2), scan)
    assert app.reviews == []
    assert app.window.current_page() is app.screen
    text = app.screen.status_label.text()
    assert text.startswith("Imported 2 of 3 files into Computer. Left out 8 items")
    assert CROP_BACK_TEXT in text and f"{scan.name}: {SCANNED_MESSAGE}" in text
    assert titles(app, book) == [LECTURE_TITLE] * 2
    assert app.window.focusWidget() is app.screen.open_button
    click(app.screen.open_button)
    assert app.reader.note_id == app.repo.list_notes(book)[0].id
    assert not app.reader.left_out_banner.isVisible()  # the summary said it
    assert_focus_on_note(app)


def test_several_pdfs_share_one_new_notebook(qtbot: QtBot, app: App) -> None:
    app.window.open_getting_started()  # the one place that asks for a notebook
    app.reader.import_action.trigger()
    screen = app.screen
    assert screen.set_pdfs(lectures(app, 2))
    screen.notebook_combo.setCurrentIndex(screen.notebook_combo.count() - 1)
    screen.notebook_name.setText("New one")
    with qtbot.waitSignal(screen.batch_finished, timeout=WAIT_MS):
        click(screen.import_button)
    [book] = [b for b in app.repo.list_notebooks() if b.id != guide_id(app.repo, app.prefs)]
    assert book.name == "New one" and len(titles(app, book.id)) == 2


def test_cancelling_several_keeps_the_notes_already_saved(qtbot: QtBot, app: App) -> None:
    app.gate.hold = "Lecture 2.pdf"
    book = start(app, *lectures(app, 3))
    qtbot.waitUntil(app.gate.waiting.is_set, timeout=WAIT_MS)
    with qtbot.waitSignal(app.screen.batch_finished, timeout=WAIT_MS):
        click(app.screen.cancel_button)
    assert titles(app, book) == [LECTURE_TITLE]
    text = app.screen.status_label.text()
    assert text.startswith("Import cancelled. Imported 1 of 3 files into Computer.")
    assert app.screen.open_button.isVisible()
    assert not (app.folder / "library" / ".importing").exists()


def test_cancelling_several_before_any_is_saved(qtbot: QtBot, app: App) -> None:
    app.gate.hold = "Lecture 1.pdf"
    book = start(app, *lectures(app, 2))
    qtbot.waitUntil(app.gate.waiting.is_set, timeout=WAIT_MS)
    click(app.screen.cancel_button)
    qtbot.waitUntil(lambda: not app.screen.is_importing(), timeout=WAIT_MS)
    assert app.screen.status_label.text() == CANCELLED_MESSAGE
    assert titles(app, book) == [] and app.screen.import_button.isEnabled()


def test_a_note_open_meanwhile_is_left_alone_until_the_batch_ends(qtbot: QtBot, app: App) -> None:
    other = app.repo.create_notebook("Physics")
    note = app.repo.create_note(other.id, "Waves")
    app.gate.hold = "Lecture 2.pdf"
    start(app, *lectures(app, 2))
    app.window.open_notebook(other.id, note.id)
    qtbot.waitUntil(app.gate.waiting.is_set, timeout=WAIT_MS)  # the first one is saved
    assert app.window.current_page() is app.reader and app.reader.note_id == note.id
    with qtbot.waitSignal(app.screen.batch_finished, timeout=WAIT_MS):
        app.gate.release.set()
    assert app.window.current_page() is app.screen
    assert "Imported 2 of 2 files" in app.screen.status_label.text()
    assert app.window.focusWidget() is app.screen.open_button
    rail = app.window.side_rail
    assert rail is not None and rail.current() == NOTEBOOKS


# The setting


def test_the_switch_in_settings_brings_the_review_back(qtbot: QtBot, app: App) -> None:
    app.window.toggle_settings()
    settings = app.window.settings_screen
    assert settings is not None
    settings.show_category("import")
    switch = settings.controls[store.REVIEW_IMPORTS.key]
    settings.page_scroll.ensureWidgetVisible(switch)
    click(switch)
    ini = QSettings(str(app.folder / "settings.ini"), QSettings.Format.IniFormat)
    assert AppSettings(ini).get(store.REVIEW_IMPORTS)  # kept for the next start

    book = start(app, lecture_pdf(app.folder / "in"))
    qtbot.waitUntil(lambda: app.window.review_screen is not None, timeout=WAIT_MS)
    review = app.window.review_screen
    assert review is not None and titles(app, book) == []
    with qtbot.waitSignal(app.screen.imported, timeout=WAIT_MS):
        click(review.save_button)
    assert app.window.current_page() is app.reader
    assert not app.reader.left_out_banner.isVisible()  # the review showed it


# Scanned PDFs (task 8.4)


def test_a_scanned_pdf_says_it_was_read_from_pictures(qtbot: QtBot, app: App) -> None:
    import_one(qtbot, app, SCAN)
    banner = app.reader.left_out_banner
    assert app.window.current_page() is app.reader and banner.isVisible()
    text = banner.label.text()
    assert text.startswith("Read from pictures, so check it against the original PDF.")
    assert text.endswith(left_out_notice(8))
    assert_focus_on_note(app)


def test_a_scan_still_says_so_after_a_review(qtbot: QtBot, app: App) -> None:
    app.prefs.set(store.REVIEW_IMPORTS, True)
    start(app, SCAN)
    qtbot.waitUntil(lambda: app.window.review_screen is not None, timeout=WAIT_MS)
    review = app.window.review_screen
    assert review is not None
    with qtbot.waitSignal(app.screen.imported, timeout=WAIT_MS):
        click(review.save_button)
    assert app.reader.left_out_banner.isVisible()
    assert app.reader.left_out_banner.label.text() == read_notice(4, 4)


def test_the_summary_says_which_were_read_from_pictures(qtbot: QtBot, app: App) -> None:
    with qtbot.waitSignal(app.screen.batch_finished, timeout=WAIT_MS):
        start(app, *lectures(app, 1), SCAN)
    assert "1 note was read from pictures" in app.screen.status_label.text()

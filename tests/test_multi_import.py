"""Importing several PDFs at once (task 7.11): picked or dropped together, read one after
another into one notebook in natural order, each reviewed in turn, a failing file listed at
the end, and Cancel keeping nothing."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QWidget
from pytestqt.qtbot import QtBot

from import_helpers import files_in, is_empty, scanned_pdf
from notes_helper.core.model import Note
from notes_helper.core.source_file import why_not
from notes_helper.db import Repository, connect
from notes_helper.importer import pipeline
from notes_helper.importer.items import SCANNED_MESSAGE
from notes_helper.importer.pipeline import ImportDraft, ImportOutcome, ImportProgress, read_file
from notes_helper.ui.library.import_screen import (
    CANCELLED_MESSAGE,
    ImportScreen,
    batch_percent,
    batch_summary,
    files_text,
    natural_sorted,
)
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.library.review_screen import SKIP_TEXT, ReviewScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.drop_zone import PdfDropZone
from notes_helper.ui.settings.store import REVIEW_IMPORTS
from pdf_builder import PageSpec, build_pdf

WAIT_MS = 120_000  # a scan takes up to 40 s to read on a slow test Mac


@dataclass
class Library:
    db_path: Path
    folder: Path
    repo: Repository


@pytest.fixture
def library(tmp_path: Path) -> Iterator[Library]:
    db_path = tmp_path / "db" / "library.db"
    db_path.parent.mkdir()
    conn = connect(db_path)
    yield Library(db_path, tmp_path / "library", Repository(conn))
    conn.close()


def lecture(folder: Path, number: int) -> Path:
    """ "Lecture <number>.pdf": two slides, the first titled "Lecture <number>"."""
    pages = []
    for n in (1, 2):
        page = PageSpec()
        if n == 1:
            page.text(f"Lecture {number}", 50, 40, 28)
        page.text(f"Topic {n}", 50, 100, 20)
        page.text(f"A point about topic {n}", 70, 140)
        page.text(str(n), 540, 770, 10)
        pages.append(page)
    folder.mkdir(parents=True, exist_ok=True)
    return build_pdf(folder / f"Lecture {number}.pdf", pages)


def make_window(qtbot: QtBot, library: Library, read_fn: Callable[..., ImportDraft]) -> MainWindow:
    screen = ImportScreen(library.repo, library.db_path, library.folder, read_fn=read_fn)
    window = MainWindow(screen)
    assert screen.prefs is not None
    screen.prefs.set(REVIEW_IMPORTS, True)  # each file reviewed in turn
    qtbot.addWidget(window)
    window.show()
    return window


@pytest.fixture
def window(qtbot: QtBot, library: Library) -> Iterator[MainWindow]:
    win = make_window(qtbot, library, read_file)
    yield win
    win.close()


def _screen(window: MainWindow) -> ImportScreen:
    screen = window.import_screen
    assert screen is not None
    return screen


def click(widget: QWidget) -> None:
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def start(screen: ImportScreen, paths: list[Path], notebook: str = "Course") -> None:
    assert screen.set_pdfs(paths)
    screen.notebook_name.setText(notebook)
    click(screen.import_button)


def next_review(qtbot: QtBot, window: MainWindow, after: ReviewScreen | None) -> ReviewScreen:
    qtbot.waitUntil(
        lambda: window.review_screen is not None and window.review_screen is not after,
        timeout=WAIT_MS,
    )
    review = window.review_screen
    assert review is not None
    return review


def save(qtbot: QtBot, window: MainWindow, review: ReviewScreen) -> None:
    with qtbot.waitSignal(_screen(window).imported, timeout=WAIT_MS):
        click(review.save_button)


# Pure helpers


def test_natural_order_reads_numbers_as_numbers() -> None:
    names = ["Lecture 10.pdf", "lecture 2.pdf", "Lecture 1.pdf", "Intro.pdf", "Lecture 1b.pdf"]
    ordered = [p.name for p in natural_sorted(Path(n) for n in names)]
    assert ordered == [
        "Intro.pdf",
        "Lecture 1.pdf",
        "Lecture 1b.pdf",
        "lecture 2.pdf",
        "Lecture 10.pdf",
    ]


def test_batch_percent_moves_through_the_files() -> None:
    assert batch_percent(0, 4, "reading", 0, 10) == 0
    assert batch_percent(1, 4, "reading", 0, 10) == 25
    assert batch_percent(3, 4, "saving", 1, 1) == 100


def test_files_text_names_as_many_as_fit() -> None:
    names = [f"L{n}.pdf" for n in range(1, 7)]

    def upto(length: int) -> Callable[[str], bool]:
        return lambda text: len(text) <= length

    assert files_text(names[:1], "PDFs", upto(0)) == "L1.pdf"
    assert files_text(names[:2], "PDFs", upto(99)) == "2 PDFs: L1.pdf, L2.pdf"
    assert files_text(names, "PDFs", upto(99)).endswith("L5.pdf, L6.pdf")
    assert files_text(names, "files", upto(40)) == "6 files: L1.pdf, L2.pdf and 4 more"
    assert files_text(names, "PDFs", upto(10)) == "6 PDFs"


def test_batch_summary_lists_saved_skipped_and_failed() -> None:
    note = Note(1, 1, "Lecture 1", "notes/1/source.pdf", "", "")
    saved = [ImportOutcome(note, "Course", pages=2, nodes=5, removed=2)]
    text = batch_summary(3, saved, ["Lecture 2.pdf"], [("scan.pdf", SCANNED_MESSAGE)])
    assert text.splitlines() == [
        "Imported 1 of 3 files into Course. Left out 2 items such as page numbers, "
        "headers and watermarks.",
        "Not saved at review: Lecture 2.pdf.",
        "Could not import:",
        f"• scan.pdf: {SCANNED_MESSAGE}",
    ]
    assert batch_summary(2, [], [], []) == "None of the 2 files was imported."


# Choosing several files


def test_several_pdfs_are_chosen_in_natural_order_and_other_files_named(
    qtbot: QtBot, window: MainWindow, tmp_path: Path
) -> None:
    folder = tmp_path / "Week 3"
    pdfs = [lecture(folder, n) for n in (10, 2, 1)]
    word = folder / "notes.txt"
    screen = _screen(window)

    assert screen.set_pdfs([*pdfs, word])

    assert [p.name for p in screen.chosen_pdfs] == [
        "Lecture 1.pdf",
        "Lecture 2.pdf",
        "Lecture 10.pdf",
    ]
    assert screen.file_label.text() == "3 PDFs: Lecture 1.pdf, Lecture 2.pdf, Lecture 10.pdf"
    assert screen.notebook_name.text() == "Week 3"  # the folder they came from
    assert "notes.txt" in screen.status_label.text()
    assert screen.import_button.isEnabled()


def _mime(*paths: Path) -> QMimeData:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    return mime


def _events(mime: QMimeData) -> tuple[QDragEnterEvent, QDropEvent]:
    """A drag of ``mime`` and its drop. Keep ``mime`` referenced while they are used: the
    events do not own it."""
    point, action = QPointF(10, 10), Qt.DropAction.CopyAction
    buttons, mods = Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier
    enter = QDragEnterEvent(point, action, mime, buttons, mods)
    drop = QDropEvent(point, action, mime, buttons, mods)
    enter.ignore()
    drop.ignore()
    return enter, drop


def test_dropping_several_pdfs_on_the_window_chooses_them_all(
    window: MainWindow, tmp_path: Path
) -> None:
    pdfs = [lecture(tmp_path / "in", n) for n in (2, 1)]
    mime = _mime(*pdfs)
    enter, drop = _events(mime)
    window.dragEnterEvent(enter)
    assert enter.isAccepted()
    window.dropEvent(drop)
    assert [p.name for p in _screen(window).chosen_pdfs] == ["Lecture 1.pdf", "Lecture 2.pdf"]


def test_the_empty_notebook_drop_zone_takes_several_files(qtbot: QtBot, tmp_path: Path) -> None:
    zone = PdfDropZone()
    qtbot.addWidget(zone)
    pdfs = [tmp_path / "a.pdf", tmp_path / "b.pdf"]
    mime = _mime(*pdfs)
    enter, drop = _events(mime)
    zone.dragEnterEvent(enter)
    assert enter.isAccepted()
    with qtbot.waitSignal(zone.pdf_dropped) as dropped:
        zone.dropEvent(drop)
    assert dropped.args == [pdfs]

    text_mime = _mime(tmp_path / "a.txt", tmp_path / "b.txt")
    only_text, _ = _events(text_mime)
    zone.dragEnterEvent(only_text)
    assert not only_text.isAccepted()


# Importing a batch


def test_a_batch_is_reviewed_in_order_and_saved_into_one_new_notebook(
    qtbot: QtBot, window: MainWindow, library: Library, tmp_path: Path
) -> None:
    pdfs = [lecture(tmp_path / "in", n) for n in (10, 2, 1)]
    screen = _screen(window)
    start(screen, pdfs)

    review: ReviewScreen | None = None
    seen = []
    for position, number in enumerate((1, 2, 10), start=1):
        review = next_review(qtbot, window, review)
        assert review.batch_label.isVisible()
        assert review.batch_label.text() == f"File {position} of 3: Lecture {number}.pdf"
        assert review.back_button.text() == SKIP_TEXT
        assert review.save_button.hasFocus()
        seen.append(review.pending.draft.title)
        save(qtbot, window, review)

    assert window.review_screen is None and screen.isVisible()
    assert seen == ["Lecture 1", "Lecture 2", "Lecture 10"]
    (book,) = library.repo.list_notebooks()  # one new notebook, made by the first save
    assert book.name == "Course"
    assert [n.title for n in library.repo.list_notes(book.id)] == seen
    assert screen.status_label.text().startswith("Imported 3 of 3 files into Course.")
    assert screen.file_label.text() == "No file chosen"
    assert files_in(library.folder / pipeline.STAGING_DIR) == []


def test_a_bad_file_in_the_middle_is_reported_and_the_rest_imported(
    qtbot: QtBot, window: MainWindow, library: Library, tmp_path: Path
) -> None:
    folder = tmp_path / "in"
    first = lecture(folder, 1)
    scan = scanned_pdf(folder).rename(folder / "Lecture 2.pdf")
    damaged = folder / "Lecture 3.pdf"
    damaged.write_bytes(b"%PDF-1.4 this is not really a PDF")
    last = lecture(folder, 4)
    word = folder / "reading list.doc"
    word.write_text("not a pdf")
    book = library.repo.create_notebook("Physics")
    screen = _screen(window)
    screen.refresh_notebooks(select_id=book.id)
    assert screen.set_pdfs([last, damaged, scan, first, word])
    click(screen.import_button)

    first_review = next_review(qtbot, window, None)
    assert first_review.batch_label.text() == "File 1 of 2: Lecture 1.pdf"
    save(qtbot, window, first_review)
    second_review = next_review(qtbot, window, first_review)
    assert second_review.batch_label.text() == "File 2 of 2: Lecture 4.pdf"
    assert second_review.pending.notebook == book.id
    save(qtbot, window, second_review)

    assert [n.title for n in library.repo.list_notes(book.id)] == ["Lecture 1", "Lecture 4"]
    lines = screen.status_label.text().splitlines()
    assert lines[0].startswith("Imported 2 of 5 files into Physics.")
    assert lines[1] == "Could not import:"
    failed = {line.split(":")[0] for line in lines[2:]}
    assert failed == {"• Lecture 2.pdf", "• Lecture 3.pdf", "• reading list.doc"}
    assert f"• Lecture 2.pdf: {SCANNED_MESSAGE}" in lines
    assert f"• reading list.doc: {why_not(word)}" in lines
    assert screen.status_label.property("role") == ""


def test_a_skipped_file_is_not_saved_and_named_at_the_end(
    qtbot: QtBot, window: MainWindow, library: Library, tmp_path: Path
) -> None:
    pdfs = [lecture(tmp_path / "in", n) for n in (1, 2)]
    screen = _screen(window)
    start(screen, pdfs)

    first = next_review(qtbot, window, None)
    click(first.back_button)  # Skip
    second = next_review(qtbot, window, first)
    assert second.batch_label.text() == "File 2 of 2: Lecture 2.pdf"
    assert second.pending.notebook == "Course"  # not made yet: nothing saved so far
    save(qtbot, window, second)

    (book,) = library.repo.list_notebooks()
    assert [n.title for n in library.repo.list_notes(book.id)] == ["Lecture 2"]
    assert screen.status_label.text().splitlines()[1] == "Not saved at review: Lecture 1.pdf."
    assert files_in(library.folder / pipeline.STAGING_DIR) == []


def test_skipping_every_file_saves_nothing(
    qtbot: QtBot, window: MainWindow, library: Library, tmp_path: Path
) -> None:
    pdfs = [lecture(tmp_path / "in", n) for n in (1, 2)]
    screen = _screen(window)
    start(screen, pdfs)
    review = None
    for _ in pdfs:
        review = next_review(qtbot, window, review)
        click(review.back_button)
    assert window.review_screen is None
    assert screen.status_label.text().startswith("None of the 2 files was imported.")
    assert screen.status_label.property("role") == "error"
    assert screen.file_label.text().startswith("2 PDFs")  # still chosen, to try again
    assert is_empty(library.repo)
    assert files_in(library.folder) == []


class SecondFileGate:
    """Reads the first file at once; on the second, reports a page and waits until
    cancelled."""

    def __init__(self) -> None:
        self.calls = 0
        self.waiting = threading.Event()

    def __call__(
        self,
        pdf_path: Path,
        library_dir: Path,
        *,
        progress: ImportProgress | None = None,
        is_cancelled: Callable[[], bool] | None = None,
        keep: Collection[str] = (),
    ) -> ImportDraft:
        self.calls += 1
        assert progress is not None and is_cancelled is not None
        if self.calls == 2:
            progress("reading", 1, 2)
            self.waiting.set()
            deadline = time.monotonic() + WAIT_MS / 1000
            while not is_cancelled() and time.monotonic() < deadline:
                time.sleep(0.01)
        return read_file(pdf_path, library_dir, progress=progress, is_cancelled=is_cancelled)


def test_progress_shows_the_file_and_cancel_keeps_nothing(
    qtbot: QtBot, library: Library, tmp_path: Path
) -> None:
    gate = SecondFileGate()
    window = make_window(qtbot, library, gate)
    screen = _screen(window)
    pdfs = [lecture(tmp_path / "in", n) for n in (1, 2, 3)]
    try:
        start(screen, pdfs)
        qtbot.waitUntil(gate.waiting.is_set, timeout=WAIT_MS)
        qtbot.waitUntil(lambda: screen.stage_label.text() == "Reading page 1 of 2", timeout=WAIT_MS)
        assert screen.batch_label.isVisible() and screen.batch_bar.isVisible()
        assert screen.batch_label.text() == "File 2 of 3: Lecture 2.pdf"
        assert 33 <= screen.batch_bar.value() < 67
        assert screen.is_importing()

        click(screen.cancel_button)
        qtbot.waitUntil(lambda: not screen.is_importing(), timeout=WAIT_MS)

        assert gate.calls == 2  # the third file was never read
        assert window.review_screen is None  # the first file's draft is not reviewed
        assert screen.status_label.text() == CANCELLED_MESSAGE
        assert is_empty(library.repo)
        assert files_in(library.folder) == []
        assert not screen.batch_bar.isVisible()
        assert screen.import_button.isEnabled()  # the same files can be imported again
    finally:
        window.close()


def test_closing_the_window_mid_batch_keeps_nothing(
    qtbot: QtBot, window: MainWindow, library: Library, tmp_path: Path
) -> None:
    pdfs = [lecture(tmp_path / "in", n) for n in (1, 2, 3)]
    start(_screen(window), pdfs)
    next_review(qtbot, window, None)  # two more drafts wait behind this one

    window.close()

    assert is_empty(library.repo)
    assert files_in(library.folder) == []


def test_import_pdf_from_the_reader_starts_a_batch(
    qtbot: QtBot, library: Library, tmp_path: Path
) -> None:
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MainWindow(
        ImportScreen(library.repo, library.db_path, library.folder),
        notebooks_screen=NotebooksScreen(library.repo, library.folder, settings=settings),
    )
    window.prefs.set(REVIEW_IMPORTS, True)
    qtbot.addWidget(window)
    window.show()
    book = library.repo.create_notebook("Physics")
    pdfs = [lecture(tmp_path / "in", n) for n in (2, 1)]
    window.open_notebook(book.id)
    window.import_pdf(book.id, pdfs)
    review = next_review(qtbot, window, None)
    assert review.batch_label.text() == "File 1 of 2: Lecture 1.pdf"
    assert review.pending.notebook == book.id
    window.close()
    assert library.repo.list_notes(book.id) == []

"""The import form and its worker thread (ui/library/import_screen.py, import_worker.py).

Reading a PDF ends in a draft handed on for review; saving it is tested with the review
screen (test_review_screen.py)."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Collection, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QTimer, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from pytestqt.qtbot import QtBot

from import_helpers import (
    LECTURE_NODES,
    LECTURE_TITLE,
    files_in,
    is_empty,
    lecture_pdf,
    scanned_pdf,
)
from notes_helper.core.model import Note
from notes_helper.core.source_file import CANNOT_IMPORT_MESSAGE
from notes_helper.db import Repository, connect
from notes_helper.importer.items import SCANNED_MESSAGE
from notes_helper.importer.pipeline import (
    ImportCancelledError,
    ImportDraft,
    ImportOutcome,
    ImportProgress,
    read_file,
)
from notes_helper.ui.library.import_screen import (
    CANCELLED_MESSAGE,
    NOT_SAVED_MESSAGE,
    ImportScreen,
    files_from_mime,
    outcome_text,
    progress_percent,
    progress_text,
)
from notes_helper.ui.library.import_worker import (
    UNEXPECTED_MESSAGE,
    PendingImport,
    ReadFunction,
    WorkerRunner,
    read_task,
)
from notes_helper.ui.library.notebook_field import NEW_NOTEBOOK_LABEL
from notes_helper.ui.main_window import MainWindow

WAIT_MS = 120_000  # a scan takes up to 40 s to read on a slow test Mac


@dataclass
class Library:
    db_path: Path
    folder: Path  # kept PDFs and images; the database lives elsewhere in these tests
    repo: Repository


@pytest.fixture
def library(tmp_path: Path) -> Iterator[Library]:
    db_path = tmp_path / "db" / "library.db"
    db_path.parent.mkdir()
    conn = connect(db_path)
    yield Library(db_path, tmp_path / "library", Repository(conn))
    conn.close()


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    return lecture_pdf(tmp_path / "in")


@pytest.fixture
def make_screen(qtbot: QtBot, library: Library) -> Iterator[Callable[..., ImportScreen]]:
    screens: list[ImportScreen] = []

    def make(read_fn: ReadFunction = read_file) -> ImportScreen:
        screen = ImportScreen(library.repo, library.db_path, library.folder, read_fn=read_fn)
        qtbot.addWidget(screen)
        screens.append(screen)
        return screen

    yield make
    for screen in screens:  # never leave an import thread running after a test
        screen.shutdown()


def _wait_idle(qtbot: QtBot, screen: ImportScreen) -> None:
    qtbot.waitUntil(lambda: not screen.is_importing(), timeout=WAIT_MS)


class Gate:
    """A read function that reports one page, then waits until it is let go (or
    cancelled), then reads the PDF for real. Records the thread it ran on."""

    def __init__(self) -> None:
        self.release = threading.Event()
        self.thread_id: int | None = None

    def __call__(
        self,
        path: Path,
        library_dir: Path,
        *,
        progress: ImportProgress | None = None,
        is_cancelled: Callable[[], bool] | None = None,
        keep: Collection[str] = (),
    ) -> ImportDraft:
        self.thread_id = threading.get_ident()
        assert progress is not None and is_cancelled is not None
        progress("reading", 1, 4)
        deadline = time.monotonic() + WAIT_MS / 1000
        while not (self.release.is_set() or is_cancelled()) and time.monotonic() < deadline:
            time.sleep(0.01)
        return read_file(path, library_dir, progress=progress, is_cancelled=is_cancelled)


# Pure helpers


def test_progress_percent_moves_forward_through_the_stages() -> None:
    steps = [
        progress_percent("reading", 0, 10),
        progress_percent("reading", 5, 10),
        progress_percent("reading", 10, 10),
        progress_percent("cleaning", 0, 1),
        progress_percent("building", 0, 1),
        progress_percent("saving", 0, 50),
        progress_percent("saving", 50, 50),
    ]
    assert steps == sorted(steps)
    assert steps[0] == 0 and steps[-1] == 100


def test_reading_pictures_has_its_own_progress() -> None:
    steps = [progress_percent("recognising", done, 4) for done in range(5)]
    assert steps == sorted(steps) and steps[0] == 0
    assert steps[-1] <= progress_percent("cleaning", 0, 1)
    assert progress_text("recognising", 0, 4) == "Reading the text in pictures: page 1 of 4"
    assert progress_text("recognising", 4, 4) == "Reading the text in pictures: page 4 of 4"


def test_progress_text() -> None:
    assert progress_text("reading", 3, 20) == "Reading page 3 of 20"
    assert progress_text("saving", 40, 120) == "Saving 40 of 120 items"


def test_outcome_text_names_the_note_and_what_was_left_out() -> None:
    note = Note(1, 1, "Memory", "notes/1/source.pdf", "", "")
    text = outcome_text(ImportOutcome(note, "Computer", pages=12, nodes=80, removed=3))
    assert text == (
        "Imported “Memory” into Computer (12 pages). "
        "Left out 3 items such as page numbers, headers and watermarks."
    )
    one = outcome_text(ImportOutcome(note, "Computer", pages=1, nodes=2, removed=0))
    assert one == "Imported “Memory” into Computer (1 page)."
    scan = outcome_text(ImportOutcome(note, "Computer", pages=4, nodes=9, removed=0, read=4))
    assert scan.endswith("Read from pictures, so check it against the original PDF.")
    mixed = outcome_text(ImportOutcome(note, "Computer", pages=4, nodes=9, removed=0, read=1))
    assert "1 page was read from a picture" in mixed


def _mime(*paths: Path) -> QMimeData:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    return mime


def test_files_from_mime_takes_local_files_only(tmp_path: Path) -> None:
    one, two = tmp_path / "a.pdf", tmp_path / "b.docx"
    assert files_from_mime(_mime(one)) == [one]
    assert files_from_mime(_mime(one, two)) == [one, two]
    web = QMimeData()
    web.setUrls([QUrl("https://example.com/a.pdf")])
    assert files_from_mime(web) == []
    mixed = QMimeData()
    mixed.setUrls([QUrl.fromLocalFile(str(one)), QUrl("https://example.com/a.pdf")])
    assert files_from_mime(mixed) == []
    text = QMimeData()
    text.setText("a.pdf")
    assert files_from_mime(text) == []


# Choosing the file and notebook


def test_with_no_notebooks_a_new_one_is_named_after_the_pdf(
    make_screen: Callable[..., ImportScreen], pdf: Path
) -> None:
    screen = make_screen()
    screen.show()
    assert screen.notebook_combo.currentText() == NEW_NOTEBOOK_LABEL
    assert screen.notebook_name.isVisible()
    assert not screen.import_button.isEnabled()

    screen.set_pdf(pdf)

    assert screen.file_label.text() == "lecture.pdf"
    assert screen.notebook_name.text() == "lecture"
    assert screen.import_button.isEnabled()


def test_a_typed_notebook_name_is_kept_when_another_pdf_is_chosen(
    make_screen: Callable[..., ImportScreen], pdf: Path, tmp_path: Path
) -> None:
    screen = make_screen()
    screen.set_pdf(pdf)
    screen.notebook_name.setText("Computer organisation")
    screen.set_pdf(lecture_pdf(tmp_path / "other", "week2.pdf"))
    assert screen.notebook_name.text() == "Computer organisation"

    screen.notebook_name.clear()
    assert not screen.import_button.isEnabled()  # a new notebook needs a name


def test_existing_notebooks_are_listed_first(
    make_screen: Callable[..., ImportScreen], library: Library, pdf: Path
) -> None:
    library.repo.create_notebook("Computer")
    library.repo.create_notebook("Databases")
    screen = make_screen()
    screen.show()

    items = [screen.notebook_combo.itemText(i) for i in range(screen.notebook_combo.count())]
    assert items == ["Computer", "Databases", NEW_NOTEBOOK_LABEL]
    assert screen.notebook_combo.currentText() == "Computer"
    assert not screen.notebook_name.isVisible()
    screen.set_pdf(pdf)
    assert screen.import_button.isEnabled()


def test_a_file_that_is_not_a_pdf_is_refused(
    make_screen: Callable[..., ImportScreen], tmp_path: Path
) -> None:
    screen = make_screen()
    screen.set_pdf(tmp_path / "table.xlsx")
    assert screen.status_label.text() == CANNOT_IMPORT_MESSAGE
    assert screen.status_label.property("role") == "error"
    assert not screen.import_button.isEnabled()


# Importing


def test_import_reads_a_draft_for_review_and_saves_nothing(
    qtbot: QtBot, make_screen: Callable[..., ImportScreen], library: Library, pdf: Path
) -> None:
    screen = make_screen()
    screen.set_pdf(pdf)
    screen.notebook_name.setText("Computer")

    with qtbot.waitSignal(screen.drafted, timeout=WAIT_MS) as signal:
        screen.import_button.click()
    _wait_idle(qtbot, screen)

    pending: PendingImport = signal.args[0]
    try:
        assert pending.notebook == pending.notebook_name == "Computer"
        assert pending.draft.title == LECTURE_TITLE
        assert sum(1 for top in pending.draft.review.nodes for _ in top.walk()) == LECTURE_NODES
        assert is_empty(library.repo)
        assert screen.file_label.text() == "lecture.pdf"  # kept, should the student go back
        assert not screen.progress_bar.isVisibleTo(screen)
    finally:
        pending.draft.discard()
    assert files_in(library.folder) == []


def test_an_existing_notebook_is_handed_on_by_id_and_name(
    qtbot: QtBot, make_screen: Callable[..., ImportScreen], library: Library, pdf: Path
) -> None:
    book = library.repo.create_notebook("Databases")
    screen = make_screen()
    screen.set_pdf(pdf)
    with qtbot.waitSignal(screen.drafted, timeout=WAIT_MS) as signal:
        screen.start_import()
    pending: PendingImport = signal.args[0]
    pending.draft.discard()
    assert (pending.notebook, pending.notebook_name) == (book.id, "Databases")


def test_after_the_review_is_saved_the_screen_is_ready_for_the_next_file(
    make_screen: Callable[..., ImportScreen], library: Library, pdf: Path
) -> None:
    screen = make_screen()
    screen.set_pdf(pdf)
    book = library.repo.create_notebook("Computer")
    note = library.repo.create_note(book.id, LECTURE_TITLE)
    outcome = ImportOutcome(note, "Computer", pages=4, nodes=10, removed=4)

    seen: list[object] = []
    screen.imported.connect(seen.append)
    screen.show_saved(outcome)

    assert seen == [outcome]
    assert screen.status_label.text().startswith(f"Imported “{LECTURE_TITLE}” into Computer")
    assert screen.notebook_combo.currentText() == "Computer"
    assert screen.file_label.text() == "No file chosen"
    assert not screen.import_button.isEnabled()


def test_after_going_back_the_file_stays_chosen(
    make_screen: Callable[..., ImportScreen], pdf: Path
) -> None:
    screen = make_screen()
    screen.set_pdf(pdf)
    screen.show_not_saved()
    assert screen.status_label.text() == NOT_SAVED_MESSAGE
    assert screen.file_label.text() == "lecture.pdf"
    assert screen.import_button.isEnabled()


def test_the_window_keeps_responding_while_importing(
    qtbot: QtBot, make_screen: Callable[..., ImportScreen], library: Library, pdf: Path
) -> None:
    gate = Gate()
    screen = make_screen(gate)
    screen.show()
    screen.set_pdf(pdf)

    started = time.monotonic()
    screen.start_import()
    assert time.monotonic() - started < 1  # start_import() hands the work over at once

    # The import is now stuck in its worker, yet the UI thread keeps running its event loop:
    # timers fire and progress from the worker is shown.
    qtbot.waitUntil(lambda: screen.stage_label.text() == "Reading page 1 of 4", timeout=WAIT_MS)
    fired: list[bool] = []
    QTimer.singleShot(10, lambda: fired.append(True))
    qtbot.waitUntil(lambda: fired == [True], timeout=2000)
    assert screen.is_importing()
    assert screen.progress_bar.isVisible() and screen.cancel_button.isVisible()
    assert not screen.import_button.isEnabled() and not screen.choose_button.isEnabled()
    assert gate.thread_id is not None and gate.thread_id != threading.get_ident()

    with qtbot.waitSignal(screen.drafted, timeout=WAIT_MS) as signal:
        gate.release.set()
    _wait_idle(qtbot, screen)
    signal.args[0].draft.discard()
    assert is_empty(library.repo)


def test_cancel_leaves_no_partial_note(
    qtbot: QtBot, make_screen: Callable[..., ImportScreen], library: Library, pdf: Path
) -> None:
    book = library.repo.create_notebook("Computer")
    gate = Gate()
    screen = make_screen(gate)
    screen.show()
    screen.set_pdf(pdf)
    screen.start_import()
    qtbot.waitUntil(lambda: screen.stage_label.text() == "Reading page 1 of 4", timeout=WAIT_MS)

    screen.cancel_button.click()
    assert screen.stage_label.text() == "Cancelling…"
    assert not screen.cancel_button.isEnabled()
    _wait_idle(qtbot, screen)

    assert screen.status_label.text() == CANCELLED_MESSAGE
    assert library.repo.list_notes(book.id) == []
    assert files_in(library.folder) == []
    assert screen.import_button.isEnabled()  # the same file can be imported again


def test_a_cancel_just_as_reading_ends_keeps_no_draft(tmp_path: Path, pdf: Path) -> None:
    library_dir = tmp_path / "library"
    task = read_task(pdf, library_dir)
    with pytest.raises(ImportCancelledError):
        task(lambda stage, done, total: None, lambda: True)
    assert files_in(library_dir) == []


def test_a_draft_read_as_the_window_closes_is_thrown_away(
    qtbot: QtBot, tmp_path: Path, pdf: Path
) -> None:
    draft = read_file(pdf, tmp_path / "library")
    abandoned: list[object] = []

    def abandon(result: object) -> None:
        abandoned.append(result)
        draft.discard()

    runner = WorkerRunner(abandon=abandon)
    delivered: list[object] = []
    runner.succeeded.connect(delivered.append)

    runner.start(lambda progress, is_cancelled: draft)
    runner.shutdown()  # before the UI thread could take the result
    qtbot.wait(50)

    assert abandoned == [draft] and delivered == []
    assert files_in(tmp_path / "library") == []


def test_closing_the_window_cancels_the_import(qtbot: QtBot, library: Library, pdf: Path) -> None:
    gate = Gate()
    screen = ImportScreen(library.repo, library.db_path, library.folder, read_fn=gate)
    window = MainWindow(screen)
    qtbot.addWidget(window)
    window.show()
    screen.set_pdf(pdf)
    screen.start_import()
    qtbot.waitUntil(lambda: gate.thread_id is not None, timeout=WAIT_MS)

    window.close()  # waits for the worker, which sees the cancel

    assert is_empty(library.repo)
    assert files_in(library.folder) == []


@pytest.mark.parametrize("kind", ["scanned", "unexpected"])
def test_errors_are_shown_and_nothing_is_saved(
    kind: str,
    qtbot: QtBot,
    make_screen: Callable[..., ImportScreen],
    library: Library,
    tmp_path: Path,
    pdf: Path,
) -> None:
    def broken(*args: object, **kwargs: object) -> ImportDraft:
        raise RuntimeError("boom")

    if kind == "scanned":
        screen, chosen, message = make_screen(), scanned_pdf(tmp_path / "s"), SCANNED_MESSAGE
    else:
        screen, chosen = make_screen(broken), pdf
        message = UNEXPECTED_MESSAGE.format(error="boom")
    screen.set_pdf(chosen)
    screen.start_import()
    _wait_idle(qtbot, screen)

    assert screen.status_label.text() == message
    assert screen.status_label.property("role") == "error"
    assert is_empty(library.repo)
    assert files_in(library.folder) == []


# Dropping a file on the window


def _drag(window: MainWindow, mime: QMimeData) -> bool:
    event = QDragEnterEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window.dragEnterEvent(event)
    return event.isAccepted()


def _drop(window: MainWindow, mime: QMimeData) -> None:
    event = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window.dropEvent(event)


def test_dropping_a_pdf_on_the_window_chooses_it(
    qtbot: QtBot, library: Library, pdf: Path, tmp_path: Path
) -> None:
    screen = ImportScreen(library.repo, library.db_path, library.folder)
    window = MainWindow(screen)
    qtbot.addWidget(window)
    assert window.acceptDrops()

    assert _drag(window, _mime(pdf))
    _drop(window, _mime(pdf))
    assert screen.file_label.text() == "lecture.pdf"

    sheet = tmp_path / "marks.xlsx"
    _drop(window, _mime(sheet))
    assert screen.status_label.text() == CANNOT_IMPORT_MESSAGE
    assert screen.file_label.text() == "lecture.pdf"


def test_drops_are_refused_while_importing(qtbot: QtBot, library: Library, pdf: Path) -> None:
    gate = Gate()
    screen = ImportScreen(library.repo, library.db_path, library.folder, read_fn=gate)
    window = MainWindow(screen)
    qtbot.addWidget(window)
    screen.set_pdf(pdf)
    screen.start_import()
    try:
        assert not _drag(window, _mime(pdf))
    finally:
        screen.shutdown()


def test_a_window_without_an_import_screen_takes_no_drops(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    assert not window.acceptDrops()

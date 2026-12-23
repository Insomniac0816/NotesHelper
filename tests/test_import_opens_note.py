"""An import ends on the new note (task 8.24): saving the review of one PDF opens its note,
wherever the import started, and several PDFs end on a summary with "Open notebook"."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, QSettings, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QWidget
from pytestqt.qtbot import QtBot

from import_helpers import LECTURE_TITLE, lecture_pdf, scanned_pdf
from notes_helper.core.model import NodeType, Note
from notes_helper.db import Repository, connect
from notes_helper.db.files import delete_notebook
from notes_helper.importer.pipeline import (
    ImportDraft,
    ImportOutcome,
    ImportProgress,
    save_draft,
)
from notes_helper.ui.help.guide_notebook import guide_id
from notes_helper.ui.library.import_screen import NOT_SAVED_MESSAGE, ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.library.review_screen import SAVE_CANCELLED_MESSAGE, ReviewScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings.store import REVIEW_IMPORTS, AppSettings
from notes_helper.ui.side_rail import NOTEBOOKS, WORKSHOP
from pdf_builder import PageSpec, build_pdf

WAIT_MS = 30_000


@dataclass
class App:
    window: MainWindow
    repo: Repository
    folder: Path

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


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> Iterator[App]:
    db_path = tmp_path / "library.db"
    conn = connect(db_path)
    repo = Repository(conn)
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = MainWindow(
        ImportScreen(repo, db_path, tmp_path),
        notebooks_screen=NotebooksScreen(repo, tmp_path, settings=settings),
    )
    qtbot.addWidget(window)
    AppSettings(settings).set(REVIEW_IMPORTS, True)  # these tests go through the review
    window.resize(1400, 860)
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    yield App(window, repo, tmp_path)
    window.close()
    conn.close()


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    return lecture_pdf(tmp_path / "in")


def click(widget: QWidget) -> None:
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def drop(app: App, *paths: Path) -> None:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
    event = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    app.window.dropEvent(event)
    assert app.window.current_page() is app.screen


def next_review(qtbot: QtBot, app: App, after: ReviewScreen | None = None) -> ReviewScreen:
    window = app.window
    qtbot.waitUntil(
        lambda: window.review_screen is not None and window.review_screen is not after,
        timeout=WAIT_MS,
    )
    review = window.review_screen
    assert review is not None
    return review


def save(qtbot: QtBot, app: App, review: ReviewScreen) -> None:
    with qtbot.waitSignal(app.screen.imported, timeout=WAIT_MS):
        click(review.save_button)


def into_new_notebook(app: App) -> None:
    """Pick "New notebook…", the last in the list, and name it Computer."""
    combo = app.screen.notebook_combo
    combo.setCurrentIndex(combo.count() - 1)
    app.screen.notebook_name.setText("Computer")


def import_one(qtbot: QtBot, app: App) -> None:
    """Import the PDF chosen, and save its review as it is."""
    click(app.screen.import_button)
    save(qtbot, app, next_review(qtbot, app))


def other_note(app: App, notebook_id: int, title: str = "Earlier") -> Note:
    """A note that was in the notebook before: opening the notebook alone would show it."""
    note = app.repo.create_note(notebook_id, title, "notes/1/source.pdf")
    chapter = app.repo.add_node(note.id, NodeType.CHAPTER, title)
    for n in range(80):
        app.repo.add_node(note.id, NodeType.LINE, f"Line {n}", parent_id=chapter.id)
    return note


def assert_on_new_note(app: App, notebook_id: int, title: str = LECTURE_TITLE) -> None:
    """The notebook's screen shows the note just imported, from its top and in reading
    mode, with the focus on it."""
    window, reader = app.window, app.reader
    assert window.review_screen is None
    assert window.current_page() is reader and reader.isVisible()
    assert reader.notebook_id == notebook_id
    note = next(n for n in app.repo.list_notes(notebook_id) if n.title == title)
    assert reader.note_id == note.id
    assert not reader.is_editing()
    assert reader.note_view.verticalScrollBar().value() == 0
    focus = window.focusWidget()  # the window's own, even if another app is in front
    assert focus is not None
    assert focus is reader.note_view or reader.note_view.isAncestorOf(focus)
    rail = window.side_rail
    assert rail is not None and rail.isEnabled() and rail.current() == NOTEBOOKS


# One PDF, from each starting place


def test_from_home_into_a_new_notebook(qtbot: QtBot, app: App, pdf: Path) -> None:
    drop(app, pdf)  # on the Notebooks screen
    into_new_notebook(app)
    import_one(qtbot, app)
    (book,) = app.repo.list_notebooks()
    assert book.name == "Computer"
    assert_on_new_note(app, book.id)


def test_from_a_notebook_with_the_file_picked(
    qtbot: QtBot, app: App, pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    book = app.repo.create_notebook("Computer")
    earlier = other_note(app, book.id)
    app.window.open_notebook(book.id)
    assert app.reader.note_id == earlier.id
    app.reader.import_action.trigger()  # + > Import PDF...
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *_: ([str(pdf)], ""))
    click(app.screen.choose_button)
    import_one(qtbot, app)
    assert_on_new_note(app, book.id)


def test_from_a_file_dropped_on_an_open_note(qtbot: QtBot, app: App, pdf: Path) -> None:
    book = app.repo.create_notebook("Computer")
    other_note(app, book.id)
    app.window.open_notebook(book.id)
    drop(app, pdf)
    import_one(qtbot, app)
    assert_on_new_note(app, book.id)


def test_from_an_empty_notebooks_drop_zone(qtbot: QtBot, app: App, pdf: Path) -> None:
    book = app.repo.create_notebook("Computer")
    app.window.open_notebook(book.id)
    app.window.import_pdf(book.id, [pdf])  # it starts reading at once
    save(qtbot, app, next_review(qtbot, app))
    assert_on_new_note(app, book.id)


def test_from_the_workshop(qtbot: QtBot, app: App, pdf: Path) -> None:
    book = app.repo.create_notebook("Computer")
    other_note(app, book.id)
    app.window.open_notebook(book.id)
    rail = app.window.side_rail
    assert rail is not None
    click(rail.button(WORKSHOP))
    assert app.window.current_page() is app.window.workshop
    drop(app, pdf)
    app.screen.select_notebook(book.id)
    import_one(qtbot, app)
    assert_on_new_note(app, book.id)


def test_from_getting_started_into_a_real_notebook(qtbot: QtBot, app: App, pdf: Path) -> None:
    app.window.open_getting_started()
    guide = guide_id(app.repo, app.window.prefs)
    assert guide is not None and app.reader.notebook_id == guide
    before = len(app.repo.list_notes(guide))
    drop(app, pdf)
    into_new_notebook(app)
    import_one(qtbot, app)
    book = next(b for b in app.repo.list_notebooks() if b.id != guide)
    assert_on_new_note(app, book.id)
    assert len(app.repo.list_notes(guide)) == before
    assert app.window.guide_return is None  # out of the sandbox, as on opening any notebook


def test_ctrl_s_opens_the_note_too(qtbot: QtBot, app: App, pdf: Path) -> None:
    drop(app, pdf)
    into_new_notebook(app)
    click(app.screen.import_button)
    review = next_review(qtbot, app)
    with qtbot.waitSignal(app.screen.imported, timeout=WAIT_MS):
        QTest.keyClick(review.save_button, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert_on_new_note(app, app.repo.list_notebooks()[0].id)


def test_the_next_import_starts_with_nothing_old_on_it(qtbot: QtBot, app: App, pdf: Path) -> None:
    drop(app, pdf)
    into_new_notebook(app)
    import_one(qtbot, app)
    app.reader.import_action.trigger()
    assert app.window.current_page() is app.screen
    assert app.screen.status_label.text() == ""
    assert app.screen.file_label.text() == "No file chosen"
    click(app.screen.back_button)  # and Back returns to the note imported
    assert_on_new_note(app, app.repo.list_notebooks()[0].id)


@pytest.mark.parametrize("reader_moved_on", [True, False])
def test_a_deleted_notes_id_used_again_keeps_none_of_its_places(
    qtbot: QtBot, app: App, pdf: Path, reader_moved_on: bool
) -> None:
    """Deleting a notebook leaves its notes' folded rows and scroll position behind, and
    SQLite gives the next note the same id."""
    gone = app.repo.create_notebook("Old")
    old = other_note(app, gone.id)
    app.window.open_notebook(gone.id)
    state = app.reader.state
    app.window.show_notebooks()
    delete_notebook(app.repo, gone.id, app.folder)
    if reader_moved_on:  # the reader has moved on to another notebook
        app.window.open_notebook(app.repo.create_notebook("Another").id)
        app.window.show_notebooks()
    drop(app, pdf)
    into_new_notebook(app)
    click(app.screen.import_button)
    review = next_review(qtbot, app)
    state.set_collapsed(old.id, set(range(1, 12)))  # left behind by the deleted note
    save(qtbot, app, review)
    book = next(b for b in app.repo.list_notebooks() if b.name == "Computer")
    assert app.repo.list_notes(book.id)[0].id == old.id  # the case this test is about
    assert_on_new_note(app, book.id)
    assert state.collapsed(old.id) == set()


# Several PDFs


def small_pdf(folder: Path, number: int) -> Path:
    page = PageSpec()
    page.text(f"Lecture {number}", 50, 40, 28)
    page.text("Topic", 50, 100, 20)
    page.text("A point about the topic", 70, 140)
    folder.mkdir(parents=True, exist_ok=True)
    return build_pdf(folder / f"Lecture {number}.pdf", [page])


def import_batch(qtbot: QtBot, app: App, notebook_id: int) -> None:
    """Lecture 1 skipped, 2 and 3 saved, 4 a scan that fails."""
    folder = app.folder / "in"
    pdfs = [small_pdf(folder, n) for n in (1, 2, 3)]
    scan = scanned_pdf(folder).rename(folder / "Lecture 4.pdf")
    app.window.open_notebook(notebook_id)
    drop(app, *pdfs, scan)
    click(app.screen.import_button)
    first = next_review(qtbot, app)
    assert not app.screen.open_button.isVisible()
    click(first.back_button)  # Skip
    second = next_review(qtbot, app, first)
    save(qtbot, app, second)
    third = next_review(qtbot, app, second)  # the next review follows, not the note
    assert app.window.current_page() is third
    assert app.window.focusWidget() is third.save_button
    save(qtbot, app, third)


def test_a_batch_ends_on_the_summary_and_opens_its_first_note(qtbot: QtBot, app: App) -> None:
    book = app.repo.create_notebook("Physics")
    other_note(app, book.id)
    import_batch(qtbot, app, book.id)

    screen = app.screen
    assert app.window.review_screen is None and app.window.current_page() is screen
    lines = screen.status_label.text().splitlines()
    assert lines[0].startswith("Imported 2 of 4 files into Physics.")
    assert lines[1] == "Not saved at review: Lecture 1.pdf."
    assert lines[3].startswith("• Lecture 4.pdf: ")
    assert app.window.focusWidget() is screen.open_button

    click(screen.open_button)
    assert_on_new_note(app, book.id, "Lecture 2")


def test_open_notebook_works_from_the_keyboard(qtbot: QtBot, app: App) -> None:
    book = app.repo.create_notebook("Physics")
    other_note(app, book.id)
    import_batch(qtbot, app, book.id)
    QTest.keyClick(app.screen.open_button, Qt.Key.Key_Space)
    assert_on_new_note(app, book.id, "Lecture 2")


def test_open_notebook_goes_when_other_files_are_chosen(qtbot: QtBot, app: App, pdf: Path) -> None:
    book = app.repo.create_notebook("Physics")
    import_batch(qtbot, app, book.id)
    assert app.screen.open_button.isVisible()
    drop(app, pdf)
    assert not app.screen.open_button.isVisible()


def test_a_batch_with_nothing_saved_has_no_open_notebook(qtbot: QtBot, app: App) -> None:
    book = app.repo.create_notebook("Physics")
    app.window.open_notebook(book.id)
    drop(app, *(small_pdf(app.folder / "in", n) for n in (1, 2)))
    click(app.screen.import_button)
    first = next_review(qtbot, app)
    click(first.back_button)
    click(next_review(qtbot, app, first).back_button)
    assert app.window.current_page() is app.screen
    assert app.screen.status_label.text().startswith("None of the 2 files was imported.")
    assert not app.screen.open_button.isVisible()


# As before: Back, and a save that is cancelled or fails


def test_back_from_the_review_stays_on_the_import_screen(qtbot: QtBot, app: App, pdf: Path) -> None:
    book = app.repo.create_notebook("Computer")
    app.window.open_notebook(book.id)
    drop(app, pdf)
    click(app.screen.import_button)
    click(next_review(qtbot, app).back_button)
    assert app.window.current_page() is app.screen
    assert app.screen.status_label.text() == NOT_SAVED_MESSAGE
    assert app.screen.file_label.text() == "lecture.pdf"
    assert app.repo.list_notes(book.id) == []


def _waits_in_save(
    draft: ImportDraft,
    repo: Repository,
    notebook: int | str,
    library_dir: Path,
    *,
    progress: ImportProgress | None = None,
    is_cancelled: Callable[[], bool] | None = None,
) -> ImportOutcome:
    """``save_draft``, waiting for Cancel first."""
    deadline = time.monotonic() + WAIT_MS / 1000
    while is_cancelled is not None and not is_cancelled() and time.monotonic() < deadline:
        time.sleep(0.01)
    return save_draft(
        draft, repo, notebook, library_dir, progress=progress, is_cancelled=is_cancelled
    )


def test_a_cancelled_save_stays_on_the_review(
    qtbot: QtBot, app: App, pdf: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(app.window, "_save_fn", _waits_in_save)
    book = app.repo.create_notebook("Computer")
    app.window.open_notebook(book.id)
    drop(app, pdf)
    click(app.screen.import_button)
    review = next_review(qtbot, app)
    click(review.save_button)
    click(review.cancel_button)
    qtbot.waitUntil(lambda: not review.is_saving(), timeout=WAIT_MS)
    assert app.window.current_page() is review and app.window.review_screen is review
    assert review.status_label.text() == SAVE_CANCELLED_MESSAGE
    assert app.repo.list_notes(book.id) == []


def test_a_failed_save_stays_on_the_review(qtbot: QtBot, app: App, pdf: Path) -> None:
    book = app.repo.create_notebook("Computer")
    app.window.open_notebook(book.id)
    drop(app, pdf)
    click(app.screen.import_button)
    review = next_review(qtbot, app)
    app.repo.delete_notebook(book.id)
    click(review.save_button)
    qtbot.waitUntil(lambda: not review.is_saving(), timeout=WAIT_MS)
    assert app.window.current_page() is review and app.window.review_screen is review
    assert "no longer exists" in review.status_label.text()
    assert review.save_button.isEnabled()

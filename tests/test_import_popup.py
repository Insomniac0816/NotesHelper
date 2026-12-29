"""Import as a pop-up over the notebook (task 9.29).

Checks, as in the task's "Done when": the pop-up opens over the open note and closing it gives
back the same note, place and focus; the notebook is asked for only from Getting started, in
one box that turns into a text field; a message or a summary never moves Import; Escape and a
click outside never stop a running import or lose a summary; the close button is the same as
Cancel; it fits in the smallest window and in Light and Dark.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable, Collection, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from import_helpers import LECTURE_TITLE, lecture_pdf
from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.importer.pipeline import ImportDraft, ImportProgress, read_file
from notes_helper.ui.library.import_screen import (
    CANCELLED_MESSAGE,
    FILES_WIDTH,
    GUIDE_NEW_TEXT,
    GUIDE_PICK_TEXT,
    WIDTH,
    ImportScreen,
)
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.overlay import PopupOverlay
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings, Theme

WAIT_MS = 60_000
LEFT = Qt.MouseButton.LeftButton
Key = Qt.Key
LONG_NAME = "CSEB2123_" + "Top_Level_View_of_Computer_Function_" * 4 + "final.pdf"


class Reading:
    """Reads for real, but waits at a file's first page while ``hold`` names it."""

    def __init__(self) -> None:
        self.hold = ""
        self.waiting, self.release = threading.Event(), threading.Event()

    def __call__(
        self,
        path: Path,
        library_dir: Path,
        *,
        progress: ImportProgress | None = None,
        is_cancelled: Callable[[], bool] | None = None,
        keep: Collection[str] = (),
    ) -> ImportDraft:
        if path.name == self.hold:
            self.waiting.set()
            end = time.monotonic() + WAIT_MS / 1000
            while time.monotonic() < end and not self.release.is_set():
                if is_cancelled is not None and is_cancelled():
                    break
                time.sleep(0.01)
        return read_file(path, library_dir, progress=progress, is_cancelled=is_cancelled, keep=keep)


class App:
    def __init__(self, qtbot: QtBot, folder: Path) -> None:
        self.qtbot, self.folder = qtbot, folder
        self.conn = connect(folder / "library.db")
        self.repo = Repository(self.conn)
        settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        self.prefs = AppSettings(settings)
        self.reading = Reading()
        self.screen = ImportScreen(
            self.repo, folder / "library.db", folder, prefs=self.prefs, read_fn=self.reading
        )
        self.window = MainWindow(
            self.screen,
            notebooks_screen=NotebooksScreen(self.repo, folder, settings=settings),
            prefs=self.prefs,
        )
        qtbot.addWidget(self.window)
        self.window.resize(1280, 800)
        self.window.show()
        qtbot.waitExposed(self.window)
        self.window.activateWindow()
        qtbot.waitUntil(self.window.isActiveWindow)
        self.book = self.repo.create_notebook("Computer").id
        self.notes = [self.note("Earlier"), self.note("Later")]

    def note(self, title: str) -> int:
        note = self.repo.create_note(self.book, title, "notes/1/source.pdf")
        chapter = self.repo.add_node(note.id, NodeType.CHAPTER, title)
        for n in range(80):
            self.repo.add_node(note.id, NodeType.LINE, f"Line {n}", parent_id=chapter.id)
        return note.id

    @property
    def reader(self) -> ReaderScreen:
        reader = self.window.reader
        assert reader is not None
        return reader

    def open(self) -> ImportScreen:
        """The second note, scrolled down, with the import pop-up over it."""
        self.window.open_notebook(self.book, self.notes[1])
        bar = self.reader.note_view.verticalScrollBar()
        self.qtbot.waitUntil(lambda: bar.maximum() > 400)
        self.qtbot.wait(50)  # opening a note scrolls to its saved place a moment later
        bar.setValue(400)
        self.reader.focus_in_place()
        self.reader.import_action.trigger()
        assert self.screen.is_open
        return self.screen

    def lectures(self, count: int) -> list[Path]:
        folder = self.folder / "in"
        return [lecture_pdf(folder, f"Lecture {n + 1}.pdf") for n in range(count)]

    def titles(self) -> list[str]:
        return [note.title for note in self.repo.list_notes(self.book)]

    def contents(self, note_id: int) -> list[str]:
        found, left = [], list(self.repo.load_tree(note_id))
        while left:
            item = left.pop()
            found.append(item.node.content)
            left.extend(item.children)
        return found

    def hold(self, *paths: Path, at: int = 0) -> None:
        """Start importing, and wait until file ``at`` is being read."""
        self.reading.hold = paths[at].name
        assert self.screen.set_pdfs(paths)
        click(self.screen.import_button)
        self.qtbot.waitUntil(self.reading.waiting.is_set, timeout=WAIT_MS)

    def idle(self) -> None:
        self.qtbot.waitUntil(lambda: not self.screen.is_importing(), timeout=WAIT_MS)


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> Iterator[App]:
    made = App(qtbot, tmp_path)
    yield made
    made.reading.release.set()
    made.window.close()
    made.conn.close()


def click(widget: QWidget) -> None:
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, LEFT)


def click_outside(app: App) -> None:
    overlay = app.screen.parentWidget()
    assert isinstance(overlay, PopupOverlay)
    QTest.mouseClick(overlay, LEFT, pos=QPoint(12, 12))


def escape(app: App) -> None:
    focus = QApplication.focusWidget()
    assert focus is not None and (focus is app.screen or app.screen.isAncestorOf(focus))
    QTest.keyClick(focus, Key.Key_Escape)


def assert_back(app: App, note_id: int, scroll: int) -> None:
    """No pop-up, and the note as it was, with the keyboard on it."""
    view, focus = app.reader.note_view, QApplication.focusWidget()
    assert not app.screen.is_open and app.window.current_page() is app.reader
    assert app.reader.note_id == note_id
    assert view.verticalScrollBar().value() == scroll
    assert focus is not None and (focus is view or view.isAncestorOf(focus))


# Opening and closing


@pytest.mark.parametrize("way", ["button", "escape", "outside"])
def test_closing_gives_back_the_note_its_place_and_the_focus(app: App, way: str) -> None:
    screen = app.open()
    assert app.window.current_page() is app.reader  # still behind it
    assert QApplication.focusWidget() is screen.choose_button
    ways: dict[str, Callable[[], None]] = {
        "button": lambda: click(screen.close_button),
        "escape": lambda: escape(app),
        "outside": lambda: click_outside(app),
    }
    ways[way]()
    assert_back(app, app.notes[1], 400)
    app.reader.import_action.trigger()  # and it opens again
    app.qtbot.waitUntil(screen.isVisible)
    assert screen.is_open and QApplication.focusWidget() is screen.choose_button


def test_it_can_be_opened_again_while_it_fades_out(app: App) -> None:
    screen = app.open()
    escape(app)
    app.reader.import_action.trigger()
    app.qtbot.wait(400)  # longer than the fade
    assert screen.is_open and screen.isVisible() and screen.isEnabled()


def test_an_open_edit_is_saved_and_the_place_stays(app: App) -> None:
    app.window.open_notebook(app.book, app.notes[1])
    reader = app.reader
    assert reader.enter_edit_mode()
    row = reader.note_view.row(reader.note_view.shown_ids()[1])
    assert row is not None
    reader.note_view.edit_row(row, None)
    box = QApplication.focusWidget()
    assert box is not None
    QTest.keyClicks(box, "More ")
    reader.import_action.trigger()
    assert app.screen.is_open and not reader.is_editing()
    escape(app)
    assert reader.note_id == app.notes[1] and not app.screen.is_open
    assert any("More" in text for text in app.contents(app.notes[1]))
    focus = QApplication.focusWidget()
    assert focus is not None and reader.note_view.isAncestorOf(focus)


def test_what_was_chosen_is_gone_the_next_time(app: App) -> None:
    screen = app.open()
    assert screen.set_pdfs(app.lectures(1))
    escape(app)
    app.reader.import_action.trigger()
    assert screen.chosen_pdfs == [] and screen.file_label.text() == "No file chosen"
    assert not screen.import_button.isEnabled()


def test_the_windows_shortcuts_wait_until_it_is_closed(app: App) -> None:
    screen = app.open()
    ctrl, shift = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.ShiftModifier
    for key, held in ((Key.Key_F, ctrl | shift), (Key.Key_Comma, ctrl), (Key.Key_E, ctrl)):
        QTest.keyClick(screen.choose_button, key, held)
        assert screen.is_open and app.window.current_page() is app.reader
        assert not app.reader.is_editing()
    escape(app)
    assert_back(app, app.notes[1], 400)


def test_the_close_button_is_easy_to_hit(app: App) -> None:
    button = app.open().close_button
    assert button.width() == button.height() == 48
    QTest.mouseClick(button, LEFT, pos=QPoint(6, 24))  # at its edge
    assert not app.screen.is_open


# Where it goes


def test_the_notebook_is_asked_for_only_from_getting_started(app: App) -> None:
    screen = app.open()
    assert not screen.guide_box.isVisible() and screen.target_notebook == app.book
    escape(app)
    app.window.open_getting_started()
    app.reader.import_action.trigger()
    assert screen.guide_box.isVisible() and screen.target_notebook is None
    assert screen.guide_text.text() == GUIDE_PICK_TEXT


def from_guide(app: App) -> ImportScreen:
    """From Getting started, with a file chosen and "New notebook…" picked in the list."""
    app.window.open_getting_started()
    app.reader.import_action.trigger()
    screen = app.screen
    assert screen.set_pdfs(app.lectures(1))
    combo = screen.notebook_combo
    assert QApplication.focusWidget() is combo  # what there is to do next
    QTest.keyClick(combo, Key.Key_Down)
    assert combo.currentText() == "Computer" and not screen.notebook_name.isVisible()
    QTest.keyClick(combo, Key.Key_Down)
    return screen


def test_the_box_turns_into_the_name_of_a_new_notebook(app: App) -> None:
    screen = from_guide(app)
    field, combo = screen.notebook_name, screen.notebook_combo
    assert field.isVisible() and QApplication.focusWidget() is field
    assert field.geometry() == combo.geometry()  # the same box
    assert field.selectedText() == field.text() == "Lecture 1"
    assert screen.guide_text.text() == GUIDE_NEW_TEXT
    # The name of another notebook is still a new one: no key goes over to that one.
    QTest.keyClicks(field, "Computer")
    for key in (Key.Key_Up, Key.Key_Tab):
        QTest.keyClick(field, key)
        assert screen.notebook_box.is_new() and field.text() == "Computer"
    field.setFocus()
    before = len(app.repo.list_notebooks())
    with app.qtbot.waitSignal(screen.imported, timeout=WAIT_MS):
        QTest.keyClick(field, Key.Key_Return)
    assert len(app.repo.list_notebooks()) == before + 1
    assert app.titles() == ["Earlier", "Later"]


@pytest.mark.parametrize("way", ["arrow", "down"])
def test_the_list_opens_again_from_the_name(app: App, way: str) -> None:
    screen = from_guide(app)
    field, combo = screen.notebook_name, screen.notebook_combo
    if way == "arrow":
        QTest.mouseClick(field, LEFT, pos=field.arrow_zone().center())
    else:
        QTest.keyClick(field, Key.Key_Down)
    app.qtbot.waitUntil(combo.view().isVisible)
    QTest.keyClick(combo.view(), Key.Key_Up)
    QTest.keyClick(combo.view(), Key.Key_Return)
    app.qtbot.waitUntil(lambda: combo.currentText() == "Computer")
    assert not field.isVisible() and screen.guide_text.text() == GUIDE_PICK_TEXT
    app.qtbot.waitUntil(lambda: QApplication.focusWidget() is combo)


# One size, whatever it says


def test_import_never_moves(app: App) -> None:
    screen = app.open()
    app.qtbot.waitUntil(screen.import_button.isVisible)

    def places() -> tuple[QPoint, int, int, int]:
        QApplication.processEvents()
        button = screen.import_button
        return button.mapTo(screen, QPoint(0, 0)), button.width(), screen.width(), screen.height()

    was = places()
    assert not screen.set_pdf(app.folder / "marks.xlsx")  # a message
    assert screen.status_label.isVisible() and places() == was
    long = [app.folder / f"{n} {LONG_NAME}" for n in range(9)]
    assert screen.set_pdfs(long) and places() == was
    screen.start_over()
    one, two = app.lectures(2)
    broken = [app.folder / "in" / f"{n} {LONG_NAME[-110:]}" for n in range(3)]
    for path in broken:
        path.write_bytes(b"not a PDF")
    app.hold(one, two, *broken)
    assert screen.cancel_button.isVisible() and places() == was
    with app.qtbot.waitSignal(screen.batch_finished, timeout=WAIT_MS):
        app.reading.release.set()
    assert screen.open_button.isVisible() and places() == was
    assert screen.open_button.text() == "Open first note"
    bar = screen.message_area.verticalScrollBar()  # too long: it scrolls, by keyboard too
    app.qtbot.waitUntil(lambda: bar.maximum() > 0)
    assert screen.message_area.focusPolicy() is Qt.FocusPolicy.StrongFocus
    screen.message_area.setFocus()
    QTest.keyClick(screen.message_area, Key.Key_Down)
    assert bar.value() > 0
    assert screen.status_label.width() <= screen.message_area.viewport().width()


def test_long_file_names_keep_to_their_two_lines(app: App) -> None:
    label = app.open().file_label
    app.screen.set_pdf(app.folder / LONG_NAME)
    assert "…" in label.text() and label.text().endswith("final.pdf")
    assert label.fontMetrics().horizontalAdvance(label.text()) <= FILES_WIDTH
    assert LONG_NAME in label.toolTip()
    app.screen.set_pdfs([app.folder / f"{n} {LONG_NAME}" for n in range(12)])
    assert label.text().startswith("12 PDFs: ") and label.text().endswith(" more")
    assert label.fits(label.text()) and label.toolTip().count("\n") == 11
    app.screen.set_pdfs([app.folder / f"<b>{n}.pdf" for n in range(2)])
    assert label.text() == "2 PDFs: <b>0.pdf, <b>1.pdf"  # as typed
    assert label.textFormat() is Qt.TextFormat.PlainText


@pytest.mark.parametrize("theme", [Theme.LIGHT, Theme.DARK])
@pytest.mark.parametrize("size", [(960, 600), (1536, 816)])
def test_it_fits(app: App, theme: Theme, size: tuple[int, int]) -> None:
    app.prefs.set(store.THEME, theme)
    app.window.resize(*size)
    app.window.open_getting_started()  # the tallest it gets
    app.reader.import_action.trigger()
    screen = app.screen
    app.qtbot.waitUntil(screen.isVisible)
    QApplication.processEvents()
    assert app.window.rect().contains(screen.geometry()) and screen.width() == WIDTH
    assert screen.minimumSizeHint().width() <= WIDTH
    layout = screen.layout()
    assert layout is not None and layout.totalMinimumHeightForWidth(WIDTH) <= screen.height()
    for child in screen.findChildren(QWidget):
        if child.isVisible() and child.parentWidget() is screen:
            assert screen.rect().contains(child.geometry()), child.objectName()


# While files are read


def test_escape_and_a_click_outside_do_not_stop_an_import(app: App) -> None:
    screen = app.open()
    app.hold(*app.lectures(1))
    assert QApplication.focusWidget() is screen.cancel_button
    escape(app)
    click_outside(app)
    assert screen.is_open and screen.is_importing()
    with app.qtbot.waitSignal(screen.imported, timeout=WAIT_MS):
        app.reading.release.set()
    assert app.titles() == ["Earlier", "Later", LECTURE_TITLE]
    assert not screen.is_open and app.window.current_page() is app.reader
    assert app.reader.note_id == app.repo.list_notes(app.book)[-1].id


def test_a_double_click_on_import_does_not_cancel(app: App) -> None:
    screen = app.open()
    paths = app.lectures(1)
    app.reading.hold = paths[0].name
    assert screen.set_pdfs(paths)
    spot = screen.import_button.mapTo(app.window, screen.import_button.rect().center())
    for _ in range(2):
        target = app.window.childAt(spot)
        assert target is not None
        QTest.mouseClick(target, LEFT, pos=target.mapFrom(app.window, spot))
    app.qtbot.waitUntil(app.reading.waiting.is_set, timeout=WAIT_MS)
    assert screen.is_importing() and screen.cancel_button.isEnabled()


def test_the_close_button_cancels_and_closes(app: App) -> None:
    screen = app.open()
    app.hold(*app.lectures(1))
    click(screen.close_button)
    app.idle()
    assert_back(app, app.notes[1], 400)
    assert app.titles() == ["Earlier", "Later"]


def test_cancel_stays_in_the_pop_up(app: App) -> None:
    screen = app.open()
    app.hold(*app.lectures(1))
    click(screen.cancel_button)
    app.idle()
    assert screen.is_open and screen.status_label.text() == CANCELLED_MESSAGE
    assert QApplication.focusWidget() is screen.import_button  # the file is still chosen


def test_closing_a_batch_sums_up_what_was_saved(app: App) -> None:
    screen = app.open()
    app.hold(*app.lectures(3), at=1)
    with app.qtbot.waitSignal(screen.batch_finished, timeout=WAIT_MS):
        click(screen.close_button)
    assert screen.is_open
    assert screen.status_label.text().startswith("Import cancelled. Imported 1 of 3 files")
    click(screen.close_button)
    assert_back(app, app.notes[1], 400)


# The summary


def test_a_summary_is_not_closed_by_accident(app: App) -> None:
    screen = app.open()
    assert screen.set_pdfs(app.lectures(2))
    with app.qtbot.waitSignal(screen.batch_finished, timeout=WAIT_MS):
        click(screen.import_button)
    app.idle()
    assert QApplication.focusWidget() is screen.open_button
    escape(app)
    click_outside(app)
    assert screen.is_open and screen.status_label.text().startswith("Imported 2 of 2 files")
    click(screen.close_button)
    assert_back(app, app.notes[1], 400)  # the same note, with the new ones listed
    listed = app.reader.sidebar.note_order()
    assert listed == [note.id for note in app.repo.list_notes(app.book)] and len(listed) == 4


def test_reviews_are_screens_and_the_summary_comes_after_them(app: App) -> None:
    app.prefs.set(store.REVIEW_IMPORTS, True)
    screen, window = app.open(), app.window
    assert screen.set_pdfs(app.lectures(2))
    click(screen.import_button)
    seen: list[QWidget] = []
    for _ in range(2):
        app.qtbot.waitUntil(
            lambda: window.review_screen is not None and window.review_screen not in seen,
            timeout=WAIT_MS,
        )
        review = window.review_screen
        assert review is not None
        seen.append(review)
        assert window.current_page() is review and not screen.is_open
        assert QApplication.focusWidget() is review.save_button
        with app.qtbot.waitSignal(screen.imported, timeout=WAIT_MS):
            click(review.save_button)
    assert window.review_screen is None and screen.is_open
    assert window.current_page() is app.reader
    assert screen.status_label.text().startswith("Imported 2 of 2 files into Computer.")
    assert QApplication.focusWidget() is screen.open_button
    click(screen.close_button)
    assert_back(app, app.notes[1], 400)

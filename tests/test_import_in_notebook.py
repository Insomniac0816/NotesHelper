"""An import starts only from inside a notebook (task 8.32).

Checks, as in the task's "Done when": a PDF dragged over Home, Settings or the Workshop is
refused and the screen stays; an import from a notebook goes into it without asking, and the
import screen names it; Getting started still asks for a real notebook; an older settings.ini
with a default notebook in it still opens, and the default is ignored.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QMenu, QWidget
from pytestqt.qtbot import QtBot

from import_helpers import LECTURE_TITLE, lecture_pdf
from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.ui.help.guide_notebook import guide_id
from notes_helper.ui.library.import_screen import NEW_NOTEBOOK_LABEL, ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.side_rail import NOTEBOOKS, SETTINGS, WORKSHOP

WAIT_MS = 30_000
LEFT = Qt.MouseButton.LeftButton
OLD_DEFAULT = "import/default_notebook"  # the setting removed by this task


class App:
    def __init__(self, qtbot: QtBot, folder: Path) -> None:
        self.qtbot, self.folder = qtbot, folder
        self.conn = connect(folder / "library.db")
        self.repo = Repository(self.conn)
        settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        self.prefs = AppSettings(settings)
        self.screen = ImportScreen(self.repo, folder / "library.db", folder, prefs=self.prefs)
        self.window = MainWindow(
            self.screen,
            notebooks_screen=NotebooksScreen(self.repo, folder, settings=settings),
            prefs=self.prefs,
        )
        qtbot.addWidget(self.window)
        self.window.resize(1400, 860)
        self.window.show()
        qtbot.waitExposed(self.window)
        self.window.activateWindow()
        qtbot.waitUntil(self.window.isActiveWindow)

    @property
    def reader(self) -> ReaderScreen:
        reader = self.window.reader
        assert reader is not None
        return reader

    @property
    def page(self) -> QWidget:
        page = self.window.current_page()
        assert page is not None
        return page

    def rail(self, key: str) -> None:
        rail = self.window.side_rail
        assert rail is not None
        click(rail.button(key))

    def notebook(self, name: str = "Computer", *, notes: bool = True) -> int:
        """A notebook, with one note in it unless ``notes`` is off."""
        book = self.repo.create_notebook(name)
        if notes:
            note = self.repo.create_note(book.id, "Earlier", "notes/1/source.pdf")
            self.repo.add_node(note.id, NodeType.CHAPTER, "Earlier")
        return book.id

    def titles(self, notebook_id: int) -> list[str]:
        return [note.title for note in self.repo.list_notes(notebook_id)]


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> Iterator[App]:
    made = App(qtbot, tmp_path)
    yield made
    made.window.close()
    made.conn.close()


@pytest.fixture
def pdf(tmp_path: Path) -> Path:
    return lecture_pdf(tmp_path / "in")


def click(widget: QWidget) -> None:
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, LEFT)


def drag(target: QWidget, *paths: Path) -> bool:
    """Drag files from another program over ``target`` and, if they are taken, drop them
    there. The events go to the widget itself and up to the window, as Qt sends them.
    True if the drop was taken."""
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path)) for path in paths])
    point = QPointF(target.width() / 2, target.height() / 2)
    action, mods = Qt.DropAction.CopyAction, Qt.KeyboardModifier.NoModifier
    enter = QDragEnterEvent(point, action, mime, LEFT, mods)
    enter.ignore()
    QApplication.sendEvent(target, enter)
    if not enter.isAccepted():
        return False
    drop = QDropEvent(point, action, mime, LEFT, mods)
    drop.ignore()
    QApplication.sendEvent(target, drop)
    return drop.isAccepted()


def drop_on_window(app: App, path: Path) -> bool:
    """A drop with no drag before it, straight to the window."""
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path))])
    action, mods = Qt.DropAction.CopyAction, Qt.KeyboardModifier.NoModifier
    drop = QDropEvent(QPointF(10, 10), action, mime, LEFT, mods)
    app.window.dropEvent(drop)
    return drop.isAccepted()


def pick_import(app: App) -> None:
    """Click + in the sidebar, then Import PDF… in its menu."""
    done: list[bool] = []

    def choose() -> None:
        menu = QApplication.activePopupWidget()
        if isinstance(menu, QMenu):
            action = app.reader.import_action
            QTest.mouseClick(menu, LEFT, pos=menu.actionGeometry(action).center())
            done.append(True)

    QTimer.singleShot(150, choose)
    click(app.reader.add_button)
    app.qtbot.waitUntil(lambda: bool(done))
    app.qtbot.waitUntil(lambda: app.page is app.screen)


def import_and_wait(app: App) -> None:
    with app.qtbot.waitSignal(app.screen.imported, timeout=WAIT_MS):
        click(app.screen.import_button)


def assert_names(app: App, name: str) -> None:
    """The import screen says where the notes go, with nothing to choose."""
    screen = app.screen
    assert app.page is screen
    assert screen.target_label.isVisible() and screen.target_label.text() == name
    assert not screen.notebook_combo.isVisible() and not screen.notebook_name.isVisible()


# Where a PDF is refused


@pytest.mark.parametrize("place", ["home", "settings", "workshop", "board"])
def test_a_pdf_is_refused_outside_a_notebook(app: App, pdf: Path, place: str) -> None:
    book = app.notebook()
    app.window.open_notebook(book)  # a notebook opened before does not count
    app.rail({"home": NOTEBOOKS, "settings": SETTINGS}.get(place, WORKSHOP))
    if place == "board":
        app.window.open_row(book, app.repo.create_board(book, "Map").note_id, 0, "")
    page = app.page
    assert page is not app.reader and page is not app.screen

    targets = [page, *(w for w in page.findChildren(QWidget) if w.isVisible())]
    if place == "board":
        assert any(w.acceptDrops() for w in targets)  # its canvas takes rows, not files
    for target in targets:
        assert not drag(target, pdf), target
    assert not drop_on_window(app, pdf)

    assert app.page is page
    assert app.screen.chosen_pdfs == [] and app.titles(book) == ["Earlier"]


# From a notebook


def test_import_pdf_in_the_add_menu(app: App, pdf: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    app.notebook("Other")
    book = app.notebook()
    app.window.open_notebook(book)
    pick_import(app)
    assert_names(app, "Computer")
    monkeypatch.setattr(QFileDialog, "getOpenFileNames", lambda *_: ([str(pdf)], ""))
    click(app.screen.choose_button)
    import_and_wait(app)
    assert app.page is app.reader and app.reader.notebook_id == book
    assert app.titles(book) == ["Earlier", LECTURE_TITLE]


def test_a_pdf_dropped_on_an_open_note(app: App, pdf: Path) -> None:
    app.notebook("Other")
    book = app.notebook()
    app.window.open_notebook(book)
    assert drag(app.reader.note_view.viewport(), pdf)
    assert_names(app, "Computer")
    assert app.screen.file_label.text() == pdf.name
    import_and_wait(app)
    assert app.titles(book) == ["Earlier", LECTURE_TITLE]


def test_a_pdf_dropped_on_an_empty_notebook(app: App, pdf: Path) -> None:
    app.notebook("Other")
    book = app.notebook(notes=False)
    app.window.open_notebook(book)
    with app.qtbot.waitSignal(app.screen.imported, timeout=WAIT_MS):
        assert drag(app.reader.drop_zone, pdf)  # it starts at once
        assert_names(app, "Computer")
    assert app.titles(book) == [LECTURE_TITLE]


def test_a_pdf_dropped_on_the_import_screen(app: App, pdf: Path) -> None:
    book = app.notebook()
    app.window.open_notebook(book)
    pick_import(app)
    assert drag(app.screen, pdf)
    assert_names(app, "Computer")
    import_and_wait(app)
    assert app.titles(book) == ["Earlier", LECTURE_TITLE]


def test_the_import_screen_names_the_notebook_it_was_opened_from(app: App) -> None:
    first, second = app.notebook("First"), app.notebook("Second")
    for book, name in ((first, "First"), (second, "Second"), (first, "First")):
        app.window.open_notebook(book)
        pick_import(app)
        assert_names(app, name)
        click(app.screen.back_button)
        assert app.page is app.reader and app.reader.notebook_id == book


def test_an_odd_name_is_shown_as_typed(app: App) -> None:
    app.window.open_notebook(app.notebook("<b>Maths</b> & more"))
    pick_import(app)
    assert_names(app, "<b>Maths</b> & more")
    assert app.screen.target_label.textFormat() is Qt.TextFormat.PlainText


def test_a_very_long_name_is_shortened(app: App) -> None:
    name = "Introduction to everything, " * 12 + "part 2"
    app.window.open_notebook(app.notebook(name))
    pick_import(app)
    label = app.screen.target_label
    assert label.text().endswith("…") and label.toolTip() == name
    assert app.screen.width() <= app.window.width()


# From Getting started


def test_getting_started_asks_for_a_real_notebook(app: App, pdf: Path) -> None:
    book = app.notebook()
    app.window.open_getting_started()
    guide = guide_id(app.repo, app.prefs)
    assert guide is not None and app.reader.notebook_id == guide
    before = app.titles(guide)
    assert drag(app.reader.note_view.viewport(), pdf)

    screen, combo = app.screen, app.screen.notebook_combo
    assert app.page is screen and not screen.target_label.isVisible()
    assert combo.isVisible() and combo.currentIndex() == -1
    assert [combo.itemText(i) for i in range(combo.count())] == ["Computer", NEW_NOTEBOOK_LABEL]
    assert not screen.import_button.isEnabled()  # until one is picked

    combo.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(combo, Qt.Key.Key_Down)
    assert combo.currentText() == "Computer"
    import_and_wait(app)
    assert app.titles(book) == ["Earlier", LECTURE_TITLE] and app.titles(guide) == before


def test_getting_started_with_no_notebooks_offers_a_new_one(app: App, pdf: Path) -> None:
    app.window.open_getting_started()
    guide = guide_id(app.repo, app.prefs)
    assert guide is not None
    before = app.titles(guide)
    assert drag(app.reader.note_view.viewport(), pdf)
    screen = app.screen
    assert screen.notebook_combo.currentText() == NEW_NOTEBOOK_LABEL
    field = screen.notebook_name
    assert field.isVisible() and field.text() == pdf.stem
    field.selectAll()
    QTest.keyClicks(field, "Physics")
    import_and_wait(app)
    (book,) = [b for b in app.repo.list_notebooks() if b.id != guide]
    assert book.name == "Physics" and app.titles(book.id) == [LECTURE_TITLE]
    assert app.titles(guide) == before


def test_a_notebook_after_getting_started_is_named_again(app: App) -> None:
    book = app.notebook()
    app.window.open_getting_started()
    pick_import(app)
    assert app.screen.notebook_combo.isVisible()
    app.window.open_notebook(book)
    pick_import(app)
    assert_names(app, "Computer")


# The setting that is gone


def test_an_older_settings_file_still_opens(qtbot: QtBot, tmp_path: Path, pdf: Path) -> None:
    old = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    old.setValue(OLD_DEFAULT, 1)
    old.setValue("import/remove_watermarks", False)
    old.sync()
    app = App(qtbot, tmp_path)
    first, second = app.notebook("First"), app.notebook("Second")
    assert first == 1  # the default that the file names
    app.window.open_notebook(second)
    assert drag(app.reader.note_view.viewport(), pdf)
    assert_names(app, "Second")
    import_and_wait(app)
    assert app.titles(first) == ["Earlier"] and LECTURE_TITLE in app.titles(second)
    app.rail(SETTINGS)
    settings = app.window.settings_screen
    assert settings is not None and app.page is settings
    assert OLD_DEFAULT not in settings.controls
    settings.search.setText("default notebook")
    assert settings.matches == []
    app.window.close()
    app.conn.close()

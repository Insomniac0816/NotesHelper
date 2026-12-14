from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.db import Repository, connect
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.side_rail import NOTEBOOKS, SETTINGS
from notes_helper.ui.theme import DARK


def test_main_window_opens_with_title(qtbot: QtBot) -> None:
    window = MainWindow()
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)

    assert window.windowTitle() == "Notes Helper"
    assert window.isVisible()


def test_dark_theme_paints_window_background(qtbot: QtBot, qapp: QApplication) -> None:
    apply_theme(qapp, DARK)
    try:
        window = MainWindow()
        qtbot.addWidget(window)
        window.show()
        qtbot.waitExposed(window)

        # Render the window and sample a pixel: checks what is actually painted.
        image = window.grab().toImage()
        colour = image.pixelColor(image.width() // 2, image.height() // 2).name()
        assert colour == DARK.window_bg
    finally:
        qapp.setStyleSheet("")


# With the library: the side rail, the Notebooks screen and the notebook page


@pytest.fixture
def library_window(qtbot: QtBot, tmp_path: Path) -> tuple[MainWindow, Repository]:
    db_path = tmp_path / "library.db"
    repo = Repository(connect(db_path))
    window = MainWindow(
        ImportScreen(repo, db_path, tmp_path),
        notebooks_screen=NotebooksScreen(repo, tmp_path),
    )
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    return window, repo


def test_library_window_starts_on_notebooks(
    library_window: tuple[MainWindow, Repository],
) -> None:
    window, _repo = library_window
    assert window.side_rail is not None and window.side_rail.isVisible()
    assert window.current_page() is window.notebooks_screen
    assert window.side_rail.button(NOTEBOOKS).isChecked()


def test_rail_switches_between_notebooks_and_settings(
    qtbot: QtBot, library_window: tuple[MainWindow, Repository]
) -> None:
    window, _repo = library_window
    rail = window.side_rail
    assert rail is not None
    QTest.mouseClick(rail.button(SETTINGS), Qt.MouseButton.LeftButton)
    page = window.current_page()
    assert page is window.settings_screen and page is not None
    assert page.objectName() == "settingsScreen"
    QTest.mouseClick(rail.button(NOTEBOOKS), Qt.MouseButton.LeftButton)
    assert window.current_page() is window.notebooks_screen


def test_import_from_a_notebook_and_back(
    qtbot: QtBot, library_window: tuple[MainWindow, Repository]
) -> None:
    window, repo = library_window
    repo.create_notebook("Other")
    book = repo.create_notebook("Computer")
    window.open_notebook(book.id)
    page = window.reader
    screen = window.import_screen
    assert page is not None and screen is not None
    page.import_action.trigger()  # + > Import PDF...
    assert window.current_page() is screen
    assert screen.notebook_combo.currentData() == book.id
    assert screen.back_button.isVisible()
    QTest.mouseClick(screen.back_button, Qt.MouseButton.LeftButton)
    assert window.current_page() is page and page.notebook_id == book.id
    rail = window.side_rail  # the reader has no Back: the rail goes back
    assert rail is not None
    QTest.mouseClick(rail.button(NOTEBOOKS), Qt.MouseButton.LeftButton)
    assert window.current_page() is window.notebooks_screen


def test_import_and_back_returns_to_the_open_note(
    qtbot: QtBot, library_window: tuple[MainWindow, Repository]
) -> None:
    window, repo = library_window
    book = repo.create_notebook("Computer")
    # Imported notes: a note with no PDF and no nodes is a new blank note (task 4.6).
    repo.create_note(book.id, "Chapter 4", "notes/1/source.pdf")
    second = repo.create_note(book.id, "Chapter 5", "notes/2/source.pdf")
    window.open_notebook(book.id)
    reader = window.reader
    assert reader is not None and window.current_page() is reader
    assert reader.note_id == reader.sidebar.note_order()[0]  # it opens on its first note
    assert reader.title_label.full_text == "Computer"  # the header names the notebook
    reader.open_note(second.id)
    reader.import_action.trigger()  # + > Import PDF...
    screen = window.import_screen
    assert screen is not None and window.current_page() is screen
    QTest.mouseClick(screen.back_button, Qt.MouseButton.LeftButton)
    assert window.current_page() is reader and reader.note_id == second.id


def test_new_notebook_shows_in_the_import_list(
    library_window: tuple[MainWindow, Repository],
) -> None:
    window, _repo = library_window
    notebooks, screen = window.notebooks_screen, window.import_screen
    assert notebooks is not None and screen is not None
    popup = notebooks.new_notebook()
    popup.name_edit.setText("Maths")
    popup.accept()
    labels = [screen.notebook_combo.itemText(i) for i in range(screen.notebook_combo.count())]
    assert "Maths" in labels


def test_dropping_a_pdf_on_a_notebook_imports_into_it(
    qtbot: QtBot, library_window: tuple[MainWindow, Repository], tmp_path: Path
) -> None:
    window, repo = library_window
    repo.create_notebook("Other")
    book = repo.create_notebook("Computer")
    window.open_notebook(book.id)
    pdf = tmp_path / "lecture.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(pdf))])
    drop = QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window.dropEvent(drop)
    screen = window.import_screen
    assert screen is not None and window.current_page() is screen
    assert screen.file_label.text() == "lecture.pdf"
    assert screen.notebook_combo.currentData() == book.id


def test_no_drops_while_a_popup_is_open(
    qtbot: QtBot, library_window: tuple[MainWindow, Repository], tmp_path: Path
) -> None:
    window, _repo = library_window
    notebooks = window.notebooks_screen
    assert notebooks is not None
    popup = notebooks.new_notebook()
    pdf = tmp_path / "lecture.pdf"
    pdf.write_bytes(b"%PDF-1.4")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(pdf))])
    enter = QDragEnterEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    window.dragEnterEvent(enter)
    assert not enter.isAccepted()
    popup.reject()


def test_leaving_an_untouched_new_note_by_the_rail_deletes_it(
    qtbot: QtBot, library_window: tuple[MainWindow, Repository]
) -> None:
    window, repo = library_window
    book = repo.create_notebook("Biology")
    window.open_notebook(book.id)
    reader = window.reader
    rail = window.side_rail
    assert reader is not None and rail is not None
    assert reader.new_note() is not None  # no pop-up: an "Untitled note" at once
    assert reader.is_editing() and reader.is_new_note()
    QTest.mouseClick(rail.button(NOTEBOOKS), Qt.MouseButton.LeftButton)
    assert window.current_page() is window.notebooks_screen
    assert repo.list_notes(book.id) == [] and not reader.is_editing()

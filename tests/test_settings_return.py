"""Task 5.11: leaving Settings goes back to where you were."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QLabel
from pytestqt.qtbot import QtBot

from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.db.files import note_dir
from notes_helper.ui import shortcuts
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.settings.screen import (
    BACK_TO_IMPORT,
    BACK_TO_NOTE,
    BACK_TO_NOTEBOOKS,
    SettingsScreen,
)
from notes_helper.ui.shortcuts import SHORTCUTS, Group, tip_keys
from notes_helper.ui.side_rail import NOTEBOOKS, SETTINGS
from pdf_builder import PageSpec, build_pdf

WAIT_MS = 5000
CTRL = Qt.KeyboardModifier.ControlModifier


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> MainWindow:
    db_path = tmp_path / "library.db"
    repo = Repository(connect(db_path))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    win = MainWindow(
        ImportScreen(repo, db_path, tmp_path),
        notebooks_screen=NotebooksScreen(repo, tmp_path, settings=settings),
    )
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    return win


def _repo(window: MainWindow) -> Repository:
    assert window.notebooks_screen is not None
    return window.notebooks_screen.repo


def _settings(window: MainWindow) -> SettingsScreen:
    page = window.current_page()
    assert isinstance(page, SettingsScreen)
    return page


def _long_note(window: MainWindow, notebook_id: int, title: str, *, pdf: bool = False) -> int:
    repo = _repo(window)
    note = repo.create_note(notebook_id, title)
    chapter = repo.add_node(note.id, NodeType.CHAPTER, title, source_page=1)
    for n in range(80):
        repo.add_node(note.id, NodeType.LINE, f"Line {n}", parent_id=chapter.id, source_page=1)
    if pdf:
        assert window.notebooks_screen is not None
        folder = note_dir(window.notebooks_screen.library_dir, note.id)
        folder.mkdir(parents=True)
        build_pdf(folder / "source.pdf", [PageSpec(300, 400) for _ in range(6)])
        repo.update_note(note.id, source_file=f"notes/{note.id}/source.pdf")
    return note.id


def _press_settings_key(window: MainWindow) -> None:
    QTest.keyClick(window, Qt.Key.Key_Comma, CTRL)


# Back to the note


def test_a_note_comes_back_at_the_same_place_in_split_with_the_sidebar_as_it_was(
    qtbot: QtBot, window: MainWindow
) -> None:
    repo = _repo(window)
    book = repo.create_notebook("Computer")
    _long_note(window, book.id, "Chapter 4")
    second = _long_note(window, book.id, "Chapter 5", pdf=True)
    window.open_notebook(book.id, second)
    reader = window.reader
    rail = window.side_rail
    assert reader is not None and rail is not None
    qtbot.waitUntil(lambda: reader.pdf_pages.page_count == 6, timeout=WAIT_MS)
    assert reader.set_pdf_mode(PdfMode.SPLIT)
    reader.pdf_pane.show_page(4)
    reader.sidebar.set_open(False)  # unlike the Chapter sidebar setting (open)
    bar = reader.note_view.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 200, timeout=WAIT_MS)
    qtbot.wait(200)  # the note settles at its place first, as before a student scrolls
    bar.setValue(200)
    reader.save_view_state()

    QTest.mouseClick(rail.button(SETTINGS), Qt.MouseButton.LeftButton)
    settings = _settings(window)
    assert rail.button(SETTINGS).isChecked()
    settings.show_category("reader")  # switching categories changes nothing
    settings.show_category("shortcuts")
    QTest.mouseClick(rail.button(SETTINGS), Qt.MouseButton.LeftButton)  # again: back

    assert window.current_page() is reader and not reader.is_editing()
    assert reader.notebook_id == book.id and reader.note_id == second
    assert rail.button(NOTEBOOKS).isChecked()
    qtbot.waitUntil(lambda: reader.pdf_pages.page_count == 6, timeout=WAIT_MS)
    assert reader.effective_pdf_mode() is PdfMode.SPLIT and reader.pdf_pane.page == 4
    assert not reader.sidebar.is_open
    qtbot.waitUntil(lambda: bar.value() == 200, timeout=WAIT_MS)


def test_pdf_only_comes_back_too(qtbot: QtBot, window: MainWindow) -> None:
    book = _repo(window).create_notebook("Computer")
    note = _long_note(window, book.id, "Chapter 4", pdf=True)
    window.open_notebook(book.id, note)
    reader = window.reader
    assert reader is not None
    qtbot.waitUntil(lambda: reader.pdf_pages.page_count == 6, timeout=WAIT_MS)
    assert reader.set_pdf_mode(PdfMode.PDF)
    window.open_settings()
    window.leave_settings()
    assert window.current_page() is reader
    assert reader.effective_pdf_mode() is PdfMode.PDF


def test_entering_settings_from_edit_mode_comes_back_in_reading_mode(
    qtbot: QtBot, window: MainWindow
) -> None:
    book = _repo(window).create_notebook("Computer")
    note = _long_note(window, book.id, "Chapter 4")
    window.open_notebook(book.id, note)
    reader = window.reader
    assert reader is not None and reader.enter_edit_mode()
    window.open_settings()  # leaves edit mode, as Back does: a draft is kept
    assert not reader.is_editing()
    window.leave_settings()
    assert window.current_page() is reader and not reader.is_editing()
    assert reader.note_id == note


def test_a_deleted_note_reopens_its_notebook_on_the_first_note(window: MainWindow) -> None:
    repo = _repo(window)
    book = repo.create_notebook("Computer")
    first = _long_note(window, book.id, "Chapter 4")
    second = _long_note(window, book.id, "Chapter 5")
    window.open_notebook(book.id, second)
    window.open_settings()
    repo.delete_note(second)
    window.leave_settings()
    reader = window.reader
    assert reader is not None and window.current_page() is reader
    assert reader.notebook_id == book.id and reader.note_id == first


def test_a_deleted_notebook_leads_to_the_notebooks_screen(window: MainWindow) -> None:
    repo = _repo(window)
    book = repo.create_notebook("Computer")
    window.open_notebook(book.id, _long_note(window, book.id, "Chapter 4"))
    window.open_settings()
    repo.delete_notebook(book.id)
    window.leave_settings()
    assert window.current_page() is window.notebooks_screen
    rail = window.side_rail
    assert rail is not None and rail.button(NOTEBOOKS).isChecked()


def test_an_empty_notebook_comes_back_empty(window: MainWindow) -> None:
    book = _repo(window).create_notebook("Biology")
    window.open_notebook(book.id)
    reader = window.reader
    assert reader is not None
    reader.leave_edit_mode()  # the untouched "Untitled note" opened at once goes
    assert reader.is_empty()
    window.open_settings()
    window.leave_settings()
    assert window.current_page() is reader and reader.is_empty()
    assert reader.notebook_id == book.id


# Back to Notebooks and Import


def test_settings_from_notebooks_goes_back_to_notebooks(window: MainWindow) -> None:
    window.open_settings()
    assert window.settings_return is not None
    window.leave_settings()
    assert window.current_page() is window.notebooks_screen
    assert window.settings_return is None


def test_settings_from_import_goes_back_to_import_as_it_was(window: MainWindow) -> None:
    repo = _repo(window)
    repo.create_notebook("Other")
    book = repo.create_notebook("Computer")
    window.open_notebook(book.id, _long_note(window, book.id, "Chapter 4"))
    reader = window.reader
    screen = window.import_screen
    assert reader is not None and screen is not None
    reader.import_action.trigger()
    assert window.current_page() is screen
    window.open_settings()
    assert _settings(window).close_button.toolTip().startswith(BACK_TO_IMPORT)
    window.leave_settings()
    assert window.current_page() is screen
    assert screen.target_notebook == book.id and screen.target_label.text() == "Computer"
    QTest.mouseClick(screen.back_button, Qt.MouseButton.LeftButton)  # its own Back stays
    assert window.current_page() is reader


# The four ways out


def test_the_close_button_esc_and_the_keys_each_leave_settings(
    qtbot: QtBot, window: MainWindow
) -> None:
    _press_settings_key(window)  # opens it from Notebooks
    settings = _settings(window)
    rail = window.side_rail
    assert rail is not None and rail.button(SETTINGS).isChecked()
    _press_settings_key(window)  # and closes it again
    assert window.current_page() is window.notebooks_screen

    window.open_settings()
    QTest.mouseClick(settings.close_button, Qt.MouseButton.LeftButton)
    assert window.current_page() is window.notebooks_screen

    window.open_settings()
    focused = settings.focusWidget()
    assert focused is not None and settings.isAncestorOf(focused)
    QTest.keyClick(focused, Qt.Key.Key_Escape)
    assert window.current_page() is window.notebooks_screen


def test_esc_used_inside_settings_stays(qtbot: QtBot, window: MainWindow) -> None:
    window.open_settings()
    settings = _settings(window)
    settings.show_category("shortcuts")
    recorder = settings.record_shortcut("edit")
    recorder.setFocus()
    QTest.keyClick(recorder, Qt.Key.Key_Escape)  # stops recording
    assert window.current_page() is settings
    popup = settings.ask_reset()
    assert popup is not None
    QTest.keyClick(settings, Qt.Key.Key_Escape)  # the pop-up keeps it
    assert window.current_page() is settings
    popup.reject()


def test_the_settings_key_waits_for_a_popup(window: MainWindow) -> None:
    window.open_settings()
    settings = _settings(window)
    popup = settings.ask_reset()
    assert popup is not None
    _press_settings_key(window)
    assert window.current_page() is settings
    popup.reject()


def test_recorded_keys_open_settings_and_show_in_the_tips(window: MainWindow) -> None:
    shortcuts.set_custom({"settings": "Ctrl+Alt+P"})
    try:
        rail = window.side_rail
        assert rail is not None
        assert rail.button(SETTINGS).toolTip() == f"Settings ({tip_keys('settings')})"
        assert "Alt" in rail.button(SETTINGS).toolTip() or "⌥" in rail.button(SETTINGS).toolTip()
        QTest.keyClick(window, Qt.Key.Key_P, CTRL | Qt.KeyboardModifier.AltModifier)
        assert isinstance(window.current_page(), SettingsScreen)
    finally:
        shortcuts.set_custom({})


# Highlight and tooltips


def test_tooltips_say_where_leaving_goes(window: MainWindow) -> None:
    rail = window.side_rail
    assert rail is not None
    keys = tip_keys("settings")
    button = rail.button(SETTINGS)
    assert button.toolTip() == f"Settings ({keys})"
    window.open_settings()
    settings = _settings(window)
    assert settings.close_button.toolTip() == f"{BACK_TO_NOTEBOOKS} ({keys})"
    assert button.toolTip() == f"{BACK_TO_NOTEBOOKS} ({keys})"
    window.leave_settings()
    assert button.toolTip() == f"Settings ({keys})"

    book = _repo(window).create_notebook("Computer")
    window.open_notebook(book.id, _long_note(window, book.id, "Chapter 4"))
    window.open_settings()
    assert settings.close_button.toolTip() == f"{BACK_TO_NOTE} ({keys})"
    assert button.toolTip() == f"{BACK_TO_NOTE} ({keys})"
    QTest.mouseClick(rail.button(NOTEBOOKS), Qt.MouseButton.LeftButton)  # another way out
    assert button.toolTip() == f"Settings ({keys})"
    assert window.settings_return is None


def test_the_close_button_sits_at_the_top_right_level_with_the_title(window: MainWindow) -> None:
    window.open_settings()
    settings = _settings(window)
    button = settings.close_button
    assert button.isVisible() and button.property("role") == "iconRound"
    title = next(
        w
        for w in settings.findChildren(QLabel)
        if w.property("role") == "screenTitle" and w.text() == "Settings"
    )
    middle = button.mapTo(settings, button.rect().center()).y()
    title_middle = title.mapTo(settings, title.rect().center()).y()
    assert abs(middle - title_middle) <= 4
    right = button.mapTo(settings, button.rect().topRight()).x()
    assert right > settings.width() - 60


def test_the_settings_shortcut_is_on_the_shortcuts_card(window: MainWindow) -> None:
    item = shortcuts.shortcut("settings")
    assert item.group is Group.GENERAL and item in SHORTCUTS
    assert shortcuts.can_record("settings")
    window.open_settings()
    settings = _settings(window)
    assert "settings" in settings.recorders
    assert "settings" in shortcuts.bound_names(window)


# Closing Getting started


def _guide_id(window: MainWindow) -> int:
    reader = window.reader
    assert reader is not None and reader.notebook_id is not None
    return reader.notebook_id


def test_getting_started_closes_back_to_the_note_it_was_opened_from(
    qtbot: QtBot, window: MainWindow
) -> None:
    book = _repo(window).create_notebook("Computer")
    _long_note(window, book.id, "Chapter 4")
    second = _long_note(window, book.id, "Chapter 5")
    window.open_notebook(book.id, second)
    reader = window.reader
    assert reader is not None
    bar = reader.note_view.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 200, timeout=WAIT_MS)
    qtbot.wait(200)  # the note settles at its place first, as before a student scrolls
    bar.setValue(200)
    reader.save_view_state()
    assert not reader.close_guide_button.isVisible()  # only in Getting started

    window.help_menu.getting_started_action.trigger()
    assert _guide_id(window) != book.id
    button = reader.close_guide_button
    assert button.isVisible() and button.toolTip() == BACK_TO_NOTE
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)

    assert window.current_page() is reader and not reader.is_editing()
    assert reader.notebook_id == book.id and reader.note_id == second
    assert not button.isVisible() and window.guide_return is None
    qtbot.waitUntil(lambda: bar.value() == 200, timeout=WAIT_MS)


def test_getting_started_in_edit_mode_closes_too(window: MainWindow) -> None:
    book = _repo(window).create_notebook("Computer")
    note = _long_note(window, book.id, "Chapter 4")
    window.open_notebook(book.id, note)
    window.open_guide_chapter()  # the editing guide's link
    reader = window.reader
    assert reader is not None and reader.enter_edit_mode()
    reader.close_guide_button.click()
    assert not reader.is_editing() and reader.note_id == note


def test_getting_started_from_notebooks_closes_back_to_notebooks(window: MainWindow) -> None:
    window.help_menu.getting_started_action.trigger()
    reader = window.reader
    assert reader is not None and reader.close_guide_button.isVisible()
    assert reader.close_guide_button.toolTip() == BACK_TO_NOTEBOOKS
    reader.close_guide_button.click()
    assert window.current_page() is window.notebooks_screen


def test_getting_started_from_settings_closes_back_to_settings_and_its_own_place(
    window: MainWindow,
) -> None:
    book = _repo(window).create_notebook("Computer")
    note = _long_note(window, book.id, "Chapter 4")
    window.open_notebook(book.id, note)
    window.open_settings()
    window.help_menu.getting_started_action.trigger()
    reader = window.reader
    assert reader is not None and window.current_page() is reader
    assert reader.close_guide_button.toolTip() == "Back to Settings"
    reader.close_guide_button.click()
    settings = _settings(window)
    assert settings.close_button.toolTip().startswith(BACK_TO_NOTE)
    window.leave_settings()  # and Settings still goes back to the note
    assert window.current_page() is reader and reader.note_id == note


def test_settings_and_import_from_the_guide_keep_its_close_button(window: MainWindow) -> None:
    book = _repo(window).create_notebook("Computer")
    window.open_notebook(book.id, _long_note(window, book.id, "Chapter 4"))
    window.help_menu.getting_started_action.trigger()
    guide = _guide_id(window)
    reader = window.reader
    screen = window.import_screen
    assert reader is not None and screen is not None
    window.open_settings()
    window.leave_settings()
    assert reader.notebook_id == guide and reader.close_guide_button.isVisible()
    reader.import_action.trigger()
    QTest.mouseClick(screen.back_button, Qt.MouseButton.LeftButton)
    assert reader.notebook_id == guide and reader.close_guide_button.isVisible()
    reader.close_guide_button.click()
    assert reader.notebook_id == book.id


def test_leaving_the_guide_by_the_rail_forgets_where_it_came_from(window: MainWindow) -> None:
    book = _repo(window).create_notebook("Computer")
    window.open_notebook(book.id, _long_note(window, book.id, "Chapter 4"))
    window.help_menu.getting_started_action.trigger()
    rail = window.side_rail
    reader = window.reader
    assert rail is not None and reader is not None
    QTest.mouseClick(rail.button(NOTEBOOKS), Qt.MouseButton.LeftButton)
    assert window.guide_return is None
    window.open_notebook(book.id)
    assert not reader.close_guide_button.isVisible()

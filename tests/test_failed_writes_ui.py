"""Task 9.1: a write that fails says so, and an unexpected error does once. The writes fail for
real: the database refuses them. Real clicks and keys, and where the focus ends up."""

from __future__ import annotations

import sys
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.error_log import ERROR_LOG_NAME, ErrorLog
from notes_helper.ui import error_report
from notes_helper.ui.error_report import ErrorReporter
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.library.tags_popup import RenameTagPopup, TagsPopup
from notes_helper.ui.overlay import (
    ConfirmPopup,
    MessagePopup,
    NamePopup,
    PopupOverlay,
)
from notes_helper.ui.reader.edit_mode import DRAFT_KEPT_TEXT, NO_DRAFT_TEXT
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.side_rail import NOTEBOOKS, WORKSHOP
from notes_helper.ui.theme import DARK
from test_graph_app_ui import CTRL, PARABOLA, App, Key, click, focused, press, type_in

REFUSED = "readonly"  # in SQLite's message


@pytest.fixture
def app(qtbot: QtBot, qapp: QApplication, tmp_path: Path) -> Iterator[App]:
    apply_theme(qapp, DARK)
    made = App(qtbot, tmp_path)
    yield made
    for overlay in made.window.findChildren(PopupOverlay):
        overlay.popup.reject()
    made.window.close()
    qapp.setStyleSheet("")


@contextmanager
def no_writes(app: App) -> Iterator[None]:
    app.repo._conn.execute("PRAGMA query_only = 1")
    try:
        yield
    finally:
        app.repo._conn.execute("PRAGMA query_only = 0")


def on_top(app: App) -> object:
    overlays = [o for o in app.window.findChildren(PopupOverlay) if not o._closing]
    return overlays[-1].popup if overlays else None


def told(app: App, back_to: QWidget | None = None) -> None:
    """The shared message is on top, with the focus; Enter closes it, and the focus is back."""
    message = on_top(app)
    assert isinstance(message, MessagePopup) and REFUSED in message.message_label.text()
    assert focused() is message.confirm_button
    press(Key.Key_Return)
    app.qtbot.waitUntil(lambda: on_top(app) is not message)
    if back_to is not None:
        app.qtbot.waitUntil(lambda: focused() is back_to or back_to.isAncestorOf(focused()))
        assert focused().isVisible()


def home(app: App) -> NotebooksScreen:
    rail = app.window.side_rail
    assert rail is not None
    click(rail.button(NOTEBOOKS))
    page = app.window.current_page()
    assert isinstance(page, NotebooksScreen)
    return page


# Notebooks


def test_creating_renaming_and_bookmarking_a_notebook(app: App) -> None:
    screen = home(app)
    card = screen.card(app.book)
    assert card is not None
    card.setFocus()
    press(Key.Key_N, CTRL)
    assert isinstance(app.popup(), NamePopup)
    type_in("Physics")
    with no_writes(app):
        press(Key.Key_Return)
        told(app, screen)
        assert len(app.repo.list_notebooks()) == 1 and app.window.current_page() is screen
        app.closed()
        screen.rename(app.book)
        type_in("Algebra")
        press(Key.Key_Return)
        told(app, screen)
        app.closed()
        screen.toggle_bookmark(app.book)
        told(app, screen)
        app.closed()
    (book,) = app.repo.list_notebooks()
    assert book.name == "Calculus" and not book.pinned
    screen.toggle_bookmark(app.book)  # it works again
    assert app.repo.list_notebooks()[0].pinned and on_top(app) is None


def test_renaming_the_notebook_in_the_reader(app: App) -> None:
    app.open_note()
    assert app.reader.note_list.start_notebook_rename()
    type_in("Algebra")
    with no_writes(app):
        press(Key.Key_Return)
        told(app, app.reader)
        app.closed()
    assert focused() is app.reader.title_label
    assert app.reader.title_label.full_text == "Calculus"


def test_a_notebook_and_a_note_that_cannot_be_deleted_stay(app: App) -> None:
    app.open_note()
    with no_writes(app):
        ask = app.reader.note_list.delete_note(app.note)
        assert isinstance(ask, ConfirmPopup)
        click(ask.confirm_button)
        told(app, app.reader)
        assert app.reader.note_id == app.note and app.reader.note_view.rows()
        app.closed()
        screen = home(app)
        ask = screen.delete(app.book)
        assert isinstance(ask, ConfirmPopup)
        click(ask.confirm_button)
        told(app, screen)
    assert screen.card(app.book) is not None and app.repo.get_note(app.note) is not None


# Tags


def test_tags(app: App) -> None:
    tag = app.repo.create_tag("Exam", "tag_blue")
    screen = home(app)
    popup = screen.edit_tags(app.book)
    assert isinstance(popup, TagsPopup)
    row = popup.rows[0]
    with no_writes(app):
        click(row)
        told(app, popup)
        assert not row.isChecked()  # as stored
        popup.recolour(tag.id, "tag_red")
        told(app, popup)
        popup.field.setFocus()
        type_in("Sem 2")
        press(Key.Key_Return)
        told(app, popup)
        assert popup.field.text() == "Sem 2"  # to try again
        popup.field.clear()
        rename = popup.rename(tag.id)
        assert isinstance(rename, RenameTagPopup)
        type_in("Test")
        press(Key.Key_Return)
        told(app, rename)
        assert on_top(app) is rename  # still open
        rename.reject()
        ask = popup.delete(tag.id)
        assert isinstance(ask, ConfirmPopup)
        click(ask.confirm_button)
        told(app, popup)
    assert app.repo.list_tags() == [tag] and app.repo.notebook_tags(app.book) == []


def test_no_new_tag_is_left_if_it_cannot_go_on_the_notebook(app: App) -> None:
    screen = home(app)
    popup = screen.edit_tags(app.book)
    assert popup is not None
    app.repo._conn.execute(
        "CREATE TEMP TRIGGER full BEFORE INSERT ON notebook_tags"
        " BEGIN SELECT RAISE(ABORT, 'the disk is readonly'); END"
    )
    type_in("Sem 2")
    press(Key.Key_Return)
    told(app, popup)
    assert app.repo.list_tags() == []


# Saved graphs


def test_saved_graphs_in_the_workshop(app: App) -> None:
    app.open_note()
    page = app.open_sketcher()
    app.to_lines()
    type_in("y = x^2")
    page.keep()  # the plane itself is written on a timer
    with no_writes(app):
        click(page.save_button)
        press(Key.Key_Return)
        told(app, app.shop)
        app.closed()
    assert app.repo.list_saved_graphs() == [] and page.save_button.isEnabled()
    click(page.save_button)
    press(Key.Key_Return)
    app.closed()
    (saved,) = app.repo.list_saved_graphs()
    app.to_lines()
    type_in(" + 1")
    page.keep()
    with no_writes(app):
        press(Key.Key_S, CTRL)
        told(app, app.shop)
        app.closed()
        page.rename()
        type_in("Bowl")
        press(Key.Key_Return)
        told(app, app.shop)
        app.closed()
    assert app.repo.list_saved_graphs() == [saved] and page.save_button.isEnabled()


def test_the_list_of_saved_graphs(app: App) -> None:
    app.repo.add_saved_graph("Parabola", PARABOLA.to_json())
    app.open_note()
    page = app.open_sketcher()
    page.keep()
    click(page.saved_button)
    popup = app.saved_popup()
    with no_writes(app):
        press(Key.Key_Delete)
        told(app, popup)
        assert len(popup.cards) == 1 and not popup.undo_button.isVisible()
        press(Key.Key_F2)
        type_in("Bowl")
        press(Key.Key_Return)
        told(app, popup)
    assert [g.name for g in app.repo.list_saved_graphs()] == ["Parabola"]
    popup.cards[0].setFocus()
    press(Key.Key_Delete)
    assert popup.cards == [] and popup.undo_button.isVisible()
    with no_writes(app):
        click(popup.undo_button)
        told(app, popup)
        assert popup.undo_button.isVisible()  # to try again
    click(popup.undo_button)
    assert [g.name for g in app.repo.list_saved_graphs()] == ["Parabola"]


def test_saving_a_graph_from_a_note(app: App) -> None:
    app.insert()
    row = app.on_graph()
    popup = app.reader.drawings.save_graph_copy(row.node_id)
    assert popup is not None
    with no_writes(app):
        press(Key.Key_Return)
        told(app, app.reader)
        app.closed()
    opened = app.reader.drawings.edit_graph(row.node_id)
    assert opened is not None
    with no_writes(app):
        click(opened.save_button)
        press(Key.Key_Return)
        told(app, opened)
        assert opened.saved_label.text() == ""
    assert app.repo.list_saved_graphs() == []


# The note: restoring a version, and the timed draft


def test_a_restore_that_fails_says_so_and_changes_nothing(app: App) -> None:
    app.open_note()
    reader = app.reader
    click(reader.edit_button)
    assert reader.note_view.edit(app.lines[0])
    type_in("New ")
    press(Key.Key_S, CTRL)
    old = app.repo.list_versions(app.note)[-1]
    reader.versions.set_history_open(True)
    versions = reader.history_panel.list
    versions.setFocus()
    versions.setCurrentRow(versions.count() - 1)
    assert reader.versions.viewing_version() == old.id
    before = app.repo.load_tree(app.note)
    with no_writes(app):
        click(reader.history_panel.restore_button)
        assert reader.save_banner.isVisible() and REFUSED in reader.save_banner.label.text()
        assert focused().isVisible() and len(app.repo.list_versions(app.note)) == 2
        assert app.repo.load_tree(app.note) == before
    click(reader.history_panel.restore_button)
    assert not reader.save_banner.isVisible()
    assert len(app.repo.list_versions(app.note)) == 3


def test_undo_is_still_there_after_a_restore_that_failed(app: App) -> None:
    app.open_note()
    reader = app.reader
    click(reader.edit_button)
    assert reader.note_view.edit(app.lines[0])
    type_in("New ")
    press(Key.Key_S, CTRL)
    with no_writes(app):
        assert not reader.versions.restore_version(app.repo.list_versions(app.note)[-1].id)
    assert reader.save_banner.isVisible()
    click(reader.edit_button)
    assert not reader.save_banner.isVisible()  # it was about reading
    assert reader.editor is not None and reader.editor.can_undo


def _type_in_note(app: App) -> None:
    app.open_note()
    click(app.reader.edit_button)
    assert app.reader.note_view.edit(app.lines[0])
    type_in("New ")


def test_a_timed_draft_that_fails_is_told_once(app: App) -> None:
    _type_in_note(app)
    reader = app.reader
    editor, banner = reader.editor, reader.save_banner
    assert editor is not None
    here = focused()
    with no_writes(app):
        editor._autosave.start(1)  # as after a pause in the typing
        app.qtbot.waitUntil(banner.isVisible)
        assert REFUSED in banner.label.text() and focused() is here
        click(banner.dismiss_button)
        type_in("x")
        editor._autosave.start(1)
        app.qtbot.waitUntil(lambda: not editor._autosave.isActive())
        QTest.qWait(50)
        assert not banner.isVisible() and focused() is here  # told once
    editor.keep_draft()  # works again: the next failure is news
    assert app.repo.load_draft(app.note) is not None
    with no_writes(app):
        editor.keep_draft()
        assert banner.isVisible()
    editor.keep_draft()
    assert not banner.isVisible()
    press(Key.Key_S, CTRL)
    assert not reader.is_editing() and not banner.isVisible()


def test_a_note_that_could_not_be_saved_says_whether_its_draft_is_kept(app: App) -> None:
    _type_in_note(app)
    reader = app.reader
    app.repo._conn.execute(
        "CREATE TEMP TRIGGER full BEFORE INSERT ON note_versions"
        " BEGIN SELECT RAISE(ABORT, 'full'); END"
    )
    press(Key.Key_S, CTRL)
    editor = reader.editor
    assert editor is not None and DRAFT_KEPT_TEXT in reader.editing.save_problem
    with no_writes(app):
        editor.keep_draft()
        assert (
            NO_DRAFT_TEXT in reader.editing.save_problem
            and DRAFT_KEPT_TEXT not in reader.editing.save_problem
        )
        assert NO_DRAFT_TEXT in reader.save_banner.label.text()
    editor.keep_draft()
    assert DRAFT_KEPT_TEXT in reader.save_banner.label.text()
    assert NO_DRAFT_TEXT not in reader.editing.save_problem


def test_going_to_the_workshop_works_without_a_draft(app: App) -> None:
    _type_in_note(app)
    rail = app.window.side_rail
    assert rail is not None
    with no_writes(app):
        click(rail.button(WORKSHOP))
        assert app.window.current_page() is app.shop
    assert app.window.reader is not None and app.window.reader.save_banner.isVisibleTo(
        app.window.reader
    )


# An unexpected error


@pytest.fixture
def reporter(app: App, monkeypatch: pytest.MonkeyPatch) -> Iterator[ErrorReporter]:
    monkeypatch.setattr(sys, "excepthook", lambda *_: None)  # not pytest-qt's: we mean it
    monkeypatch.setattr(threading, "excepthook", lambda *_: None)
    made = ErrorReporter(ErrorLog(app.folder / ERROR_LOG_NAME, "1.4.0"))
    made.window = app.window
    made.install()
    yield made
    made.uninstall()


def _log(app: App) -> str:
    path = app.folder / ERROR_LOG_NAME
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def test_an_error_in_a_button_is_written_down_and_told_once(
    app: App, reporter: ErrorReporter
) -> None:
    app.open_note()
    button = QPushButton("Break", app.window)
    button.move(300, 5)
    button.show()
    numbers = iter(range(1, 10))

    def fail() -> None:
        raise RuntimeError(f"broken {next(numbers)}")

    button.clicked.connect(fail)
    click(button)
    app.qtbot.waitUntil(lambda: on_top(app) is not None)
    message = on_top(app)
    assert isinstance(message, MessagePopup)
    assert message.message_label.text() == error_report.TEXT
    assert "RuntimeError: broken 1" in _log(app) and "in fail" in _log(app)
    press(Key.Key_Return)
    app.closed()
    assert focused() is button
    click(button)
    QTest.qWait(50)
    assert on_top(app) is None and "broken 2" in _log(app)


def test_an_error_in_a_thread_is_written_down_and_told(app: App, reporter: ErrorReporter) -> None:
    def fail() -> None:
        raise RuntimeError("broken in a thread")

    thread = threading.Thread(target=fail)
    thread.start()
    thread.join()
    app.qtbot.waitUntil(lambda: on_top(app) is not None)
    assert "broken in a thread" in _log(app) and reporter.told


def test_an_error_before_the_window_shows_is_written_down(
    app: App, reporter: ErrorReporter
) -> None:
    reporter.window = None
    sys.excepthook(RuntimeError, RuntimeError("early"), None)
    sys.excepthook(KeyboardInterrupt, KeyboardInterrupt(), None)
    QTest.qWait(20)
    assert "early" in _log(app) and "KeyboardInterrupt" not in _log(app)
    assert not reporter.told  # the next one is still told


def test_about_says_where_the_log_is(app: App) -> None:
    app.window.open_settings()
    page = app.window.current_page()
    assert isinstance(page, SettingsScreen)
    text = page.about.report_row.description_label.text()
    assert str(app.folder / ERROR_LOG_NAME) in text
    assert "never sends" in text and "file names" in text

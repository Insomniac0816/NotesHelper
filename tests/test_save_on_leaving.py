"""Task 8.29: leaving a note saves it, with no Cancel and no Autosave setting.

Real clicks and keys in the main window: every way of leaving a changed note saves it, adds
one version and keeps undo; an unchanged note adds none; "Saved" shows for a moment; and a
save that fails keeps the note in edit mode, says so, and asks before the app closes.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.model import NodeType
from notes_helper.core.tree import Tree
from notes_helper.core.versions import BEFORE_EDIT_NAME
from notes_helper.db import Repository, connect
from notes_helper.db.backup import apply_pending_restore, create_backup, stage_restore
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import CLOSE_UNSAVED_TITLE, MainWindow
from notes_helper.ui.overlay import ConfirmPopup, PopupOverlay
from notes_helper.ui.reader.edit_mode import STOP_EDIT_TEXT
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.side_rail import NOTEBOOKS, SETTINGS, WORKSHOP
from notes_helper.ui.theme import DARK

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
Key = Qt.Key
ERROR = "the disk is full"

LEAVES = (
    "another note",
    "new note",
    "import",
    "notebooks",
    "settings",
    "settings key",
    "search all notes",
    "getting started",
    "workshop, then notebooks",
    "dropped PDF",
)
DONE = ("done", "ctrl+s", "ctrl+e")


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


@dataclass
class App:
    window: MainWindow
    repo: Repository
    folder: Path
    book: int
    note: int
    line: int
    other: int  # the notebook's second note

    @property
    def reader(self) -> ReaderScreen:
        assert self.window.reader is not None
        return self.window.reader

    def stored(self, node_id: int | None = None) -> str:
        node = self.repo.get_node(node_id or self.line)
        assert node is not None
        return node.content

    def tree(self) -> Tree:
        return Tree.from_forest(self.repo.load_tree(self.note))

    def version_names(self) -> list[str | None]:
        return [v.name for v in self.repo.list_versions(self.note)]

    def edit(self, text: str = "X") -> None:
        """Start editing with the pencil and type ``text`` at the end of the line."""
        if not self.reader.is_editing():
            click(self.reader.edit_button)
        assert self.reader.note_view.edit(self.line)
        press(Key.Key_End)
        QTest.keyClicks(focused(), text)

    def rail(self, key: str) -> None:
        assert self.window.side_rail is not None
        click(self.window.side_rail.button(key))

    def leave(self, how: str) -> None:
        reader = self.reader
        if how == "another note":
            click(reader.sidebar.note_entries()[self.other])
        elif how == "new note":
            reader.new_note_action.trigger()
        elif how == "import":
            reader.import_action.trigger()
        elif how == "notebooks":
            self.rail(NOTEBOOKS)
        elif how == "settings":
            self.rail(SETTINGS)
        elif how == "settings key":
            press(Key.Key_Comma, CTRL)
        elif how == "search all notes":
            press(Key.Key_F, CTRL | SHIFT)
        elif how == "getting started":
            self.window.help_menu.getting_started_action.trigger()
        elif how == "workshop, then notebooks":
            self.rail(WORKSHOP)
            assert reader.is_editing()  # only put aside
            self.rail(NOTEBOOKS)
        elif how == "dropped PDF":
            self.window.show_import(self.book)
        elif how == "done":
            click(reader.edit_button)
        elif how == "ctrl+s":
            press(Key.Key_S, CTRL)
        else:
            assert how == "ctrl+e"
            press(Key.Key_E, CTRL)

    def fail_saves(self) -> None:
        """No version can be written from now on, so no save can be; a draft still can."""
        self.repo._conn.execute(
            "CREATE TEMP TRIGGER full BEFORE INSERT ON note_versions"
            f" BEGIN SELECT RAISE(ABORT, '{ERROR}'); END"
        )

    def repair(self) -> None:
        self.repo._conn.execute("DROP TRIGGER full")

    def popup(self) -> ConfirmPopup:
        (overlay,) = [o for o in self.window.findChildren(PopupOverlay) if not o._closing]
        assert isinstance(overlay.popup, ConfirmPopup)
        return overlay.popup


def click(widget: QWidget) -> None:
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, LEFT)


def focused() -> QWidget:
    focus = QApplication.focusWidget()
    assert focus is not None
    return focus


def press(key: Qt.Key, mods: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:
    QTest.keyClick(focused(), key, mods)


def in_note(app: App) -> bool:
    view = app.reader.note_view
    return focused() is view or view.isAncestorOf(focused())


def open_window(qtbot: QtBot, folder: Path, repo: Repository) -> MainWindow:
    settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
    window = MainWindow(
        ImportScreen(repo, folder / "library.db", folder),
        notebooks_screen=NotebooksScreen(repo, folder, settings=settings),
    )
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    window.activateWindow()
    qtbot.waitUntil(window.isActiveWindow)
    return window


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    repo = Repository(connect(tmp_path / "library.db"))
    book = repo.create_notebook("Biology")
    ids = []
    for title in ("Cells", "Genes"):
        note = repo.create_note(book.id, title)
        chapter = repo.add_node(note.id, NodeType.CHAPTER, title)
        lines = [
            repo.add_node(note.id, NodeType.LINE, f"{title} {n}", parent_id=chapter.id).id
            for n in range(4)
        ]
        ids.append((note.id, lines[1]))
    window = open_window(qtbot, tmp_path, repo)
    window.open_notebook(book.id, ids[0][0])
    return App(window, repo, tmp_path, book.id, ids[0][0], ids[0][1], ids[1][0])


# Leaving saves


@pytest.mark.parametrize("how", [*DONE, *LEAVES])
def test_every_way_of_leaving_saves_once_and_keeps_undo(app: App, how: str) -> None:
    before = app.tree()
    app.edit()
    app.leave(how)
    assert app.stored() == "Cells 1X"
    assert app.version_names() == [None, BEFORE_EDIT_NAME]
    assert app.repo.load_draft(app.note) is None

    # Back to it: a note to read, and undo goes back past the save.
    if how in ("import", "dropped PDF"):
        press(Key.Key_Escape)  # the import pop-up is over the note (task 9.29)
    app.window.open_notebook(app.book, app.note)
    assert app.reader.note_id == app.note and not app.reader.is_editing()
    click(app.reader.edit_button)
    assert app.reader.undo_button.isEnabled()
    press(Key.Key_Z, CTRL)
    app.leave("done")
    assert app.tree() == before


def test_closing_the_app_saves(app: App) -> None:
    app.edit()
    assert app.window.close()
    assert app.stored() == "Cells 1X"
    assert app.version_names() == [None, BEFORE_EDIT_NAME]
    assert app.repo.load_draft(app.note) is None


def test_closing_the_app_from_the_workshop_saves_the_edit_behind_it(app: App) -> None:
    app.edit()
    app.rail(WORKSHOP)
    assert app.window.close()
    assert app.stored() == "Cells 1X"


@pytest.mark.parametrize("how", DONE)
def test_done_leaves_the_focus_on_the_row_that_was_edited(app: App, how: str) -> None:
    app.edit()
    press(Key.Key_Return)  # a new row, which gets its stored id on saving
    QTest.keyClicks(focused(), "Added")
    app.leave(how)
    row = app.reader.note_view.current_row
    assert row is not None and row.text == "Added" and row.node_id > 0
    assert focused() is row


@pytest.mark.parametrize("how", [*DONE, *LEAVES])
def test_leaving_an_unchanged_note_saves_nothing(app: App, how: str) -> None:
    click(app.reader.edit_button)
    app.leave(how)
    assert app.version_names() == [] and app.repo.load_draft(app.note) is None
    assert not app.reader.editing.says_saved()


def test_an_edit_undone_before_leaving_saves_nothing(app: App) -> None:
    app.edit()
    press(Key.Key_Z, CTRL)
    app.leave("another note")
    assert app.version_names() == []


def test_undo_gives_the_note_back_after_reading_and_opening_another_note(app: App) -> None:
    before = app.tree()
    app.edit(" more")
    press(Key.Key_Return)  # and a new row
    QTest.keyClicks(focused(), "Added")
    app.leave("done")
    app.leave("another note")
    click(app.reader.sidebar.note_entries()[app.note])
    click(app.reader.edit_button)
    while app.reader.undo_button.isEnabled():
        press(Key.Key_Z, CTRL)
    app.leave("another note")
    assert app.tree() == before


def test_a_rename_is_saved_on_leaving_and_shows_in_the_sidebar(app: App) -> None:
    click(app.reader.edit_button)
    assert app.reader.note_list.rename_note("Cell theory")
    app.leave("another note")
    assert app.reader.sidebar.entry_texts() == ["Cell theory", "Genes"]
    click(app.reader.sidebar.note_entries()[app.note])
    assert app.reader.note is not None and app.reader.note.title == "Cell theory"
    click(app.reader.edit_button)
    assert app.reader.undo_button.isEnabled()  # the history knows the new title


def test_new_rows_have_their_stored_ids_back_from_settings(app: App) -> None:
    app.edit()
    press(Key.Key_Return)
    QTest.keyClicks(focused(), "Added")
    app.leave("settings")
    app.window.leave_settings()
    reader = app.reader
    assert not reader.is_editing()
    assert "Added" in [row.text for row in reader.note_view.rows()]
    assert all(row.node_id > 0 for row in reader.note_view.rows())
    assert in_note(app)


# The original version


def test_the_original_can_be_restored(app: App) -> None:
    before = app.tree()
    app.edit()
    app.leave("done")
    app.edit("Y")
    app.leave("done")
    original = app.repo.list_versions(app.note)[-1]
    assert original.name == BEFORE_EDIT_NAME and app.version_names().count(BEFORE_EDIT_NAME) == 1
    assert app.reader.versions.restore_version(original.id)
    assert app.tree() == before


def test_the_original_outlives_the_smallest_cap(app: App) -> None:
    app.reader.prefs.set(store.HISTORY_MOST, 20)  # the fewest Settings offers
    app.edit()
    app.leave("done")
    for _ in range(25):
        app.repo.add_version(app.note)
    app.edit()
    app.leave("done")
    assert app.version_names() == [None] * 20 + [BEFORE_EDIT_NAME]


# "Saved"


def test_saved_shows_for_a_moment_and_leaves_the_focus_alone(qtbot: QtBot, app: App) -> None:
    button = app.reader.edit_button
    width = button.width()
    app.edit()
    app.leave("done")
    assert app.reader.editing.says_saved() and button.text() == "Saved"
    assert button.isEnabled() and button.accessibleName() == "Edit this note"
    assert in_note(app)
    focus = focused()
    qtbot.waitUntil(lambda: not app.reader.editing.says_saved(), timeout=5_000)
    assert focused() is focus and button.text() == "Edit" and button.width() == width


def test_saved_still_starts_an_edit(app: App) -> None:
    app.edit()
    app.leave("done")
    assert app.reader.editing.says_saved()
    click(app.reader.edit_button)
    assert app.reader.is_editing() and app.reader.edit_button.text() == "Done"
    assert in_note(app)


def test_saved_never_covers_done_on_a_new_note(app: App) -> None:
    app.edit()
    app.leave("new note")  # saves the note, and the new one opens in edit mode at once
    assert app.stored() == "Cells 1X"
    assert app.reader.is_editing() and app.reader.edit_button.text() == "Done"


def test_saved_shows_in_the_next_notes_header(app: App) -> None:
    app.edit()
    app.leave("another note")
    assert app.reader.note_id == app.other and app.reader.editing.says_saved()


def test_the_check_is_called_done(app: App) -> None:
    button = app.reader.edit_button
    click(button)
    assert button.accessibleName() == STOP_EDIT_TEXT == "Done"
    assert button.toolTip().startswith("Done (")
    click(button)
    assert button.accessibleName() == "Edit this note"


# A save that fails


@pytest.mark.parametrize("how", [*DONE, *LEAVES])
def test_a_failed_save_stays_in_the_note_and_says_so(app: App, how: str) -> None:
    app.edit()
    app.fail_saves()
    app.leave(how)
    reader = app.reader
    assert app.window.current_page() is reader and reader.note_id == app.note
    assert app.window.side_rail is not None
    assert app.window.side_rail.current() == NOTEBOOKS
    assert reader.is_editing() and in_note(app)
    message = reader.save_banner.label.text()
    assert reader.save_banner.isVisible() and ERROR in message and "try again" in message
    assert not reader.editing.says_saved()
    assert app.stored() == "Cells 1" and app.version_names() == []  # nothing half stored
    assert app.repo.load_draft(app.note) is not None

    # Straight on with typing, and undo is as it was. Then it can be saved after all.
    app.edit("Y")
    press(Key.Key_Z, CTRL)
    app.repair()
    app.leave("done")
    assert app.stored() == "Cells 1X" and app.version_names() == [None, BEFORE_EDIT_NAME]
    assert not reader.save_banner.isVisible() and app.repo.load_draft(app.note) is None


def test_a_failed_save_right_after_a_good_one_takes_saved_away(app: App) -> None:
    app.edit()
    app.leave("done")
    assert app.reader.editing.says_saved()
    app.edit("Y")
    app.fail_saves()
    app.leave("done")
    assert app.reader.save_banner.isVisible() and not app.reader.editing.says_saved()


def test_the_message_stays_until_it_is_closed(qtbot: QtBot, app: App) -> None:
    app.edit()
    app.fail_saves()
    app.leave("done")
    banner = app.reader.save_banner
    QTest.keyClicks(focused(), "Z")
    qtbot.wait(300)
    assert banner.isVisible()
    focus = focused()
    click(banner.dismiss_button)
    qtbot.waitUntil(lambda: not banner.isVisible())
    assert app.reader.is_editing() and focused() is focus


def test_the_message_says_when_not_even_a_draft_is_kept(app: App) -> None:
    app.edit()
    app.fail_saves()
    app.repo._conn.execute(
        "CREATE TEMP TRIGGER no_draft BEFORE INSERT ON note_drafts"
        f" BEGIN SELECT RAISE(ABORT, '{ERROR}'); END"
    )
    app.leave("done")
    assert "only in this window" in app.reader.save_banner.label.text()
    assert app.reader.is_editing() and app.repo.load_draft(app.note) is None


@pytest.mark.parametrize("behind_workshop", [False, True])
def test_closing_asks_when_the_note_cannot_be_saved(
    qtbot: QtBot, app: App, behind_workshop: bool
) -> None:
    app.edit()
    if behind_workshop:
        app.rail(WORKSHOP)
    app.fail_saves()
    assert not app.window.close()
    popup = app.popup()
    assert popup.objectName() == "closeUnsavedPopup" and CLOSE_UNSAVED_TITLE
    message = popup.message_label.text()
    assert ERROR in message and "draft" in message and "try again" not in message
    assert focused() is popup.cancel_button
    click(popup.cancel_button)  # Keep editing
    qtbot.waitUntil(lambda: not app.window.findChildren(PopupOverlay))
    assert app.window.isVisible() and app.window.current_page() is app.reader
    assert app.reader.is_editing() and in_note(app)

    assert not app.window.close()
    click(app.popup().confirm_button)  # Close anyway
    assert not app.window.isVisible()
    assert app.stored() == "Cells 1"
    draft = app.repo.load_draft(app.note)  # and the note opens on it next time
    assert draft is not None and "Cells 1X" in [n.content for n in draft.nodes]


# The old setting


def test_an_old_autosave_setting_is_ignored(qtbot: QtBot, app: App) -> None:
    app.window.close()
    raw = QSettings(str(app.folder / "settings.ini"), QSettings.Format.IniFormat)
    raw.setValue("editor/autosave", False)  # it used to drop the edits on leaving
    raw.sync()
    app.window = open_window(qtbot, app.folder, app.repo)
    app.window.open_notebook(app.book, app.note)
    app.edit()
    app.leave("notebooks")
    assert app.stored() == "Cells 1X"
    app.rail(SETTINGS)
    assert app.window.settings_screen is not None
    assert "editor/autosave" not in app.window.settings_screen.kit.controls


def test_an_old_backup_with_the_setting_still_opens(qtbot: QtBot, app: App, tmp_path: Path) -> None:
    app.window.close()
    (app.folder / "settings.ini").write_text("[editor]\nautosave=false\n", encoding="utf-8")
    made = create_backup(app.folder, tmp_path / "old.zip")
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    stage_restore(made, fresh)
    result = apply_pending_restore(fresh)
    assert result is not None and result.restored is not None
    assert "autosave" in (fresh / "settings.ini").read_text(encoding="utf-8")
    app.repo = Repository(connect(fresh / "library.db"))
    app.window = open_window(qtbot, fresh, app.repo)
    app.window.open_notebook(app.book, app.note)
    app.edit()
    app.leave("notebooks")
    assert app.stored() == "Cells 1X" and app.version_names() == [None, BEFORE_EDIT_NAME]

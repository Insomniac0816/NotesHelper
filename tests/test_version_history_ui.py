"""Version history in the reader (task 6.1).

Checks: Save adds a version and autosave does not; the History panel lists versions newest
first; choosing one shows it read-only (Edit disabled, back with "Current note"); restoring
adds a new version without losing any; Restore is unavailable in edit mode; a version can
be named.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.versions import BEFORE_EDIT_NAME, NoteVersion
from notes_helper.db import Repository, connect
from notes_helper.ui.reader.history_panel import (
    CURRENT_TEXT,
    EDITING_TEXT,
    item_text,
    when_text,
)
from notes_helper.ui.theme import DARK
from test_reader_screen import Setup, _lecture, _open, _reader

CACHE = "Cache is another form of internal memory"


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Setup:
    repo = Repository(connect(tmp_path / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    return Setup(repo, tmp_path, settings, _reader(qtbot, repo, tmp_path, settings))


def _start(setup: Setup) -> dict[str, int]:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup, ids)
    return ids


def _save_renamed(setup: Setup, title: str) -> None:
    reader = setup.reader
    assert reader.enter_edit_mode()
    assert reader.note_list.rename_note(title)
    assert reader.save_edits()


def _shown(setup: Setup) -> list[str]:
    return [row.text for row in setup.reader.note_view.rows()]


def _versions(setup: Setup, note_id: int) -> list[NoteVersion]:
    return setup.repo.list_versions(note_id)


def test_save_adds_a_version_and_autosave_does_not(qtbot: QtBot, setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    assert reader.enter_edit_mode()
    assert reader.note_list.rename_note("Memory systems")
    editor = reader.editor
    assert editor is not None
    editor.autosave_now()
    assert setup.repo.load_draft(ids["note"]) is not None
    assert _versions(setup, ids["note"]) == []
    assert reader.save_edits()
    version, original = _versions(setup, ids["note"])
    assert version.title == "Memory systems" and version.name is None
    assert original.name == BEFORE_EDIT_NAME  # it had no version yet (task 8.29)


def test_the_panel_lists_versions_newest_first(setup: Setup) -> None:
    ids = _start(setup)
    _save_renamed(setup, "First")
    _save_renamed(setup, "Second")
    reader = setup.reader
    assert reader.history_action.isEnabled()
    reader.history_action.trigger()
    assert reader.versions.is_history_open() and reader.history_action.isChecked()
    panel = reader.history_panel
    texts = [panel.list.item(row).text() for row in range(panel.list.count())]
    newest, older, original = _versions(setup, ids["note"])
    assert (newest.title, older.title) == ("Second", "First")
    assert texts == [CURRENT_TEXT, item_text(newest), item_text(older), item_text(original)]
    assert not panel.restore_button.isVisible()  # nothing chosen: the note as it is


def test_a_version_opens_read_only(setup: Setup) -> None:
    ids = _start(setup)
    setup.repo.add_version(ids["note"])  # as imported
    reader = setup.reader
    setup.repo.delete_node(ids[CACHE])  # changed since, as a Save would
    setup.repo.add_version(ids["note"])
    reader.reload_note()
    reader.versions.set_history_open(True)
    assert CACHE not in _shown(setup)

    panel = reader.history_panel
    panel.list.setFocus()
    panel.list.setCurrentRow(2)  # the oldest version, as imported
    assert reader.versions.viewing_version() == _versions(setup, ids["note"])[1].id
    assert CACHE in _shown(setup)
    assert not reader.edit_button.isEnabled()  # read-only
    assert panel.restore_button.isVisible() and panel.restore_button.isEnabled()

    QTest.keyClick(panel.list, Qt.Key.Key_Home)  # back to "Current note" from the keyboard
    assert reader.versions.viewing_version() is None
    assert CACHE not in _shown(setup)
    assert reader.edit_button.isEnabled()


def test_restoring_adds_a_version_and_loses_none(setup: Setup) -> None:
    ids = _start(setup)
    _save_renamed(setup, "Before")
    _save_renamed(setup, "After")
    reader = setup.reader
    reader.versions.set_history_open(True)
    panel = reader.history_panel
    panel.list.setCurrentRow(2)  # "Before"
    panel.restore_button.click()
    note = setup.repo.get_note(ids["note"])
    assert note is not None and note.title == "Before"
    titles = [v.title for v in _versions(setup, ids["note"])]
    assert titles[:3] == ["Before", "After", "Before"] and len(titles) == 4
    assert reader.versions.viewing_version() is None and reader.versions.is_history_open()
    assert panel.list.count() == 5  # the list follows: the restore is the newest version
    before = _versions(setup, ids["note"])[2]
    assert panel.list.item(1).text().endswith(f"Restored from {when_text(before)}")


def test_restore_is_unavailable_in_edit_mode(setup: Setup) -> None:
    ids = _start(setup)
    _save_renamed(setup, "Saved once")
    reader = setup.reader
    reader.versions.set_history_open(True)
    panel = reader.history_panel
    panel.list.setCurrentRow(1)
    assert reader.versions.viewing_version() is not None
    assert reader.enter_edit_mode()  # editing goes back to the note as it is
    assert reader.versions.viewing_version() is None
    assert not panel.list.isEnabled() and panel.status.text() == EDITING_TEXT
    version = _versions(setup, ids["note"])[0]
    assert not reader.versions.restore_version(version.id)
    assert not reader.versions.view_version(version.id)
    reader.save_edits()
    assert panel.list.isEnabled()


def test_a_version_can_be_named_in_the_panel(setup: Setup) -> None:
    ids = _start(setup)
    _save_renamed(setup, "Saved once")
    reader = setup.reader
    reader.versions.set_history_open(True)
    panel = reader.history_panel
    panel.list.setCurrentRow(1)
    panel.name_field.setText("Before the exam")
    panel.name_field.editingFinished.emit()
    version = _versions(setup, ids["note"])[0]
    assert version.name == "Before the exam"
    assert panel.list.item(1).text().startswith("Before the exam\n")


def test_closing_the_panel_goes_back_to_the_note(setup: Setup) -> None:
    ids = _start(setup)
    setup.repo.add_version(ids["note"])
    setup.repo.delete_node(ids[CACHE])
    reader = setup.reader
    reader.reload_note()
    reader.versions.set_history_open(True)
    reader.history_panel.list.setCurrentRow(1)
    assert CACHE in _shown(setup)
    reader.history_panel.close_button.click()
    assert not reader.versions.is_history_open() and reader.versions.viewing_version() is None
    assert CACHE not in _shown(setup)

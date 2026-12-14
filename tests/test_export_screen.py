"""Exporting a note as Markdown from the reader (task 5.1): the sidebar ⋮ menu opens the
export pop-up, which says colour and size are dropped, asks before replacing a file,
remembers the folder, and exports the note as last saved."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, QStandardPaths
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.model import NodeType, Style
from notes_helper.db import Repository, connect
from notes_helper.db.export import ExportResult
from notes_helper.db.files import note_dir
from notes_helper.ui.overlay import ConfirmPopup, PopupOverlay
from notes_helper.ui.reader.export_popup import (
    DROPPED_TEXT,
    NO_NAME_TEXT,
    ExportPopup,
    exported_message,
)
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.reader.state import EXPORT_FOLDER_SETTING, ReaderState
from notes_helper.ui.theme import DARK

WAIT_MS = 5_000


@dataclass
class Setup:
    repo: Repository
    library: Path
    out: Path
    settings: QSettings
    reader: ReaderScreen
    note_id: int


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Setup:
    library, out = tmp_path / "library", tmp_path / "out"
    out.mkdir()
    library.mkdir()
    repo = Repository(connect(library / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    settings.setValue(EXPORT_FOLDER_SETTING, str(out))
    book = repo.create_notebook("Computer Organization")
    note = repo.create_note(book.id, "Chapter 4: Memory")
    top = repo.add_node(note.id, NodeType.CHAPTER, "Memory", style=Style("large", "red"))
    block = repo.add_node(note.id, NodeType.BLOCK, "Location", parent_id=top.id)
    repo.add_node(note.id, NodeType.LINE, "Internal\nor external", parent_id=block.id)
    picture = note_dir(library, note.id) / "images" / "a.png"
    picture.parent.mkdir(parents=True)
    picture.write_bytes(b"png")
    repo.add_node(
        note.id,
        NodeType.IMAGE,
        "Hierarchy",
        parent_id=top.id,
        image_path=f"notes/{note.id}/images/a.png",
    )
    reader = ReaderScreen(repo, library, settings=settings)
    qtbot.addWidget(reader)
    reader.resize(1200, 800)
    reader.show()
    qtbot.waitExposed(reader)
    assert reader.show_notebook(book.id)
    return Setup(repo, library, out, settings, reader, note.id)


def _from_menu(setup: Setup) -> ExportPopup:
    menu = setup.reader.sidebar.note_entries()[setup.note_id].open_menu()
    assert menu is not None
    menu.buttons["export"].click()
    popup = setup.reader.window().findChild(ExportPopup)
    assert isinstance(popup, ExportPopup)
    return popup


def _wait_closed(qtbot: QtBot, setup: Setup) -> None:
    window = setup.reader.window()
    qtbot.waitUntil(lambda: not window.findChildren(PopupOverlay), timeout=WAIT_MS)


def _confirm(setup: Setup) -> ConfirmPopup:
    popups = [p for p in setup.reader.window().findChildren(ConfirmPopup) if not p.finished]
    assert len(popups) == 1
    return popups[0]


def test_export_from_the_sidebar_menu(qtbot: QtBot, setup: Setup) -> None:
    popup = _from_menu(setup)
    assert popup.name_edit.text() == "Chapter 4 Memory"
    assert popup.folder == setup.out
    assert popup.folder_label.path == str(setup.out)
    assert popup.dropped_label.text() == DROPPED_TEXT
    assert "Colour and text size are not kept" in DROPPED_TEXT
    assert not popup.editing_label.isVisibleTo(popup)
    assert QApplication.focusWidget() is popup.name_edit

    popup.export_button.click()
    target = setup.out / "Chapter 4 Memory.md"
    assert target.read_text(encoding="utf-8") == (
        "# Memory\n"
        "\n"
        "**Location**\n"
        "\n"
        "- Internal\\\n"
        "  or external\n"
        "\n"
        "![Hierarchy](images/chapter-4-memory-a.png)\\\n"
        "*Hierarchy*\n"
    )
    assert (setup.out / "images" / "chapter-4-memory-a.png").read_bytes() == b"png"

    done = _confirm(setup)
    assert "Chapter 4 Memory.md" in done.message_label.text()
    assert "1 picture was copied" in done.message_label.text()
    assert done.confirm_button.text() == "Show in folder"
    done.cancel_button.click()
    _wait_closed(qtbot, setup)


def test_the_folder_is_remembered(qtbot: QtBot, setup: Setup, tmp_path: Path) -> None:
    other = tmp_path / "elsewhere"
    other.mkdir()
    popup = _from_menu(setup)
    popup.folder_chooser = lambda _parent, start: other if start == setup.out else None
    popup.choose_button.click()
    assert popup.folder == other and popup.folder_label.path == str(other)
    assert popup.target == other / "Chapter 4 Memory.md"
    popup.export_button.click()
    assert (other / "Chapter 4 Memory.md").is_file()
    _confirm(setup).cancel_button.click()
    _wait_closed(qtbot, setup)
    assert ReaderState(setup.settings).export_folder() == other
    assert _from_menu(setup).folder == other


def test_cancelling_the_folder_dialog_keeps_the_folder(setup: Setup) -> None:
    popup = _from_menu(setup)
    popup.folder_chooser = lambda _parent, _start: None
    popup.choose_button.click()
    assert popup.folder == setup.out


def test_replacing_a_file_asks_first(qtbot: QtBot, setup: Setup) -> None:
    target = setup.out / "Chapter 4 Memory.md"
    target.write_text("old", encoding="utf-8")
    popup = _from_menu(setup)
    confirm = popup.export()
    assert confirm is not None and "Chapter 4 Memory.md" in confirm.message_label.text()
    confirm.cancel_button.click()
    assert target.read_text(encoding="utf-8") == "old"
    assert not popup.finished

    confirm = popup.export()
    assert confirm is not None
    confirm.confirm_button.click()
    assert target.read_text(encoding="utf-8").startswith("# Memory")
    assert popup.finished
    _confirm(setup).cancel_button.click()
    _wait_closed(qtbot, setup)


def test_a_file_name_is_needed(setup: Setup) -> None:
    popup = _from_menu(setup)
    popup.name_edit.setText("   ")
    popup.export_button.click()
    assert popup.error_label.text() == NO_NAME_TEXT and popup.error_label.isVisibleTo(popup)
    assert not popup.finished and list(setup.out.iterdir()) == []


def test_a_typed_name_is_made_safe(setup: Setup) -> None:
    popup = _from_menu(setup)
    popup.name_edit.setText("Memory: week 4?.md")
    assert popup.target == setup.out / "Memory week 4.md"


def test_a_failed_export_shows_why_and_stays_open(setup: Setup) -> None:
    blocker = setup.out / "not a folder"
    blocker.write_text("x", encoding="utf-8")
    popup = _from_menu(setup)
    popup.folder_chooser = lambda _parent, _start: blocker
    popup.choose_button.click()
    popup.export_button.click()
    assert popup.error_label.isVisibleTo(popup)
    assert popup.error_label.text().startswith("Could not export")
    assert not popup.finished


def test_in_edit_mode_the_saved_note_is_exported(qtbot: QtBot, setup: Setup) -> None:
    reader = setup.reader
    assert reader.enter_edit_mode()
    assert reader.rename_note("Renamed but not saved")
    popup = reader.export_note()
    assert popup is not None
    assert popup.editing_label.isVisibleTo(popup)
    assert popup.name_edit.text() == "Chapter 4 Memory"  # the saved title
    popup.export_button.click()
    assert (setup.out / "Chapter 4 Memory.md").read_text(encoding="utf-8").startswith("# Memory")
    _confirm(setup).cancel_button.click()
    _wait_closed(qtbot, setup)
    assert reader.is_editing()


def test_only_one_popup_at_a_time(setup: Setup) -> None:
    assert setup.reader.export_note() is not None
    assert setup.reader.export_note() is None


def test_the_default_folder_is_documents(tmp_path: Path) -> None:
    documents = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
    state = ReaderState()
    assert state.export_folder() == (Path(documents) if documents else Path.home())
    state.set_export_folder(tmp_path)
    assert state.export_folder() == tmp_path
    state.set_export_folder(tmp_path / "gone")  # a folder deleted since
    assert state.export_folder() != tmp_path / "gone"


def test_exported_message_counts_pictures(tmp_path: Path) -> None:
    md = tmp_path / "Memory.md"
    plain = ExportResult(md, (), (), {})
    assert exported_message(plain) == f"Saved as “Memory.md” in {tmp_path}."
    many = ExportResult(md, (tmp_path / "a", tmp_path / "b"), ("x",), {})
    text = exported_message(many)
    assert "2 pictures were copied" in text
    assert "1 picture was not found" in text

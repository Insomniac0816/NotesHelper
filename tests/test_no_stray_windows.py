"""Nothing shows as a window of its own while a pop-up or screen is being made (task 8.19).

A part shown before it is put in a layout has no parent yet, so Qt opens a window for it. On
Windows that is a flicker at most; on a Mac the window takes the focus and never gives it back.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from import_helpers import lecture_pdf
from notes_helper.db import Repository, connect
from notes_helper.db.export import ExportResult
from notes_helper.importer.pipeline import read_file
from notes_helper.ui.graph.saved import SavedGraphsPopup
from notes_helper.ui.library.import_worker import PendingImport
from notes_helper.ui.library.review_screen import ReviewScreen
from notes_helper.ui.reader.export_popup import ExportPopup


class _Windows(QObject):
    """Remembers every widget shown as a window."""

    def __init__(self) -> None:
        super().__init__()
        self.shown: list[str] = []

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Show and isinstance(watched, QWidget) and watched.isWindow():
            self.shown.append(f"{type(watched).__name__} {watched.objectName()}")
        return False


@pytest.fixture
def windows(qapp: QApplication) -> Iterator[_Windows]:
    watch = _Windows()
    qapp.installEventFilter(watch)
    yield watch
    qapp.removeEventFilter(watch)


def test_saved_graphs(qtbot: QtBot, windows: _Windows, tmp_path: Path) -> None:
    popup = SavedGraphsPopup(Repository(connect(tmp_path / "library.db")))
    qtbot.addWidget(popup)
    assert windows.shown == []
    assert popup.rename_button.isVisibleTo(popup) and popup.insert_button.isVisibleTo(popup)


def test_export(qtbot: QtBot, windows: _Windows, tmp_path: Path) -> None:
    def export(path: Path) -> ExportResult:
        return ExportResult(path, (), (), {})

    popup = ExportPopup(
        "Lecture 1", tmp_path, export, export_pdf=lambda path: lambda: export(path), editing=True
    )
    qtbot.addWidget(popup)
    assert windows.shown == []
    assert popup.format_choice.isVisibleTo(popup) and popup.editing_label.isVisibleTo(popup)


def test_import_review(qtbot: QtBot, windows: _Windows, tmp_path: Path) -> None:
    connect(tmp_path / "library.db").close()
    draft = read_file(lecture_pdf(tmp_path / "in"), tmp_path)
    pending = PendingImport(draft, "Computer", "Computer", position=1, count=2)
    screen = ReviewScreen(pending, tmp_path / "library.db", tmp_path)
    qtbot.addWidget(screen)
    try:
        assert windows.shown == []
        assert screen.batch_label.isVisibleTo(screen) and screen.page_view.isVisibleTo(screen)
    finally:
        screen.shutdown()

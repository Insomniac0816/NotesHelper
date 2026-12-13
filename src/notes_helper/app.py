"""Application bootstrap."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QStandardPaths
from PySide6.QtWidgets import QApplication

from notes_helper.db import Repository, connect
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.main_window import APP_TITLE, MainWindow
from notes_helper.ui.theme import DARK, ThemeTokens, build_qss

DATABASE_NAME = "library.db"


def apply_theme(app: QApplication, tokens: ThemeTokens = DARK) -> None:
    """Style the whole application from ``tokens``."""
    app.setStyle("Fusion")  # same base look on macOS and Windows; QSS sits on top
    app.setStyleSheet(build_qss(tokens))


def library_dir() -> Path:
    """The folder holding the database, kept PDFs and images (the OS app-data folder).
    Needs the application name set first."""
    folder = Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation))
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def run(argv: Sequence[str] | None = None) -> int:
    """Start the Qt event loop and return its exit code."""
    app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName(APP_TITLE)
    apply_theme(app)
    folder = library_dir()
    db_path = folder / DATABASE_NAME
    conn = connect(db_path)
    try:
        window = MainWindow(ImportScreen(Repository(conn), db_path, folder))
        window.show()
        return app.exec()
    finally:
        conn.close()

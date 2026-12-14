"""Application bootstrap."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from pathlib import Path

from PySide6.QtCore import QSettings, QStandardPaths
from PySide6.QtWidgets import QApplication

from notes_helper.db import Repository, connect
from notes_helper.db.files import remove_leftovers
from notes_helper.ui import shortcuts
from notes_helper.ui.help.guide_notebook import reset_guide
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import APP_TITLE, MainWindow
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.themed import apply_theme

__all__ = ["apply_theme", "library_dir", "run"]

DATABASE_NAME = "library.db"
SETTINGS_NAME = "settings.ini"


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
        repo = Repository(conn)
        remove_leftovers(repo, folder)  # folders a failed delete or import left behind
        # Settings live in the data folder with the library, so a backup holds both.
        settings = QSettings(str(folder / SETTINGS_NAME), QSettings.Format.IniFormat)
        prefs = AppSettings(settings)
        shortcuts.set_custom(prefs.custom_shortcuts())  # the guide is written with them
        reset_guide(repo, prefs, folder)  # the Getting started sandbox, clean and current
        window = MainWindow(
            ImportScreen(repo, db_path, folder, prefs=prefs),
            notebooks_screen=NotebooksScreen(repo, folder, settings=settings),
            prefs=prefs,
        )
        window.apply_app_settings()
        window.show()
        return app.exec()
    finally:
        conn.close()

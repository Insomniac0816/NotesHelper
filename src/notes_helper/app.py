"""Application bootstrap."""

from __future__ import annotations

import sys
from collections.abc import Sequence

from PySide6.QtWidgets import QApplication

from notes_helper.ui.main_window import APP_TITLE, MainWindow
from notes_helper.ui.theme import DARK, ThemeTokens, build_qss


def apply_theme(app: QApplication, tokens: ThemeTokens = DARK) -> None:
    """Style the whole application from ``tokens``."""
    app.setStyle("Fusion")  # same base look on macOS and Windows; QSS sits on top
    app.setStyleSheet(build_qss(tokens))


def run(argv: Sequence[str] | None = None) -> int:
    """Start the Qt event loop and return its exit code."""
    app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName(APP_TITLE)
    apply_theme(app)
    window = MainWindow()
    window.show()
    return app.exec()

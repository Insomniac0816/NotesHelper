"""A window as large as a test asks, on a screen that is smaller.

GitHub's Apple silicon Mac has a screen of 1024 x 768 px, and macOS fits a window to the screen
as it opens: the app then shows its narrow layout, and a test of the wide one fails.
"""

from __future__ import annotations

from PySide6.QtWidgets import QApplication, QWidget


def resize_fully(window: QWidget, width: int, height: int) -> None:
    """Resize a window that is open, past the edges of the screen if need be. It can still be
    made smaller after."""
    window.resize(width, height)
    QApplication.processEvents()
    if (window.width(), window.height()) == (width, height):
        return
    before = window.minimumSize()
    window.setMinimumSize(width, height)
    window.resize(width, height)
    QApplication.processEvents()
    window.setMinimumSize(before)

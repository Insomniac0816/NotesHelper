"""Top-level application window."""

from __future__ import annotations

from PySide6.QtWidgets import QMainWindow, QWidget

APP_TITLE = "Notes Helper"


class MainWindow(QMainWindow):
    """Empty shell for now; screens (library, reader, editor) are added in later tasks."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(960, 600)
        self.resize(1280, 800)
        central = QWidget(self)
        central.setObjectName("central")
        self.setCentralWidget(central)

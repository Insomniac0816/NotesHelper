"""Top-level application window."""

from __future__ import annotations

from PySide6.QtGui import QCloseEvent, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QMainWindow, QWidget

from notes_helper.ui.library.import_screen import ImportScreen, pdf_from_mime

APP_TITLE = "Notes Helper"


class MainWindow(QMainWindow):
    """The window. For now it shows the import screen, when given one; the library, reader
    and editor screens are added in later tasks.

    A file dropped anywhere on the window goes to the import screen.
    """

    def __init__(
        self, import_screen: ImportScreen | None = None, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(960, 600)
        self.resize(1280, 800)
        self._import_screen = import_screen
        self.setAcceptDrops(import_screen is not None)
        if import_screen is not None:
            self.setCentralWidget(import_screen)
        else:
            central = QWidget(self)
            central.setObjectName("central")
            self.setCentralWidget(central)

    @property
    def import_screen(self) -> ImportScreen | None:
        return self._import_screen

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 (Qt name)
        screen = self._import_screen
        if screen is not None and not screen.is_importing() and pdf_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802 (Qt name)
        path = pdf_from_mime(event.mimeData())
        if self._import_screen is None or path is None:
            event.ignore()
            return
        self._import_screen.set_pdf(path)
        event.acceptProposedAction()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt name)
        if self._import_screen is not None:
            self._import_screen.shutdown()  # cancel a running import, keep nothing of it
        super().closeEvent(event)

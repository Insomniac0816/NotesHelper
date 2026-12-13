"""Top-level application window."""

from __future__ import annotations

from PySide6.QtCore import Slot
from PySide6.QtGui import QCloseEvent, QDragEnterEvent, QDropEvent
from PySide6.QtWidgets import QMainWindow, QStackedWidget, QWidget

from notes_helper.importer.pipeline import ImportOutcome, save_draft
from notes_helper.ui.library.import_screen import ImportScreen, pdf_from_mime
from notes_helper.ui.library.import_worker import PendingImport, SaveFunction
from notes_helper.ui.library.review_screen import ReviewScreen

APP_TITLE = "Notes Helper"


class MainWindow(QMainWindow):
    """The window. For now it shows the import screen, when given one, and the review
    screen for each PDF it reads; the library, reader and editor screens are added in
    later tasks.

    A file dropped anywhere on the window goes to the import screen, unless a review is
    open.
    """

    def __init__(
        self,
        import_screen: ImportScreen | None = None,
        parent: QWidget | None = None,
        *,
        save_fn: SaveFunction = save_draft,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(960, 600)
        self.resize(1280, 800)
        self._import_screen = import_screen
        self._review: ReviewScreen | None = None
        self._save_fn = save_fn
        self._stack = QStackedWidget(self)
        self._stack.setObjectName("central")
        self.setCentralWidget(self._stack)
        self.setAcceptDrops(import_screen is not None)
        if import_screen is not None:
            self._stack.addWidget(import_screen)
            import_screen.drafted.connect(self._open_review)
        else:
            self._stack.addWidget(QWidget())

    @property
    def import_screen(self) -> ImportScreen | None:
        return self._import_screen

    @property
    def review_screen(self) -> ReviewScreen | None:
        """The review open now, if any."""
        return self._review

    @Slot(object)
    def _open_review(self, pending: PendingImport) -> None:
        screen = self._import_screen
        assert screen is not None
        review = ReviewScreen(pending, screen.db_path, screen.library_dir, save_fn=self._save_fn)
        review.saved.connect(self._on_saved)
        review.closed.connect(self._on_review_closed)
        self._review = review
        self._stack.addWidget(review)
        self._stack.setCurrentWidget(review)
        review.save_button.setFocus()

    @Slot(object)
    def _on_saved(self, outcome: ImportOutcome) -> None:
        self._close_review()
        if self._import_screen is not None:
            self._import_screen.show_saved(outcome)

    @Slot()
    def _on_review_closed(self) -> None:
        self._close_review()
        if self._import_screen is not None:
            self._import_screen.show_not_saved()

    def _close_review(self) -> None:
        review, self._review = self._review, None
        if self._import_screen is not None:
            self._stack.setCurrentWidget(self._import_screen)
        if review is not None:
            self._stack.removeWidget(review)
            review.deleteLater()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 (Qt name)
        screen = self._import_screen
        if (
            screen is not None
            and self._review is None
            and not screen.is_importing()
            and pdf_from_mime(event.mimeData())
        ):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802 (Qt name)
        path = pdf_from_mime(event.mimeData())
        if self._import_screen is None or self._review is not None or path is None:
            event.ignore()
            return
        self._import_screen.set_pdf(path)
        event.acceptProposedAction()

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt name)
        if self._import_screen is not None:
            self._import_screen.shutdown()  # cancel a running import, keep nothing of it
        if self._review is not None:
            self._review.shutdown()  # stop a running save; the unsaved draft is thrown away
        super().closeEvent(event)

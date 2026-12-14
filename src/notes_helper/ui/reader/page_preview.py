"""A pop-up showing one page of the note's original PDF, opened from a node's page tag."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from notes_helper.ui.overlay import Popup
from notes_helper.ui.page_view import NO_PAGE_MESSAGE, PageView

PDF_MISSING_MESSAGE: Final = (
    "The original PDF is missing from the data folder, so its pages can't be shown. "
    "The note itself is safe."
)


def preview_title(page: int) -> str:
    return f"Page {page}"


class PagePreviewPopup(Popup):
    def __init__(
        self,
        page: int,
        note_title: str,
        image: QImage | None,
        scale: float,
        parent: QWidget | None = None,
        *,
        message: str | None = None,
    ) -> None:
        """``message`` replaces the page (a missing PDF)."""
        super().__init__(parent)
        self.setObjectName("pagePreview")
        self.page = page
        title = QLabel(preview_title(page))
        title.setProperty("role", "popupTitle")
        self.subtitle = QLabel(note_title)
        self.subtitle.setProperty("role", "muted")
        self.subtitle.setTextFormat(Qt.TextFormat.PlainText)
        self.page_view = PageView()
        if message is not None:
            self.page_view.show_page(None, (1.0, 1.0), message=message)
        elif image is not None and scale > 0:
            size = (image.width() / scale, image.height() / scale)
            self.page_view.show_page(image, size)
        else:
            self.page_view.show_page(None, (1.0, 1.0), message=NO_PAGE_MESSAGE)
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.reject)
        heading = QVBoxLayout()
        heading.setSpacing(2)
        heading.addWidget(title)
        heading.addWidget(self.subtitle)
        top = QHBoxLayout()
        top.addLayout(heading, 1)
        top.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignTop)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 24)
        layout.setSpacing(14)
        layout.addLayout(top)
        layout.addWidget(self.page_view, 1)

    def preferred_size(self, window: QSize) -> QSize:
        return QSize(min(window.width() - 96, 980), window.height() - 64).expandedTo(
            QSize(360, 300)
        )

    def initial_focus(self) -> QWidget:
        return self.close_button

    def enter_pressed(self) -> None:
        self.reject()

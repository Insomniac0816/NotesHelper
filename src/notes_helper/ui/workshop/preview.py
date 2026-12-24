"""The preview of a placed card (task 8.11): its row and what is under it, as in the note,
read-only, with a button to the note itself in focus mode."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Final

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from notes_helper.core.board import PlacedRow, card_name
from notes_helper.core.model import TreeNode
from notes_helper.ui.overlay import Popup
from notes_helper.ui.reader.note_view import NoteView
from notes_helper.ui.themed import set_icon

OPEN_TEXT: Final = "Open in focus mode"
CHANGE_TEXT: Final = "To change it, open the note."


class PreviewPopup(Popup):
    """Accepted by "Open in focus mode"."""

    def __init__(
        self,
        row: PlacedRow,
        branch: TreeNode,
        *,
        text_size: int,
        image_path: Callable[[str], Path],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("boardPreview")
        title = QLabel(card_name(row.type, row.content))
        title.setProperty("role", "popupTitle")
        title.setTextFormat(Qt.TextFormat.PlainText)
        title.setWordWrap(True)
        page = "" if row.source_page is None else f" · page {row.source_page}"
        self.origin_label = QLabel(f"{row.note_title}{page}")
        self.origin_label.setProperty("role", "muted")
        self.origin_label.setTextFormat(Qt.TextFormat.PlainText)
        self.origin_label.setWordWrap(True)
        self.view = NoteView()
        self.view.set_note(
            [branch], set(), text_size=text_size, show_pages=False, image_path=image_path
        )
        text = QLabel(CHANGE_TEXT)
        text.setProperty("role", "muted")
        self.close_button = QPushButton("Close")
        self.close_button.clicked.connect(self.reject)
        self.open_button = QPushButton(OPEN_TEXT)
        self.open_button.setProperty("role", "primary")
        set_icon(self.open_button, "hoist", "on_accent", 18)
        self.open_button.clicked.connect(self.accept)
        buttons = QHBoxLayout()
        buttons.addWidget(text, 1)
        buttons.addWidget(self.close_button)
        buttons.addWidget(self.open_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 22)
        layout.setSpacing(8)
        layout.addWidget(title)
        layout.addWidget(self.origin_label)
        layout.addWidget(self.view, 1)
        layout.addSpacing(4)
        layout.addLayout(buttons)

    def preferred_size(self, window: QSize) -> QSize:
        return QSize(680, 520).boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        return self.open_button

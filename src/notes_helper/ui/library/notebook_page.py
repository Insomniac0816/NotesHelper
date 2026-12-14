"""A stand-in for the notebook view until the reader (task 3.2) replaces it.

It shows the notebook's name, its notes' titles, a Back button and Import PDF, so a new or
opened notebook has somewhere to go and PDFs can be imported into it.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.library import count_label
from notes_helper.db.repository import Repository
from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens

NO_NOTES_TEXT: Final = "No notes yet. Use Import PDF to add one."


class NotebookPage(QWidget):
    back_requested = Signal()
    import_requested = Signal(int)  # notebook id

    def __init__(self, repo: Repository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("notebookPage")
        self._repo = repo
        self._notebook_id: int | None = None

        self.back_button = QToolButton()
        self.back_button.setProperty("role", "iconRound")
        self.back_button.setIcon(icon("back", current_tokens().text))
        self.back_button.setIconSize(QSize(22, 22))
        self.back_button.setFixedSize(48, 48)
        self.back_button.setToolTip("Back to Notebooks")
        self.back_button.setAccessibleName("Back to Notebooks")
        self.back_button.clicked.connect(self.back_requested)
        self.title_label = QLabel()
        self.title_label.setProperty("role", "screenTitle")
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.count_pill = QLabel()
        self.count_pill.setProperty("role", "pill")
        self.import_button = QPushButton("Import PDF")
        self.import_button.setProperty("role", "primaryLarge")
        self.import_button.clicked.connect(self._on_import)
        header = QHBoxLayout()
        header.setSpacing(16)
        header.addWidget(self.back_button)
        header.addWidget(self.title_label)
        header.addWidget(self.count_pill)
        header.addStretch()
        header.addWidget(self.import_button)

        self.empty_label = QLabel(NO_NOTES_TEXT)
        self.empty_label.setProperty("role", "muted")
        self._list_host = QWidget()
        self._list = QVBoxLayout(self._list_host)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(10)
        self._list.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(self._list_host)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 28, 40, 28)
        layout.setSpacing(24)
        layout.addLayout(header)
        layout.addWidget(self.empty_label)
        layout.addWidget(scroll, 1)

    @property
    def notebook_id(self) -> int | None:
        return self._notebook_id

    def note_titles(self) -> list[str]:
        titles = []
        for index in range(self._list.count()):
            item = self._list.itemAt(index)
            widget = item.widget() if item is not None else None
            if isinstance(widget, QLabel):
                titles.append(widget.text())
        return titles

    def show_notebook(self, notebook_id: int) -> bool:
        """Show the notebook; False if it no longer exists."""
        notebook = self._repo.get_notebook(notebook_id)
        if notebook is None:
            self._notebook_id = None
            return False
        self._notebook_id = notebook_id
        notes = self._repo.list_notes(notebook_id)
        self.title_label.setText(notebook.name)
        self.count_pill.setText(count_label(len(notes), "note"))
        while self._list.count() > 1:
            item = self._list.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        for position, note in enumerate(notes):
            row = QLabel(note.title)
            row.setTextFormat(Qt.TextFormat.PlainText)
            row.setProperty("role", "noteRow")
            self._list.insertWidget(position, row)
        self.empty_label.setVisible(not notes)
        return True

    def refresh(self) -> None:
        if self._notebook_id is not None:
            self.show_notebook(self._notebook_id)

    def _on_import(self) -> None:
        if self._notebook_id is not None:
            self.import_requested.emit(self._notebook_id)

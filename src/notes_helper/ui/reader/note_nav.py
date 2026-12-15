"""The bar at the end of a note (task 6.8): "Previous: <title>" on the left and
"Next: <title>" on the right, each with an arrow icon on its outer side, to go on to the
note before or after in the sidebar.

A button is hidden when there is no note that way; the bar is hidden when neither is
there. ``NoteView`` places it after the last row and decides when the bar is shown at all
(not in edit mode, focus mode or a viewed version). Long titles are elided; the tooltip
has the whole title and the keys. Tab reaches the buttons; Enter and Space press them.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QHBoxLayout, QPushButton, QWidget

from notes_helper.ui.shortcuts import tip_keys
from notes_helper.ui.themed import set_icon

TITLE_WIDTH: Final = 260  # a longer title is elided
PREVIOUS_TEXT: Final = "Previous: {title}"
NEXT_TEXT: Final = "Next: {title}"


class NavButton(QPushButton):
    """A push button that Enter presses too, as Space does."""

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt name)
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers():
            self.click()
            event.accept()
            return
        super().keyPressEvent(event)


class NoteNav(QWidget):
    previous_requested = Signal()
    next_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("noteNav")
        self.previous_button = NavButton()
        self.previous_button.setObjectName("notePrevious")
        self.previous_button.clicked.connect(self.previous_requested)
        self.next_button = NavButton()
        self.next_button.setObjectName("noteNext")
        self.next_button.clicked.connect(self.next_requested)
        set_icon(self.previous_button, "note_previous", "text", 16)
        set_icon(self.next_button, "note_next", "text", 16)
        self.next_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # icon after
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 24, 0, 0)
        row.addWidget(self.previous_button)
        row.addStretch(1)
        row.addWidget(self.next_button)
        self._titles: tuple[str | None, str | None] = (None, None)
        self.set_titles(None, None)

    @property
    def titles(self) -> tuple[str | None, str | None]:
        """The previous and next notes' titles (None: no note that way)."""
        return self._titles

    @property
    def has_notes(self) -> bool:
        return self._titles != (None, None)

    def set_titles(self, previous: str | None, next_: str | None) -> None:
        self._titles = (previous, next_)
        self._show(self.previous_button, previous, PREVIOUS_TEXT, "Previous note", "note_previous")
        self._show(self.next_button, next_, NEXT_TEXT, "Next note", "note_next")

    def _show(
        self, button: QPushButton, title: str | None, text: str, name: str, shortcut: str
    ) -> None:
        button.setVisible(title is not None)
        if title is None:
            return
        metrics = button.fontMetrics()
        short = metrics.elidedText(title, Qt.TextElideMode.ElideRight, TITLE_WIDTH)
        button.setText(text.format(title=short))
        button.setToolTip(f"{name}: {title} ({tip_keys(shortcut)})")
        button.setAccessibleName(f"{name}: {title}")

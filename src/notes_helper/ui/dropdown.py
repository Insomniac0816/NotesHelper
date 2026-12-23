"""A drop-down list with an arrow (task 8.28).

A styled ``QComboBox`` paints no arrow, and a style sheet can only take one from an image
file, which would not follow the theme. ``Dropdown`` draws the app's own chevron over the
box, in the theme's colours of the moment. Use it for every drop-down.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QPainter, QPaintEvent
from PySide6.QtWidgets import QComboBox

from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens

ARROW_SIZE: Final = 16
ARROW_RIGHT: Final = 10  # from the arrow to the box's right edge


class Dropdown(QComboBox):
    def arrow_rect(self) -> QRect:
        left = self.width() - ARROW_RIGHT - ARROW_SIZE
        return QRect(left, (self.height() - ARROW_SIZE) // 2, ARROW_SIZE, ARROW_SIZE)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        tokens = current_tokens()
        colour = tokens.text_muted if self.isEnabled() else tokens.border
        painter = QPainter(self)
        centre = Qt.AlignmentFlag.AlignCenter
        icon("chevron_down", colour, ARROW_SIZE).paint(painter, self.arrow_rect(), centre)
        painter.end()

"""An icon that is only a picture, in a theme colour."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, Slot
from PySide6.QtWidgets import QLabel, QWidget

from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import theme_signal


class PictureLabel(QLabel):
    """The icon ``name`` in the theme's ``colour``, a token's name; it follows the theme."""

    def __init__(
        self, name: str, size: int, colour: str = "text_muted", parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self._name = name
        self._size = size
        self._colour = colour
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        theme_signal().changed.connect(self._draw)  # a method: gone with the label
        self._draw()

    def set_name(self, name: str) -> None:
        self._name = name
        self._draw()

    @Slot()
    def _draw(self) -> None:
        shown = icon(self._name, getattr(current_tokens(), self._colour), self._size)
        self.setPixmap(shown.pixmap(QSize(self._size, self._size), self.devicePixelRatio()))

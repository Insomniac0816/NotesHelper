"""Moving round the PDF page with the mouse (task 6.14): the pieces ``PageArea`` uses.

Middle-click autoscroll, as in a browser: an anchor at the click point, and the page
scrolls on its own while the pointer is away from it, faster the farther it is, with a
small dead zone round the anchor where nothing moves. ``autoscroll_step`` is the speed on
one axis; ``direction_cursor`` the cursor that shows the direction.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QPoint, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens

AUTOSCROLL_MS: Final = 16  # one step of autoscroll, about 60 a second
DEAD_ZONE: Final = 12  # pixels round the anchor where autoscroll stands still
MAX_STEP: Final = 80.0  # pixels per step, at most
ANCHOR_SIZE: Final = 30
_ICON_SIZE: Final = 22


def autoscroll_step(offset: float) -> float:
    """Pixels to scroll in one step on one axis, for the pointer ``offset`` pixels from
    the anchor on that axis: 0 inside the dead zone, then growing faster than the
    distance, so a small move reads slowly and a big one skims."""
    beyond = abs(offset) - DEAD_ZONE
    if beyond <= 0:
        return 0.0
    speed = min(beyond * 0.08 + beyond * beyond * 0.0008, MAX_STEP)
    return speed if offset > 0 else -speed


def direction_cursor(dx: float, dy: float) -> Qt.CursorShape:
    """The cursor for autoscroll moving by ``dx``, ``dy``: a double arrow along the way
    it goes, or the four-way arrow while it stands still."""
    if dx and dy:
        down_right = (dx > 0) == (dy > 0)
        return Qt.CursorShape.SizeFDiagCursor if down_right else Qt.CursorShape.SizeBDiagCursor
    if dx:
        return Qt.CursorShape.SizeHorCursor
    if dy:
        return Qt.CursorShape.SizeVerCursor
    return Qt.CursorShape.SizeAllCursor


class AutoscrollAnchor(QWidget):
    """The round mark where autoscroll started, in the theme's colours. Clicks go through
    it to the page."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("pdfAutoscrollAnchor")
        self.setFixedSize(ANCHOR_SIZE, ANCHOR_SIZE)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    def centre_on(self, point: QPoint) -> None:
        self.move(point - QPoint(ANCHOR_SIZE // 2, ANCHOR_SIZE // 2))

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt name)
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(QColor(tokens.border), 1))
        painter.setBrush(QColor(tokens.surface_raised))
        painter.drawEllipse(QRectF(0.5, 0.5, ANCHOR_SIZE - 1, ANCHOR_SIZE - 1))
        pixmap = icon("autoscroll", tokens.text, _ICON_SIZE).pixmap(
            QSize(_ICON_SIZE, _ICON_SIZE), self.devicePixelRatioF()
        )
        corner = (ANCHOR_SIZE - _ICON_SIZE) // 2
        painter.drawPixmap(corner, corner, pixmap)
        painter.end()

"""The crop tool's box over the original PDF's pages (task 8.2).

In crop mode the overlay lies over the page canvas. The student drags a box on a page with
the left mouse button; the box stays on the page the drag started on (clipped to it, in
the strip too). A release confirms it, unless the box is tiny (a click or a few pixels):
that one is dropped, and crop mode goes on.

With the keyboard (while the page has the focus): an arrow key first puts a box in the
middle of the page in view; arrows move it, Shift+arrows make it wider or taller (Right,
Down) and narrower or shorter (Left, Up), and with Ctrl/Cmd each step is one point instead
of ``KEY_STEP_PT``. Enter confirms the box (with no box yet, it puts one there first), Esc
leaves crop mode.

The box is kept in points on the page as shown (``importer.crop``'s space), so zooming
and scrolling keep it where it is on the page. The pane does the rest: the actions menu,
reading the box, and leaving crop mode.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from PySide6.QtCore import Property, QEvent, QObject, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QKeyEvent, QMouseEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from notes_helper.importer.items import Box

MIN_BOX_PX: Final = 6  # a box narrower or shorter than this on screen is a click: ignored
KEY_STEP_PT: Final = 10.0  # how far an arrow moves or resizes the box, in points
FINE_STEP_PT: Final = 1.0  # with Ctrl/Cmd
START_SHARE: Final = 0.4  # the keyboard's first box: this share of the page's sides
MIN_KEY_SIDE_PT: Final = 8.0  # Shift+Left or Shift+Up stop at this size

CROP_TEXT: Final = "Crop"
CROP_TIP: Final = "Crop: box part of a page to insert it as a picture or as text"
IMAGE_ACTION_TEXT: Final = "Insert as cropped image"
TEXT_ACTION_TEXT: Final = "Extract text in box"
PICTURE_TEXT_ACTION_TEXT: Final = "Text from picture"
PICTURE_TEXT_TIP: Final = (
    "The box has no text you can select, so its text is read from the picture. It can be "
    "wrong in places: check it against the page."
)
READING_TEXT: Final = "Reading the text in the box..."
NOTHING_READ_TEXT: Final = (
    "No text was found in the box. Draw it closer round the text, or insert it as a picture."
)
READ_FAILED_TEXT: Final = "The text in the box could not be read: {error}"
END_OF_NOTE_TEXT: Final = "Goes at the end of the note"
END_OF_BRANCH_TEXT: Final = "Goes at the end of the section shown"
END_TIP: Final = (
    "No row is picked in the note, which PDF only hides. To put it somewhere else, pick a "
    "row in Split or Notes only first."
)


class CropAction(StrEnum):
    IMAGE = "image"
    TEXT = "text"
    PICTURE_TEXT = "picture_text"  # read by OCR; goes to the note as TEXT


@dataclass(frozen=True)
class CropChoice:
    """What the student picked for a box: the page (counting from 1), the box in points
    on the page as shown, and for text the lines read from it."""

    action: CropAction
    page: int
    box: Box
    lines: tuple[str, ...] = ()


class CropOverlay(QWidget):
    """The crop box over the page canvas (``PdfPane.canvas``), as big as the canvas.

    ``slots`` gives the pages on show and their rectangles on the canvas; ``page_size``
    a page's size in points; ``current_page`` the page in view, for the keyboard's first
    box; ``focus_page`` puts the keyboard focus back on the page after a click."""

    confirmed = Signal()  # a box was drawn with the mouse, or Enter was pressed
    leave_requested = Signal()  # Esc

    def __init__(
        self,
        canvas: QWidget,
        slots: Callable[[], list[tuple[int, QRect]]],
        page_size: Callable[[int], tuple[float, float] | None],
        current_page: Callable[[], int],
        focus_page: Callable[[], None],
    ) -> None:
        super().__init__(canvas)
        self.setObjectName("pdfCropOverlay")
        self.setCursor(Qt.CursorShape.CrossCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._slots = slots
        self._page_size = page_size
        self._current_page = current_page
        self._focus_page = focus_page
        self._page: int | None = None
        self._box: Box | None = None
        self._press: tuple[int, float, float] | None = None  # page, and where (points)
        self._colour = QColor(Qt.GlobalColor.blue)
        canvas.installEventFilter(self)
        self.setGeometry(canvas.rect())
        self.hide()

    # The box

    @property
    def page(self) -> int | None:
        """The page the box is on, or None with no box (or its page not on show)."""
        return self._page if self.box is not None else None

    @property
    def box(self) -> Box | None:
        """The box in points on its page, or None."""
        if self._page is None or self._slot(self._page) is None:
            return None
        return self._box

    def set_box(self, page: int, box: Box) -> bool:
        """Put the box on ``page``, clipped to it. False (and no box) if the page is not
        on show or hardly any of the box is on it."""
        size = self._page_size(page)
        if size is None or self._slot(page) is None:
            self.clear()
            return False
        x0, y0 = max(min(box[0], box[2]), 0.0), max(min(box[1], box[3]), 0.0)
        x1, y1 = min(max(box[0], box[2]), size[0]), min(max(box[1], box[3]), size[1])
        if x1 <= x0 or y1 <= y0:
            self.clear()
            return False
        self._page, self._box = page, (x0, y0, x1, y1)
        self.update()
        return True

    def clear(self) -> None:
        self._page = self._box = None
        self._press = None
        self.update()

    def box_rect(self) -> QRectF | None:
        """The box on the canvas, in pixels, or None."""
        box, page = self.box, self._page
        if box is None or page is None:
            return None
        return self._to_pixels(page, box)

    def _slot(self, page: int) -> QRect | None:
        return dict(self._slots()).get(page)

    def _scale(self, page: int) -> tuple[QRect, float, float] | None:
        """The page's slot and its pixels per point, across and down."""
        slot, size = self._slot(page), self._page_size(page)
        if slot is None or size is None or size[0] <= 0 or size[1] <= 0:
            return None
        return slot, slot.width() / size[0], slot.height() / size[1]

    def _to_points(self, page: int, point: QPointF) -> tuple[float, float] | None:
        """A point on the canvas as points on ``page``, kept inside the page."""
        scale = self._scale(page)
        if scale is None:
            return None
        slot, sx, sy = scale
        x = min(max(point.x(), slot.left()), slot.left() + slot.width())
        y = min(max(point.y(), slot.top()), slot.top() + slot.height())
        return (x - slot.left()) / sx, (y - slot.top()) / sy

    def _to_pixels(self, page: int, box: Box) -> QRectF | None:
        scale = self._scale(page)
        if scale is None:
            return None
        slot, sx, sy = scale
        return QRectF(
            slot.left() + box[0] * sx,
            slot.top() + box[1] * sy,
            (box[2] - box[0]) * sx,
            (box[3] - box[1]) * sy,
        )

    def _page_at(self, point: QPointF) -> int | None:
        for page, slot in self._slots():
            if QRectF(slot).contains(point):
                return page
        return None

    # Following the canvas

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.parent() and event.type() == QEvent.Type.Resize:
            parent = self.parentWidget()
            if parent is not None:
                self.setGeometry(parent.rect())
        return super().eventFilter(watched, event)

    # The mouse

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() is not Qt.MouseButton.LeftButton:
            event.ignore()  # the middle button still pans and autoscrolls
            return
        self._focus_page()
        event.accept()
        point = event.position()
        page = self._page_at(point)
        at = self._to_points(page, point) if page is not None else None
        if page is None or at is None:
            self._press = None
            return
        self._press = (page, *at)
        self.clear_box_only()

    def clear_box_only(self) -> None:
        self._page = self._box = None
        self.update()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._press is None or not event.buttons() & Qt.MouseButton.LeftButton:
            event.ignore()
            return
        event.accept()
        page, x, y = self._press
        at = self._to_points(page, event.position())  # clipped to the drag's own page
        if at is None:
            return
        self._page, self._box = page, (min(x, at[0]), min(y, at[1]), max(x, at[0]), max(y, at[1]))
        self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() is not Qt.MouseButton.LeftButton or self._press is None:
            event.ignore()
            return
        event.accept()
        self._press = None
        rect = self.box_rect()
        if rect is None or rect.width() < MIN_BOX_PX or rect.height() < MIN_BOX_PX:
            self.clear_box_only()  # a click or a tiny box: crop mode goes on
            return
        self.confirmed.emit()

    # The keyboard

    def key(self, event: QKeyEvent) -> bool:
        """Act on a key pressed while crop mode is on; False if it is not a crop key."""
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.leave_requested.emit()
            return True
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if self.box is None:
                self._start_box()
            else:
                self.confirmed.emit()
            return True
        moves = {
            Qt.Key.Key_Left: (-1, 0),
            Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, -1),
            Qt.Key.Key_Down: (0, 1),
        }
        if key not in moves:
            return False
        mods = event.modifiers()
        if mods & Qt.KeyboardModifier.AltModifier:
            return False
        if self.box is None:
            self._start_box()
            return True
        step = FINE_STEP_PT if mods & Qt.KeyboardModifier.ControlModifier else KEY_STEP_PT
        dx, dy = moves[Qt.Key(key)]
        if mods & Qt.KeyboardModifier.ShiftModifier:
            self._resize(dx * step, dy * step)
        else:
            self._move(dx * step, dy * step)
        return True

    def _start_box(self) -> None:
        page = self._current_page()
        size = self._page_size(page)
        if size is None:
            return
        w, h = size[0] * START_SHARE, size[1] * START_SHARE
        x, y = (size[0] - w) / 2, (size[1] - h) / 2
        self.set_box(page, (x, y, x + w, y + h))

    def _move(self, dx: float, dy: float) -> None:
        box, page = self.box, self._page
        size = self._page_size(page) if page is not None else None
        if box is None or page is None or size is None:
            return
        w, h = box[2] - box[0], box[3] - box[1]
        x = min(max(box[0] + dx, 0.0), size[0] - w)
        y = min(max(box[1] + dy, 0.0), size[1] - h)
        self.set_box(page, (x, y, x + w, y + h))

    def _resize(self, dw: float, dh: float) -> None:
        box, page = self.box, self._page
        size = self._page_size(page) if page is not None else None
        if box is None or page is None or size is None:
            return
        right = min(max(box[2] + dw, box[0] + MIN_KEY_SIDE_PT), size[0])
        bottom = min(max(box[3] + dh, box[1] + MIN_KEY_SIDE_PT), size[1])
        self.set_box(page, (box[0], box[1], right, bottom))

    # Drawing

    def paintEvent(self, event: QPaintEvent) -> None:
        rect = self.box_rect()
        if rect is None:
            return
        painter = QPainter(self)
        try:
            fill = QColor(self._colour)
            fill.setAlpha(40)
            painter.fillRect(rect, fill)
            pen = QPen(self._colour, 2)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawRect(rect.adjusted(1, 1, -1, -1))
        finally:
            painter.end()

    def _get_colour(self) -> QColor:
        return self._colour

    def _set_colour(self, colour: QColor) -> None:
        self._colour = QColor(colour)
        self.update()

    boxColour = Property(QColor, _get_colour, _set_colour)  # noqa: N815 (QSS name)

"""Pages of an original PDF as pictures: the review screen (task 2.6) shows them beside the
tree, and the reader (task 3.2) opens one from a node's page tag.

``PageImages`` keeps the PDF open and the last few pages drawn; ``PageView`` paints one
page fitted into the widget, with optional boxes over it.
"""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path
from typing import Final

from PySide6.QtCore import Property, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import QWidget

from notes_helper.error_log import note_once
from notes_helper.importer.items import Box
from notes_helper.importer.render import PageRenderer, RenderedPage

NO_PAGE_MESSAGE: Final = "The original page cannot be shown."
RENDER_SCALE: Final = 2.0  # pixels per point: sharp at full screen on most displays
CACHED_PAGES: Final = 6


def to_qimage(rendered: RenderedPage) -> QImage:
    """The rendered pixels as a QImage that owns its own copy of them."""
    image = QImage(
        rendered.data,
        rendered.width,
        rendered.height,
        rendered.stride,
        QImage.Format.Format_RGBX8888,
    )
    return image.copy()


def scale_key(scale: float) -> float:
    """``scale`` rounded, so drawings asked for at nearly the same scale share a cache
    entry."""
    return round(scale, 3)


class PageImages:
    """Draws pages of one PDF and keeps the last ``cached`` of them, keyed by page and
    scale (task 5.8 draws at the zoom times the screen's pixel ratio).

    A PDF that cannot be opened (moved or deleted) gives no pages: ``image()`` returns None. The
    first error of each file goes to the error log, as the student sees only an empty page.
    Use it on one thread only (``ui.reader.pdf_pages`` gives the reader its own worker).
    Call ``close()`` when done, so the file is not held open.
    """

    def __init__(
        self, pdf_path: Path | None, scale: float = RENDER_SCALE, *, cached: int = CACHED_PAGES
    ) -> None:
        self._path = pdf_path
        self._scale = scale
        self._cached = cached
        self._images: OrderedDict[tuple[int, float], QImage] = OrderedDict()
        self._renderer: PageRenderer | None = None
        if pdf_path is not None:
            try:
                self._renderer = PageRenderer(pdf_path)
            except Exception as error:
                self._note(error)

    def __len__(self) -> int:
        return 0 if self._renderer is None else len(self._renderer)

    @property
    def scale(self) -> float:
        """Pixels per point in the pictures, unless ``image()`` is given another."""
        return self._scale

    def page_sizes(self) -> list[tuple[float, float]]:
        """Every page's size in points, or [] if the PDF cannot be read."""
        if self._renderer is None:
            return []
        try:
            return self._renderer.page_sizes()
        except Exception as error:
            self._note(error)
            return []

    def image(self, number: int, scale: float | None = None) -> QImage | None:
        """Page ``number`` (counting from 1) at ``scale`` pixels per point (by default
        ``self.scale``), or None if it cannot be drawn."""
        key = (number, scale_key(self._scale if scale is None else scale))
        if key in self._images:
            self._images.move_to_end(key)
            return self._images[key]
        if self._renderer is None:
            return None
        try:
            rendered = self._renderer.render(number, key[1])
        except Exception as error:
            self._note(error)
            return None
        image = to_qimage(rendered)
        self._images[key] = image
        while len(self._images) > self._cached:
            self._images.popitem(last=False)
        return image

    def _note(self, error: Exception) -> None:
        note_once(f"pages of {self._path}", error)

    def close(self) -> None:
        self._images.clear()
        if self._renderer is not None:
            self._renderer.close()
            self._renderer = None


class PageView(QWidget):
    """The original page, fitted into the widget, with boxes drawn over it: a dashed one
    round each item still left out, and a solid one round the items in focus.

    Its colours are Qt properties set from the theme's QSS (``qproperty-nodeColour``).
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("pageView")
        self.setMinimumSize(320, 240)
        self._image: QImage | None = None
        self._size = (1.0, 1.0)  # the page in points
        self._left_out: list[Box] = []
        self._focus: list[Box] = []
        self._focus_is_removed = False
        self._message = ""
        self._node_colour = QColor(Qt.GlobalColor.blue)
        self._removed_colour = QColor(Qt.GlobalColor.red)

    def show_page(
        self,
        image: QImage | None,
        size: tuple[float, float],
        *,
        left_out: list[Box] | None = None,
        focus: list[Box] | None = None,
        focus_is_removed: bool = False,
        message: str = "",
    ) -> None:
        self._image, self._size = image, size
        self._left_out, self._focus = list(left_out or []), list(focus or [])
        self._focus_is_removed, self._message = focus_is_removed, message
        self.update()

    @property
    def image(self) -> QImage | None:
        return self._image

    @property
    def message(self) -> str:
        return self._message

    @property
    def focus_boxes(self) -> list[Box]:
        return list(self._focus)

    @property
    def left_out_boxes(self) -> list[Box]:
        return list(self._left_out)

    def page_rect(self) -> QRectF:
        """Where the page is drawn: as large as fits, centred."""
        width, height = self._size
        scale = min(self.width() / width, self.height() / height) if width and height else 0
        w, h = width * scale, height * scale
        return QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            if self._image is None:
                painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self._message)
                return
            target = self.page_rect()
            painter.drawImage(target, self._image)
            scale = target.width() / self._size[0]

            def rect(box: Box, grow: float) -> QRectF:
                return QRectF(
                    target.x() + box[0] * scale - grow,
                    target.y() + box[1] * scale - grow,
                    (box[2] - box[0]) * scale + 2 * grow,
                    (box[3] - box[1]) * scale + 2 * grow,
                )

            dashed = QPen(self._removed_colour, 1, Qt.PenStyle.DashLine)
            painter.setPen(dashed)
            for box in self._left_out:
                painter.drawRect(rect(box, 2))
            colour = self._removed_colour if self._focus_is_removed else self._node_colour
            painter.setPen(QPen(colour, 2))
            for box in self._focus:
                painter.drawRect(rect(box, 3))
        finally:
            painter.end()

    def _get_node_colour(self) -> QColor:
        return self._node_colour

    def _set_node_colour(self, colour: QColor) -> None:
        self._node_colour = QColor(colour)
        self.update()

    def _get_removed_colour(self) -> QColor:
        return self._removed_colour

    def _set_removed_colour(self, colour: QColor) -> None:
        self._removed_colour = QColor(colour)
        self.update()

    nodeColour = Property(QColor, _get_node_colour, _set_node_colour)  # noqa: N815 (QSS name)
    removedColour = Property(QColor, _get_removed_colour, _set_removed_colour)  # noqa: N815

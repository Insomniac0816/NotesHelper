"""A picture in a note, with its caption."""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QImageReader, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QWidget

from notes_helper.core.model import TreeNode
from notes_helper.ui.note_font import NoteFonts
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.row_host import RowHost
from notes_helper.ui.reader.row_look import (
    IMAGE_GAP,
    IMAGE_MAX_HEIGHT,
    LEADING,
    PICTURE_MISSING_TEXT,
    ROW_RADIUS,
    RowKind,
    TagMode,
)
from notes_helper.ui.theme import current_tokens


class ImageRow(NodeRow):
    """A picture fitted to the width (never past its own size or ``IMAGE_MAX_HEIGHT``),
    with its caption below. The file is read only when the row is first painted, so
    opening a note with many pictures stays fast."""

    def __init__(
        self,
        item: TreeNode,
        host: RowHost,
        image_file: Path | None,
        *,
        indent: int = 0,
        text_size: int = 16,
        fonts: NoteFonts | None = None,
        show_page: bool = True,
        editing: bool = False,
        handles: bool = True,
        tags: TagMode = TagMode.HOVER,
        leading: float = LEADING,
        parent: QWidget | None = None,
    ) -> None:
        self._file = image_file
        size = QImageReader(str(image_file)).size() if image_file is not None else QSize()
        self._natural = size if size.isValid() and not size.isEmpty() else QSize()
        self._pixmap: QPixmap | None = None
        self._pixmap_size = QSize()
        super().__init__(
            item,
            RowKind.IMAGE,
            host,
            indent=indent,
            text_size=text_size,
            fonts=fonts,
            show_page=show_page,
            editing=editing,
            handles=handles,
            tags=tags,
            leading=leading,
            parent=parent,
        )

    def index_at(self, point: QPointF) -> int:
        return 0  # a picture and its caption are passed over by a selection

    def on_text(self, point: QPointF) -> bool:
        return False

    @property
    def image_found(self) -> bool:
        return self._natural.isValid()

    @property
    def loaded(self) -> bool:
        return self._pixmap is not None

    def picture_size(self, width: int) -> QSize:
        """The picture's size in a row ``width`` wide."""
        room = self._text_width(width)
        if not self._natural.isValid():
            return QSize(round(min(room, 240)), 80)  # a placeholder box
        w, h = self._natural.width(), self._natural.height()
        scale = min(1.0, room / w, IMAGE_MAX_HEIGHT / h)
        return QSize(max(round(w * scale), 1), max(round(h * scale), 1))

    def _shows_caption(self) -> bool:
        """In edit mode the caption always has a line, so one can be typed."""
        return bool(self.text or self.badge() or self._editing)

    def _content_height(self, width: int) -> float:
        caption = self._text_height(self._text_width(width)) if self._shows_caption() else 0.0
        gap = IMAGE_GAP if caption else 0.0
        return self.picture_size(width).height() + gap + caption

    def _first_line_box(self) -> QRectF:
        top, _ = self._padding()
        return QRectF(0, top, self.width(), 24.0)

    def _text_origin(self) -> QPointF:
        """The caption sits under the picture."""
        below = self.picture_size(self.width()).height() + IMAGE_GAP
        return super()._text_origin() + QPointF(0, below)

    def _paint_content(self, painter: QPainter) -> None:
        tokens = current_tokens()
        top, _ = self._padding()
        size = self.picture_size(self.width())
        target = QRectF(float(self._text_left()), float(top), size.width(), size.height())
        pixmap = self._scaled(size)
        if pixmap is not None:
            painter.drawPixmap(target.toRect(), pixmap)
        else:
            painter.setPen(QPen(QColor(tokens.border), 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(target, ROW_RADIUS, ROW_RADIUS)
            painter.setPen(QColor(tokens.text_muted))
            painter.drawText(target, Qt.AlignmentFlag.AlignCenter, PICTURE_MISSING_TEXT)
        if self._shows_caption():
            self._paint_text(painter, top + size.height() + IMAGE_GAP)

    def _scaled(self, size: QSize) -> QPixmap | None:
        if self._file is None or not self._natural.isValid():
            return None
        ratio = self.devicePixelRatioF()
        if self._pixmap is not None and self._pixmap_size == size:
            return self._pixmap
        reader = QImageReader(str(self._file))
        reader.setAutoTransform(True)
        reader.setScaledSize(size * ratio)
        image = reader.read()
        if image.isNull():
            self._natural = QSize()
            self.updateGeometry()
            return None
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(ratio)
        self._pixmap, self._pixmap_size = pixmap, size
        return pixmap

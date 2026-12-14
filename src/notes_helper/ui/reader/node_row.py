"""One node of the open note, drawn as one light widget.

A row paints its own text, so a long note stays fast to build and to scroll: no labels or
buttons inside it. Around the text, also painted:

- a chevron left of the text, for a node with children: shown on hover or focus, and
  always while the node is collapsed;
- the ``[+N]`` badge after the text of a collapsed node: how many nodes it hides;
- the ``p. 14`` page tag at the right, on hover or focus, for a node with a source page;
- search matches (task 3.3): a soft background behind each, a strong one behind the current,
  and a tint with an accent bar at the left across the whole row holding the current one.

Clicking the chevron or the badge collapses or expands; clicking the tag opens the page.
From the keyboard: Space toggles, Left and Right collapse and expand (or go to the parent
and the first child), Enter opens the page, Up and Down move between rows.
"""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from pathlib import Path
from typing import Final, Protocol

from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QFont,
    QFontMetricsF,
    QImageReader,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QTextCharFormat,
    QTextLayout,
    QTextOption,
)
from PySide6.QtWidgets import QSizePolicy, QWidget

from notes_helper.core.model import TreeNode
from notes_helper.ui.theme import current_tokens

GUTTER: Final = 18  # room left of the text for the chevron
INDENT_STEP: Final = 22  # per level of nesting inside a card
TAG_SPACE: Final = 56  # room kept right of the text for the page tag
TAG_FONT_PX: Final = 12
IMAGE_MAX_HEIGHT: Final = 360
IMAGE_GAP: Final = 8  # between a picture and its caption
LEADING: Final = 0.3  # extra space between lines of text, times the font size
MATCH_BAR_WIDTH: Final = 3.0  # the accent bar left of the row holding the current match


class RowKind(StrEnum):
    CHAPTER = "chapter"  # the note's big title
    HEADING = "heading"  # a section title on the page
    BLOCK_TITLE = "block_title"  # the coloured title at the top of a card
    LINE = "line"  # body text
    CHIP = "chip"  # a short line right under the chapter, such as a course code
    IMAGE = "image"  # a picture with its caption


# Font size (times the reader's text size), weight, padding above and below the text.
_LOOK: Final[dict[RowKind, tuple[float, QFont.Weight, int, int]]] = {
    RowKind.CHAPTER: (2.0, QFont.Weight.DemiBold, 4, 12),
    RowKind.HEADING: (1.35, QFont.Weight.DemiBold, 18, 8),
    RowKind.BLOCK_TITLE: (1.05, QFont.Weight.DemiBold, 4, 2),
    RowKind.LINE: (1.0, QFont.Weight.Normal, 2, 2),
    RowKind.CHIP: (0.95, QFont.Weight.DemiBold, 2, 10),
    RowKind.IMAGE: (0.9, QFont.Weight.Normal, 6, 6),
}
CHIP_PAD_X: Final = 12
CHIP_PAD_Y: Final = 6


def badge_text(count: int) -> str:
    return f"[+{count:,}]"


def page_tag_text(page: int) -> str:
    return f"p. {page}"


class RowHost(Protocol):
    """What a row asks of the view holding it."""

    def toggle(self, node_id: int) -> None: ...

    def open_page(self, node_id: int) -> None: ...

    def move_focus(self, row: NodeRow, step: int) -> None: ...

    def focus_parent(self, row: NodeRow) -> None: ...

    def focus_first_child(self, row: NodeRow) -> None: ...


class NodeRow(QWidget):
    def __init__(
        self,
        item: TreeNode,
        kind: RowKind,
        host: RowHost,
        *,
        indent: int = 0,
        text_size: int = 16,
        show_page: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._item = item
        self._kind = kind
        self._host = host
        self._indent = indent
        self._show_page = show_page and item.node.source_page is not None
        self._collapsed = False
        self._hidden_count = 0
        self._hover = False
        self._highlights: list[tuple[int, int]] = []  # (start, length) in the text
        self._current_highlight: int | None = None  # index into _highlights
        self._font = QFont(self.font())
        self._tag_font = QFont(self.font())
        self._layout_cache: tuple[int, QTextLayout, float] | None = None
        self._heights: dict[int, float] = {}  # text height by text width
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setMouseTracking(True)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.set_text_size(text_size)
        self._update_accessible()

    # State

    @property
    def item(self) -> TreeNode:
        return self._item

    @property
    def node_id(self) -> int:
        return self._item.node.id

    @property
    def kind(self) -> RowKind:
        return self._kind

    @property
    def text(self) -> str:
        return self._item.node.content

    @property
    def has_children(self) -> bool:
        return bool(self._item.children)

    @property
    def collapsed(self) -> bool:
        return self._collapsed

    @property
    def page(self) -> int | None:
        return self._item.node.source_page if self._show_page else None

    def badge(self) -> str:
        """The ``[+N]`` badge, or "" while expanded."""
        return badge_text(self._hidden_count) if self._collapsed else ""

    def page_tag(self) -> str:
        """The page tag's text, or "" if the node has no page to show."""
        page = self.page
        return "" if page is None else page_tag_text(page)

    def tag_visible(self) -> bool:
        return bool(self.page_tag()) and (self._hover or self.hasFocus())

    def chevron_visible(self) -> bool:
        return self.has_children and (self._collapsed or self._hover or self.hasFocus())

    def set_collapsed(self, collapsed: bool, hidden_count: int) -> None:
        if (collapsed, hidden_count) == (self._collapsed, self._hidden_count):
            return
        self._collapsed, self._hidden_count = collapsed, hidden_count
        self._forget_layout()
        self._update_accessible()
        self.updateGeometry()
        self.update()

    @property
    def highlights(self) -> list[tuple[int, int]]:
        """The search matches shown, as ``(start, length)`` in the text."""
        return list(self._highlights)

    @property
    def current_highlight(self) -> int | None:
        """Which of ``highlights`` is the current match, if one here is."""
        return self._current_highlight

    @property
    def holds_current_match(self) -> bool:
        """True while the current search match is in this row: the row is tinted."""
        return self._current_highlight is not None

    def set_highlights(self, spans: Sequence[tuple[int, int]], current: int | None = None) -> None:
        """Show search matches; ``current`` indexes the one Enter went to, and tints the
        row. No spans clears them. The text is not laid out again: only painted."""
        spans = list(spans)
        if current is not None and not 0 <= current < len(spans):
            current = None
        if (spans, current) == (self._highlights, self._current_highlight):
            return
        self._highlights, self._current_highlight = spans, current
        self._update_accessible()
        self.update()

    def set_text_size(self, size: int) -> None:
        scale, weight, _, _ = _LOOK[self._kind]
        self._font.setPixelSize(max(round(size * scale), 8))
        self._font.setWeight(weight)
        self._tag_font.setPixelSize(TAG_FONT_PX)
        self._forget_layout()
        self.updateGeometry()
        self.update()

    def _forget_layout(self) -> None:
        self._layout_cache = None
        self._heights = {}

    def _update_accessible(self) -> None:
        self.setAccessibleName(self.text or self._kind.value)
        parts = []
        if self._collapsed:
            parts.append(f"collapsed, {self._hidden_count} hidden")
        elif self.has_children:
            parts.append("expanded")
        if self.page is not None:
            parts.append(f"page {self.page}")
        if self.holds_current_match:
            parts.append("current search match")
        self.setAccessibleDescription(", ".join(parts))

    # Geometry

    def _text_left(self) -> int:
        return self._indent + GUTTER

    def _text_width(self, width: int) -> float:
        right = TAG_SPACE if self.page is not None else 8
        return max(float(width - self._text_left() - right), 40.0)

    def _padding(self) -> tuple[int, int]:
        _, _, top, bottom = _LOOK[self._kind]
        return top, bottom

    def _text_layout(self, width: float) -> tuple[QTextLayout, float]:
        """The laid-out text (with the badge) and its height, for a text area ``width``."""
        key = round(width)
        if self._layout_cache is not None and self._layout_cache[0] == key:
            return self._layout_cache[1], self._layout_cache[2]
        text = self.text
        badge = self.badge()
        full = f"{text}  {badge}" if badge and text else (badge or text)
        layout = QTextLayout(full, self._font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        if badge:
            muted = QTextCharFormat()
            muted.setForeground(QColor(current_tokens().text_muted))
            muted.setFontWeight(QFont.Weight.Normal)
            span = QTextLayout.FormatRange()
            span.start, span.length, span.format = len(full) - len(badge), len(badge), muted
            layout.setFormats([span])
        if self._kind is RowKind.CHIP:
            width -= 2 * CHIP_PAD_X
        leading = round(self._font.pixelSize() * LEADING)
        y = 0.0
        layout.beginLayout()
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(max(width, 10.0))
            line.setPosition(QPointF(0, y + leading / 2))
            y += line.height() + leading
        layout.endLayout()
        if y == 0:  # empty text: still one line high
            y = QFontMetricsF(self._font).height() + leading
        if self._kind is RowKind.CHIP:
            y += 2 * CHIP_PAD_Y
        self._layout_cache = (key, layout, y)
        if len(self._heights) > 8:
            self._heights.clear()
        self._heights[key] = y
        return layout, y

    def _text_height(self, width: float) -> float:
        """The height of the text laid out ``width`` wide, without keeping the layout."""
        known = self._heights.get(round(width))
        return known if known is not None else self._text_layout(width)[1]

    def _content_height(self, width: int) -> float:
        return self._text_height(self._text_width(width))

    def hasHeightForWidth(self) -> bool:  # noqa: N802 (Qt name)
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802 (Qt name)
        top, bottom = self._padding()
        return round(top + self._content_height(width) + bottom + 0.5)

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        # Box layouts ask heightForWidth(sizeHint().width()): use the width the row has (the
        # view sizes rows before they are laid out), so no extra width gets laid out.
        width = max(self.width(), 100)
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        return QSize(GUTTER + 80, 16)

    def _first_line_box(self) -> QRectF:
        """Where the first line of text sits: chevron and tag centre on it."""
        top, _ = self._padding()
        layout, _ = self._text_layout(self._text_width(self.width()))
        height = layout.lineAt(0).height() if layout.lineCount() else 20.0
        if self._kind is RowKind.CHIP:
            top += CHIP_PAD_Y
        leading = round(self._font.pixelSize() * LEADING)
        return QRectF(0, top + leading / 2, self.width(), height)

    def chevron_rect(self) -> QRectF:
        line = self._first_line_box()
        size = 16.0
        return QRectF(self._indent + (GUTTER - size) / 2, line.center().y() - size / 2, size, size)

    def _text_origin(self) -> QPointF:
        """Where the text layout is drawn, in row coordinates."""
        top, _ = self._padding()
        left = float(self._text_left())
        if self._kind is RowKind.CHIP:
            return QPointF(left + CHIP_PAD_X, top + CHIP_PAD_Y)
        return QPointF(left, top)

    def span_rect(self, start: int, length: int) -> QRectF:
        """Where ``length`` characters from ``start`` are drawn, in row coordinates. A span
        that wraps gives its part on the first line."""
        layout, _ = self._text_layout(self._text_width(self.width()))
        end = min(start + length, len(layout.text()))
        line = layout.lineForTextPosition(start)
        if not line.isValid() or end <= start:
            return QRectF()
        end = min(end, line.textStart() + line.textLength())
        x1, x2 = _cursor_x(line, start), _cursor_x(line, end)
        origin = self._text_origin()
        return QRectF(origin.x() + x1, origin.y() + line.y(), x2 - x1, line.height())

    def badge_rect(self) -> QRectF:
        badge = self.badge()
        if not badge:
            return QRectF()
        layout, _ = self._text_layout(self._text_width(self.width()))
        return self.span_rect(len(layout.text()) - len(badge), len(badge))

    def tag_rect(self) -> QRectF:
        if self.page is None:
            return QRectF()
        metrics = QFontMetricsF(self._tag_font)
        width = metrics.horizontalAdvance(self.page_tag()) + 14
        height = metrics.height() + 6
        line = self._first_line_box()
        return QRectF(self.width() - width - 6, line.center().y() - height / 2, width, height)

    # Painting

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt name)
        tokens = current_tokens()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.holds_current_match:
                self._paint_match_tint(painter)
            if self.hasFocus():
                ring = QPen(QColor(tokens.accent), 1.5)
                painter.setPen(ring)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), 8, 8)
            self._paint_content(painter)
            if self.chevron_visible():
                self._paint_chevron(painter)
            if self.tag_visible():
                self._paint_tag(painter)
        finally:
            painter.end()

    def match_tint_rect(self) -> QRectF:
        """The tinted area of the row holding the current match: from its indent on."""
        return QRectF(self.rect()).adjusted(self._indent, 0, 0, 0)

    def _paint_match_tint(self, painter: QPainter) -> None:
        tokens = current_tokens()
        area = self.match_tint_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.accent_soft))
        painter.drawRoundedRect(area, 8, 8)
        bar = QRectF(area.left(), area.top() + 4, MATCH_BAR_WIDTH, max(area.height() - 8, 4))
        painter.setBrush(QColor(tokens.accent))
        painter.drawRoundedRect(bar, MATCH_BAR_WIDTH / 2, MATCH_BAR_WIDTH / 2)

    def _text_colour(self) -> QColor:
        tokens = current_tokens()
        if self._kind is RowKind.BLOCK_TITLE:
            return QColor(tokens.accent)
        if self._kind in (RowKind.CHIP, RowKind.IMAGE):
            return QColor(tokens.text_muted)
        return QColor(tokens.text)

    def _paint_content(self, painter: QPainter) -> None:
        self._paint_text(painter, self._padding()[0])

    def _paint_text(self, painter: QPainter, top: float) -> None:
        tokens = current_tokens()
        width = self._text_width(self.width())
        layout, height = self._text_layout(width)
        left = float(self._text_left())
        if self._kind is RowKind.CHIP:
            lines = (layout.lineAt(i) for i in range(layout.lineCount()))
            natural = max((line.naturalTextWidth() for line in lines), default=0.0)
            chip = QRectF(left, top, min(natural + 2 * CHIP_PAD_X, width), height)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.surface_raised))
            painter.drawRoundedRect(chip, height / 2, height / 2)
            left += CHIP_PAD_X
            top += CHIP_PAD_Y
        painter.setPen(self._text_colour())
        layout.draw(painter, QPointF(left, top), self._highlight_ranges())

    def _highlight_ranges(self) -> list[QTextLayout.FormatRange]:
        """The search matches as selections drawn over the laid-out text."""
        tokens = current_tokens()
        size = len(self.text)
        ranges = []
        for index, (start, length) in enumerate(self._highlights):
            length = min(length, size - start)
            if start < 0 or length <= 0:
                continue
            look = QTextCharFormat()
            if index == self._current_highlight:
                look.setBackground(QColor(tokens.match_current_bg))
                look.setForeground(QColor(tokens.on_match_current))
            else:
                look.setBackground(QColor(tokens.match_bg))
            span = QTextLayout.FormatRange()
            span.start, span.length, span.format = start, length, look
            ranges.append(span)
        return ranges

    def _paint_chevron(self, painter: QPainter) -> None:
        rect = self.chevron_rect()
        colour = QColor(current_tokens().text_muted)
        pen = QPen(colour, 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        c = rect.center()
        path = QPainterPath()
        if self._collapsed:  # pointing right
            path.moveTo(c.x() - 2.5, c.y() - 5)
            path.lineTo(c.x() + 2.5, c.y())
            path.lineTo(c.x() - 2.5, c.y() + 5)
        else:  # pointing down
            path.moveTo(c.x() - 5, c.y() - 2.5)
            path.lineTo(c.x(), c.y() + 2.5)
            path.lineTo(c.x() + 5, c.y() - 2.5)
        painter.drawPath(path)

    def _paint_tag(self, painter: QPainter) -> None:
        tokens = current_tokens()
        rect = self.tag_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.surface_raised))
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        painter.setPen(QColor(tokens.text_muted))
        painter.setFont(self._tag_font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.page_tag())

    # Input

    def _hit(self, point: QPointF) -> str:
        if self.has_children and self.chevron_rect().adjusted(-4, -4, 4, 4).contains(point):
            return "toggle"
        if self._collapsed and self.badge_rect().adjusted(-2, -2, 2, 2).contains(point):
            return "toggle"
        if self.page is not None and self.tag_visible() and self.tag_rect().contains(point):
            return "page"
        return ""

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt name)
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        hit = self._hit(event.position())
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if hit == "toggle":
            self._host.toggle(self.node_id)
        elif hit == "page":
            self._host.open_page(self.node_id)
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt name)
        hand = bool(self._hit(event.position()))
        shape = Qt.CursorShape.PointingHandCursor if hand else Qt.CursorShape.ArrowCursor
        self.setCursor(shape)
        super().mouseMoveEvent(event)

    def enterEvent(self, event: object) -> None:  # noqa: N802 (Qt name)
        self._hover = True
        self.update()

    def leaveEvent(self, event: object) -> None:  # noqa: N802 (Qt name)
        self._hover = False
        self.unsetCursor()
        self.update()

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (Qt name)
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (Qt name)
        super().focusOutEvent(event)
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt name)
        key = event.key()
        plain = not (event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier)
        if not plain:
            super().keyPressEvent(event)
            return
        if key == Qt.Key.Key_Space and self.has_children:
            self._host.toggle(self.node_id)
        elif key == Qt.Key.Key_Left:
            if self.has_children and not self._collapsed:
                self._host.toggle(self.node_id)
            else:
                self._host.focus_parent(self)
        elif key == Qt.Key.Key_Right:
            if self._collapsed:
                self._host.toggle(self.node_id)
            elif self.has_children:
                self._host.focus_first_child(self)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.page is not None:
            self._host.open_page(self.node_id)
        elif key == Qt.Key.Key_Up:
            self._host.move_focus(self, -1)
        elif key == Qt.Key.Key_Down:
            self._host.move_focus(self, 1)
        else:
            super().keyPressEvent(event)
            return
        event.accept()


def _cursor_x(line: object, position: int) -> float:
    """``QTextLine.cursorToX``: PySide6 returns the x alone or with the position."""
    result = line.cursorToX(position)  # type: ignore[attr-defined]
    return float(result[0] if isinstance(result, tuple) else result)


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
        show_page: bool = True,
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
            show_page=show_page,
            parent=parent,
        )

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

    def _content_height(self, width: int) -> float:
        caption = self._text_height(self._text_width(width)) if self.text or self.badge() else 0.0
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
            painter.drawRoundedRect(target, 8, 8)
            painter.setPen(QColor(tokens.text_muted))
            painter.drawText(target, Qt.AlignmentFlag.AlignCenter, "Picture not found")
        if self.text or self.badge():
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

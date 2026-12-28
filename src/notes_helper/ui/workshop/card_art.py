"""How a board looks (task 8.11, ``docs/design/Workshop — Concept maps.svg``): its cards and
lines, drawn in board units on whatever painter is given. The board (``canvas``) and the
small pictures of the boards list (``boards_page``) share it.

``CardArt`` measures and draws one card: a placed row with the note it comes from, one of the
board's own, or a picture, graph, chart, table or equation, which shows itself. A placed row
that was deleted is faint, with its last text.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from PySide6.QtCore import QByteArray, QPointF, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImageReader,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPen,
    QPixmap,
    QPolygonF,
    QTextLayout,
    QTextOption,
)
from PySide6.QtSvg import QSvgRenderer

from notes_helper.core.board import Arrow, Board, Card, PlacedRow, card_name
from notes_helper.core.chart import Chart
from notes_helper.core.drawing import Drawing, read_drawing
from notes_helper.core.equation import render
from notes_helper.core.geometry import Diagram
from notes_helper.core.model import NodeType
from notes_helper.core.table import Table
from notes_helper.ui.chart.drawing import drawing_size, paint_drawing
from notes_helper.ui.diagram.painter import diagram_size
from notes_helper.ui.graph.painter import GraphLook
from notes_helper.ui.icons import icon
from notes_helper.ui.theme import ThemeTokens, current_tokens

RADIUS: Final = 12.0
PAD_X: Final = 14.0
PAD_Y: Final = 11.0
TEXT_WIDTH: Final = 190.0  # the widest a card's text gets before it wraps
MIN_WIDTH: Final = 84.0
MAX_LINES: Final = 6  # the rest is in the preview, or shows while the card is written in
PICTURE: Final = QSizeF(168, 120)
DIAGRAM: Final = QSizeF(240, 180)  # at most: its words keep their size
CHART_WIDTH: Final = 240.0  # wider than a picture: a chart has more words in it
TABLE_ROWS: Final = 4
TABLE_COLUMNS: Final = 3
TEXT_SIZE: Final = 15
SMALL_SIZE: Final = 12
LABEL_SIZE: Final = 13
FAINT: Final = 0.5
HEADINGS: Final = frozenset({NodeType.CHAPTER, NodeType.HEADING, NodeType.BLOCK})
DELETED_TEXT: Final = "Deleted from its note"
ARROW_LENGTH: Final = 9.0
HIT_WIDTH: Final = 14.0  # how near a line a click counts


def text_font(base: QFont, *, bold: bool = False, size: int = TEXT_SIZE) -> QFont:
    font = QFont(base)
    font.setPixelSize(size)
    font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    return font


def wrap(text: str, font: QFont, width: float, most: int) -> tuple[list[str], float]:
    """``text`` in at most ``most`` lines of ``width``, the last ending in "…" if there is
    more, and the width it takes."""
    metrics = QFontMetricsF(font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    lines: list[str] = []
    more = False
    for paragraph in text.split("\n"):
        if len(lines) == most:
            more = True
            break
        layout = QTextLayout(paragraph, font)
        layout.setTextOption(option)
        layout.beginLayout()
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLineWidth(width)
            start = line.textStart()
            if len(lines) == most - 1 and start + line.textLength() < len(paragraph):
                rest = paragraph[start:]
                lines.append(metrics.elidedText(rest, Qt.TextElideMode.ElideRight, width))
                break
            lines.append(paragraph[start : start + line.textLength()].rstrip())
            if len(lines) == most:
                break
        layout.endLayout()
        if not paragraph:
            lines.append("")
    if more and not lines[-1].endswith("…"):
        lines[-1] = metrics.elidedText(
            lines[-1] + " …", Qt.TextElideMode.ElideRight, width
        ).rstrip()
    widest = max((metrics.horizontalAdvance(line) for line in lines), default=0.0)
    return lines, math.ceil(widest)


@dataclass(frozen=True)
class CardLook:
    """How a card is marked now."""

    focused: bool = False
    chosen: bool = False
    target: bool = False  # the card a line being drawn would join


class CardArt:
    """One card, measured and ready to draw. Made again when its text, its row or the theme
    changes (``CardArts``)."""

    def __init__(
        self,
        card: Card,
        row: PlacedRow | None,
        base: QFont,
        image_path: Callable[[str], Path],
        math_font: str | None = None,
    ) -> None:
        self.own = card.own
        self.deleted = not card.own and (row is None or row.deleted)
        self.type = card.type if card.own else (row.type if row is not None else NodeType.LINE)
        self.content = card.text if card.own else (row.content if row is not None else "")
        self.origin = "" if card.own else (row.note_title if row is not None else "")
        if self.deleted:
            self.origin = DELETED_TEXT
        self._base = base
        self._bold = self.type in HEADINGS and not card.own
        self._picture: QPixmap | None = None
        self._graph: Drawing | None = None
        self._equation: QSvgRenderer | None = None
        self._cells: list[list[str]] = []
        self._widths: list[float] = []
        self._header = False
        self._art = QSizeF()  # the picture, graph, equation or table above the text
        tokens = current_tokens()
        text = self.content
        image = card.image_path if card.own else (row.image_path if row is not None else None)
        graph = card.graph if card.own else (row.graph if row is not None else None)
        if self.type is NodeType.IMAGE:
            if graph is not None:
                self._graph = read_drawing(graph)
                wide = CHART_WIDTH if isinstance(self._graph, Chart) else PICTURE.width()
                if isinstance(self._graph, Diagram):
                    self._art = diagram_size(self._graph, DIAGRAM.width(), DIAGRAM.height())
                else:
                    self._art = drawing_size(self._graph, wide)
            elif image is not None:
                self._load(image_path(image))
            if self._art.isEmpty():
                text = card_name(self.type, text)
        elif self.type is NodeType.TABLE:
            text = self._read_table()
        elif self.type is NodeType.EQUATION:
            drawn = render(text, float(TEXT_SIZE), tokens.text, math_font) if text else None
            if drawn is not None and drawn.ok:
                renderer = QSvgRenderer(QByteArray(drawn.svg.encode("utf-8")))
                size = renderer.viewBoxF().size()
                if renderer.isValid() and size.width() > 0 and size.height() > 0:
                    self._equation = renderer
                    self._art = size * min(1.0, 260.0 / size.width())
                    text = ""
        self._font = text_font(base, bold=self._bold)
        self._small = text_font(base, size=SMALL_SIZE)
        self._lines, wide = wrap(text, self._font, TEXT_WIDTH, MAX_LINES) if text else ([], 0.0)
        if not self._lines and self._art.isEmpty():
            self._lines = [""]
        self._line_height = math.ceil(QFontMetricsF(self._font).height()) + 1
        self._small_height = math.ceil(QFontMetricsF(self._small).height())
        origin_wide = QFontMetricsF(self._small).horizontalAdvance(self.origin) + 18
        inside = max(wide, self._art.width())
        if self.origin:
            inside = max(inside, min(origin_wide, max(inside, 130.0)))
        height = 2 * PAD_Y + len(self._lines) * self._line_height
        if not self._art.isEmpty():
            height += self._art.height() + (8 if self._lines else 0)
        if self.origin:
            height += self._small_height + 4
        self.size = QSizeF(
            math.ceil(max(inside + 2 * PAD_X, MIN_WIDTH)), math.ceil(max(height, 40.0))
        )

    def _load(self, path: Path) -> None:
        reader = QImageReader(str(path))
        natural = reader.size()
        if not natural.isValid():
            return
        shown = QSizeF(natural)
        if shown.width() > PICTURE.width() or shown.height() > PICTURE.height():
            shown.scale(PICTURE, Qt.AspectRatioMode.KeepAspectRatio)
        sharp = QSize(round(shown.width() * 2), round(shown.height() * 2))  # zoomed to 200 %
        if sharp.width() < natural.width():
            reader.setScaledSize(sharp)
        picture = QPixmap.fromImage(reader.read())
        if not picture.isNull():
            self._picture, self._art = picture, shown

    def _read_table(self) -> str:
        """The table's first cells. Returns the line under them: what is left out."""
        table = Table.from_json(self.content)
        self._header = table.header
        metrics = QFontMetricsF(text_font(self._base, size=LABEL_SIZE))
        rows = [
            [" ".join(cell.split("\n")) for cell in row[:TABLE_COLUMNS]]
            for row in table.rows[:TABLE_ROWS]
        ]
        self._widths = [
            min(max(metrics.horizontalAdvance(row[c]) for row in rows) + 14, 90.0)
            for c in range(len(rows[0]))
        ]
        self._cells = [
            [
                metrics.elidedText(text, Qt.TextElideMode.ElideRight, wide - 12)
                for text, wide in zip(row, self._widths, strict=True)
            ]
            for row in rows
        ]
        self._art = QSizeF(sum(self._widths), 24.0 * len(rows))
        if table.row_count <= TABLE_ROWS and table.column_count <= TABLE_COLUMNS:
            return ""
        return f"{table.row_count} × {table.column_count} table"  # noqa: RUF001

    def name(self) -> str:
        """The card in one line, for a hint or a screen reader."""
        return card_name(self.type, self.content)

    def text_rect(self, box: QRectF) -> QRectF:
        """Where the text is in a card drawn in ``box``: what the editor covers."""
        return box.adjusted(PAD_X, PAD_Y, -PAD_X, -PAD_Y)

    def paint(self, painter: QPainter, box: QRectF, look: CardLook) -> None:
        tokens = current_tokens()
        painter.save()
        if self.deleted:
            painter.setOpacity(painter.opacity() * FAINT)
        edge = QPen(QColor(tokens.border), 1)
        if self.deleted:
            edge = QPen(QColor(tokens.text_muted), 1.5, Qt.PenStyle.DashLine)
        painter.setPen(edge)
        painter.setBrush(QColor(tokens.accent_soft if self.own else tokens.surface))
        painter.drawRoundedRect(box, RADIUS, RADIUS)
        inside = box.adjusted(PAD_X, PAD_Y, -PAD_X, -PAD_Y)
        top = inside.top()
        if not self._art.isEmpty():
            left = box.center().x() - self._art.width() / 2
            self._paint_art(painter, QRectF(QPointF(left, top), self._art), tokens)
            top += self._art.height() + (8 if self._lines else 0)
        painter.setFont(self._font)
        painter.setPen(QColor(tokens.text))
        ascent = QFontMetricsF(self._font).ascent()
        for line in self._lines:
            painter.drawText(QPointF(inside.left(), top + ascent), line)
            top += self._line_height
        painter.restore()
        if self.origin:
            self._paint_origin(painter, QPointF(inside.left(), top + 4), inside.width(), tokens)
        self._paint_marks(painter, box, look, tokens)

    def _paint_origin(
        self, painter: QPainter, at: QPointF, width: float, tokens: ThemeTokens
    ) -> None:
        painter.save()
        colour = tokens.danger if self.deleted else tokens.text_muted
        name = "warning" if self.deleted else "view_notes"
        picture = icon(name, colour, 24).pixmap(24, 24)
        side = 13.0
        middle = at.y() + self._small_height / 2
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawPixmap(
            QRectF(at.x(), middle - side / 2, side, side), picture, QRectF(picture.rect())
        )
        painter.setFont(self._small)
        painter.setPen(QColor(colour))
        metrics = QFontMetricsF(self._small)
        text = metrics.elidedText(self.origin, Qt.TextElideMode.ElideRight, width - 18)
        painter.drawText(QPointF(at.x() + 18, at.y() + metrics.ascent()), text)
        painter.restore()

    def _paint_marks(
        self, painter: QPainter, box: QRectF, look: CardLook, tokens: ThemeTokens
    ) -> None:
        accent = QColor(tokens.accent)
        painter.save()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if look.focused or look.chosen:
            painter.setPen(QPen(accent, 2))
            painter.drawRoundedRect(box, RADIUS, RADIUS)
        if look.target:
            painter.setPen(QPen(accent, 1.5, Qt.PenStyle.DashLine))
            painter.drawRoundedRect(box.adjusted(-5, -5, 5, 5), RADIUS + 4, RADIUS + 4)
        painter.restore()

    def _paint_art(self, painter: QPainter, rect: QRectF, tokens: ThemeTokens) -> None:
        if self._picture is not None:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            clip = QPainterPath()
            clip.addRoundedRect(rect, 6, 6)
            painter.setClipPath(clip, Qt.ClipOperation.IntersectClip)
            painter.drawPixmap(rect, self._picture, QRectF(self._picture.rect()))
            painter.restore()
        elif self._graph is not None:
            paint_drawing(painter, rect, self._graph, GraphLook.of(tokens), self._base)
        elif self._equation is not None:
            self._equation.render(painter, rect)
        elif self._cells:
            self._paint_table(painter, rect, tokens)

    def _paint_table(self, painter: QPainter, rect: QRectF, tokens: ThemeTokens) -> None:
        painter.save()
        for r, row in enumerate(self._cells):
            left = rect.left()
            painter.setFont(text_font(self._base, bold=self._header and r == 0, size=LABEL_SIZE))
            for text, wide in zip(row, self._widths, strict=True):
                cell = QRectF(left, rect.top() + 24.0 * r, wide, 24.0)
                painter.setPen(QPen(QColor(tokens.border), 1))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(cell)
                painter.setPen(QColor(tokens.text))
                painter.drawText(
                    cell.adjusted(6, 0, -4, 0),
                    int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                    text,
                )
                left += wide
        painter.restore()


class CardArts:
    """The drawings of a board's cards, each kept until something in it changes."""

    def __init__(
        self,
        font: QFont,
        image_path: Callable[[str], Path],
        math_font: str | None = None,
    ) -> None:
        self._font = font
        self.image_path = image_path
        self._math_font = math_font
        self._kept: dict[object, CardArt] = {}

    def clear(self) -> None:
        self._kept.clear()

    def of(self, card: Card, rows: Mapping[int, PlacedRow]) -> CardArt:
        row = None if card.source is None else rows.get(card.source)
        key = (
            (row, "placed") if not card.own else (card.text, card.type, card.image_path, card.graph)
        )
        art = self._kept.get(key)
        if art is None:
            if len(self._kept) > 1000:
                self._kept.clear()
            art = CardArt(card, row, self._font, self.image_path, self._math_font)
            self._kept[key] = art
        return art

    def size(self, card: Card, rows: Mapping[int, PlacedRow]) -> tuple[float, float]:
        size = self.of(card, rows).size
        return (size.width(), size.height())

    def box(self, card: Card, rows: Mapping[int, PlacedRow]) -> QRectF:
        size = self.of(card, rows).size
        return QRectF(card.x - size.width() / 2, card.y - size.height() / 2, *size.toTuple())


# Lines


@dataclass(frozen=True)
class Curve:
    """A line's way from one card to another, in board units."""

    path: QPainterPath
    start: QPointF
    end: QPointF
    middle: QPointF
    start_way: QPointF  # pointing out of the card it starts at, one unit long
    end_way: QPointF

    def near(self, point: QPointF, zoom: float) -> bool:
        stroker = QPainterPathStroker()
        stroker.setWidth(HIT_WIDTH / max(zoom, 0.1))
        return stroker.createStroke(self.path).contains(point)


def side_points(box: QRectF) -> tuple[tuple[QPointF, QPointF], ...]:
    """The middle of each side of a card and the way out of it: where a line is drawn from."""
    centre = box.center()
    return (
        (QPointF(centre.x(), box.top()), QPointF(0, -1)),
        (QPointF(box.right(), centre.y()), QPointF(1, 0)),
        (QPointF(centre.x(), box.bottom()), QPointF(0, 1)),
        (QPointF(box.left(), centre.y()), QPointF(-1, 0)),
    )


def curve_between(first: QRectF, second: QRectF) -> Curve:
    """From the side of one card that faces the other, to the side that faces back."""
    across = second.center().x() - first.center().x()
    down = second.center().y() - first.center().y()
    beside = max(second.left() - first.right(), first.left() - second.right())
    above = max(second.top() - first.bottom(), first.top() - second.bottom())
    if beside >= above:
        sides = (1, 3) if across >= 0 else (3, 1)
    else:
        sides = (2, 0) if down >= 0 else (0, 2)
    start, start_way = side_points(first)[sides[0]]
    end, end_way = side_points(second)[sides[1]]
    return curve_to(start, start_way, end, end_way)


def curve_to(start: QPointF, start_way: QPointF, end: QPointF, end_way: QPointF) -> Curve:
    along = abs((end.x() - start.x()) * start_way.x() + (end.y() - start.y()) * start_way.y())
    pull = min(max(along * 0.5, 24.0), 140.0)
    path = QPainterPath(start)
    path.cubicTo(start + start_way * pull, end + end_way * pull, end)
    return Curve(path, start, end, path.pointAtPercent(0.5), start_way, end_way)


def paint_line(
    painter: QPainter,
    curve: Curve,
    arrow: Arrow = Arrow.NONE,
    *,
    chosen: bool = False,
    dashed: bool = False,
) -> None:
    """Draw a line and its arrowheads. Its label goes over the cards (``paint_label``)."""
    tokens = current_tokens()
    colour = QColor(tokens.accent if chosen or dashed else tokens.text_muted)
    painter.save()
    pen = QPen(colour, 2.4 if chosen else 1.6)
    if dashed:
        pen.setStyle(Qt.PenStyle.DashLine)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(curve.path)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(colour)
    if arrow in (Arrow.TO, Arrow.BOTH):
        painter.drawPolygon(_arrowhead(curve.end, curve.end_way))
    if arrow in (Arrow.FROM, Arrow.BOTH):
        painter.drawPolygon(_arrowhead(curve.start, curve.start_way))
    painter.restore()


def paint_label(
    painter: QPainter, label: str, box: QRectF, font: QFont, ground: str, colour: str
) -> None:
    """A line's label in ``box`` (``label_box``), clear of the line behind it."""
    painter.save()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(ground))
    painter.drawRoundedRect(box, 6, 6)
    painter.setFont(font)
    painter.setPen(QColor(colour))
    lines, _ = wrap(label, font, TEXT_WIDTH, 3)
    painter.drawText(box, int(Qt.AlignmentFlag.AlignCenter), "\n".join(lines))
    painter.restore()


def label_box(label: str, middle: QPointF, font: QFont) -> QRectF:
    lines, wide = wrap(label, font, TEXT_WIDTH, 3)
    high = QFontMetricsF(font).lineSpacing() * len(lines)
    box = QRectF(0, 0, wide + 14, high + 4)
    box.moveCenter(middle)
    return box


def _arrowhead(tip: QPointF, way: QPointF) -> QPolygonF:
    """An arrowhead with its point at ``tip``, on a side of a card facing ``way``."""
    back = tip + way * ARROW_LENGTH
    aside = QPointF(-way.y(), way.x()) * (ARROW_LENGTH * 0.55)
    return QPolygonF([tip, back + aside, back - aside])


# A whole board, small


def paint_small(
    painter: QPainter,
    rect: QRectF,
    board: Board,
    rows: Mapping[int, PlacedRow],
    arts: CardArts,
) -> None:
    """The board's shape in ``rect``: cards as plain boxes, and the lines between them."""
    if not board.cards:
        return
    tokens = current_tokens()
    boxes = {card.id: arts.box(card, rows) for card in board.cards}
    whole = QRectF()
    for box in boxes.values():
        whole = whole.united(box)
    zoom = min(rect.width() / whole.width(), rect.height() / whole.height(), 0.5)
    painter.save()
    painter.translate(rect.center())
    painter.scale(zoom, zoom)
    painter.translate(-whole.center())
    painter.setPen(QPen(QColor(tokens.text_muted), 1.0 / zoom))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for line in board.lines:
        painter.drawPath(curve_between(boxes[line.start], boxes[line.end]).path)
    painter.setPen(QPen(QColor(tokens.border), 1.0 / zoom))
    for card in board.cards:
        painter.setBrush(QColor(tokens.accent_soft if card.own else tokens.surface_raised))
        painter.drawRoundedRect(boxes[card.id], RADIUS, RADIUS)
    painter.restore()

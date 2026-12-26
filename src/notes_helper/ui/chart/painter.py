"""Draws a chart (task 9.21, ``docs/design/Reader — Charts.svg``): in a note, the pop-up, both
exports and on a concept map's card, always from its cells and so sharp at any size.

Our own painter, as for graphs, and in a graph's colours (``GraphLook``). Colour is never the
only sign: the columns of a chart have a legend in their own order, each line a marker of its
own shape, and the slices of a pie their names beside them. Text is in the text colours, never
in a column's.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)

from notes_helper.core.chart import (
    Chart,
    ChartKind,
    ChartRead,
    Slice,
    number_text,
    read_chart,
    scale,
    share_text,
)
from notes_helper.ui.graph.painter import GraphLook

NOTE_WIDTH: Final = 480.0  # a chart in a note, at most, in px
NOTE_SHAPE: Final = 300 / 480
LEAST_WIDTH: Final = 320.0  # narrower than this, all of it is drawn smaller
PAD: Final = 18.0
HEAD: Final = 44.0  # over the plot, for the legend or the column's name
NAME_SIZE: Final = 13
NUMBER_SIZE: Final = 12
SLICE_SIZE: Final = 14
BAR: Final = 30.0  # px wide at most, with one column of numbers, and
GROUPED_BAR: Final = 24.0  # with more
GAP: Final = 2.0  # between the bars of a row, and between slices
LINE: Final = 2.5
MARKER: Final = 4.5  # the size of a line's markers, from the middle
MARKERS_APART: Final = 40.0  # px, once there is no room for one on every point
WRAP_FROM: Final = 56.0  # px for each row: from here a long name takes two lines
LABEL_SPACE: Final = 23.0  # between the names beside a pie
OTHER: Final = 0.5  # how opaque the grey slice is

Side = Qt.AlignmentFlag


def chart_size(room: float) -> QSizeF:
    """The size of a chart in a note, ``room`` px wide at most."""
    width = max(min(room, NOTE_WIDTH), 1.0)
    return QSizeF(width, max(width * NOTE_SHAPE, 1.0))


def paint_chart(
    painter: QPainter,
    rect: QRectF,
    chart: Chart,
    look: GraphLook,
    *,
    font: QFont | None = None,
    radius: float = 12.0,
    border: bool = True,
) -> None:
    """``chart`` in ``rect``, with ``font`` for its text (None: the painter's)."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.setPen(QPen(QColor(look.border), 1) if border else Qt.PenStyle.NoPen)
    painter.setBrush(QColor(look.ground))
    edge = 0.5 if border else 0.0
    painter.drawRoundedRect(rect.adjusted(edge, edge, -edge, -edge), radius, radius)
    painter.translate(rect.topLeft())
    shrink = min(rect.width() / LEAST_WIDTH, 1.0)
    painter.scale(shrink, shrink)
    size = QSizeF(rect.width() / shrink, rect.height() / shrink)
    read = read_chart(chart)
    drawing = _Drawing(painter, size, read, look, font or painter.font())
    if not read.empty:
        if read.kind is ChartKind.PIE:
            drawing.pie(read.slices())
        else:
            drawing.plot()
    painter.restore()


@dataclass
class _Text:
    font: QFont
    metrics: QFontMetricsF

    def width(self, text: str) -> float:
        return self.metrics.horizontalAdvance(text)

    def cut(self, text: str, width: float) -> str:
        return self.metrics.elidedText(text, Qt.TextElideMode.ElideRight, max(width, 0.0))


@dataclass(frozen=True)
class _Names:
    """The names under the plot: every ``every``th of them, on one or two lines."""

    lines: tuple[tuple[str, ...], ...]
    every: int
    height: int  # in lines


class _Drawing:
    def __init__(
        self, painter: QPainter, size: QSizeF, read: ChartRead, look: GraphLook, font: QFont
    ) -> None:
        self.painter, self.size, self.read, self.look = painter, size, read, look
        self.font = font
        self.name = self._text(NAME_SIZE)
        self.bold = self._text(NAME_SIZE, bold=True)
        self.number = self._text(NUMBER_SIZE)

    def _text(self, size: int, *, bold: bool = False) -> _Text:
        font = QFont(self.font)
        font.setPixelSize(size)
        font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
        font.setItalic(False)
        return _Text(font, QFontMetricsF(font))

    def write(
        self,
        text: str,
        x: float,
        middle: float,
        style: _Text,
        colour: str,
        side: Qt.AlignmentFlag = Side.AlignLeft,
    ) -> None:
        """``text`` on one line about ``middle``, from, up to or around ``x`` (``side``)."""
        wide = style.width(text)
        if side == Side.AlignRight:
            x -= wide
        elif side == Side.AlignHCenter:
            x -= wide / 2
        self.painter.setFont(style.font)
        self.painter.setPen(QColor(colour))
        metrics = style.metrics
        self.painter.drawText(QPointF(x, middle + (metrics.ascent() - metrics.descent()) / 2), text)

    def colour(self, column: int) -> QColor:
        return QColor(self.look.lines[self.read.series[column].colour])

    # The head

    def head(self) -> None:
        """One column of numbers: its name. More: a legend, in the order of the columns."""
        series, room = self.read.series, self.size.width() - 2 * PAD
        if len(series) == 1:
            name = self.bold.cut(series[0].name, room)
            self.write(name, PAD, HEAD / 2, self.bold, self.look.number)
            return
        line = self.read.kind is ChartKind.LINE
        sign, space = (29.0, 18.0) if line else (18.0, 18.0)
        names = [s.name or f"Column {s.column}" for s in series]
        widths = [self.name.width(name) + 1 for name in names]
        spare = room - len(names) * sign - (len(names) - 1) * space
        most = max(widths)
        while sum(min(w, most) for w in widths) > spare and most > 16:
            most -= 4  # the longest names give way first
        x = PAD
        for at, (name, wide) in enumerate(zip(names, widths, strict=True)):
            if line:
                self.painter.setPen(self.line_pen(at))
                self.painter.drawLine(QPointF(x, HEAD / 2), QPointF(x + 22, HEAD / 2))
                self.marker(at, QPointF(x + 11, HEAD / 2), MARKER)
            else:
                self.painter.setPen(Qt.PenStyle.NoPen)
                self.painter.setBrush(self.colour(at))
                self.painter.drawRoundedRect(QRectF(x, HEAD / 2 - 5.5, 11, 11), 3, 3)
            wide = min(wide, most)
            self.write(self.name.cut(name, wide), x + sign, HEAD / 2, self.name, self.look.label)
            x += sign + wide + space

    # Bars and lines

    def plot(self) -> None:
        self.head()
        read, look = self.read, self.look
        ticks = scale(read.low, read.high, 6 if self.size.height() > 400 else 5)
        left = PAD + max(self.number.width(number_text(v)) for v in ticks) + 10
        right = self.size.width() - PAD
        slot = (right - left) / len(read.names)
        names = self.names(slot)
        line = self.number.metrics.height()
        under = 10 + names.height * line + (line + 6 if read.axis else 0) + 8
        top, bottom = HEAD, self.size.height() - under
        numbers = read.kind is ChartKind.BAR and self.numbers_fit(slot)
        if numbers and read.low < 0:  # room for a number under the longest bar below 0
            step = ticks[1] - ticks[0]
            while (read.low - ticks[0]) / (ticks[-1] - ticks[0]) * (bottom - top) < 18:
                ticks = (round(ticks[0] - step, 12), *ticks)

        def height(value: float) -> float:
            return bottom - (value - ticks[0]) / (ticks[-1] - ticks[0]) * (bottom - top)

        for value in ticks:
            y = round(height(value)) + 0.5
            if value:
                self.painter.setPen(QPen(QColor(look.grid), 1))
                self.painter.drawLine(QPointF(left, y), QPointF(right, y))
            self.write(number_text(value), left - 8, y, self.number, look.number, Side.AlignRight)
        if read.kind is ChartKind.BAR:
            self.bars(left, slot, height, numbers=numbers)
        zero = round(height(0)) + 0.5
        self.painter.setPen(QPen(QColor(look.axis), 1))
        self.painter.drawLine(QPointF(left, zero), QPointF(right, zero))
        if read.kind is ChartKind.LINE:
            self.lines(left, slot, height)
        for at, lines in enumerate(names.lines):
            if at % names.every:
                continue
            for n, text in enumerate(lines):
                middle = bottom + 10 + line * (n + 0.5)
                x = left + slot * (at + 0.5)
                self.write(text, x, middle, self.number, look.number, Side.AlignHCenter)
        if read.axis:
            text = self.bold.cut(read.axis, right - left)
            middle = self.size.height() - 8 - line / 2
            self.write(text, (left + right) / 2, middle, self.bold, look.number, Side.AlignHCenter)

    def names(self, slot: float) -> _Names:
        """The rows' names, ``slot`` px each: whole, on two lines, or only some of them."""
        names, style = self.read.names, self.number
        widest = max(map(style.width, names))
        if widest <= slot - 6:
            return _Names(tuple((name,) for name in names), 1, 1)
        if slot >= WRAP_FROM:
            split = tuple(_two_lines(name, slot - 8, style) for name in names)
            return _Names(split, 1, max(map(len, split)))
        room = min(widest, 2 * WRAP_FROM)
        every = min(math.ceil((room + 8) / slot), len(names))
        return _Names(tuple((style.cut(name, room),) for name in names), every, 1)

    def numbers_fit(self, slot: float) -> bool:
        """Whether each bar can have its number: with one column, while they all fit."""
        read = self.read
        if len(read.series) != 1:
            return False
        given = [number_text(v) for v in read.series[0].values if v is not None]
        return max(map(self.bold.width, given)) <= slot - 4

    def bars(
        self, left: float, slot: float, height: Callable[[float], float], *, numbers: bool
    ) -> None:
        series = self.read.series
        count = len(series)
        gap = min(GAP, slot * 0.05)
        wide = min(BAR if count == 1 else GROUPED_BAR, (slot * 0.76 - gap * (count - 1)) / count)
        start = left + (slot - count * wide - (count - 1) * gap) / 2
        for at, one in enumerate(series):
            for row, value in enumerate(one.values):
                if value is None:
                    continue
                x = start + slot * row + at * (wide + gap)
                self.painter.setPen(Qt.PenStyle.NoPen)
                self.painter.setBrush(self.colour(at))
                self.painter.drawPath(_bar(x, wide, height(0), height(value)))
                if numbers:
                    over = height(value) + (-11 if value >= 0 else 11)
                    self.write(
                        number_text(value),
                        x + wide / 2,
                        over,
                        self.bold,
                        self.look.label,
                        Side.AlignHCenter,
                    )

    def line_pen(self, column: int) -> QPen:
        round_ends = Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin
        return QPen(self.colour(column), LINE, Qt.PenStyle.SolidLine, *round_ends)

    def lines(self, left: float, slot: float, height: Callable[[float], float]) -> None:
        """A gap breaks the line. With many rows not every point has its marker, but one that
        stands alone does."""
        every = 1 if slot >= 4 * MARKER else math.ceil(MARKERS_APART / slot)
        marks: list[tuple[int, QPointF]] = []
        for at, one in enumerate(self.read.series):
            runs: list[list[tuple[int, QPointF]]] = [[]]
            for row, value in enumerate(one.values):
                if value is None:
                    runs.append([])
                else:
                    runs[-1].append((row, QPointF(left + slot * (row + 0.5), height(value))))
            self.painter.setPen(self.line_pen(at))
            self.painter.setBrush(Qt.BrushStyle.NoBrush)
            for run in runs:
                if len(run) > 1:
                    self.painter.drawPolyline(QPolygonF([place for _, place in run]))
                marks += [(at, p) for row, p in run if len(run) == 1 or row % every == 0]
        for at, place in marks:
            self.marker(at, place, MARKER)

    def marker(self, column: int, at: QPointF, size: float) -> None:
        """Each column its own shape, by its colour: a circle, a square, a triangle, a diamond
        and a ring, on a thin edge of the ground so that it stands out from the lines."""
        shape = (self.read.series[column].column - 1) % 5
        colour, ground = self.colour(column), QColor(self.look.ground)
        path = QPainterPath()
        x, y = at.x(), at.y()
        if shape == 1:
            side = size * 0.92
            path.addRect(QRectF(x - side, y - side, 2 * side, 2 * side))
        elif shape == 2:
            corners = [(0.0, -1.25), (1.2, 0.85), (-1.2, 0.85)]
            path.addPolygon(QPolygonF([QPointF(x + a * size, y + b * size) for a, b in corners]))
        elif shape == 3:
            corners = [(0.0, -1.35), (1.35, 0.0), (0.0, 1.35), (-1.35, 0.0)]
            path.addPolygon(QPolygonF([QPointF(x + a * size, y + b * size) for a, b in corners]))
        else:
            path.addEllipse(at, size, size)
        path.closeSubpath()
        self.painter.setBrush(Qt.BrushStyle.NoBrush)
        self.painter.setPen(QPen(ground, 3))
        self.painter.drawPath(path)
        self.painter.setPen(Qt.PenStyle.NoPen)
        self.painter.setBrush(colour)
        self.painter.drawPath(path)
        if shape == 4:
            self.painter.setBrush(ground)
            self.painter.drawEllipse(at, size * 0.5, size * 0.5)

    # A pie

    def pie(self, slices: Sequence[Slice]) -> None:
        self.head()
        if not slices:
            return
        bold, plain = self._text(SLICE_SIZE, bold=True), self._text(SLICE_SIZE)
        share = plain.width("100%")
        across, down = self.size.width(), self.size.height()
        beside = 38 + share  # the line to a name, and its share
        most = max(across / 2 - beside - down / 4, 40.0)  # px for a name
        names = [bold.cut(s.name, most) for s in slices]
        widest = max(map(bold.width, names))
        radius = max(min((down - 88) / 2, across / 2 - beside - widest), 24.0)
        centre = QPointF(across / 2, down / 2 + 10)
        box = QRectF(centre.x() - radius, centre.y() - radius, 2 * radius, 2 * radius)
        turned = 0.0
        labels: list[tuple[float, str, str]] = []  # (angle of its middle, name, share)
        for part, name in zip(slices, names, strict=True):
            fill = QColor(self.look.lines[part.colour] if part.colour else self.look.number)
            fill.setAlphaF(1.0 if part.colour else OTHER)
            self.painter.setBrush(fill)
            if len(slices) == 1:
                self.painter.setPen(Qt.PenStyle.NoPen)
                self.painter.drawEllipse(box)
            else:
                path = QPainterPath(centre)  # clockwise, from the top
                path.arcTo(box, 90 - 360 * turned, -360 * part.share)
                path.closeSubpath()
                pen = QPen(QColor(self.look.ground), GAP + 0.5)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                self.painter.setPen(pen)
                self.painter.drawPath(path)
            labels.append((2 * math.pi * (turned + part.share / 2), name, share_text(part.share)))
            turned += part.share
        for side in (1, -1):
            here = [label for label in labels if (math.sin(label[0]) >= 0) == (side == 1)]
            here.sort(key=lambda label: -math.cos(label[0]))
            places = _apart(
                [centre.y() - (radius + 16) * math.cos(label[0]) for label in here],
                HEAD - 8,
                down - PAD,
            )
            for (angle, name, text), y in zip(here, places, strict=True):
                # Moved up or down for its neighbour, a name still stays clear of the pie.
                clear = math.sqrt(max((radius + 16) ** 2 - (y - centre.y()) ** 2, 0.0))
                x = centre.x() + side * max((radius + 16) * abs(math.sin(angle)), clear)
                edge = QPointF(
                    centre.x() + (radius + 3) * math.sin(angle),
                    centre.y() - (radius + 3) * math.cos(angle),
                )
                self.painter.setPen(QPen(QColor(self.look.axis), 1))
                self.painter.setBrush(Qt.BrushStyle.NoBrush)
                end = x + side * 10
                self.painter.drawPolyline(QPolygonF([edge, QPointF(x, y), QPointF(end, y)]))
                wide = bold.width(name) + (6 if name else 0)
                start = end + 6 if side == 1 else end - 6 - wide - plain.width(text)
                self.write(name, start, y, bold, self.look.label)
                self.write(text, start + wide, y, plain, self.look.number)


def _apart(places: list[float], top: float, bottom: float) -> list[float]:
    """``places``, in order from the top, moved until each has room for its line of text."""
    out: list[float] = []
    for y in places:
        out.append(max(y, out[-1] + LABEL_SPACE if out else top))
    low = bottom
    for at in range(len(out) - 1, -1, -1):
        out[at] = min(out[at], low)
        low = out[at] - LABEL_SPACE
    return out


def _bar(x: float, wide: float, foot: float, end: float) -> QPainterPath:
    """A bar from ``foot`` (0 on the scale) to ``end``, with round corners there."""
    corner = min(4.0, abs(foot - end), wide / 2)
    down = corner if end <= foot else -corner
    path = QPainterPath(QPointF(x, foot))
    path.lineTo(x, end + down)
    path.quadTo(QPointF(x, end), QPointF(x + corner, end))
    path.lineTo(x + wide - corner, end)
    path.quadTo(QPointF(x + wide, end), QPointF(x + wide, end + down))
    path.lineTo(x + wide, foot)
    path.closeSubpath()
    return path


def _two_lines(name: str, width: float, style: _Text) -> tuple[str, ...]:
    """``name`` on one line or two, the last one cut short if it still does not fit."""
    if style.width(name) <= width:
        return (name,)
    words = name.split()
    first = words[0] if words else ""
    for at in range(len(words), 0, -1):
        first = " ".join(words[:at])
        if style.width(first) <= width:
            return (first, style.cut(" ".join(words[at:]), width))
    return (style.cut(name, width),)


__all__ = ["chart_size", "paint_chart"]

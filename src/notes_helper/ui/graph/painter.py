"""Draws a graph (task 8.10): on the sketcher's plane, in a note, on a preview, in a PDF and
in the picture of a Markdown export, all with ``paint_graph``.

Our own painter, not a plotting library: ``core.graph.draw`` gives the curves as paths in
graph coordinates, and they are painted as lines, so a graph is sharp at any size and in a
PDF. The colours are the note colours of a set of theme tokens (``GraphLook``), so a graph
follows the theme; the numbers and labels are in the bundled STIX fonts.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Final

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
)
from PySide6.QtSvg import QSvgRenderer

from notes_helper.core.equation import render
from notes_helper.core.graph import (
    COLOURS,
    Drawn,
    Graph,
    GraphRead,
    LineStyle,
    View,
    draw,
    read_graph,
    ticks,
)
from notes_helper.core.graph_expr import number_text
from notes_helper.ui.text_formats import (
    MATH_FAMILIES,
    MATH_ITALIC_FAMILIES,
    code_family,
    load_maths_fonts,
    math_font_file,
)
from notes_helper.ui.theme import ThemeTokens

NOTE_WIDTH: Final = 480  # a graph in a note, at most, in px
NOTE_HEIGHT: Final = 340
NOTE_LINE: Final = 2.5  # the width of a curve in a note, and
PLANE_LINE: Final = 3.0  # on the sketcher's plane
FOCUSED: Final = 1.5  # the line being typed is this much thicker
NUMBER_SIZE: Final = 14
LABEL_SIZE: Final = 18
POINT_LABEL_SIZE: Final = 17
POINT_RADIUS: Final = 6.0
HALO: Final = 0.85  # how opaque the ground behind a number is
PICTURE_SCALE: Final = 2.5  # a picture file has this many pixels for each px
MINUS: Final = "\u2212"

# Dashes and gaps, in px, for a line 3 px wide.
_DASHES: Final = {LineStyle.DASHED: (9.0, 7.0), LineStyle.DOTTED: (0.6, 7.4)}


@dataclass(frozen=True)
class GraphLook:
    """The colours of a graph."""

    ground: str
    border: str
    grid: str
    axis: str
    number: str
    label: str
    lines: dict[str, str]

    @classmethod
    def of(cls, tokens: ThemeTokens, ground: str | None = None) -> GraphLook:
        """The look in ``tokens``, on ``ground`` (None: the window's)."""
        return cls(
            ground=ground or tokens.window_bg,
            border=tokens.border,
            grid=tokens.surface_raised,
            axis=tokens.text_muted,
            number=tokens.text_muted,
            label=tokens.text,
            lines={colour: str(getattr(tokens, f"note_{colour}")) for colour in COLOURS},
        )


def note_size(graph: Graph, room: float) -> QSizeF:
    """The size of a graph in a note, ``room`` px wide at most, in the shape of its view."""
    shape = graph.view.shape
    width = min(room, NOTE_WIDTH, NOTE_HEIGHT / shape)
    return QSizeF(max(width, 1.0), max(width * shape, 1.0))


def maths_font(size: float, *, italic: bool = False) -> QFont:
    load_maths_fonts()
    font = QFont()
    font.setFamilies(MATH_ITALIC_FAMILIES if italic else MATH_FAMILIES)
    font.setItalic(italic)
    font.setPixelSize(max(round(size), 1))
    return font


def code_families() -> list[str]:
    """Fonts for LaTeX and for what to type: the system's own code font, else any."""
    return ["Consolas", "Menlo", code_family()]


def number_label(value: float) -> str:
    """A number as printed, with a real minus sign."""
    return number_text(value).replace("-", MINUS)


@lru_cache(maxsize=64)
def _formula(text: str, size: float, colour: str) -> QByteArray | None:
    drawn = render(text, size, colour, math_font_file())
    return QByteArray(drawn.svg.encode("utf-8")) if drawn.ok else None


_MATHS: Final = re.compile(r"\$([^$]+)\$")


class Label:
    """An axis label: one letter in maths italic, ``$...$`` typeset, other text as it is."""

    def __init__(self, text: str, size: float, colour: str) -> None:
        self.text = " ".join(text.split())
        self.colour = colour
        letter = len(self.text) == 1 and self.text.isalpha()
        self.font = maths_font(size, italic=letter)
        self.svg: QSvgRenderer | None = None
        if "$" in self.text:
            made = _formula(_as_formula(self.text), size, colour)
            svg = QSvgRenderer(made) if made is not None else None
            self.svg = svg if svg is not None and svg.isValid() else None
        metrics = QFontMetricsF(self.font)
        self.width = metrics.horizontalAdvance(self.text)
        self.ascent = size * 0.75
        self.descent = size * 0.25
        if self.svg is not None:
            shown = QSizeF(self.svg.defaultSize())
            self.width, self.ascent, self.descent = shown.width(), shown.height() * 0.75, 0.0
            self.descent = shown.height() - self.ascent

    def paint(self, painter: QPainter, x: float, baseline: float) -> None:
        if self.svg is not None:
            height = self.ascent + self.descent
            self.svg.render(painter, QRectF(x, baseline - self.ascent, self.width, height))
            return
        painter.setFont(self.font)
        painter.setPen(QColor(self.colour))
        painter.drawText(QPointF(x, baseline), self.text)

    def box(self, x: float, baseline: float) -> QRectF:
        return QRectF(x - 4, baseline - self.ascent - 3, self.width + 8, self.ascent + 10)


def _as_formula(text: str) -> str:
    r"""``speed in $m\,s^{-1}$`` as one formula, its words upright."""
    parts: list[str] = []
    at = 0
    for match in _MATHS.finditer(text):
        if before := text[at : match.start()]:
            parts.append(rf"\text{{{before}}}")
        parts.append(match[1])
        at = match.end()
    if rest := text[at:]:
        parts.append(rf"\text{{{rest}}}")
    return "".join(parts)


class Places:
    """Where the points of a view are on a rectangle."""

    def __init__(self, view: View, rect: QRectF) -> None:
        self.view = view
        self.rect = rect

    def x(self, value: float) -> float:
        return self.rect.left() + (value - self.view.x_min) / self.view.width * self.rect.width()

    def y(self, value: float) -> float:
        return self.rect.top() + (self.view.y_max - value) / self.view.height * self.rect.height()

    def point(self, place: tuple[float, float]) -> QPointF:
        return QPointF(self.x(place[0]), self.y(place[1]))


def curve_pen(colour: str, style: LineStyle, width: float) -> QPen:
    pen = QPen(QColor(colour), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    if style in _DASHES:
        # A pen counts dashes in its own widths; a round end adds one width to a dash.
        pen.setDashPattern([length / 3.0 for length in _DASHES[style]])
    return pen


def paint_graph(
    painter: QPainter,
    rect: QRectF,
    graph: Graph,
    look: GraphLook,
    *,
    read: GraphRead | None = None,
    line_width: float = NOTE_LINE,
    radius: float = 12.0,
    detail: bool = True,
    focused: int | None = None,
    border: bool = True,
    label_right: float = 18.0,
) -> None:
    """``graph`` in ``rect``, all of its view and nothing stretched. ``detail``: with its
    numbers and labels (a small preview has none). ``focused``: the line drawn thicker.
    ``label_right``: how far the x label stays from the right side."""
    said = read or read_graph(graph)
    view = graph.view.fitted(rect.width(), rect.height())
    places = Places(view, rect)
    shape = QPainterPath()
    shape.addRoundedRect(rect, radius, radius)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.fillPath(shape, QColor(look.ground))
    painter.save()
    painter.setClipPath(shape, Qt.ClipOperation.IntersectClip)
    _paint_axes(painter, places, graph, look, detail, label_right)
    drawn = draw(graph, said, view, rect.width(), rect.height())
    for line in sorted(drawn, key=lambda d: d.index == focused):
        width = line_width * (FOCUSED if line.index == focused else 1.0)
        painter.setPen(curve_pen(look.lines[line.colour], line.style, width))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for path in line.paths:
            painter.drawPolyline(QPolygonF([places.point(p) for p in path]))
    for line in drawn:
        _paint_points(painter, places, line, look, line_width, detail)
    painter.restore()
    if border:
        painter.setPen(QPen(QColor(look.border), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    painter.restore()


def _paint_axes(
    painter: QPainter,
    places: Places,
    graph: Graph,
    look: GraphLook,
    detail: bool,
    label_right: float,
) -> None:
    rect, view = places.rect, places.view
    across = ticks(view.x_min, view.x_max, rect.width())
    up = ticks(view.y_min, view.y_max, rect.height())
    if graph.grid:
        painter.setPen(QPen(QColor(look.grid), 1))
        for value in across.grid if detail else across.numbers:
            x = places.x(value)
            painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
        for value in up.grid if detail else up.numbers:
            y = places.y(value)
            painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))
    x_axis, y_axis = places.y(0), places.x(0)
    painter.setPen(QPen(QColor(look.axis), 1.5 if detail else 1.0))
    if rect.top() <= x_axis <= rect.bottom():
        painter.drawLine(QPointF(rect.left(), x_axis), QPointF(rect.right(), x_axis))
    if rect.left() <= y_axis <= rect.right():
        painter.drawLine(QPointF(y_axis, rect.top()), QPointF(y_axis, rect.bottom()))
    if not detail:
        return
    x_label = Label(graph.x_label, LABEL_SIZE, look.label)
    y_label = Label(graph.y_label, LABEL_SIZE, look.label)
    # An axis out of sight leaves its numbers at the side it is past.
    below = min(max(x_axis, rect.top() - 4), rect.bottom() - 28)
    font = maths_font(NUMBER_SIZE)
    metrics = QFontMetricsF(font)
    widest = max((metrics.horizontalAdvance(number_label(v)) for v in up.numbers), default=0.0)
    beside = min(max(y_axis, rect.left() + widest + 15), rect.right() + 2)
    # The labels: x at the right end of its axis, y at the top of its own.
    x_at = QPointF(rect.right() - label_right - x_label.width, below - 10)
    if x_at.y() - x_label.ascent < rect.top() + 4:
        x_at.setY(below + 40)
    y_at = QPointF(beside + 12, rect.top() + 24)
    if y_at.x() + y_label.width > rect.right() - 8:
        y_at.setX(beside - 12 - y_label.width)
    if y_label.text and x_label.box(x_at.x(), x_at.y()).intersects(y_label.box(y_at.x(), y_at.y())):
        x_at.setY(y_at.y() + 28)  # both axes past the top right corner
    taken = [
        label.box(at.x(), at.y()) for label, at in ((x_label, x_at), (y_label, y_at)) if label.text
    ]
    painter.setFont(font)
    ground = QColor(look.ground)
    ground.setAlphaF(HALO)

    def number(value: float, x: float, baseline: float) -> None:
        text = number_label(value)
        width = metrics.horizontalAdvance(text)
        box = QRectF(x - 3, baseline - 12, width + 6, 16)
        inside = rect.left() + 2 <= box.left() and box.right() <= rect.right() - 2
        if not inside or box.top() < rect.top() + 2 or box.bottom() > rect.bottom() - 2:
            return
        if any(box.intersects(other) for other in taken):
            return
        painter.fillRect(box, ground)
        painter.setPen(QColor(look.number))
        painter.drawText(QPointF(x, baseline), text)

    for value in across.numbers:
        # A minus sign hangs out to the left, so the digits stand under their line.
        width = metrics.horizontalAdvance(number_label(value))
        lead = metrics.horizontalAdvance(MINUS) / 2 if value < 0 else 0.0
        number(value, places.x(value) - width / 2 - lead, below + 19)
    for value in up.numbers:
        width = metrics.horizontalAdvance(number_label(value))
        number(value, beside - 8 - width, places.y(value) + 5)
    for label, at in ((x_label, x_at), (y_label, y_at)):
        if label.text:
            painter.fillRect(label.box(at.x(), at.y()), ground)
            label.paint(painter, at.x(), at.y())


def _paint_points(
    painter: QPainter,
    places: Places,
    line: Drawn,
    look: GraphLook,
    line_width: float,
    detail: bool,
) -> None:
    radius = POINT_RADIUS * line_width / PLANE_LINE if detail else 4.0
    area = places.rect.adjusted(-radius, -radius, radius, radius)
    for place in line.points:
        centre = places.point(place)
        if not area.contains(centre):
            continue
        if detail and len(line.points) == 1:
            text = f"({', '.join(number_label(_rounded(v)) for v in place)})"
            font = maths_font(POINT_LABEL_SIZE)
            width = QFontMetricsF(font).horizontalAdvance(text)
            x, baseline = centre.x() + 16, centre.y() - 14
            if x + width > places.rect.right() - 6:
                x = centre.x() - 16 - width
            if baseline - 16 < places.rect.top() + 4:
                baseline = centre.y() + 28
            ground = QColor(look.ground)
            ground.setAlphaF(HALO)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ground)
            painter.drawRoundedRect(QRectF(x - 4, baseline - 17, width + 8, 23), 6, 6)
            painter.setPen(QColor(look.label))
            painter.setFont(font)
            painter.drawText(QPointF(x, baseline), text)
        painter.setPen(QPen(QColor(look.ground), 2))
        painter.setBrush(QColor(look.lines[line.colour]))
        painter.drawEllipse(centre, radius, radius)


def _rounded(value: float) -> float:
    """A point's number to 4 digits: 0.7071, not 0.7071067812."""
    if value == 0:
        return 0.0
    return round(value, max(3 - math.floor(math.log10(abs(value))), 0))


def graph_png(source: str, look: GraphLook) -> bytes:
    """A graph's stored source as a PNG, for Markdown export."""
    buffer = QBuffer()
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    # PySide accepts only a str format here, though its stubs say bytes.
    graph_image(Graph.from_json(source), look).save(buffer, "PNG")  # type: ignore[call-overload]
    return bytes(buffer.data().data())


def graph_image(graph: Graph, look: GraphLook, scale: float = PICTURE_SCALE) -> QImage:
    """``graph`` as a picture file has it, with square corners."""
    size = note_size(graph, NOTE_WIDTH)
    pixels = QSize(math.ceil(size.width() * scale), math.ceil(size.height() * scale))
    image = QImage(pixels, QImage.Format.Format_RGB32)
    image.fill(QColor(look.ground))
    painter = QPainter(image)
    painter.scale(scale, scale)
    rect = QRectF(0, 0, pixels.width() / scale, pixels.height() / scale)
    paint_graph(painter, rect, graph, look, radius=0, border=False)
    painter.end()
    return image

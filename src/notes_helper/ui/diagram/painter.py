"""Draws a geometry diagram (task 9.25) with a QPainter: in a note, on a card, in an exported
file, and larger in its pop-up. There is one way to draw it: a ``Scene``, which knows the size of
a square of the grid, and where each name and label stands.

In a note a diagram is as large as what is in it, up to the size of a graph. Lines and words
keep their size: only the squares get smaller, until even that is not enough.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cached_property, lru_cache
from typing import Final

from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF

from notes_helper.core import geometry as geo
from notes_helper.core.geometry import (
    DIRECTIONS,
    Angle,
    Arc,
    Arrow,
    Circle,
    Diagram,
    Edge,
    Fill,
    Line,
    Mark,
    Place,
    Polygon,
    Ref,
    Shape,
    Side8,
    Sign,
)
from notes_helper.ui.graph.painter import (
    NOTE_HEIGHT,
    NOTE_WIDTH,
    SHADE,
    GraphLook,
    Label,
    curve_pen,
)

NOTE_CELL: Final = 66.0  # px of one square in a note, at most
SMALLEST_CELL: Final = 2.0
MARGIN: Final = 20.0  # around what is drawn
SMALLEST: Final = QSizeF(120.0, 90.0)
LINE: Final = 2.5
NAME_SIZE: Final = 18
LABEL_SIZE: Final = 17
DOT: Final = 4.5
DIAMOND: Final = 6.2  # from its middle to a corner
GAP: Final = 9.0  # from a point or a line to its words
ARC: Final = 38.0  # how large an angle is drawn, at most
ARC_STEP: Final = 6.0
SQUARE: Final = 18.0
HEAD: Final = 13.0  # an arrowhead's length
FILL: Final = 0.2  # how opaque a filled shape is, and
STRONG_FILL: Final = 0.25  # in High contrast
SELECTED_WIDTH: Final = 11.0
UPSIDE: Final = 1e-6

_PRIMED: Final = re.compile(r"[^\W\d_]'+")
_STROKES: Final = {Mark.ONE: 1, Mark.TWO: 2, Mark.THREE: 3}
_HEADS: Final = {Mark.PARALLEL: 1, Mark.PARALLEL_TWO: 2}


@lru_cache(maxsize=512)
def _plain_label(text: str, size: int, colour: str) -> Label:
    return Label(text, size, colour)


def _label(text: str, size: int, colour: str) -> Label:
    if _PRIMED.fullmatch(text):
        text = f"${text}$"
    # A formula holds a Qt object, which must not outlive the app: it is not kept.
    return Label(text, size, colour) if "$" in text else _plain_label(text, size, colour)


def diamond(at: QPointF, size: float) -> QPolygonF:
    ways = ((0, -1), (1, 0), (0, 1), (-1, 0))
    return QPolygonF([at + QPointF(x, y) * size for x, y in ways])


@dataclass(frozen=True)
class Words:
    """A name or a label, and where its middle is (px)."""

    label: Label
    at: QPointF
    size: int
    ref: Ref

    @property
    def rise(self) -> float:
        return self.label.ascent if self.label.svg is not None else self.size * 0.68

    @cached_property
    def rect(self) -> QRectF:
        high = self.rise + self.label.descent * (self.label.svg is not None)
        return QRectF(
            self.at.x() - self.label.width / 2, self.at.y() - high / 2, self.label.width, high
        )

    def paint(self, painter: QPainter) -> None:
        self.label.paint(painter, self.rect.left(), self.rect.top() + self.rise)


class Scene:
    """A diagram with ``cell`` px to a square and 0,0 at ``origin``."""

    def __init__(self, diagram: Diagram, cell: float, origin: QPointF, ink: str) -> None:
        self.diagram = diagram
        self.cell = cell
        self.origin = origin
        self.places = diagram.places()
        self.points = {name: self.px(at) for name, at in self.places.items()}
        self._ink = ink
        self.words = self._place_words()

    def px(self, at: Place) -> QPointF:
        return QPointF(self.origin.x() + at[0] * self.cell, self.origin.y() - at[1] * self.cell)

    # Words

    def _put(self, text: str, size: int, at: QPointF, way: Place, ref: Ref) -> Words:
        """``text`` beside ``at``, on the side ``way`` points to (up is up)."""
        label = _label(text, size, self._ink)
        words = Words(label, at, size, ref)
        wide, high = words.rect.width(), words.rect.height()
        # Far enough that no corner of the words is nearer than the gap to a line across.
        far = abs(way[0]) * wide / 2 + abs(way[1]) * high / 2 + GAP
        middle = QPointF(at.x() + way[0] * far, at.y() - way[1] * far)
        return Words(label, middle, size, ref)

    def _place_words(self) -> list[Words]:
        words: list[Words] = []
        for index, shape in self.diagram.seen():
            match shape:
                case Line():
                    words += self._edge_words(shape.edge, shape.a, shape.b, None, Ref(index))
                case Polygon():
                    left = geo.turns_left(self.places[n] for n in shape.points)
                    for side, ((a, b), edge) in enumerate(
                        zip(shape.sides(), shape.edges, strict=True)
                    ):
                        words += self._edge_words(edge, a, b, left, Ref(index, side=side))
                case Angle() if shape.label:
                    start, size = geo.turn(shape, self.places)
                    way = geo.on_circle((0.0, 0.0), 1.0, start + size / 2)
                    far = self.sign_size(shape) - GAP / 2
                    if shape.sign is Sign.RIGHT:
                        far += SQUARE * 0.4  # past the corner of the square
                    corner = self.points[shape.vertex]
                    at = QPointF(corner.x() + way[0] * far, corner.y() - way[1] * far)
                    words.append(self._put(shape.label, LABEL_SIZE, at, way, Ref(index)))
        sides = geo.auto_sides(self.diagram)
        for index, point in enumerate(self.diagram.points):
            if not point.label or point.lost:
                continue
            stands = sides[point.name] if point.side is Side8.AUTO else point.side
            x, y = DIRECTIONS[stands]
            label = _label(point.label, NAME_SIZE, self._ink)
            ref, at = Ref(index, point=True), self.points[point.name]
            put = Words(label, at, NAME_SIZE, ref)
            # Nearer in a corner: a slanting way is longer than a straight one.
            gap = GAP * (0.72 if x and y else 1.0)
            across = x * (put.rect.width() / 2 + gap)
            up = y * (put.rect.height() / 2 + gap)
            words.append(Words(label, at + QPointF(across, -up), NAME_SIZE, ref))
        return words

    def _edge_words(
        self, edge: Edge, a: str, b: str, outside: bool | None, ref: Ref
    ) -> list[Words]:
        if not edge.label:
            return []
        way = geo.label_way(self.places[a], self.places[b], outside=outside, flip=edge.flip)
        middle = (self.points[a] + self.points[b]) / 2
        return [self._put(edge.label, LABEL_SIZE, middle, way, ref)]

    # Angles

    def sign_size(self, shape: Angle) -> float:
        """How far from its corner the sign of an angle goes: less between short sides."""
        corner = self.places[shape.vertex]
        short = min(math.dist(corner, self.places[n]) for n in (shape.a, shape.b)) * self.cell
        most = SQUARE if shape.sign is Sign.RIGHT else ARC + ARC_STEP * (shape.sign.arcs - 1)
        return max(min(most, short * 0.45), 6.0)

    def _arc_path(self, centre: QPointF, radius: float, start: float, size: float) -> QPainterPath:
        box = QRectF(centre.x() - radius, centre.y() - radius, 2 * radius, 2 * radius)
        path = QPainterPath()
        path.arcMoveTo(box, start)
        path.arcTo(box, start, size)
        return path

    # How much room it takes

    def rect(self) -> QRectF:
        """All that is drawn, words too."""
        bounds = geo.bounds(self.diagram)
        corner = self.px((bounds.left, bounds.top))
        found = QRectF(corner.x(), corner.y(), bounds.width * self.cell, bounds.height * self.cell)
        found.adjust(-DOT, -DOT, DOT, DOT)
        for words in self.words:
            found = found.united(words.rect)
        return found

    # Drawing it

    def paint(
        self,
        painter: QPainter,
        look: GraphLook,
        selected: Iterable[Ref] = (),
        accent: str = "",
        *,
        sketch: bool = False,
    ) -> None:
        """In the pop-up, a ``sketch``: ``selected`` has a band of ``accent`` behind it, and a
        made point is a diamond."""
        opacity = FILL if look.shade <= SHADE else STRONG_FILL
        shapes = [shape for _, shape in self.diagram.seen()]
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for shape in shapes:
            self._paint_fill(painter, shape, look, opacity)
        for shape in shapes:
            if isinstance(shape, Angle):
                self._paint_angle(painter, shape, look, opacity)
        for ref in selected:
            if geo.has(self.diagram, ref) and not geo.is_hidden(self.diagram, ref):
                self._paint_selected(painter, ref, QColor(accent))
        for shape in shapes:
            self._paint_lines(painter, shape, look)
        pen = QPen(QColor(look.lines["white"]), 2.2)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(self._mark_paths())
        painter.setPen(Qt.PenStyle.NoPen)
        for point in self.diagram.points:
            if not point.dot or point.lost:
                continue
            painter.setBrush(QColor(look.lines[point.colour]))
            if sketch and point.made is not None:
                painter.drawPolygon(diamond(self.points[point.name], DIAMOND))
            else:
                painter.drawEllipse(self.points[point.name], DOT, DOT)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for words in self.words:
            words.paint(painter)

    def _outline(self, shape: Shape) -> QPainterPath:
        path = QPainterPath()
        match shape:
            case Line():
                path.moveTo(self.points[shape.a])
                path.lineTo(self.points[shape.b])
            case Polygon():
                path.addPolygon(QPolygonF([self.points[n] for n in shape.points]))
                path.closeSubpath()
            case Circle():
                radius = shape.radius * self.cell
                path.addEllipse(self.points[shape.centre], radius, radius)
            case Arc():
                radius = shape.radius * self.cell
                centre = self.points[shape.centre]
                path = self._arc_path(centre, radius, shape.start, shape.sweep)
            case Angle():
                start, size = geo.turn(shape, self.places)
                centre = self.points[shape.vertex]
                path = self._arc_path(centre, self.sign_size(shape), start, size)
        return path

    def _paint_fill(self, painter: QPainter, shape: Shape, look: GraphLook, opacity: float) -> None:
        if isinstance(shape, Polygon | Circle) and shape.fill is not Fill.NONE:
            colour = QColor(look.lines[shape.colour])
            colour.setAlphaF(opacity)
            painter.fillPath(self._outline(shape), colour)

    def _paint_angle(
        self, painter: QPainter, shape: Angle, look: GraphLook, opacity: float
    ) -> None:
        colour = QColor(look.lines[shape.colour])
        pen = QPen(colour, 2)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        centre = self.points[shape.vertex]
        start, size = geo.turn(shape, self.places)
        far = self.sign_size(shape)
        if shape.sign is Sign.RIGHT:
            # As TikZ does it: the corner of the square is on the middle of the angle.
            ways = ((start, 1.0), (start + size / 2, math.sqrt(2)), (start + size, 1.0))
            corners = [geo.on_circle((centre.x(), centre.y()), far * k, -t) for t, k in ways]
            painter.setPen(pen)
            painter.drawPolyline(QPolygonF([QPointF(*c) for c in corners]))
            return
        if shape.fill:
            path = self._arc_path(centre, far, start, size)
            path.lineTo(centre)
            path.closeSubpath()
            fill = QColor(colour)
            fill.setAlphaF(opacity)
            painter.fillPath(path, fill)
        painter.setPen(pen)
        step = min(ARC_STEP, far / (shape.sign.arcs + 1))
        for i in range(shape.sign.arcs):
            painter.drawPath(self._arc_path(centre, far - i * step, start, size))

    def _paint_selected(self, painter: QPainter, ref: Ref, colour: QColor) -> None:
        colour.setAlphaF(0.38)
        if ref.point:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(colour)
            painter.drawEllipse(self.points[self.diagram.points[ref.index].name], 11, 11)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            return
        shape = self.diagram.shapes[ref.index]
        path = self._outline(shape)
        if ref.side is not None and isinstance(shape, Polygon):
            a, b = shape.sides()[ref.side]
            path = QPainterPath(self.points[a])
            path.lineTo(self.points[b])
        pen = QPen(colour, SELECTED_WIDTH)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(path)

    def _paint_lines(self, painter: QPainter, shape: Shape, look: GraphLook) -> None:
        if isinstance(shape, Angle):
            return
        if isinstance(shape, Polygon | Circle) and shape.fill is Fill.ONLY:
            return
        painter.setPen(curve_pen(look.lines[shape.colour], shape.style, LINE))
        if isinstance(shape, Line) and shape.arrow is not Arrow.NONE:
            self._paint_arrow(painter, shape, look)
        elif isinstance(shape, Line):
            painter.drawLine(self.points[shape.a], self.points[shape.b])
        else:
            painter.drawPath(self._outline(shape))

    def _paint_arrow(self, painter: QPainter, shape: Line, look: GraphLook) -> None:
        a, b = self.points[shape.a], self.points[shape.b]
        size = math.hypot(b.x() - a.x(), b.y() - a.y())
        if size < 1e-6:
            return
        head = min(HEAD, size * 0.45)
        way = (b - a) / size
        start, end = a, b
        heads: list[tuple[QPointF, QPointF]] = []
        if shape.arrow in (Arrow.END, Arrow.BOTH):
            heads.append((b, way))
            end = b - way * head * 0.7
        if shape.arrow in (Arrow.START, Arrow.BOTH):
            heads.append((a, -way))
            start = a + way * head * 0.7
        painter.drawLine(start, end)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(look.lines[shape.colour]))
        for tip, on in heads:
            back, aside = tip - on * head, QPointF(-on.y(), on.x()) * head * 0.4
            painter.drawPolygon(QPolygonF([tip, back + aside, back - aside]))
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _mark_paths(self) -> QPainterPath:
        """The marks on the sides of every line and polygon, as one path."""
        path = QPainterPath()
        for _, shape in self.diagram.seen():
            if isinstance(shape, Line):
                self._add_mark(path, shape.edge.mark, self.points[shape.a], self.points[shape.b])
            elif isinstance(shape, Polygon):
                for edge, (a, b) in zip(shape.edges, shape.sides(), strict=True):
                    self._add_mark(path, edge.mark, self.points[a], self.points[b])
        return path

    @staticmethod
    def _add_mark(path: QPainterPath, mark: Mark, a: QPointF, b: QPointF) -> None:
        if not mark:
            return
        # An arrowhead points right, or up, whichever way its side was drawn, so that the
        # marks of two parallel sides agree.
        if b.x() < a.x() - UPSIDE or (abs(b.x() - a.x()) <= UPSIDE and b.y() > a.y()):
            a, b = b, a
        size = math.hypot(b.x() - a.x(), b.y() - a.y())
        if size < 1e-6:
            return
        way = (b - a) / size
        aside = QPointF(-way.y(), way.x())
        middle = (a + b) / 2
        count = _STROKES.get(mark) or _HEADS[mark]
        for i in range(count):
            at = middle + way * (i - (count - 1) / 2) * 7
            if mark in _STROKES:
                path.moveTo(at - aside * 7)
                path.lineTo(at + aside * 7)
            else:
                back = at - way * 4
                path.moveTo(back - aside * 6)
                path.lineTo(at + way * 4)
                path.lineTo(back + aside * 6)


# In a note, on a card and in a file


@dataclass(frozen=True)
class Fit:
    """How a diagram fits in some room."""

    cell: float
    box: QRectF  # what is drawn, with 0,0 of the plane at 0,0
    size: QSizeF  # with the space around it
    scale: float  # below 1 if even its words are too large


@lru_cache(maxsize=256)
def _fit(diagram: Diagram, width: float, height: float) -> Fit:
    room = QSizeF(max(width - 2 * MARGIN, 8.0), max(height - 2 * MARGIN, 8.0))
    bounds = geo.bounds(diagram)
    cell = NOTE_CELL
    box = QRectF()
    for _ in range(6):
        box = Scene(diagram, cell, QPointF(), "#000000").rect()
        if box.width() <= room.width() + 0.01 and box.height() <= room.height() + 0.01:
            break
        smaller = cell * 0.97
        for has, whole, part in (
            (room.width(), box.width(), bounds.width),
            (room.height(), box.height(), bounds.height),
        ):
            if whole > has and part > 0:  # the words keep their size
                smaller = min(smaller, (has - (whole - part * cell)) / part)
        if cell <= SMALLEST_CELL:
            break
        cell = max(smaller, SMALLEST_CELL)
    else:
        box = Scene(diagram, cell, QPointF(), "#000000").rect()
    scale = min(1.0, room.width() / box.width(), room.height() / box.height())
    size = QSizeF(box.width() * scale + 2 * MARGIN, box.height() * scale + 2 * MARGIN)
    least = QSizeF(min(SMALLEST.width(), width), min(SMALLEST.height(), height))
    return Fit(cell, box, size.expandedTo(least), scale)


def diagram_size(diagram: Diagram, room: float, high: float = NOTE_HEIGHT) -> QSizeF:
    """The size of a diagram in a note, ``room`` px wide at most."""
    return QSizeF(_fit(diagram, float(math.floor(min(room, NOTE_WIDTH))), high).size)


def paint_diagram(
    painter: QPainter,
    rect: QRectF,
    diagram: Diagram,
    look: GraphLook,
    *,
    radius: float = 12.0,
    border: bool = True,
) -> None:
    """``diagram`` in the middle of ``rect``, on the ground of ``look``."""
    # A row's size is in whole px: a little more room, or it would be made smaller again.
    fit = _fit(diagram, float(math.ceil(rect.width()) + 1), float(math.ceil(rect.height()) + 1))
    scale = fit.scale * min(1.0, rect.width() / fit.size.width(), rect.height() / fit.size.height())
    shape = QPainterPath()
    shape.addRoundedRect(rect, radius, radius)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    painter.fillPath(shape, QColor(look.ground))
    painter.save()
    painter.setClipPath(shape, Qt.ClipOperation.IntersectClip)
    painter.translate(rect.center())
    painter.scale(scale, scale)
    painter.translate(-fit.box.center())
    Scene(diagram, fit.cell, QPointF(), look.label).paint(painter, look)
    painter.restore()
    if border:
        painter.setPen(QPen(QColor(look.border), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    painter.restore()

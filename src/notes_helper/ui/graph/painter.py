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
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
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
    FitLabel,
    Graph,
    GraphRead,
    LineStyle,
    View,
    fit_of,
    read_graph,
    ticks,
)
from notes_helper.core.graph_expr import number_text
from notes_helper.core.graph_fit import Pieces, equation, r_squared
from notes_helper.core.graph_region import Corner, Region, corners, drawn, filled
from notes_helper.core.graph_shade import Column, Shaded, shades, value_label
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
VALUE_WORD_SIZE: Final = 15
POINT_RADIUS: Final = 6.0
HALO: Final = 0.85  # how opaque the ground behind a number is
SHADE: Final = 0.24  # how opaque the area under a curve is, and
STRONG_SHADE: Final = 0.38  # in High contrast
SHADE_SIDE: Final = 0.7  # its straight sides
# The same for regions: a lone one is a shade. Of several each is paler, so that their overlap,
# in the note's ink, stands out; and so is the part not wanted, where up to all of them lie.
PALE: Final = 0.13
FULL_PALE: Final = 3  # with more regions each is paler still
OVERLAP: Final = 0.40
NOT_WANTED: Final = 0.19
STRONG_PALE: Final = 0.16  # in High contrast
STRONG_OVERLAP: Final = 0.44
STRONG_NOT_WANTED: Final = 0.30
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
    shade: float = SHADE
    pale: float = PALE
    overlap: float = OVERLAP
    not_wanted: float = NOT_WANTED

    @classmethod
    def of(cls, tokens: ThemeTokens, ground: str | None = None) -> GraphLook:
        """The look in ``tokens``, on ``ground`` (None: the window's)."""
        strong = tokens.name.startswith("high_contrast")
        return cls(
            ground=ground or tokens.window_bg,
            border=tokens.border,
            grid=tokens.surface_raised,
            axis=tokens.text_muted,
            number=tokens.text_muted,
            label=tokens.text,
            lines={colour: str(getattr(tokens, f"note_{colour}")) for colour in COLOURS},
            shade=STRONG_SHADE if strong else SHADE,
            pale=STRONG_PALE if strong else PALE,
            overlap=STRONG_OVERLAP if strong else OVERLAP,
            not_wanted=STRONG_NOT_WANTED if strong else NOT_WANTED,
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
    label_left: float = 0.0,
    covered: Sequence[QRectF] = (),
) -> None:
    """``graph`` in ``rect``, all of its view and nothing stretched. ``detail``: with its
    numbers and labels (a small preview has none). ``focused``: the line drawn thicker.
    ``label_right``: how far the x label stays from the right side; ``label_left``: the y
    label from the left. ``covered``: where the label of a line of best fit would be under
    something else."""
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
    if graph.grid:
        _paint_grid(painter, places, look, detail)
    regions = filled(graph, said, view, rect.width(), rect.height())
    shared = [one for one in regions if one.index is None]  # where all of them overlap
    painter.save()
    if shared:
        # Without the regions' own colours, or the more regions the darker, and the harder to
        # see is a line across it.
        around = _region_path(places, shared[0])
        around.addRect(rect.adjusted(-1, -1, 1, 1))  # odd-even: all but the overlap
        painter.setClipPath(around, Qt.ClipOperation.IntersectClip)
    for region in regions:
        if region.index is not None:
            _paint_region(painter, places, region, look, _opacity(graph, regions, region, look))
    painter.restore()
    for region in shared:
        _paint_region(painter, places, region, look, look.overlap)
    areas = shades(graph, said, view, rect.width(), rect.height())
    for area in areas:
        _paint_shade(painter, places, area, look)
    _paint_axes(painter, places, graph, look, detail, label_right, label_left, covered)
    lines = drawn(graph, said, view, rect.width(), rect.height())
    for line in sorted(lines, key=lambda d: d.index == focused):
        width = line_width * (FOCUSED if line.index == focused else 1.0)
        painter.setPen(curve_pen(look.lines[line.colour], line.style, width))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for path in line.paths:
            painter.drawPolyline(QPolygonF([places.point(p) for p in path]))
    for line in lines:
        _paint_points(painter, places, line, look, line_width, detail)
    taken: list[QRectF] = []
    for area in areas:
        if (label := value_label(graph, said, area.index)) is not None:
            _paint_value(painter, places, area, label, look, detail, taken)
    marked = corners(graph, said)
    if marked:
        taken += _paint_corners(painter, places, marked, look, line_width, detail, covered)
    for line in lines:
        if line.points and line.paths:
            rows = fit_rows(graph, said, line.index)
            if rows:
                clear = [*taken, *covered]
                box = _paint_fit(painter, places, line, lines, rows, look, detail, clear)
                taken += [box] if box is not None else []
    painter.restore()
    if border:
        painter.setPen(QPen(QColor(look.border), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(rect.adjusted(0.5, 0.5, -0.5, -0.5), radius, radius)
    painter.restore()


def _paint_grid(painter: QPainter, places: Places, look: GraphLook, detail: bool) -> None:
    rect, view = places.rect, places.view
    across = ticks(view.x_min, view.x_max, rect.width())
    up = ticks(view.y_min, view.y_max, rect.height())
    painter.setPen(QPen(QColor(look.grid), 1))
    for value in across.grid if detail else across.numbers:
        x = places.x(value)
        painter.drawLine(QPointF(x, rect.top()), QPointF(x, rect.bottom()))
    for value in up.grid if detail else up.numbers:
        y = places.y(value)
        painter.drawLine(QPointF(rect.left(), y), QPointF(rect.right(), y))


def _paint_shade(painter: QPainter, places: Places, area: Shaded, look: GraphLook) -> None:
    """The area in its line's colour, see-through, over the grid and under all the rest."""
    fill, side = QColor(look.lines[area.colour]), QColor(look.lines[area.colour])
    fill.setAlphaF(look.shade)
    side.setAlphaF(SHADE_SIDE)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(fill)
    for part in area.parts:
        there = [places.point((x, top)) for x, top, _ in part]
        back = [places.point((x, bottom)) for x, _, bottom in reversed(part)]
        painter.drawPolygon(QPolygonF([*there, *back]), Qt.FillRule.WindingFill)
    painter.setPen(QPen(side, 1.5))
    for x, top, bottom in area.sides:
        painter.drawLine(places.point((x, top)), places.point((x, bottom)))


def _opacity(graph: Graph, regions: Sequence[Region], region: Region, look: GraphLook) -> float:
    if region.index is None:
        return look.overlap
    if graph.unwanted:
        return look.not_wanted
    count = sum(one.index is not None for one in regions)
    if count <= FULL_PALE:
        return look.pale if count > 1 else look.shade
    # Where nearly all of many overlap, no darker than where three do: the overlap stands out.
    return float(1 - (1 - look.pale) ** (FULL_PALE / count))


def _region_path(places: Places, region: Region) -> QPainterPath:
    """In one path, or a thin line would show where two of its outlines touch."""
    path = QPainterPath()
    path.setFillRule(Qt.FillRule.OddEvenFill)
    for outline in region.outlines:
        path.addPolygon(QPolygonF([places.point(p) for p in outline]))
        path.closeSubpath()
    return path


def _paint_region(
    painter: QPainter, places: Places, region: Region, look: GraphLook, opacity: float
) -> None:
    """A region in its line's colour, see-through, over the grid and under all the rest."""
    fill, side = QColor(look.lines[region.colour]), QColor(look.lines[region.colour])
    fill.setAlphaF(opacity)
    side.setAlphaF(SHADE_SIDE)
    painter.fillPath(_region_path(places, region), fill)
    painter.setPen(QPen(side, 1.5))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for cut in region.cuts:
        painter.drawPolyline(QPolygonF([places.point(p) for p in cut]))


CORNER_RADIUS: Final = 5.0
CORNER_GAP: Final = 10.0  # between a corner and its label


def _paint_corners(
    painter: QPainter,
    places: Places,
    marked: Sequence[Corner],
    look: GraphLook,
    line_width: float,
    detail: bool,
    covered: Sequence[QRectF],
) -> list[QRectF]:
    """The corners of the overlap: full ones, and rings for those not in it themselves. Each
    with its numbers, away from the overlap. Where the labels are."""
    shown = [c for c in marked if places.rect.contains(places.point(c.place))]
    if not shown:
        return []
    ink = QColor(look.lines["white"])
    scale = 1.0 if detail else 0.6
    for corner in shown:
        painter.setPen(QPen(ink, line_width * 0.8 * scale))
        painter.setBrush(ink if corner.closed else QColor(look.ground))
        painter.drawEllipse(
            places.point(corner.place), CORNER_RADIUS * scale, CORNER_RADIUS * scale
        )
    if not detail:
        return []
    spots = [places.point(c.place) for c in marked]
    middle = QPointF(sum(p.x() for p in spots) / len(spots), sum(p.y() for p in spots) / len(spots))
    font = maths_font(POINT_LABEL_SIZE)
    metrics = QFontMetricsF(font)
    room = places.rect.adjusted(6, 6, -6, -6)
    taken: list[QRectF] = []
    for corner in shown:
        at = places.point(corner.place)
        size = QSizeF(metrics.horizontalAdvance(corner.label) + 12, 26)
        box = corner_place(at, middle, size, room, [*taken, *covered], spots)
        taken.append(box)
        ground = QColor(look.ground)
        ground.setAlphaF(HALO)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(ground)
        painter.drawRoundedRect(box, 7, 7)
        painter.setPen(QColor(look.label))
        painter.setFont(font)
        painter.drawText(QPointF(box.left() + 6, box.top() + 18.5), corner.label)
    return taken


def corner_place(
    at: QPointF,
    middle: QPointF,
    size: QSizeF,
    room: QRectF,
    taken: Sequence[QRectF],
    spots: Sequence[QPointF],
) -> QRectF:
    """Where the label of the corner ``at`` goes: on the side away from ``middle`` if there
    is room, else the nearest way round from there that is free."""
    out = math.atan2(at.y() - middle.y(), at.x() - middle.x()) if at != middle else -0.7
    boxes: list[QRectF] = []
    for turn in (0, 1, -1, 2, -2, 3, -3, 4, -4, 5, -5, 6, -6, 7, -7, 8):
        way = out + turn * math.pi / 8
        across, up = math.cos(way), math.sin(way)
        # As far out as the box needs to clear the corner in this direction.
        reach = min(
            (size.width() / 2 + CORNER_GAP) / max(abs(across), 1e-9),
            (size.height() / 2 + CORNER_GAP) / max(abs(up), 1e-9),
        )
        box = QRectF(QPointF(0, 0), size)
        box.moveCenter(QPointF(at.x() + across * reach, at.y() + up * reach))
        boxes.append(box)
        if (
            room.contains(box)
            and not any(box.intersects(other) for other in taken)
            and not any(box.contains(spot) for spot in spots)
        ):
            return box
    first = boxes[0]
    first.moveLeft(max(min(first.left(), room.right() - first.width()), room.left()))
    first.moveTop(max(min(first.top(), room.bottom() - first.height()), room.top()))
    return first


def _paint_value(
    painter: QPainter,
    places: Places,
    area: Shaded,
    label: tuple[str, str],
    look: GraphLook,
    detail: bool,
    taken: list[QRectF],
) -> None:
    """``Area = 9`` in the shade, or just above it. ``taken``: where the others are."""
    word, number = label[0], label[1].replace("-", MINUS)
    scale = 1.0 if detail else 0.75
    word_font = QFont()
    word_font.setPixelSize(round(VALUE_WORD_SIZE * scale))
    word_font.setWeight(QFont.Weight.DemiBold)
    number_font = maths_font(POINT_LABEL_SIZE * scale)
    lead = QFontMetricsF(word_font).horizontalAdvance(word) + 5 * scale
    width = lead + QFontMetricsF(number_font).horizontalAdvance(number)
    size = QSizeF(width + 12 * scale, 26 * scale)
    centre = value_place(places, area, size)
    if centre is None:
        return
    box = QRectF(QPointF(0, 0), size)
    box.moveCenter(centre)
    room = places.rect.adjusted(6, 6, -6, -6)
    box.moveLeft(max(min(box.left(), room.right() - size.width()), room.left()))
    box.moveTop(max(min(box.top(), room.bottom() - size.height()), room.top()))
    while any(box.intersects(other) for other in taken) and box.bottom() < room.bottom():
        box.translate(0, 4)
    taken.append(QRectF(box))
    ground = QColor(look.ground)
    ground.setAlphaF(HALO)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ground)
    painter.drawRoundedRect(box, 7 * scale, 7 * scale)
    painter.setPen(QColor(look.label))
    baseline = box.top() + 18.5 * scale
    painter.setFont(word_font)
    painter.drawText(QPointF(box.left() + 6 * scale, baseline), word)
    painter.setFont(number_font)
    painter.drawText(QPointF(box.left() + 6 * scale + lead, baseline), number)


def value_place(places: Places, area: Shaded, size: QSizeF) -> QPointF | None:
    """The middle of the value's label: in the middle of the shade if there is room, else
    just above it, as for a shade on both sides of the x-axis, where it would seem to belong
    to one of them. None: nothing of the shade shows."""
    rect = places.rect

    def shown(column: Column) -> tuple[float, float, float]:
        ends = sorted(min(max(places.y(v), rect.top()), rect.bottom()) for v in column[1:])
        return places.x(column[0]), ends[0], ends[1]

    strips: list[tuple[float, float, float, float]] = []  # left, right, top, bottom
    for part in area.parts:
        columns = [shown(column) for column in part]
        for (x0, top0, bottom0), (x1, top1, bottom1) in pairwise(columns):
            left, right = max(x0, rect.left()), min(x1, rect.right())
            if right > left:
                strips.append((left, right, (top0 + top1) / 2, (bottom0 + bottom1) / 2))
    filled = sum((right - left) * (bottom - top) for left, right, top, bottom in strips)
    if not strips:
        return None
    if filled < 1:  # as thin as a line
        left, right, top, _ = strips[len(strips) // 2]
        return QPointF(left, top - size.height() / 2 - 8)
    x = sum((r - le) * (b - t) * (le + r) / 2 for le, r, t, b in strips) / filled
    y = sum((r - le) * (b - t) * (t + b) / 2 for le, r, t, b in strips) / filled
    # Its corners may touch an edge; the middle of it may not.
    half, up = size.width() * 0.35, size.height() / 2
    beside = [s for s in strips if s[1] > x - half and s[0] < x + half]
    wide = min(s[0] for s in strips) <= x - half and max(s[1] for s in strips) >= x + half
    if wide and not area.crosses and all(s[2] <= y - up and s[3] >= y + up for s in beside):
        return QPointF(x, y)
    top = min(s[2] for s in strips if s[1] > x - size.width() / 2 and s[0] < x + size.width() / 2)
    if top - size.height() - 8 < rect.top():  # no room above: over the shade after all
        return QPointF(x, y)
    return QPointF(x, top - up - 8)


# The label of a line of best fit

FIT_ROW: Final = 25.0  # the height of one of its rows, and
FIT_GAP: Final = 10.0  # how far it stays from the line
# Where along the line, from its left end to its right, a label is tried.
_ALONG: Final = (0.72, 0.6, 0.48, 0.84, 0.36, 0.24, 0.12, 0.94)


def fit_rows(graph: Graph, read: GraphRead, index: int) -> tuple[Pieces, ...]:
    """What stands beside the line of best fit of line ``index``."""
    line = graph.lines[index]
    fit = fit_of(line, read.lines[index], read.values)
    if fit is None or not fit.ok or line.fit in (None, FitLabel.NONE):
        return ()
    rows = [equation(fit)]
    if line.fit is FitLabel.R_SQUARED:
        rows.append(r_squared(fit))
    return tuple(row for row in rows if row)


def fit_place(
    ends: tuple[QPointF, QPointF],
    size: QSizeF,
    room: QRectF,
    others: Sequence[QPointF],
    taken: Sequence[QRectF],
) -> QRectF:
    """Where the label goes: beside the line between ``ends``, clear of its points and, if it
    can be, of the ``others`` (points and curves). ``taken``: labels it may not cover."""
    left, right = ends
    rises = right.y() < left.y()
    best, least = QRectF(QPointF(room.left(), room.top()), size), math.inf
    for share in _ALONG:
        at = left + (right - left) * share
        for below in (True, False):
            # The corner nearest the line touches it, but for the gap.
            box = QRectF(QPointF(0, 0), size)
            to_right = rises == below
            x = at.x() + (FIT_GAP if to_right else -FIT_GAP - size.width())
            y = at.y() + (FIT_GAP if below else -FIT_GAP - size.height())
            box.moveTopLeft(QPointF(x, y))
            box.moveLeft(max(min(box.left(), room.right() - size.width()), room.left()))
            box.moveTop(max(min(box.top(), room.bottom() - size.height()), room.top()))
            near = box.adjusted(-6, -6, 6, 6)
            cost = 100.0 * sum(near.intersects(other) for other in taken)
            cost += 50.0 * _crosses(box, left, right)
            cost += min(sum(near.contains(p) for p in others), 30)
            if cost < least:
                best, least = box, cost
            if cost == 0:
                return box
    return best


def _crosses(box: QRectF, start: QPointF, end: QPointF) -> bool:
    """Whether the straight line from ``start`` to ``end`` goes through ``box``."""
    if start.x() == end.x():
        return box.left() < start.x() < box.right()
    slope = (end.y() - start.y()) / (end.x() - start.x())
    low, high = max(box.left(), start.x()), min(box.right(), end.x())
    if low > high:
        return False
    ys = sorted(start.y() + slope * (x - start.x()) for x in (low, high))
    return ys[1] > box.top() and ys[0] < box.bottom()


def _seen(line: Drawn, places: Places) -> tuple[QPointF, QPointF] | None:
    """The ends of the straight part of ``line`` that shows, the left one first."""
    a, b = places.point(line.paths[0][0]), places.point(line.paths[0][-1])
    rect = places.rect
    low, high = 0.0, 1.0
    for start, step, least, most in (
        (a.x(), b.x() - a.x(), rect.left(), rect.right()),
        (a.y(), b.y() - a.y(), rect.top(), rect.bottom()),
    ):
        if step == 0:
            if not least <= start <= most:
                return None
            continue
        one, other = sorted(((least - start) / step, (most - start) / step))
        low, high = max(low, one), min(high, other)
    if low >= high:
        return None
    return a + (b - a) * low, a + (b - a) * high


def _paint_fit(
    painter: QPainter,
    places: Places,
    line: Drawn,
    drawn: Sequence[Drawn],
    rows: Sequence[Pieces],
    look: GraphLook,
    detail: bool,
    taken: Sequence[QRectF],
) -> QRectF | None:
    """``y = 2x + 1`` and r\u00b2 beside the line of best fit. Gives where that is."""
    ends = _seen(line, places)
    if ends is None:
        return None
    scale = 1.0 if detail else 0.75
    fonts = {it: maths_font(POINT_LABEL_SIZE * scale, italic=it) for it in (False, True)}
    metrics = {it: QFontMetricsF(font) for it, font in fonts.items()}
    widths = [sum(metrics[it].horizontalAdvance(text) for text, it in row) for row in rows]
    size = QSizeF(max(widths) + 14 * scale, (FIT_ROW * len(rows) + 4) * scale)
    room = places.rect.adjusted(6, 6, -6, -6)
    others = [places.point(p) for one in drawn for p in one.points]
    others += [
        places.point(p) for one in drawn if one is not line for path in one.paths for p in path
    ]
    box = fit_place(ends, size, room, others, taken)
    ground = QColor(look.ground)
    ground.setAlphaF(HALO)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(ground)
    painter.drawRoundedRect(box, 7 * scale, 7 * scale)
    painter.setPen(QColor(look.label))
    for index, row in enumerate(rows):
        x = box.left() + 7 * scale
        for text, italic in row:
            painter.setFont(fonts[italic])
            painter.drawText(QPointF(x, box.top() + (19 + FIT_ROW * index) * scale), text)
            x += metrics[italic].horizontalAdvance(text)
    return box


def _paint_axes(
    painter: QPainter,
    places: Places,
    graph: Graph,
    look: GraphLook,
    detail: bool,
    label_right: float,
    label_left: float,
    covered: Sequence[QRectF],
) -> None:
    rect, view = places.rect, places.view
    across = ticks(view.x_min, view.x_max, rect.width())
    up = ticks(view.y_min, view.y_max, rect.height())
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
    y_at = QPointF(max(beside + 12, rect.left() + label_left), rect.top() + 24)
    if y_at.x() + y_label.width > rect.right() - 8:
        y_at.setX(beside - 12 - y_label.width)
    if y_label.text and x_label.box(x_at.x(), x_at.y()).intersects(y_label.box(y_at.x(), y_at.y())):
        x_at.setY(y_at.y() + 28)  # both axes past the top right corner
    taken = [
        label.box(at.x(), at.y()) for label, at in ((x_label, x_at), (y_label, y_at)) if label.text
    ]
    taken += covered  # a number half under a button cannot be read (task 9.17)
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

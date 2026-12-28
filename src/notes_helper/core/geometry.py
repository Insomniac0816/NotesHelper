"""A geometry diagram in a note (task 9.25): named points, and the lines, polygons, circles, arcs
and angles joined to them. Must not import Qt.

A ``Diagram`` is what is stored, in the ``graph`` of an image node, as a graph or a chart is;
``core.drawing`` tells it by the ``geometry`` key, which the other two never have. A shape
holds the names of its points, never places, so moving a point moves all that is joined to
it. One unit is one square of the grid, and one centimetre in LaTeX (``core.geometry_tikz``).

A label says only what the student typed: nothing here measures a length or an angle.
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field, replace
from enum import StrEnum
from itertools import pairwise
from typing import Final

from notes_helper.core.graph import LineStyle

KEY: Final = "geometry"  # in the JSON: what tells a diagram from a graph and a chart
MAX_POINTS: Final = 60
MAX_SHAPES: Final = 100
MAX_TEXT: Final = 80  # characters of a name or a label
MAX_PLACE: Final = 1000.0  # how far from 0 a point can be
MIN_RADIUS: Final = 0.05
GRID: Final = 0.5  # points snap to half squares
DIGITS: Final = 3
COLOURS: Final = ("white", "blue", "green", "yellow", "red")

Place = tuple[float, float]

_PLAIN_NAME: Final = re.compile(r"[A-Za-z][A-Za-z0-9']*")
_BAD_NAME: Final = re.compile(r"[(),:;.{}$\\%\[\]\s]")


class Side8(StrEnum):
    """Where the name of a point stands, in TikZ's words. AUTO: away from what is joined to
    the point."""

    AUTO = "auto"
    ABOVE = "above"
    ABOVE_RIGHT = "above right"
    RIGHT = "right"
    BELOW_RIGHT = "below right"
    BELOW = "below"
    BELOW_LEFT = "below left"
    LEFT = "left"
    ABOVE_LEFT = "above left"
    CENTRE = "centre"  # on the point itself: words with no dot


DIRECTIONS: Final[dict[Side8, tuple[int, int]]] = {
    Side8.RIGHT: (1, 0),
    Side8.ABOVE_RIGHT: (1, 1),
    Side8.ABOVE: (0, 1),
    Side8.ABOVE_LEFT: (-1, 1),
    Side8.LEFT: (-1, 0),
    Side8.BELOW_LEFT: (-1, -1),
    Side8.BELOW: (0, -1),
    Side8.BELOW_RIGHT: (1, -1),
    Side8.CENTRE: (0, 0),
}
_ROUND: Final = tuple(DIRECTIONS)[:8]  # from the right, turning left


class Arrow(StrEnum):
    NONE = "none"
    END = "end"
    START = "start"
    BOTH = "both"


class Mark(StrEnum):
    """On the middle of a side: strokes for equal lengths, arrowheads for parallel sides."""

    NONE = ""
    ONE = "|"
    TWO = "||"
    THREE = "|||"
    PARALLEL = ">"
    PARALLEL_TWO = ">>"


class Fill(StrEnum):
    NONE = "none"
    SHADE = "shade"  # see-through, with its edge
    ONLY = "only"  # see-through, with no edge


class Sign(StrEnum):
    """What marks an angle."""

    ONE = "1"
    TWO = "2"
    THREE = "3"
    RIGHT = "right"

    @property
    def arcs(self) -> int:
        return 0 if self is Sign.RIGHT else int(self.value)


@dataclass(frozen=True)
class Point:
    """``name`` is what shapes and LaTeX call it, ``label`` what stands beside it."""

    name: str
    x: float
    y: float
    label: str = ""
    dot: bool = True
    side: Side8 = Side8.AUTO
    colour: str = "white"

    @property
    def at(self) -> Place:
        return self.x, self.y

    @property
    def is_text(self) -> bool:
        """Words of their own: no dot, and a label that is not the name."""
        return not self.dot and bool(self.label) and self.label != self.name


@dataclass(frozen=True)
class Edge:
    """The label and the mark of a line, or of one side of a polygon. ``flip``: the label on
    the other side than usual: inside a polygon, or below a line."""

    label: str = ""
    flip: bool = False
    mark: Mark = Mark.NONE


@dataclass(frozen=True)
class Line:
    a: str
    b: str
    edge: Edge = Edge()
    arrow: Arrow = Arrow.NONE
    style: LineStyle = LineStyle.SOLID
    colour: str = "white"

    @property
    def joined(self) -> tuple[str, ...]:
        return self.a, self.b


@dataclass(frozen=True)
class Polygon:
    points: tuple[str, ...]  # three or more
    edges: tuple[Edge, ...] = ()  # one for each side, from its point to the next
    fill: Fill = Fill.SHADE
    style: LineStyle = LineStyle.SOLID
    colour: str = "blue"

    def __post_init__(self) -> None:
        missing = len(self.points) - len(self.edges)
        if missing:
            edges = (*self.edges, *[Edge()] * max(missing, 0))[: len(self.points)]
            object.__setattr__(self, "edges", edges)

    @property
    def joined(self) -> tuple[str, ...]:
        return self.points

    def sides(self) -> tuple[tuple[str, str], ...]:
        return tuple(pairwise((*self.points, self.points[0])))


@dataclass(frozen=True)
class Circle:
    centre: str
    radius: float
    fill: Fill = Fill.NONE
    style: LineStyle = LineStyle.SOLID
    colour: str = "white"

    @property
    def joined(self) -> tuple[str, ...]:
        return (self.centre,)


@dataclass(frozen=True)
class Arc:
    """From ``start`` to ``end``, in degrees, turning left."""

    centre: str
    radius: float
    start: float
    end: float
    style: LineStyle = LineStyle.SOLID
    colour: str = "white"

    @property
    def joined(self) -> tuple[str, ...]:
        return (self.centre,)

    @property
    def sweep(self) -> float:
        return (self.end - self.start) % 360 or 360.0


@dataclass(frozen=True)
class Angle:
    """At ``vertex``, between the ways to ``a`` and ``b``; make one with ``angle``."""

    a: str
    vertex: str
    b: str
    label: str = ""
    sign: Sign = Sign.ONE
    large: bool = False  # the outer way round
    fill: bool = True
    colour: str = "yellow"

    @property
    def joined(self) -> tuple[str, ...]:
        return self.a, self.vertex, self.b


Shape = Line | Polygon | Circle | Arc | Angle


@dataclass(frozen=True)
class Ref:
    """One thing of a diagram: a point or a shape by its index, or a side of a polygon."""

    index: int
    point: bool = False
    side: int | None = None


@dataclass(frozen=True)
class Diagram:
    points: tuple[Point, ...] = ()
    shapes: tuple[Shape, ...] = ()

    def is_blank(self) -> bool:
        """Nothing that shows: points with no dot, no label and nothing joined do not."""
        return not self.shapes and not any(p.dot or p.label for p in self.points)

    def index_of(self, name: str) -> int | None:
        return next((i for i, p in enumerate(self.points) if p.name == name), None)

    def point(self, name: str) -> Point:
        index = self.index_of(name)
        if index is None:
            raise KeyError(name)
        return self.points[index]

    def at(self, name: str) -> Place:
        return self.point(name).at

    def places(self) -> dict[str, Place]:
        return {p.name: p.at for p in self.points}

    def with_point(self, index: int, point: Point) -> Diagram:
        return replace(self, points=(*self.points[:index], point, *self.points[index + 1 :]))

    def with_shape(self, index: int, shape: Shape) -> Diagram:
        return replace(self, shapes=(*self.shapes[:index], shape, *self.shapes[index + 1 :]))

    def adding(self, *shapes: Shape) -> Diagram:
        return replace(self, shapes=(*self.shapes, *shapes))

    # Storing it

    def to_json(self) -> str:
        data = {
            KEY: 1,
            "points": [_point_data(p) for p in self.points],
            "shapes": [_shape_data(s) for s in self.shapes],
        }
        return json.dumps(data, ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> Diagram:
        """The diagram in ``text``. What cannot be used in it is left out: a diagram from a
        damaged row still opens."""
        try:
            data = json.loads(text)
        except ValueError:
            return cls()
        if not isinstance(data, dict):
            return cls()
        points: dict[str, Point] = {}
        for item in _dicts(data.get("points"))[:MAX_POINTS]:
            point = _point_from(item)
            if point is not None and point.name not in points:
                points[point.name] = point
        shapes = [_shape_from(item) for item in _dicts(data.get("shapes"))[:MAX_SHAPES]]
        good = tuple(s for s in shapes if s is not None and is_sound(s, points))
        return cls(tuple(points.values()), good)


# JSON: what is as usual is left out


def _dicts(value: object) -> list[dict[str, object]]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _short(value: float) -> float:
    """``3`` and not ``3.0``, so that the same diagram is always the same text."""
    return int(value) if value == int(value) else value


def _point_data(point: Point) -> dict[str, object]:
    data: dict[str, object] = {"name": point.name, "x": _short(point.x), "y": _short(point.y)}
    if point.label:
        data["label"] = point.label
    if not point.dot:
        data["dot"] = False
    if point.side is not Side8.AUTO:
        data["side"] = point.side.value
    data["colour"] = point.colour
    return data


def _edge_data(edge: Edge) -> dict[str, object]:
    data: dict[str, object] = {}
    if edge.label:
        data["label"] = edge.label
    if edge.flip:
        data["flip"] = True
    if edge.mark:
        data["mark"] = edge.mark.value
    return data


def _shape_data(shape: Shape) -> dict[str, object]:
    data: dict[str, object] = {"colour": shape.colour}
    match shape:
        case Line():
            data |= {"kind": "line", "points": [shape.a, shape.b], "arrow": shape.arrow.value}
            data["edges"] = [_edge_data(shape.edge)]
        case Polygon():
            data |= {"kind": "polygon", "points": list(shape.points), "fill": shape.fill.value}
            data["edges"] = [_edge_data(e) for e in shape.edges]
        case Circle():
            data |= {"kind": "circle", "points": [shape.centre]}
            data["radius"] = _short(shape.radius)
            data["fill"] = shape.fill.value
        case Arc():
            data |= {"kind": "arc", "points": [shape.centre]}
            data["radius"] = _short(shape.radius)
            data |= {"start": _short(shape.start), "end": _short(shape.end)}
        case Angle():
            data |= {"kind": "angle", "points": list(shape.joined), "sign": shape.sign.value}
            data |= {"label": shape.label, "large": shape.large, "fill": shape.fill}
    if not isinstance(shape, Angle):
        data["style"] = shape.style.value
    return data


def _text(value: object) -> str:
    return clean(value) if isinstance(value, str) else ""


def clean(text: str) -> str:
    """A name or a label as it is kept: one line, not too long."""
    return " ".join(text.split())[:MAX_TEXT]


def _number(value: object, low: float = -MAX_PLACE, high: float = MAX_PLACE) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float) or not math.isfinite(value):
        return None
    return tidy(value) if low <= value <= high else None


def _one_of[E: StrEnum](kind: type[E], value: object, usual: E) -> E:
    return kind(value) if isinstance(value, str) and value in {k.value for k in kind} else usual


def _colour(value: object, usual: str) -> str:
    return value if isinstance(value, str) and value in COLOURS else usual


def _point_from(data: dict[str, object]) -> Point | None:
    name, x, y = data.get("name"), _number(data.get("x")), _number(data.get("y"))
    if not isinstance(name, str) or not is_name(name) or x is None or y is None:
        return None
    return Point(
        name,
        x,
        y,
        _text(data.get("label")),
        data.get("dot") is not False,
        _one_of(Side8, data.get("side"), Side8.AUTO),
        _colour(data.get("colour"), "white"),
    )


def _edge_from(data: dict[str, object]) -> Edge:
    mark = _one_of(Mark, data.get("mark"), Mark.NONE)
    return Edge(_text(data.get("label")), data.get("flip") is True, mark)


def _shape_from(data: dict[str, object]) -> Shape | None:
    found = data.get("points")
    names = tuple(n for n in found if isinstance(n, str)) if isinstance(found, list) else ()
    edges = tuple(_edge_from(e) for e in _dicts(data.get("edges")))
    style = _one_of(LineStyle, data.get("style"), LineStyle.SOLID)
    radius = _number(data.get("radius"), MIN_RADIUS)
    match data.get("kind"), len(names):
        case "line", 2:
            arrow = _one_of(Arrow, data.get("arrow"), Arrow.NONE)
            colour = _colour(data.get("colour"), "white")
            return Line(names[0], names[1], edges[0] if edges else Edge(), arrow, style, colour)
        case "polygon", count if count >= 3:
            fill = _one_of(Fill, data.get("fill"), Fill.NONE)
            return Polygon(names, edges, fill, style, _colour(data.get("colour"), "blue"))
        case "circle", 1 if radius is not None:
            fill = _one_of(Fill, data.get("fill"), Fill.NONE)
            return Circle(names[0], radius, fill, style, _colour(data.get("colour"), "white"))
        case "arc", 1 if radius is not None:
            start, end = _number(data.get("start")), _number(data.get("end"))
            if start is None or end is None:
                return None
            colour = _colour(data.get("colour"), "white")
            return Arc(names[0], radius, start, end, style, colour)
        case "angle", 3:
            return angle(
                *names,
                label=_text(data.get("label")),
                sign=_one_of(Sign, data.get("sign"), Sign.ONE),
                large=data.get("large") is True,
                fill=data.get("fill") is not False,
                colour=_colour(data.get("colour"), "yellow"),
            )
    return None


def is_sound(shape: Shape, points: Iterable[str]) -> bool:
    """Its points are there, and it is not folded onto one of them."""
    names = shape.joined
    if not set(names) <= set(points):
        return False
    if isinstance(shape, Polygon):
        return len(set(names)) >= 3 and all(a != b for a, b in shape.sides())
    return len(set(names)) == len(names)


# Names


def tidy(value: float) -> float:
    return round(float(value), DIGITS) + 0.0  # no -0


def is_name(name: str) -> bool:
    return bool(name) and len(name) <= MAX_TEXT and _BAD_NAME.search(name) is None


def free_name(diagram: Diagram, taken: Iterable[str] = ()) -> str:
    """The next letter no point has: A, B ... Z, then A1, B1 ..."""
    used = {p.name for p in diagram.points} | set(taken)
    for turn in range(MAX_POINTS + 2):
        for letter in "ABCDEFGHIJKLMNOPQRSTUVWXYZ":
            name = f"{letter}{turn or ''}"
            if name not in used:
                return name
    raise ValueError("no name left")  # pragma: no cover (there are fewer points than names)


def free_text_name(diagram: Diagram, taken: Iterable[str] = (), stem: str = "T") -> str:
    """A name for a point that has none of its own: T1, T2 ..."""
    used = {p.name for p in diagram.points} | set(taken)
    return next(n for n in (f"{stem}{i}" for i in range(1, MAX_POINTS * 3)) if n not in used)


def renamed(diagram: Diagram, index: int, label: str) -> Diagram:
    """Point ``index`` with ``label`` beside it. That is its name too if it can be one and is
    free, so the LaTeX and the list say what the student sees."""
    point, label = diagram.points[index], clean(label)
    free = all(p.name != label for i, p in enumerate(diagram.points) if i != index)
    name = label if point.dot and _PLAIN_NAME.fullmatch(label) and free else point.name
    done = diagram.with_point(index, replace(point, label=label, name=name))
    if name == point.name:
        return done
    shapes = tuple(_mapped(s, lambda n: name if n == point.name else n) for s in done.shapes)
    return replace(done, shapes=shapes)


def _mapped(shape: Shape, new: Callable[[str], str]) -> Shape:
    """``shape`` on the points ``new`` gives for its own."""
    match shape:
        case Line():
            return replace(shape, a=new(shape.a), b=new(shape.b))
        case Polygon():
            return replace(shape, points=tuple(map(new, shape.points)))
        case Circle() | Arc():
            return replace(shape, centre=new(shape.centre))
        case Angle():
            return angle(
                new(shape.a),
                new(shape.vertex),
                new(shape.b),
                label=shape.label,
                sign=shape.sign,
                large=shape.large,
                fill=shape.fill,
                colour=shape.colour,
            )


def angle(
    a: str,
    vertex: str,
    b: str,
    *,
    label: str = "",
    sign: Sign = Sign.ONE,
    large: bool = False,
    fill: bool = True,
    colour: str = "yellow",
) -> Angle:
    """The angle at ``vertex``. Its two ways have no order, so they are kept in one."""
    a, b = sorted((a, b))
    return Angle(a, vertex, b, label, sign, large, fill, colour)


# Where things are


def way(start: Place, end: Place) -> float:
    """The direction from ``start`` to ``end``, in degrees from 0 to 360."""
    return math.degrees(math.atan2(end[1] - start[1], end[0] - start[0])) % 360


def on_circle(centre: Place, radius: float, degrees: float) -> Place:
    turn = math.radians(degrees)
    return centre[0] + radius * math.cos(turn), centre[1] + radius * math.sin(turn)


def turn(shape: Angle, places: dict[str, Place]) -> tuple[float, float]:
    """Where an angle starts, in degrees, and how far it turns left from there."""
    vertex = places[shape.vertex]
    first, second = way(vertex, places[shape.a]), way(vertex, places[shape.b])
    if (second - first) % 360 > 180 + 1e-9:
        first, second = second, first
    if shape.large:
        first, second = second, first
    return first, (second - first) % 360


def ordered(shape: Angle, places: dict[str, Place]) -> tuple[str, str]:
    """Its two outer points, the one it turns left from first: TikZ's order."""
    first, _ = turn(shape, places)
    starts = way(places[shape.vertex], places[shape.a])
    apart = abs((starts - first + 180) % 360 - 180)
    return (shape.a, shape.b) if apart < 1e-6 else (shape.b, shape.a)


def is_large(a: str, vertex: str, b: str, places: dict[str, Place]) -> bool:
    """Whether the way left from ``a`` round to ``b`` is the outer one."""
    small = angle(a, vertex, b)
    return ordered(small, places)[0] != a


def nearest_side(dx: float, dy: float) -> Side8:
    return _ROUND[round(math.degrees(math.atan2(dy, dx)) / 45) % 8]


def _segments(shape: Shape) -> tuple[tuple[str, str], ...]:
    match shape:
        case Line():
            return ((shape.a, shape.b),)
        case Polygon():
            return shape.sides()
    return ()


def _unit(start: Place, end: Place) -> Place:
    size = math.dist(start, end)
    return ((end[0] - start[0]) / size, (end[1] - start[1]) / size) if size > 1e-9 else (0.0, 0.0)


def auto_sides(diagram: Diagram) -> dict[str, Side8]:
    """Where each point's name stands if it is to find its own place: away from the lines
    that meet there, and outside a circle it is on. One look at all of them at once, as a
    drag asks for it on every move."""
    places = diagram.places()
    pulls: dict[str, list[Place]] = {name: [] for name in places}
    for shape in diagram.shapes:
        for a, b in _segments(shape):
            pulls[a].append(_unit(places[a], places[b]))
            pulls[b].append(_unit(places[b], places[a]))
        if isinstance(shape, Circle):
            centre = places[shape.centre]
            for name, at in places.items():
                if abs(math.dist(centre, at) - shape.radius) < 0.02:
                    pulls[name].append(_unit(at, centre))
    found: dict[str, Side8] = {}
    for name, pull in pulls.items():
        x, y = -sum(p[0] for p in pull), -sum(p[1] for p in pull)
        if math.hypot(x, y) < 0.05:  # nothing there, or as much on every side
            x, y = _clear_way(pull)
        found[name] = nearest_side(x, y)
    return found


def _clear_way(pull: list[Place]) -> Place:
    """The middle of the widest gap between the lines of a point; above it with none."""
    ways = sorted(math.degrees(math.atan2(y, x)) % 360 for x, y in pull if x or y)
    if not ways:
        return 0.0, 1.0
    gaps = [(b - a, a) for a, b in pairwise((*ways, ways[0] + 360))]
    size, start = max(gaps, key=lambda g: (round(g[0], 6), g[1] < 180))
    return on_circle((0.0, 0.0), 1.0, start + size / 2)


def turns_left(points: Iterable[Place]) -> bool:
    """Whether the corners go round to the left."""
    corners = list(points)
    return sum(a[0] * b[1] - b[0] * a[1] for a, b in pairwise((*corners, corners[0]))) > 0


def label_way(start: Place, end: Place, *, outside: bool | None, flip: bool) -> Place:
    """The way from the middle of a side to its label. ``outside``: for a polygon, whether it
    turns left; None for a line, whose label is above it, or left of one straight up."""
    x, y = _unit(start, end)
    x, y = -y, x  # to the left of the way it goes
    below = y < -1e-9 or (abs(y) <= 1e-9 and x > 0)
    other = below if outside is None else outside
    if other != flip:
        x, y = -x, -y
    return x, y


# Changing it


def move(diagram: Diagram, names: Iterable[str], by: Place) -> Diagram:
    """Those points moved, and so all that is joined to them."""
    moved = set(names)
    limit = MAX_PLACE

    def there(point: Point) -> Point:
        if point.name not in moved:
            return point
        x = min(max(point.x + by[0], -limit), limit)
        y = min(max(point.y + by[1], -limit), limit)
        return replace(point, x=tidy(x), y=tidy(y))

    return replace(diagram, points=tuple(map(there, diagram.points)))


def merged(diagram: Diagram, name: str) -> Diagram:
    """Point ``name`` and the one it was put on are one point now, the one that was there,
    unless that would fold a shape onto itself: then both stay."""
    at = diagram.at(name)
    other = next(
        (p.name for p in diagram.points if p.name != name and math.dist(p.at, at) < 1e-6), None
    )
    if other is None:
        return diagram
    shapes = [_mapped(s, lambda n: other if n == name else n) for s in diagram.shapes]
    left = tuple(p for p in diagram.points if p.name != name)
    if not all(is_sound(s, [p.name for p in left]) for s in shapes):
        return diagram
    return Diagram(left, tuple(dict.fromkeys(shapes)))  # two that are the same now are one


def without(diagram: Diagram, ref: Ref) -> Diagram:
    """Take ``ref`` out: a point with all that is joined to it, a shape without its points. A
    side is the polygon's: the whole of it goes."""
    if not ref.point:
        shapes = diagram.shapes
        return replace(diagram, shapes=(*shapes[: ref.index], *shapes[ref.index + 1 :]))
    name = diagram.points[ref.index].name
    points = (*diagram.points[: ref.index], *diagram.points[ref.index + 1 :])
    return Diagram(points, tuple(s for s in diagram.shapes if name not in s.joined))


def without_all(diagram: Diagram, refs: Iterable[Ref]) -> Diagram:
    """Take all of ``refs`` out at once, each as ``without`` does."""
    gone = list(refs)
    names = {diagram.points[r.index].name for r in gone if r.point}
    shapes = {r.index for r in gone if not r.point}
    return Diagram(
        tuple(p for p in diagram.points if p.name not in names),
        tuple(
            s
            for i, s in enumerate(diagram.shapes)
            if i not in shapes and names.isdisjoint(s.joined)
        ),
    )


def has(diagram: Diagram, ref: Ref | None) -> bool:
    if ref is None:
        return False
    if ref.point:
        return 0 <= ref.index < len(diagram.points)
    if not 0 <= ref.index < len(diagram.shapes):
        return False
    shape = diagram.shapes[ref.index]
    return ref.side is None or (isinstance(shape, Polygon) and ref.side < len(shape.points))


def item(diagram: Diagram, ref: Ref) -> Point | Shape | Edge:
    """What ``ref`` is, for a side its ``Edge``."""
    if ref.point:
        return diagram.points[ref.index]
    shape = diagram.shapes[ref.index]
    if ref.side is not None and isinstance(shape, Polygon):
        return shape.edges[ref.side]
    return shape


def points_of(diagram: Diagram, ref: Ref) -> tuple[str, ...]:
    """The points that move when ``ref`` is dragged."""
    if ref.point:
        return (diagram.points[ref.index].name,)
    shape = diagram.shapes[ref.index]
    if isinstance(shape, Angle):
        return (shape.vertex,)
    if ref.side is not None and isinstance(shape, Polygon):
        return shape.sides()[ref.side]
    return tuple(dict.fromkeys(shape.joined))


SHARED: Final = ("colour", "fill", "style", "mark")  # what several things can have in common


def shared(diagram: Diagram, refs: Iterable[Ref]) -> dict[str, object]:
    """What every one of ``refs`` has, and its value: None where they differ. A side selected
    with its polygon does not count: its colour and line are the polygon's."""
    chosen = list(refs)
    whole = {r.index for r in chosen if not r.point and r.side is None}
    values: list[dict[str, object]] = []
    for ref in chosen:
        if ref.side is not None and ref.index in whole:
            continue
        match item(diagram, ref):
            case Point() as p:
                values.append({"colour": p.colour})
            case Edge() as e:
                values.append({"mark": e.mark})
            case Line() as s:
                values.append({"colour": s.colour, "style": s.style, "mark": s.edge.mark})
            case Polygon() | Circle() as s:
                values.append({"colour": s.colour, "fill": s.fill, "style": s.style})
            case Arc() as s:
                values.append({"colour": s.colour, "style": s.style})
            case Angle() as s:
                values.append({"colour": s.colour})
    found: dict[str, object] = {}
    for name in SHARED:
        if values and all(name in v for v in values):
            first = values[0][name]
            found[name] = first if all(v[name] == first for v in values) else None
    return found


def with_shared(diagram: Diagram, refs: Iterable[Ref], name: str, value: object) -> Diagram:
    """All of ``refs`` with ``name``, one of what they have in common, set."""
    chosen = list(refs)
    whole = {r.index for r in chosen if not r.point and r.side is None}
    for ref in chosen:
        if ref.side is None or ref.index not in whole:
            diagram = with_value(diagram, ref, name, value)
    return diagram


def with_value(diagram: Diagram, ref: Ref, name: str, value: object) -> Diagram:
    """``ref`` with its ``name`` (a field of it, or of the ``edge`` of a line) set."""
    found = item(diagram, ref)
    if isinstance(value, str) and name == "label":
        value = clean(value)
    if isinstance(found, Point):
        if name == "label":
            return renamed(diagram, ref.index, str(value))
        return diagram.with_point(ref.index, replace(found, **{name: value}))  # type: ignore[arg-type]
    shape = diagram.shapes[ref.index]
    if isinstance(found, Edge) and isinstance(shape, Polygon) and ref.side is not None:
        edge = replace(found, **{name: value})  # type: ignore[arg-type]
        edges = (*shape.edges[: ref.side], edge, *shape.edges[ref.side + 1 :])
        return diagram.with_shape(ref.index, replace(shape, edges=edges))
    if isinstance(shape, Line) and name in ("label", "flip", "mark"):
        edge = replace(shape.edge, **{name: value})  # type: ignore[arg-type]
        return diagram.with_shape(ref.index, replace(shape, edge=edge))
    return diagram.with_shape(ref.index, replace(shape, **{name: value}))  # type: ignore[arg-type]


# Finding things


def _to_segment(at: Place, a: Place, b: Place) -> float:
    """How far ``at`` is from the line between ``a`` and ``b``."""
    x, y = b[0] - a[0], b[1] - a[1]
    size = x * x + y * y
    share = 0.0 if size < 1e-12 else ((at[0] - a[0]) * x + (at[1] - a[1]) * y) / size
    share = min(max(share, 0.0), 1.0)
    return math.dist(at, (a[0] + share * x, a[1] + share * y))


def _in_polygon(at: Place, corners: list[Place]) -> bool:
    inside = False
    for (ax, ay), (bx, by) in pairwise((*corners, corners[0])):
        if (ay > at[1]) != (by > at[1]) and at[0] < (bx - ax) * (at[1] - ay) / (by - ay) + ax:
            inside = not inside
    return inside


def near_point(diagram: Diagram, at: Place, reach: float) -> str | None:
    """The point nearest to ``at``, the one made last if two are in one place."""
    near = [(math.dist(p.at, at), -i, p.name) for i, p in enumerate(diagram.points)]
    near = [n for n in near if n[0] <= reach]
    return min(near)[2] if near else None


def hit(
    diagram: Diagram, at: Place, reach: float, arc: float = 0.5, *, insides: bool = True
) -> Ref | None:
    """What is at ``at``: a point first, then a line, a side or a circle's edge, then an angle
    (``arc``: how large they are drawn), then, with ``insides``, the inside of a shape. What
    was drawn last wins, as it is on top."""
    name = near_point(diagram, at, reach)
    if name is not None:
        index = diagram.index_of(name)
        return Ref(index, point=True) if index is not None else None
    places = diagram.places()
    shapes = list(enumerate(diagram.shapes))[::-1]
    best: tuple[float, Ref] | None = None
    for index, shape in shapes:
        found: list[tuple[float, Ref]] = []
        for side, (a, b) in enumerate(_segments(shape)):
            part = side if isinstance(shape, Polygon) else None
            found.append((_to_segment(at, places[a], places[b]), Ref(index, side=part)))
        if isinstance(shape, Circle | Arc):
            centre = places[shape.centre]
            on = isinstance(shape, Circle) or (way(centre, at) - shape.start) % 360 <= shape.sweep
            if on:
                found.append((abs(math.dist(centre, at) - shape.radius), Ref(index)))
        for distance, ref in found:
            if distance <= reach and (best is None or distance < best[0] - 1e-9):
                best = distance, ref
    if best is not None:
        return best[1]
    for index, shape in shapes:
        if isinstance(shape, Angle) and math.dist(places[shape.vertex], at) <= arc:
            start, size = turn(shape, places)
            if (way(places[shape.vertex], at) - start) % 360 <= size:
                return Ref(index)
    for index, shape in shapes if insides else ():
        if isinstance(shape, Polygon) and _in_polygon(at, [places[n] for n in shape.points]):
            return Ref(index)
        if not isinstance(shape, Circle) or shape.fill is Fill.NONE:
            continue
        if math.dist(places[shape.centre], at) <= shape.radius:
            return Ref(index)
    return None


def every(diagram: Diagram) -> tuple[Ref, ...]:
    """Every point and every whole shape, in the order of the list."""
    return tuple(r for r in listed(diagram) if r.side is None)


def inside(diagram: Diagram, start: Place, end: Place, arc: float = 0.5) -> tuple[Ref, ...]:
    """What is wholly in the box between two of its corners. An angle is where its sign is
    (``arc``: how large they are drawn at most); a side comes with its polygon."""
    (left, right), (low, high) = (sorted((start[i], end[i])) for i in (0, 1))
    places = diagram.places()

    def within(at: Place) -> bool:
        return left - 1e-6 <= at[0] <= right + 1e-6 and low - 1e-6 <= at[1] <= high + 1e-6

    def spread(ref: Ref) -> list[Place]:
        if ref.point:
            return [diagram.points[ref.index].at]
        match diagram.shapes[ref.index]:
            case Circle() as s:
                (x, y), r = places[s.centre], s.radius
                return [(x - r, y - r), (x + r, y + r)]
            case Arc() as s:
                return arc_places(s, places[s.centre])
            case Angle() as s:
                middle = places[s.vertex]
                short = min(math.dist(middle, places[n]) for n in (s.a, s.b))
                turned, size = turn(s, places)
                sign = Arc(s.vertex, min(arc, short * 0.45), turned, turned + size)
                return [middle, *arc_places(sign, middle)]
            case shape:
                return [places[n] for n in shape.joined]

    return tuple(r for r in every(diagram) if all(map(within, spread(r))))


def corner(diagram: Diagram, at: Place) -> tuple[str, str, str] | None:
    """The corner ``at`` is inside of: a point and the two lines from it on either side of
    ``at``, the nearest such point. For an angle made with one click."""
    places = diagram.places()
    joined: dict[str, set[str]] = {}
    for shape in diagram.shapes:
        for a, b in _segments(shape):
            joined.setdefault(a, set()).add(b)
            joined.setdefault(b, set()).add(a)
    best: tuple[float, tuple[str, str, str]] | None = None
    for vertex, others in joined.items():
        around = sorted((way(places[vertex], places[o]), o) for o in others)
        here = way(places[vertex], at)
        for (first, a), (second, b) in pairwise((*around, *around[:1])):
            size = (second - first) % 360
            if a == b or not 0.01 < size < 179.99 or (here - first) % 360 >= size:
                continue
            distance = math.dist(places[vertex], at)
            if distance > max(math.dist(places[vertex], places[o]) for o in (a, b)):
                continue
            if best is None or distance < best[0]:
                best = distance, (a, vertex, b)
    return best[1] if best is not None else None


# Snapping


@dataclass(frozen=True)
class Spot:
    """A place for a point. ``name``: the point that is there. ``on_circle``: put on the edge
    of a circle."""

    x: float
    y: float
    name: str | None = None
    on_circle: bool = False

    @property
    def at(self) -> Place:
        return self.x, self.y


def _rings(diagram: Diagram, skip: frozenset[str]) -> Iterator[tuple[Place, float]]:
    places = diagram.places()
    for shape in diagram.shapes:
        if isinstance(shape, Circle | Arc) and shape.centre not in skip:
            yield places[shape.centre], shape.radius


def to_grid(value: float) -> float:
    return tidy(round(value / GRID) * GRID)


def snapped(
    diagram: Diagram,
    at: Place,
    reach: float,
    *,
    snap: bool = True,
    skip: frozenset[str] = frozenset(),
) -> Spot:
    """Where a click at ``at`` puts a point: on one within ``reach``, on a circle, else on the
    grid. ``skip``: the points being dragged, which do not hold themselves."""
    others = replace(diagram, points=tuple(p for p in diagram.points if p.name not in skip))
    name = near_point(others, at, reach)
    if name is not None:
        return Spot(*others.at(name), name)
    if not snap:
        return Spot(tidy(at[0]), tidy(at[1]))
    for centre, radius in _rings(diagram, skip):
        if abs(math.dist(centre, at) - radius) <= reach * 0.8:
            return Spot(*_round_place(centre, radius, at, reach), on_circle=True)
    return Spot(to_grid(at[0]), to_grid(at[1]))


def _round_place(centre: Place, radius: float, at: Place, reach: float) -> Place:
    """The place on a circle nearest to ``at``, or beside it one on the grid (2, 0) or a round
    one (1.6, 1.2)."""
    x, y = on_circle(centre, radius, way(centre, at))
    grid = to_grid(at[0]), to_grid(at[1])
    near = round(x, 1) + 0.0, round(y, 1) + 0.0
    for place, far in ((grid, reach), (near, math.inf)):
        if math.dist(place, at) <= far and abs(math.dist(centre, place) - radius) < 1e-6:
            return place
    return tidy(x), tidy(y)


def stepped(value: float, step: int, size: float) -> float:
    """The next multiple of ``size`` from ``value``, up (1) or down (-1): an arrow key."""
    count = value / size
    count = math.floor(count + 1e-6) + 1 if step > 0 else math.ceil(count - 1e-6) - 1
    return tidy(count * size) if step else value


def key_spot(
    diagram: Diagram,
    at: Place,
    across: bool,
    size: float,
    *,
    snap: bool = True,
    skip: frozenset[str] = frozenset(),
) -> Spot:
    """Where the keyboard's cross at ``at`` puts a point, after a step of ``size`` sideways
    (``across``) or up and down: on a point or a circle that lies within half a step along
    that way, so the arrows can reach each of them and are never held by one."""
    reach = size / 2 + 1e-6
    others = replace(diagram, points=tuple(p for p in diagram.points if p.name not in skip))
    name = near_point(others, at, reach if snap else 0.02)
    if name is not None:
        return Spot(*others.at(name), name)
    if snap:
        near: list[tuple[float, Place]] = []
        for centre, radius in _rings(diagram, skip):
            off = at[1] - centre[1] if across else at[0] - centre[0]
            if abs(off) > radius:
                continue
            half = math.sqrt(radius * radius - off * off)
            for sign in (-half, half):
                found = (centre[0] + sign, at[1]) if across else (at[0], centre[1] + sign)
                near.append((math.dist(found, at), (tidy(found[0]), tidy(found[1]))))
        if near and min(near)[0] <= reach:
            return Spot(*min(near)[1], on_circle=True)
    return Spot(tidy(at[0]), tidy(at[1]))


# In words

_SHAPE_NAMES: Final = {3: "Triangle", 4: "Quadrilateral"}


def _said(diagram: Diagram, name: str) -> str:
    """What a point is called in a list: what stands beside it, if that is short."""
    label = diagram.point(name).label
    return label if 0 < len(label) <= 4 and "$" not in label else name


def ref_name(diagram: Diagram, ref: Ref) -> str:
    """``Point A``, ``Side AB``, ``Triangle ABC``: for the list and its heading."""

    def said(*names: str) -> str:
        words = [_said(diagram, n) for n in names]
        return ("" if all(len(w) == 1 for w in words) else " ").join(words)

    if ref.point:
        point = diagram.points[ref.index]
        if point.is_text:
            return f"Text \u201c{point.label}\u201d"
        return f"Point {said(point.name)}"
    shape = diagram.shapes[ref.index]
    match shape:
        case Line():
            return f"Line {said(shape.a, shape.b)}"
        case Polygon():
            if ref.side is not None:
                return f"Side {said(*shape.sides()[ref.side])}"
            return f"{_SHAPE_NAMES.get(len(shape.points), 'Polygon')} {said(*shape.points)}"
        case Circle():
            return f"Circle at {said(shape.centre)}"
        case Arc():
            return f"Arc at {said(shape.centre)}"
        case Angle():
            return f"Angle {said(shape.a, shape.vertex, shape.b)}"


def ref_note(diagram: Diagram, ref: Ref) -> str:
    """What stands beside its name in the list: its label, or that an angle is right."""
    found = item(diagram, ref)
    match found:
        case Point():
            return found.label if not found.is_text and found.label != found.name else ""
        case Line():
            return found.edge.label
        case Angle():
            return found.label or ("right" if found.sign is Sign.RIGHT else "")
        case Edge():
            return found.label
    return ""


def listed(diagram: Diagram) -> tuple[Ref, ...]:
    """Everything there is, each shape after the last of its points, a polygon with its sides
    under it."""
    refs: list[Ref] = []
    seen: set[str] = set()
    waiting = dict(enumerate(diagram.shapes))
    for index, point in enumerate(diagram.points):
        refs.append(Ref(index, point=True))
        seen.add(point.name)
        for at, shape in list(waiting.items()):
            if set(shape.joined) <= seen:
                del waiting[at]
                refs.append(Ref(at))
                if isinstance(shape, Polygon):
                    refs += [Ref(at, side=i) for i in range(len(shape.points))]
    return tuple(refs)


_MARK_WORDS: Final = {
    Mark.ONE: "one stroke",
    Mark.TWO: "two strokes",
    Mark.THREE: "three strokes",
    Mark.PARALLEL: "parallel mark",
    Mark.PARALLEL_TWO: "double parallel mark",
}
_ARROW_WORDS: Final = {
    Arrow.END: "arrow at its end",
    Arrow.START: "arrow at its start",
    Arrow.BOTH: "arrows at both ends",
}


def description(diagram: Diagram) -> str:
    """The diagram in words, for a screen reader. Never a length it worked out itself."""
    if diagram.is_blank():
        return "Empty diagram"
    parts: list[str] = []
    joined = {name for shape in diagram.shapes for name in shape.joined}
    for ref in listed(diagram):
        found = item(diagram, ref)
        words = ref_name(diagram, ref)
        words = words[0].lower() + words[1:]
        match found:
            case Point():
                if found.name in joined and not found.is_text:
                    continue  # said with its shapes
            case Line():
                words += _edge_words(found.edge)
                if found.arrow is not Arrow.NONE:
                    words += f", {_ARROW_WORDS[found.arrow]}"
                if found.style is not LineStyle.SOLID:
                    words += f", {found.style.value}"
            case Edge():
                if found == Edge() or not (found.label or found.mark):
                    continue
                words += _edge_words(found)
            case Angle():
                words += f" {found.label}" if found.label else ""
                words += ", right angle" if found.sign is Sign.RIGHT else ""
        parts.append(words)
    return "Diagram: " + "; ".join(parts)


def _edge_words(edge: Edge) -> str:
    said = f" {edge.label}" if edge.label else ""
    return said + (f", {_MARK_WORDS[edge.mark]}" if edge.mark else "")


# How far it goes


@dataclass(frozen=True)
class Bounds:
    left: float = 0.0
    bottom: float = 0.0
    right: float = 0.0
    top: float = 0.0

    @property
    def width(self) -> float:
        return self.right - self.left

    @property
    def height(self) -> float:
        return self.top - self.bottom


def bounds(diagram: Diagram) -> Bounds:
    """The part of the plane it takes, without its labels."""
    places = diagram.places()
    found = list(places.values())
    for shape in diagram.shapes:
        if isinstance(shape, Circle):
            (x, y), r = places[shape.centre], shape.radius
            found += [(x - r, y - r), (x + r, y + r)]
        elif isinstance(shape, Arc):
            found += arc_places(shape, places[shape.centre])
    if not found:
        return Bounds()
    across, up = [p[0] for p in found], [p[1] for p in found]
    return Bounds(min(across), min(up), max(across), max(up))


def arc_places(arc: Arc, centre: Place) -> list[Place]:
    """The ends of an arc, and where it is furthest left, right, up and down."""
    turns = [arc.start, arc.start + arc.sweep]
    turns += [q for q in (0.0, 90.0, 180.0, 270.0) if (q - arc.start) % 360 <= arc.sweep]
    return [on_circle(centre, arc.radius, t) for t in turns]


# Drawing with the tools


class Tool(StrEnum):
    MOVE = "move"
    SELECT = "select"
    POINT = "point"
    LINE = "line"
    POLYGON = "polygon"
    CIRCLE = "circle"
    ARC = "arc"
    ANGLE = "angle"
    TEXT = "text"

    @property
    def draws(self) -> bool:
        """Whether a click makes something: not to move or to select."""
        return self not in (Tool.MOVE, Tool.SELECT)


NEW_TEXT: Final = "Text"


@dataclass(frozen=True)
class Looks:
    """How the next shape of each tool looks: as the last one was made."""

    line: Line = Line("", "")
    polygon: Polygon = field(default_factory=lambda: Polygon(("", "", "")))
    circle: Circle = Circle("", 1.0)
    arc: Arc = Arc("", 1.0, 0.0, 90.0)
    angle: Angle = Angle("", "", "")
    point: str = "white"


@dataclass(frozen=True)
class Placed:
    """What a click made: the diagram now, and the new thing (None: not finished yet)."""

    diagram: Diagram
    ref: Ref | None = None
    message: str = ""


class Pen:
    """A tool in use: the places chosen so far. The diagram changes only once the shape is
    whole, so stopping half-way leaves nothing behind, and a shape with its new points is one
    undo step."""

    def __init__(self, tool: Tool = Tool.MOVE) -> None:
        self.tool = tool
        self.spots: list[Spot] = []
        self.looks = Looks()

    def pick(self, tool: Tool) -> None:
        self.tool = tool
        self.spots.clear()

    def stop(self) -> bool:
        """Forget the places chosen. False if there were none."""
        had = bool(self.spots)
        self.spots.clear()
        return had

    def closes(self, spot: Spot) -> bool:
        """Whether ``spot`` closes the polygon being drawn."""
        return self.tool is Tool.POLYGON and bool(self.spots) and _same(spot, self.spots[0])

    def place(self, diagram: Diagram, spot: Spot, pointer: Place | None = None) -> Placed:
        """A click at ``spot``, or Enter on it. ``pointer``: where it really was, for the
        corner an angle is in."""
        if not self.tool.draws:
            return Placed(diagram)
        if self.tool is Tool.ANGLE and not self.spots and spot.name is None:
            return self._corner(diagram, pointer or spot.at)
        if self.tool in (Tool.POINT, Tool.TEXT) and spot.name is not None:
            index = diagram.index_of(spot.name)
            return Placed(diagram, Ref(index, point=True) if index is not None else None)
        if self.tool is Tool.ANGLE and spot.name is None:
            return Placed(diagram, message="An angle joins points that are there")
        if self.closes(spot):
            if len(self.spots) < 3:
                return Placed(diagram, message="A polygon has three points or more")
        elif any(_same(spot, s) for s in self.spots):
            return Placed(diagram)
        else:
            self.spots.append(spot)
        if not self._whole(closed=self.closes(spot) and len(self.spots) >= 3):
            return Placed(diagram)
        made = self._made(diagram, self.spots)
        self.spots.clear()
        there = _angle_there(diagram, made.shapes[-1]) if self.tool is Tool.ANGLE else None
        if there is not None:
            return Placed(diagram, there)
        if len(made.points) > MAX_POINTS:
            return Placed(diagram, message=f"A diagram has up to {MAX_POINTS} points")
        if len(made.shapes) > MAX_SHAPES:
            return Placed(diagram, message=f"A diagram has up to {MAX_SHAPES} shapes")
        if len(made.shapes) > len(diagram.shapes):
            return Placed(made, Ref(len(made.shapes) - 1))
        return Placed(made, Ref(len(made.points) - 1, point=True))

    def _whole(self, *, closed: bool) -> bool:
        needed = {Tool.POINT: 1, Tool.TEXT: 1, Tool.LINE: 2, Tool.CIRCLE: 2}
        needed |= {Tool.ARC: 3, Tool.ANGLE: 3}
        return closed if self.tool is Tool.POLYGON else len(self.spots) == needed[self.tool]

    def _corner(self, diagram: Diagram, at: Place) -> Placed:
        found = corner(diagram, at)
        if found is None:
            return Placed(diagram, message="Click inside a corner, or its three points")
        look = self.looks.angle
        made = angle(*found, sign=look.sign, colour=look.colour)
        there = _angle_there(diagram, made)
        if there is not None:
            return Placed(diagram, there)
        if len(diagram.shapes) >= MAX_SHAPES:
            return Placed(diagram, message=f"A diagram has up to {MAX_SHAPES} shapes")
        return Placed(diagram.adding(made), Ref(len(diagram.shapes)))

    def preview(self, diagram: Diagram, spot: Spot | None) -> Diagram:
        """The diagram with what is being drawn, as if ``spot`` were chosen now."""
        spots = list(self.spots)
        if spot is not None and not any(_same(spot, s) for s in spots):
            spots.append(spot)
        if not self.spots or len(spots) < 2:
            with_points, _ = self._joined(diagram, self.spots)
            return with_points
        if self.tool is Tool.POLYGON and len(spots) == 2:
            made, names = self._joined(diagram, spots)
            look = self.looks.polygon
            return made.adding(Line(names[0], names[1], style=look.style, colour=look.colour))
        if self.tool in (Tool.ARC, Tool.ANGLE) and len(spots) == 2:
            made, names = self._joined(diagram, spots)
            return made.adding(Line(names[0], names[1], style=LineStyle.DOTTED))
        return self._made(diagram, spots)

    def _joined(self, diagram: Diagram, spots: list[Spot]) -> tuple[Diagram, tuple[str, ...]]:
        """The diagram with a point at each of ``spots``, and their names."""
        names: list[str] = []
        for spot in spots:
            name = spot.name
            if name is None:
                name = free_name(diagram)
                new = Point(name, spot.x, spot.y, name, colour=self.looks.point)
                diagram = replace(diagram, points=(*diagram.points, new))
            names.append(name)
        return diagram, tuple(names)

    def _made(self, diagram: Diagram, spots: list[Spot]) -> Diagram:
        looks = self.looks
        if self.tool is Tool.TEXT:
            spot = spots[0]
            name = free_text_name(diagram)
            text = Point(name, spot.x, spot.y, NEW_TEXT, False, Side8.CENTRE)
            return replace(diagram, points=(*diagram.points, text))
        if self.tool in (Tool.CIRCLE, Tool.ARC):  # only the centre becomes a point
            made, (centre,) = self._joined(diagram, spots[:1])
            middle, edge = spots[0].at, spots[1].at
            radius = min(max(tidy(math.dist(middle, edge)), MIN_RADIUS), MAX_PLACE)
            if self.tool is Tool.CIRCLE:
                return made.adding(replace(looks.circle, centre=centre, radius=radius))
            start, end = way(middle, edge), way(middle, spots[2].at)
            if (end - start) % 360 > 180:  # the short way, whichever end was first
                start, end = end, start
            arc = replace(looks.arc, centre=centre, radius=radius, start=tidy(start))
            return made.adding(replace(arc, end=tidy(end)))
        made, names = self._joined(diagram, spots)
        if self.tool is Tool.LINE:
            return made.adding(replace(looks.line, a=names[0], b=names[1]))
        if self.tool is Tool.POLYGON:
            edges = (Edge(),) * len(names)
            return made.adding(replace(looks.polygon, points=names, edges=edges))
        if self.tool is Tool.ANGLE:
            return made.adding(angle(*names, sign=looks.angle.sign, colour=looks.angle.colour))
        return made


def _angle_there(diagram: Diagram, made: Shape) -> Ref | None:
    """The angle between the same sides, if there is one: it is selected, not drawn twice."""
    for index, shape in enumerate(diagram.shapes):
        if isinstance(shape, Angle) and isinstance(made, Angle) and shape.joined == made.joined:
            return Ref(index)
    return None


def _same(one: Spot, other: Spot) -> bool:
    if one.name is not None or other.name is not None:
        return one.name == other.name
    return math.dist(one.at, other.at) < 1e-6

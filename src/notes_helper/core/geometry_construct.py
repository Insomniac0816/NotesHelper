"""The constructions of the diagram pop-up (task 10.5): what each one is given, and the points and
lines it makes. Must not import Qt.

A ``Builder`` is a ``Pen`` with one more tool, CONSTRUCT, and a ``kind`` of it. A line is given by
a click on it or by its two points, so that the keyboard, which goes from point to point, reaches
all of them. As with the other tools the diagram changes only once it is all there, in one step.
What it makes are made points (``core.geometry_rules``) and plain shapes on them: each can be
renamed, coloured and deleted like any other.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from dataclasses import dataclass, replace
from enum import Enum, auto
from typing import Final

from notes_helper.core import geometry as geo
from notes_helper.core.geometry import (
    Angle,
    Circle,
    Diagram,
    Line,
    Looks,
    Pen,
    Place,
    Placed,
    Point,
    Ref,
    Shape,
    Sign,
    Spot,
    Tool,
)
from notes_helper.core.geometry_rules import Made, Rule


class Want(Enum):
    POINT = auto()  # one that is there, or a new one
    LINE = auto()  # a line, a side, or two points
    CIRCLE = auto()
    CORNER = auto()  # the inside of a corner, or three points


WANTS: Final[dict[Made, tuple[Want, ...]]] = {
    Made.MIDPOINT: (Want.LINE,),
    Made.FOOT: (Want.POINT, Want.LINE),
    Made.PARALLEL: (Want.POINT, Want.LINE),
    Made.BISECTOR: (Want.LINE,),
    Made.ANGLE: (Want.CORNER,),
    Made.TANGENT: (Want.POINT, Want.CIRCLE),
    Made.MEET: (Want.LINE, Want.LINE),
}
STEPS: Final[dict[Made, tuple[str, ...]]] = {  # what to click, one for each thing wanted
    Made.MIDPOINT: ("a line or a side",),
    Made.FOOT: ("the point it starts from", "the line"),
    Made.PARALLEL: ("the point it goes through", "the line"),
    Made.BISECTOR: ("a line or a side",),
    Made.ANGLE: ("inside a corner",),
    Made.TANGENT: ("a point outside the circle", "the circle"),
    Made.MEET: ("one line", "the other line"),
}
OTHER_POINT: Final = "the other point of that line"
CORNER_POINTS: Final = ("the corner", "a point on its other side")
DRAW_LINE: Final = "Draw a line or a shape first"
DRAW_LINES: Final = "Draw two lines or a shape first"
DRAW_CIRCLE: Final = "Draw a circle first"
NO_LINE: Final = "Click a line, or a point that is there"
NO_CIRCLE: Final = "Click a circle"
NO_CORNER: Final = "Click inside a corner, or its three points"
ON_LINE: Final = "The point is on that line already"
SAME_LINE: Final = "Choose another line"
KEY_REACH: Final = 0.12  # squares from the cross to what Enter takes


class _RefusedError(Exception):
    """What cannot be made, and why."""


@dataclass(frozen=True)
class Given:
    """What was chosen so far: for each thing that is wanted its points, or its circle."""

    parts: tuple[tuple[str, ...] | int, ...] = ()
    half: tuple[str, ...] = ()  # the points so far of a line or a corner


class Builder(Pen):
    def __init__(self, tool: Tool = Tool.MOVE) -> None:
        super().__init__(tool)
        self.kind = Made.MIDPOINT

    def build(self, kind: Made) -> None:
        self.kind = kind
        self.pick(Tool.CONSTRUCT)

    # What is chosen

    def given(self, diagram: Diagram, spots: Iterable[Spot] | None = None) -> Given:
        parts: list[tuple[str, ...] | int] = []
        half: tuple[str, ...] = ()
        wants = WANTS[self.kind]
        for spot in self.spots if spots is None else spots:
            want = wants[len(parts)]
            if want is Want.POINT:
                parts.append((spot.name or "",))
            elif want is Want.CIRCLE:
                parts.append(spot.on.index if spot.on is not None else -1)
            elif spot.on is not None:
                parts.append(_ends(diagram, spot.on))
                half = ()
            else:
                half = (*half, spot.name or "")
                if len(half) == (2 if want is Want.LINE else 3):
                    parts.append(half)
                    half = ()
        return Given(tuple(parts), half)

    def want(self, diagram: Diagram) -> Want | None:
        """What the next click is for; None with another tool."""
        done = len(self.given(diagram).parts)
        return WANTS[self.kind][done] if self.tool is Tool.CONSTRUCT else None

    def step(self, diagram: Diagram) -> str:
        """What to click next, or what has to be drawn before."""
        missing = self.missing(diagram)
        if missing:
            return missing
        given, steps = self.given(diagram), STEPS[self.kind]
        what = steps[len(given.parts)]
        if given.half:
            corner = self.kind is Made.ANGLE
            what = CORNER_POINTS[len(given.half) - 1] if corner else OTHER_POINT
        if len(steps) == 1:
            return f"Click {what}"
        return f"{len(given.parts) + 1} of {len(steps)}: click {what}"

    def missing(self, diagram: Diagram) -> str:
        """What the construction needs and ``diagram`` has not; "" if it has it all."""
        if self.kind is Made.TANGENT:
            circles = any(isinstance(shape, Circle) for _, shape in diagram.seen())
            return "" if circles else DRAW_CIRCLE
        there = sum(not p.is_text and not p.lost for p in diagram.points)  # two are a line
        if self.kind in (Made.ANGLE, Made.MEET):
            return "" if there >= 3 else DRAW_LINES
        return "" if there >= 2 else DRAW_LINE

    def aimed(self, diagram: Diagram, spot: Spot, at: Place, reach: float) -> Spot:
        """``spot``, or the line or the circle that a click ``at`` takes instead."""
        want = self.want(diagram)
        if want is Want.LINE and spot.name is None:
            return _on_line(diagram, at, reach) or Spot(*at)
        if want is Want.CIRCLE:
            return _on_circle(diagram, spot, at, reach) or Spot(*at)
        if want is Want.CORNER and spot.name is None:
            return Spot(*at)
        return spot

    def marked(self, spot: Spot | None) -> tuple[Ref, ...]:
        """The lines and circles chosen, and the one under the pointer."""
        spots = [*self.spots, *([spot] if spot is not None else [])]
        return tuple(dict.fromkeys(s.on for s in spots if s.on is not None))

    # Making it

    def place(self, diagram: Diagram, spot: Spot, pointer: Place | None = None) -> Placed:
        if self.tool is not Tool.CONSTRUCT:
            return super().place(diagram, spot, pointer)
        wrong = self._refused(diagram, spot)
        if wrong is not None:
            return Placed(diagram, message=wrong)
        try:
            made = self._made_with(diagram, [*self.spots, spot])
        except _RefusedError as refused:
            return Placed(diagram, message=str(refused))
        if made is None:
            self.spots.append(spot)
            return Placed(diagram)
        self.spots.clear()
        return made

    def preview(self, diagram: Diagram, spot: Spot | None) -> Diagram:
        if self.tool is not Tool.CONSTRUCT:
            return super().preview(diagram, spot)
        if spot is not None and self._refused(diagram, spot) is None:
            try:
                made = self._made_with(diagram, [*self.spots, spot])
            except _RefusedError:
                made = None
            if made is not None:
                return made.diagram
        if self.spots and WANTS[self.kind][0] is Want.POINT:
            return self._joined(diagram, self.spots[:1])[0]
        return diagram

    def _refused(self, diagram: Diagram, spot: Spot) -> str | None:
        """Why ``spot`` is not what comes next, "" for no need to say; None if it is."""
        missing = self.missing(diagram)
        if missing:
            return missing
        want, half = self.want(diagram), self.given(diagram).half
        if want is Want.LINE and spot.name is None and spot.on is None:
            return NO_LINE
        if want is Want.CIRCLE and spot.on is None:
            return NO_CIRCLE
        if want is Want.CORNER and spot.name is None:
            return NO_CORNER if half or geo.corner(diagram, spot.at) is None else None
        return "" if spot.name is not None and spot.name in half else None

    def _made_with(self, diagram: Diagram, spots: list[Spot]) -> Placed | None:
        """What ``spots`` make; None if more is wanted."""
        if self.kind is Made.ANGLE and spots[0].name is None:
            inside = geo.corner(diagram, spots[0].at)
            given = Given((inside,) if inside is not None else ())
        else:
            given = self.given(diagram, spots)
        if len(given.parts) < len(WANTS[self.kind]):
            return None
        draft = _Draft(diagram, self.looks)
        parts = list(given.parts)
        if WANTS[self.kind][0] is Want.POINT:
            draft.diagram, names = self._joined(diagram, spots[:1])
            parts[0] = names
        ref = draft.make(self.kind, parts)
        made = draft.diagram
        if len(made.points) > geo.MAX_POINTS:
            raise _RefusedError(f"A diagram has up to {geo.MAX_POINTS} points")
        if len(made.shapes) > geo.MAX_SHAPES:
            raise _RefusedError(f"A diagram has up to {geo.MAX_SHAPES} shapes")
        return Placed(made, ref)


class _Draft:
    """The diagram while a construction is added to it. What is there already is used again."""

    def __init__(self, diagram: Diagram, looks: Looks) -> None:
        self.diagram = diagram
        self.looks = looks

    def make(self, kind: Made, parts: list[tuple[str, ...] | int]) -> Ref:
        """The construction; returns its line, or its point if it has none."""
        names = [p for p in parts if isinstance(p, tuple)]
        pair = names[-1]
        start = names[0][0]
        match kind:
            case Made.MIDPOINT:
                return self._ref(self._point(Rule(kind, pair), "M"))
            case Made.MEET:
                if set(names[0]) == set(names[1]):
                    raise _RefusedError(SAME_LINE)
                return self._ref(self._point(Rule(kind, (*names[0], *names[1]))))
            case Made.FOOT:
                self._beside(start, pair)
                foot = self._point(Rule(kind, (start, *pair)))
                line = self._line(start, foot)
                self._right(start, foot, pair)
                return line
            case Made.PARALLEL:
                self._beside(start, pair)
                return self._through(kind, (start, *pair))
            case Made.BISECTOR:
                middle = self._point(Rule(Made.MIDPOINT, pair), "M")
                line = self._through(kind, pair)
                shape = self.diagram.shapes[line.index]
                self._right(shape.joined[0], middle, pair)
                return line
            case Made.ANGLE:
                return self._line(pair[1], self._point(Rule(kind, pair)))
            case Made.TANGENT:
                index = parts[1]
                assert isinstance(index, int)
                of = start, self.diagram.shapes[index].joined[0]
                if of[0] == of[1]:
                    raise _RefusedError("Tangents start outside the circle")
                ends = [self._point(Rule(kind, of, end, index)) for end in (-1, 1)]
                first, _ = [self._line(start, end) for end in ends]
                return first

    def _through(self, kind: Made, of: tuple[str, ...]) -> Ref:
        """A line between two made ends, which have no dot and no name beside them."""
        ends = [self._point(Rule(kind, of, end), shown=False) for end in (1, -1)]
        return self._line(*ends)

    def _ref(self, name: str) -> Ref:
        return Ref(self._index(name), point=True)

    def _index(self, name: str) -> int:
        index = self.diagram.index_of(name)
        assert index is not None
        return index

    def _point(self, rule: Rule, usual: str = "", *, shown: bool = True) -> str:
        """The point that ``rule`` makes. ``usual``: its name, if that is free."""
        if not rule.is_sound():
            raise _RefusedError(ON_LINE)
        for point in self.diagram.points:
            if rule.is_same(point.made):
                return point.name
        if not shown:
            name = geo.free_text_name(self.diagram, stem="E")
        elif usual and self.diagram.index_of(usual) is None:
            name = usual
        else:
            name = geo.free_name(self.diagram)
        new = Point(name, 0, 0, name if shown else "", shown, colour=self.looks.point, made=rule)
        made = replace(self.diagram, points=(*self.diagram.points, new))
        if made.points[-1].lost:
            raise _RefusedError(geo.reason(made, name))
        self.diagram = made
        return name

    def _beside(self, name: str, pair: tuple[str, ...]) -> None:
        """Refuse a line that goes through the point itself."""
        at, a, b = (self.diagram.at(n) for n in (name, *pair))
        size = math.dist(a, b)
        off = abs((b[0] - a[0]) * (at[1] - a[1]) - (b[1] - a[1]) * (at[0] - a[0]))
        if name in pair or off < 1e-3 * size:
            raise _RefusedError(ON_LINE)

    def _line(self, a: str, b: str) -> Ref:
        return self._shape(replace(self.looks.line, a=a, b=b), (a, b))

    def _right(self, start: str, corner: str, pair: tuple[str, ...]) -> None:
        """The sign of a right angle, to the end of the line that is further away."""
        at = self.diagram.at
        end = max(pair, key=lambda n: (round(math.dist(at(corner), at(n)), 6), n == pair[1]))
        made = geo.angle(start, corner, end, sign=Sign.RIGHT, colour=self.looks.angle.colour)
        self._shape(made, made.joined)

    def _shape(self, shape: Shape, joined: tuple[str, ...]) -> Ref:
        for index, other in enumerate(self.diagram.shapes):
            if isinstance(other, Line | Angle) and type(other) is type(shape):
                same = {other.joined, other.joined[::-1]}
                if joined in same:
                    return Ref(index)
        self.diagram = self.diagram.adding(shape)
        return Ref(len(self.diagram.shapes) - 1)


def _ends(diagram: Diagram, ref: Ref) -> tuple[str, str]:
    """The two points of a line or a side."""
    return geo.segments(diagram.shapes[ref.index])[ref.side or 0]


def _on_line(diagram: Diagram, at: Place, reach: float) -> Spot | None:
    """The line or side nearest to ``at``."""
    places = diagram.places()
    found: list[tuple[float, int, Spot]] = []
    for index, shape in diagram.seen():
        for side, (a, b) in enumerate(geo.segments(shape)):
            there = geo.nearest(at, places[a], places[b])
            ref = Ref(index, side=None if isinstance(shape, Line) else side)
            found.append((math.dist(at, there), -index, Spot(*there, on=ref)))
    best = min(found, key=lambda f: f[:2], default=None)
    return best[2] if best is not None and best[0] <= reach else None


def _on_circle(diagram: Diagram, spot: Spot, at: Place, reach: float) -> Spot | None:
    """The circle whose edge is at ``at``, or whose centre ``spot`` is on, or the smallest one
    that ``at`` is inside of."""
    places = diagram.places()
    found: list[tuple[int, float, Spot]] = []
    for index, shape in diagram.seen():
        if not isinstance(shape, Circle):
            continue
        centre, here = places[shape.centre], Spot(*at, on=Ref(index))
        far = math.dist(centre, at)
        if abs(far - shape.radius) <= reach:
            found.append((0, abs(far - shape.radius), here))
        elif spot.name == shape.centre:
            found.append((1, shape.radius, here))
        elif far < shape.radius:
            found.append((2, shape.radius, here))
    best = min(found, key=lambda f: f[:2], default=None)
    return best[2] if best is not None else None

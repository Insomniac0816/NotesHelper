"""A graph of the graph sketcher (task 8.10): its lines, its view and what it draws. No Qt.

A ``Graph`` is what is stored: the lines as typed, each with a note colour, a line style
and whether it is hidden, the part of the plane shown (``View``), the axis labels and the
grid. ``to_json`` / ``from_json`` write it to the ``graph`` column of an image node and to
the saved graphs.

A curve may have the area under it shaded (``Shade``): ``core.graph_shade`` works that out.
A line of points may have its line or curve of best fit (``FitLabel``, ``FitCurve``,
``fit_of``).

A line is one of:

- a curve: ``y = x^2``, ``x^2``, ``f(x) = x^2``, or ``x = y^2``
- an equation: ``x^2 + y^2 = 4``
- a region: ``y < 2x + 1``, ``0 < x <= 3`` (task 10.3): ``core.graph_region`` fills it
- bars: ``y = binomial(n, p)``, ``y = poisson(m)`` (task 10.4)
- a point or points: ``(1, 2)``, ``(1, 2), (3, 4)``
- a slider: ``a = 2``; or a value worked out from others: ``b = 2a``

and may end with a part to draw: ``y = x {0 < x < 3}``. ``y = normal(m, s)`` is the normal
curve. Bars, and ``y = tdist(v)`` and ``y = chi2(v)`` alone in their line, are drawn whole:
their part is the one whose probability ``core.graph_chance`` works out.

Angles are in radians, or in degrees if the graph says so (``Graph.degrees``, task 10.8):
``core.graph_angles`` changes a graph from one to the other.

In the complex plane (``Graph.complex``, task 10.9) ``i`` is the imaginary unit and ``z`` the
point of the plane. A line may also be a number (``w = 3 + 4i``), a locus (``|z - 2| = 3``) or
the roots of a number (``z^3 = 8``). ``core.graph_complex`` turns each of them into x and y, so
what draws them here stays in real numbers. ``Graph.as_drawn`` is the graph to draw.

``read_graph`` says what each line is and what is wrong with it; ``draw`` gives the paths and
points to paint, in graph coordinates, following a curve to its edge (ln x at 0) and never
joining it across a gap (tan x, 1/x).
"""

from __future__ import annotations

import json
import math
import re
from collections.abc import Callable, Container, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from enum import StrEnum
from functools import cached_property, lru_cache, partial
from itertools import pairwise
from typing import Final

from notes_helper.core import graph_stats
from notes_helper.core.graph_expr import (
    CONSTANTS,
    Bin,
    Call,
    Expr,
    ExprError,
    Function,
    Neg,
    Num,
    Var,
    compiled,
    constant,
    distributions,
    in_degrees,
    letters_apart,
    name_latex,
    names,
    normalise,
    normals,
    number_text,
    to_latex,
    to_text,
)
from notes_helper.core.graph_expr import parse as parse_text
from notes_helper.core.graph_fit import BestFit, FitCurve, best_fit
from notes_helper.core.graph_shapes import PARTS, Circle, Path, Point, Shape, outline

COLOURS: Final = ("blue", "green", "yellow", "red", "white")  # the note colours (Style)
MAX_LINES: Final = 60
MAX_POINTS: Final = 200  # in one line
LINE_LENGTH: Final = 12_000  # characters in a line: that many points, with long numbers
POINTS_SHOWN: Final = 5  # a line of more is named by its first ones and how many there are
MAX_LABEL: Final = 80
SLIDER_LOW: Final = -5.0
SLIDER_HIGH: Final = 5.0
_NEAR: Final = 1e-6  # the least and the greatest width of a view
_FAR: Final = 1e9


class LineStyle(StrEnum):
    SOLID = "solid"
    DASHED = "dashed"
    DOTTED = "dotted"


class ShadeValue(StrEnum):
    """The number shown with a shade: what is below the x-axis counts as negative in an
    integral, and as positive in an area."""

    NONE = "none"
    INTEGRAL = "integral"
    AREA = "area"


@dataclass(frozen=True)
class Shade:
    """The area between a curve and the x-axis, or line ``to`` of the graph, filled."""

    to: int | None = None
    value: ShadeValue = ShadeValue.NONE

    def __post_init__(self) -> None:
        if self.to is not None and self.value is ShadeValue.INTEGRAL:
            object.__setattr__(self, "value", ShadeValue.AREA)  # two curves have only an area


class FitLabel(StrEnum):
    """What stands beside a line or curve of best fit."""

    NONE = "none"
    EQUATION = "equation"
    R_SQUARED = "r2"  # the equation, and r² under it


@dataclass(frozen=True)
class GraphLine:
    text: str = ""
    colour: str = COLOURS[0]
    style: LineStyle = LineStyle.SOLID
    hidden: bool = False
    low: float = SLIDER_LOW  # a slider's ends
    high: float = SLIDER_HIGH
    shade: Shade | None = None
    fit: FitLabel | None = None  # the points' line of best fit, in ``style``
    fit_curve: FitCurve = FitCurve.LINE  # and what kind it is
    number: bool = True  # the probability of a distribution's part is shown
    polar: bool = False  # the modulus and the argument of a complex number are


# The part of the plane shown


@dataclass(frozen=True)
class View:
    x_min: float = -8.0
    x_max: float = 8.0
    y_min: float = -6.0
    y_max: float = 6.0

    @property
    def width(self) -> float:
        return self.x_max - self.x_min

    @property
    def height(self) -> float:
        return self.y_max - self.y_min

    @property
    def shape(self) -> float:
        """The height of a picture of this view, for a width of 1. A unit is as long up as
        it is across, so a circle is round, unless that makes the picture far too flat or
        too tall (x from 0 to 100, y from 0 to 1)."""
        return self.height / self.width if self.equal else 0.75

    @property
    def equal(self) -> bool:
        """Whether a unit is as long up as it is across."""
        return 0.3 <= self.height / self.width <= 1.7

    def usable(self) -> bool:
        numbers = (self.x_min, self.x_max, self.y_min, self.y_max)
        return (
            all(math.isfinite(n) and abs(n) <= _FAR for n in numbers)
            and self.width >= _NEAR
            and self.height >= _NEAR
        )

    def even(self) -> View:
        """This view where a unit has to be as long up as it is across, as in the complex
        plane: with more of the plane on two sides if it is far too flat or too tall."""
        if self.equal:
            return self
        if self.height < self.width:
            extra = (self.width * 0.75 - self.height) / 2
            return replace(self, y_min=self.y_min - extra, y_max=self.y_max + extra)
        extra = (self.height / 0.75 - self.width) / 2
        return replace(self, x_min=self.x_min - extra, x_max=self.x_max + extra)

    def moved(self, across: float, up: float) -> View:
        """Moved by a share of the view: 0.1 across is a tenth of its width."""
        dx, dy = across * self.width, up * self.height
        new = View(self.x_min + dx, self.x_max + dx, self.y_min + dy, self.y_max + dy)
        return new if new.usable() else self

    def zoomed(self, factor: float, at: tuple[float, float] = (0.5, 0.5)) -> View:
        """``factor`` 2 shows twice as much, around the place ``at`` (shares of the width
        from the left and of the height from the bottom), which stays where it is."""
        x = self.x_min + at[0] * self.width
        y = self.y_min + at[1] * self.height
        new = View(
            x - (x - self.x_min) * factor,
            x + (self.x_max - x) * factor,
            y - (y - self.y_min) * factor,
            y + (self.y_max - y) * factor,
        )
        return new if new.usable() else self

    def fitted(self, width: float, height: float) -> View:
        """All of this view in a space of ``width`` by ``height``: more of the plane shows
        on two sides, so nothing is stretched."""
        if width <= 0 or height <= 0:
            return self
        wanted, shape = height / width, self.shape
        if wanted > shape:
            extra = self.height * (wanted / shape - 1) / 2
            return replace(self, y_min=self.y_min - extra, y_max=self.y_max + extra)
        extra = self.width * (shape / wanted - 1) / 2
        return replace(self, x_min=self.x_min - extra, x_max=self.x_max + extra)

    def tidy(self, finer: int = 0) -> View:
        """Its numbers rounded to a thousandth of what shows, to store and to read, or with
        ``finer`` more digits."""

        def near(value: float, span: float) -> float:
            digits = 3 + finer - math.floor(math.log10(span))
            return round(value, digits) + 0.0  # no -0

        return View(
            near(self.x_min, self.width),
            near(self.x_max, self.width),
            near(self.y_min, self.height),
            near(self.y_max, self.height),
        )


@dataclass(frozen=True)
class Graph:
    lines: tuple[GraphLine, ...] = ()
    view: View = View()
    x_label: str = "x"
    y_label: str = "y"
    grid: bool = True
    unwanted: bool = False  # the regions' other side is filled, so the answer stays clear
    corners: bool = False  # where the edges of the regions' overlap meet is marked
    degrees: bool = False  # the angles of sin, arctan and so on; else they are in radians
    x_angle: bool = False  # the x-axis has multiples of pi or, in degrees, 90° and so on
    y_angle: bool = False
    complex: bool = False  # it is the complex plane: i is the imaginary unit

    def as_drawn(self) -> Graph:
        """The graph to draw: the complex plane has equal units, and no angles on its axes."""
        if not self.complex:
            return self
        return replace(self, view=self.view.even(), x_angle=False, y_angle=False)

    # Changing it

    def with_line(self, index: int, line: GraphLine) -> Graph:
        return replace(self, lines=(*self.lines[:index], line, *self.lines[index + 1 :]))

    def with_text(self, index: int, text: str) -> Graph:
        return self.with_line(index, replace(self.lines[index], text=text))

    def without_line(self, index: int) -> Graph:
        return self.arranged([i for i in range(len(self.lines)) if i != index])

    def arranged(self, order: Sequence[int]) -> Graph:
        """Only the lines at ``order``, in that order. A shade follows its other line, and
        goes when that line does."""
        places = {old: new for new, old in enumerate(order)}

        def moved(index: int) -> GraphLine:
            line = self.lines[index]
            if line.shade is None or line.shade.to is None:
                return line
            to = places.get(line.shade.to) if line.shade.to != index else None
            return replace(line, shade=None if to is None else replace(line.shade, to=to))

        return replace(self, lines=tuple(moved(i) for i in order))

    def with_new_line(self, index: int | None = None, text: str = "") -> Graph:
        """A new line at ``index`` (None: the end), in the note colour used the least."""
        at = len(self.lines) if index is None else index
        count = len(self.lines)
        longer = replace(self, lines=(*self.lines, GraphLine(text, self.next_colour())))
        return longer.arranged([*range(at), count, *range(at, count)])

    def next_colour(self) -> str:
        # In the complex plane it takes all of the lines to know that w = 2u is a number there.
        reads = read_graph(self).lines if self.complex else [read_line(x.text) for x in self.lines]
        pairs = zip(self.lines, reads, strict=True)
        used = [line.colour for line, said in pairs if said.kind not in _WITHOUT_COLOUR]
        return min(COLOURS, key=lambda c: (used.count(c), COLOURS.index(c)))

    def in_complex(self, on: bool) -> Graph:
        """This graph as the complex plane, or not. Its axes are Re and Im, or x and y again,
        but a name the student gave one stays."""
        if on == self.complex:
            return self
        plain, plane = ("x", "y"), ("Re", "Im")
        names = dict(zip(*((plain, plane) if on else (plane, plain)), strict=True))
        labels = (names.get(label, label) for label in (self.x_label, self.y_label))
        x_label, y_label = labels
        return replace(self, complex=on, x_label=x_label, y_label=y_label)

    def is_blank(self) -> bool:
        """Nothing typed and nothing set: as a new graph is, in either unit."""
        bare = replace(self, lines=(), view=View(), unwanted=False, corners=False)
        bare = replace(bare, degrees=False, x_angle=False, y_angle=False).in_complex(False)
        return bare == Graph() and not any(line.text.strip() for line in self.lines)

    # Storing it

    def to_json(self) -> str:
        view = self.view
        data: dict[str, object] = {
            "lines": [_line_data(line) for line in self.lines],
            "view": [view.x_min, view.x_max, view.y_min, view.y_max],
            "labels": [self.x_label, self.y_label],
            "grid": self.grid,
        }
        if self.unwanted:
            data["unwanted"] = True
        if self.corners:
            data["corners"] = True
        if self.degrees:
            data["degrees"] = True
        angles = [axis for axis, on in (("x", self.x_angle), ("y", self.y_angle)) if on]
        if angles:
            data["angles"] = angles  # the axes with an angle on them
        if self.complex:
            data["complex"] = True
        return json.dumps(data, ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> Graph:
        """The graph in ``text``. What cannot be used in it is left at its default: a graph
        from a damaged row still opens."""
        try:
            data = json.loads(text)
        except ValueError:
            return cls()
        if not isinstance(data, dict):
            return cls()
        lines = data.get("lines")
        numbers = data.get("view")
        labels = data.get("labels")
        angles = data.get("angles")
        angles = angles if isinstance(angles, list) else []
        view = View()
        if isinstance(numbers, list) and len(numbers) == 4 and all(map(_is_number, numbers)):
            read = View(*(float(n) for n in numbers))
            view = read if read.usable() else view
        if not (isinstance(labels, list) and len(labels) == 2):
            labels = ["x", "y"]
        read_lines = [_line_from(line) for line in (lines if isinstance(lines, list) else [])]
        graph = cls(
            tuple(line or GraphLine() for line in read_lines),
            view,
            str(labels[0])[:MAX_LABEL],
            str(labels[1])[:MAX_LABEL],
            data.get("grid") is not False,
            data.get("unwanted") is True,
            data.get("corners") is True,
            data.get("degrees") is True,
            "x" in angles,
            "y" in angles,
            data.get("complex") is True,
        )
        kept = [i for i, line in enumerate(read_lines) if line is not None]
        return graph.arranged(kept[:MAX_LINES])


def _is_number(value: object) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _line_data(line: GraphLine) -> dict[str, object]:
    data: dict[str, object] = {"text": line.text, "colour": line.colour, "style": line.style.value}
    if line.hidden:
        data["hidden"] = True
    if (line.low, line.high) != (SLIDER_LOW, SLIDER_HIGH):
        data["range"] = [line.low, line.high]
    if line.shade is not None:
        shade: dict[str, object] = {"value": line.shade.value.value}
        if line.shade.to is not None:
            shade["to"] = line.shade.to
        data["shade"] = shade
    if line.fit is not None:
        data["fit"] = line.fit.value
        if line.fit_curve is not FitCurve.LINE:
            data["curve"] = line.fit_curve.value
    if not line.number:
        data["number"] = False
    if line.polar:
        data["polar"] = True
    return data


def _shade_from(data: object) -> Shade | None:
    if not isinstance(data, dict):
        return None
    to, value = data.get("to"), data.get("value")
    if to is not None and (not isinstance(to, int) or isinstance(to, bool)):
        return None
    known = {one.value: one for one in ShadeValue}
    return Shade(to, known.get(str(value), ShadeValue.NONE))


def _line_from(data: object) -> GraphLine | None:
    if not isinstance(data, dict) or not isinstance(data.get("text"), str):
        return None
    colour = data.get("colour")
    style = data.get("style")
    fit, curve = data.get("fit"), data.get("curve")
    ends = data.get("range")
    low, high = SLIDER_LOW, SLIDER_HIGH
    if (
        isinstance(ends, list)
        and len(ends) == 2
        and all(_is_number(end) and math.isfinite(end) for end in ends)
        and ends[0] < ends[1]
    ):
        low, high = float(ends[0]), float(ends[1])
    return GraphLine(
        " ".join(data["text"].split("\n")),
        colour if colour in COLOURS else COLOURS[0],
        LineStyle(style) if style in set(LineStyle) else LineStyle.SOLID,
        data.get("hidden") is True,
        low,
        high,
        _shade_from(data.get("shade")),
        FitLabel(fit) if isinstance(fit, str) and fit in set(FitLabel) else None,
        FitCurve(curve) if isinstance(curve, str) and curve in set(FitCurve) else FitCurve.LINE,
        data.get("number") is not False,
        data.get("polar") is True,
    )


# Reading a line


class LineKind(StrEnum):
    EMPTY = "empty"
    CURVE = "curve"  # y = f(x)
    SIDEWAYS = "sideways"  # x = f(y)
    EQUATION = "equation"
    BARS = "bars"  # y = binomial(n, p)
    REGION = "region"  # y < f(x), or any other side of an edge
    POINTS = "points"
    SLIDER = "slider"  # a = 2
    VALUE = "value"  # b = 2a
    NUMBER = "number"  # w = 3 + 4i, in the complex plane
    ROOTS = "roots"  # z^3 = 8
    ERROR = "error"


_WITHOUT_COLOUR: Final = (LineKind.SLIDER, LineKind.VALUE, LineKind.EMPTY)


@dataclass(frozen=True)
class Limit:
    """One ``{0 < x < 3}``, or the region ``0 < x < 3``: the values and the signs between
    them."""

    parts: tuple[Expr, ...]
    signs: tuple[str, ...]  # < <= > >=

    def pairs(self) -> tuple[tuple[Expr, str, Expr], ...]:
        """Each sign with what is on its left and on its right."""
        return tuple(zip(self.parts, self.signs, self.parts[1:], strict=False))

    def inside(self) -> str:
        spelt = {"<": "<", ">": ">", "<=": r"\le", ">=": r"\ge"}
        text = to_latex(self.parts[0])
        for sign, part in zip(self.signs, self.parts[1:], strict=True):
            text += f" {spelt[sign]} {to_latex(part)}"
        return text

    def latex(self) -> str:
        return rf"\left\{{{self.inside()}\right\}}"


@dataclass(frozen=True)
class Relation:
    """``left sign right`` of the complex plane, in x and y with plain numbers. ``shape``:
    what its edge is, if it has a name."""

    left: Expr
    sign: str  # = < <= > >=
    right: Expr
    shape: Shape | None = None
    cut: bool = False  # it is from the curly brackets
    marks: tuple[complex, ...] = ()  # the centre, or the points it is measured from
    open: tuple[complex, ...] = ()  # the ends that are not on it

    def limit(self) -> Limit:
        return Limit((self.left, self.right), (self.sign,))


@dataclass(frozen=True)
class Argand:
    """What a line has more of in the complex plane. ``said``: the line as typed."""

    said: Read
    value: complex | None = None  # of a number
    circle: Circle | None = None  # the roots are on
    relations: tuple[Relation, ...] = ()  # a locus, or the sides of a region


@dataclass(frozen=True)
class Read:
    """What a line says. For an error only ``error`` is set."""

    kind: LineKind
    tree: Expr | None = None  # f of a curve; left - right of an equation; a value
    sides: tuple[Expr, Expr] | None = None  # an equation's
    name: str = ""  # of a slider, a value, or a function: the f of f(x) = ...
    points: tuple[tuple[Expr, Expr], ...] = ()
    limits: tuple[Limit, ...] = ()
    error: str = ""
    region: Limit | None = None  # what a region's line says
    argand: Argand | None = None  # in the complex plane, for a line that is not plain x and y

    @property
    def typed(self) -> Read:
        """The line as typed: in the complex plane it may be read as something in x and y."""
        return self.argand.said if self.argand is not None else self

    def uses(self) -> frozenset[str]:
        """The names the line needs a value for, other than x and y."""
        return self._uses

    @cached_property
    def _uses(self) -> frozenset[str]:  # asked for often, and there may be 200 points
        found: frozenset[str] = frozenset()
        for tree in self.trees():
            found |= names(tree)
        return found - {"x", "y"}

    @property
    def distribution(self) -> Call | None:
        """The distribution the line is, alone: drawn whole, with the probability of its
        part. The normal curve is a curve like any other, as it was before the others."""
        tree = self.tree if self.kind in (LineKind.CURVE, LineKind.BARS) else None
        return tree if isinstance(tree, Call) and tree.name in graph_stats.DISTRIBUTIONS else None

    def whole(self) -> Read:
        """What is drawn of it: a distribution without its part."""
        return replace(self, limits=()) if self.limits and self.distribution is not None else self

    def trees(self) -> tuple[Expr, ...]:
        """Every expression in the line."""
        trees: list[Expr] = [self.tree] if self.tree is not None else []
        trees += [value for point in self.points for value in point]
        trees += [part for limit in self.limits for part in limit.parts]
        trees += self.region.parts if self.region is not None else ()
        return tuple(trees)

    def changed(self, change: Callable[[Expr], Expr]) -> Read:
        """The line with ``change`` done to every expression in it."""

        def limit(one: Limit) -> Limit:
            return replace(one, parts=tuple(map(change, one.parts)))

        return replace(
            self,
            tree=change(self.tree) if self.tree is not None else None,
            sides=(change(self.sides[0]), change(self.sides[1])) if self.sides else None,
            points=tuple((change(x), change(y)) for x, y in self.points),
            limits=tuple(map(limit, self.limits)),
            region=limit(self.region) if self.region is not None else None,
        )

    def drawn(self) -> bool:
        """Whether the line has something on the plane, and so a colour."""
        return self.kind in _DRAWN

    def latex(self) -> str:
        """The line typeset, for the list."""
        if self.argand is not None:
            return self.argand.said.latex()
        text = ""
        match self.kind:
            case LineKind.CURVE | LineKind.BARS | LineKind.SIDEWAYS if self.tree is not None:
                left = "x" if self.kind is LineKind.SIDEWAYS else "y"
                left = rf"{self.name}\left(x\right)" if self.name else left
                text = f"{left} = {to_latex(self.tree)}"
            case LineKind.EQUATION if self.sides is not None:
                text = f"{to_latex(self.sides[0])} = {to_latex(self.sides[1])}"
            case LineKind.REGION if self.region is not None:
                text = self.region.inside()
            case LineKind.SLIDER | LineKind.VALUE if self.tree is not None:
                text = f"{name_latex(self.name)} = {to_latex(self.tree)}"
            case LineKind.NUMBER if self.tree is not None:
                text = f"{name_latex(self.name)} = " if self.name else ""
                text += to_latex(self.tree)
            case LineKind.POINTS:
                many = len(self.points) > POINTS_SHOWN
                shown = [
                    rf"\left({to_latex(x)}, {to_latex(y)}\right)"
                    for x, y in (self.points[:2] if many else self.points)
                ]
                text = r",\;".join([*shown, r"\ldots"] if many else shown)
        return text + "".join(rf"\;{limit.latex()}" for limit in self.limits)


_DRAWN: Final = (
    LineKind.CURVE,
    LineKind.SIDEWAYS,
    LineKind.EQUATION,
    LineKind.BARS,
    LineKind.REGION,
    LineKind.POINTS,
    LineKind.NUMBER,
    LineKind.ROOTS,
)
_LIMIT: Final = re.compile(r"\{([^{}]*)\}")
_SIGN: Final = re.compile(r"<=|>=|<|>")
_FUNCTION_OF_X: Final = re.compile(r"\s*([A-Za-z])\s*\(\s*x\s*\)\s*$")


def _error(message: str) -> Read:
    return Read(LineKind.ERROR, error=message)


@lru_cache(maxsize=512)
def read_line(text: str, degrees: bool = False, plane: bool = False) -> Read:
    """What the line says by itself, in a graph in ``degrees`` or in radians. Names without a
    value are ``read_graph``'s to find. ``plane``: in the complex plane, where a line stays as
    typed here, with ``i`` and ``z`` in it."""
    try:
        said = _with_bars(_read_line(normalise(text), plane))
    except ExprError as error:
        return _error(str(error))
    return said.changed(in_degrees) if degrees else said


@lru_cache(maxsize=512)
def _as_letters(
    text: str, degrees: bool, plane: bool = False
) -> tuple[Read, frozenset[str]] | None:
    """What a line with the name of a distribution said when that was letters multiplied,
    and which letters; None for any other line."""
    apart, letters = letters_apart(normalise(text))
    if not letters:
        return None
    try:
        said = _read_line(apart, plane)
        return said.changed(in_degrees) if degrees else said, letters
    except ExprError as error:
        return _error(str(error)), letters


def _with_bars(read: Read) -> Read:
    """A line with bars is nothing but them: between whole numbers they have no height."""
    trees = [read.tree, *(part for limit in read.limits for part in limit.parts)]
    trees += read.region.parts if read.region is not None else ()
    found = [name for tree in trees if tree is not None for name, _ in distributions(tree)]
    bars = next((name for name in found if name in graph_stats.BARS), None)
    if bars is None:
        return read
    alone = read.kind is LineKind.CURVE and len(found) == 1
    if not (alone and isinstance(read.tree, Call) and read.tree.name == bars):
        raise ExprError(f"{bars} has bars, so it stands alone in its line, as y = {bars}(\u2026)")
    return replace(read, kind=LineKind.BARS)


def _read_line(text: str, plane: bool = False) -> Read:
    parse = partial(parse_text, plane=plane)
    text = text.strip()
    if not text:
        return Read(LineKind.EMPTY)
    limits: list[Limit] = []
    if (start := text.find("{")) >= 0 and not text[:start].rstrip().endswith("_"):
        rest = text[start:]
        limits = [_read_limit(match[1], plane) for match in _LIMIT.finditer(rest)]
        beside = _LIMIT.sub("", rest).strip()
        if beside.startswith("{"):
            raise ExprError("Add a closing } at the end")
        if beside or not limits:
            raise ExprError("Curly brackets go at the end, such as {0 < x < 3}")
        text = text[:start].strip()
        if not text:
            raise ExprError("Something is missing before the curly brackets")
    if "<" in text or ">" in text:
        return _read_region(text, tuple(limits), plane)
    if text.count("=") > 1:
        raise ExprError("Use only one = in a line")
    ends = tuple(limits)
    if "=" not in text:
        points = _read_points(text, plane)
        if points is not None:
            if ends:
                raise ExprError("A point cannot have curly brackets after it")
            return Read(LineKind.POINTS, points=points)
        tree = parse(text)
        if plane and not names(tree) & {"x", "y"}:
            if ends:
                raise ExprError("A number cannot have curly brackets after it")
            return Read(LineKind.NUMBER, tree)
        if "y" in names(tree):
            raise ExprError("Add = and a value, such as x + y = 4")
        return Read(LineKind.CURVE, tree, limits=ends)
    before, after = (side.strip() for side in text.split("="))
    if not before or not after:
        raise ExprError(f"Something is missing {'after' if before else 'before'} =")
    match = _FUNCTION_OF_X.match(before)
    if match and match[1] not in ("x", "y", "e"):
        tree = parse(after)
        if "y" in names(tree):
            raise ExprError(f"{match[1]}(x) can only use x, not y")
        return Read(LineKind.CURVE, tree, name=match[1], limits=ends)
    left, right = parse(before), parse(after)
    for one, other in ((left, right), (right, left)):
        if one == Var("y") and "y" not in names(other):
            return Read(LineKind.CURVE, other, limits=ends)
    if left == Var("x") and "x" not in names(right):
        return Read(LineKind.SIDEWAYS, right, limits=ends)
    if isinstance(left, Var) and left.name not in ("x", "y"):
        return _read_value(left.name, right, ends, plane)
    if not plane and not (names(left) | names(right)) & {"x", "y"}:
        raise ExprError("There is no x or y in this line, so there is nothing to draw")
    return Read(LineKind.EQUATION, Bin("-", left, right), (left, right), limits=ends)


def _read_region(text: str, limits: tuple[Limit, ...], plane: bool) -> Read:
    text = text.replace("=<", "<=").replace("=>", ">=")
    signs = tuple(_SIGN.findall(text))
    sides = [side.strip() for side in _SIGN.split(text)]
    if any("=" in side for side in sides):
        raise ExprError("Use = or a sign such as < in a line, not both")
    if len(signs) > 2:
        raise ExprError("Use at most two signs in a line, such as 0 < x < 3")
    for at, side in enumerate(sides):
        if not side:
            missing = f"after {signs[at - 1]}" if at else f"before {signs[0]}"
            raise ExprError(f"Something is missing {missing}")
    parts = tuple(parse_text(side, plane=plane) for side in sides)
    if not plane and not any(names(part) & {"x", "y"} for part in parts):
        raise ExprError("There is no x or y in this line, so there is nothing to draw")
    return Read(LineKind.REGION, limits=limits, region=Limit(parts, signs))


def _read_value(name: str, tree: Expr, limits: tuple[Limit, ...], plane: bool) -> Read:
    if plane and name == "i":
        raise ExprError("i is the imaginary unit here. Use another letter")
    if name in CONSTANTS:
        raise ExprError(f"{name} is a number already. Use another letter")
    if names(tree) & {"x", "y"}:
        raise ExprError(f"To draw this, write y = … or {name}(x) = …")
    if limits:
        raise ExprError(f"The value of {name} cannot have curly brackets after it")
    plain = tree.arg if isinstance(tree, Neg) else tree
    kind = LineKind.SLIDER if isinstance(plain, Num) else LineKind.VALUE
    if plane and name == "z":  # the point of the plane, also where it is a real number
        kind = LineKind.NUMBER
    return Read(kind, tree, name=name)


def _read_limit(text: str, plane: bool) -> Limit:
    signs = tuple(_SIGN.findall(text))
    if not signs or "=" in _SIGN.sub("", text):
        raise ExprError("Write the part to draw as {0 < x < 3}")
    if len(signs) > 2:
        raise ExprError("Use at most two signs in curly brackets, such as {0 < x < 3}")
    parts = tuple(parse_text(part, plane=plane) for part in _SIGN.split(text))
    return Limit(parts, signs)


def _read_points(text: str, plane: bool) -> tuple[tuple[Expr, Expr], ...] | None:
    """``(1, 2), (3, 4)`` as points; None if the line is not points (``(x + 1)(x - 1)``)."""
    if not text.startswith("("):
        return None
    points: list[tuple[Expr, Expr]] = []
    rest = text
    while rest:
        parts, rest = _bracketed(rest)
        if len(parts) < 2 and not points:
            return None
        if len(parts) != 2 or not all(part.strip() for part in parts):
            raise ExprError("A point needs two numbers, such as (1, 2)")
        x, y = (parse_text(part, plane=plane) for part in parts)
        if (names(x) | names(y)) & {"x", "y"}:
            raise ExprError("A point needs numbers, not x or y")
        points.append((x, y))
        if len(points) > MAX_POINTS:
            raise ExprError(f"A line has at most {MAX_POINTS} points. Put the rest in another")
        rest = rest.lstrip()
        if rest.startswith(","):
            rest = rest[1:].lstrip()
            if not rest:
                raise ExprError("Another point is missing after the last comma")
        if rest and not rest.startswith("("):
            raise ExprError("After a point only another point can follow")
    return tuple(points)


def _bracketed(text: str) -> tuple[list[str], str]:
    """The parts between the commas of the first bracket of ``text``, and what follows."""
    depth, start = 0, 1
    parts: list[str] = []
    for at, char in enumerate(text):
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return [*parts, text[start:at]], text[at + 1 :]
        elif char == "," and depth == 1:
            parts.append(text[start:at])
            start = at + 1
    if parts:
        raise ExprError(f"Add a closing bracket after {text[start:].strip() or ','}")
    return [text], ""


# Reading them together


@dataclass(frozen=True)
class GraphRead:
    lines: tuple[Read, ...] = ()
    values: Mapping[str, float] = field(default_factory=dict)  # of the sliders and values

    def errors(self) -> dict[int, str]:
        return {i: r.error for i, r in enumerate(self.lines) if r.kind is LineKind.ERROR}


def read_lines(graph: Graph) -> list[Read]:
    """Each line by itself. In a graph with a value for every letter of ``poisson``, from
    before there were distributions, ``poisson(3)`` is still those letters multiplied."""
    unit, plane = graph.degrees, graph.complex
    reads = [read_line(line.text, unit, plane) for line in graph.lines]
    both = ((i, _as_letters(line.text, unit, plane)) for i, line in enumerate(graph.lines))
    letters = {i: old for i, old in both if old}
    if letters:
        every = [*reads, *(said for said, _ in letters.values())]
        valued = {r.name for r in every if r.kind in (LineKind.SLIDER, LineKind.VALUE)}
        for index, (said, used) in letters.items():
            if used <= valued and said.kind is not LineKind.ERROR:
                reads[index] = said
    return reads


def no_value(read: Read, name: str, given: Container[str], waiting: Container[str]) -> Read:
    """The error of a line that needs ``name``, which has no value. ``given``: the names with
    a line of their own, and ``waiting`` those of them that cannot be worked out."""
    if name in waiting:
        around = read.name == name or read.name in waiting
        return _error(
            f"{name} needs its own value to work out"
            if around
            else f"{name} has no value: see its line"
        )
    if name in given:
        return _error(f"{name} has no value: see its line")
    return _error(f"Give “{name}” a value first: add the line {name} = 1")


def read_graph(graph: Graph) -> GraphRead:
    """What every line says, with an error for a name that has no value."""
    reads = read_lines(graph)
    if graph.complex:
        from notes_helper.core.graph_complex import read_plane  # which needs this module

        return read_plane(reads)
    given: dict[str, int] = {}
    for index, read in enumerate(reads):
        if read.kind in (LineKind.SLIDER, LineKind.VALUE):
            if read.name in given:
                reads[index] = _error(f"{read.name} already has a value in another line")
            else:
                given[read.name] = index
    values: dict[str, float] = {}
    waiting = dict(given)
    while waiting:
        ready = [n for n, i in waiting.items() if reads[i].uses() <= values.keys()]
        if not ready:
            break
        for name in ready:
            index = waiting.pop(name)
            tree = reads[index].tree
            value = constant(tree, values) if tree is not None else math.nan
            if math.isfinite(value):
                values[name] = value
            else:
                reads[index] = _error(f"{name} has no value here")
    for index, read in enumerate(reads):
        missing = sorted(read.uses() - values.keys())
        if not missing or read.kind is LineKind.ERROR:
            continue
        reads[index] = no_value(read, missing[0], given, waiting)
    return GraphRead(tuple(reads), values)


# Points and their line of best fit


@lru_cache(maxsize=128)
def _places(read: Read, values: tuple[tuple[str, float], ...]) -> tuple[Point, ...]:
    given = dict(values)
    pairs = ((constant(x, given), constant(y, given)) for x, y in read.points)
    return tuple(p for p in pairs if math.isfinite(p[0]) and math.isfinite(p[1]))


def places_of(read: Read, values: Mapping[str, float]) -> tuple[Point, ...]:
    """Where the points of a line are: those that have a place."""
    return _places(read, known(read, values))


def fit_of(line: GraphLine, read: Read, values: Mapping[str, float]) -> BestFit | None:
    """The line of best fit ``line`` shows now, or why it has none; None if none is wanted.
    It goes with its points: hidden with them, and waiting while they are something else."""
    if line.fit is None or line.hidden or read.kind is not LineKind.POINTS:
        return None
    return best_fit(places_of(read, values), line.fit_curve)


def _fit_paths(fit: BestFit, view: View, width: float, height: float) -> tuple[Path, ...]:
    """The line or the curve across the whole view, and a little past its sides."""
    if fit.curve is not FitCurve.LINE:
        sampler = _Sampler(fit.at, view.x_min, view.x_max, width, view.y_min, view.y_max, height)
        return tuple(sampler.paths_of())
    ends = view.x_min - view.width * 0.01, view.x_max + view.width * 0.01
    whole = tuple((x, fit.at(x)) for x in ends)
    parts = _clipped(whole, view.y_min - view.height, view.y_max + view.height)
    return tuple(parts)


# The normal curve and the other distributions


def value_fault(read: Read, values: Mapping[str, float]) -> str:
    """Why a distribution is not drawn: a standard deviation of 0 or less, or a value that
    another one cannot have. "" if it is drawn."""
    if read.tree is None:
        return ""
    for _, deviation in normals(read.tree):
        if not names(deviation) & {"x", "y"} and not constant(deviation, values) > 0:
            named = _named("standard deviation", deviation)
            return f"Not drawn: {named} must be above 0"
    for name, trees in distributions(read.tree):
        wrong = graph_stats.fault(name, [constant(tree, values) for tree in trees])
        if wrong is None:
            continue
        index, why = wrong
        tree = trees[index]
        if name == graph_stats.BINOMIAL:
            named = to_text(tree) if names(tree) else "np"[index]
        else:
            named = _named("mean" if name == graph_stats.POISSON else "degrees of freedom", tree)
        return f"Not drawn: {named} {why}"
    return ""


def _named(what: str, tree: Expr) -> str:
    return f"{what} {to_text(tree)}" if names(tree) else f"the {what}"


def peaks(read: Read, values: Mapping[str, float]) -> tuple[tuple[float, float], ...]:
    """The middle and the spread of the distributions in a curve: a narrow one could be
    missed between two places the curve is looked at."""
    if read.kind is not LineKind.CURVE or read.tree is None:
        return ()
    pairs = [(constant(m, values), constant(s, values)) for m, s in normals(read.tree)]
    found = [(m, s) for m, s in pairs if math.isfinite(m) and math.isfinite(s) and s > 0]
    for name, trees in distributions(read.tree):
        given = [constant(tree, values) for tree in trees]
        if graph_stats.fault(name, given) is None:
            found.append(graph_stats.spread(name, given))
    return tuple(found)


def around_peaks(found: Sequence[tuple[float, float]], low: float, high: float) -> list[float]:
    """The places between ``low`` and ``high`` that show where the ``peaks`` are."""
    steps = (0.0, 0.5, 1.0, 2.0, 3.0, 5.0, 8.0)
    places = {m + way * step * s for m, s in found for step in steps for way in (-1, 1)}
    return sorted(x for x in places if low < x < high)


# Sliders


def slider_text(name: str, value: float) -> str:
    return f"{name} = {number_text(value)}"


def slider_step(low: float, high: float) -> float:
    """A round step that gives a slider about 100 places: 0.1 from -5 to 5."""
    return nice((high - low) / 150)


def slider_value(value: float, low: float, high: float) -> float:
    """``value`` on a step of the slider, inside its ends."""
    step = slider_step(low, high)
    return min(max(round(round(value / step) * step, 10), low), high) + 0.0


def nice(value: float) -> float:
    """The first of 1, 2, 5, 10, 20, 50... that is at least ``value``."""
    if value <= 0 or not math.isfinite(value):
        return 1.0
    power = 10.0 ** math.floor(math.log10(value))
    for step in (1, 2, 5):
        if step * power >= value * (1 - 1e-9):
            return step * power
    return 10 * power


# Drawing


@dataclass(frozen=True)
class Drawn:
    """One line on the plane."""

    index: int
    colour: str
    style: LineStyle
    paths: tuple[Path, ...] = ()
    points: tuple[Point, ...] = ()


@dataclass(frozen=True)
class Ticks:
    """Where the grid lines and the numbers of one axis are."""

    grid: tuple[float, ...]
    numbers: tuple[float, ...]


GRID_SPACE: Final = 30.0  # pixels between grid lines, at least
NUMBER_SPACE: Final = 60.0


def ticks(low: float, high: float, pixels: float) -> Ticks:
    """Round places for the grid and the numbers of an axis ``pixels`` long."""
    unit = pixels / (high - low)
    step = nice(GRID_SPACE / unit)
    apart = step if step * unit >= NUMBER_SPACE else 2 * step

    def places(size: float) -> Iterator[float]:
        first, last = math.ceil(low / size - 1e-9), math.floor(high / size + 1e-9)
        for k in range(first, min(last, first + 400) + 1):
            if k:
                yield round(k * size, 12)

    return Ticks(tuple(places(step)), tuple(places(apart)))


SAMPLE: Final = 2.0  # pixels between the first samples of a curve
CELL: Final = 6.0  # pixels, the squares an equation is looked for in
STRAIGHT: Final = 0.25  # pixels a curve may be off the straight line between two samples
HALVINGS: Final = 12
BUDGET: Final = 12_000  # samples for one curve at the most


class _Sampler:
    """Follows ``value`` from ``start`` to ``end``, in pixels ``(along, up)``."""

    def __init__(
        self,
        value: Callable[[float], float],
        start: float,
        end: float,
        along: float,
        low: float,
        high: float,
        up: float,
        extra: Sequence[float] = (),
    ) -> None:
        self.value = value
        self.extra = extra  # places it must not miss
        self.start, self.end, self.along = start, end, along
        self.scale = up / (high - low)
        # Beyond a height above or below what shows, a curve is cut off.
        self.low, self.high = low - (high - low), high + (high - low)
        self.left = BUDGET
        self.paths: list[Path] = []
        self.path: list[Point] = []

    def paths_of(self) -> list[Path]:
        count = max(int(self.along / SAMPLE), 8)
        # One step more on each side, for the round ends to be outside the picture.
        step = (self.end - self.start) / count
        before: Point | None = None
        places = [self.start + k * step for k in range(-1, count + 2)]
        if self.extra:
            places = sorted({*places, *self.extra})
        for k, t in enumerate(places):
            v = self.value(t)
            if v != v:  # no value here
                if before is not None:
                    self._edge(before, t)
                self._cut()
                before = None
                continue
            if before is None and k:
                self._start_at_edge(places[k - 1], (t, v))
            elif before is not None:
                self._join(before, (t, v), 0)
            else:
                self.path.append((t, v))
            before = (t, v)
        self._cut()
        return self.paths

    def _cut(self) -> None:
        if len(self.path) > 1:
            self.paths.extend(_clipped(self.path, self.low, self.high))
        self.path = []

    def _find_edge(self, has: float, none: float) -> Point | None:
        """The last place with a value between ``has`` (one) and ``none`` (none)."""
        found: Point | None = None
        for _ in range(60):
            middle = (has + none) / 2
            if middle in (has, none):
                break
            v = self.value(middle)
            if v == v:
                has, found = middle, (middle, v)
            else:
                none = middle
        return found

    def _edge(self, before: Point, none: float) -> None:
        edge = self._find_edge(before[0], none)
        if edge is not None:
            self._join(before, edge, -8)

    def _start_at_edge(self, none: float, first: Point) -> None:
        edge = self._find_edge(first[0], none)
        if edge is None:
            self.path.append(first)
            return
        self.path.append(edge)
        self._join(edge, first, -8)

    def _join(self, a: Point, b: Point, depth: int) -> None:
        """Add the curve from ``a`` (there already) to ``b``: halved until it is straight,
        or cut where it jumps."""
        above = a[1] > self.high and b[1] > self.high
        below = a[1] < self.low and b[1] < self.low
        if above or below:
            self.path.append(b)
            return
        middle = (a[0] + b[0]) / 2
        if self.left <= 0 or middle in (a[0], b[0]):
            self.path.append(b)
            return
        self.left -= 1
        v = self.value(middle)
        if v != v:
            self._cut()
            self.path.append(b)
            return
        off = abs(v - (a[1] + b[1]) / 2) * self.scale
        rise = abs(b[1] - a[1]) * self.scale
        # A steep part is halved a few times even if it looks straight: it may be a jump.
        straight = rise < 4 * SAMPLE or (depth >= 1 and rise < 200)
        if off <= STRAIGHT and straight:
            self.path += [(middle, v), b]
            return
        if depth >= HALVINGS:
            if rise > SAMPLE:  # a jump, or a line it runs up to: not joined
                self._cut()
            self.path.append(b)
            return
        self._join(a, (middle, v), depth + 1)
        self._join((middle, v), b, depth + 1)


def _clipped(path: Sequence[Point], low: float, high: float) -> Iterator[Path]:
    """The parts of ``path`` between ``low`` and ``high``: a painter cannot take the huge
    numbers a curve reaches beside a pole."""
    part: list[Point] = []
    for a, b in pairwise(path):
        inside = _clip(a, b, low, high)
        if inside is None:
            if len(part) > 1:
                yield tuple(part)
            part = []
            continue
        start, end = inside
        if not part:
            part.append(start)
        part.append(end)
        if end != b:
            yield tuple(part)
            part = []
    if len(part) > 1:
        yield tuple(part)


def _clip(a: Point, b: Point, low: float, high: float) -> tuple[Point, Point] | None:
    if (a[1] < low and b[1] < low) or (a[1] > high and b[1] > high):
        return None

    def at(level: float) -> Point:
        if not (math.isfinite(a[1]) and math.isfinite(b[1])):
            return (a[0] if math.isfinite(a[1]) else b[0], level)
        share = (level - a[1]) / (b[1] - a[1])
        return (a[0] + share * (b[0] - a[0]), level)

    def held(p: Point) -> Point:
        if p[1] < low:
            return at(low)
        return at(high) if p[1] > high else p

    return held(a), held(b)


def _allowed(limits: Sequence[Limit], values: Mapping[str, float]) -> Function | None:
    """1 where every limit holds, NaN elsewhere; None without limits."""
    if not limits:
        return None
    checks: list[tuple[Function, str, Function]] = []
    for limit in limits:
        parts = [compiled(part, values) for part in limit.parts]
        checks += zip(parts, limit.signs, parts[1:], strict=False)

    def allowed(x: float, y: float) -> float:
        for left, sign, right in checks:
            a, b = left(x, y), right(x, y)
            # At the end itself it is drawn too: < and <= look the same.
            if not (a <= b if sign[0] == "<" else a >= b):
                return math.nan
        return 1.0

    return allowed


def curve_value(read: Read, values: Mapping[str, float]) -> Callable[[float], float]:
    """A curve's height at each x (or, for ``x = y^2``, its x at each y): NaN where it has
    none or its limits leave it out."""
    assert read.tree is not None
    function = compiled(read.tree, values)
    allowed = _allowed(read.limits, values)
    across = read.kind is LineKind.CURVE

    def value(t: float) -> float:
        v = function(t, 0.0) if across else function(0.0, t)
        if allowed is None or v != v:
            return v
        return v if (allowed(t, v) if across else allowed(v, t)) == 1.0 else math.nan

    return value


def _curve(
    read: Read, values: Mapping[str, float], view: View, width: float, height: float
) -> tuple[Path, ...]:
    value = curve_value(read, values)
    if read.kind is LineKind.CURVE:
        extra = around_peaks(peaks(read, values), view.x_min, view.x_max)
        sampler = _Sampler(
            value, view.x_min, view.x_max, width, view.y_min, view.y_max, height, extra
        )
        return tuple(sampler.paths_of())
    sampler = _Sampler(value, view.y_min, view.y_max, height, view.x_min, view.x_max, width)
    return tuple(tuple((v, t) for t, v in path) for path in sampler.paths_of())


def squares(view: View, width: float, height: float) -> tuple[list[float], list[float]]:
    """The sides of the squares an equation or a region is looked for in: a little more than
    the view, and a little off the round places, where x y = 0 is exactly 0."""
    across, up = max(int(width / CELL), 4), max(int(height / CELL), 4)
    dx, dy = view.width / across, view.height / up
    x0, y0 = view.x_min - dx * 0.5137, view.y_min - dy * 0.5171
    return [x0 + i * dx for i in range(across + 2)], [y0 + j * dy for j in range(up + 2)]


@lru_cache(maxsize=24)
def heights(
    tree: Expr, values: tuple[tuple[str, float], ...], view: View, width: float, height: float
) -> list[list[float]]:
    """``tree`` at each corner of the ``squares``, by rows: an edge and the region beside it
    both need them."""
    f = compiled(tree, dict(values))
    xs, ys = squares(view, width, height)
    return [[f(x, y) for x in xs] for y in ys]


@lru_cache(maxsize=24)
def below(
    tree: Expr, values: tuple[tuple[str, float], ...], view: View, width: float, height: float
) -> tuple[int, ...]:
    """Where ``heights`` are below 0: one number for each row, with a bit for each corner,
    the first corner in the last bit. Whole rows are compared at once so."""
    rows = heights(tree, values, view, width, height)
    return tuple(int("".join(["1" if v < 0 else "0" for v in reversed(row)]), 2) for row in rows)


def crossed(low: int, high: int, count: int) -> Iterator[int]:
    """The squares between two rows of ``below`` with corners of both kinds, of ``count``."""
    squares = ((low ^ (low >> 1)) | (high ^ (high >> 1)) | (low ^ high)) & ((1 << count) - 1)
    while squares:
        first = squares & -squares
        yield first.bit_length() - 1
        squares ^= first


def _equation(
    read: Read, values: Mapping[str, float], view: View, width: float, height: float
) -> tuple[Path, ...]:
    """The places where left - right is 0, by marching squares."""
    assert read.tree is not None
    f = compiled(read.tree, values)
    allowed = _allowed(read.limits, values)
    xs, ys = squares(view, width, height)
    dx, dy = xs[1] - xs[0], ys[1] - ys[0]
    needed = _needed(read.tree, values)
    grid = heights(read.tree, needed, view, width, height)
    signs = below(read.tree, needed, view, width, height)

    def crossing(ax: float, ay: float, fa: float, bx: float, by: float, fb: float) -> Point | None:
        worst = max(abs(fa), abs(fb))
        fm = math.nan
        for turn in range(8):
            share = fa / (fa - fb) if turn % 2 == 0 and math.isfinite(fa - fb) else 0.5
            share = min(max(share, 0.02), 0.98)
            mx, my = ax + share * (bx - ax), ay + share * (by - ay)
            fm = f(mx, my)
            if fm != fm:
                return None
            if (fm < 0) == (fa < 0):
                ax, ay, fa = mx, my, fm
            else:
                bx, by, fb = mx, my, fm
        if abs(fa - fb) > worst:  # the sign changes across a pole, not at 0
            return None
        return (ax + bx) / 2, (ay + by) / 2

    # Each crossing lies on a side of a square, known by its start and direction.
    type Side = tuple[int, int, int]
    places: dict[Side, Point | None] = {}

    def place(side: Side) -> Point | None:
        if side not in places:
            i, j, up_side = side
            ii, jj = (i, j + 1) if up_side else (i + 1, j)
            places[side] = crossing(xs[i], ys[j], grid[j][i], xs[ii], ys[jj], grid[jj][ii])
        return places[side]

    links: dict[Side, list[Side]] = {}
    for j in range(len(ys) - 1):
        low_row, high_row = grid[j], grid[j + 1]
        for i in crossed(signs[j], signs[j + 1], len(xs) - 1):
            a, b, c, d = low_row[i], low_row[i + 1], high_row[i + 1], high_row[i]
            if a != a or b != b or c != c or d != d:
                continue
            sides: list[Side] = []
            if (a < 0) != (b < 0):
                sides.append((i, j, 0))
            if (b < 0) != (c < 0):
                sides.append((i + 1, j, 1))
            if (d < 0) != (c < 0):
                sides.append((i, j + 1, 0))
            if (a < 0) != (d < 0):
                sides.append((i, j, 1))
            if len(sides) == 4:  # two lines cross the square: the middle says which way
                middle = f(xs[i] + dx / 2, ys[j] + dy / 2)
                if (middle < 0) == (a < 0):
                    pairs = [(sides[0], sides[1]), (sides[2], sides[3])]
                else:
                    pairs = [(sides[0], sides[3]), (sides[1], sides[2])]
            elif len(sides) == 2:
                pairs = [(sides[0], sides[1])]
            else:
                continue
            for one, other in pairs:
                if place(one) is not None and place(other) is not None:
                    links.setdefault(one, []).append(other)
                    links.setdefault(other, []).append(one)
    paths = [[places[side] for side in chain] for chain in chains(links)]
    unit = (width / view.width, height / view.height)
    whole = [followed(f, [p for p in path if p is not None], unit) for path in paths]
    if allowed is None:
        return tuple(whole)
    return tuple(part for path in whole for part in _limited(path, allowed))


def followed(f: Function, path: Sequence[Point], unit: tuple[float, float]) -> Path:
    """``path`` with more points where f = 0 leaves the straight line between two of them:
    at a corner, or in a tight bend. ``unit``: pixels for 1 across and for 1 up."""

    def between(a: Point, b: Point, depth: int) -> Iterator[Point]:
        across, up = (b[0] - a[0]) * unit[0], (b[1] - a[1]) * unit[1]
        length = math.hypot(across, up)
        if depth == 0 or length < 1:
            return
        # Look for the curve straight out from the middle, on either side of the line.
        middle = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
        out = (-up / length / unit[0], across / length / unit[1])

        def value(t: float) -> float:
            return f(middle[0] + t * out[0], middle[1] + t * out[1])

        here, near = value(0), value(STRAIGHT)
        if here != here or (here < 0) != (near < 0):
            return
        if (here < 0) != (value(-STRAIGHT) < 0):
            return
        for side in (1.0, -1.0):
            inner, outer = 0.0, side * length * 0.75
            if (value(outer) < 0) == (here < 0):
                continue
            for _ in range(8):
                t = (inner + outer) / 2
                if (value(t) < 0) == (here < 0):
                    inner = t
                else:
                    outer = t
            point = (middle[0] + inner * out[0], middle[1] + inner * out[1])
            yield from between(a, point, depth - 1)
            yield point
            yield from between(point, b, depth - 1)
            return

    if not path:
        return ()
    points = [path[0]]
    for a, b in pairwise(path):
        points.extend(between(a, b, 3))
        points.append(b)
    return tuple(points)


def chains[T](links: dict[T, list[T]]) -> Iterator[list[T]]:
    """The links joined end to end into lines and loops."""
    ends = [side for side, others in links.items() if len(others) == 1]
    for start in (*ends, *links):
        while links.get(start):
            chain = [start]
            here = start
            while links[here]:
                following = links[here].pop()
                links[following].remove(here)
                chain.append(following)
                here = following
            yield chain


def _limited(path: Path, allowed: Function) -> Iterator[Path]:
    """The parts of ``path`` where ``allowed`` is 1, each followed to its very end."""

    def edge(inside: Point, outside: Point) -> Point:
        for _ in range(24):
            middle = ((inside[0] + outside[0]) / 2, (inside[1] + outside[1]) / 2)
            if allowed(*middle) == 1.0:
                inside = middle
            else:
                outside = middle
        return inside

    part: list[Point] = []
    before: Point | None = None
    before_in = False
    for point in path:
        inside = allowed(*point) == 1.0
        if inside:
            if before is not None and not before_in:
                part = [edge(point, before)]
            part.append(point)
        elif before is not None and before_in:
            part.append(edge(before, point))
            yield tuple(part)
            part = []
        before, before_in = point, inside
    if len(part) > 1:
        yield tuple(part)


def _shape(read: Read, shape: Shape, values: Mapping[str, float], view: View) -> tuple[Path, ...]:
    """A line of the complex plane that is a circle, a straight line, or a part of one."""
    across, up = view.width * 0.01, view.height * 0.01
    box = (view.x_min - across, view.x_max + across, view.y_min - up, view.y_max + up)
    allowed = _allowed(read.limits, values)
    if allowed is None:
        return outline(shape, box)
    whole = outline(shape, box, parts=PARTS)
    return tuple(part for path in whole for part in _limited(path, allowed))


def _needed(tree: Expr, values: Mapping[str, float]) -> tuple[tuple[str, float], ...]:
    return tuple(sorted((name, values[name]) for name in names(tree) - {"x", "y"}))


def known(read: Read, values: Mapping[str, float]) -> tuple[tuple[str, float], ...]:
    """The values a line needs, to remember what was worked out with them."""
    return tuple(sorted((name, values[name]) for name in read.uses()))


@lru_cache(maxsize=128)
def paths(
    read: Read, values: tuple[tuple[str, float], ...], view: View, width: float, height: float
) -> tuple[Path, ...]:
    """Where a curve or an equation goes, in graph coordinates."""
    if read.argand is not None and read.argand.relations and read.argand.relations[0].shape:
        return _shape(read, read.argand.relations[0].shape, dict(values), view)
    draw = _equation if read.kind is LineKind.EQUATION else _curve
    return draw(read, dict(values), view, width, height)


_ELSEWHERE: Final = (LineKind.REGION, LineKind.BARS, LineKind.NUMBER, LineKind.ROOTS)


def draw(
    graph: Graph, read: GraphRead, view: View, width: float, height: float
) -> tuple[Drawn, ...]:
    """What ``graph`` shows in ``view`` on a picture ``width`` by ``height`` pixels: every
    line that says something and is not hidden, in order. Coordinates are the graph's. The
    edges of a region are ``graph_region.drawn``'s, bars are ``graph_chance.bars``', and
    numbers and roots of the complex plane are ``graph_complex``'s."""
    drawn: list[Drawn] = []
    for index, (line, said) in enumerate(zip(graph.lines, read.lines, strict=True)):
        if line.hidden or not said.drawn() or said.kind in _ELSEWHERE:
            continue
        if said.kind is LineKind.POINTS:
            fit = fit_of(line, said, read.values)
            there = fit is not None and fit.ok
            fitted = _fit_paths(fit, view, width, height) if fit is not None and there else ()
            points = places_of(said, read.values)
            drawn.append(Drawn(index, line.colour, line.style, fitted, points))
            continue
        found = paths(said.whole(), known(said, read.values), view, width, height)
        drawn.append(Drawn(index, line.colour, line.style, found))
    return tuple(drawn)


__all__ = [
    "COLOURS",
    "Argand",
    "BestFit",
    "Drawn",
    "FitCurve",
    "FitLabel",
    "Graph",
    "GraphLine",
    "GraphRead",
    "Limit",
    "LineKind",
    "LineStyle",
    "Path",
    "Point",
    "Read",
    "Relation",
    "Shade",
    "ShadeValue",
    "Ticks",
    "View",
    "around_peaks",
    "below",
    "chains",
    "crossed",
    "curve_value",
    "draw",
    "fit_of",
    "followed",
    "known",
    "nice",
    "no_value",
    "paths",
    "peaks",
    "places_of",
    "read_graph",
    "read_line",
    "read_lines",
    "slider_step",
    "slider_text",
    "slider_value",
    "squares",
    "ticks",
    "value_fault",
]

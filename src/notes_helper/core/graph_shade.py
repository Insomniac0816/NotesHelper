"""The area under a curve of the graph sketcher, or between two (task 9.23). No Qt.

``shades`` gives what to fill, as the heights of both edges along x. ``value_label`` is the
number beside it: the integral, where what is below the x-axis counts as negative, or the
area, where it counts as positive. ``notes`` says, for a line's row, why there is no shade or
no number, and the same for a line of best fit and a distribution (tasks 9.24 and 10.4).
The part of ``y = tdist(v)`` is shaded by itself: its number is ``graph_chance``'s.

The number is worked out from the curve itself, not from what shows, so it is the same at any
zoom. A curve that is not whole between its limits gets none: a gap (1/x over 0), an end
(sqrt x below 0) or a place it never reaches. Better no number than a wrong one.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from itertools import pairwise
from typing import Final

from notes_helper.core.graph import (
    POINTS_SHOWN,
    Graph,
    GraphLine,
    GraphRead,
    LineKind,
    Read,
    Shade,
    ShadeValue,
    View,
    around_peaks,
    curve_value,
    fit_of,
    known,
    paths,
    peaks,
    read_graph,
    value_fault,
)
from notes_helper.core.graph_chance import EXAMPLE, NoValueError, bounds, chance
from notes_helper.core.graph_chance import in_words as distribution_in_words
from notes_helper.core.graph_complex import in_words as plane_in_words
from notes_helper.core.graph_complex import note
from notes_helper.core.graph_expr import (
    INVERSE_TRIG,
    NORMAL,
    TRIG,
    Call,
    Var,
    compiled,
    functions,
    number_text,
)
from notes_helper.core.graph_fit import ABOUT, NO_FIT, equation, r_squared, short, text
from notes_helper.core.graph_region import in_words
from notes_helper.core.graph_stats import normal_between

type Height = Callable[[float], float]
type Values = tuple[tuple[str, float], ...]

WORDS: Final = {ShadeValue.INTEGRAL: "Integral", ShadeValue.AREA: "Area"}

# The limits and the number


@dataclass(frozen=True)
class Found:
    """What a shade comes to, or ``reason``: why it has no number. ``bare``: the reason is
    that there are no limits."""

    integral: float = math.nan
    area: float = math.nan
    reason: str = ""
    bare: bool = False


CELLS: Final = 256  # the pieces a curve is looked at in
BUDGET: Final = 20_000  # how often one curve is worked out, at the most
DEEPEST: Final = 40  # halvings of one piece
UNEVEN: Final = 1e-3  # of the curve's height: a piece this straight has no gap
TOO_WILD: Final = "changes too fast to work it out"


class _Curve:
    """One edge of a shade, looked at from ``low`` to ``high`` for places it is not whole."""

    def __init__(
        self, height: Height, low: float, high: float, name: str, extra: Sequence[float] = ()
    ) -> None:
        self._height = height
        self.extra = extra  # places that are not to be missed between two others
        self.low, self.high, self.span = low, high, high - low
        self.name = name
        self.left = BUDGET

    def fault(self, said: str) -> NoValueError:
        return NoValueError(f"{self.name} {said}")

    def place(self, x: float) -> str:
        """``x`` as a message has it: to a ten-thousandth of the limits."""
        return number_text(round(x, max(4 - math.floor(math.log10(self.span)), 0)) + 0.0)

    def at(self, x: float) -> float:
        """The height at ``x``: NaN also where it is endless."""
        self.left -= 1
        if self.left < 0:
            raise self.fault(TOO_WILD)
        value = self._height(x)
        return value if math.isfinite(value) else math.nan

    def beside(self, x: float, way: int) -> float:
        """The height the curve comes to at ``x`` from one side (``way``: 1 is the right),
        NaN if it comes to none."""
        first, second, third = (self.at(x + way * self.span * d) for d in (1e-2, 1e-3, 1e-4))
        near = abs(third - second) <= 0.6 * abs(second - first) + 1e-9 * abs(third)
        return third if near else math.nan

    def through(self, x: float) -> float:
        """The height at a single place without one, as sin(x)/x has at 0. NaN: a gap."""
        left, right = self.beside(x, -1), self.beside(x, 1)
        apart = abs(self.at(x - 1e-4 * self.span) - self.at(x - 1e-3 * self.span))
        apart += abs(self.at(x + 1e-4 * self.span) - self.at(x + 1e-3 * self.span))
        whole = abs(left - right) <= 4 * apart + 1e-9 * abs(left)
        return (left + right) / 2 if whole else math.nan

    def edge(self, has: float, none: float) -> float:
        """The last place with a height between ``has`` (one) and ``none`` (none)."""
        for _ in range(60):
            middle = (has + none) / 2
            v = self.at(middle)
            if v == v:
                has = middle
            else:
                none = middle
        return has

    def check(self) -> list[float]:
        """The heights at every ``CELLS``-th of the way, once the curve is known to be
        whole. Raises ``NoValueError`` if it is not."""
        places = [self.low + self.span * i / CELLS for i in range(CELLS)] + [self.high]
        heights = [self.at(x) for x in places]
        there = [i for i, v in enumerate(heights) if v == v]
        if not there:
            raise NoValueError(f"{self.name} is not between the limits")
        first, last = there[0], there[-1]
        for i, way in ((0, 1), (CELLS, -1)):
            if heights[i] == heights[i]:
                continue
            inside = (heights[i + way], self.at(places[i] + way * 1e-4 * self.span))
            if any(v != v for v in inside):
                near = places[first if way == 1 else last]
                word = "only starts" if way == 1 else "ends"
                raise self.fault(f"{word} at x = {self.place(self.edge(near, places[i]))}")
            heights[i] = self.beside(places[i], way)
            if heights[i] != heights[i]:
                raise self.fault(f"never reaches x = {self.place(places[i])}")
        for i in range(1, CELLS):
            if heights[i] != heights[i]:
                heights[i] = self.through(places[i])
                if heights[i] != heights[i]:
                    alone = heights[i + 1] == heights[i + 1]
                    x = places[i] if alone else self.edge(places[i - 1], places[i])
                    raise self.fault(f"has a gap at x = {self.place(x)}")
        seen = dict(zip(places, heights, strict=True))
        seen |= {x: self.through(x) if v != v else v for x in self.extra for v in (self.at(x),)}
        along = sorted((x, v) for x, v in seen.items() if v == v)
        top = max(range(len(along)), key=lambda i: abs(along[i][1]))
        if 0 < top < len(along) - 1:
            self._climb(along[top - 1][0], along[top + 1][0], abs(along[top][1]))
        fair = UNEVEN * max(abs(v) for _, v in along)
        for (x0, v0), (x1, v1) in pairwise(along):
            self._look(x0, v0, x1, v1, fair)
        return heights

    def _climb(self, low: float, high: float, height: float) -> None:
        """Go to the highest place between two: 1/x^2 goes up on both sides of its gap, and
        looking at everything around it would take long."""
        for _ in range(80):
            one, other = low + (high - low) * 0.382, low + (high - low) * 0.618
            first, second = abs(self.at(one)), abs(self.at(other))
            if not max(first, second) <= 1e6 * height:
                raise self.fault(f"has a gap at x = {self.place((low + high) / 2)}")
            low, high = (low, other) if first > second else (one, high)

    def _look(self, x0: float, v0: float, x1: float, v1: float, fair: float) -> None:
        """Halve a piece until each part is straight. A corner gets there; a jump, or a line
        the curve runs up to, never does."""
        waiting = [(x0, v0, x1, v1, 0, 0.0)]
        while waiting:
            x0, v0, x1, v1, depth, start = waiting.pop()
            middle = (x0 + x1) / 2
            v = self.at(middle)
            if v != v:
                v = self.through(middle)
                if v != v:
                    raise self.fault(f"has a gap at x = {self.place(middle)}")
            off = abs(v - (v0 + v1) / 2)
            if off <= fair:
                continue
            start = start or off
            if depth >= DEEPEST or middle in (x0, x1):
                if off > start / 2:
                    self._gap(middle)
                continue
            halves = [(x0, v0, middle, v, depth + 1, start), (middle, v, x1, v1, depth + 1, start)]
            # The steeper half first: a gap is found at once, not after all that is around it.
            waiting += halves if abs(v1 - v) > abs(v - v0) else reversed(halves)

    def _gap(self, x: float) -> None:
        near = 1e-6 * self.span
        for end, way in ((self.low, 1), (self.high, -1)):
            if abs(x - end) <= near:  # a step at the very end takes nothing away
                height = self.beside(end, way)
                if height == height:
                    return
                raise self.fault(f"never reaches x = {self.place(end)}")
        raise self.fault(f"has a gap at x = {self.place(x)}")


# Gauss and Kronrod's places and weights, for 7 and 15 of them.
_PLACES: Final = (
    0.991455371120812639206854697526329,
    0.949107912342758524526189684047851,
    0.864864423359769072789712788640926,
    0.741531185599394439863864773280788,
    0.586087235467691130294144691693013,
    0.405845151377397166906606412076961,
    0.207784955007898467600689403773245,
    0.0,
)
_FINE: Final = (
    0.022935322010529224963732008058970,
    0.063092092629978553290700663189204,
    0.104790010322250183839876322541518,
    0.140653259715525918745189590510238,
    0.169004726639267902826583426598550,
    0.190350578064785409913256402421014,
    0.204432940075298892414161999234649,
    0.209482141084727828012999174891714,
)
_ROUGH: Final = {
    1: 0.129484966168869693270611432679082,
    3: 0.279705391489276667901467771423780,
    5: 0.381830050505118944950369775488975,
    7: 0.417959183673469387755102040816327,
}


def _panel(height: Height, low: float, high: float) -> tuple[float, float]:
    """The integral from ``low`` to ``high``, and how far off it may be."""
    middle, half = (low + high) / 2, (high - low) / 2
    fine = rough = 0.0
    for i, place in enumerate(_PLACES):
        both = height(middle + half * place)
        if place:
            both += height(middle - half * place)
        fine += _FINE[i] * both
        rough += _ROUGH.get(i, 0.0) * both
    return fine * half, abs(fine - rough) * half


def _integral(height: Height, low: float, high: float, size: float) -> tuple[float, float]:
    """The same, halved until it is right to a very small part of ``size``."""
    total = off = 0.0
    waiting = [(low, high, 0)]
    while waiting:
        a, b, depth = waiting.pop()
        value, error = _panel(height, a, b)
        if error <= 1e-12 * size or depth >= DEEPEST:
            total, off = total + value, off + error
            continue
        middle = (a + b) / 2
        waiting += [(a, middle, depth + 1), (middle, b, depth + 1)]
    return total, off


PANELS: Final = 16


@lru_cache(maxsize=256)
def found(read: Read, other: Read | None, values: Values) -> Found:
    """The integral and the area between the curve ``read`` and ``other`` (None: the
    x-axis), or why there is none."""
    given = dict(values)
    reads = [read] if other is None else [read, other]
    try:
        part = bounds(reads, given)
        low, high = part.low, part.high
        if low >= high:
            raise NoValueError("nothing is between the limits")
        if not math.isfinite(high - low):
            return _one_sided(read, other, given, low, high)
        curves: list[_Curve] = []
        peaked = [peak for one in reads for peak in peaks(one, given)]
        extra = around_peaks(peaked, low, high)
        for one, name in zip(reads, ("the curve", "the other curve"), strict=False):
            assert one.tree is not None
            curve = compiled(one.tree, given)
            curves.append(_Curve(lambda x, f=curve: f(x, 0.0), low, high, name, extra))  # type: ignore[misc]
        return _measured(curves)
    except NoValueError as why:
        return Found(reason=str(why))


def _one_sided(
    read: Read, other: Read | None, values: Mapping[str, float], low: float, high: float
) -> Found:
    """The area of a normal curve alone past a limit, which is known without an end."""
    tree = read.tree
    if other is None and math.isfinite(max(low, -high)) and isinstance(tree, Call):
        mean, deviation = peaks(read, values)[0] if peaks(read, values) else (math.nan, 0.0)
        if tree.name == NORMAL and tree.args[0] == Var("x") and deviation > 0:
            area = normal_between(mean, deviation, low, high)
            return Found(area, area)
    return Found(reason="no limits", bare=True)


def _measured(curves: Sequence[_Curve]) -> Found:
    top, bottom = curves[0], curves[1] if len(curves) > 1 else None
    low, high, span, extra = top.low, top.high, top.span, top.extra
    heights = top.check()
    if bottom is not None:
        heights = [a - b for a, b in zip(heights, bottom.check(), strict=True)]
    size = sum(abs(v) for v in heights) / len(heights) * span

    def height(x: float) -> float:
        value = top.at(x) - (bottom.at(x) if bottom is not None else 0.0)
        if value != value:  # a single place without a height
            x += 1e-7 * span
            value = top.at(x) - (bottom.at(x) if bottom is not None else 0.0)
            if value != value:
                raise top.fault(TOO_WILD)
        return value

    places = [(low + span * i / CELLS, v) for i, v in enumerate(heights)]
    if extra:
        places = sorted({**dict(places), **{x: height(x) for x in extra}}.items())
        size = max(size, sum(abs(a[1] + b[1]) / 2 * (b[0] - a[0]) for a, b in pairwise(places)))
    if size == 0:
        return Found(0.0, 0.0)
    # Cut where the curves cross, so each part is all above or all below.
    cuts = {low + span * i / PANELS for i in range(PANELS)} | {high, *extra}
    for (has, a), (end, b) in pairwise(places):
        if a * b < 0:
            for _ in range(50):
                middle = (has + end) / 2
                if (height(middle) < 0) == (a < 0):
                    has = middle
                else:
                    end = middle
            cuts.add(has)
    parts = [_integral(height, a, b, size) for a, b in pairwise(sorted(cuts))]
    if sum(off for _, off in parts) > 1e-7 * size:
        raise top.fault(TOO_WILD)
    return Found(math.fsum(v for v, _ in parts), math.fsum(abs(v) for v, _ in parts))


def _number(value: float, size: float) -> str:
    """``= 4.5``, or ``≈ 7.667`` for a number that had to be rounded. ``size``: the area,
    against which a tiny error is measured."""
    number, exact = short(value, size)
    return f"{'=' if exact else ABOUT} {number}"


# The shades of a graph


def shaded(line: GraphLine, read: Read) -> Shade | None:
    """The shade a line has now: one that is no curve ``y = ...`` waits with it, and so does
    one of a distribution, which has its part."""
    if line.hidden or read.kind is not LineKind.CURVE or read.distribution is not None:
        return None
    return line.shade


def _other(shade: Shade, read: GraphRead) -> Read | None:
    """The line at the other edge; None for the x-axis."""
    return None if shade.to is None else read.lines[shade.to]


def _together(read: Read, other: Read | None, values: Mapping[str, float]) -> Values:
    return tuple(sorted({*known(read, values), *(known(other, values) if other else ())}))


def _curves(
    graph: Graph, read: GraphRead, index: int
) -> tuple[Shade, Read, Read | None, Values] | None:
    """Line ``index``'s shade and its edges, if it can be shaded now."""
    said = read.lines[index]
    shade = shaded(graph.lines[index], said)
    if shade is None:
        return None
    other = _other(shade, read)
    if other is not None and other.kind is not LineKind.CURVE:
        return None
    return shade, said, other, _together(said, other, read.values)


def value_label(graph: Graph, read: GraphRead, index: int) -> tuple[str, str] | None:
    """What line ``index``'s shade says: ``("Area", "= 9")``. None: it says nothing."""
    here = _curves(graph, read, index)
    if here is None or here[0].value is ShadeValue.NONE:
        return None
    shade, said, other, values = here
    result = found(said, other, values)
    if result.reason:
        return None
    value = result.area if shade.value is ShadeValue.AREA else result.integral
    return WORDS[shade.value], _number(value, result.area)


def notes(graph: Graph, read: GraphRead) -> dict[int, str]:
    """Why a line has no shade, no number, no best fit or no curve, for its row. In the
    complex plane also how many roots there are, and that 0 has no argument."""
    said: dict[int, str] = {}
    if graph.complex:
        view = graph.as_drawn().view
        for index, line in enumerate(graph.lines):
            if why := note(line, read.lines[index], view, WIDTH, WIDTH * view.shape):
                said[index] = why
    for index, line in enumerate(graph.lines):
        if not line.hidden and (fault := value_fault(read.lines[index], read.values)):
            said[index] = fault
            continue
        part = chance(line, read.lines[index], read.values) if line.number else None
        if part is not None and part.reason:
            said[index] = f"No probability: {part.reason}"
        fit = fit_of(line, read.lines[index], read.values)
        if fit is not None and fit.reason:
            said[index] = f"{NO_FIT[line.fit_curve]}: {fit.reason}"
        elif fit is not None and fit.r2 is None:
            said[index] = "r\u00b2 is not defined: every y is the same"
        shade = shaded(line, read.lines[index])
        if shade is None:
            continue
        here = _curves(graph, read, index)
        if here is None:
            assert shade.to is not None
            said[index] = (
                f"Not shaded: line {shade.to + 1}, its other edge, is not a curve y = \u2026"
            )
        elif shade.value is not ShadeValue.NONE:
            result = found(*here[1:])
            word = WORDS[shade.value].lower()
            if result.bare:
                said[index] = f"No {word} without limits. Add them, such as {EXAMPLE}"
            elif result.reason:
                said[index] = f"No {word}: {result.reason}"
            elif graph.degrees and (axis := _in_degrees(*here[1:3])):
                said[index] = f"Measured with {axis} in degrees"
    return said


def _in_degrees(*edges: Read | None) -> str:
    """The axis an area is measured along or up in degrees, "" for none: it is far from the
    same area in radians."""
    used = [functions(one.tree) for one in edges if one is not None and one.tree is not None]
    if any(one & TRIG for one in used):
        return "x"
    return "y" if any(one & INVERSE_TRIG.keys() for one in used) else ""


# Drawing

STEP: Final = 3.0  # pixels between the places a shade's edges are worked out at
STEEP: Final = 4.0  # pixels up from one place of a curve to the next: more places there
type Column = tuple[float, float, float]  # x, and the heights of the two edges there


@dataclass(frozen=True)
class Shaded:
    """The shade of line ``index``, in graph coordinates: its parts, and the straight sides
    where the limits cut it. ``crosses``: its edges change places."""

    index: int
    colour: str
    parts: tuple[tuple[Column, ...], ...]
    sides: tuple[Column, ...]
    crosses: bool


@lru_cache(maxsize=64)
def _areas(
    read: Read, other: Read | None, values: Values, view: View, width: float, height: float
) -> tuple[tuple[tuple[Column, ...], ...], tuple[Column, ...]]:
    given = dict(values)
    reads = [read] if other is None else [read, other]
    edges = [curve_value(one, given) for one in reads]
    whole = [compiled(one.tree, given) for one in reads if one.tree is not None]
    # A curve goes far out of sight beside a pole: a painter cannot take such numbers.
    least, most = view.y_min - view.height, view.y_max + view.height

    def column(x: float) -> Column | None:
        heights = [edge(x) for edge in edges]
        if any(v != v for v in heights):
            return None
        held = [min(max(v, least), most) for v in heights]
        return x, held[0], held[1] if len(held) > 1 else 0.0

    # Where a curve is steep, also the places it was drawn through, so the shade meets it.
    count = max(int(width / STEP), 8)
    step = view.width / count
    rise = STEEP * view.height / height
    places = {view.x_min + k * step for k in range(-1, count + 2)}
    for one in reads:
        needed = known(one, given)
        for path in paths(one, needed, view, width, height):
            for a, b in pairwise(path):
                if abs(b[1] - a[1]) > rise:
                    places |= {a[0], b[0]}

    def edge_between(has: Column, none: float) -> Column:
        for _ in range(50):
            middle = (has[0] + none) / 2
            there = column(middle)
            if there is None:
                none = middle
            else:
                has = there
        return has

    parts: list[tuple[Column, ...]] = []
    sides: list[Column] = []
    part: list[Column] = []

    def end(place: Column, way: float) -> None:
        """A straight side where the limits cut, not where the curve itself ends."""
        beyond = place[0] + way * step * 1e-3
        if all(math.isfinite(f(beyond, 0.0)) for f in whole):
            sides.append(place)

    before: tuple[float, Column | None] | None = None
    for x in sorted(places):
        here = column(x)
        if here is None:
            if part and before is not None:
                last = edge_between(part[-1], x)
                part.append(last)
                end(last, 1.0)
                parts.append(tuple(part))
                part = []
        else:
            if not part and before is not None:
                first = edge_between(here, before[0])
                part.append(first)
                end(first, -1.0)
            part.append(here)
        before = (x, here)
    if len(part) > 1:
        parts.append(tuple(part))
    return tuple(parts), tuple(sides)


def _has_part(line: GraphLine, read: Read, values: Mapping[str, float]) -> bool:
    """Whether the line is the curve of a distribution with a part to shade."""
    part = chance(line, read, values) if read.kind is LineKind.CURVE else None
    return part is not None and not part.reason


def shades(
    graph: Graph, read: GraphRead, view: View, width: float, height: float
) -> tuple[Shaded, ...]:
    """What is shaded in ``view`` on a picture ``width`` by ``height`` pixels."""
    done: list[Shaded] = []
    for index, line in enumerate(graph.lines):
        here = _curves(graph, read, index)
        if here is not None:
            _, said, other, values = here
        elif _has_part(line, read.lines[index], read.values):
            said, other = read.lines[index], None
            values = known(said, read.values)
        else:
            continue
        parts, sides = _areas(said, other, values, view, width, height)
        signs = {a > b for part in parts for _, a, b in part if abs(a - b) > 1e-9 * view.height}
        if parts:
            done.append(Shaded(index, line.colour, parts, sides, len(signs) > 1))
    return tuple(done)


# In words


WIDTH: Final = 480.0  # of the picture the words are about, in px, where there is no other


def description(
    graph: Graph, view: View | None = None, size: tuple[float, float] | None = None
) -> str:
    """The graph in words, for a screen reader: "Graph of y = x^2 and (1, 2)". Of regions it
    says whether they overlap in ``view``, on a picture of ``size``; None: the graph's own."""
    read = read_graph(graph)
    graph = graph.as_drawn()
    seen = view or graph.view
    regions = in_words(graph, read, seen, *(size or (WIDTH, WIDTH * seen.shape)))
    shown: list[str] = []
    for index, (line, said) in enumerate(zip(graph.lines, read.lines, strict=True)):
        if not said.drawn() or line.hidden or said.kind is LineKind.REGION:
            continue
        if said.distribution is not None:
            shown.append(distribution_in_words(line, said, read.values))
            continue
        name = line.text.strip()
        if said.argand is not None:
            shown.append(plane_in_words(line, said, graph.degrees))
            continue
        if len(said.points) > POINTS_SHOWN:
            name = f"{len(said.points)} points"
        fit = fit_of(line, said, read.values)
        if fit is not None and fit.ok:
            name += f", best fit {text(equation(fit)).replace(ABOUT, '=')}"
            if squared := r_squared(fit):
                name += f", r squared {text(squared).split()[-1]}"
        here = _curves(graph, read, index)
        if here is not None:
            to = here[0].to
            name += f", shaded to {'the x-axis' if to is None else graph.lines[to].text.strip()}"
            if label := value_label(graph, read, index):
                word, number = label
                number = number.removeprefix("= ").replace("\u2248", "about")
                name += f", {word.lower()} {number}"
        shown.append(name)
    if regions:
        shown.append(regions)
    if not shown:
        return "Empty complex plane" if graph.complex else "Empty graph"
    lead = "Complex plane with" if graph.complex else "Graph of"
    unit = ", angles in degrees" if graph.degrees else ""
    if len(shown) == 1:
        return f"{lead} {shown[0]}{unit}"
    return f"{lead} {', '.join(shown[:-1])} and {shown[-1]}{unit}"


__all__ = [
    "WORDS",
    "Found",
    "Shaded",
    "description",
    "found",
    "notes",
    "shaded",
    "shades",
    "value_label",
]

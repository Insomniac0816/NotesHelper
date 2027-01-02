"""The regions of the graph sketcher, such as ``y < 2x + 1`` (task 10.3). No Qt.

``filled`` gives what to fill: each region, or the other side of it, and where all of them
overlap. ``drawn`` is ``graph.draw`` with the edges of the regions too: dashed for < and >,
solid for the signs with "or equal". ``meeting`` says what there is to say when no overlap
shows, and ``corners`` where the straight edges of an overlap meet.

A region is a list of ``Side``s, one for each sign in the line and in its curly brackets; a
place is in it where all of them hold. Where something in one has no value (ln x below 0)
it does not hold, so nothing is filled there. How a region is filled depends on its sides:

- all straight: the view is cut along each of them, which is exact
- each ``y`` against something of ``x``, or only of ``x``: from one height to another along
  x, as the shade under a curve is; the same along y for ``x < y^2``
- anything else (a circle): by marching squares, on the squares its edge is found with

With straight sides the overlap is known in the whole plane. With others only what shows
can be looked at, and the words say so.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from itertools import combinations, pairwise
from typing import Final

from notes_helper.core.graph import (
    Argand,
    Drawn,
    Graph,
    GraphRead,
    Limit,
    LineKind,
    LineStyle,
    Path,
    Point,
    Read,
    Relation,
    View,
    below,
    chains,
    crossed,
    draw,
    followed,
    known,
    paths,
    squares,
)
from notes_helper.core.graph_expr import Bin, Expr, Neg, Num, Var, compiled, constant, names
from notes_helper.core.graph_fit import ABOUT, MINUS, short
from notes_helper.core.graph_shapes import Ray

type Values = tuple[tuple[str, float], ...]
type Straight = tuple[float, float, float]  # a x + b y + c, above 0 on the side wanted

STEP: Final = 3.0  # pixels between the places a region's height is worked out at
STEEP: Final = 4.0  # pixels up from one place of an edge to the next: more places there
SEEN: Final = 2.0  # square pixels: an overlap smaller than this does not show
NOISE: Final = 1e-9  # a margin this small, beside the numbers it came from, is 0
GOLDEN: Final = (math.sqrt(5) - 1) / 2
SECTIONS: Final = 44
TOUCHING: Final = 1e-8  # the same for edges that only touch, which are looked for

NO_OVERLAP: Final = "No overlap: no place is in {all}"
NONE_SHOWN: Final = "No overlap in the part shown"
OUTSIDE: Final = "The overlap is outside the part shown"
TOO_SMALL: Final = "The overlap is too small to see here. Zoom in on it"
ALONG_EDGE: Final = "The regions meet only along an edge"
AT_POINT: Final = "The regions meet only at one point"
TOUCH: Final = "The regions only touch each other"
NOT_STRAIGHT: Final = "Corners are marked only where every edge is straight"


# The sides of a region


def solved(tree: Expr, name: str) -> tuple[float, Expr] | None:
    """``tree = 0`` as ``name = something``: the number ``name`` is multiplied by in
    ``tree``, and that something. None if it cannot be written so."""
    terms: list[tuple[float, Expr]] = []
    if not _terms(tree, 1.0, terms):
        return None
    times = math.fsum(k for k, part in terms if part == Var(name))
    rest = [(k, part) for k, part in terms if part != Var(name)]
    if not times or any(name in names(part) for _, part in rest):
        return None
    return times, _sum([(-k / times, part) for k, part in rest])


def _terms(tree: Expr, times: float, found: list[tuple[float, Expr]]) -> bool:
    """``tree`` as a sum of numbers times something, added to ``found``."""
    match tree:
        case Neg(arg):
            return _terms(arg, -times, found)
        case Bin("+", left, right):
            return _terms(left, times, found) and _terms(right, times, found)
        case Bin("-", left, right):
            return _terms(left, times, found) and _terms(right, -times, found)
        case Bin("*", left, right) if not names(left):
            return _terms(right, times * constant(left), found)
        case Bin("*", left, right) if not names(right):
            return _terms(left, times * constant(right), found)
        case Bin("/", left, right) if not names(right):
            by = constant(right)
            return bool(by) and _terms(left, times / by, found)
        case _ if not names(tree):
            found.append((times * constant(tree), Num(1)))
        case _:
            found.append((times, tree))
    return math.isfinite(found[-1][0])


def _sum(terms: Sequence[tuple[float, Expr]]) -> Expr:
    """``5 - x``, not ``-x + 5``: what is added comes first."""
    whole: Expr | None = None
    number = math.fsum(k for k, part in terms if part == Num(1))
    kept = [(k, part) for k, part in terms if part != Num(1) and k]
    for k, part in [*sorted(kept, key=lambda term: term[0] < 0), (number, Num(1))]:
        if not k:
            continue
        size = Num(abs(k)) if part == Num(1) else part
        if part != Num(1) and abs(k) != 1:
            size = Bin("*", Num(abs(k)), part)
        if whole is None:
            whole = Neg(size) if k < 0 else size
        elif k < 0 and isinstance(whole, Neg):  # -x + 5 comes as 5 - x
            whole = Bin("-", whole, size)
        elif isinstance(whole, Neg):
            whole = Bin("-", size, whole.arg)
        else:
            whole = Bin("-" if k < 0 else "+", whole, size)
    return whole or Num(0)


def linear(tree: Expr, values: Mapping[str, float]) -> Straight | None:
    """``tree`` as ``a x + b y + c``; None if it is anything else."""
    if not names(tree) & {"x", "y"}:
        value = constant(tree, values)
        return (0.0, 0.0, value) if math.isfinite(value) else None
    match tree:
        case Var("x"):
            return 1.0, 0.0, 0.0
        case Var("y"):
            return 0.0, 1.0, 0.0
        case Neg(arg):
            one = linear(arg, values)
            return None if one is None else _times(one, -1)
        case Bin("+" | "-" as sign, left, right):
            one, two = linear(left, values), linear(right, values)
            if one is None or two is None:
                return None
            two = two if sign == "+" else _times(two, -1)
            return one[0] + two[0], one[1] + two[1], one[2] + two[2]
        case Bin("*" | "/" as sign, left, right):
            one, two = linear(left, values), linear(right, values)
            if one is None or two is None:
                return None
            if sign == "*" and one[:2] == (0, 0):
                one, two = two, one
            if two[:2] != (0, 0) or (sign == "/" and not two[2]):
                return None
            return _times(one, two[2] if sign == "*" else 1 / two[2])
    return None


def _times(line: Straight, by: float) -> Straight:
    return line[0] * by, line[1] * by, line[2] * by


@dataclass(frozen=True)
class Side:
    """One sign of a region: ``small`` is less than ``large``. ``strict``: the edge itself
    is not in it. ``cut``: it is from the curly brackets, and its edge is only a thin side."""

    small: Expr
    large: Expr
    strict: bool
    cut: bool = False
    relation: Relation | None = None  # what it is in the complex plane

    @property
    def over(self) -> Expr:
        """Above 0 inside."""
        return Bin("-", self.large, self.small)

    def has_edge(self) -> bool:
        return bool((names(self.small) | names(self.large)) & {"x", "y"})

    def bound(self, name: str) -> tuple[bool, Expr] | None:
        """This side as ``name < something`` (True) or ``name > something`` (False)."""
        found = solved(Bin("-", self.small, self.large), name)
        return None if found is None else (found[0] > 0, found[1])

    def edge(self) -> Read:
        """The edge as a line of its own, in the simplest way there is to draw it."""
        for name, kind in (("y", LineKind.CURVE), ("x", LineKind.SIDEWAYS)):
            if (found := self.bound(name)) is not None:
                return Read(kind, found[1])
        pair = (self.small, self.large)
        return Read(LineKind.EQUATION, Bin("-", *pair), pair)

    def edges(self) -> tuple[tuple[Read, bool], ...]:
        """Its edges, each with whether the edge itself is in the region. One with a shape in
        the complex plane is drawn as that. An argument has two: where it is the value, and
        where it goes from pi to -pi."""
        if self.relation is None or self.relation.shape is None:
            return ((self.edge(), not self.strict),)
        shape = self.relation.shape
        found = [(shape, not self.strict)]
        if isinstance(shape, Ray) and shape.cut is not None:
            found.append((Ray(shape.start, shape.cut), shape.closed))
        pair = (self.small, self.large)
        line = Read(LineKind.EQUATION, Bin("-", *pair), pair)
        said = Argand(Read(LineKind.EMPTY), relations=(self.relation,))
        return tuple(
            (
                replace(line, argand=replace(said, relations=(replace(self.relation, shape=one),))),
                closed,
            )
            for one, closed in found
        )

    def limit(self) -> Limit:
        return Limit((self.small, self.large), ("<",))


@lru_cache(maxsize=512)
def sides(read: Read) -> tuple[Side, ...]:
    """The sides of a region's line, its own first."""
    if read.argand is not None and read.argand.relations:
        return tuple(map(_side, read.argand.relations))
    found: list[Side] = []
    region = (read.region,) if read.region is not None else ()
    for limit in (*region, *read.limits):
        for left, sign, right in limit.pairs():
            small, large = (left, right) if sign[0] == "<" else (right, left)
            found.append(Side(small, large, len(sign) == 1, limit is not read.region))
    return tuple(found)


def _side(one: Relation) -> Side:
    small, large = (one.left, one.right) if one.sign[0] == "<" else (one.right, one.left)
    return Side(small, large, len(one.sign) == 1, one.cut, one)


def shown(graph: Graph, read: GraphRead) -> tuple[int, ...]:
    """The lines that are regions, and not hidden."""
    lines = zip(graph.lines, read.lines, strict=True)
    return tuple(
        i
        for i, (line, said) in enumerate(lines)
        if said.kind is LineKind.REGION and not line.hidden
    )


def edge_style(read: Read) -> LineStyle | None:
    """The dash of a region's edge, for its key: of its first sign. None for another line."""
    if read.kind is not LineKind.REGION:
        return None
    return LineStyle.DASHED if sides(read)[0].strict else LineStyle.SOLID


def has_region(read: GraphRead) -> bool:
    return any(said.kind is LineKind.REGION for said in read.lines)


# The edges


@lru_cache(maxsize=64)
def _edges(
    read: Read, values: Values, view: View, width: float, height: float
) -> tuple[tuple[Path, ...], tuple[Path, ...], tuple[Path, ...]]:
    """The dashed edges, the solid ones, and the thin sides where curly brackets cut: each
    only where the other sides hold."""
    found: tuple[list[Path], list[Path], list[Path]] = ([], [], [])
    every = sides(read)
    for side in every:
        if not side.has_edge():
            continue
        others = tuple(other.limit() for other in every if other is not side)
        for edge, closed in side.edges():
            kind = 2 if side.cut else 1 if closed else 0
            found[kind].extend(paths(replace(edge, limits=others), values, view, width, height))
    return tuple(found[0]), tuple(found[1]), tuple(found[2])


def drawn(
    graph: Graph, read: GraphRead, view: View, width: float, height: float
) -> tuple[Drawn, ...]:
    """``graph.draw`` with the edges of the regions: one with both signs is there twice."""
    done = list(draw(graph, read, view, width, height))
    for index in shown(graph, read):
        said, colour = read.lines[index], graph.lines[index].colour
        dashed, solid, _ = _edges(said, known(said, read.values), view, width, height)
        for style, there in ((LineStyle.DASHED, dashed), (LineStyle.SOLID, solid)):
            if there:
                done.append(Drawn(index, colour, style, there))
    return tuple(sorted(done, key=lambda one: one.index))


# What is filled


def _frame(view: View) -> tuple[float, float, float, float]:
    """A little more than the view: the sides of what is filled there do not show."""
    across, up = view.width * 0.02, view.height * 0.02
    return view.x_min - across, view.x_max + across, view.y_min - up, view.y_max + up


def _box(view: View) -> Path:
    left, right, low, high = _frame(view)
    return (left, low), (right, low), (right, high), (left, high)


def _cut(shape: Sequence[Point], line: Straight) -> list[Point]:
    """The part of ``shape`` on the side of ``line`` that is wanted."""
    a, b, c = line
    kept: list[Point] = []
    for p, q in zip(shape, [*shape[1:], *shape[:1]], strict=True):
        here, there = a * p[0] + b * p[1] + c, a * q[0] + b * q[1] + c
        if here >= 0:
            kept.append(p)
        if (here < 0) != (there < 0):
            share = here / (here - there)
            kept.append((p[0] + share * (q[0] - p[0]), p[1] + share * (q[1] - p[1])))
    return kept


def _size(shape: Sequence[Point]) -> float:
    """Its area."""
    turned = [*shape[1:], *shape[:1]]
    return abs(math.fsum(a[0] * b[1] - b[0] * a[1] for a, b in zip(shape, turned, strict=True))) / 2


type Inside = Callable[[float, float], bool]


def _inside(every: Sequence[Side], values: Mapping[str, float]) -> Inside:
    pairs = [(compiled(one.small, values), compiled(one.large, values)) for one in every]

    def inside(x: float, y: float) -> bool:
        return all(small(x, y) < large(x, y) for small, large in pairs)

    return inside


def _between(
    every: Sequence[Side], values: Mapping[str, float], view: View, width: float, height: float,
    up: str,
) -> tuple[Path, ...] | None:  # fmt: skip
    """The region as heights along x, for ``up`` = "y"; as widths along y for "x". None if
    a side is not ``up`` against something of the other letter."""
    along = "x" if up == "y" else "y"
    bounds: list[tuple[bool, Callable[[float], float]]] = []
    gates: list[Callable[[float], bool]] = []
    places: set[float] = set()
    if up == "y":
        start, end, low, high = view.x_min, view.x_max, view.y_min, view.y_max
        pixels, tall = width, height
    else:
        start, end, low, high = view.y_min, view.y_max, view.x_min, view.x_max
        pixels, tall = height, width
    rise = STEEP * (high - low) / tall

    def of(tree: Expr) -> Callable[[float], float]:
        function = compiled(tree, values)
        return (lambda t: function(t, 0.0)) if up == "y" else (lambda t: function(0.0, t))

    for side in every:
        if up not in names(side.small) | names(side.large):
            small, large = of(side.small), of(side.large)
            gates.append(lambda t, a=small, b=large: a(t) < b(t))  # type: ignore[misc]
            line = linear(side.over, values)
            slope = 0.0 if line is None else line[0] if along == "x" else line[1]
            if line is not None and slope:  # a strip may be narrower than a step
                places.add(-line[2] / slope)
            continue
        bound = side.bound(up)
        if bound is None:
            return None
        bounds.append((bound[0], of(bound[1])))
        if linear(bound[1], values) is None:
            # Where the edge is steep, also the places it was drawn through.
            kind = LineKind.CURVE if up == "y" else LineKind.SIDEWAYS
            edge = Read(kind, bound[1])
            at, over = (0, 1) if up == "y" else (1, 0)
            for path in paths(edge, known(edge, values), view, width, height):
                for a, b in pairwise(path):
                    if abs(b[over] - a[over]) > rise:
                        places |= {a[at], b[at]}

    least, most = low - (high - low), high + (high - low)

    def column(t: float) -> tuple[float, float, float] | None:
        if not all(gate(t) for gate in gates):
            return None
        bottom, top = least, most
        for upper, function in bounds:
            v = function(t)
            if v != v:
                return None
            if upper:
                top = min(top, v)
            else:
                bottom = max(bottom, v)
        return (t, top, bottom) if top > bottom else None

    def last(has: tuple[float, float, float], none: float) -> tuple[float, float, float]:
        for _ in range(50):
            middle = (has[0] + none) / 2
            there = column(middle)
            if there is None:
                none = middle
            else:
                has = there
        return has

    count = max(int(pixels / STEP), 8)
    step = (end - start) / count
    marks = sorted(t for t in places if start - step < t < end + 2 * step)
    places = {start + k * step for k in range(-1, count + 2)} | set(marks)
    places |= {(a + b) / 2 for a, b in pairwise(marks)}
    found: list[Path] = []
    part: list[tuple[float, float, float]] = []

    def finish() -> None:
        if len(part) > 1:
            outline = [*((t, top) for t, top, _ in part)]
            outline += [(t, bottom) for t, _, bottom in reversed(part)]
            found.append(tuple(outline if up == "y" else [(v, t) for t, v in outline]))
        part.clear()

    before: float | None = None
    for t in sorted(places):
        here = column(t)
        if here is None:
            if part:
                part.append(last(part[-1], t))
                finish()
        else:
            if not part and before is not None:
                part.append(last(here, before))
            part.append(here)
        before = t
    finish()
    return tuple(found)


def _by_squares(
    every: Sequence[Side], values: Mapping[str, float], view: View, width: float, height: float
) -> tuple[Path, ...]:
    """The outlines of a region of any kind, by marching squares."""
    xs, ys = squares(view, width, height)
    wide, tall = len(xs) - 1, len(ys) - 1
    rows = [-1] * len(ys)  # a bit for each corner of the squares, as ``below`` has them
    for side in every:
        tree = Bin("-", side.small, side.large)
        needed = tuple(sorted((n, values[n]) for n in names(tree) - {"x", "y"}))
        signs = below(tree, needed, view, width, height)
        rows = [row & sign for row, sign in zip(rows, signs, strict=True)]
    if not any(rows):
        return ()
    # The outermost corners, out of sight, count as outside: so each outline closes.
    inner = (1 << wide) - 2
    held = [row & inner if 0 < j < tall else 0 for j, row in enumerate(rows)]
    inside = _inside(every, values)

    def has(i: int, j: int) -> bool:
        return bool(held[j] >> i & 1)

    type Edge = tuple[int, int, int]  # a side of a square: its start and its direction

    def place(edge: Edge) -> Point:
        i, j, upward = edge
        a, b = (i, j), ((i, j + 1) if upward else (i + 1, j))
        if not has(*a):
            a, b = b, a
        here, there = (xs[a[0]], ys[a[1]]), (xs[b[0]], ys[b[1]])
        if rows[b[1]] >> b[0] & 1:  # one of the outermost
            return there
        for _ in range(8):
            middle = ((here[0] + there[0]) / 2, (here[1] + there[1]) / 2)
            if inside(*middle):
                here = middle
            else:
                there = middle
        return here

    links: dict[Edge, list[Edge]] = {}
    for j in range(tall):
        for i in crossed(held[j], held[j + 1], wide):
            a, b, c, d = has(i, j), has(i + 1, j), has(i + 1, j + 1), has(i, j + 1)
            edges: list[Edge] = []
            if a != b:
                edges.append((i, j, 0))
            if b != c:
                edges.append((i + 1, j, 1))
            if d != c:
                edges.append((i, j + 1, 0))
            if a != d:
                edges.append((i, j, 1))
            if len(edges) == 4:
                centre = inside((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2)
                order = (0, 1, 2, 3) if centre == a else (0, 3, 1, 2)
                edges = [edges[k] for k in order]
            for one, other in zip(edges[::2], edges[1::2], strict=True):
                links.setdefault(one, []).append(other)
                links.setdefault(other, []).append(one)
    unit = (width / view.width, height / view.height)

    def sign(x: float, y: float) -> float:
        return 1.0 if inside(x, y) else -1.0

    return tuple(followed(sign, [place(e) for e in chain], unit) for chain in chains(links))


@lru_cache(maxsize=64)
def _filled(
    every: tuple[Side, ...], values: Values, view: View, width: float, height: float
) -> tuple[Path, ...]:
    """The outlines of where all of the sides hold, in and a little around the view."""
    given = dict(values)
    lines = [linear(side.over, given) for side in every]
    if all(line is not None for line in lines):
        shape: list[Point] = list(_box(view))
        for line in lines:
            assert line is not None
            shape = _cut(shape, line) if any(line[:2]) else shape if line[2] > 0 else []
            if not shape:
                return ()
        return (tuple(shape),) if _size(shape) > NOISE * view.width * view.height else ()
    for up in ("y", "x"):
        found = _between(every, given, view, width, height, up)
        if found is not None:
            return found
    return _by_squares(every, given, view, width, height)


@dataclass(frozen=True)
class Region:
    """What to fill for line ``index``; None: for the overlap of them all. ``outlines`` are
    filled by the even-odd rule. ``cuts``: the thin sides where curly brackets cut it."""

    index: int | None
    colour: str
    outlines: tuple[Path, ...]
    cuts: tuple[Path, ...] = ()


def _all_sides(read: GraphRead, regions: Sequence[int]) -> tuple[tuple[Side, ...], Values]:
    every = tuple(side for index in regions for side in sides(read.lines[index]))
    values = {pair for index in regions for pair in known(read.lines[index], read.values)}
    return every, tuple(sorted(values))


def overlap(
    graph: Graph, read: GraphRead, view: View, width: float, height: float
) -> tuple[Path, ...]:
    """The outlines of where all the regions are, from two regions on."""
    regions = shown(graph, read)
    if len(regions) < 2:
        return ()
    return _filled(*_all_sides(read, regions), view, width, height)


def filled(
    graph: Graph, read: GraphRead, view: View, width: float, height: float
) -> tuple[Region, ...]:
    """What is filled in ``view`` on a picture ``width`` by ``height`` pixels: each region,
    and after them their overlap; or the part of the plane that is not in each region."""
    done: list[Region] = []
    for index in shown(graph, read):
        said, colour = read.lines[index], graph.lines[index].colour
        values = known(said, read.values)
        outlines = _filled(sides(said), values, view, width, height)
        cuts = _edges(said, values, view, width, height)[2]
        if graph.unwanted:
            outlines = (_around(outlines, view), *outlines)
        if outlines:
            done.append(Region(index, colour, outlines, cuts))
    if not graph.unwanted and (both := overlap(graph, read, view, width, height)):
        done.append(Region(None, "white", both))
    return tuple(done)


def _around(outlines: Sequence[Path], view: View) -> Path:
    """A box around the view and all of ``outlines``: what is left of it is not wanted."""
    places = [*_box(view), *(p for path in outlines for p in path)]
    xs, ys = [p[0] for p in places], [p[1] for p in places]
    left, right, low, high = min(xs), max(xs), min(ys), max(ys)
    return (left, low), (right, low), (right, high), (left, high)


# Straight edges: the overlap in the whole plane


@dataclass(frozen=True)
class Corner:
    """Where two edges of the overlap meet. ``closed``: the place itself is in it."""

    place: Point
    label: str  # (4, 1), or with a sign before it if it is rounded
    closed: bool


@dataclass(frozen=True)
class _Overlap:
    """``reason``: why it cannot be filled, "" if it can."""

    reason: str = ""
    corners: tuple[Corner, ...] = ()


@lru_cache(maxsize=64)
def _whole(every: tuple[Side, ...], values: Values) -> _Overlap | None:
    """The overlap of regions with straight sides only; None for any other."""
    given = dict(values)
    lines: list[tuple[Straight, bool]] = []
    for side in every:
        line = linear(side.over, given)
        if line is None:
            return None
        length = math.hypot(line[0], line[1])
        if length:
            lines.append((_times(line, 1 / length), side.strict))
        elif line[2] < 0 or (line[2] == 0 and side.strict):
            return _Overlap(NO_OVERLAP)
    if not lines:
        return _Overlap()
    size = max(abs(line[2]) for line, _ in lines) or 1.0

    def margins(p: Point) -> list[float]:
        """How far inside each edge ``p`` is: 0 for a distance that is only rounding."""
        near = NOISE * max(size, abs(p[0]), abs(p[1]))
        found = [a * p[0] + b * p[1] + c for (a, b, c), _ in lines]
        return [0.0 if abs(m) <= near else m for m in found]

    corners: list[Point] = []
    for ((a, b, c), _), ((d, e, f), _) in combinations(lines, 2):
        across = a * e - b * d
        if abs(across) < 1e-12:
            continue
        p = ((b * f - c * e) / across, (c * d - a * f) / across)
        near = 1e-7 * max(size, abs(p[0]), abs(p[1]))
        if min(margins(p)) >= 0 and all(math.dist(p, q) > near for q in corners):
            corners.append(p)
    # Ways it goes on for ever: along an edge, and away from a lone one.
    ways = [(w * -line[1], w * line[0]) for line, _ in lines for w in (1, -1)]
    ways += [line[:2] for line, _ in lines]
    ways = [v for v in ways if all(a * v[0] + b * v[1] >= -1e-12 for (a, b, _), _ in lines)]
    if corners:
        start = (
            math.fsum(p[0] for p in corners) / len(corners),
            math.fsum(p[1] for p in corners) / len(corners),
        )
    else:  # every edge has the same direction: the middle of the strip, if there is one
        (a, b, _), _ = lines[0]
        ends = [(-c * (a * d + b * e), a * d + b * e > 0) for (d, e, c), _ in lines]
        low = max((t for t, above in ends if above), default=None)
        high = min((t for t, above in ends if not above), default=None)
        if any(abs(a * e - b * d) >= 1e-12 for (d, e, _), _ in lines):
            return _Overlap(NO_OVERLAP)  # two directions, and no corner is in all of them
        if low is not None and high is not None:
            at = (low + high) / 2
        else:
            at = low if low is not None else high if high is not None else 0.0
        start = (at * a, at * b)
    far = (
        start[0] + size * math.fsum(v[0] for v in ways),
        start[1] + size * math.fsum(v[1] for v in ways),
    )
    there = margins(far)
    if min(there) < 0 or any(not m and strict for m, (_, strict) in zip(there, lines, strict=True)):
        return _Overlap(NO_OVERLAP)
    if min(there) == 0:
        return _Overlap(ALONG_EDGE if len(corners) != 1 or ways else AT_POINT)
    marked = []
    for p in corners:
        on = [strict for m, (_, strict) in zip(margins(p), lines, strict=True) if not m]
        marked.append(Corner(p, corner_label(p, size), not any(on)))
    return _Overlap(corners=tuple(sorted(marked, key=lambda one: one.place)))


def corner_label(place: Point, size: float) -> str:
    """``(4, 1)``, or ``≈ (1.333, 3.667)`` if one of the two had to be rounded."""
    (x, exact), (y, exact_too) = (short(v, max(abs(v), size)) for v in place)
    label = f"({x}, {y})".replace("-", MINUS)
    return label if exact and exact_too else f"{ABOUT} {label}"


def straight(graph: Graph, read: GraphRead) -> bool:
    """Whether every edge of every region shown is straight."""
    return _whole(*_all_sides(read, shown(graph, read))) is not None


def corners(graph: Graph, read: GraphRead) -> tuple[Corner, ...]:
    """The corners of the overlap, if they are wanted and every edge is straight."""
    regions = shown(graph, read)
    if not graph.corners or len(regions) < 2:
        return ()
    found = _whole(*_all_sides(read, regions))
    return found.corners if found is not None else ()


# In words


def meeting(graph: Graph, read: GraphRead, view: View, width: float, height: float) -> str:
    """What to say about the overlap of the regions; "" where it shows, or for one region."""
    regions = shown(graph, read)
    if len(regions) < 2:
        return ""
    every, values = _all_sides(read, regions)
    exact = _whole(every, values)
    shows = bool(_filled(every, values, view, width, height))
    if exact is not None:
        if exact.reason:
            count = "both regions" if len(regions) == 2 else f"all {len(regions)} regions"
            return exact.reason.format(all=count)
        if any(
            view.x_min < c.place[0] < view.x_max and view.y_min < c.place[1] < view.y_max
            for c in exact.corners
        ):
            pixels = width * height / (view.width * view.height)
            size = sum(_size(one) for one in _filled(every, values, view, width, height))
            return TOO_SMALL if size * pixels < SEEN else ""
        return "" if shows else OUTSIDE
    said = "" if shows else _nearest(every, values, view, width, height)
    if graph.corners:
        said = f"{said}. {NOT_STRAIGHT}" if said else NOT_STRAIGHT
    return said


@lru_cache(maxsize=32)
def _nearest(
    every: tuple[Side, ...], values: Values, view: View, width: float, height: float
) -> str:
    """What is at the place nearest to an overlap, where none is seen: an overlap too small
    to see, a place where the regions touch, or nothing."""
    given = dict(values)
    pairs = [(compiled(one.small, given), compiled(one.large, given)) for one in every]

    def margin(p: Point) -> float:
        found = math.inf
        for small, large in pairs:
            m = large(*p) - small(*p)
            if m != m:
                return -math.inf
            found = min(found, m)
        return found

    count = 40
    across, up = view.width / count, view.height / count
    grid = [
        (view.x_min + across * (i + 0.5), view.y_min + up * (j + 0.5))
        for i in range(count)
        for j in range(count)
    ]

    def highest(f: Callable[[float], float], low: float, high: float) -> tuple[float, float]:
        """Where ``f`` is highest between two places, by golden sections, and how high."""
        a, b = high - GOLDEN * (high - low), low + GOLDEN * (high - low)
        fa, fb = f(a), f(b)
        for _ in range(SECTIONS):
            if fa >= fb:
                high, b, fb = b, a, fa
                a = high - GOLDEN * (high - low)
                fa = f(a)
            else:
                low, a, fa = a, b, fb
                b = low + GOLDEN * (high - low)
                fb = f(b)
        return (a, fa) if fa >= fb else (b, fb)

    best, size = -math.inf, 1.0
    for x0, y0 in sorted(grid, key=margin, reverse=True)[:2]:

        def over(x: float, y: float = y0) -> tuple[float, float]:
            low, high = max(y - 2 * up, view.y_min), min(y + 2 * up, view.y_max)
            return highest(lambda v: margin((x, v)), low, high)

        left, right = max(x0 - 2 * across, view.x_min), min(x0 + 2 * across, view.x_max)
        x, value = highest(lambda u: over(u)[1], left, right)
        if value > best:
            here = (x, over(x)[0])
            best = value
            # Also of the values beside it: where regions touch at (0, 0) all there are 0.
            sizes = [abs(f(*p)) for p in (here, (x0, y0)) for pair in pairs for f in pair]
            size = max(1e-300, *filter(math.isfinite, sizes))
    if best > NOISE * size:
        return TOO_SMALL
    touches = best >= -TOUCHING * size and not any(side.strict for side in every)
    return TOUCH if touches else NONE_SHOWN


def in_words(graph: Graph, read: GraphRead, view: View, width: float, height: float) -> str:
    """The regions for a screen reader: "the regions y < 2x + 1 and x >= 0, which overlap"."""
    regions = shown(graph, read)
    if not regions:
        return ""
    texts = [graph.lines[index].text.strip() for index in regions]
    if len(texts) == 1:
        said = f"the region {texts[0]}"
    else:
        said = f"the regions {', '.join(texts[:-1])} and {texts[-1]}"
        without = replace(graph, corners=False)
        why = meeting(without, read, view, width, height)
        said += ", which overlap" if not why else f". {why}"
        if marked := corners(graph, read):
            labels = [c.label.replace(f"{ABOUT} ", "about ").replace(MINUS, "-") for c in marked]
            said += f", corners {', '.join(labels)}"
    if graph.unwanted:
        said += ", with the part not wanted shaded"
    return said


__all__ = [
    "Corner",
    "Region",
    "Side",
    "corner_label",
    "corners",
    "drawn",
    "edge_style",
    "filled",
    "has_region",
    "in_words",
    "linear",
    "meeting",
    "overlap",
    "shown",
    "sides",
    "solved",
    "straight",
]

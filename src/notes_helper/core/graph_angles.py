"""Radians and degrees in a graph (task 10.8): the numbers on an axis of angles, and a graph
changed from one unit to the other. No Qt.

``Graph.degrees`` says which unit the angles of sin, arctan and so on are in, for the whole
graph. A number typed is in that unit: there is no sign to add.

``angle_ticks`` gives an axis its multiples of pi (``Graph.x_angle``), or in degrees its 30,
45 and 90, and ``angle_label`` how one is written: ``3π/2``, ``270°``.

``in_unit`` changes the unit and keeps the picture: ``sin(x + 30)`` becomes
``sin(x + pi/6)``, and back. It changes each number that is an angle:

- in the brackets of sin and so on, and added to an arctan: ``arctan(x) + 90``
- a part to draw (``{0 < x < 180}``), a point, a region or an upright line, along an axis that
  has an angle on it
- the value and the ends of a slider that is only used for angles: ``sin(x + a)``

An axis has an angle on it where sin takes it (``sin(2x)``) or arctan gives it. Then its ends
change too. In ``sin(pi x)`` it is the pi that is the angle and x is a plain number, so that
becomes ``sin(180x)`` and the axis stays. An x outside sin, as in ``y = x^2``, and ``30°``,
which says its own unit, stay as typed.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Final

from notes_helper.core.graph import (
    GRID_SPACE,
    NUMBER_SPACE,
    Graph,
    GraphLine,
    Limit,
    LineKind,
    Read,
    Ticks,
    View,
    nice,
    read_lines,
    ticks,
)
from notes_helper.core.graph_expr import (
    ARG,
    DEGREE,
    INVERSE_TRIG,
    TRIG,
    Bin,
    Call,
    Expr,
    Neg,
    Num,
    Var,
    constant,
    functions,
    in_degrees,
    names,
    number_text,
    to_text,
)

HALF_TURN: Final = 180.0
AXES: Final = frozenset({"x", "y"})

# The numbers on an axis

_PI_STEPS: Final = (Fraction(1, 12), Fraction(1, 6), Fraction(1, 4), Fraction(1, 2), Fraction(1))
_DEGREE_STEPS: Final = (1, 2, 5, 10, 15, 30, 45, 90, 180, 360)
# The grid lines between two numbers, where half of a step is not the best place.
_BETWEEN: Final[Mapping[Fraction, Fraction]] = {
    Fraction(5): Fraction(1),
    Fraction(15): Fraction(5),
    Fraction(30): Fraction(10),
    Fraction(45): Fraction(15),
}


def _step(least: float, degrees: bool) -> Fraction | None:
    """The first good step of at least ``least``, in degrees or in multiples of pi. None for
    one so small that plain numbers are clearer."""
    steps = [Fraction(step) for step in _DEGREE_STEPS] if degrees else list(_PI_STEPS)
    if least <= float(steps[0]) * (1 - 1e-9) / 2:
        return None
    found = next((step for step in steps if float(step) >= least * (1 - 1e-9)), None)
    return found if found is not None else steps[-1] * round(nice(least / float(steps[-1])))


def _places(step: Fraction, one: float, low: float, high: float) -> tuple[float, ...]:
    """The multiples of ``step`` from ``low`` to ``high``, but 0."""
    wide = float(step) * one
    first, last = math.ceil(low / wide - 1e-9), math.floor(high / wide + 1e-9)
    return tuple(float(k * step) * one for k in range(first, min(last, first + 400) + 1) if k)


def angle_ticks(low: float, high: float, pixels: float, *, degrees: bool) -> Ticks:
    """Where the grid and the numbers of an axis with angles are."""
    one = 1.0 if degrees else math.pi
    unit = pixels / (high - low) * one
    step = _step(NUMBER_SPACE / unit, degrees)
    if step is not None and not _places(step, one, low, high):
        step = _step(NUMBER_SPACE / unit / 2, degrees)  # a small picture: from 180 to 360
    if step is None:
        return ticks(low, high, pixels)
    finer = _BETWEEN.get(step, step / 2) if degrees or step != 5 else Fraction(1)
    if float(finer) * unit < GRID_SPACE * (1 - 1e-9):
        finer = step
    return Ticks(_places(finer, one, low, high), _places(step, one, low, high))


def degrees_apart(low: float, high: float, pixels: float) -> float:
    """How far apart the numbers are on an axis in degrees."""
    least = NUMBER_SPACE / pixels * (high - low)
    step = _step(least, degrees=True)
    return nice(least) if step is None else float(step)


def as_pi(value: float) -> Fraction | None:
    """How many times pi ``value`` is, if that is a fraction a student would write."""
    times = Fraction(value / math.pi).limit_denominator(24)
    near = abs(float(times) * math.pi - value) <= 1e-9 * max(abs(value), 1.0)
    return times if near else None


def angle_label(value: float, *, degrees: bool) -> str:
    """A number on an axis of angles, with a plain minus sign: ``-3π/2``, ``270°``."""
    if degrees:
        return f"{number_text(value)}{DEGREE}"
    times = as_pi(value)
    if times is None or not times:
        return number_text(value)
    top = "" if abs(times.numerator) == 1 else str(abs(times.numerator))
    under = f"/{times.denominator}" if times.denominator > 1 else ""
    return f"{'-' if times < 0 else ''}{top}\u03c0{under}"


def axis_ticks(graph: Graph, axis: str, view: View, pixels: float) -> Ticks:
    """Where the grid and the numbers of ``axis`` (x or y) of ``graph`` are."""
    low, high = (view.x_min, view.x_max) if axis == "x" else (view.y_min, view.y_max)
    if graph.x_angle if axis == "x" else graph.y_angle:
        return angle_ticks(low, high, pixels, degrees=graph.degrees)
    return ticks(low, high, pixels)


def axis_label(graph: Graph, axis: str, value: float) -> str:
    """How the number ``value`` of ``axis`` is written, with a plain minus sign."""
    if graph.x_angle if axis == "x" else graph.y_angle:
        return angle_label(value, degrees=graph.degrees)
    return number_text(value)


def has_angles(read: Read) -> bool:
    """Whether the unit of the graph matters to a line."""
    return any(functions(tree) & _ANGLED for tree in read.typed.trees())


_ANGLED: Final = frozenset({*TRIG, *INVERSE_TRIG, ARG})


# A number in the other unit


def _shortest(value: float, back: float, was: float) -> float:
    """``value`` with as few digits as give ``was`` again when it is turned back."""

    def near(number: float, digits: int) -> float:
        places = digits - 1 - math.floor(math.log10(abs(number)))
        return round(number, max(places, 4) if digits == 6 else places)

    for digits in range(1, 6):
        short = near(value, digits)
        if short and near(short * back, 6) == near(was, 6):
            return short
    return near(value, 6)


def turned(value: float, to_degrees: bool) -> float:
    """An angle in the other unit, with few digits: for a slider."""
    if not value or not math.isfinite(value):
        return value
    there = HALF_TURN / math.pi if to_degrees else math.pi / HALF_TURN
    times = as_pi(value) if to_degrees else None
    if times is not None:
        whole = float(times * 180)
        if round(whole, 4) == whole:
            return whole
    return _shortest(value * there, 1 / there, value)


def _number(value: float, to_degrees: bool) -> Expr:
    """The same as an expression: ``pi/6`` for 30 degrees."""
    if value < 0:
        return Neg(_number(-value, to_degrees))
    if not to_degrees and value:
        times = Fraction(value / HALF_TURN).limit_denominator(180)
        if abs(float(times) * HALF_TURN - value) <= 1e-9 * max(value, 1.0) and times:
            tree: Expr = Var("pi")
            if times.numerator != 1:
                tree = Bin("*", Num(float(times.numerator)), tree)
            return tree if times.denominator == 1 else Bin("/", tree, Num(float(times.denominator)))
    return Num(turned(value, to_degrees))


# What is an angle


@dataclass(frozen=True)
class _Unit:
    """A graph on its way ``to_degrees`` or to radians: ``axes`` (x, y) with an angle on them,
    and the ``letters`` of sliders and values that are angles."""

    to_degrees: bool
    ticked: bool = False  # the x-axis has angles on it in the graph as it is
    axes: frozenset[str] = frozenset()
    letters: frozenset[str] = frozenset()
    plane: bool = False  # a graph of the complex plane, where many numbers are no angle

    def value(self, tree: Expr) -> float:
        """Of an expression without letters, in the unit the graph is in now."""
        return constant(tree if self.to_degrees else in_degrees(tree))

    def whole_turns(self, tree: Expr) -> bool:
        """Whether a number times x is the angle and x is not, as in ``sin(pi x)``."""
        if names(tree):
            return False
        if self.to_degrees:
            return _has_pi(tree)
        value = self.value(tree)
        return not self.ticked and value >= 15 and value % 15 == 0

    def takes(self, tree: Expr, axis: str) -> bool:
        """Whether the angle ``tree`` has ``axis`` in it as an angle: ``2x + 30``."""
        match tree:
            case Var(name):
                return name == axis
            case Neg(arg) | Bin("/", arg, _):
                return self.takes(arg, axis)
            case Bin("+" | "-", left, right):
                return self.takes(left, axis) or self.takes(right, axis)
            case Bin("*", left, right):
                if (axis in names(left)) == (axis in names(right)):
                    return False
                inside, times = (left, right) if axis in names(left) else (right, left)
                return not self.whole_turns(times) and self.takes(inside, axis)
            case _:
                return False

    def is_angle(self, tree: Expr) -> bool:
        """Whether ``tree`` is an angle by itself: an arctan, or a letter that is one."""
        match tree:
            case Var(name):
                return name in self.axes or name in self.letters
            case Neg(arg) | Bin("/", arg, _):
                return self.is_angle(arg)
            case Bin("+" | "-", left, right):
                return self.is_angle(left) or self.is_angle(right)
            case Bin("*", left, right):
                return self.is_angle(left) != self.is_angle(right)
            case Call(name, _):
                return name in INVERSE_TRIG or name in (DEGREE, ARG)
            case _:
                return False

    # Changing it

    def plain(self, tree: Expr) -> Expr:
        """``tree``, which is no angle itself, with the angles in it changed."""
        match tree:
            case Neg(arg):
                return Neg(self.plain(arg))
            case Bin(op, left, right):
                return Bin(op, self.plain(left), self.plain(right))
            case Call(name, (arg,)) if name in TRIG:
                return Call(name, (self.angle(arg),))
            case Call(name, args) if name != DEGREE:
                return Call(name, tuple(map(self.plain, args)))
            case _:
                return tree

    def angle(self, tree: Expr) -> Expr:
        """``tree``, an angle, in the other unit."""
        if not names(tree) and not self._in_parts(tree):
            value = self.value(tree)
            return _number(value, self.to_degrees) if math.isfinite(value) else tree
        if (inside := _turned_back(tree, self.to_degrees)) is not None:
            return self.plain(inside)
        match tree:
            case Neg(arg):
                return Neg(self.angle(arg))
            case Bin("+" | "-" as op, left, right):
                return Bin(op, self.angle(left), self.angle(right))
            case Bin("/", left, right):
                return Bin("/", self.angle(left), self.plain(right))
            case Bin("*", left, right):
                return self._product(left, right)
            case _ if self.is_angle(tree) or names(tree) & self.axes:
                return self.plain(tree)
            case _:
                return _turned(self.plain(tree), self.to_degrees)

    def _in_parts(self, tree: Expr) -> bool:
        """Whether an angle without letters is changed bit by bit: ``90 + 30``, ``2*30°``."""
        plain = functions(tree)
        sum_of = isinstance(tree, Bin) and tree.op in "+-"
        return sum_of or DEGREE in plain or bool(plain & INVERSE_TRIG.keys())

    def _product(self, left: Expr, right: Expr) -> Expr:
        if self.is_angle(left) != self.is_angle(right):
            if self.is_angle(left):
                return Bin("*", self.angle(left), self.plain(right))
            return Bin("*", self.plain(left), self.angle(right))
        if self.is_angle(left):
            return Bin("*", self.plain(left), self.plain(right))  # x times x: as typed
        for number, other, first in ((left, right, True), (right, left, False)):
            if self._has_number(number):
                new, kept = self.angle(number), self.plain(other)
                return Bin("*", new, kept) if first else Bin("*", kept, new)
        both = Bin("*", self.plain(left), self.plain(right))
        return both if names(both) & self.axes else _turned(both, self.to_degrees)

    def _has_number(self, tree: Expr) -> bool:
        """Whether there is a number in the product ``tree`` that can be the angle."""
        match tree:
            case Bin("*", left, right):
                return self._has_number(left) or self._has_number(right)
            case Bin("/", left, _):
                return self._has_number(left)
            case _:
                return not names(tree)

    # A whole line

    def line(self, said: Read) -> Read:
        """A line in the other unit."""
        tree, kind = said.tree, said.kind
        new = said.changed(self.plain)
        if tree is not None:
            angle = (
                (kind is LineKind.CURVE and self._on("y", tree))
                or (kind is LineKind.SIDEWAYS and self._on("x", tree))
                or (kind in _GIVEN and (said.name in self.letters or self.gives(tree)))
            )
            new = replace(new, tree=self.angle(tree) if angle else self.plain(tree))
        xs, ys = (self.angle if axis in self.axes else self.plain for axis in "xy")
        points = tuple((xs(x), ys(y)) for x, y in said.points)
        region = self.limit(said.region) if said.region is not None else None
        limits = tuple(map(self.limit, said.limits))
        new = replace(new, points=points, limits=limits, region=region)
        if said.sides is not None and any(map(self.argued, said.sides)):  # arg(z) = pi/4
            pair = (self.angle(said.sides[0]), self.angle(said.sides[1]))
            new = replace(new, tree=Bin("-", *pair), sides=pair)
        return new

    def gives(self, tree: Expr) -> bool:
        """Whether a letter with the value ``tree`` is an angle because of it."""
        return self.is_angle(tree)

    def argued(self, tree: Expr) -> bool:
        """Whether ``tree`` is the argument of a complex number: ``arg(z - 1)``."""
        return ARG in functions(tree) and self.is_angle(tree)

    def _on(self, axis: str, tree: Expr) -> bool:
        """Whether ``tree``, a place on ``axis``, is an angle."""
        return axis in self.axes and (self.is_angle(tree) or not names(tree) & AXES)

    def limit(self, limit: Limit) -> Limit:
        """``0 < x < 180``: an angle on each side of an axis with angles."""
        beside = any(isinstance(part, Var) and part.name in self.axes for part in limit.parts)
        beside = beside or any(map(self.argued, limit.parts))
        change = self.angle if beside else self.plain
        return replace(limit, parts=tuple(map(change, limit.parts)))


_GIVEN: Final = (LineKind.SLIDER, LineKind.VALUE)


def _turned(tree: Expr, to_degrees: bool) -> Expr:
    """What has no number to change, such as ``x^2``, with the change written out."""
    if to_degrees:
        return Bin("/", Bin("*", Num(HALF_TURN), tree), Var("pi"))
    return Bin("/", Bin("*", Var("pi"), tree), Num(HALF_TURN))


def _turned_back(tree: Expr, to_degrees: bool) -> Expr | None:
    """``tree`` without the change ``_turned`` wrote when the unit was changed before."""
    match tree:
        case Bin("/", Bin("*", _, inside), _) if tree == _turned(inside, not to_degrees):
            return inside
    return None


def _has_pi(tree: Expr) -> bool:
    return "pi" in re.findall(r"[a-z]+", to_text(tree))


def _angles_in(tree: Expr) -> Iterator[Expr]:
    """What is in the brackets of every sin, cos and so on."""
    if isinstance(tree, Call) and tree.name in TRIG:
        yield tree.args[0]
    match tree:
        case Neg(arg):
            yield from _angles_in(arg)
        case Bin(_, left, right):
            yield from _angles_in(left)
            yield from _angles_in(right)
        case Call(_, args):
            for arg in args:
                yield from _angles_in(arg)


def _axes(reads: tuple[Read, ...], unit: _Unit) -> frozenset[str]:
    """The axes with an angle on them."""
    found: set[str] = set()
    for said in reads:
        if not said.drawn():
            continue
        inside = [angle for tree in said.trees() for angle in _angles_in(tree)]
        found |= {axis for axis in AXES if any(unit.takes(angle, axis) for angle in inside)}
        gives = said.tree is not None and unit.is_angle(said.tree)
        if gives and said.kind in (LineKind.CURVE, LineKind.SIDEWAYS):
            found.add("y" if said.kind is LineKind.CURVE else "x")
        if said.region is not None and any(map(unit.is_angle, said.region.parts)):
            found |= {part.name for part in said.region.parts if isinstance(part, Var)} & AXES
    return frozenset(found)


_MARK: Final = "#"  # a letter while it is looked for


def _letters(reads: tuple[Read, ...], unit: _Unit) -> frozenset[str]:
    """The sliders and values that are only used as angles."""
    given = {said.name for said in reads if said.kind in _GIVEN}
    found = {name for name in given if any(name in said.uses() for said in reads)}
    while True:
        trial = replace(unit, letters=frozenset(found))
        wrong = {name for name in found if not _only_angle(name, reads, trial)}
        if not wrong:
            return trial.letters
        found -= wrong


@dataclass(frozen=True)
class _Look(_Unit):
    """The unit, leaving a mark where the letter ``name`` is not an angle."""

    name: str = ""

    def plain(self, tree: Expr) -> Expr:
        return Var(_MARK) if tree == Var(self.name) else super().plain(tree)

    def angle(self, tree: Expr) -> Expr:
        return tree if tree == Var(self.name) else super().angle(tree)

    def gives(self, tree: Expr) -> bool:
        # In ``d = 2c`` with no angle for d, c is not one just because it is being tried.
        others = self.letters - {self.name} if self.plane else self.letters
        return replace(self, letters=others).is_angle(tree)


def _only_angle(name: str, reads: tuple[Read, ...], unit: _Unit) -> bool:
    look = _Look(unit.to_degrees, unit.ticked, unit.axes, unit.letters, unit.plane, name)
    return not any(_MARK in look.line(said).uses() for said in reads)


# A graph in the other unit


def _text(line: GraphLine, said: Read) -> str:
    """The line ``said`` as typed."""
    tree = to_text(said.tree) if said.tree is not None else ""
    match said.kind:
        case LineKind.CURVE | LineKind.BARS:
            before, equals, _ = line.text.partition("{")[0].partition("=")
            text = f"{before.strip() if said.name else 'y'} = {tree}" if equals else tree
        case LineKind.SIDEWAYS:
            text = f"x = {tree}"
        case LineKind.SLIDER | LineKind.VALUE | LineKind.NUMBER:
            text = f"{said.name} = {tree}" if said.name else tree
        case LineKind.EQUATION if said.sides is not None:
            text = " = ".join(map(to_text, said.sides))
        case LineKind.REGION if said.region is not None:
            text = _signed(said.region)
        case LineKind.POINTS:
            text = ", ".join(f"({to_text(x)}, {to_text(y)})" for x, y in said.points)
        case _:
            return line.text
    return " ".join([text, *(f"{{{_signed(limit)}}}" for limit in said.limits)])


def _signed(limit: Limit) -> str:
    text = to_text(limit.parts[0])
    for sign, part in zip(limit.signs, limit.parts[1:], strict=True):
        text += f" {sign} {to_text(part)}"
    return text


def _view(view: View, axes: frozenset[str], to_degrees: bool) -> View:
    """The same part of the plane, with the ends of ``axes`` in the other unit."""
    if not axes:
        return view
    if view.equal and axes != AXES:
        view = view.fitted(4, 3)  # the shape it has once a unit is no longer as long both ways
    by = HALF_TURN / math.pi if to_degrees else math.pi / HALF_TURN

    def scaled(one: View, by: float) -> View:
        across, up = (by if axis in axes else 1.0 for axis in "xy")
        return View(one.x_min * across, one.x_max * across, one.y_min * up, one.y_max * up)

    new = scaled(view, by)
    if not new.usable():
        return view
    # As few digits as bring the same ends back: 8, but 6.28319 for 360.
    for finer in range(3):
        if scaled(new.tidy(finer), 1 / by).tidy() == view.tidy():
            return new.tidy(finer)
    return new.tidy(3)


def usual_view(graph: Graph) -> View:
    """The view around 0 that a new graph has, in the unit of ``graph``."""
    graph = graph.as_drawn()
    ticked = frozenset(axis for axis, on in (("x", graph.x_angle), ("y", graph.y_angle)) if on)
    return _view(View(), ticked, True) if graph.degrees else View()


def in_unit(graph: Graph, degrees: bool) -> Graph:
    """``graph`` with its angles in degrees or in radians, and the same picture."""
    if graph.degrees == degrees:
        return graph
    # What each line says with its angles not yet in a unit: ``sin``, never ``sin°``.
    reads = tuple(read_lines(replace(graph, degrees=False)))
    unit = _Unit(degrees, ticked=graph.x_angle, plane=graph.complex)
    if not graph.complex:  # Re and Im are never angles
        unit = replace(unit, axes=_axes(reads, unit))
    unit = replace(unit, letters=_letters(reads, unit))
    lines: list[GraphLine] = []
    for line, said in zip(graph.lines, reads, strict=True):
        new = unit.line(said)
        if new != said or (said.kind is LineKind.SLIDER and said.name in unit.letters):
            line = _changed(line, said, new, unit)
        lines.append(line)
    empty = not any(said.drawn() for said in reads)
    axes = frozenset({"x"}) if empty and not graph.complex else unit.axes
    graph = replace(graph, lines=tuple(lines), view=_view(graph.view, axes, degrees))
    if degrees:  # going back keeps the ticks, now as multiples of pi
        graph = replace(
            graph, x_angle=graph.x_angle or "x" in axes, y_angle=graph.y_angle or "y" in axes
        )
    return replace(graph, degrees=degrees)


def _changed(line: GraphLine, said: Read, new: Read, unit: _Unit) -> GraphLine:
    if said.kind is not LineKind.SLIDER:
        return replace(line, text=_text(line, new))
    # A slider keeps its number: with pi in it, it would have nothing to slide.
    assert said.tree is not None
    value = turned(constant(said.tree), unit.to_degrees)
    low, high = (turned(end, unit.to_degrees) for end in (line.low, line.high))
    return replace(line, text=f"{said.name} = {number_text(value)}", low=low, high=high)


__all__ = [
    "angle_label",
    "angle_ticks",
    "as_pi",
    "axis_label",
    "axis_ticks",
    "degrees_apart",
    "has_angles",
    "in_unit",
    "turned",
    "usual_view",
]

"""The lines of the complex plane that have a shape of their own (task 10.9): a circle, a
straight line, a half-line and an arc. No Qt, and nothing of a graph.

``outline`` gives the part of one that is in a box, with enough places that it looks round.
It is exact, where looking for the places with marching squares would only come close.
"""

from __future__ import annotations

import cmath
import math
from dataclasses import dataclass
from itertools import pairwise
from typing import Final

type Point = tuple[float, float]
type Path = tuple[Point, ...]
type Box = tuple[float, float, float, float]  # left, right, low, high

TURN: Final = 2 * math.pi
ROUND: Final = 2e-4  # of the box: how far a curve may be from the straight lines drawn for it
PARTS: Final = 240  # of a straight line, where only some of it is wanted


@dataclass(frozen=True)
class Circle:
    centre: complex
    radius: float


@dataclass(frozen=True)
class Straight:
    """``a x + b y + c = 0``."""

    a: float
    b: float
    c: float


@dataclass(frozen=True)
class Ray:
    """A half-line from ``start``, in the direction ``angle`` (radians). ``cut``: the
    direction in which the argument goes from pi to -pi, as an edge of a region; ``closed``:
    whether that edge is in the region."""

    start: complex
    angle: float
    cut: float | None = None
    closed: bool = False


@dataclass(frozen=True)
class Arc:
    """Where ``(z - start) / (z - end)`` has the argument ``angle``: an arc from one to the
    other, without them. For pi it is the straight line between them, for 0 what is left of
    that line on both sides."""

    start: complex
    end: complex
    angle: float


type Shape = Circle | Straight | Ray | Arc


def wrapped(angle: float) -> float:
    """``angle`` above -pi and at most pi. One that is pi but for rounding is pi."""
    angle = math.remainder(angle, TURN)
    return math.pi if abs(abs(angle) - math.pi) < 1e-12 else angle


def circle_of(arc: Arc) -> tuple[Circle, float, float]:
    """The circle ``arc`` is on, the direction of its start from the middle, and how far it
    turns from there. Only for an angle that is not 0 or pi."""
    middle, half = (arc.start + arc.end) / 2, (arc.start - arc.end) / 2
    centre = middle + half * 1j / math.tan(arc.angle)
    way = math.copysign(1, arc.angle)
    sweep = way * (TURN - 2 * abs(arc.angle))
    circle = Circle(centre, abs(half / math.sin(arc.angle)))
    return circle, cmath.phase(arc.start - centre), sweep


def outline(shape: Shape, box: Box, *, parts: int = 1) -> tuple[Path, ...]:
    """Where ``shape`` is in ``box``. ``parts``: how many a straight line is made of."""
    match shape:
        case Circle(centre, radius):
            return _round(centre, radius, 0.0, TURN, box)
        case Straight(a, b, c):
            size = a * a + b * b
            foot, along = complex(-a * c / size, -b * c / size), complex(-b, a)
            return _along(foot, along, -math.inf, math.inf, box, parts)
        case Ray(start, angle):
            return _along(start, direction(angle), 0.0, math.inf, box, parts)
        case Arc(start, end, angle):
            if abs(angle) == math.pi:
                return _along(start, end - start, 0.0, 1.0, box, parts)
            if angle == 0:
                away = _along(start, start - end, 0.0, math.inf, box, parts)
                return away + _along(end, end - start, 0.0, math.inf, box, parts)
            circle, first, sweep = circle_of(shape)
            return _round(circle.centre, circle.radius, first, sweep, box)


def direction(angle: float) -> complex:
    """One step in the direction ``angle``, exactly along an axis where it is along one."""
    step = cmath.rect(1.0, angle)
    return complex(*(0.0 if abs(v) < 1e-15 else v for v in (step.real, step.imag)))


def _along(
    start: complex, step: complex, low: float, high: float, box: Box, parts: int
) -> tuple[Path, ...]:
    """The places ``start + t step`` in ``box``, for t from ``low`` to ``high``."""
    left, right, bottom, top = box
    sides = ((start.real, step.real, left, right), (start.imag, step.imag, bottom, top))
    for at, by, least, most in sides:
        if by == 0:
            if not least <= at <= most:
                return ()
            continue
        ends = sorted(((least - at) / by, (most - at) / by))
        low, high = max(low, ends[0]), min(high, ends[1])
    if not low < high or not math.isfinite(high - low):
        return ()
    places = [start + step * (low + (high - low) * k / parts) for k in range(parts + 1)]
    return (tuple((p.real, p.imag) for p in places),)


def _round(
    centre: complex, radius: float, first: float, sweep: float, box: Box
) -> tuple[Path, ...]:
    """The places ``radius`` from ``centre``, from the direction ``first`` on."""
    if not radius > 0:
        return ()
    left, right, low, high = box
    size = max(right - left, high - low)
    away = max(left - centre.real, centre.real - right, low - centre.imag, centre.imag - high)
    if away > radius:
        return ()
    step = 2 * math.acos(max(1 - ROUND * size / radius, 0.0)) if radius > ROUND * size else 1.0
    way = math.copysign(1, sweep)
    turns = {0.0, abs(sweep)}
    across = [(side - centre.real, 0.0) for side in (left, right)]
    up = [(side - centre.imag, math.pi / 2) for side in (low, high)]
    for at, middle in (*across, *up):
        if abs(at) < radius:  # where it goes through this side of the box
            turned = math.acos(at / radius)
            turns |= {(way * (middle + k * turned - first)) % TURN for k in (1, -1)}
    marks = sorted(t for t in turns if t <= abs(sweep))

    def place(turn: float) -> Point:
        p = centre + cmath.rect(radius, first + way * turn)
        return p.real, p.imag

    found: list[list[Point]] = []
    before = -1.0  # where the last part ended
    for a, b in pairwise(marks):
        x, y = place((a + b) / 2)
        if not (left <= x <= right and low <= y <= high):
            continue
        count = max(math.ceil((b - a) / step), 1)
        places = [place(a + (b - a) * k / count) for k in range(count + 1)]
        if before == a:
            found[-1] += places[1:]
        else:
            found.append(places)
        before = b
    return tuple(map(tuple, found))


__all__ = [
    "PARTS",
    "Arc",
    "Box",
    "Circle",
    "Path",
    "Point",
    "Ray",
    "Shape",
    "Straight",
    "circle_of",
    "direction",
    "outline",
    "wrapped",
]

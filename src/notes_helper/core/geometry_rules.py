"""How a point of a geometry diagram is made from others (task 10.5): a midpoint, where two lines
meet, where a tangent touches. Must not import Qt, nor ``core.geometry``, which builds on it.

A ``Rule`` names the points it comes from and never a place: ``place`` works that out, or says
``Why`` there is none now. A line counts as endless, so a place can be past the ends that are
drawn. The words are here too: for the list, the settings and what a drag of such a point says.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Final

Place = tuple[float, float]

FURTHEST: Final = 1000.0  # how far from 0 a point can be
ARM: Final = 0.8  # an arm of a perpendicular bisector, in halves of its line
ON_EDGE: Final = 2e-3  # this near a circle, a point is on it: places have three digits
_SAME: Final = 1e-9


class Made(StrEnum):
    """What a point is made as, and the construction that makes it. The value is stored."""

    MIDPOINT = "midpoint"  # of A, B
    FOOT = "foot"  # from P on the line A, B
    PARALLEL = "parallel"  # an end of the line through P, as long as A, B
    BISECTOR = "bisector"  # an end of the perpendicular bisector of A, B
    ANGLE = "angle"  # where the bisector at V of A, V, B meets the line A, B
    TANGENT = "tangent"  # where a tangent from P touches the circle at O
    MEET = "meet"  # of the lines A, B and C, D


COUNTS: Final = {
    Made.MIDPOINT: 2,
    Made.FOOT: 3,
    Made.PARALLEL: 3,
    Made.BISECTOR: 2,
    Made.ANGLE: 3,
    Made.TANGENT: 2,
    Made.MEET: 4,
}


@dataclass(frozen=True)
class Rule:
    kind: Made
    of: tuple[str, ...]  # the names of the points it comes from
    end: int = 1  # which of two: 1, or -1 for the other end or the other tangent
    circle: int = -1  # for a tangent: which shape of the diagram is its circle

    def is_sound(self) -> bool:
        """The right number of points, and none of its lines folded onto one."""
        of = self.of
        if len(of) != COUNTS[self.kind] or self.end not in (1, -1):
            return False
        if self.kind is Made.MEET:
            return of[0] != of[1] and of[2] != of[3] and set(of[:2]) != set(of[2:])
        return len(set(of)) == len(of)

    def is_same(self, other: Rule | None) -> bool:
        """Whether ``other`` is always in the same place, whichever way its lines were given."""
        return other is not None and _key(self) == _key(other)

    def renamed(self, new: Callable[[str], str]) -> Rule:
        return replace(self, of=tuple(map(new, self.of)))


def _key(rule: Rule) -> object:
    of, pair = rule.of, frozenset[str]
    match rule.kind:
        case Made.MIDPOINT:
            return rule.kind, pair(of)
        case Made.FOOT:
            return rule.kind, of[0], pair(of[1:])
        case Made.ANGLE:
            return rule.kind, of[1], pair(of)
        case Made.MEET:
            return rule.kind, frozenset((pair(of[:2]), pair(of[2:])))
        case Made.PARALLEL | Made.BISECTOR if of[-2] > of[-1]:  # turned round, its ends swap
            return rule.kind, of[:-2], of[-1], of[-2], -rule.end, rule.circle
    return rule.kind, of[:-2], *of[-2:], rule.end, rule.circle


class Why(StrEnum):
    """Why a point has no place now."""

    PARALLEL = "parallel"
    FAR = "far"
    INSIDE = "inside"
    EDGE = "edge"
    ONE_PLACE = "one place"
    STRAIGHT = "straight"


def place(rule: Rule, at: Sequence[Place], radius: float = 0.0) -> Place | Why:
    """Where ``rule`` puts its point, with the points it comes from ``at`` those places.
    ``radius``: of the circle of a tangent."""
    found = _place(rule, at, radius)
    if isinstance(found, Why):
        return found
    return Why.FAR if max(abs(found[0]), abs(found[1])) > FURTHEST else found


def _place(rule: Rule, at: Sequence[Place], radius: float) -> Place | Why:
    match rule.kind:
        case Made.MIDPOINT:
            return _between(at[0], at[1], 0.5)
        case Made.TANGENT:
            return _touch(at[0], at[1], radius, rule.end)
        case Made.MEET:
            return _meet(at[0], at[1], at[2], at[3])
        case Made.ANGLE:
            return _bisect(*at)
    a, b = at[-2:]
    x, y = b[0] - a[0], b[1] - a[1]
    size = x * x + y * y
    if size < _SAME:
        return Why.ONE_PLACE
    if rule.kind is Made.BISECTOR:
        middle, arm = _between(a, b, 0.5), ARM / 2 * rule.end
        return middle[0] - y * arm, middle[1] + x * arm
    start = at[0]
    if rule.kind is Made.PARALLEL:
        return start[0] + x / 2 * rule.end, start[1] + y / 2 * rule.end
    return _between(a, b, ((start[0] - a[0]) * x + (start[1] - a[1]) * y) / size)


def _between(a: Place, b: Place, share: float) -> Place:
    return a[0] + share * (b[0] - a[0]), a[1] + share * (b[1] - a[1])


def _bisect(a: Place, corner: Place, b: Place) -> Place | Why:
    """It cuts the line between the two in the share of their distances from the corner."""
    first, second = math.dist(corner, a), math.dist(corner, b)
    if min(first, second) < _SAME:
        return Why.ONE_PLACE
    found = _between(a, b, first / (first + second))
    return Why.STRAIGHT if math.dist(found, corner) < 1e-6 * (first + second) else found


def _touch(start: Place, centre: Place, radius: float, end: int) -> Place | Why:
    far = math.dist(start, centre)
    if far <= radius + ON_EDGE:
        return Why.EDGE if far >= radius - ON_EDGE else Why.INSIDE
    x, y = (start[0] - centre[0]) / far, (start[1] - centre[1]) / far
    along = radius * radius / far
    aside = radius * math.sqrt(1 - (radius / far) ** 2) * end
    return centre[0] + along * x + aside * y, centre[1] + along * y - aside * x


def _meet(a: Place, b: Place, c: Place, d: Place) -> Place | Why:
    x, y, u, v = b[0] - a[0], b[1] - a[1], d[0] - c[0], d[1] - c[1]
    sizes = math.hypot(x, y) * math.hypot(u, v)
    if sizes < _SAME:
        return Why.ONE_PLACE
    across = x * v - y * u
    if abs(across) < 1e-9 * sizes:
        return Why.PARALLEL
    return _between(a, b, ((c[0] - a[0]) * v - (c[1] - a[1]) * u) / across)


# In words. ``said``: what each point it comes from is called


def together(words: Sequence[str]) -> str:
    """``AB``, or ``A1 B`` when a name is longer than a letter."""
    return ("" if all(len(w) == 1 for w in words) else " ").join(words)


def listing(words: Sequence[str], last: str = "or") -> str:
    """``A, B or C``."""
    some = list(dict.fromkeys(words))
    return f" {last} ".join((", ".join(some[:-1]), some[-1])) if len(some) > 1 else some[0]


def note(rule: Rule, said: Sequence[str]) -> str:
    """Beside its name in the list, where there is little room."""
    line = together(said[-2:])
    match rule.kind:
        case Made.MIDPOINT:
            return f"midpoint of {line}"
        case Made.FOOT:
            return f"on {line}, from {said[0]}"
        case Made.PARALLEL:
            return f"parallel to {line}"
        case Made.BISECTOR:
            return f"bisects {line}"
        case Made.ANGLE:
            return f"bisects {together(said)}"
        case Made.TANGENT:
            return f"tangent from {said[0]}"
        case Made.MEET:
            return f"on {together(said[:2])} and {line}"


def words(rule: Rule, said: Sequence[str]) -> str:
    """What the point is, after "M is"."""
    line = together(said[-2:])
    match rule.kind:
        case Made.MIDPOINT:
            return f"the midpoint of {line}"
        case Made.FOOT:
            return f"where the perpendicular from {said[0]} meets {line}"
        case Made.PARALLEL:
            return f"an end of the parallel to {line} through {said[0]}"
        case Made.BISECTOR:
            return f"an end of the perpendicular bisector of {line}"
        case Made.ANGLE:
            other = together((said[0], said[2]))
            return f"where the bisector of angle {together(said)} meets {other}"
        case Made.TANGENT:
            return f"where a tangent from {said[0]} touches the circle at {said[1]}"
        case Made.MEET:
            return f"where {together(said[:2])} and {line} meet"


def reason(rule: Rule, why: Why, said: Sequence[str]) -> str:
    """Why there is no such place now."""
    line = together(said[-2:])
    match why:
        case Why.PARALLEL:
            return f"{together(said[:2])} and {line} are parallel, so they do not meet"
        case Why.FAR if rule.kind is Made.MEET:
            return f"{together(said[:2])} and {line} meet too far away"
        case Why.FAR:
            return "It would be too far away"
        case Why.INSIDE:
            return f"{said[0]} is inside the circle, so it has no tangent"
        case Why.EDGE:
            return f"{said[0]} is on the circle, and tangents start outside it"
        case Why.STRAIGHT:
            return f"{said[0]}, {said[1]} and {said[2]} are in one line, so there is no corner"
        case Why.ONE_PLACE:
            return "Two of the points it comes from are in one place"

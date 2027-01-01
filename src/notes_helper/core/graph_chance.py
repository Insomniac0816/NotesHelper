"""Distributions in the graph sketcher (task 10.4): their bars, the probability of a part,
and adding one with its sliders. No Qt.

A distribution alone in its line is drawn whole. With a part, such as ``{2 <= x <= 5}``,
``chance`` is the probability of it: for bars the sum of those in the part, so ``<`` and
``<=`` differ, for a curve the area. ``label`` puts it in words. The normal curve is older:
its part cuts it, and its area is a shade's (``graph_shade``).
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from functools import lru_cache
from typing import Final

from notes_helper.core import graph_stats
from notes_helper.core.graph import (
    Graph,
    GraphLine,
    GraphRead,
    LineKind,
    Read,
    View,
    known,
    read_line,
    value_fault,
)
from notes_helper.core.graph_expr import Var, constant, names, normalise, to_text
from notes_helper.core.graph_fit import ABOUT, MINUS, Piece, Pieces, short

type Values = tuple[tuple[str, float], ...]

EXAMPLE: Final = "{0 < x < 3}"


# The limits of a part


class NoValueError(Exception):
    """Its text says why a part has no number."""


@dataclass(frozen=True)
class Bounds:
    """The least and the greatest x of a part, and whether each is left out (``<``)."""

    low: float = -math.inf
    high: float = math.inf
    above: bool = False
    below: bool = False


def bounds(reads: Sequence[Read], values: Mapping[str, float]) -> Bounds:
    """What the limits of every line allow together."""
    found = Bounds()
    x = Var("x")
    for left, sign, right in (p for read in reads for limit in read.limits for p in limit.pairs()):
        if left == x and not names(right) & {"x", "y"}:
            end, up = constant(right, values), sign[0] == "<"
        elif right == x and not names(left) & {"x", "y"}:
            end, up = constant(left, values), sign[0] == ">"
        else:
            end, up = math.nan, False
        if not math.isfinite(end):
            raise NoValueError(f"the limits must be numbers for x, such as {EXAMPLE}")
        strict = len(sign) == 1
        if up and (end, not strict) < (found.high, not found.below):
            found = replace(found, high=end, below=strict)
        elif not up and (end, strict) > (found.low, found.above):
            found = replace(found, low=end, above=strict)
    return found


# The probability


@dataclass(frozen=True)
class Chance:
    """The probability of a part, or ``reason``: why it has none. ``low`` and ``high``: its
    ends, for bars the first and the last of them."""

    number: float = math.nan
    reason: str = ""
    low: float = -math.inf
    high: float = math.inf


def _first(low: float, left_out: bool) -> float:
    """The first whole number of a part that starts at ``low``."""
    if math.isinf(low):
        return low
    if graph_stats.whole(low):
        return float(round(low) + left_out)
    return float(math.ceil(low))


@lru_cache(maxsize=128)
def _chance(read: Read, values: Values) -> Chance:
    given = dict(values)
    tree = read.distribution
    assert tree is not None
    try:
        part = bounds([read], given)
    except NoValueError as why:
        return Chance(reason=str(why))
    low, high = part.low, part.high
    if low > high or (low == high and (part.above or part.below)):
        return Chance(reason="nothing is between the limits")
    if read.kind is LineKind.BARS:
        low, high = _first(low, part.above), -_first(-high, part.below)
    numbers = [constant(arg, given) for arg in tree.args[1:]]
    return Chance(graph_stats.between(tree.name, numbers, low, high), "", low, high)


def chance(line: GraphLine, read: Read, values: Mapping[str, float]) -> Chance | None:
    """The probability of the part of a line, or why it has none. None: the line is no
    distribution, has no part, or is not drawn."""
    if line.hidden or not read.limits or read.distribution is None or value_fault(read, values):
        return None
    return _chance(read, known(read, values))


SMALL: Final = 1e-6  # under this, and this close to 1, no digits are shown
LONG: Final = 40  # characters in the brackets of P(...)
_LETTER: Final = re.compile(r"[^\W\d_]")
_BELOW: Final = str.maketrans(
    "0123456789", "\u2080\u2081\u2082\u2083\u2084\u2085\u2086\u2087\u2088\u2089"
)


def _number(value: float) -> str:
    """``= 0.65625``, ``≈ 0.2461``; and never 0 or 1 by rounding."""
    if 0 < value < SMALL:
        return "< 0.000001"
    if 1 - SMALL < value < 1:
        return "> 0.999999"
    number, exact = short(value, value)
    if number == "1" and value != 1:
        number, exact = f"{value:.6f}", False
    return f"{'=' if exact else ABOUT} {number}"


def label(read: Read, found: Chance) -> Pieces:
    """``P(4 ≤ x ≤ 6) = 0.65625``."""
    spelt = {"<": "<", ">": ">", "<=": "\u2264", ">=": "\u2265"}
    parts: list[str] = []
    for limit in read.limits:
        said = to_text(limit.parts[0])
        for sign, part in zip(limit.signs, limit.parts[1:], strict=True):
            said += f" {spelt[sign]} {to_text(part)}"
        parts.append(said)
    inside = re.sub(r"_(\d+)", lambda m: m[1].translate(_BELOW), ", ".join(parts))
    inside = inside.replace("-", MINUS)
    number = f" {_number(found.number)}"
    if len(inside) > LONG:
        return Piece("P", True), Piece(number)
    pieces = [Piece("P", True), Piece("(")]
    at = 0
    for match in _LETTER.finditer(inside):
        if match.start() > at:
            pieces.append(Piece(inside[at : match.start()]))
        pieces.append(Piece(match[0], True))
        at = match.end()
    return *pieces, Piece(f"{inside[at:]}){number}")


def shown(graph: Graph, read: GraphRead, index: int) -> Pieces:
    """What stands on the plane and under line ``index`` about its part; empty for nothing."""
    line, said = graph.lines[index], read.lines[index]
    found = chance(line, said, read.values) if line.number else None
    return label(said, found) if found is not None and not found.reason else ()


def in_words(line: GraphLine, read: Read, values: Mapping[str, float]) -> str:
    """The line for a screen reader: "bars of binomial(10, 0.5), probability of 4 <= x <= 6
    0.65625"."""
    tree = read.distribution
    assert tree is not None
    name = f"{'bars of ' if read.kind is LineKind.BARS else ''}{to_text(tree)}"
    found = chance(line, read, values)
    if found is None or found.reason or not line.number:
        return name
    inside = normalise(line.text).partition("{")[2].rpartition("}")[0]
    part = re.sub(r"\s*\}\s*\{\s*", " and ", inside.strip())
    number = _number(found.number).removeprefix("= ")
    for sign, word in ((ABOUT, "about"), ("<", "less than"), (">", "more than")):
        number = number.replace(sign, word)
    return f"{name}, probability of {part}, {number}"


# The bars


@dataclass(frozen=True)
class Bar:
    at: int
    height: float
    chosen: bool | None = None  # in the part; None: there is no part


@dataclass(frozen=True)
class Bars:
    """The bars of line ``index`` that show, from left to right."""

    index: int
    colour: str
    bars: tuple[Bar, ...]


def heights(read: Read, values: Mapping[str, float]) -> tuple[float, ...]:
    """The height of each bar from 0 on; none if its values cannot be."""
    tree = read.distribution
    if read.kind is not LineKind.BARS or tree is None or value_fault(read, values):
        return ()
    return graph_stats.masses(tree.name, tuple(constant(arg, values) for arg in tree.args[1:]))


def all_bars(line: GraphLine, read: Read, values: Mapping[str, float]) -> tuple[Bar, ...]:
    found = chance(line, read, values)
    part = None if found is None or found.reason else found

    def chosen(k: int) -> bool | None:
        return None if part is None else part.low <= k <= part.high

    return tuple(Bar(k, h, chosen(k)) for k, h in enumerate(heights(read, values)))


def bars(graph: Graph, read: GraphRead, view: View) -> tuple[Bars, ...]:
    """The bars of every line that has them, as far as they show in ``view``."""
    done: list[Bars] = []
    first, end = max(math.floor(view.x_min), 0), max(math.ceil(view.x_max), -1) + 1
    for index, (line, said) in enumerate(zip(graph.lines, read.lines, strict=True)):
        if said.kind is LineKind.BARS and not line.hidden:
            there = all_bars(line, said, read.values)[first:end]
            if there:
                done.append(Bars(index, line.colour, there))
    return tuple(done)


# Adding one


@dataclass(frozen=True)
class Preset:
    """A distribution as "Add distribution" adds it: its sliders (letter, value, ends) and
    the view on it. No slider can reach a value it cannot have."""

    title: str
    name: str
    sliders: tuple[tuple[str, str, float, float], ...]
    view: View

    def sample(self) -> str:
        return f"{self.name}({', '.join(letter for letter, *_ in self.sliders)})"


PRESETS: Final = (
    Preset(
        "Normal", "normal", (("m", "0", -5, 5), ("s", "1", 0.1, 5)), View(-4.5, 4.5, -0.08, 0.5)
    ),
    Preset(
        "Binomial",
        graph_stats.BINOMIAL,
        (("n", "10", 1, 100), ("p", "0.5", 0, 1)),
        View(-1, 11, -0.03, 0.29),
    ),
    Preset("Poisson", graph_stats.POISSON, (("m", "4", 0.1, 20),), View(-1, 13, -0.03, 0.24)),
    Preset("t", graph_stats.T, (("v", "5", 1, 100),), View(-5, 5, -0.06, 0.45)),
    Preset("Chi-squared", graph_stats.CHI2, (("v", "4", 1, 100),), View(-1.5, 16, -0.03, 0.22)),
)
PRESET_LINES: Final = 3  # a distribution and its sliders, at the most


def with_distribution(graph: Graph, preset: Preset) -> tuple[Graph, int]:
    """``graph`` with ``preset``, a slider for each of its values, and the view on it. Also
    where its line is."""
    while graph.lines and not graph.lines[-1].text.strip():
        graph = graph.without_line(len(graph.lines) - 1)
    reads = [read_line(line.text) for line in graph.lines]
    taken = {name for read in reads for name in (read.name, *read.uses())}
    letters = [letter for letter, *_ in preset.sliders]
    number = 0
    while set(letters) & taken:
        number += 1
        letters = [f"{letter}_{number}" for letter, *_ in preset.sliders]
    at = len(graph.lines)
    line = GraphLine(f"y = {preset.name}({', '.join(letters)})", graph.next_colour())
    sliders = [
        GraphLine(f"{letter} = {value}", low=low, high=high)
        for letter, (_, value, low, high) in zip(letters, preset.sliders, strict=True)
    ]
    return replace(graph, lines=(*graph.lines, line, *sliders), view=preset.view), at


__all__ = [
    "EXAMPLE",
    "PRESETS",
    "PRESET_LINES",
    "Bar",
    "Bars",
    "Bounds",
    "Chance",
    "NoValueError",
    "Preset",
    "all_bars",
    "bars",
    "bounds",
    "chance",
    "heights",
    "in_words",
    "label",
    "shown",
    "with_distribution",
]

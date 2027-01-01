r"""The regions of a graph (task 10.3) as pgfplots code, and back. No Qt. ``graph_tikz`` puts
it among the other lines.

Written, where pgfplots can fill it:

- ``y < f(x)``, also with one ``{0 < x < 3}``: its edge, a plot as any curve, dashed for a
  strict sign, and after it the same plot closed along the bottom or the top of the axis::

    \addplot[blue, dashed] {2*x + 1};
    \addplot[draw=none, fill=blue, fill opacity=0.13] {2*x + 1}
      |- (rel axis cs:0,0) -| (current plot begin) -- cycle; % y < 2x + 1

- ``x >= 2`` and ``0 < x < 3``: a line as high as the axis, and a rectangle beside it
- where all of them overlap, if every edge is straight: its corners, marked ``% overlap``;
  and the corners themselves, if they are marked, with ``% corners``. Both are worked out
  again when the code is read, so what they say is only for LaTeX

Anything else stays a ``% line:`` comment: a circle, a curve with a gap (tan x), two signs
around y. What holds for the whole graph is in a comment: ``% regions: part not wanted``.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import Final

from notes_helper.core.graph import (
    Graph,
    GraphLine,
    GraphRead,
    LineKind,
    LineStyle,
    Read,
    View,
    curve_value,
    known,
    paths,
    read_line,
)
from notes_helper.core.graph_expr import Expr, names, number_text, to_pgf, to_text
from notes_helper.core.graph_fit import ABOUT, MINUS
from notes_helper.core.graph_region import Side, corners, overlap, shown, sides, straight

ALONE: Final = 0.25  # how opaque one region is, and
PALE: Final = 0.13  # one of several
OVERLAP: Final = 0.3
SAMPLES: Final = 400  # places a curve is looked at, for a gap in it
WIDTH: Final = 480.0  # of the picture it is looked at in
HEIGHT: Final = 360.0
TALLEST: Final = 1000.0  # views high: a curve that goes past this is not followed further

_BOTTOM, _TOP = "(rel axis cs:0,0)", "(rel axis cs:0,1)"


def _upright(x: str, end: int) -> str:
    """The place on the bottom (0) or the top (1) of the axis at ``x``."""
    return f"({{axis cs:{x},0}}|-{{rel axis cs:0,{end}}})"


# Writing


def flags(graph: Graph) -> str | None:
    """The comment that says how all the regions are shown; None if as usual."""
    said = [("part not wanted", graph.unwanted), ("corners", graph.corners)]
    there = [text for text, on in said if on]
    return f"% regions: {', '.join(there)}" if there else None


def written(
    line: GraphLine,
    said: Read,
    colour: str,
    domain: str | None,
    graph: Graph,
    read: GraphRead | None,
) -> str | None:
    """The region of ``line`` as code; None if pgfplots cannot fill it. ``domain``: what its
    curly brackets say, "" for none and None for what is no domain. ``read``: None to only
    compare two spellings, so nothing is said of the graph around it."""
    if domain is None:
        return None
    own = [side for side in sides(said) if not side.cut]
    alone = read is None or len(shown(graph, read)) < 2
    fill = f"draw=none, fill={colour}, fill opacity={ALONE if alone else PALE}"
    note = f" % {' '.join(line.text.split())}" if read is not None else ""
    if len(own) == 1 and (bound := own[0].bound("y")) is not None:
        upper, tree = bound
        if "y" in names(tree):
            return None
        if read is not None and not _whole(tree, said, read, graph):
            return None
        look = f"{colour}{', dashed' if own[0].strict else ''}"
        ends = f", domain={domain}" if domain else ""
        floor = _BOTTOM if upper != graph.unwanted else _TOP
        text = to_pgf(tree)
        return (
            f"\\addplot[{look}{ends}] {{{text}}};\n"
            f"\\addplot[{fill}{ends}] {{{text}}}\n"
            f"  |- {floor} -| (current plot begin) -- cycle;{note}"
        )
    return None if domain else _beside(own, colour, fill, note, graph.unwanted)


def _beside(own: list[Side], colour: str, fill: str, note: str, unwanted: bool) -> str | None:
    """``x >= 2`` and ``0 < x < 3``."""
    found: list[tuple[bool, str, bool]] = []  # below it, where, strict
    for side in own:
        bound = side.bound("x")
        if bound is None or names(bound[1]) & {"x", "y"}:
            return None
        found.append((bound[0], to_pgf(bound[1]), side.strict))
    found.sort(key=lambda one: one[0])
    if [one[0] for one in found] not in ([True], [False], [False, True]):
        return None
    if len(found) == 2 and unwanted:
        return None  # two parts, one on each side
    edges = [
        f"\\draw[{colour}{', dashed' if strict else ''}] {_upright(x, 0)} -- {_upright(x, 1)};"
        for _, x, strict in found
    ]
    way = 0 if found[0][0] != unwanted else 1
    end = _upright(found[1][1], 1) if len(found) == 2 else f"(rel axis cs:{way},1)"
    edges.append(f"\\fill[{fill}]\n  {_upright(found[0][1], 0)} rectangle {end};{note}")
    return "\n".join(edges)


def _whole(tree: Expr, said: Read, read: GraphRead, graph: Graph) -> bool:
    """Whether the edge is in one piece, so that closing it fills no gap: not for 1/x or
    tan x. For the part not wanted it must reach both sides of the view too."""
    view = graph.view
    edge = Read(LineKind.CURVE, tree, limits=said.limits)
    value = curve_value(edge, read.values)
    places = [view.x_min + view.width * i / SAMPLES for i in range(SAMPLES + 1)]
    there = [value(x) for x in places]
    has = [v == v for v in there]
    if not any(has) or sum(a != b for a, b in pairwise(has)) > 2 - has[0] - has[-1]:
        return False
    if graph.unwanted and not all(has):
        return False
    far = TALLEST * view.height
    held = [min(max(v, -far), far) for v in there if math.isfinite(v)]
    if not held:
        return False
    low, high = min(held), max(held)
    room = max(high - low, view.height)
    tall = replace(view, y_min=low - room, y_max=high + room)
    return len(paths(edge, known(edge, read.values), tall, WIDTH, HEIGHT)) == 1


def together(graph: Graph, read: GraphRead, past: float) -> list[str]:
    """The overlap and its corners. ``past``: how many views past its sides an overlap that
    goes on for ever is cut off."""
    rows: list[str] = []
    view = graph.view
    wide = View(
        view.x_min - past * view.width,
        view.x_max + past * view.width,
        view.y_min - past * view.height,
        view.y_max + past * view.height,
    )
    plain = replace(graph, corners=True)
    marked = corners(plain, read)
    found = overlap(graph, read, wide, WIDTH, HEIGHT) if straight(graph, read) else ()
    if len(found) == 1 and not graph.unwanted:
        places = " ".join(f"({number_text(x)},{number_text(y)})" for x, y in found[0])
        rows.append(
            f"\\addplot[draw=none, fill=black, fill opacity={OVERLAP}]\n"
            f"  coordinates {{{places}}} -- cycle; % overlap"
        )
    for closed, mark in ((True, "*"), (False, "o")) if graph.corners else ():
        some = [c for c in marked if c.closed is closed]
        if not some:
            continue
        points = " ".join(
            f"({number_text(c.place[0])},{number_text(c.place[1])})"
            f" [${c.label.replace(ABOUT, chr(92) + 'approx').replace(MINUS, '-')}$]"
            for c in some
        )
        rows.append(
            f"\\addplot[black, only marks, mark={mark}, nodes near coords,\n"
            f"  point meta=explicit symbolic] coordinates {{{points}}}; % corners"
        )
    return rows


# Reading

_X: Final = r"\(\{axis cs:([^|]+),\s*0\}\s*\|-\s*\{rel axis cs:0,\s*0\}\)"
_X_TOP: Final = r"\(\{axis cs:([^|]+),\s*0\}\s*\|-\s*\{rel axis cs:0,\s*1\}\)"
EDGE: Final = re.compile(rf"\s*\[([^\]]*)\]\s*{_X}\s*--\s*{_X_TOP}\s*;")
BESIDE: Final = re.compile(
    rf"\s*\[([^\]]*)\]\s*{_X}\s*rectangle\s*(?:\(rel axis cs:([01]),\s*1\)|{_X_TOP})\s*;"
)
CLOSED: Final = re.compile(
    r"\|-\s*\(rel axis cs:0,\s*([01])\)\s*-\|\s*\(current plot begin\)\s*--\s*cycle\b\s*"
)
WORKED_OUT: Final = re.compile(
    r"\\addplot\s*\[[^;%]*;[ \t]*%[ \t]*(?:overlap|corners)[ \t]*(?=\n|$)"
)
FLAGS: Final = re.compile(r"^%\s*regions:\s*(.*)$")


@dataclass(frozen=True)
class RegionRead:
    """A fill as the code has it, at ``at``. ``edges``: the lines it is beside, as the app
    writes them: ``y = 2x + 1``, or one or two ``x = 3``. ``way``: for one edge, whether the
    bottom or the left (0) or the top or the right (1) of it is filled."""

    at: int
    edges: tuple[str, ...]
    way: int
    colour: str


def merged(
    lines: list[tuple[int, GraphLine]],
    regions: list[RegionRead],
    unwanted: bool,
    problem: Callable[[int, str], None],
) -> list[tuple[int, GraphLine]]:
    """``lines`` with each fill put together with its edge: ``y = 2x + 1`` and what is filled
    below it are the region ``y < 2x + 1``."""
    lines = list(lines)
    for region in regions:
        found: list[int] = []
        for edge in region.edges:
            wanted = read_line(edge)
            alike = [
                i
                for i, (at, line) in enumerate(lines)
                if at < region.at
                and i not in found
                and read_line(line.text) == wanted
                and line.colour in (region.colour, "")
            ]
            if alike:
                found.append(alike[-1])
        if len(found) < len(region.edges):
            problem(
                region.at,
                "is not right: it fills beside a line that is not here. The line before it"
                " needs the same colour and the same maths",
            )
            continue
        at, first = lines[found[0]]
        lines[found[0]] = (
            at,
            replace(
                first,
                text=_text([lines[i][1] for i in found], region.way, unwanted),
                colour=first.colour or region.colour,
                style=LineStyle.SOLID,
            ),
        )
        for index in sorted(found[1:], reverse=True):
            del lines[index]
    return lines


def _text(edges: list[GraphLine], way: int, unwanted: bool) -> str:
    def or_equal(line: GraphLine) -> str:
        return "=" if line.style is LineStyle.SOLID else ""

    name, _, rest = edges[0].text.partition(" = ")
    if len(edges) == 2:
        end = edges[1].text.partition(" = ")[2]
        return f"{rest} <{or_equal(edges[0])} {name} <{or_equal(edges[1])} {end}"
    return f"{name} {'>' if way != unwanted else '<'}{or_equal(edges[0])} {rest}"


def edge_text(tree: Expr) -> str:
    return f"x = {to_text(tree)}"


def values_in(said: Read) -> tuple[Expr, ...]:
    """Everything in a region that has to be written for LaTeX."""
    return tuple(part for side in sides(said) for part in (side.small, side.large))


__all__ = [
    "BESIDE",
    "CLOSED",
    "EDGE",
    "FLAGS",
    "WORKED_OUT",
    "RegionRead",
    "edge_text",
    "flags",
    "merged",
    "together",
    "values_in",
    "written",
]

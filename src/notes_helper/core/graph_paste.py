"""Two columns pasted into the graph sketcher as points (task 9.24). No Qt.

A spreadsheet and a table of a note both copy as text with tabs between the cells.
``read_columns`` finds the points in it and names every row it leaves out: a heading, or a
cell that is not a number. A comma in a number can stand for the decimals or the thousands,
so such a cell is left out too rather than guessed. ``with_columns`` puts the points into a
graph and shows them all.
"""

from __future__ import annotations

import csv
import math
import re
from dataclasses import dataclass, replace
from typing import Final

from notes_helper.core.graph import (
    LINE_LENGTH,
    MAX_LINES,
    MAX_POINTS,
    Graph,
    LineKind,
    View,
    places_of,
    read_graph,
)
from notes_helper.core.graph_expr import normalise, number_text

NAMED: Final = 3  # rows left out that are named in the message
NAME_LENGTH: Final = 20
MAX_TEXT: Final = 1_000_000  # characters: more is no pair of columns
_NUMBER: Final = re.compile(r"[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?")
_WITH_COMMA: Final = re.compile(r"[+-]?\d[\d.,\s]*,\d[\d.,\s]*")
_LARGEST: Final = 1e12
_SMALLEST: Final = 1e-12
FULL: Final = f"Not pasted: a graph has at most {MAX_LINES} lines"


@dataclass(frozen=True)
class Columns:
    """What was pasted: its points, the cell each row was left out for ("" for an empty
    one), and whether there were more columns than two."""

    points: tuple[tuple[float, float], ...]
    left_out: tuple[str, ...] = ()
    wider: bool = False


def _number(cell: str) -> float | None:
    text = normalise(cell).strip()
    if not _NUMBER.fullmatch(text):
        return None
    value = float(text)
    if not math.isfinite(value) or abs(value) > _LARGEST or 0 < abs(value) < _SMALLEST:
        return None  # it could not be written in a line as it is
    return value


def read_columns(text: str) -> Columns | None:
    """The points in ``text``; None if it is not columns of numbers, but other text."""
    if "\t" not in text or len(text) > MAX_TEXT:
        return None
    try:
        rows = list(csv.reader(text.replace("\r\n", "\n").splitlines(True), delimiter="\t"))
    except csv.Error:
        return None
    points: list[tuple[float, float]] = []
    left_out: list[str] = []
    wider = commas = False
    for row in rows:
        cells = [cell.strip() for cell in row]
        if not any(cells):
            continue
        cells += [""] * (2 - len(cells))
        numbers = [_number(cell) for cell in cells[:2]]
        x, y = numbers
        if x is None or y is None:
            wrong = cells[numbers.index(None)]
            commas = commas or _WITH_COMMA.fullmatch(wrong) is not None
            left_out.append(" ".join(wrong.split()))
            continue
        points.append((x, y))
        wider = wider or any(cells[2:])
    if not points and not commas:
        return None
    return Columns(tuple(points), tuple(left_out), wider)


@dataclass(frozen=True)
class Pasted:
    """The graph with the points in line ``line``, and what to say about it."""

    graph: Graph
    line: int
    note: str


def with_columns(graph: Graph, index: int, columns: Columns) -> Pasted:
    """The points in line ``index`` if it is empty or has points already, else in a new
    line below it."""
    line = graph.lines[index]
    said = read_graph(graph).lines[index]
    if not columns.points:
        return Pasted(graph, index, _note(0, 0, columns))
    there = len(said.points) if said.kind is LineKind.POINTS else 0
    added = columns.points[: MAX_POINTS - there]
    text = ", ".join(f"({number_text(x)}, {number_text(y)})" for x, y in added)
    if there and added:
        text = f"{line.text.strip()}, {text}"
    note = _note(len(added), len(columns.points) - len(added), columns)
    if not added or len(text) > LINE_LENGTH:
        return Pasted(graph, index, f"Not pasted: a line has at most {MAX_POINTS} points")
    if there or said.kind is LineKind.EMPTY:
        graph = graph.with_text(index, text)
    elif len(graph.lines) >= MAX_LINES:
        return Pasted(graph, index, FULL)
    else:
        index += 1
        graph = graph.with_new_line(index, text)
    view = graph.view
    if not all(view.x_min <= x <= view.x_max and view.y_min <= y <= view.y_max for x, y in added):
        read = read_graph(graph)
        graph = replace(graph, view=view_of(places_of(read.lines[index], read.values)))
    return Pasted(graph, index, note)


def view_of(points: tuple[tuple[float, float], ...]) -> View:
    """A view with every point well inside it, and an axis that is close by."""

    def ends(values: list[float]) -> tuple[float, float]:
        low, high = min(values), max(values)
        if low == high:
            low, high = low - 1, high + 1
        span = high - low
        if 0 < low <= span:
            low = 0.0
        elif -span <= high < 0:
            high = 0.0
        room = 0.12 * (high - low)
        return low - room, high + room

    across, up = ends([x for x, _ in points]), ends([y for _, y in points])
    view = View(*across, *up)
    return view.tidy() if view.usable() else View()


def _note(added: int, over: int, columns: Columns) -> str:
    """``5 points added. 2 rows left out: “Load (N)”, “n/a”``."""

    def count(number: int, what: str) -> str:
        return f"{number or 'No'} {what}{'' if number == 1 else 's'}"

    parts = [f"{count(added, 'point')} added"]
    if columns.left_out:
        names = [_named(cell) for cell in columns.left_out[:NAMED]]
        more = len(columns.left_out) - len(names)
        said = ", ".join(names) + (f" and {more} more" if more else "")
        parts.append(f"{count(len(columns.left_out), 'row')} left out: {said}")
    if over:
        parts.append(f"{count(over, 'row')} left out: a line has at most {MAX_POINTS} points")
    if columns.wider:
        parts.append("Only the first two columns are used")
    return ". ".join(parts)


def _named(cell: str) -> str:
    if not cell:
        return "an empty cell"
    short = cell if len(cell) <= NAME_LENGTH else f"{cell[: NAME_LENGTH - 1].rstrip()}\u2026"
    return f"\u201c{short}\u201d".replace(" ", "\u00a0")  # one name stays on one line


__all__ = ["Columns", "Pasted", "read_columns", "view_of", "with_columns"]

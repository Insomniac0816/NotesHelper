"""Find the tables a page draws with lines (task 9.15). Must not import Qt.

Only geometry: straight lines in, grids of cells out. The extractor collects the lines (thin
bars, strokes and the edges of cell-sized boxes) and puts the text into the cells. A table with
no lines is not looked for: its cells stay lines of text, as a guess would break ordinary text
in columns.

Lines that cross or touch make one grid. Its rows and columns are the places of its lines; where
a line is missing between two cells, they are one merged cell. Not a table: a set of lines that
does not make whole rectangles (a diagram, a tree), one row or one column (a box with a title
bar), and lines that only cross each other (the axes of a graph). Whether a grid is a table also
depends on its text: see ``is_table``. All distances are points. Thresholds are in
``GridConfig``.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace

from notes_helper.importer.items import Box


@dataclass(frozen=True)
class GridConfig:
    touch_pt: float = 2.5  # lines this close are at one place, or touch
    min_side_pt: float = 6.0  # a row or column narrower than this is a double line
    open_side_pt: float = 12.0  # lines reaching this far past the last one leave a side open
    max_lines: int = 1500  # a page with more is a drawing
    max_rows: int = 80
    max_columns: int = 25
    min_filled_share: float = 0.5  # of the cells hold text: a graph's grid is empty


@dataclass(frozen=True)
class Rule:
    """A straight line: at ``at`` on one axis, from ``start`` to ``end`` on the other."""

    at: float
    start: float
    end: float


@dataclass(frozen=True)
class Cell:
    row: int
    column: int
    rows: int  # how many rows and columns it covers
    columns: int


@dataclass(frozen=True)
class Grid:
    xs: tuple[float, ...]  # the edges of its columns, left to right
    ys: tuple[float, ...]  # and of its rows, top to bottom
    cells: tuple[Cell, ...]  # in reading order; a merged cell is there once

    @property
    def box(self) -> Box:
        return self.xs[0], self.ys[0], self.xs[-1], self.ys[-1]

    def cell_at(self, x: float, y: float) -> int | None:
        """The index in ``cells`` of the cell that holds the point, or None."""
        column = _between(self.xs, x)
        row = _between(self.ys, y)
        if row is None or column is None:
            return None
        for i, c in enumerate(self.cells):
            if c.row <= row < c.row + c.rows and c.column <= column < c.column + c.columns:
                return i
        return None


def _between(edges: Sequence[float], at: float) -> int | None:
    return next((i for i in range(len(edges) - 1) if edges[i] <= at <= edges[i + 1]), None)


def find_grids(
    across: Iterable[Rule], down: Iterable[Rule], config: GridConfig | None = None
) -> list[Grid]:
    """The grids that horizontal lines (``across``: ``at`` is y) and vertical ones (``down``:
    ``at`` is x) make, from the top of the page down."""
    config = config or GridConfig()
    rows, columns = _joined(across, config.touch_pt), _joined(down, config.touch_pt)
    if len(rows) < 2 or len(columns) < 2 or len(rows) + len(columns) > config.max_lines:
        return []
    grids = []
    for h, v in _touching(rows, columns, config.touch_pt):
        grid = _grid(h, v, config)
        if grid is not None:
            grids.append(grid)
    return sorted(grids, key=lambda g: (g.box[1], g.box[0]))


def is_table(grid: Grid, texts: Sequence[str], config: GridConfig | None = None) -> bool:
    """True if enough of the grid's cells hold text (``texts``, one per cell), in two or more
    rows and two or more columns."""
    config = config or GridConfig()
    filled = [cell for cell, text in zip(grid.cells, texts, strict=True) if text]
    if len(grid.cells) == 4 and len(filled) < 4:
        return False  # too little to tell it from labels round the axes of a graph
    return (
        len(filled) >= config.min_filled_share * len(grid.cells)
        and len({cell.row for cell in filled}) >= 2
        and len({cell.column for cell in filled}) >= 2
    )


def _joined(rules: Iterable[Rule], touch: float) -> list[Rule]:
    """Lines at one place that overlap or touch, as one line each."""
    result: list[Rule] = []
    group: list[Rule] = []

    def close() -> None:
        if not group:
            return
        at = sum(r.at for r in group) / len(group)
        current: Rule | None = None
        for rule in sorted(group, key=lambda r: r.start):
            if current is not None and rule.start <= current.end + touch:
                current = replace(current, end=max(current.end, rule.end))
                continue
            if current is not None:
                result.append(current)
            current = Rule(at, rule.start, rule.end)
        if current is not None:
            result.append(current)
        group.clear()

    for rule in sorted(rules, key=lambda r: r.at):
        if group and rule.at - group[0].at > touch:
            close()
        group.append(rule)
    close()
    return result


def _touching(
    rows: Sequence[Rule], columns: Sequence[Rule], touch: float
) -> list[tuple[list[Rule], list[Rule]]]:
    """The lines in groups that hang together through their crossings."""
    parent = list(range(len(rows) + len(columns)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, h in enumerate(rows):
        for j, v in enumerate(columns):
            if (
                h.start - touch <= v.at <= h.end + touch
                and v.start - touch <= h.at <= v.end + touch
            ):
                parent[root(i)] = root(len(rows) + j)
    groups: dict[int, tuple[list[Rule], list[Rule]]] = {}
    for i, h in enumerate(rows):
        groups.setdefault(root(i), ([], []))[0].append(h)
    for j, v in enumerate(columns):
        groups.setdefault(root(len(rows) + j), ([], []))[1].append(v)
    return [group for group in groups.values() if group[0] and group[1]]


def _edges(
    lines: Sequence[Rule], crossing: Sequence[Rule], config: GridConfig
) -> tuple[list[float], bool]:
    """Where the lines are, with an edge added on a side that only the crossing lines reach;
    and whether one was added."""
    edges: list[float] = []
    for at in sorted(line.at for line in lines):
        if not edges or at - edges[-1] >= config.min_side_pt:
            edges.append(at)
    low, high = min(r.start for r in crossing), max(r.end for r in crossing)
    drawn = len(edges)
    if edges[0] - low >= config.open_side_pt:
        edges.insert(0, low)
    if high - edges[-1] >= config.open_side_pt:
        edges.append(high)
    return edges, len(edges) > drawn


def _grid(rows: Sequence[Rule], columns: Sequence[Rule], config: GridConfig) -> Grid | None:
    if len({r.at for r in rows}) < 2 or len({c.at for c in columns}) < 2:
        return None  # one line across another: the axes of a graph
    ys, open_ends = _edges(rows, columns, config)
    xs, open_sides = _edges(columns, rows, config)
    if open_ends and open_sides:
        return None  # lines that only cross each other: a graph
    height, width = len(ys) - 1, len(xs) - 1
    if not (2 <= height <= config.max_rows and 2 <= width <= config.max_columns):
        return None

    def drawn(lines: Sequence[Rule], at: float, start: float, end: float) -> bool:
        middle = (start + end) / 2
        return any(
            abs(line.at - at) < config.min_side_pt and line.start <= middle <= line.end
            for line in lines
        )

    # Cells with no line between them are one cell.
    name = [[r * width + c for c in range(width)] for r in range(height)]

    def rename(old: int, new: int) -> None:
        for line in name:
            line[:] = [new if n == old else n for n in line]

    for r in range(height):
        for c in range(width):
            if c + 1 < width and not drawn(columns, xs[c + 1], ys[r], ys[r + 1]):
                rename(name[r][c + 1], name[r][c])
            if r + 1 < height and not drawn(rows, ys[r + 1], xs[c], xs[c + 1]):
                rename(name[r + 1][c], name[r][c])
    places: dict[int, list[tuple[int, int]]] = {}
    for r in range(height):
        for c in range(width):
            places.setdefault(name[r][c], []).append((r, c))
    cells = []
    for held in places.values():
        top, left = min(r for r, _ in held), min(c for _, c in held)
        high = max(r for r, _ in held) - top + 1
        wide = max(c for _, c in held) - left + 1
        if high * wide != len(held):
            return None  # not a rectangle: a drawing
        cells.append(Cell(top, left, high, wide))
    if len(cells) < 4:
        return None
    return Grid(tuple(xs), tuple(ys), tuple(sorted(cells, key=lambda c: (c.row, c.column))))

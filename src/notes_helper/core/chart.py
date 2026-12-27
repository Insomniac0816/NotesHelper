"""A chart in a note (task 9.21): a bar, line or pie chart of a small table of numbers. Must
not import Qt.

A ``Chart`` is what is stored: the kind, and the cells as they were typed. The first column
names the rows, the top row names the columns, the other cells are the numbers. It lives in the
``graph`` of an image node, as a graph does; ``core.drawing`` tells the two apart by the
``chart`` key, which a graph never has. Its cells are its own: a chart made from a table
(``from_table``) does not follow that table afterwards.

``read_chart`` turns the cells into numbers, and says what cannot be drawn. An empty cell is a
gap, never 0. ``ui/chart/painter.py`` draws what it gives.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field, replace
from enum import StrEnum
from functools import lru_cache
from typing import Final

from notes_helper.core.table import Table, clean_cell

KIND_KEY: Final = "chart"  # in the JSON: what tells a chart from a graph
MAX_COLUMNS: Final = 5  # of numbers: one for each note colour
MAX_ROWS: Final = 50  # of numbers
MAX_CELL: Final = 200  # characters
NEW_ROWS: Final = 3
MAX_VALUE: Final = 1e12
# The note colours, in the order the columns take them. In the light styles yellow, green and
# red are too close for a colour-blind student in any order, so a chart never tells its parts
# apart by colour alone: lines have markers, bars the order of the legend, slices their names.
COLOURS: Final = ("blue", "green", "white", "yellow", "red")
SPOKEN_ROWS: Final = 12  # rows read out by a screen reader before "and 5 more"
MINUS: Final = "\u2212"

_NUMBER: Final = re.compile(r"([+-]?)((?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d*)?|\.\d+) ?%?")


class ChartKind(StrEnum):
    BAR = "bar"
    LINE = "line"
    PIE = "pie"


KIND_NAMES: Final = {
    ChartKind.BAR: "Bar chart",
    ChartKind.LINE: "Line chart",
    ChartKind.PIE: "Pie chart",
}


def _new_table() -> Table:
    return Table.new(NEW_ROWS + 1, 2)


@dataclass(frozen=True)
class Chart:
    kind: ChartKind = ChartKind.BAR
    table: Table = field(default_factory=_new_table)  # at least 2 x 2, its top row the names
    slices: int = 1  # the column of the table a pie shows

    # Changing it

    def with_cell(self, row: int, column: int, text: str) -> Chart:
        text = clean_cell(text).replace("\n", " ")[:MAX_CELL]
        return replace(self, table=self.table.with_cell(row, column, text))

    @property
    def row_count(self) -> int:
        """The rows of the table, the names at the top too."""
        return self.table.row_count

    @property
    def column_count(self) -> int:
        """The columns of the table, the names on the left too."""
        return self.table.column_count

    def can_add_row(self) -> bool:
        return self.row_count - 1 < MAX_ROWS

    def can_add_column(self) -> bool:
        return self.column_count - 1 < MAX_COLUMNS

    def can_remove_row(self, row: int) -> bool:
        return 0 < row < self.row_count and self.row_count > 2

    def can_remove_column(self, column: int) -> bool:
        return 0 < column < self.column_count and self.column_count > 2

    def insert_row(self, index: int) -> Chart:
        """An empty row at ``index``, under the names at least."""
        if not self.can_add_row():
            return self
        return replace(self, table=self.table.insert_row(max(index, 1)))

    def insert_column(self, index: int) -> Chart:
        index = max(index, 1)
        if not self.can_add_column():
            return self
        slices = self.slices + (index <= self.slices)
        return replace(self, table=self.table.insert_column(index), slices=slices)

    def remove_row(self, row: int) -> Chart:
        if not self.can_remove_row(row):
            return self
        return replace(self, table=self.table.remove_row(row))

    def remove_column(self, column: int) -> Chart:
        if not self.can_remove_column(column):
            return self
        slices = max(self.slices - (column <= self.slices), 1)
        return replace(self, table=self.table.remove_column(column), slices=slices)

    # Reading it

    def row_name(self, row: int) -> str:
        return self.table.cell(row, 0).strip()

    def column_name(self, column: int) -> str:
        return self.table.cell(0, column).strip()

    def is_blank(self) -> bool:
        return not any(text.strip() for _, _, text in self.table.cells())

    # Storing it

    def to_json(self) -> str:
        data: dict[str, object] = {
            KIND_KEY: self.kind.value,
            "rows": [list(row) for row in self.table.rows],
            "slices": self.slices,
        }
        return json.dumps(data, ensure_ascii=False, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> Chart:
        """The chart in ``text``. What cannot be used in it is left at its default: a chart
        from a damaged row still opens."""
        try:
            data = json.loads(text)
        except ValueError:
            return cls()
        if not isinstance(data, dict):
            return cls()
        kind = data.get(KIND_KEY)
        found = data.get("rows")
        rows = [row for row in (found if isinstance(found, list) else []) if isinstance(row, list)]
        chart = cls(ChartKind(kind) if kind in [k.value for k in ChartKind] else ChartKind.BAR)
        if not rows:
            return chart
        chart = replace(chart, table=_sized([[str(cell) for cell in row] for row in rows]))
        slices = data.get("slices")
        if isinstance(slices, int) and 0 < slices < chart.column_count:
            chart = replace(chart, slices=slices)
        return chart


def _sized(rows: list[list[str]]) -> Table:
    """``rows`` as a chart's table: cut to the limits, and at least a name and a number."""
    rows = [row[: MAX_COLUMNS + 1] for row in rows[: MAX_ROWS + 1]]
    width = max(max(map(len, rows)), 2)
    rows += [[]] * (2 - len(rows))
    return Table(
        tuple(
            tuple(clean_cell(cell).replace("\n", " ")[:MAX_CELL] for cell in row)
            + ("",) * (width - len(row))
            for row in rows
        )
    )


# Numbers


def number(text: str) -> float | None:
    """The number in a cell: ``1200``, ``1,200``, ``-3.5`` or ``35%`` (35). None for anything
    else, an empty cell too."""
    text = text.strip().replace(MINUS, "-").replace("\u2013", "-")
    found = _NUMBER.fullmatch(text)
    if found is None:
        return None
    value = float(found[1] + found[2].replace(",", ""))
    return value + 0.0 if abs(value) <= MAX_VALUE else None  # no -0


def number_text(value: float) -> str:
    """``value`` as a chart writes it: 1,200 or \u22123.5."""
    if not value:
        return "0"
    size = math.floor(math.log10(abs(value)))
    text = f"{abs(value):,.{min(max(11 - size, 0), 12)}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return (MINUS if value < 0 and text != "0" else "") + text


def scale(low: float, high: float, most: int = 5) -> tuple[float, ...]:
    """Round places from ``low`` to ``high``, with 0 always among them, and at most ``most``
    steps between them."""
    low, high = min(low, 0.0), max(high, 0.0)
    if low == high:
        return (0.0, 1.0)
    power = math.floor(math.log10((high - low) / most)) - 1
    while True:
        for unit in (1, 2, 5):
            size = unit * 10.0**power
            first = math.floor(low / size + 1e-9)
            last = math.ceil(high / size - 1e-9)
            if last - first <= most:
                digits = max(-power, 0)
                return tuple(round(k * size, digits) + 0.0 for k in range(first, last + 1))
        power += 1


# What is drawn


@dataclass(frozen=True)
class Series:
    """One column of numbers."""

    column: int
    name: str
    values: tuple[float | None, ...]  # one for each row drawn; None: a gap

    @property
    def colour(self) -> str:
        """By its column, so it keeps its colour when another column is emptied."""
        return COLOURS[(self.column - 1) % len(COLOURS)]


@dataclass(frozen=True)
class Slice:
    name: str
    value: float
    share: float  # of the whole, 0..1
    colour: str | None  # None: grey


@dataclass(frozen=True)
class ChartRead:
    kind: ChartKind
    axis: str  # what the rows are: the top left cell
    names: tuple[str, ...]  # of the rows drawn
    series: tuple[Series, ...]
    problem: str = ""  # what has to be put right first
    wrong: frozenset[tuple[int, int]] = frozenset()  # the cells it is about

    @property
    def empty(self) -> bool:
        """No number at all."""
        return not self.series

    @property
    def low(self) -> float:
        return min((v for s in self.series for v in s.values if v is not None), default=0.0)

    @property
    def high(self) -> float:
        return max((v for s in self.series for v in s.values if v is not None), default=0.0)

    def slices(self) -> tuple[Slice, ...]:
        """The slices of a pie, in the order of the table. The five largest have a colour each;
        the rest are one grey slice at the end, "Other (3)", or with its own name if it is the
        only one. Nothing for a pie that cannot be drawn."""
        if self.kind is not ChartKind.PIE or self.empty or self.problem:
            return ()
        values = self.series[0].values
        parts = [(name, v) for name, v in zip(self.names, values, strict=True) if v]
        whole = sum(v for _, v in parts)
        if whole <= 0:
            return ()
        order = sorted(range(len(parts)), key=lambda i: -parts[i][1])
        large = sorted(order[: len(COLOURS)])
        shown = [
            Slice(*parts[i], parts[i][1] / whole, colour)
            for i, colour in zip(large, COLOURS, strict=False)
        ]
        rest = [parts[i] for i in sorted(order[len(COLOURS) :])]
        if rest:
            together = sum(v for _, v in rest)
            name = rest[0][0] if len(rest) == 1 else f"Other ({len(rest)})"
            shown.append(Slice(name, together, together / whole, None))
        return tuple(shown)


def share_text(share: float) -> str:
    """A slice's part of the whole: never 0% for one that is there."""
    return "<1%" if share < 0.005 else f"{100 * share:.0f}%"


@lru_cache(maxsize=64)
def read_chart(chart: Chart) -> ChartRead:
    """``chart`` as numbers, with what is wrong in it. The last ones are kept: a key typed in
    the pop-up reads the same chart several times over."""
    table, kind = chart.table, chart.kind
    pie = kind is ChartKind.PIE
    columns = [chart.slices] if pie else list(range(1, chart.column_count))
    values: dict[tuple[int, int], float] = {}
    wrong: list[tuple[int, int]] = []
    for r in range(1, chart.row_count):
        for c in columns:
            if not table.cell(r, c).strip():
                continue
            value = number(table.cell(r, c))
            if value is None:
                wrong.append((r, c))
            else:
                values[r, c] = value
    problem = _not_a_number(chart, wrong, several=len(columns) > 1) if wrong else ""
    if pie and not problem:
        wrong = [cell for cell, value in values.items() if value < 0]
        if wrong:
            problem = _below_zero(chart, wrong, values)
        elif values and not any(values.values()):
            problem = "Every number is 0, so there is no pie to show."
    given = set(values) | set(wrong)
    drawn = [
        r
        for r in range(1, chart.row_count)
        if any((r, c) in given for c in columns) or (chart.row_name(r) and not pie)
    ]
    series = tuple(
        Series(c, chart.column_name(c), tuple(values.get((r, c)) for r in drawn))
        for c in columns
        if any((r, c) in values for r in drawn)
    )
    return ChartRead(
        kind,
        chart.table.cell(0, 0).strip(),
        tuple(chart.row_name(r) for r in drawn),
        series,
        problem,
        frozenset(wrong),
    )


def _place(chart: Chart, cell: tuple[int, int], *, several: bool = False) -> str:
    row, column = cell
    where = chart.row_name(row) or f"row {row}"
    if number(where) is not None:  # "in 2" would read as a place, not as a name
        where = f"\u201c{where}\u201d"
    return f"{where}, {chart.column_name(column) or f'column {column}'}" if several else where


def _not_a_number(chart: Chart, wrong: list[tuple[int, int]], *, several: bool) -> str:
    text = chart.table.cell(*wrong[0]).strip()
    shown = text if len(text) <= 24 else text[:23].rstrip() + "\u2026"
    said = f"\u201c{shown}\u201d in {_place(chart, wrong[0], several=several)} is not a number"
    if _NUMBER.fullmatch(text.replace(MINUS, "-")):
        return f"{said} a chart can show: it is too large."
    if len(wrong) > 1:
        more = len(wrong) - 1
        said += f", nor {'is' if more == 1 else 'are'} {more} other cell{'s' * (more > 1)}"
    return f"{said}. Type a number, or leave the cell empty."


def _below_zero(
    chart: Chart, wrong: list[tuple[int, int]], values: dict[tuple[int, int], float]
) -> str:
    place, value = _place(chart, wrong[0]), number_text(values[wrong[0]])
    return (
        f"A pie cannot show a value below 0: {place} is {value}."
        " Use Bar or Line, or change the number."
    )


# From a table


def from_table(table: Table) -> tuple[Chart, str]:
    """A bar chart with a copy of ``table``'s cells, and what of the table it left out, in
    words ("" for nothing). A table of one column gets row numbers for names."""
    rows = [[" ".join(cell.split()) for cell in row] for row in table.rows]
    if not table.header:
        rows.insert(0, [""] * table.column_count)
    if table.column_count == 1:
        rows = [["" if r == 0 else str(r), *row] for r, row in enumerate(rows)]
    left_out: list[str] = []
    columns = list(range(1, len(rows[0])))
    texts = [c for c in columns if _only_text(rows, c)]
    if len(texts) < len(columns):  # with no number anywhere, the cells say what is wrong
        columns = [c for c in columns if c not in texts]
        if texts:
            names = _listed([_named(rows, c) for c in texts])
            one = len(texts) == 1
            left_out.append(
                f"{names} of the table {'has' if one else 'have'} no numbers, so"
                f" {'it was' if one else 'they were'} left out."
            )
    if len(columns) > MAX_COLUMNS:
        names = _listed([_named(rows, c) for c in columns[MAX_COLUMNS:]])
        were = "was" if len(columns) == MAX_COLUMNS + 1 else "were"
        left_out.append(
            f"A chart holds {MAX_COLUMNS} columns of numbers. {names} of the table {were} left out."
        )
        columns = columns[:MAX_COLUMNS]
    more = len(rows) - 1 - MAX_ROWS
    if more > 0:
        last = "The last row" if more == 1 else f"The last {more} rows"
        were = "was" if more == 1 else "were"
        left_out.append(f"A chart holds {MAX_ROWS} rows. {last} of the table {were} left out.")
    chart = Chart(table=_sized([[row[c] for c in (0, *columns)] for row in rows]))
    return chart, " ".join(left_out)


def _only_text(rows: list[list[str]], column: int) -> bool:
    cells = [row[column] for row in rows[1:] if row[column]]
    return bool(cells) and all(number(cell) is None for cell in cells)


def _named(rows: list[list[str]], column: int) -> str:
    return rows[0][column] or f"Column {column + 1}"


def _listed(names: list[str]) -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"


# In words


def description(chart: Chart) -> str:
    """The chart in words, for a screen reader: "Bar chart of Rate, by pH: 4, 8; 5, 21"."""
    read = read_chart(chart)
    kind = KIND_NAMES[chart.kind]
    if read.empty:
        return f"Empty {kind.lower()}"
    named = [s.name for s in read.series if s.name]
    said = f"{kind} of {_listed(named)}" if named else kind
    if read.axis:
        said += f", by {read.axis}"
    rows = [
        f"{name or f'row {r + 1}'}, "
        + _listed(
            ["no value" if (v := s.values[r]) is None else number_text(v) for s in read.series]
        )
        for r, name in enumerate(read.names)
    ]
    more = len(rows) - SPOKEN_ROWS
    if more > 1:
        rows = [*rows[:SPOKEN_ROWS], f"and {more} more"]
    return f"{said}: {'; '.join(rows)}"


__all__ = [
    "COLOURS",
    "KIND_KEY",
    "MAX_COLUMNS",
    "MAX_ROWS",
    "Chart",
    "ChartKind",
    "ChartRead",
    "Series",
    "Slice",
    "description",
    "from_table",
    "number",
    "number_text",
    "read_chart",
    "scale",
    "share_text",
]

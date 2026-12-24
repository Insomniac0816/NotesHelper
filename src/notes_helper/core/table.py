"""Tables (task 6.9): one node holding a grid of plain-text cells. Must not import Qt.

A table node's ``content`` is JSON: ``{"header": true, "rows": [["a", "b"], ["c", "d"]]}``.
``header`` says the first row is a header row. Every row has the same number of cells, and
there is always at least one row and one column. A cell is plain text, on one line or more
(Shift+Enter, task 8.12): no merged cells, no per-cell style. A table never has children.

``widths`` (task 8.12) is there once a column was sized by hand: one number per column, as
multiples of the text size so it follows that setting, or null for a column that shares the
room left (``column_widths``).

Search, reading time and plain-text copies read the cell text (``cell_text``), never the
JSON: the cells in reading order (row by row, left to right), a line break between them. The
database's full-text index is built from the same text (migration 10).

Every edit here returns a new ``Table``; ``core.toolbar`` turns them into undoable commands.
"""

from __future__ import annotations

import json
import math
import re
from bisect import bisect_right
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, replace
from functools import cached_property, lru_cache
from typing import Final

from notes_helper.core.model import Node, NodeType

NEW_ROWS: Final = 3  # a new table: a header row and two rows
NEW_COLUMNS: Final = 3
CELL_SEPARATOR: Final = "\n"  # between cells in ``cell_text``
# Column widths, as multiples of the text size.
MIN_WIDTH: Final = 2.5  # the narrowest a column can be made: a digit or two
MAX_WIDTH: Final = 100.0
SHARED_MIN_WIDTH: Final = 7.0  # the narrowest a column never sized gets, before scrolling

Widths = tuple[float | None, ...]
_BREAKS: Final = re.compile("\r\n|[\r\v\f\x1c-\x1e\x85\u2028\u2029]")


def clean_cell(text: str) -> str:
    """A cell's text as it is kept: every kind of line break is a newline, a tab a space."""
    return _BREAKS.sub("\n", text.replace("\t", " "))


def clean_width(width: float | None) -> float | None:
    """A column's width as it is kept: within the limits, to two decimals."""
    if width is None:
        return None
    return round(min(max(width, MIN_WIDTH), MAX_WIDTH), 2)


@dataclass(frozen=True)
class Table:
    rows: tuple[tuple[str, ...], ...]
    header: bool = True
    widths: Widths = ()  # one per column (none given: no column was sized)

    def __post_init__(self) -> None:
        if not self.rows or not self.rows[0]:
            raise ValueError("a table needs at least one row and one column")
        width = len(self.rows[0])
        if any(len(row) != width for row in self.rows):
            raise ValueError("every row of a table needs the same number of cells")
        if not self.widths:
            object.__setattr__(self, "widths", (None,) * width)
        elif len(self.widths) != width:
            raise ValueError("a table needs one width per column")

    @classmethod
    def new(cls, rows: int = NEW_ROWS, columns: int = NEW_COLUMNS) -> Table:
        return cls(tuple(("",) * columns for _ in range(rows)), header=True)

    @classmethod
    def from_json(cls, text: str) -> Table:
        """Read a table node's content. Anything that is not a valid table (a broken or
        hand-edited value) reads as a one-cell table holding the text, never an error."""
        return _read(text)

    def to_json(self) -> str:
        data: dict[str, object] = {"header": self.header, "rows": [list(r) for r in self.rows]}
        if self.sized:
            data["widths"] = list(self.widths)
        return json.dumps(data, ensure_ascii=False)

    # Reading

    @property
    def row_count(self) -> int:
        return len(self.rows)

    @property
    def column_count(self) -> int:
        return len(self.rows[0])

    def cell(self, row: int, column: int) -> str:
        return self.rows[row][column]

    def cells(self) -> Iterator[tuple[int, int, str]]:
        """(row, column, text) of every cell, in reading order."""
        for r, row in enumerate(self.rows):
            for c, text in enumerate(row):
                yield r, c, text

    def cell_text(self) -> str:
        """Every cell's text in reading order, a line break between them: what search
        sees."""
        return self._cell_text

    @cached_property
    def _cell_text(self) -> str:
        return CELL_SEPARATOR.join(text for _, _, text in self.cells())

    @cached_property
    def _starts(self) -> list[int]:
        """Where each cell starts in ``cell_text``, in reading order."""
        starts = []
        at = 0
        for _, _, text in self.cells():
            starts.append(at)
            at += len(text) + len(CELL_SEPARATOR)
        return starts

    def cell_at(self, offset: int) -> tuple[int, int, int]:
        """The cell holding ``offset`` of ``cell_text``: (row, column, offset in the cell).
        An offset on a separator belongs to the cell before it."""
        index = max(bisect_right(self._starts, offset) - 1, 0)
        r, c = divmod(index, self.column_count)
        return r, c, min(max(offset - self._starts[index], 0), len(self.rows[r][c]))

    def offset_of(self, row: int, column: int) -> int:
        """Where the cell starts in ``cell_text``."""
        if not (0 <= row < self.row_count and 0 <= column < self.column_count):
            raise IndexError(f"no cell ({row}, {column})")
        return self._starts[row * self.column_count + column]

    @property
    def sized(self) -> bool:
        """Whether any column was sized by hand."""
        return any(width is not None for width in self.widths)

    def column_widths(self, room: float, text_size: float) -> list[float]:
        """Every column's width where the table has ``room``. A sized column keeps its own
        width; the others share what is left, each at least ``SHARED_MIN_WIDTH``. So the
        columns may take less than the room, or more: then the table scrolls sideways."""
        sized = sum(width for width in self.widths if width is not None) * text_size
        shared = sum(width is None for width in self.widths)
        least = min(SHARED_MIN_WIDTH * text_size, room)
        share = max((room - sized) / shared, least) if shared else 0.0
        return [share if width is None else width * text_size for width in self.widths]

    # Edits

    def with_cell(self, row: int, column: int, text: str) -> Table:
        self.cell(row, column)  # IndexError for a cell that is not there
        cells = list(self.rows[row])
        cells[column] = clean_cell(text)
        return replace(self, rows=(*self.rows[:row], tuple(cells), *self.rows[row + 1 :]))

    def insert_row(self, index: int) -> Table:
        """An empty row at ``index`` (0..row_count)."""
        if not 0 <= index <= self.row_count:
            raise IndexError(f"row {index} is outside 0..{self.row_count}")
        empty = ("",) * self.column_count
        return replace(self, rows=(*self.rows[:index], empty, *self.rows[index:]))

    def remove_row(self, index: int) -> Table:
        """The table without row ``index``. Raises ``ValueError`` for the last row."""
        self.rows[index]
        if self.row_count == 1:
            raise ValueError("a table keeps at least one row")
        return replace(self, rows=self.rows[:index] + self.rows[index + 1 :])

    def insert_column(self, index: int) -> Table:
        """An empty column at ``index`` (0..column_count)."""
        if not 0 <= index <= self.column_count:
            raise IndexError(f"column {index} is outside 0..{self.column_count}")
        return replace(
            self,
            rows=tuple((*r[:index], "", *r[index:]) for r in self.rows),
            widths=(*self.widths[:index], None, *self.widths[index:]),
        )

    def remove_column(self, index: int) -> Table:
        """The table without column ``index``. Raises ``ValueError`` for the last column."""
        self.rows[0][index]
        if self.column_count == 1:
            raise ValueError("a table keeps at least one column")
        return replace(
            self,
            rows=tuple(r[:index] + r[index + 1 :] for r in self.rows),
            widths=self.widths[:index] + self.widths[index + 1 :],
        )

    def with_widths(self, widths: Sequence[float | None]) -> Table:
        """The table with these column widths (None: a share of the room left)."""
        return replace(self, widths=tuple(clean_width(width) for width in widths))

    def with_header(self, header: bool) -> Table:
        return replace(self, header=header)


@lru_cache(maxsize=64)
def _read(text: str) -> Table:
    """``Table.from_json``. The last tables read are kept: a key typed in a cell reads the
    same content several times over."""
    try:
        data = json.loads(text)
        rows = data["rows"]
        header = data.get("header", False)
        if not isinstance(rows, list) or not isinstance(header, bool):
            raise ValueError
        width = max((len(r) for r in rows if isinstance(r, list)), default=0)
        cells = tuple(
            tuple(clean_cell(str(c)) for c in row) + ("",) * (width - len(row))
            for row in rows
            if isinstance(row, list)
        )
        return Table(cells, header=header, widths=_read_widths(data.get("widths"), width))
    except (ValueError, TypeError, KeyError, AttributeError):
        return Table(((clean_cell(text),),), header=False)


def _read_widths(found: object, columns: int) -> Widths:
    """The widths in a table's JSON; one that makes no sense counts as not sized."""
    given = found if isinstance(found, list) else []
    widths = [
        clean_width(float(w))
        if isinstance(w, int | float) and not isinstance(w, bool) and math.isfinite(w)
        else None
        for w in given[:columns]
    ]
    return tuple(widths) + (None,) * (columns - len(widths))


def node_text(node: Node) -> str:
    """The text a node shows: its content, or a table's cell text (never its JSON)."""
    if node.type is NodeType.TABLE:
        return Table.from_json(node.content).cell_text()
    return node.content

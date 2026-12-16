"""Tables (task 6.9): one node holding a grid of plain-text cells. Must not import Qt.

A table node's ``content`` is JSON: ``{"header": true, "rows": [["a", "b"], ["c", "d"]]}``.
``header`` says the first row is a header row. Every row has the same number of cells, and
there is always at least one row and one column. A cell is one line of plain text: no
merged cells, no per-cell style, no line breaks (a newline typed or pasted becomes a space).
A table never has children.

Search, reading time and plain-text copies read the cell text (``cell_text``), never the
JSON: the cells in reading order (row by row, left to right), one per line. The database's
full-text index is built from the same text (migration 10).

Every edit here returns a new ``Table``; ``core.toolbar`` turns them into undoable commands.
"""

from __future__ import annotations

import json
from collections.abc import Iterator
from dataclasses import dataclass, replace
from typing import Final

from notes_helper.core.model import Node, NodeType

NEW_ROWS: Final = 3  # a new table: a header row and two rows
NEW_COLUMNS: Final = 3
CELL_SEPARATOR: Final = "\n"  # between cells in ``cell_text``


def clean_cell(text: str) -> str:
    """A cell holds one line: line breaks and tabs become spaces."""
    return " ".join(text.replace("\t", " ").splitlines()) if text else ""


@dataclass(frozen=True)
class Table:
    rows: tuple[tuple[str, ...], ...]
    header: bool = True

    def __post_init__(self) -> None:
        if not self.rows or not self.rows[0]:
            raise ValueError("a table needs at least one row and one column")
        width = len(self.rows[0])
        if any(len(row) != width for row in self.rows):
            raise ValueError("every row of a table needs the same number of cells")

    @classmethod
    def new(cls, rows: int = NEW_ROWS, columns: int = NEW_COLUMNS) -> Table:
        return cls(tuple(("",) * columns for _ in range(rows)), header=True)

    @classmethod
    def from_json(cls, text: str) -> Table:
        """Read a table node's content. Anything that is not a valid table (a broken or
        hand-edited value) reads as a one-cell table holding the text, never an error."""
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
            return cls(cells, header=header)
        except (ValueError, TypeError, KeyError, AttributeError):
            return cls(((clean_cell(text),),), header=False)

    def to_json(self) -> str:
        return json.dumps(
            {"header": self.header, "rows": [list(row) for row in self.rows]},
            ensure_ascii=False,
        )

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
        """Every cell's text in reading order, one per line: what search sees."""
        return CELL_SEPARATOR.join(text for _, _, text in self.cells())

    def cell_at(self, offset: int) -> tuple[int, int, int]:
        """The cell holding ``offset`` of ``cell_text``: (row, column, offset in the cell).
        An offset on a separator belongs to the cell before it."""
        start = 0
        last = (0, 0, 0)
        for r, c, text in self.cells():
            if offset <= start + len(text):
                return r, c, max(offset - start, 0)
            last = (r, c, len(text))
            start += len(text) + len(CELL_SEPARATOR)
        return last

    def offset_of(self, row: int, column: int) -> int:
        """Where the cell starts in ``cell_text``."""
        start = 0
        for r, c, text in self.cells():
            if (r, c) == (row, column):
                return start
            start += len(text) + len(CELL_SEPARATOR)
        raise IndexError(f"no cell ({row}, {column})")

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
        return replace(self, rows=tuple((*r[:index], "", *r[index:]) for r in self.rows))

    def remove_column(self, index: int) -> Table:
        """The table without column ``index``. Raises ``ValueError`` for the last column."""
        self.rows[0][index]
        if self.column_count == 1:
            raise ValueError("a table keeps at least one column")
        return replace(self, rows=tuple(r[:index] + r[index + 1 :] for r in self.rows))

    def with_header(self, header: bool) -> Table:
        return replace(self, header=header)


def node_text(node: Node) -> str:
    """The text a node shows: its content, or a table's cell text (never its JSON)."""
    if node.type is NodeType.TABLE:
        return Table.from_json(node.content).cell_text()
    return node.content

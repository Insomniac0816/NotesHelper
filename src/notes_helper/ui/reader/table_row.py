"""A table node (task 6.9), drawn as one light widget like every other row.

The cells are painted, not widgets: equal-width columns across the text area, each cell's
text wrapped inside it, every row of the table as tall as its tallest cell. A header row is
bold on a raised background. A table never has children, so it has no chevron or badge.

The row's ``text`` is the table's cell text (``Table.cell_text``), so search spans and
cursor positions index it as they index any row's text: a position picks a cell and a
place inside it. In edit mode the view puts a cell editor over the cell being edited
(``cell``, ``editor_rect``); clicking a cell edits that cell.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QPainter,
    QPen,
    QTextCharFormat,
    QTextLayout,
    QTextOption,
)
from PySide6.QtWidgets import QWidget

from notes_helper.core.marks import Marks
from notes_helper.core.model import Node, TreeNode
from notes_helper.core.table import Table
from notes_helper.ui.reader.node_row import (
    LEADING,
    NodeRow,
    RowHost,
    RowKind,
    TagMode,
    _cursor_x,
)
from notes_helper.ui.theme import current_tokens

CELL_PAD_X: Final = 8
CELL_PAD_Y: Final = 4
GRID_RADIUS: Final = 6.0


@dataclass(frozen=True)
class _Grid:
    """The table laid out for one text width."""

    column_width: float
    tops: tuple[float, ...]  # each table row's top, from the grid's top
    heights: tuple[float, ...]
    layouts: tuple[tuple[QTextLayout, ...], ...]  # [row][column]

    @property
    def height(self) -> float:
        return self.tops[-1] + self.heights[-1] if self.tops else 0.0


class TableRow(NodeRow):
    def __init__(
        self,
        item: TreeNode,
        host: RowHost,
        *,
        indent: int = 0,
        text_size: int = 16,
        font_family: str | None = None,
        show_page: bool = True,
        editing: bool = False,
        handles: bool = True,
        tags: TagMode = TagMode.HOVER,
        leading: float = LEADING,
        parent: QWidget | None = None,
    ) -> None:
        self._table = Table.from_json(item.node.content)
        self._cell = (0, 0)  # the cell being edited, or the last one edited
        self._grid: tuple[int, _Grid] | None = None
        super().__init__(
            item,
            RowKind.LINE,
            host,
            indent=indent,
            text_size=text_size,
            font_family=font_family,
            show_page=show_page,
            editing=editing,
            handles=handles,
            tags=tags,
            leading=leading,
            parent=parent,
        )
        self.setAccessibleName(self._accessible_name())

    # State

    @property
    def table(self) -> Table:
        return self._table

    @property
    def text(self) -> str:
        """The cell text, one cell per line: what search and cursor positions index."""
        return self._table.cell_text()

    @property
    def marks(self) -> Marks:
        return ()

    @property
    def cell(self) -> tuple[int, int]:
        """(row, column) of the cell being edited, or last edited."""
        return self._cell

    def set_cell(self, row: int, column: int) -> None:
        row = min(max(row, 0), self._table.row_count - 1)
        column = min(max(column, 0), self._table.column_count - 1)
        if (row, column) != self._cell:
            self._cell = (row, column)
            self.update()

    def set_node(self, node: Node) -> None:
        super().set_node(node)
        self.setAccessibleName(self._accessible_name())

    def set_place(self, item: TreeNode, kind: RowKind, indent: int) -> bool:
        changed = super().set_place(item, kind, indent)
        self.setAccessibleName(self._accessible_name())
        return changed

    def _node_changed(self, old: Node) -> None:
        self._table = Table.from_json(self._item.node.content)
        self.set_cell(*self._cell)  # still inside a table that shrank

    def _accessible_name(self) -> str:
        t = self._table
        return f"Table, {t.row_count} by {t.column_count}"

    def _forget_layout(self) -> None:
        super()._forget_layout()
        self._grid = None

    # Geometry

    def _cell_font(self, row: int) -> QFont:
        font = QFont(self._font)
        if row == 0 and self._table.header:
            font.setWeight(QFont.Weight.DemiBold)
        return font

    def _layout_grid(self, width: float) -> _Grid:
        key = round(width)
        if self._grid is not None and self._grid[0] == key:
            return self._grid[1]
        table = self._table
        column_width = width / table.column_count
        wrap = max(column_width - 2 * CELL_PAD_X, 10.0)
        leading = round(self._font.pixelSize() * self._leading)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        tops: list[float] = []
        heights: list[float] = []
        layouts: list[tuple[QTextLayout, ...]] = []
        y = 0.0
        for r, cells in enumerate(table.rows):
            font = self._cell_font(r)
            row_layouts = []
            tallest = QFontMetricsF(font).height() + leading
            for text in cells:
                layout = QTextLayout(text, font)
                layout.setTextOption(option)
                h = 0.0
                layout.beginLayout()
                while True:
                    line = layout.createLine()
                    if not line.isValid():
                        break
                    line.setLeadingIncluded(True)
                    line.setLineWidth(wrap)
                    line.setPosition(QPointF(0, h + leading // 2))
                    h += line.height() + leading
                layout.endLayout()
                tallest = max(tallest, h)
                row_layouts.append(layout)
            layouts.append(tuple(row_layouts))
            tops.append(y)
            heights.append(tallest + 2 * CELL_PAD_Y)
            y += heights[-1]
        grid = _Grid(column_width, tuple(tops), tuple(heights), tuple(layouts))
        self._grid = (key, grid)
        return grid

    def _current_grid(self) -> _Grid:
        return self._layout_grid(self._text_width(self.width()))

    def _content_height(self, width: int) -> float:
        return self._layout_grid(self._text_width(width)).height

    def _first_line_box(self) -> QRectF:
        top, _ = self._padding()
        grid = self._current_grid()
        return QRectF(0, top, self.width(), grid.heights[0])

    def _text_origin(self) -> QPointF:
        top, _ = self._padding()
        return QPointF(float(self._text_left()), float(top))

    def cell_rect(self, row: int, column: int) -> QRectF:
        """The cell's box, in row coordinates."""
        grid = self._current_grid()
        origin = self._text_origin()
        return QRectF(
            origin.x() + column * grid.column_width,
            origin.y() + grid.tops[row],
            grid.column_width,
            grid.heights[row],
        )

    def cell_text_rect(self, row: int, column: int) -> QRectF:
        """Where the cell's text is drawn: inside its padding, as tall as the text."""
        box = self.cell_rect(row, column)
        layout = self._current_grid().layouts[row][column]
        leading = round(self._font.pixelSize() * self._leading)
        lines = [layout.lineAt(i) for i in range(layout.lineCount())]
        height = sum(line.height() + leading for line in lines)
        if not lines:
            height = QFontMetricsF(self._cell_font(row)).height() + leading
        return QRectF(
            box.x() + CELL_PAD_X,
            box.y() + CELL_PAD_Y,
            max(box.width() - 2 * CELL_PAD_X, 10.0),
            height,
        )

    def cell_font(self, row: int) -> QFont:
        return self._cell_font(row)

    def editor_rect(self) -> QRectF:
        return self.cell_text_rect(*self._cell)

    def cell_at(self, point: QPointF) -> tuple[int, int]:
        """The cell under ``point`` (row coordinates), or the nearest one."""
        grid = self._current_grid()
        origin = self._text_origin()
        column = int((point.x() - origin.x()) // max(grid.column_width, 1.0))
        y = point.y() - origin.y()
        row = next((r for r, top in enumerate(grid.tops) if y < top + grid.heights[r]), -1)
        if row < 0:
            row = self._table.row_count - 1
        column = min(max(column, 0), self._table.column_count - 1)
        return row, column

    def span_rect(self, start: int, length: int) -> QRectF:
        row, column, at = self._table.cell_at(start)
        layout = self._current_grid().layouts[row][column]
        text_size = len(self._table.cell(row, column))
        end = min(at + length, text_size)
        line = layout.lineForTextPosition(at)
        if not line.isValid() or end <= at:
            return QRectF()
        end = min(end, line.textStart() + line.textLength())
        x1, x2 = _cursor_x(line, at), _cursor_x(line, end)
        box = self.cell_text_rect(row, column)
        return QRectF(box.x() + x1, box.y() + line.y(), x2 - x1, line.height())

    def badge_rect(self) -> QRectF:
        return QRectF()

    # Painting

    def _paint_content(self, painter: QPainter) -> None:
        tokens = current_tokens()
        grid = self._current_grid()
        table = self._table
        origin = self._text_origin()
        outer = QRectF(origin.x(), origin.y(), grid.column_width * table.column_count, grid.height)
        painter.save()
        if table.header:
            painter.setClipRect(outer.adjusted(0, 0, 0, -(grid.height - grid.heights[0])))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.surface_raised))
            painter.drawRoundedRect(outer, GRID_RADIUS, GRID_RADIUS)
            painter.setClipping(False)
        painter.setPen(QPen(QColor(tokens.border), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(outer.adjusted(0.5, 0.5, -0.5, -0.5), GRID_RADIUS, GRID_RADIUS)
        for top in grid.tops[1:]:
            y = round(origin.y() + top) + 0.5
            painter.drawLine(QPointF(outer.left(), y), QPointF(outer.right(), y))
        for c in range(1, table.column_count):
            x = round(origin.x() + c * grid.column_width) + 0.5
            painter.drawLine(QPointF(x, outer.top()), QPointF(x, outer.bottom()))
        painter.restore()
        painter.setPen(self._text_colour())
        for r, c, text in table.cells():
            if self._editor_active and (r, c) == self._cell:
                continue  # the cell editor shows it
            box = self.cell_text_rect(r, c)
            ranges = self._cell_highlights(table.offset_of(r, c), len(text))
            grid.layouts[r][c].draw(painter, box.topLeft(), ranges)

    def _cell_highlights(self, offset: int, size: int) -> list[QTextLayout.FormatRange]:
        """The search matches inside one cell, as selections over its laid-out text."""
        tokens = current_tokens()
        ranges = []
        for index, (start, length) in enumerate(self._highlights):
            begin, end = max(start - offset, 0), min(start + length - offset, size)
            if end <= begin:
                continue
            look = QTextCharFormat()
            if index == self._current_highlight:
                look.setBackground(QColor(tokens.match_current_bg))
                look.setForeground(QColor(tokens.on_match_current))
            else:
                look.setBackground(QColor(tokens.match_bg))
            span = QTextLayout.FormatRange()
            span.start, span.length, span.format = begin, end - begin, look
            ranges.append(span)
        return ranges

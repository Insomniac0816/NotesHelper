"""A table node (task 6.9), drawn as one light widget like every other row.

The cells are painted, not widgets: each cell's text wrapped inside its column, every row of
the table as tall as its tallest cell. A header row is bold on a raised background. A table
never has children, so it has no chevron or badge.

The row's ``text`` is the table's cell text (``Table.cell_text``), so search spans and
cursor positions index it as they index any row's text: a position picks a cell and a
place inside it. In edit mode the view puts a cell editor over the cell being edited
(``cell``, ``editor_rect``); clicking a cell edits that cell.

Large tables (task 8.12): a cell's text is laid out once and kept (``_cells``) until its text,
font or width changes, so a key lays out one cell; only the cells in view are painted.

Widths (task 8.12): the columns share the text area, except the ones sized by hand
(``Table.column_widths``). In edit mode a column's right border can be dragged, or
double-clicked to fit the column to its text; the row menu does the same from the keyboard.
A table wider than the text area scrolls sideways inside its row: by the thin bar under it,
Shift+wheel or a trackpad, Shift+Left and Shift+Right on the row, and by itself to the cell
being edited or the current search match.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Final

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QTextCharFormat,
    QTextLayout,
    QTextOption,
    QWheelEvent,
)
from PySide6.QtWidgets import QApplication, QWidget

from notes_helper.core import design_scale
from notes_helper.core.marks import Marks
from notes_helper.core.model import Node, TreeNode
from notes_helper.core.table import MIN_WIDTH, Table, Widths, clean_width
from notes_helper.ui.note_font import NoteFonts, language_ranges
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.row_host import RowHost
from notes_helper.ui.reader.row_look import LEADING, RowKind, TagMode, layout_text
from notes_helper.ui.reader.row_text import caret_in, cursor_x, index_in, on_line, selected_range
from notes_helper.ui.theme import current_tokens

CELL_PAD_X: Final = 8
CELL_PAD_Y: Final = 4
GRID_RADIUS: Final = float(design_scale.SMALL)
BORDER_GRAB: Final = 4.0  # how near a column's border the pointer takes hold of it
FIT_SLACK: Final = 2.0  # a fitted column's spare room, so rounding never wraps its text
BAR_ROOM: Final = 14  # under a table that scrolls sideways, for its bar
BAR_HEIGHT: Final = 6.0
BAR_MIN_THUMB: Final = 28.0
BAR_IDLE_ALPHA: Final = 130  # of 255, while the pointer is not on it
SIDE_STEP: Final = 60.0  # one Shift+Left or Shift+Right, or a notch of the wheel
WHEEL_NOTCH: Final = 120
BORDER_TIP: Final = "Drag to change the column's width. Double-click to fit its text."


@dataclass(frozen=True)
class _Cell:
    """A cell's text laid out for its column."""

    layout: QTextLayout
    height: float


@dataclass(frozen=True)
class _Grid:
    """The table laid out for one text width."""

    room: float  # the width there is for it
    lefts: tuple[float, ...]  # each column's left edge, then the last one's right edge
    tops: tuple[float, ...]  # each table row's top, from the grid's top
    heights: tuple[float, ...]
    cells: tuple[tuple[_Cell, ...], ...]  # [row][column]

    @property
    def width(self) -> float:
        return self.lefts[-1]

    @property
    def height(self) -> float:
        return self.tops[-1] + self.heights[-1]

    @property
    def overflow(self) -> float:
        """How far the table runs past the room there is: how far it scrolls."""
        over = self.width - self.room
        return over if over > 0.5 else 0.0


@dataclass
class _Resize:
    """A column's right border being dragged."""

    column: int
    grab: float  # from the border to where it was taken hold of
    pressed_at: float
    shown: tuple[float, ...]  # every column's width as it was, in px
    moved: bool = False


class TableRow(NodeRow):
    def __init__(
        self,
        item: TreeNode,
        host: RowHost,
        *,
        indent: int = 0,
        text_size: int = 16,
        fonts: NoteFonts | None = None,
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
        self._cells: dict[tuple[str, str, int, float], _Cell] = {}  # laid out, by what shows
        self._scroll = 0.0  # how far the table is scrolled sideways
        self._resize: _Resize | None = None
        self._dragged_widths: Widths | None = None  # shown while a border is dragged
        self._bar_grab: float | None = None  # the bar is dragged: from its thumb's left
        self._bar_hover = False
        self._painted = QRectF()  # the part of the row being painted
        super().__init__(
            item,
            RowKind.LINE,
            host,
            indent=indent,
            text_size=text_size,
            fonts=fonts,
            show_page=show_page,
            editing=editing,
            handles=handles,
            tags=tags,
            leading=leading,
            parent=parent,
        )
        self.setAccessibleName(self._accessible_name())

    # State

    def set_fonts(self, fonts: NoteFonts) -> None:
        self._cells = {}  # kept by the row's font, which does not say which language has which
        super().set_fonts(fonts)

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
        self._resize, self._dragged_widths = None, None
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

    def _shown_table(self) -> Table:
        """The table, with the widths a border drag gives it so far."""
        widths = self._dragged_widths
        return self._table if widths is None else self._table.with_widths(widths)

    def _layout_grid(self, width: float) -> _Grid:
        key = round(width)
        if self._grid is not None and self._grid[0] == key:
            return self._grid[1]
        table = self._shown_table()
        columns = table.column_widths(width, self._font.pixelSize())
        lefts = [0.0]
        for column in columns:
            lefts.append(lefts[-1] + column)
        wraps = [max(column - 2 * CELL_PAD_X, 10.0) for column in columns]
        leading = self.leading
        fonts = {r: self._cell_font(r) for r in range(min(table.row_count, 2))}
        looks = {r: (f.key(), QFontMetricsF(f).height() + leading) for r, f in fonts.items()}
        kept = self._cells
        used: dict[tuple[str, str, int, float], _Cell] = {}
        tops: list[float] = []
        heights: list[float] = []
        rows: list[tuple[_Cell, ...]] = []
        y = 0.0
        for r, texts in enumerate(table.rows):
            look = min(r, 1)  # every row under the first looks the same
            font_key, one_line = looks[look]
            cells = []
            for text, wrap in zip(texts, wraps, strict=True):
                place = (text, font_key, leading, wrap)
                cell = used.get(place) or kept.get(place)
                if cell is None:
                    cell = self._layout_cell(text, fonts[look], leading, wrap, self._fonts)
                used[place] = cell
                cells.append(cell)
            rows.append(tuple(cells))
            tops.append(y)
            heights.append(max(one_line, *(cell.height for cell in cells)) + 2 * CELL_PAD_Y)
            y += heights[-1]
        self._cells = used
        grid = _Grid(width, tuple(lefts), tuple(tops), tuple(heights), tuple(rows))
        self._grid = (key, grid)
        return grid

    @staticmethod
    def _layout_cell(
        text: str, font: QFont, leading: int, wrap: float, languages: NoteFonts
    ) -> _Cell:
        layout = QTextLayout(layout_text(text), font)
        formats = language_ranges(text, languages)
        if formats:
            layout.setFormats(formats)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        height = 0.0
        layout.beginLayout()
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            line.setLeadingIncluded(True)
            line.setLineWidth(wrap)
            line.setPosition(QPointF(0, height + leading // 2))
            height += line.height() + leading
        layout.endLayout()
        return _Cell(layout, height)

    def _current_grid(self) -> _Grid:
        return self._layout_grid(self._text_width(self.width()))

    def _content_height(self, width: int) -> float:
        grid = self._layout_grid(self._text_width(width))
        return grid.height + (BAR_ROOM if grid.overflow else 0)

    def _first_line_box(self) -> QRectF:
        top, _ = self._padding()
        grid = self._current_grid()
        return QRectF(0, top, self.width(), grid.heights[0])

    def _text_origin(self) -> QPointF:
        top, _ = self._padding()
        return QPointF(float(self._text_left()), float(top))

    def cell_rect(self, row: int, column: int) -> QRectF:
        """The cell's box, in row coordinates (some of it out of sight if the table is
        scrolled sideways)."""
        grid = self._current_grid()
        origin = self._text_origin()
        return QRectF(
            origin.x() + grid.lefts[column] - self.scroll_x,
            origin.y() + grid.tops[row],
            grid.lefts[column + 1] - grid.lefts[column],
            grid.heights[row],
        )

    def cell_text_rect(self, row: int, column: int) -> QRectF:
        """Where the cell's text is drawn: inside its padding, as tall as the text."""
        box = self.cell_rect(row, column)
        height = self._current_grid().cells[row][column].height
        if not height:
            height = QFontMetricsF(self._cell_font(row)).height() + self.leading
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
        column = bisect_right(grid.lefts, point.x() - origin.x() + self.scroll_x) - 1
        row = bisect_right(grid.tops, point.y() - origin.y()) - 1
        return (
            min(max(row, 0), self._table.row_count - 1),
            min(max(column, 0), self._table.column_count - 1),
        )

    def span_rect(self, start: int, length: int) -> QRectF:
        row, column, at = self._table.cell_at(start)
        layout = self._current_grid().cells[row][column].layout
        text_size = len(self._table.cell(row, column))
        end = min(at + length, text_size)
        line = layout.lineForTextPosition(at)
        if not line.isValid() or end <= at:
            return QRectF()
        end = min(end, line.textStart() + line.textLength())
        x1, x2 = cursor_x(line, at), cursor_x(line, end)
        box = self.cell_text_rect(row, column)
        return QRectF(box.x() + x1, box.y() + line.y(), x2 - x1, line.height())

    # Text selected while reading (task 9.28): inside one cell, or the whole table

    def index_at(self, point: QPointF) -> int:
        row, column = self.cell_at(point)
        layout = self._current_grid().cells[row][column].layout
        at = point - self.cell_text_rect(row, column).topLeft()
        return self._table.offset_of(row, column) + index_in(
            layout, at, self._table.cell(row, column)
        )

    def caret_rect(self, index: int) -> QRectF:
        row, column, at = self._table.cell_at(index)
        layout = self._current_grid().cells[row][column].layout
        caret = caret_in(layout, self._table.cell(row, column), at)
        return caret.translated(self.cell_text_rect(row, column).topLeft())

    def on_text(self, point: QPointF) -> bool:
        if not self.view_rect().contains(point):
            return False
        row, column = self.cell_at(point)
        layout = self._current_grid().cells[row][column].layout
        return on_line(layout, point - self.cell_text_rect(row, column).topLeft())

    def badge_rect(self) -> QRectF:
        return QRectF()

    # Scrolling sideways

    @property
    def scroll_x(self) -> float:
        """How far the table is scrolled sideways, in px (0 if it fits)."""
        if self._resize is not None:
            return self._scroll  # the border stays under the pointer as the table shrinks
        return min(self._scroll, self._current_grid().overflow)

    def view_rect(self) -> QRectF:
        """The part of the row the table shows in, its bar left out."""
        grid = self._current_grid()
        origin = self._text_origin()
        return QRectF(origin.x(), origin.y(), min(grid.room, grid.width), grid.height)

    def scroll_to_x(self, x: float) -> bool:
        """Scroll sideways to ``x``, as far as the table goes. False if it was there."""
        old = self.scroll_x
        self._scroll = min(max(x, 0.0), self._current_grid().overflow)
        if self._scroll == old:
            return False
        self.update()
        self._host.table_moved(self)
        return True

    def show_cell(self, cursor_x: float = 0.0) -> bool:
        """Scroll sideways just enough to show the cell being edited; if it is wider than
        the room, the part around ``cursor_x`` (from the start of its text). False if it
        showed already."""
        column = self._cell[1]
        grid = self._current_grid()
        left, right = grid.lefts[column], grid.lefts[column + 1]
        if right - left > grid.room:
            at = left + CELL_PAD_X + cursor_x
            left, right = max(at - SIDE_STEP / 2, left), min(at + SIDE_STEP / 2, right)
        return self._show_part(left, right)

    def _show_part(self, left: float, right: float) -> bool:
        x, room = self.scroll_x, self._current_grid().room
        return self.scroll_to_x(min(max(x, right - room), left))

    def set_highlights(self, spans: Sequence[tuple[int, int]], current: int | None = None) -> None:
        super().set_highlights(spans, current)
        if current is None or not 0 <= current < len(spans):
            return
        rect = self.span_rect(*spans[current])  # the match Enter went to scrolls into view
        if not rect.isNull():
            left = rect.left() - self._text_origin().x() + self.scroll_x
            self._show_part(left - CELL_PAD_X, left + rect.width() + CELL_PAD_X)

    def bar_rect(self) -> QRectF:
        """The sideways scroll bar under the table, empty if the table fits."""
        grid = self._current_grid()
        if not grid.overflow:
            return QRectF()
        origin = self._text_origin()
        top = origin.y() + grid.height + (BAR_ROOM - BAR_HEIGHT) / 2
        return QRectF(origin.x(), top, grid.room, BAR_HEIGHT)

    def thumb_rect(self) -> QRectF:
        bar, grid = self.bar_rect(), self._current_grid()
        if bar.isNull():
            return QRectF()
        width = max(bar.width() * grid.room / grid.width, min(BAR_MIN_THUMB, bar.width()))
        left = bar.left() + (bar.width() - width) * self.scroll_x / grid.overflow
        return QRectF(left, bar.top(), width, bar.height())

    def _on_bar(self, point: QPointF) -> bool:
        bar = self.bar_rect()
        return not bar.isNull() and bar.adjusted(0, -4, 0, 4).contains(point)

    def _drag_bar(self, x: float) -> None:
        bar, thumb = self.bar_rect(), self.thumb_rect()
        travel = bar.width() - thumb.width()
        if self._bar_grab is not None and travel > 0:
            share = (x - self._bar_grab - bar.left()) / travel
            self.scroll_to_x(share * self._current_grid().overflow)

    def wheelEvent(self, event: QWheelEvent) -> None:
        """Shift+wheel, or a sideways swipe on a trackpad. Up and down stay the page's."""
        pixels, angle = event.pixelDelta(), event.angleDelta()
        if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            # A wheel the system already turned sideways gives x; a plain one gives y.
            delta = (pixels.x() or pixels.y()) or (
                (angle.x() or angle.y()) / WHEEL_NOTCH * SIDE_STEP
            )
        elif abs(angle.x()) > abs(angle.y()):
            delta = pixels.x() or angle.x() / WHEEL_NOTCH * SIDE_STEP
        else:
            delta = 0
        if not delta or not self._current_grid().overflow:
            event.ignore()
            return
        self.scroll_to_x(self.scroll_x - delta)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if key == Qt.Key.Key_Escape and self._resize is not None:
            self._end_resize(keep=False)
            event.accept()
            return
        sideways = key in (Qt.Key.Key_Left, Qt.Key.Key_Right)
        if sideways and mods == Qt.KeyboardModifier.ShiftModifier:
            step = SIDE_STEP if key == Qt.Key.Key_Right else -SIDE_STEP
            self.scroll_to_x(self.scroll_x + step)
            event.accept()
            return
        super().keyPressEvent(event)

    # Column widths

    def shown_width(self, column: int) -> float:
        """A column's width now, as a multiple of the text size."""
        lefts = self._current_grid().lefts
        return (lefts[column + 1] - lefts[column]) / self._font.pixelSize()

    def fitted_width(self, column: int) -> float:
        """The width that holds a column's longest line on one line, but never more than
        the room there is: a multiple of the text size."""
        widest = 0.0
        body, head = QFontMetricsF(self._cell_font(1)), QFontMetricsF(self._cell_font(0))
        for r, texts in enumerate(self._table.rows):
            metrics = body if r else head
            for line in texts[column].split("\n"):
                widest = max(widest, metrics.horizontalAdvance(line))
        px = min(math.ceil(widest) + 2 * CELL_PAD_X + FIT_SLACK, self._current_grid().room)
        return clean_width(px / self._font.pixelSize()) or MIN_WIDTH

    def border_at(self, point: QPointF) -> int | None:
        """Edit mode: the column whose right border is under ``point``, if any."""
        view = self.view_rect().adjusted(0, 0, BORDER_GRAB, 0)
        if not self._editing or not view.contains(point):
            return None
        x = point.x() - view.left() + self.scroll_x
        edges = self._current_grid().lefts[1:]
        near = min(range(len(edges)), key=lambda c: abs(edges[c] - x))
        return near if abs(edges[near] - x) <= BORDER_GRAB else None

    def _drag_border(self, x: float) -> None:
        """The border goes with the pointer. The columns left of it keep the width they
        show, or a shared one would take up the change and move the border away."""
        drag = self._resize
        if drag is None:
            return
        if not drag.moved and abs(x - drag.pressed_at) < QApplication.startDragDistance() / 2:
            return
        drag.moved = True
        size = self._font.pixelSize()
        left = self._text_origin().x() + sum(drag.shown[: drag.column]) - self.scroll_x
        kept = tuple(clean_width(px / size) for px in drag.shown[: drag.column])
        new = clean_width((x - drag.grab - left) / size)
        widths = (*kept, new, *self._table.widths[drag.column + 1 :])
        if widths != self._dragged_widths:
            self._dragged_widths = widths
            self._relayout_table()

    def _relayout_table(self) -> None:
        self._forget_layout()
        self.updateGeometry()
        self.update()
        self._host.table_moved(self)

    def _end_resize(self, *, keep: bool) -> None:
        widths = self._dragged_widths if keep else None
        dragged = self._dragged_widths is not None
        self._scroll, self._resize, self._dragged_widths = self.scroll_x, None, None
        if dragged:
            self._relayout_table()
        self._host.table_released(self, widths)

    # The mouse

    def mousePressEvent(self, event: QMouseEvent) -> None:
        point = event.position()
        plain = event.button() == Qt.MouseButton.LeftButton and not event.modifiers()
        if plain and self._on_bar(point):
            thumb = self.thumb_rect()
            inside = thumb.left() <= point.x() <= thumb.right()
            self._bar_grab = point.x() - thumb.left() if inside else thumb.width() / 2
            self._drag_bar(point.x())
            self.update()
            event.accept()
            return
        column = self.border_at(point) if plain else None
        if column is not None:
            lefts = self._current_grid().lefts
            shown = tuple(b - a for a, b in pairwise(lefts))
            border = self._text_origin().x() + lefts[column + 1] - self.scroll_x
            self._scroll = self.scroll_x
            self._resize = _Resize(column, point.x() - border, point.x(), shown)
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        point = event.position()
        if self._bar_grab is not None:
            self._drag_bar(point.x())
            event.accept()
            return
        if self._resize is not None:
            self._drag_border(point.x())
            event.accept()
            return
        super().mouseMoveEvent(event)
        if self._input.press_at is not None:
            return  # the row is dragged by its handle
        on_bar = self._on_bar(point)
        if on_bar != self._bar_hover:
            self._bar_hover = on_bar
            self.update()
        if self.border_at(point) is not None:
            self.setCursor(Qt.CursorShape.SplitHCursor)
            self.setToolTip(BORDER_TIP)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            if self._bar_grab is not None:
                self._bar_grab = None
                self.update()
                self._host.table_released(self, None)
                event.accept()
                return
            if self._resize is not None:
                self._end_resize(keep=True)
                event.accept()
                return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        plain = event.button() == Qt.MouseButton.LeftButton and not event.modifiers()
        column = self.border_at(event.position()) if plain else None
        if column is None:
            super().mouseDoubleClickEvent(event)
            return
        widths = list(self._table.widths)
        widths[column] = self.fitted_width(column)
        self._host.table_released(self, tuple(widths))
        event.accept()

    def leaveEvent(self, event: object) -> None:
        self._bar_hover = False
        super().leaveEvent(event)

    # Painting

    def paintEvent(self, event: QPaintEvent) -> None:
        self._painted = QRectF(event.rect())
        super().paintEvent(event)

    def _paint_content(self, painter: QPainter) -> None:
        tokens = current_tokens()
        grid = self._current_grid()
        table = self._table
        origin = self._text_origin()
        view = self.view_rect()
        left = origin.x() - self.scroll_x
        outer = QRectF(left, origin.y(), grid.width, grid.height)
        painter.save()
        if grid.overflow or self._resize is not None:
            painter.setClipRect(view)
        if table.header:
            painter.save()
            head = QRectF(outer.left(), outer.top(), outer.width(), grid.heights[0])
            painter.setClipRect(head, Qt.ClipOperation.IntersectClip)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.surface_raised))
            painter.drawRoundedRect(outer, GRID_RADIUS, GRID_RADIUS)
            painter.restore()
        painter.setPen(QPen(QColor(tokens.border), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(outer.adjusted(0.5, 0.5, -0.5, -0.5), GRID_RADIUS, GRID_RADIUS)
        seen = self._painted.intersected(view)
        first = max(bisect_right(grid.tops, seen.top() - origin.y()) - 1, 0)
        last = bisect_right(grid.tops, seen.bottom() - origin.y())
        for top in grid.tops[max(first, 1) : last + 1]:
            y = round(origin.y() + top) + 0.5
            painter.drawLine(QPointF(outer.left(), y), QPointF(outer.right(), y))
        for edge in grid.lefts[1:-1]:
            x = round(left + edge) + 0.5
            painter.drawLine(QPointF(x, outer.top()), QPointF(x, outer.bottom()))
        painter.setPen(self._text_colour())
        columns = range(
            max(bisect_right(grid.lefts, seen.left() - left) - 1, 0),
            min(bisect_right(grid.lefts, seen.right() - left), table.column_count),
        )
        for r in range(first, last):
            for c in columns:
                text = table.cell(r, c)
                if not text or (self._editor_active and (r, c) == self._cell):
                    continue  # nothing to draw, or the cell editor shows it
                place = QPointF(
                    left + grid.lefts[c] + CELL_PAD_X, origin.y() + grid.tops[r] + CELL_PAD_Y
                )
                ranges = self._cell_highlights(table.offset_of(r, c), len(text))
                if self._text_part is not None:
                    ranges += self._selected_in_cell(table.offset_of(r, c), text)
                grid.cells[r][c].layout.draw(painter, place, ranges)
        painter.restore()
        self._paint_bar(painter)

    def _paint_bar(self, painter: QPainter) -> None:
        thumb = self.thumb_rect()
        if thumb.isNull():
            return
        tokens = current_tokens()
        # Not the page's scroll bar colour: that one vanishes on a selected row's tint.
        colour = QColor(tokens.text_muted)
        if not self._bar_hover and self._bar_grab is None:
            colour.setAlpha(BAR_IDLE_ALPHA)
        painter.save()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        painter.drawRoundedRect(thumb, BAR_HEIGHT / 2, BAR_HEIGHT / 2)
        painter.restore()

    def _selected_in_cell(self, offset: int, text: str) -> list[QTextLayout.FormatRange]:
        start, end = self._text_part or (0, 0)
        start, end = max(start - offset, 0), min(end - offset, len(text))
        return [selected_range(text, start, end)] if start < end else []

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

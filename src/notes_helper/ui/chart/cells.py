"""The numbers of the chart pop-up (task 9.21), as a small table to type in.

Each cell is a text field of its own, so typing, an input method and a screen reader work as
in any field. Tab goes to the next cell and Enter, Up and Down to the one below or above
(``step_requested``). A right-click has what a table's row menu has. Undo and redo are the
pop-up's: a field would only know its own typing.
"""

from __future__ import annotations

from collections.abc import Callable
from itertools import pairwise
from typing import Final

from PySide6.QtCore import QEvent, QPoint, Qt, Signal
from PySide6.QtGui import QContextMenuEvent, QFocusEvent, QKeyEvent, QKeySequence, QResizeEvent
from PySide6.QtWidgets import QFrame, QGridLayout, QLineEdit, QMenu, QScrollArea, QWidget

from notes_helper.core.chart import MAX_CELL, Chart, ChartKind, ChartRead
from notes_helper.ui.graph.lines import is_redo

CELL_HEIGHT: Final = 38
LEAST_NAME: Final = 97  # px, the width of the first column
LEAST_NUMBER: Final = 57  # and of the others: with five of them, all of it still shows
MOST_NUMBER: Final = 118
LONG_NUMBER: Final = 150  # for one that needs the room
BESIDE_TEXT: Final = 28  # px in a cell that are not for its text
LEAST_HEIGHT: Final = 3 * CELL_HEIGHT
NAMES_HERE: Final = "Name"  # in the empty top row
NUMBERS_HERE: Final = "Numbers"


class ChartCell(QLineEdit):
    step_requested = Signal(int, int, int)  # its row and column, and 1 (down) or -1 (up)
    enter_pressed = Signal(int, int)
    undo_requested = Signal()
    redo_requested = Signal()
    menu_requested = Signal(int, int, QPoint)
    focused = Signal(int, int)

    def __init__(self, row: int, column: int, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("chartCell")
        self.setMaxLength(MAX_CELL)
        self.setFrame(False)
        self.place = (row, column)
        if column:
            self.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    def event(self, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.ShortcutOverride
            and isinstance(event, QKeyEvent)
            and (event.matches(QKeySequence.StandardKey.Undo) or is_redo(event))
        ):
            event.accept()
            return True
        return super().event(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        plain = not event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if event.matches(QKeySequence.StandardKey.Undo):
            self.undo_requested.emit()
        elif is_redo(event):
            self.redo_requested.emit()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if plain:
                self.enter_pressed.emit(*self.place)
            else:
                self.step_requested.emit(*self.place, -1)
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and plain:
            self.step_requested.emit(*self.place, 1 if key == Qt.Key.Key_Down else -1)
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        self.menu_requested.emit(*self.place, event.globalPos())
        event.accept()

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.focused.emit(*self.place)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if event.reason() != Qt.FocusReason.PopupFocusReason:
            self.deselect()


class ChartCells(QScrollArea):
    edited = Signal(int, int, str)
    step_requested = Signal(int, int, int)
    enter_pressed = Signal(int, int)
    undo_requested = Signal()
    redo_requested = Signal()
    menu_requested = Signal(int, int, QPoint)

    def __init__(self, width: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("chartCells")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedWidth(width)
        self._table = QFrame()
        self._table.setObjectName("chartTable")
        self._grid = QGridLayout(self._table)
        self._grid.setContentsMargins(1, 1, 1, 1)
        self._grid.setSpacing(1)  # the lines between the cells: the frame shows through
        self.setWidget(self._table)
        self.rows: list[list[ChartCell]] = []
        self.current = (1, 0)  # the cell typed in last
        self._widths = (LEAST_NAME, LEAST_NUMBER)  # of the names and of the numbers

    def cell(self, row: int, column: int) -> ChartCell:
        return self.rows[row][column]

    def show_chart(self, chart: Chart, read: ChartRead) -> None:
        self._resize(chart.row_count, chart.column_count)
        pie = chart.kind is ChartKind.PIE
        for r, row in enumerate(self.rows):
            for c, cell in enumerate(row):
                text = chart.table.cell(r, c)
                if cell.text() != text:
                    cell.setText(text)
                wrong = (r, c) in read.wrong
                _mark(
                    cell,
                    wrong=wrong,
                    unused=pie and c not in (0, chart.slices),
                    head=r == 0,
                    corner=self._corner(r, c),
                )
                cell.setAccessibleName(_cell_name(chart, r, c))
                cell.setAccessibleDescription(read.problem if wrong else "")
        self._fit()
        self.cell(0, 0).setPlaceholderText(NAMES_HERE)
        self.cell(0, 1).setPlaceholderText(NUMBERS_HERE)
        for cell in self.rows[0][2:]:
            cell.setPlaceholderText(f"Column {cell.place[1]}")

    def _corner(self, row: int, column: int) -> str:
        """Which corner of the table the cell is in: it is rounded there."""
        side = {0: "left", len(self.rows[0]) - 1: "right"}.get(column)
        end = {0: "top", len(self.rows) - 1: "bottom"}.get(row)
        return f"{end}-{side}" if side and end else ""

    def _resize(self, rows: int, columns: int) -> None:
        """As many cells as the chart has. Those that stay keep the cursor."""
        was = (len(self.rows), len(self.rows[0]) if self.rows else 0)
        if was == (rows, columns):
            return
        for r in range(max(rows, was[0])):
            if r >= len(self.rows):
                self.rows.append([])
            row = self.rows[r]
            keep = columns if r < rows else 0
            while len(row) > keep:
                cell = row.pop()
                self._grid.removeWidget(cell)
                cell.hide()
                cell.deleteLater()
            while len(row) < keep:
                row.append(self._new_cell(r, len(row)))
        del self.rows[rows:]
        cells = [cell for row in self.rows for cell in row]
        for before, after in pairwise(cells):
            QWidget.setTabOrder(before, after)

    def _new_cell(self, row: int, column: int) -> ChartCell:
        cell = ChartCell(row, column, self._table)
        cell.textEdited.connect(lambda text: self.edited.emit(*cell.place, text))
        cell.step_requested.connect(self.step_requested)
        cell.enter_pressed.connect(self.enter_pressed)
        cell.undo_requested.connect(self.undo_requested)
        cell.redo_requested.connect(self.redo_requested)
        cell.menu_requested.connect(self.menu_requested)
        cell.focused.connect(self._focused)
        cell.setFixedSize(self._widths[1 if column else 0], CELL_HEIGHT)
        self._grid.addWidget(cell, row, column)
        cell.show()
        return cell

    def _fit(self) -> None:
        """The columns share the width, wider for a long number: then it scrolls sideways."""
        rows, columns = len(self.rows), len(self.rows[0])
        high = rows * (CELL_HEIGHT + 1) + 1
        room = self.width() - columns - 1  # the lines
        if self.height() < high:
            room -= self.verticalScrollBar().sizeHint().width() + 4
        cells = [cell for row in self.rows for cell in row[1:]]
        needed = max(cell.fontMetrics().horizontalAdvance(cell.text()) for cell in cells)
        share = max(min((room - LEAST_NAME) // (columns - 1), MOST_NUMBER), LEAST_NUMBER)
        number = max(share, min(needed + BESIDE_TEXT, LONG_NUMBER))
        name = max(room - number * (columns - 1), LEAST_NAME)
        if (name, number) != self._widths:
            self._widths = (name, number)
            for row in self.rows:
                for c, cell in enumerate(row):
                    cell.setFixedWidth(number if c else name)
        wide = name + number * (columns - 1) + columns + 1
        self._table.setFixedSize(wide, high)
        bar = self.horizontalScrollBar().sizeHint().height() + 4 if wide > self.width() else 0
        self.setMaximumHeight(high + bar)
        self.setMinimumHeight(min(high + bar, LEAST_HEIGHT))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.rows:
            self._fit()

    def _focused(self, row: int, column: int) -> None:
        self.current = (row, column)
        self.ensureWidgetVisible(self.cell(row, column), 1, 1)

    def focus_cell(self, row: int, column: int) -> ChartCell:
        """The keyboard in the cell, or the nearest there is, with its text selected."""
        row = min(max(row, 0), len(self.rows) - 1)
        cell = self.cell(row, min(max(column, 0), len(self.rows[0]) - 1))
        cell.setFocus(Qt.FocusReason.OtherFocusReason)
        cell.selectAll()
        return cell


def cell_menu(
    cell: ChartCell, chart: Chart, change: Callable[[Chart, tuple[int, int]], None]
) -> QMenu:
    """A cell's menu: its text, then its row and column, named as in a table's row menu.
    ``change`` gets the new chart and the cell to go to."""
    r, c = cell.place
    menu = QMenu(cell)
    menu.setObjectName("chartCellMenu")
    selected = cell.hasSelectedText()
    for text, enabled, act in (
        ("Cut", selected, cell.cut),
        ("Copy", selected, cell.copy),
        ("Paste", True, cell.paste),
    ):
        action = menu.addAction(text)
        action.setEnabled(enabled)
        action.triggered.connect(act)
    menu.addSeparator()
    rows, columns = chart.can_add_row(), chart.can_add_column()
    below, right = r + 1, c + 1
    items: list[tuple[str, str, bool, Callable[[], None]]] = [
        (
            "rowAbove",
            "Insert row above",
            rows and r > 0,
            lambda: change(chart.insert_row(r), (r, c)),
        ),
        ("rowBelow", "Insert row below", rows, lambda: change(chart.insert_row(below), (below, c))),
        (
            "deleteRow",
            "Delete row",
            chart.can_remove_row(r),
            lambda: change(chart.remove_row(r), (r, c)),
        ),
        (
            "columnLeft",
            "Insert column left",
            columns and c > 0,
            lambda: change(chart.insert_column(c), (r, c)),
        ),
        (
            "columnRight",
            "Insert column right",
            columns,
            lambda: change(chart.insert_column(right), (r, right)),
        ),
        (
            "deleteColumn",
            "Delete column",
            chart.can_remove_column(c),
            lambda: change(chart.remove_column(c), (r, c)),
        ),
    ]
    for name, text, enabled, act in items:
        action = menu.addAction(text)
        action.setObjectName(name)
        action.setEnabled(enabled)
        action.triggered.connect(act)
        if name == "deleteRow":
            menu.addSeparator()
    return menu


def _cell_name(chart: Chart, row: int, column: int) -> str:
    if (row, column) == (0, 0):
        return "What the names are"
    if row == 0:
        return f"Name of column {column}"
    if column == 0:
        return f"Name of row {row}"
    of_row = chart.row_name(row) or f"Row {row}"
    return f"{of_row}, {chart.column_name(column) or f'column {column}'}"


def _mark(cell: ChartCell, **marks: bool | str) -> None:
    """Set what the style sheet goes by, and style the cell again if any of it is new."""
    new = {name: value for name, value in marks.items() if cell.property(name) != value}
    for name, value in new.items():
        cell.setProperty(name, value)
    if new:
        cell.style().unpolish(cell)
        cell.style().polish(cell)

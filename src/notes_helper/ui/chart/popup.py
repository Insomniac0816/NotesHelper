"""The chart pop-up over a note (task 9.21, ``docs/design/Reader — Charts.svg``): the numbers in
a small table on the left, the chart drawn live on the right.

"New chart" is from Insert, a row's menu or a table's "Make chart"; "Edit chart" is for a chart
in the note. ``finished_chart(chart)`` fires with Insert or Update, and the note then changes in
one undo step. Cancel, ✕ and Escape change nothing. What cannot be drawn is said under the
numbers, and Insert waits until it is put right, so the note never holds a chart with
something silently missing.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Final

from PySide6.QtCore import QEvent, QPoint, QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import QColor, QFont, QKeyEvent, QKeySequence, QPainter, QPaintEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.chart import (
    MAX_COLUMNS,
    MAX_ROWS,
    Chart,
    ChartKind,
    ChartRead,
    description,
    read_chart,
)
from notes_helper.core.chart_edit import ChartSession, changed_cell
from notes_helper.ui import motion
from notes_helper.ui.chart.cells import ChartCells, cell_menu
from notes_helper.ui.chart.painter import paint_chart
from notes_helper.ui.dropdown import Dropdown
from notes_helper.ui.graph.lines import is_redo
from notes_helper.ui.graph.painter import GraphLook
from notes_helper.ui.icons import icon
from notes_helper.ui.overlay import Popup
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon, theme_signal

SIDE_WIDTH: Final = 388
KINDS: Final = (
    (ChartKind.BAR, "Bar", "chart"),
    (ChartKind.LINE, "Line", "chart_line"),
    (ChartKind.PIE, "Pie", "chart_pie"),
)
NOTHING_TYPED: Final = "Type a number to see the chart"
NO_PIE: Final = "No pie to show"
FIX_FIRST: Final = "Put the numbers right first"
HINTS: Final = {
    ChartKind.BAR: "The first column names the bars. The top row names the numbers."
    " An empty cell is left out.",
    ChartKind.LINE: "The first column names the points. The top row names the lines."
    " An empty cell breaks the line.",
    ChartKind.PIE: "The first column names the slices.",
}
OTHER_COLUMNS: Final = " The other columns are kept, for when you go back to Bar or Line."


class ChartView(QWidget):
    """The chart as it will be in the note, larger."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(260, 200)
        self.chart = Chart()
        theme_signal().changed.connect(self.update)

    def show_chart(self, chart: Chart) -> None:
        self.chart = chart
        self.setAccessibleName(description(chart))
        self.update()

    def message(self) -> str:
        """What is said in place of a chart, "" with something to draw."""
        read = read_chart(self.chart)
        if read.empty:
            return NOTHING_TYPED
        return NO_PIE if read.kind is ChartKind.PIE and not read.slices() else ""

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens, message = current_tokens(), self.message()
        painter = QPainter(self)
        chart = Chart() if message else self.chart
        look = GraphLook.of(tokens)
        corner = design_scale.PANEL
        paint_chart(painter, QRectF(self.rect()), chart, look, font=self.font(), radius=corner)
        if message:
            font = QFont(self.font())
            font.setPixelSize(design_scale.BODY)
            painter.setFont(font)
            painter.setPen(QColor(tokens.text_muted))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, message)
        painter.end()


class _Sign(QWidget):
    """A small icon beside a message: a warning, or only a remark."""

    def __init__(self) -> None:
        super().__init__()
        self.setFixedSize(20, 20)
        self.warning = True

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        name, colour = ("warning", tokens.danger) if self.warning else ("info", tokens.text_muted)
        painter = QPainter(self)
        painter.drawPixmap(0, 0, icon(name, colour, 20).pixmap(20, 20))
        painter.end()


class ChartPopup(Popup):
    finished_chart = Signal(object)  # a Chart

    def __init__(
        self,
        chart: Chart | None = None,
        *,
        new: bool = True,
        notice: str = "",
        parent: QWidget | None = None,
    ) -> None:
        """``chart``: the one to start from (None: an empty one). ``new``: not in the note
        yet. ``notice``: what of a table is not in it."""
        super().__init__(parent)
        self.setObjectName("graphPopup")
        self._before = chart or Chart()
        self._notice = notice
        self.session = ChartSession(self._before)
        title = QLabel("New chart" if new else "Edit chart")
        title.setProperty("role", "popupTitle")
        self.close_button = _round_button("close", "Cancel", "Cancel (Esc)")
        header = QHBoxLayout()
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.close_button)

        self.view = ChartView()
        body = QHBoxLayout()
        body.setSpacing(24)
        body.addLayout(self._build_side())
        body.addWidget(self.view, 1)

        self.cancel_button = _button("Cancel")
        self.done_button = _button("Insert" if new else "Update", "primary")
        footer = QHBoxLayout()
        footer.setSpacing(12)
        footer.addStretch()
        footer.addWidget(self.cancel_button)
        footer.addWidget(self.done_button)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 20, 28, 20)
        layout.setSpacing(20)
        layout.addLayout(header)
        layout.addLayout(body, 1)
        layout.addLayout(footer)

        self.close_button.clicked.connect(self.reject)
        self.cancel_button.clicked.connect(self.reject)
        self.done_button.clicked.connect(self._finish)
        cells = self.cells
        cells.edited.connect(self._set_cell)
        cells.step_requested.connect(self._step)
        cells.enter_pressed.connect(self._next_row)
        cells.undo_requested.connect(self.undo)
        cells.redo_requested.connect(self.redo)
        cells.menu_requested.connect(self._open_menu)
        self._refresh()

    def _build_side(self) -> QVBoxLayout:
        self.kind_switch = QFrame()
        self.kind_switch.setObjectName("graphMode")
        self.kind_switch.setAccessibleName("Kind of chart")
        self.kind_switch.setFixedSize(258, 40)
        switch = QHBoxLayout(self.kind_switch)
        switch.setContentsMargins(3, 3, 3, 3)
        switch.setSpacing(0)
        self.kind_buttons: dict[ChartKind, QPushButton] = {}
        group = QButtonGroup(self)
        for kind, text, _ in KINDS:
            button = QPushButton(text)
            button.setObjectName("graphModeButton")
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setFixedHeight(34)
            button.setIconSize(QSize(18, 18))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, kind=kind: self.set_kind(kind))
            group.addButton(button)
            switch.addWidget(button)
            self.kind_buttons[kind] = button
        self.kind_buttons[self._before.kind].setChecked(True)
        self._pill = motion.SlidingPill(
            self.kind_switch, list(self.kind_buttons.values()), design_scale.pill(34)
        )
        undo_keys, redo_keys = (
            QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)
            for key in (QKeySequence.StandardKey.Undo, QKeySequence.StandardKey.Redo)
        )
        self.undo_button = _round_button("undo", "Undo", f"Undo ({undo_keys})")
        self.redo_button = _round_button("redo", "Redo", f"Redo ({redo_keys})")
        self.undo_button.clicked.connect(self.undo)
        self.redo_button.clicked.connect(self.redo)
        bar = QHBoxLayout()
        bar.setSpacing(4)
        bar.addWidget(self.kind_switch)
        bar.addStretch()
        bar.addWidget(self.undo_button)
        bar.addWidget(self.redo_button)

        self.slices_row = QWidget()
        self.slices_row.setObjectName("chartClear")
        slices = QHBoxLayout(self.slices_row)
        slices.setContentsMargins(0, 0, 0, 0)
        slices.setSpacing(12)
        label = QLabel("Slices from")
        label.setObjectName("chartHint")
        self.slices_box = Dropdown()
        self.slices_box.setObjectName("boxFilter")
        self.slices_box.setAccessibleName("Slices from")
        self.slices_box.setMinimumWidth(130)
        self.slices_box.setMaximumWidth(280)
        self.slices_box.activated.connect(self._set_slices)
        slices.addWidget(label)
        slices.addWidget(self.slices_box)
        slices.addStretch()

        self.cells = ChartCells(SIDE_WIDTH)
        self.row_button = _small_button("Row", "plus")
        self.column_button = _small_button("Column", "plus")
        self.delete_button = _small_button("Delete", "chevron_down")
        self.delete_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # arrow last
        self.row_button.setAccessibleName("Add row")
        self.column_button.setAccessibleName("Add column")
        self.row_button.clicked.connect(self.add_row)
        self.column_button.clicked.connect(self.add_column)
        self.delete_button.clicked.connect(self._open_delete)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addWidget(self.row_button)
        buttons.addWidget(self.column_button)
        buttons.addWidget(self.delete_button)
        buttons.addStretch()

        self.message_row = QWidget()
        self.message_row.setObjectName("chartClear")
        message = QHBoxLayout(self.message_row)
        message.setContentsMargins(0, 0, 0, 0)
        message.setSpacing(8)
        self._sign = _Sign()
        self.message_label = QLabel()
        self.message_label.setObjectName("chartMessage")
        self.message_label.setWordWrap(True)
        self.message_label.setTextFormat(Qt.TextFormat.PlainText)
        message.addWidget(self._sign, 0, Qt.AlignmentFlag.AlignTop)
        message.addWidget(self.message_label, 1)
        self.hint_label = QLabel()
        self.hint_label.setObjectName("chartHint")
        self.hint_label.setWordWrap(True)

        side = QVBoxLayout()
        side.setSpacing(14)
        side.addLayout(bar)
        side.addWidget(self.slices_row)
        side.addWidget(self.cells, 1)
        side.addLayout(buttons)
        side.addWidget(self.message_row)
        side.addWidget(self.hint_label)
        side.addStretch()
        for widget in (self.slices_row, self.message_row, self.hint_label):
            widget.setFixedWidth(SIDE_WIDTH)
        return side

    # The chart

    @property
    def chart(self) -> Chart:
        return self.session.chart

    @property
    def read(self) -> ChartRead:
        return read_chart(self.chart)

    def _change(self, chart: Chart, key: str | None = None) -> bool:
        done = self.session.change(chart, key)
        if done:
            self._refresh()
        return done

    def _refresh(self) -> None:
        chart, read = self.chart, self.read
        pie = chart.kind is ChartKind.PIE
        several = chart.column_count > 2
        self.cells.show_chart(chart, read)
        self.view.show_chart(chart)
        for kind, _, name in KINDS:
            button = self.kind_buttons[kind]
            button.setChecked(kind is chart.kind)
            set_icon(button, name, "accent" if kind is chart.kind else "text")
        self.slices_row.setVisible(pie and several)
        columns = range(1, chart.column_count)
        self.slices_box.clear()
        self.slices_box.addItems([chart.column_name(c) or f"Column {c}" for c in columns])
        self.slices_box.setCurrentIndex(chart.slices - 1)
        self.undo_button.setEnabled(self.session.can_undo)
        self.redo_button.setEnabled(self.session.can_redo)
        _allow(self.row_button, chart.can_add_row(), "Add a row", f"Up to {MAX_ROWS} rows")
        _allow(
            self.column_button,
            chart.can_add_column(),
            "Add a column",
            f"Up to {MAX_COLUMNS} columns of numbers",
        )
        message = read.problem or self._notice
        self.message_row.setVisible(bool(message))
        self.message_label.setText(message)
        self._sign.warning = bool(read.problem)
        self._sign.update()
        self.hint_label.setText(HINTS[chart.kind] + (OTHER_COLUMNS if pie and several else ""))
        waits = FIX_FIRST if read.problem else NOTHING_TYPED if read.empty else ""
        self.done_button.setEnabled(not waits)
        self.done_button.setToolTip(waits)

    def set_kind(self, kind: ChartKind) -> None:
        self._change(replace(self.chart, kind=kind))
        self.kind_buttons[self.chart.kind].setChecked(True)

    @Slot(int)
    def _set_slices(self, index: int) -> None:
        self._change(replace(self.chart, slices=index + 1))

    @Slot(int, int, str)
    def _set_cell(self, row: int, column: int, text: str) -> None:
        self._change(self.chart.with_cell(row, column, text), f"cell {row} {column}")

    @Slot(int, int, int)
    def _step(self, row: int, column: int, down: int) -> None:
        if 0 <= row + down < self.chart.row_count:
            self.cells.focus_cell(row + down, column)

    @Slot(int, int)
    def _next_row(self, row: int, column: int) -> None:
        """Enter: the cell below. In the last row, unless it is empty, that is a new one."""
        chart = self.chart
        used = any(text.strip() for text in chart.table.rows[row])
        if row == chart.row_count - 1 and used:
            self._change(chart.insert_row(row + 1))
        self._step(row, column, 1)

    @Slot()
    def add_row(self) -> None:
        self._change(self.chart.insert_row(self.chart.row_count))
        self.cells.focus_cell(self.chart.row_count - 1, 0)

    @Slot()
    def add_column(self) -> None:
        self._change(self.chart.insert_column(self.chart.column_count))
        self.cells.focus_cell(0, self.chart.column_count - 1)

    def _change_shape(self, chart: Chart, cell: tuple[int, int]) -> None:
        self._change(chart)
        self.cells.focus_cell(*cell)

    def delete_menu(self) -> QMenu:
        """Delete: the row or the column of the cell typed in last."""
        chart, (row, column) = self.chart, self.cells.current
        menu = QMenu(self)
        menu.setObjectName("chartDeleteMenu")
        for text, called, can, less in (
            ("Row", chart.row_name(row), chart.can_remove_row(row), chart.remove_row(row)),
            (
                "Column",
                chart.column_name(column),
                chart.can_remove_column(column),
                chart.remove_column(column),
            ),
        ):
            action = menu.addAction(f"{text} \u201c{called}\u201d" if can and called else text)
            action.setObjectName(f"delete{text}")
            action.setEnabled(can)
            action.triggered.connect(
                lambda _=False, less=less: self._change_shape(less, (row, column))
            )
        return menu

    @Slot()
    def _open_delete(self) -> None:
        menu = self.delete_menu()
        menu.exec(self.delete_button.mapToGlobal(QPoint(0, self.delete_button.height() + 4)))
        menu.deleteLater()

    @Slot(int, int, QPoint)
    def _open_menu(self, row: int, column: int, at: QPoint) -> None:
        cell = self.cells.cell(row, column)
        if not cell.hasFocus():
            cell.setFocus(Qt.FocusReason.MouseFocusReason)
        menu = cell_menu(cell, self.chart, self._change_shape)
        menu.exec(at)
        menu.deleteLater()

    # Undo

    @Slot()
    def undo(self) -> None:
        self._after_history(self.chart, self.session.undo())

    @Slot()
    def redo(self) -> None:
        self._after_history(self.chart, self.session.redo())

    def _after_history(self, before: Chart, done: bool) -> None:
        """The cursor goes to the cell that changed, else stays about where it was."""
        if done:
            at = changed_cell(before, self.chart) or self.cells.current
            self._refresh()
            self.cells.focus_cell(*at)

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
        if event.matches(QKeySequence.StandardKey.Undo):
            self.undo()
        elif is_redo(event):
            self.redo()
        else:
            super().keyPressEvent(event)

    # The pop-up

    @Slot()
    def _finish(self) -> None:
        if self.finished or self.read.problem or self.read.empty:
            return
        self.accept()
        self.finished_chart.emit(self.chart)

    def clicked_outside(self) -> None:
        if self.chart == self._before:  # a click beside it must not throw numbers away
            self.reject()

    def preferred_size(self, window: QSize) -> QSize:
        return QSize(1080, 720).boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        """The first name of an empty chart, else the first number it shows."""
        chart = self.chart
        first = chart.slices if chart.kind is ChartKind.PIE else 1
        cell = self.cells.cell(1, 0 if chart.is_blank() else first)
        cell.selectAll()
        return cell


def _allow(button: QPushButton, can: bool, tip: str, full: str) -> None:
    button.setEnabled(can)
    button.setToolTip(tip if can else full)


def _button(text: str, role: str | None = None) -> QPushButton:
    button = QPushButton(text)
    button.setObjectName("graphButton")
    button.setFixedHeight(40)
    button.setAutoDefault(False)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    if role:
        button.setProperty("role", role)
    return button


def _small_button(text: str, name: str) -> QPushButton:
    button = _button(text)
    button.setObjectName("chartButton")
    button.setFixedHeight(36)
    button.setIconSize(QSize(18, 18))
    set_icon(button, name, "text")
    return button


def _round_button(name: str, said: str, tip: str) -> QToolButton:
    button = QToolButton()
    button.setObjectName("graphRound")
    button.setProperty("role", "iconRound")
    button.setFixedSize(40, 40)
    button.setIconSize(QSize(20, 20))
    button.setToolTip(tip)
    button.setAccessibleName(said)
    set_icon(button, name, "text")
    return button

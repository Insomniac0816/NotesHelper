"""The two small pop-ups of the graph sketcher (task 8.10): how a line looks (its colour,
solid, dashed or dotted, hidden), and the axes (their ends and labels, the grid).

Both change the graph at once and stay open until Escape or a click outside, so a colour
and a style can be picked together. ``closed`` then fires, for the sketcher to give the
focus back.
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Final

from PySide6.QtCore import QPoint, QPointF, QRect, QSize, Qt, Signal, Slot
from PySide6.QtGui import QCloseEvent, QColor, QKeyEvent, QPainter, QPaintEvent, QPen
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QStyle,
    QStyleOptionButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.graph import COLOURS, MAX_LABEL, Graph, GraphLine, LineStyle, View
from notes_helper.core.graph_expr import ExprError, constant, number_text, parse
from notes_helper.ui.colour_menu import ColourDot
from notes_helper.ui.graph.painter import curve_pen, maths_font
from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens

COLOUR_NAMES: Final = {c: c.capitalize() for c in COLOURS}
STYLE_NAMES: Final = {
    LineStyle.SOLID: "Solid",
    LineStyle.DASHED: "Dashed",
    LineStyle.DOTTED: "Dotted",
}
HIDE_TEXT: Final = "Hide this line"
SHOW_TEXT: Final = "Show this line"


class _SmallPopup(QFrame):
    """A pop-up window kept on the screen, closed by Escape or a click outside."""

    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("graphMenu")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

    def popup_at(self, point: QPoint) -> None:
        self.adjustSize()
        rect = QRect(point, self.sizeHint())
        screen = QApplication.screenAt(point)
        if screen is not None:
            room = screen.availableGeometry()
            rect.moveRight(min(rect.right(), room.right()))
            rect.moveBottom(min(rect.bottom(), room.bottom()))
            rect.moveLeft(max(rect.left(), room.left()))
        self.move(rect.topLeft())
        self.show()

    def closeEvent(self, event: QCloseEvent) -> None:
        super().closeEvent(event)
        self.closed.emit()


class _StyleButton(QAbstractButton):
    """A line style, drawn."""

    def __init__(self, style: LineStyle, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.line_style = style
        self.setCheckable(True)
        self.setFixedSize(88, 36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setToolTip(STYLE_NAMES[style])
        self.setAccessibleName(STYLE_NAMES[style])

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        chosen = self.isChecked()
        ring = tokens.accent if chosen else tokens.text_muted if self.hasFocus() else None
        painter.setPen(QPen(QColor(ring), 2) if ring else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.accent_soft if chosen else tokens.surface_raised))
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 17, 17)
        painter.setPen(curve_pen(tokens.text, self.line_style, 3.0))
        middle = self.height() / 2
        painter.drawLine(QPointF(18, middle), QPointF(self.width() - 18, middle))


class LineLookMenu(_SmallPopup):
    """How one line looks. ``points``: it has no line to style."""

    colour_picked = Signal(str)
    style_picked = Signal(object)  # a LineStyle
    hide_toggled = Signal()

    def __init__(
        self, line: GraphLine, *, points: bool = False, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        tokens = current_tokens()
        self.setAccessibleName("Colour and line")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 10)
        layout.setSpacing(6)
        self.dots: dict[str, ColourDot] = {}
        dots = QHBoxLayout()
        dots.setSpacing(4)
        for colour in COLOURS:
            dot = ColourDot(str(getattr(tokens, f"note_{colour}")), COLOUR_NAMES[colour])
            dot.setChecked(colour == line.colour)
            dot.clicked.connect(lambda _=False, c=colour: self._pick_colour(c))
            dots.addWidget(dot)
            self.dots[colour] = dot
        dots.addStretch()
        layout.addWidget(_small("Colour"))
        layout.addLayout(dots)
        self.style_buttons: dict[LineStyle, _StyleButton] = {}
        if not points:
            row = QHBoxLayout()
            row.setSpacing(8)
            for style in LineStyle:
                button = _StyleButton(style)
                button.setChecked(style is line.style)
                button.clicked.connect(lambda _=False, s=style: self._pick_style(s))
                row.addWidget(button)
                self.style_buttons[style] = button
            layout.addWidget(_small("Line"))
            layout.addLayout(row)
        rule = QFrame()
        rule.setProperty("role", "separator")
        name = "eye" if line.hidden else "eye_off"
        self.hide_button = QPushButton(
            icon(name, tokens.text_muted, 18), SHOW_TEXT if line.hidden else HIDE_TEXT
        )
        self.hide_button.setProperty("role", "menuItem")
        self.hide_button.setIconSize(QSize(18, 18))
        self.hide_button.setAutoDefault(False)
        self.hide_button.clicked.connect(self._hide)
        layout.addSpacing(4)
        layout.addWidget(rule)
        layout.addWidget(self.hide_button)

    def popup_at(self, point: QPoint) -> None:
        super().popup_at(point)
        chosen = next((d for d in self.dots.values() if d.isChecked()), self.dots[COLOURS[0]])
        chosen.setFocus(Qt.FocusReason.PopupFocusReason)

    def _pick_colour(self, colour: str) -> None:
        for name, dot in self.dots.items():
            dot.setChecked(name == colour)
        self.colour_picked.emit(colour)

    def _pick_style(self, style: LineStyle) -> None:
        for one, button in self.style_buttons.items():
            button.setChecked(one is style)
        self.style_picked.emit(style)

    @Slot()
    def _hide(self) -> None:
        self.close()
        self.hide_toggled.emit()

    def _rows(self) -> list[list[QAbstractButton]]:
        rows: list[list[QAbstractButton]] = [list(self.dots.values())]
        if self.style_buttons:
            rows.append(list(self.style_buttons.values()))
        return [*rows, [self.hide_button]]

    def keyPressEvent(self, event: QKeyEvent) -> None:
        rows = self._rows()
        focused = QApplication.focusWidget()
        at = next(
            ((r, c) for r, row in enumerate(rows) for c, b in enumerate(row) if b is focused), None
        )
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.close()
            return
        if at is None:
            super().keyPressEvent(event)
            return
        row, column = at
        if key in (Qt.Key.Key_Left, Qt.Key.Key_Right):
            step = 1 if key == Qt.Key.Key_Right else -1
            rows[row][(column + step) % len(rows[row])].setFocus(Qt.FocusReason.TabFocusReason)
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            step = 1 if key in (Qt.Key.Key_Down, Qt.Key.Key_Tab) else -1
            target = rows[(row + step) % len(rows)]
            chosen = next((b for b in target if b.isChecked()), target[0])
            chosen.setFocus(Qt.FocusReason.TabFocusReason)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            rows[row][column].click()
        else:
            super().keyPressEvent(event)

    def focusNextPrevChild(self, next: bool) -> bool:
        return False  # Tab goes through ``keyPressEvent``


class _GridCheck(QCheckBox):
    """A check box with the app's tick in it."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self.setObjectName("graphCheck")
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self.isChecked():
            option = QStyleOptionButton()
            self.initStyleOption(option)
            box = self.style().subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, self)
            place = QRect(0, 0, 16, 16)
            place.moveCenter(box.center())
            icon("check", current_tokens().on_accent, 16).paint(QPainter(self), place)


def _small(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("graphMenuLabel")
    label.setProperty("role", "muted")
    return label


ORDER_ERROR: Final = "“from” must be less than “to”"
NUMBER_ERROR: Final = "Type a number, such as 10 or 2pi"


class AxesMenu(_SmallPopup):
    """The ends and labels of the axes, and the grid. ``changed(graph)`` fires for each
    change; an end that is not right is marked and changes nothing."""

    changed = Signal(object)  # a Graph

    def __init__(self, graph: Graph, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAccessibleName("Axes and grid")
        self._graph = graph
        layout = QGridLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setHorizontalSpacing(10)
        layout.setVerticalSpacing(12)
        view = graph.view
        ends = (("x", view.x_min, view.x_max), ("y", view.y_min, view.y_max))
        self.ends: list[QLineEdit] = []
        for row, (axis, low, high) in enumerate(ends):
            letter = QLabel(axis)
            letter.setFont(maths_font(18, italic=True))
            layout.addWidget(letter, row, 0)
            for column, (word, value) in enumerate((("from", low), ("to", high))):
                field = self._field(number_text(value), f"{axis} {word}", 84)
                field.textEdited.connect(self._take_ends)
                layout.addWidget(_small(word), row, 1 + 2 * column)
                layout.addWidget(field, row, 2 + 2 * column)
                self.ends.append(field)
        self.error_label = QLabel()
        self.error_label.setProperty("role", "error")
        self.error_label.setObjectName("graphMenuLabel")
        self.error_label.hide()
        layout.addWidget(self.error_label, 2, 0, 1, 5)
        self.x_label_edit = self._field(graph.x_label, "Label for x", 0)
        self.y_label_edit = self._field(graph.y_label, "Label for y", 0)
        for row, field in ((3, self.x_label_edit), (4, self.y_label_edit)):
            field.setMaxLength(MAX_LABEL)
            field.textEdited.connect(self._take_labels)
            layout.addWidget(_small(field.accessibleName()), row, 0, 1, 2)
            layout.addWidget(field, row, 2, 1, 3)
        self.grid_check = _GridCheck("Show the grid")
        self.grid_check.setChecked(graph.grid)
        self.grid_check.toggled.connect(self._take_grid)
        layout.addWidget(self.grid_check, 5, 0, 1, 5)

    def _field(self, text: str, name: str, width: int) -> QLineEdit:
        field = QLineEdit(text)
        field.setProperty("role", "field")
        field.setAccessibleName(name)
        if width:
            field.setFixedWidth(width)
        return field

    def popup_at(self, point: QPoint) -> None:
        super().popup_at(point)
        self.ends[0].setFocus(Qt.FocusReason.PopupFocusReason)
        self.ends[0].selectAll()

    def _take(self, **change: object) -> None:
        self._graph = replace(self._graph, **change)  # type: ignore[arg-type]
        self.changed.emit(self._graph)

    @Slot()
    def _take_ends(self) -> None:
        values = [_number(field.text()) for field in self.ends]
        error = ""
        for field, value in zip(self.ends, values, strict=True):
            _mark(field, value is None)
        if None in values:
            error = NUMBER_ERROR
        else:
            view = View(*(v for v in values if v is not None))
            for low in (0, 2):
                first, last = values[low], values[low + 1]
                if first is not None and last is not None and first >= last:
                    _mark(self.ends[low + 1], True)
                    error = ORDER_ERROR
            if not error and view.usable():
                self._take(view=view)
        self.error_label.setText(error)
        self.error_label.setVisible(bool(error))
        self.adjustSize()

    @Slot()
    def _take_labels(self) -> None:
        self._take(x_label=self.x_label_edit.text(), y_label=self.y_label_edit.text())

    @Slot(bool)
    def _take_grid(self, on: bool) -> None:
        self._take(grid=on)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Escape, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.close()
            return
        super().keyPressEvent(event)


def _number(text: str) -> float | None:
    try:
        value = constant(parse(text))
    except ExprError:
        return None
    return value if math.isfinite(value) else None


def _mark(field: QLineEdit, wrong: bool) -> None:
    if bool(field.property("wrong")) != wrong:
        field.setProperty("wrong", wrong)
        field.style().unpolish(field)
        field.style().polish(field)

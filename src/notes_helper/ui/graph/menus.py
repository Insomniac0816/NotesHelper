"""The small pop-ups of the graph sketcher (task 8.10): how a line looks (its colour,
solid, dashed or dotted, hidden) with the area it shades (task 9.23) or, for points, their
line or curve of best fit (tasks 9.24 and 10.4), the axes (their ends and labels, the grid,
and the unit of the angles, task 10.8), and the distributions to add (task 10.4), whose list
closes once one is picked.

The others change the graph at once and stay open until Escape or a click outside, so a colour
and a style can be picked together. ``closed`` then fires, for the sketcher to give the
focus back.
"""

from __future__ import annotations

import math
from dataclasses import fields, replace
from typing import Final

from PySide6.QtCore import (
    QByteArray,
    QEvent,
    QObject,
    QPoint,
    QPointF,
    QRect,
    QRectF,
    QSize,
    QSizeF,
    Qt,
    Signal,
    SignalInstance,
    Slot,
)
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QEnterEvent,
    QFont,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QButtonGroup,
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QStyle,
    QStyleOptionButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.equation import render
from notes_helper.core.graph import (
    COLOURS,
    MAX_LABEL,
    FitCurve,
    FitLabel,
    Graph,
    GraphLine,
    LineStyle,
    Shade,
    ShadeValue,
    View,
    read_graph,
)
from notes_helper.core.graph_angles import in_unit
from notes_helper.core.graph_chance import PRESETS, Preset
from notes_helper.core.graph_expr import (
    DEGREE,
    ExprError,
    constant,
    in_degrees,
    number_text,
    parse,
    to_latex,
)
from notes_helper.core.graph_region import has_region
from notes_helper.ui import motion
from notes_helper.ui.colour_menu import ColourDot
from notes_helper.ui.graph.painter import IN_DEGREES, curve_pen, maths_font
from notes_helper.ui.icons import icon
from notes_helper.ui.text_formats import math_font_file
from notes_helper.ui.theme import current_tokens

COLOUR_NAMES: Final = {c: c.capitalize() for c in COLOURS}
STYLE_NAMES: Final = {
    LineStyle.SOLID: "Solid",
    LineStyle.DASHED: "Dashed",
    LineStyle.DOTTED: "Dotted",
}
HIDE_TEXT: Final = "Hide this line"
SHOW_TEXT: Final = "Show this line"
NO_SHADE: Final = "None"
TO_AXIS: Final = "To x-axis"
TO_LINE: Final = "To a line"
NO_OTHER_LINE: Final = "Add another curve first"
VALUE_NAMES: Final = {
    ShadeValue.NONE: "None",
    ShadeValue.INTEGRAL: "Integral",
    ShadeValue.AREA: "Area",
}
NO_FIT: Final = "None"
FIT_LINE: Final = "Line"
FIT_QUADRATIC: Final = "Quadratic"
FIT_EXPONENTIAL: Final = "Exponential"
FIT_CURVES: Final = {
    FitCurve.LINE: FIT_LINE,
    FitCurve.QUADRATIC: FIT_QUADRATIC,
    FitCurve.EXPONENTIAL: FIT_EXPONENTIAL,
}
NO_NUMBER: Final = "None"
PROBABILITY: Final = "Probability"
POLAR_TEXT: Final = "Modulus and argument"
LINE_TEXT: Final = "Line"
ARROW_TEXT: Final = "Arrow"
COMPLEX_TEXT: Final = "Complex plane"
FIT_NAMES: Final = {
    FitLabel.NONE: "None",
    FitLabel.EQUATION: "Equation",
    FitLabel.R_SQUARED: "With r\u00b2",
}
FIT_WIDTH: Final = 136  # two beside each other are as wide as three other choices
POLAR_WIDTH: Final = 180  # as wide as two choices and the space between them
OTHERS_SHOWN: Final = 5  # the curves to choose from without scrolling


EDGE_TEXT: Final = "Dashed for < and >, solid for \u2264 and \u2265"
UNWANTED_TEXT: Final = "Shade the part not wanted"
CORNERS_TEXT: Final = "Mark the corners of the overlap"
UNIT_TEXT: Final = "Angles in"
UNITS: Final = ("Radians", "Degrees")
PI_ON: Final = "Multiples of \u03c0 on the {axis}-axis"
DEGREES_ON: Final = "Degrees on the {axis}-axis"
SIGN_ROOM: Final = 12  # px, for the degree sign at the end of a field


class _SmallPopup(QFrame):
    """A pop-up window kept on the screen, closed by Escape or a click outside."""

    closed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("graphMenu")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self._at = QPoint()

    def popup_at(self, point: QPoint) -> None:
        self._at = point
        self._fit()
        self.show()

    def _fit(self) -> None:
        """As big as what is in it, at its place, but never off the screen."""
        point = self._at
        layout = self.layout()
        if layout is not None:
            layout.activate()
        self.adjustSize()
        rect = QRect(point, self.sizeHint())
        screen = QApplication.screenAt(point)
        if screen is not None:
            room = screen.availableGeometry()
            rect.moveRight(min(rect.right(), room.right()))
            rect.moveBottom(min(rect.bottom(), room.bottom()))
            rect.moveLeft(max(rect.left(), room.left()))
            rect.moveTop(max(rect.top(), room.top()))
        self.move(rect.topLeft())

    def closeEvent(self, event: QCloseEvent) -> None:
        super().closeEvent(event)
        self.closed.emit()


class _Pill(QAbstractButton):
    """One of a few choices beside each other."""

    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setCheckable(True)
        self.setFixedSize(88, 36)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(name)

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        chosen = self.isChecked()
        ring = tokens.accent if chosen else tokens.text_muted if self.hasFocus() else None
        painter.setPen(QPen(QColor(ring), 2) if ring else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.accent_soft if chosen else tokens.surface_raised))
        corner = design_scale.pill(self.height()) - 1
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), corner, corner)
        if chosen and self.hasFocus():
            painter.setPen(QPen(QColor(tokens.text), 1))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(self.rect().adjusted(4, 4, -4, -4), corner - 3, corner - 3)
        self._paint_choice(painter)

    def _paint_choice(self, painter: QPainter) -> None:
        raise NotImplementedError


class _StyleButton(_Pill):
    """A line style, drawn."""

    def __init__(self, style: LineStyle, parent: QWidget | None = None) -> None:
        super().__init__(STYLE_NAMES[style], parent)
        self.line_style = style
        self.setToolTip(STYLE_NAMES[style])

    def _paint_choice(self, painter: QPainter) -> None:
        painter.setPen(curve_pen(current_tokens().text, self.line_style, 3.0))
        middle = self.height() / 2
        painter.drawLine(QPointF(18, middle), QPointF(self.width() - 18, middle))


class _WordButton(_Pill):
    """A choice in a word. ``row``: what it is a choice of, for a screen reader."""

    def __init__(self, text: str, row: str, parent: QWidget | None = None) -> None:
        super().__init__(f"{row}: {text}", parent)
        self.setText(text)

    def _paint_choice(self, painter: QPainter) -> None:
        tokens = current_tokens()
        font = self.font()
        font.setPixelSize(design_scale.BODY)
        font.setBold(self.isChecked())
        painter.setFont(font)
        colour = tokens.accent if self.isChecked() else tokens.text
        painter.setPen(QColor(colour if self.isEnabled() else tokens.text_muted))
        if not self.isEnabled():
            painter.setOpacity(0.6)
        painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.text())


class _CurveButton(QAbstractButton):
    """Another curve of the graph, for the other edge of a shade."""

    def __init__(self, line: GraphLine, maths: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._line = line
        self.setCheckable(True)
        self.setFixedHeight(34)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAccessibleName(f"Shade to {line.text.strip()}")
        drawn = render(maths, 17, current_tokens().text, math_font_file())
        self._maths = QSvgRenderer(QByteArray(drawn.svg.encode("utf-8"))) if drawn.ok else None

    def sizeHint(self) -> QSize:
        return QSize(280, 34)

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        chosen = self.isChecked()
        painter.setPen(QPen(QColor(tokens.accent), 2) if self.hasFocus() else Qt.PenStyle.NoPen)
        over = tokens.surface_raised if self.underMouse() else "transparent"
        painter.setBrush(QColor(tokens.accent_soft if chosen else over))
        corner = design_scale.SMALL
        painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), corner, corner)
        middle = self.height() / 2
        colour = str(getattr(tokens, f"note_{self._line.colour}"))
        pen = curve_pen(colour, LineStyle.SOLID, 4)
        if self._line.style is not LineStyle.SOLID:
            dashed = self._line.style is LineStyle.DASHED
            pen.setDashPattern([1.0, 1.75] if dashed else [0.12, 1.5])
        painter.setPen(pen)
        painter.drawLine(QPointF(12, middle), QPointF(32, middle))
        if chosen:
            place = QRect(self.width() - 28, round(middle) - 9, 18, 18)
            icon("check", tokens.accent, 18).paint(painter, place)
        room = QSizeF(self.width() - 44 - 34, self.height() - 4)
        if self._maths is not None and self._maths.isValid():
            size = QSizeF(self._maths.defaultSize())
            shown = size * min(1.0, room.width() / size.width(), room.height() / size.height())
            top = (self.height() - shown.height()) / 2
            self._maths.render(painter, QRectF(44, top, shown.width(), shown.height()))
            return
        painter.setFont(maths_font(17))
        painter.setPen(QColor(tokens.text))
        text = painter.fontMetrics().elidedText(
            self._line.text, Qt.TextElideMode.ElideRight, round(room.width())
        )
        painter.drawText(
            QRectF(44, 0, room.width(), self.height()), Qt.AlignmentFlag.AlignVCenter, text
        )


PRESET_ICONS: Final = ("normal_curve", "bars", "bars", "t_curve", "chi_curve")


class _PresetButton(QAbstractButton):
    """A distribution in the list: its shape, its name, and how it is typed."""

    def __init__(self, preset: Preset, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._preset, self._icon = preset, name
        self.setText(preset.title)
        self.setAccessibleName(preset.title)
        self.setAccessibleDescription(preset.sample())
        self.setFixedHeight(44)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        maths, colour = to_latex(parse(preset.sample())), current_tokens().text_muted
        drawn = render(maths, 16, colour, math_font_file())
        self._maths = QSvgRenderer(QByteArray(drawn.svg.encode("utf-8"))) if drawn.ok else None

    def sizeHint(self) -> QSize:
        return QSize(320, 44)

    def enterEvent(self, event: QEnterEvent) -> None:
        super().enterEvent(event)
        self.setFocus(Qt.FocusReason.MouseFocusReason)  # one row is marked, not two

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        here = self.hasFocus()
        if here:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.accent_soft))
            painter.drawRoundedRect(self.rect(), design_scale.SMALL, design_scale.SMALL)
        place = QRect(14, (self.height() - 22) // 2, 22, 22)
        icon(self._icon, tokens.accent if here else tokens.text, 22).paint(painter, place)
        font = self.font()
        font.setPixelSize(design_scale.BODY)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        painter.setPen(QColor(tokens.text))
        painter.drawText(
            self.rect().adjusted(50, 0, 0, 0), Qt.AlignmentFlag.AlignVCenter, self.text()
        )
        if self._maths is not None and self._maths.isValid():
            size = QSizeF(self._maths.defaultSize())
            left, top = self.width() - 14 - size.width(), (self.height() - size.height()) / 2
            self._maths.render(painter, QRectF(left, top, size.width(), size.height()))


class DistributionMenu(_SmallPopup):
    """The distributions to add (task 10.4). Up and Down go from one to the next, Enter or
    Space adds it, Escape closes the list."""

    picked = Signal(object)  # a Preset, once the list is closed

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setAccessibleName("Distributions")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(0)
        self.buttons: list[_PresetButton] = []
        for preset, name in zip(PRESETS, PRESET_ICONS, strict=True):
            button = _PresetButton(preset, name)
            button.clicked.connect(lambda _=False, one=preset: self._pick(one))
            layout.addWidget(button)
            self.buttons.append(button)

    def popup_at(self, point: QPoint) -> None:
        super().popup_at(point)
        self.buttons[0].setFocus(Qt.FocusReason.PopupFocusReason)

    def _pick(self, preset: Preset) -> None:
        self.close()
        self.picked.emit(preset)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        at = next((i for i, b in enumerate(self.buttons) if b.hasFocus()), None)
        if key == Qt.Key.Key_Escape:
            self.close()
        elif key in (Qt.Key.Key_Down, Qt.Key.Key_Up, Qt.Key.Key_Tab, Qt.Key.Key_Backtab):
            step = 1 if key in (Qt.Key.Key_Down, Qt.Key.Key_Tab) else -1
            to = 0 if at is None else (at + step) % len(self.buttons)
            self.buttons[to].setFocus(Qt.FocusReason.TabFocusReason)
        elif key in (Qt.Key.Key_Home, Qt.Key.Key_End):
            self.buttons[0 if key == Qt.Key.Key_Home else -1].setFocus(
                Qt.FocusReason.TabFocusReason
            )
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space) and at is not None:
            self.buttons[at].click()
        else:
            super().keyPressEvent(event)


class LineLookMenu(_SmallPopup):
    """How one line looks. ``points``: it has no line to style but its line of best fit.
    ``region``: nor has it, as its sign sets its edge, nor have ``bars`` and ``roots``.
    ``number``: it is a complex number, an arrow, whose modulus and argument can be shown.
    ``part``: it is a distribution with a part, whose probability can be shown. ``others``:
    the other curves of the graph by their index, each with its maths, to shade to; None:
    this line cannot be shaded."""

    colour_picked = Signal(str)
    style_picked = Signal(object)  # a LineStyle
    shade_picked = Signal(object)  # a Shade, or None
    fit_picked = Signal(object, object)  # a FitLabel, or None; and a FitCurve
    number_picked = Signal(bool)  # a distribution's probability is shown
    polar_picked = Signal(bool)  # the modulus and the argument of a complex number are
    hide_toggled = Signal()

    def __init__(
        self,
        line: GraphLine,
        *,
        points: bool = False,
        region: bool = False,
        bars: bool = False,
        part: bool = False,
        number: bool = False,
        roots: bool = False,
        others: dict[int, tuple[GraphLine, str]] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._shade = line.shade
        self._fit_label = line.fit
        self._fit_curve = line.fit_curve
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
        self.fit_buttons: dict[str, _WordButton] = {}
        self.label_buttons: dict[FitLabel, _WordButton] = {}
        if points:
            self._build_fit(layout, line)
        elif region:
            layout.addWidget(_small("Edge"))
            self.edge_label = QLabel(EDGE_TEXT)
            self.edge_label.setTextFormat(Qt.TextFormat.PlainText)
            layout.addWidget(self.edge_label)
        elif not bars and not roots:
            self._build_style(layout, line, ARROW_TEXT if number else LINE_TEXT)
        self.number_buttons: dict[bool, _WordButton] = {}
        if part:
            self._build_number(layout, PROBABILITY, line.number, self.number_picked)
        elif number:
            self._build_number(layout, POLAR_TEXT, line.polar, self.polar_picked)
        self.shade_buttons: dict[str, _WordButton] = {}
        self.curve_buttons: dict[int, _CurveButton] = {}
        self.value_buttons: dict[ShadeValue, _WordButton] = {}
        if others is not None:
            self._build_shade(layout, others)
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
        for button in self.findChildren(QAbstractButton):
            button.installEventFilter(self)

    def _build_style(self, layout: QVBoxLayout, line: GraphLine, text: str = LINE_TEXT) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        for style in LineStyle:
            button = _StyleButton(style)
            button.setChecked(style is line.style)
            button.clicked.connect(lambda _=False, s=style: self._pick_style(s))
            row.addWidget(button)
            self.style_buttons[style] = button
        layout.addWidget(_small(text))
        layout.addLayout(row)

    def _build_fit(self, layout: QVBoxLayout, line: GraphLine) -> None:
        """Best fit: none, a line or a curve; and for these, their style and what stands
        beside them."""
        row = QGridLayout()
        row.setSpacing(8)
        for at, text in enumerate((NO_FIT, *FIT_CURVES.values())):
            button = _WordButton(text, "Best fit")
            button.setFixedWidth(FIT_WIDTH)
            button.clicked.connect(lambda _=False, t=text: self._pick_fit(t))
            row.addWidget(button, at // 2, at % 2)
            self.fit_buttons[text] = button
        layout.addWidget(_small("Best fit"))
        layout.addLayout(row)
        self._fit_box = QWidget()
        self._fit_box.setObjectName("graphMenuClear")
        inside = QVBoxLayout(self._fit_box)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.setSpacing(6)
        self._build_style(inside, line)
        labels = QHBoxLayout()
        labels.setSpacing(8)
        for label, name in FIT_NAMES.items():
            button = _WordButton(name, "Label")
            button.clicked.connect(lambda _=False, one=label: self._set_fit(one, self._fit_curve))
            labels.addWidget(button)
            self.label_buttons[label] = button
        inside.addWidget(_small("Label"))
        inside.addLayout(labels)
        layout.addWidget(self._fit_box)
        self._show_fit()

    def _show_fit(self) -> None:
        label = self._fit_label
        chosen = NO_FIT if label is None else FIT_CURVES[self._fit_curve]
        for text, button in self.fit_buttons.items():
            button.setChecked(text == chosen)
        for one, choice in self.label_buttons.items():
            choice.setChecked(one is label)
        self._fit_box.setHidden(label is None)
        if self.isVisible():
            self._fit()

    def _pick_fit(self, text: str) -> None:
        if text == NO_FIT:
            self._set_fit(None, FitCurve.LINE)
            return
        curve = next(one for one, name in FIT_CURVES.items() if name == text)
        self._set_fit(self._fit_label or FitLabel.R_SQUARED, curve)

    def _set_fit(self, label: FitLabel | None, curve: FitCurve) -> None:
        changed = (label, curve) != (self._fit_label, self._fit_curve)
        self._fit_label, self._fit_curve = label, curve
        self._show_fit()  # also when the button pressed was the chosen one: it stays checked
        if changed:
            self.fit_picked.emit(label, curve)

    def _build_number(
        self, layout: QVBoxLayout, text: str, shown: bool, picked: SignalInstance
    ) -> None:
        """Label: none, or ``text``, which is a number worked out from the line."""
        row = QHBoxLayout()
        row.setSpacing(8)
        for on, name in ((False, NO_NUMBER), (True, text)):
            button = _WordButton(name, "Label")
            if name == POLAR_TEXT:
                button.setFixedWidth(POLAR_WIDTH)
            button.setChecked(on is shown)
            button.clicked.connect(lambda _=False, one=on: self._pick_number(one, picked))
            row.addWidget(button)
            self.number_buttons[on] = button
        row.addStretch()
        layout.addWidget(_small("Label"))
        layout.addLayout(row)

    def _pick_number(self, on: bool, picked: SignalInstance) -> None:
        for one, button in self.number_buttons.items():
            button.setChecked(one is on)
        picked.emit(on)

    def _build_shade(self, layout: QVBoxLayout, others: dict[int, tuple[GraphLine, str]]) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        for text in (NO_SHADE, TO_AXIS, TO_LINE):
            button = _WordButton(text, "Shade")
            button.clicked.connect(lambda _=False, t=text: self._pick_shade(t))
            row.addWidget(button)
            self.shade_buttons[text] = button
        if not others:
            self.shade_buttons[TO_LINE].setEnabled(False)
            self.shade_buttons[TO_LINE].setToolTip(NO_OTHER_LINE)
        layout.addWidget(_small("Shade"))
        layout.addLayout(row)
        curves = QWidget()
        curves.setObjectName("graphMenuClear")
        column = QVBoxLayout(curves)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(2)
        for index, (line, maths) in others.items():
            curve = _CurveButton(line, maths)
            curve.clicked.connect(lambda _=False, i=index: self._pick_curve(i))
            column.addWidget(curve)
            self.curve_buttons[index] = curve
        self._curves = QScrollArea()
        self._curves.setObjectName("graphMenuClear")
        self._curves.setFrameShape(QFrame.Shape.NoFrame)
        self._curves.setWidgetResizable(True)
        self._curves.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._curves.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._curves.setWidget(curves)
        self._curves.setFixedHeight(36 * min(max(len(others), 1), OTHERS_SHOWN))
        layout.addWidget(self._curves)
        self._value_box = QWidget()
        self._value_box.setObjectName("graphMenuClear")
        inside = QVBoxLayout(self._value_box)
        inside.setContentsMargins(0, 0, 0, 0)
        inside.setSpacing(6)
        values = QHBoxLayout()
        values.setSpacing(8)
        for value in ShadeValue:
            button = _WordButton(VALUE_NAMES[value], "Value")
            button.clicked.connect(lambda _=False, v=value: self._pick_value(v))
            values.addWidget(button)
            self.value_buttons[value] = button
        values.addStretch()
        inside.addWidget(_small("Value"))
        inside.addLayout(values)
        layout.addWidget(self._value_box)
        self._show_shade()

    def _show_shade(self) -> None:
        shade = self._shade
        to = None if shade is None else shade.to
        chosen = NO_SHADE if shade is None else TO_AXIS if to is None else TO_LINE
        for text, button in self.shade_buttons.items():
            button.setChecked(text == chosen)
        for index, curve in self.curve_buttons.items():
            curve.setChecked(index == to)
        for value, choice in self.value_buttons.items():
            choice.setChecked(shade is not None and value is shade.value)
        # Two curves have an area between them; an integral is one curve's.
        self.value_buttons[ShadeValue.INTEGRAL].setHidden(to is not None)
        self._curves.setHidden(to is None)
        self._value_box.setHidden(shade is None)
        if self.isVisible():
            self._fit()

    def _set_shade(self, shade: Shade | None) -> None:
        if shade == self._shade:
            self._show_shade()  # the button pressed stays checked
            return
        self._shade = shade
        self._show_shade()
        self.shade_picked.emit(shade)

    def _pick_shade(self, text: str) -> None:
        value = self._shade.value if self._shade is not None else ShadeValue.NONE
        if text == NO_SHADE:
            self._set_shade(None)
        elif text == TO_AXIS:
            self._set_shade(Shade(None, value))
        elif self._shade is not None and self._shade.to is not None:
            self._show_shade()
        else:
            self._set_shade(Shade(next(iter(self.curve_buttons)), value))

    def _pick_curve(self, index: int) -> None:
        value = self._shade.value if self._shade is not None else ShadeValue.NONE
        self._set_shade(Shade(index, value))

    def _pick_value(self, value: ShadeValue) -> None:
        if self._shade is not None:
            self._set_shade(replace(self._shade, value=value))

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
        if self.fit_buttons:
            rows.append(list(self.fit_buttons.values()))
        if self.style_buttons and (not self.fit_buttons or self._fit_label is not None):
            rows.append(list(self.style_buttons.values()))
        if self._fit_label is not None and self.label_buttons:
            rows.append(list(self.label_buttons.values()))
        if self.number_buttons:
            rows.append(list(self.number_buttons.values()))
        if self.shade_buttons:
            rows.append([b for b in self.shade_buttons.values() if b.isEnabled()])
            if self._shade is not None:
                if self._shade.to is not None:
                    rows += [[curve] for curve in self.curve_buttons.values()]
                rows.append([b for b in self.value_buttons.values() if not b.isHidden()])
        return [*rows, [self.hide_button]]

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # A Qt button keeps the arrow keys for itself, so the menu would never see them.
        if event.type() == QEvent.Type.KeyPress and isinstance(event, QKeyEvent):
            arrows = (Qt.Key.Key_Left, Qt.Key.Key_Right, Qt.Key.Key_Up, Qt.Key.Key_Down)
            if event.key() in arrows:
                self.keyPressEvent(event)
                return True
        return super().eventFilter(watched, event)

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
            if isinstance(chosen, _CurveButton):
                self._curves.ensureWidgetVisible(chosen, 0, 2)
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


class _AxisEnd(QLineEdit):
    """An end of an axis, with a degree sign at its right on an axis in degrees."""

    def __init__(self, text: str) -> None:
        super().__init__(text)
        self._degrees = False

    @property
    def in_degrees(self) -> bool:
        return self._degrees

    def show_degrees(self, on: bool) -> None:
        self._degrees = on
        self.setTextMargins(0, 0, SIGN_ROOM if on else 0, 0)
        self.setAccessibleDescription(IN_DEGREES if on else "")
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        if self._degrees:
            painter = QPainter(self)
            painter.setFont(maths_font(16))
            painter.setPen(QColor(current_tokens().text_muted))
            place = self.rect().adjusted(0, 0, -SIGN_ROOM + 2, 0)
            painter.drawText(
                place, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, DEGREE
            )


class AxesMenu(_SmallPopup):
    """The ends and labels of the axes, the grid, and the unit of the angles, which changes
    the graph's numbers with it (``core.graph_angles``). ``changed(graph)`` fires for each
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
        self.ends: list[_AxisEnd] = []
        self.letters: list[QLabel] = []
        for row, (axis, low, high) in enumerate(ends):
            letter = QLabel()
            self.letters.append(letter)
            layout.addWidget(letter, row, 0)
            for column, (word, value) in enumerate((("from", low), ("to", high))):
                field = _AxisEnd(number_text(value))
                self._dress(field, f"{axis} {word}", 84)
                field.textEdited.connect(self._take_ends)
                layout.addWidget(_small(word), row, 1 + 2 * column)
                layout.addWidget(field, row, 2 + 2 * column)
                self.ends.append(field)
        self.error_label = QLabel()
        self.error_label.setProperty("role", "error")
        self.error_label.setObjectName("graphMenuLabel")
        self.error_label.hide()
        layout.addWidget(self.error_label, 2, 0, 1, 5)
        self.label_names: list[QLabel] = []
        self.x_label_edit = self._field(graph.x_label, "Label for x", 0)
        self.y_label_edit = self._field(graph.y_label, "Label for y", 0)
        for row, edit in ((3, self.x_label_edit), (4, self.y_label_edit)):
            edit.setMaxLength(MAX_LABEL)
            edit.textEdited.connect(self._take_labels)
            name = _small("")
            self.label_names.append(name)
            layout.addWidget(name, row, 0, 1, 2)
            layout.addWidget(edit, row, 2, 1, 3)
        self.grid_check = _GridCheck("Show the grid")
        self.grid_check.setChecked(graph.grid)
        self.grid_check.toggled.connect(self._take_grid)
        layout.addWidget(self.grid_check, 5, 0, 1, 5)
        self.unwanted_check: _GridCheck | None = None
        self.corners_check: _GridCheck | None = None
        if has_region(read_graph(graph)):
            rule = QFrame()
            rule.setProperty("role", "separator")
            layout.addWidget(rule, 6, 0, 1, 5)
            self.unwanted_check = _GridCheck(UNWANTED_TEXT)
            self.unwanted_check.setChecked(graph.unwanted)
            self.unwanted_check.toggled.connect(lambda on: self._take(unwanted=on))
            layout.addWidget(self.unwanted_check, 7, 0, 1, 5)
            self.corners_check = _GridCheck(CORNERS_TEXT)
            self.corners_check.setChecked(graph.corners)
            self.corners_check.toggled.connect(lambda on: self._take(corners=on))
            layout.addWidget(self.corners_check, 8, 0, 1, 5)
        for row in (9, 11):
            rule = QFrame()
            rule.setProperty("role", "separator")
            layout.addWidget(rule, row, 0, 1, 5)
        self.complex_check = _GridCheck(COMPLEX_TEXT)
        self.complex_check.setChecked(graph.complex)
        self.complex_check.toggled.connect(self._take_complex)
        layout.addWidget(self.complex_check, 10, 0, 1, 5)
        layout.addWidget(_small(UNIT_TEXT), 12, 0, 1, 2)
        layout.addWidget(self._build_unit(), 12, 2, 1, 3)
        self.x_check, self.y_check = _GridCheck(""), _GridCheck("")
        self.x_check.toggled.connect(lambda on: self._take_ticks(x_angle=on))
        self.y_check.toggled.connect(lambda on: self._take_ticks(y_angle=on))
        layout.addWidget(self.x_check, 13, 0, 1, 5)
        layout.addWidget(self.y_check, 14, 0, 1, 5)
        self._show_names()
        self._show_unit()

    def _build_unit(self) -> QFrame:
        """Radians | Degrees: the arrows go from one to the other, as a click does."""
        switch = QFrame()
        switch.setObjectName("graphMode")
        switch.setAccessibleName(UNIT_TEXT)
        switch.setFixedHeight(40)
        row = QHBoxLayout(switch)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(0)
        self._units = QButtonGroup(self)
        self.radians_button, self.degrees_button = (QPushButton(text) for text in UNITS)
        for button in (self.radians_button, self.degrees_button):
            button.setObjectName("graphModeButton")
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setFixedHeight(34)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            self._units.addButton(button)
            row.addWidget(button, 1)
        (self.degrees_button if self._graph.degrees else self.radians_button).setChecked(True)
        self._pill = motion.SlidingPill(
            switch, [self.radians_button, self.degrees_button], design_scale.pill(34)
        )
        self.degrees_button.toggled.connect(self._take_unit)
        return switch

    def _show_unit(self) -> None:
        """What the unit changes here: the ends of an axis, and what the two ticks say."""
        graph = self._graph
        what = DEGREES_ON if graph.degrees else PI_ON
        ticks = ((self.x_check, "x", graph.x_angle), (self.y_check, "y", graph.y_angle))
        for at, (check, axis, on) in enumerate(ticks):
            check.blockSignals(True)
            check.setText(what.format(axis=axis))
            check.setChecked(on)
            check.blockSignals(False)
            check.setHidden(graph.complex)  # Re and Im are never angles
            for field in self.ends[2 * at : 2 * at + 2]:
                field.show_degrees(graph.degrees and on and not graph.complex)

    def _show_names(self) -> None:
        """What the axes are called here: x and y, or Re and Im."""
        plane = self._graph.complex
        for at, axis in enumerate(("Re", "Im") if plane else ("x", "y")):
            self.letters[at].setText(axis)
            self.letters[at].setFont(maths_font(18, italic=not plane))
            self.label_names[at].setText(f"Label for {axis}")
            for field, word in zip(self.ends[2 * at : 2 * at + 2], ("from", "to"), strict=True):
                field.setAccessibleName(f"{axis} {word}")
        for name, edit in zip(
            self.label_names, (self.x_label_edit, self.y_label_edit), strict=True
        ):
            edit.setAccessibleName(name.text())

    @Slot(bool)
    def _take_complex(self, on: bool) -> None:
        graph = self._graph.in_complex(on)
        self.x_label_edit.setText(graph.x_label)
        self.y_label_edit.setText(graph.y_label)
        self._take(complex=on, x_label=graph.x_label, y_label=graph.y_label)
        self._show_names()
        self._show_unit()
        self._fit()

    @Slot(bool)
    def _take_unit(self, degrees: bool) -> None:
        graph = in_unit(self._graph, degrees)
        view = graph.view
        ends = (view.x_min, view.x_max, view.y_min, view.y_max)
        for field, value in zip(self.ends, ends, strict=True):
            field.setText(number_text(value))
            _mark(field, False)
        self.error_label.hide()
        self._take(**{one.name: getattr(graph, one.name) for one in fields(graph)})
        self._show_unit()
        self._fit()

    def _take_ticks(self, **change: bool) -> None:
        self._take(**change)
        self._show_unit()

    def _field(self, text: str, name: str, width: int) -> QLineEdit:
        field = QLineEdit(text)
        self._dress(field, name, width)
        return field

    def _dress(self, field: QLineEdit, name: str, width: int) -> None:
        field.setProperty("role", "field")
        field.setAccessibleName(name)
        if width:
            field.setFixedWidth(width)

    def popup_at(self, point: QPoint) -> None:
        super().popup_at(point)
        self.ends[0].setFocus(Qt.FocusReason.PopupFocusReason)
        self.ends[0].selectAll()

    def _take(self, **change: object) -> None:
        self._graph = replace(self._graph, **change)  # type: ignore[arg-type]
        self.changed.emit(self._graph)

    @Slot()
    def _take_ends(self) -> None:
        values = [_number(field.text(), self._graph.degrees) for field in self.ends]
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


def _number(text: str, degrees: bool) -> float | None:
    try:
        tree = parse(text)
        value = constant(in_degrees(tree) if degrees else tree)
    except ExprError:
        return None
    return value if math.isfinite(value) else None


def _mark(field: QLineEdit, wrong: bool) -> None:
    if bool(field.property("wrong")) != wrong:
        field.setProperty("wrong", wrong)
        field.style().unpolish(field)
        field.style().polish(field)

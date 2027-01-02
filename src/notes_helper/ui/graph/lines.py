"""The lines of the graph sketcher (task 8.10), Desmos-like: one row for each, with its
colour, and under it a slider (``a = 2``) or what is wrong with it.

The line being typed shows as typed; the others are typeset as maths. Enter goes on to a
new line below, Up and Down go to the line above and below, Backspace in an empty line
removes it. Ctrl/Cmd+Z and Ctrl/Cmd+Y are the sketcher's, not one field's. Two columns
pasted into a line become points (task 9.24); other text is pasted as in any field.

The panel only shows a graph and says what the student did: the sketcher makes the change
and hands the new graph back with ``set_graph``.
"""

from __future__ import annotations

from collections.abc import Sequence
from html import escape
from typing import Final

from PySide6.QtCore import (
    QByteArray,
    QEvent,
    QPointF,
    QRect,
    QRectF,
    QSize,
    QSizeF,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QContextMenuEvent,
    QEnterEvent,
    QFocusEvent,
    QKeyEvent,
    QKeySequence,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPolygonF,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import (
    QAbstractButton,
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.equation import render
from notes_helper.core.graph import (
    LINE_LENGTH,
    MAX_LINES,
    POINTS_SHOWN,
    FitCurve,
    Graph,
    GraphLine,
    GraphRead,
    LineKind,
    LineStyle,
    Read,
    fit_of,
    slider_step,
    slider_value,
)
from notes_helper.core.graph_angles import has_angles
from notes_helper.core.graph_chance import PRESET_LINES, chance
from notes_helper.core.graph_chance import shown as probability
from notes_helper.core.graph_complex import result
from notes_helper.core.graph_expr import DEGREE, ExprError, constant, number_text, parse
from notes_helper.core.graph_fit import Piece, Pieces, equation, r_squared
from notes_helper.core.graph_paste import read_columns
from notes_helper.core.graph_region import edge_style
from notes_helper.core.graph_shade import notes, shaded
from notes_helper.ui.graph.menus import COLOUR_NAMES, STYLE_NAMES
from notes_helper.ui.graph.painter import IN_DEGREES, MINUS, code_families, curve_pen, maths_font
from notes_helper.ui.icons import icon
from notes_helper.ui.text_formats import math_font_file
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon, theme_signal

MATHS_SIZE: Final = 19
TYPED_SIZE: Final = 18
UNIT_SIZE: Final = 17
RIGHT: Final = Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
PLACEHOLDER: Final = "y = x^2"
FIT_SIZE: Final = 16
ADD_TEXT: Final = "Add line"
DISTRIBUTION_TEXT: Final = "Add distribution"
EXAMPLES: Final = (
    ("a curve", "x^2 + y^2 = 4"),
    ("a point", "(1, 2)"),
    ("a slider", "a = 2"),
    ("part of a line", "y = x {0 < x < 3}"),
)


PLANE_PLACEHOLDER: Final = "z = 3 + 4i"  # in the complex plane, and
PLANE_EXAMPLES: Final = (
    ("a locus", "|z - 2| = 3"),
    ("a half-line", "arg(z - 1) = pi/4"),
    ("a region", "|z| < 2"),
    ("roots", "z^3 = 8"),
    ("a conjugate", "conj(z)"),
)


def rows_html(rows: Sequence[Pieces]) -> str:
    """The equation of a best fit and its r\u00b2, or a probability, for a label: on one row
    where they fit."""

    def html(pieces: Pieces) -> str:
        done = ""
        for text, italic, raised in pieces:
            said = escape(text).replace(" ", "&nbsp;")
            said = f"<sup>{said}</sup>" if raised else said
            done += f'<span style="{_families(italic)}">{said}</span>'
        return done

    return "&nbsp;&nbsp;&nbsp; ".join(html(row) for row in rows if row)


def worked_out_pieces(text: str) -> Pieces:
    """``= 3 + 4i``, with its i in italics."""
    if not text.endswith("i"):
        return (Piece(text),)
    return Piece(text[:-1]), Piece("i", True)


def _families(italic: bool) -> str:
    font = maths_font(FIT_SIZE, italic=italic)
    names = ", ".join(f"'{name}'" for name in font.families())
    return f"font-family: {names}; font-style: {'italic' if italic else 'normal'}"


class KeyButton(QAbstractButton):
    """A line's colour and style as a short piece of it: a button for the pop-up that
    changes them. A point shows as a point, a complex number as an arrow, a hidden line as
    a crossed eye, and a line with something wrong as a warning."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(36, 36)
        self.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._line = GraphLine()
        self._point = False
        self._wrong = False
        self._shaded = False
        self._bars = False
        self._arrow = False
        self._style = LineStyle.SOLID

    def show_line(
        self,
        line: GraphLine,
        *,
        point: bool,
        wrong: bool,
        shaded: bool = False,
        edge: LineStyle | None = None,
        bars: bool = False,
        arrow: bool = False,
    ) -> None:
        """``edge``: of a region, whose sign sets its dash and not the line's style."""
        self._line, self._point, self._wrong, self._shaded = line, point, wrong, shaded
        self._bars, self._arrow = bars, arrow
        self._style = edge or line.style
        look = COLOUR_NAMES[line.colour]
        if point and line.fit is not None:
            kind = "line" if line.fit_curve is FitCurve.LINE else line.fit_curve.value
            look += f", {STYLE_NAMES[line.style].lower()} {kind} of best fit"
        elif bars:
            look += ", bars"
        elif arrow:
            look += f", {STYLE_NAMES[line.style].lower()} arrow"
        elif edge is not None:
            look += f", region with a {STYLE_NAMES[edge].lower()} edge"
        elif not point:
            look += f", {STYLE_NAMES[line.style].lower()}"
        if shaded and edge is None:
            look += ", shaded"
        if line.hidden:
            look += ", hidden"
        self.setToolTip("Colour and line")
        self.setAccessibleName(f"Colour and line: {look}")
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.underMouse() or self.hasFocus():
            painter.setPen(QPen(QColor(tokens.accent), 2) if self.hasFocus() else Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.accent_soft))
            corner = design_scale.MEDIUM
            painter.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), corner, corner)
        middle = QPointF(self.width() / 2, self.height() / 2)
        if self._wrong or self._line.hidden:
            name, colour = (
                ("warning", tokens.danger) if self._wrong else ("eye_off", tokens.text_muted)
            )
            painter.drawPixmap(
                (middle - QPointF(10, 10)).toPoint(), icon(name, colour, 20).pixmap(20, 20)
            )
            return
        colour = str(getattr(tokens, f"note_{self._line.colour}"))
        if self._point and self._line.fit is not None:
            painter.setPen(curve_pen(colour, LineStyle.SOLID, 2.5))
            if self._line.fit_curve is FitCurve.LINE:
                painter.drawLine(middle + QPointF(-12, 7), middle + QPointF(12, -7))
            else:
                bent = QPainterPath(middle + QPointF(-12, 8))
                bent.quadTo(middle + QPointF(4, 9), middle + QPointF(12, -9))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(bent)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colour))
            for x, y in ((-7, -3), (1, 6), (8, -10)):
                painter.drawEllipse(middle + QPointF(x, y), 3, 3)
            return
        if self._point:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colour))
            painter.drawEllipse(middle, 6, 6)
            return
        if self._arrow:
            pen = curve_pen(colour, LineStyle.SOLID, 3.5)
            painter.setPen(pen)
            painter.drawLine(middle + QPointF(-9, 8), middle + QPointF(4, -3.5))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colour))
            head = (QPointF(11, -10), QPointF(5.5, 2), QPointF(-1.5, -6))
            painter.drawPolygon(QPolygonF([middle + place for place in head]))
            return
        if self._bars:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(colour))
            for left, height in ((-10.5, 8.0), (-3.0, 17.0), (4.5, 12.0)):
                painter.drawRect(QRectF(middle.x() + left, middle.y() + 9 - height, 6, height))
            return
        if self._shaded:
            middle -= QPointF(0, 3)
            fill = QColor(colour)
            fill.setAlphaF(0.35)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill)
            corner = design_scale.TINY
            painter.drawRoundedRect(QRectF(middle.x() - 10, middle.y(), 20, 12), corner, corner)
        pen = curve_pen(colour, LineStyle.SOLID, 4)
        if self._style is not LineStyle.SOLID:
            dashed = self._style is LineStyle.DASHED
            pen.setDashPattern([1.0, 1.75] if dashed else [0.12, 1.5])
        painter.setPen(pen)
        painter.drawLine(middle - QPointF(10, 0), middle + QPointF(10, 0))


class LineField(QLineEdit):
    """What a line says: as typed while it has the focus, else typeset."""

    enter_pressed = Signal()
    remove_requested = Signal()
    step_requested = Signal(int)  # -1 to the line above, 1 to the one below
    undo_requested = Signal()
    redo_requested = Signal()
    focused = Signal()
    columns_pasted = Signal(object)  # Columns

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("graphLine")
        self.setFont(maths_font(TYPED_SIZE))
        self.setMaxLength(LINE_LENGTH)
        self.setFrame(False)
        self._maths = ""
        self._drawn_key: tuple[str, str] = ("", "")
        self._drawn: QSvgRenderer | None = None

    def set_maths(self, latex: str) -> None:
        """What to show typeset ("": the text as typed)."""
        if latex != self._maths:
            self._maths = latex
            self.update()

    def typeset(self) -> bool:
        """Whether the line shows as maths now."""
        return not self.hasFocus() and self._renderer() is not None

    def _renderer(self) -> QSvgRenderer | None:
        colour = current_tokens().text
        key = (self._maths, colour)
        if key != self._drawn_key:
            self._drawn_key, self._drawn = key, None
            if self._maths:
                drawn = render(self._maths, MATHS_SIZE, colour, math_font_file())
                if drawn.ok:
                    svg = QSvgRenderer(QByteArray(drawn.svg.encode("utf-8")))
                    self._drawn = svg if svg.isValid() else None
        return self._drawn

    def paintEvent(self, event: QPaintEvent) -> None:
        svg = None if self.hasFocus() else self._renderer()
        if svg is None:
            super().paintEvent(event)
            return
        size = QSizeF(svg.defaultSize())
        room = QSizeF(self.width() - 6, self.height() - 2)
        scale = min(1.0, room.width() / size.width(), room.height() / size.height())
        if scale < 0.45:  # too long to read: its start, as typed
            super().paintEvent(event)
            return
        shown = size * scale
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        top = (self.height() - shown.height()) / 2
        svg.render(painter, QRectF(2, top, shown.width(), shown.height()))

    def event(self, event: QEvent) -> bool:
        # Undo and redo are the sketcher's: a field would only know its own typing.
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
        if event.matches(QKeySequence.StandardKey.Undo):
            self.undo_requested.emit()
        elif is_redo(event):
            self.redo_requested.emit()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.enter_pressed.emit()
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down) and not event.modifiers() & ~(
            Qt.KeyboardModifier.KeypadModifier
        ):
            self.step_requested.emit(1 if key == Qt.Key.Key_Down else -1)
        elif key == Qt.Key.Key_Backspace and not self.text():
            self.remove_requested.emit()
        elif event.matches(QKeySequence.StandardKey.Paste):
            self.paste_text()
        else:
            super().keyPressEvent(event)

    @Slot()
    def paste_text(self) -> None:
        """Paste: two columns as points, anything else as the text it is."""
        columns = read_columns(QApplication.clipboard().text())
        if columns is None:
            self.paste()
        else:
            self.columns_pasted.emit(columns)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = self.createStandardContextMenu()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        paste = menu.findChild(QAction, "edit-paste")
        if isinstance(paste, QAction):
            paste.triggered.disconnect()
            paste.triggered.connect(self.paste_text)
        menu.popup(event.globalPos())

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.focused.emit()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if event.reason() != Qt.FocusReason.PopupFocusReason:
            self.deselect()
        self.update()


def is_redo(event: QKeyEvent) -> bool:
    """Redo as the system has it, or as the other one does: both Ctrl+Y and Ctrl+Shift+Z."""
    if event.matches(QKeySequence.StandardKey.Redo):
        return True
    both = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    if event.key() == Qt.Key.Key_Z and event.modifiers() == both:
        return True
    return event.key() == Qt.Key.Key_Y and event.modifiers() == Qt.KeyboardModifier.ControlModifier


class ValueSlider(QWidget):
    """A slider for a letter's value. The arrows move it a step (PageUp and PageDown ten),
    Home and End go to its ends."""

    moved = Signal(float)
    let_go = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(20)
        self._value, self._low, self._high = 0.0, -5.0, 5.0
        self._held = False

    @property
    def value(self) -> float:
        return self._value

    def show_value(self, name: str, value: float, low: float, high: float) -> None:
        self._value, self._low, self._high = value, low, high
        self.setAccessibleName(f"Value of {name}")
        self.setAccessibleDescription(number_text(value))
        self.update()

    def _set(self, value: float) -> None:
        value = slider_value(value, self._low, self._high)
        if value != self._value:
            self._value = value
            self.update()
            self.moved.emit(value)

    def handle_x(self) -> float:
        share = (self._value - self._low) / (self._high - self._low)
        return 8 + min(max(share, 0.0), 1.0) * (self.width() - 16)

    def _at(self, x: float) -> float:
        share = min(max((x - 8) / max(self.width() - 16, 1), 0.0), 1.0)
        return self._low + share * (self._high - self._low)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._held = True
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._set(self._at(event.position().x()))
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._held:
            self._set(self._at(event.position().x()))
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._held:
            self._held = False
            self.let_go.emit()
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        step = slider_step(self._low, self._high)
        match event.key():
            case Qt.Key.Key_Left | Qt.Key.Key_Down:
                self._set(self._value - step)
            case Qt.Key.Key_Right | Qt.Key.Key_Up:
                self._set(self._value + step)
            case Qt.Key.Key_PageDown:
                self._set(self._value - 10 * step)
            case Qt.Key.Key_PageUp:
                self._set(self._value + 10 * step)
            case Qt.Key.Key_Home:
                self._set(self._low)
            case Qt.Key.Key_End:
                self._set(self._high)
            case _:
                super().keyPressEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.let_go.emit()
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        middle, at = self.height() / 2, self.handle_x()
        for colour, end in ((tokens.border, self.width() - 8.0), (tokens.accent, at)):
            painter.setPen(curve_pen(colour, LineStyle.SOLID, 4))
            painter.drawLine(QPointF(8, middle), QPointF(end, middle))
        painter.setPen(QPen(QColor(tokens.text), 2) if self.hasFocus() else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.accent))
        painter.drawEllipse(QPointF(at, middle), 8 if not self.hasFocus() else 7.5, 8)


class EndField(QLineEdit):
    """An end of a slider, typed in place: Enter or leaving it takes the number, Escape
    puts the old one back."""

    taken = Signal(float)

    def __init__(self, name: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("graphEnd")
        self.setFrame(False)
        self.setFixedWidth(38)
        self.setAccessibleName(name)
        self.setToolTip(name)
        self._value = 0.0
        self.editingFinished.connect(self._take)

    def show_value(self, value: float) -> None:
        self._value = value
        if not self.hasFocus():
            self.setText(number_text(value).replace("-", MINUS))
            self.setCursorPosition(0)

    @Slot()
    def _take(self) -> None:
        try:
            value = constant(parse(self.text()))
        except ExprError:
            value = self._value
        self.setText(number_text(self._value).replace("-", MINUS))
        if value == value and abs(value) < 1e9 and value != self._value:
            self.taken.emit(value)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self.isModified():
            self.setText(number_text(self._value).replace("-", MINUS))
            return
        super().keyPressEvent(event)


class LineRow(QFrame):
    """One line. Its signals are the student's; ``show_line`` is the graph's."""

    edited = Signal(str)
    look_requested = Signal()
    remove_requested = Signal()
    value_moved = Signal(float)
    ends_changed = Signal(float, float)
    step_ended = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("graphRow")
        self.line = GraphLine()
        self.read = Read(LineKind.EMPTY)
        self.key_button = KeyButton()
        self.key_button.clicked.connect(self.look_requested)
        self.field = LineField()
        self.field.textEdited.connect(self.edited)
        self.remove_button = QToolButton()
        self.remove_button.setProperty("role", "iconSmall")
        self.remove_button.setFixedSize(28, 28)
        self.remove_button.setIconSize(QSize(18, 18))
        self.remove_button.setToolTip("Remove this line")
        self.remove_button.setAccessibleName("Remove this line")
        self.remove_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.remove_button.clicked.connect(self.remove_requested)
        set_icon(self.remove_button, "close", "text_muted", 18)
        self.count_label = QLabel()
        self.count_label.setObjectName("graphCount")
        self.count_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        for button in (self.key_button, self.remove_button):
            kept = button.sizePolicy()
            kept.setRetainSizeWhenHidden(True)
            button.setSizePolicy(kept)
        self.slider = ValueSlider()
        self.slider.moved.connect(self.value_moved)
        self.slider.let_go.connect(self.step_ended)
        self.low_field = EndField("Least value")
        self.low_field.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.high_field = EndField("Greatest value")
        self.low_field.taken.connect(lambda v: self.ends_changed.emit(v, self.line.high))
        self.high_field.taken.connect(lambda v: self.ends_changed.emit(self.line.low, v))
        self.error_label = QLabel()
        self.error_label.setObjectName("graphError")
        self.error_label.setWordWrap(True)
        layout = QGridLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setHorizontalSpacing(6)
        layout.setVerticalSpacing(0)
        layout.setColumnMinimumWidth(0, 36)
        layout.setColumnStretch(1, 1)
        layout.addWidget(self.key_button, 0, 0)
        self.unit_label = QLabel(DEGREE)
        self.unit_label.setObjectName("graphUnit")
        self.unit_label.setFont(maths_font(UNIT_SIZE))
        self.unit_label.setToolTip(IN_DEGREES)
        typed = QHBoxLayout()
        typed.setSpacing(6)
        typed.addWidget(self.field, 1)
        typed.addWidget(self.unit_label)
        layout.addLayout(typed, 0, 1)
        layout.addWidget(self.remove_button, 0, 2, RIGHT)
        self.slider_box = QWidget()
        self.slider_box.setObjectName("graphClear")
        sliding = QHBoxLayout(self.slider_box)
        sliding.setContentsMargins(0, 0, 0, 0)
        sliding.setSpacing(4)
        sliding.addWidget(self.low_field)
        sliding.addWidget(self.slider, 1)
        sliding.addWidget(self.high_field)
        layout.addWidget(self.slider_box, 1, 0, 1, 3)
        layout.addWidget(self.error_label, 1, 1, 1, 2)
        self.fit_label = QLabel()
        self.fit_label.setObjectName("graphFit")
        self.fit_label.setTextFormat(Qt.TextFormat.RichText)
        self.fit_label.setFont(maths_font(FIT_SIZE))
        self.fit_label.setWordWrap(True)
        layout.addWidget(self.fit_label, 2, 1, 1, 2)
        self.note_label = QLabel()
        self.note_label.setObjectName("graphShadeNote")
        self.note_label.setWordWrap(True)
        layout.addWidget(self.note_label, 3, 1, 1, 2)
        layout.addWidget(self.count_label, 0, 2, RIGHT)
        layout.setRowMinimumHeight(0, 36)
        self.field.setMinimumHeight(36)
        self.show_line(self.line, self.read, "")
        self.show_focus()

    def show_line(
        self,
        line: GraphLine,
        read: Read,
        value: str,
        note: str = "",
        under: Sequence[Pieces] = (),
        parted: bool = False,
        degrees: bool = False,
        worked_out: str = "",
    ) -> None:
        """``value``: what a line such as ``b = 2a`` comes to. ``note``: why its shade has
        no number, or what a paste left out. ``under``: its best fit, or the probability of
        its part, in numbers. ``parted``: a distribution with its part shaded. ``degrees``:
        its angles are in degrees, which a small sign at its end says. ``worked_out``: what
        a complex number comes to."""
        self.line, self.read = line, read
        if self.field.text() != line.text:
            at = self.field.cursorPosition()
            self.field.setText(line.text)
            self.field.setCursorPosition(min(at, len(line.text)) if self.field.hasFocus() else 0)
        wrong = read.kind is LineKind.ERROR
        slider = read.kind is LineKind.SLIDER
        self.field.set_maths("" if wrong else read.latex() + value)
        self.key_button.show_line(
            line,
            point=read.kind in (LineKind.POINTS, LineKind.ROOTS),
            wrong=wrong,
            shaded=shaded(line, read) is not None or read.kind is LineKind.REGION or parted,
            edge=edge_style(read),
            bars=read.kind is LineKind.BARS,
            arrow=read.kind is LineKind.NUMBER,
        )
        # A slider has no colour; its place stays, so every line starts at the same one.
        given = read.kind in (LineKind.SLIDER, LineKind.VALUE)
        self.key_button.setVisible(not given)
        self.slider_box.setVisible(slider)
        if slider and read.tree is not None:
            low, high = line.low, line.high
            self.slider.show_value(read.name, constant(read.tree), low, high)
            self.low_field.show_value(low)
            self.high_field.show_value(high)
        self.error_label.setText(read.error)
        self.error_label.setVisible(wrong)
        if worked_out:
            under = [worked_out_pieces(worked_out)]
        self.fit_label.setText(rows_html(under))
        self.fit_label.setVisible(any(under))
        crowded = read.kind is LineKind.POINTS and len(read.points) > POINTS_SHOWN
        many = len(read.points) if crowded else 0
        self.count_label.setText(f"{many} points" if many else "")
        self.show_focus()
        self.note_label.setText(note)
        self.note_label.setVisible(bool(note))
        self.unit_label.setVisible(degrees)
        said = [read.error or note, worked_out, IN_DEGREES if degrees else ""]
        self.field.setAccessibleDescription(". ".join(filter(None, said)))
        self.update()

    def restyle(self) -> None:
        for child in (self.field, self.key_button, self.slider):
            child.update()
        self.update()

    def enterEvent(self, event: QEnterEvent) -> None:
        super().enterEvent(event)
        self.show_focus()

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        self.show_focus()

    def show_focus(self) -> None:
        """The outline and the remove button are for the line in use; the button's place
        stays, so nothing moves. Else how many points there are has that place."""
        in_use = self.underMouse() or self.in_use()
        self.remove_button.setVisible(in_use)
        self.count_label.setVisible(not in_use and bool(self.count_label.text()))
        self.update()

    def in_use(self) -> bool:
        focused = QApplication.focusWidget()
        return focused is not None and self.isAncestorOf(focused)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self.field.setFocus(Qt.FocusReason.MouseFocusReason)
        event.accept()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(Qt.PenStyle.NoPen)
        inset = 0.0
        if self.field.hasFocus():
            pen, inset = QPen(QColor(tokens.accent), 2), 1.0
        elif self.read.kind is LineKind.ERROR:
            pen, inset = QPen(QColor(tokens.danger), 1), 0.5
        painter.setPen(pen)
        painter.setBrush(QColor(tokens.surface_raised))
        rect = QRectF(self.rect()).adjusted(inset, inset, -inset, -inset)
        painter.drawRoundedRect(rect, design_scale.MEDIUM, design_scale.MEDIUM)


class _AddButton(QPushButton):
    def __init__(self, text: str, name: str) -> None:
        super().__init__(f"  {text}")
        self.setObjectName("graphAdd")
        self.setAccessibleName(text)
        self.setIconSize(QSize(20, 20))
        self.setAutoDefault(False)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        set_icon(self, name, "accent")


class _ListButton(_AddButton):
    """A button that opens a list, with an arrow at its right."""

    def __init__(self, text: str, name: str) -> None:
        super().__init__(text, name)
        self.setProperty("list", "true")  # for room for the arrow
        self.setProperty("open", "false")

    def show_open(self, shown: bool) -> None:
        self.setProperty("open", "true" if shown else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        tokens = current_tokens()
        colour = tokens.accent if self.isEnabled() else tokens.text_muted
        place = QRect(self.width() - 32, (self.height() - 16) // 2, 16, 16)
        icon("chevron_down", colour, 16).paint(QPainter(self), place)


class LinesPanel(QScrollArea):
    """All the lines, "Add line", and a few examples while the graph is empty."""

    text_changed = Signal(int, str)
    added = Signal(int)  # a new line wanted at this index
    distribution_requested = Signal()  # the list of distributions to add wanted
    columns_pasted = Signal(int, object)  # Columns, into this line
    removed = Signal(int)
    look_requested = Signal(int)
    value_changed = Signal(int, float)
    ends_changed = Signal(int, float, float)
    step_ended = Signal()
    line_focused = Signal(int)
    undo_requested = Signal()
    redo_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("graphLines")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.rows: list[LineRow] = []
        host = QWidget()
        host.setObjectName("graphClear")
        self._layout = QVBoxLayout(host)
        self._layout.setContentsMargins(0, 0, 0, 8)
        self._layout.setSpacing(8)
        self.add_button = _AddButton(ADD_TEXT, "plus")
        self.add_button.clicked.connect(lambda: self.added.emit(len(self.rows)))
        self.distribution_button = _ListButton(DISTRIBUTION_TEXT, "normal_curve")
        self.distribution_button.clicked.connect(lambda: self.distribution_requested.emit())
        self.examples = _Examples()
        self._layout.addWidget(self.add_button, 0, Qt.AlignmentFlag.AlignLeft)
        self._layout.addWidget(self.distribution_button, 0, Qt.AlignmentFlag.AlignLeft)
        self._layout.addWidget(self.examples)
        self.meeting = _Meeting()
        self._layout.addWidget(self.meeting)
        self._layout.addStretch()
        self.setWidget(host)
        theme_signal().changed.connect(self._restyle)

    @Slot()
    def _restyle(self) -> None:
        for row in self.rows:
            row.restyle()

    def set_graph(
        self, graph: Graph, read: GraphRead, pasted: tuple[int, str] | None = None
    ) -> None:
        """``pasted``: a line, and what to say about the points just pasted into it."""
        while len(self.rows) > len(graph.lines):
            row = self.rows.pop()
            self._layout.removeWidget(row)
            row.hide()
            row.deleteLater()
        while len(self.rows) < len(graph.lines):
            self._add_row()
        why = notes(graph, read)
        if pasted is not None:
            why[pasted[0]] = pasted[1]
        lines = zip(self.rows, graph.lines, read.lines, strict=True)
        for index, (row, line, said) in enumerate(lines):
            value = ""
            if said.kind is LineKind.VALUE and said.name in read.values:
                value = f" = {number_text(round(read.values[said.name], 4))}"
            fit = fit_of(line, said, read.values)
            under = [probability(graph, read, index)]
            if fit is not None and fit.ok:
                under = [equation(fit), r_squared(fit)]
            part = chance(line, said, read.values)
            parted = part is not None and not part.reason
            degrees = graph.degrees and has_angles(said)
            row.show_line(
                line, said, value, why.get(index, ""), under, parted, degrees, result(said)
            )
        blank = graph.is_blank()
        if self.rows:
            start = PLANE_PLACEHOLDER if graph.complex else PLACEHOLDER
            self.rows[0].field.setPlaceholderText(start if blank else "")
        self.examples.show_plane(graph.complex)
        self.examples.setVisible(blank)
        self.add_button.setEnabled(len(graph.lines) < MAX_LINES)
        self.distribution_button.setEnabled(len(graph.lines) <= MAX_LINES - PRESET_LINES)

    def show_meeting(self, text: str) -> None:
        """What to say about the overlap of the regions, "" for nothing."""
        self.meeting.show_text(text)

    def _add_row(self) -> None:
        row = LineRow()
        index = len(self.rows)
        self.rows.append(row)
        self._layout.insertWidget(index, row)
        field = row.field
        field.setAccessibleName(f"Line {index + 1}")
        row.edited.connect(lambda text: self.text_changed.emit(index, text))
        row.look_requested.connect(lambda: self.look_requested.emit(index))
        row.remove_requested.connect(lambda: self.removed.emit(index))
        row.value_moved.connect(lambda value: self.value_changed.emit(index, value))
        row.ends_changed.connect(lambda low, high: self.ends_changed.emit(index, low, high))
        row.step_ended.connect(self.step_ended)
        field.enter_pressed.connect(lambda: self.added.emit(index + 1))
        field.remove_requested.connect(lambda: self.removed.emit(index))
        field.step_requested.connect(lambda step: self.focus_line(index + step))
        field.undo_requested.connect(self.undo_requested)
        field.redo_requested.connect(self.redo_requested)
        field.focused.connect(lambda: self.line_focused.emit(index))
        field.columns_pasted.connect(lambda found: self.columns_pasted.emit(index, found))
        row.show()  # now, not at Qt's next turn: the cursor may go into it at once

    def show_focus(self) -> None:
        for row in self.rows:
            row.show_focus()

    def line_in_use(self) -> int | None:
        """The line the focus is anywhere in: its text, its slider, its buttons."""
        return next((i for i, row in enumerate(self.rows) if row.in_use()), None)

    def current_line(self) -> int | None:
        """The line whose text has the focus."""
        return next((i for i, row in enumerate(self.rows) if row.field.hasFocus()), None)

    def focus_line(self, index: int, *, end: bool = False) -> None:
        """Put the cursor in line ``index``, or the nearest one there is."""
        if not self.rows:
            return
        row = self.rows[min(max(index, 0), len(self.rows) - 1)]
        row.field.setFocus(Qt.FocusReason.OtherFocusReason)
        if end:
            row.field.end(False)
        self.show_row(row)

    def show_row(self, row: LineRow) -> None:
        host = self.widget()
        if host is not None:
            host.adjustSize()
        self.ensureWidgetVisible(row, 0, 60)


class _Meeting(QWidget):
    """A line across, and under it that the regions have no overlap, or none that shows."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("graphClear")
        rule = QFrame()
        rule.setProperty("role", "separator")
        self._icon = QLabel()
        self._icon.setFixedSize(20, 20)
        self.label = QLabel()
        self.label.setObjectName("graphShadeNote")
        self.label.setWordWrap(True)
        layout = QGridLayout(self)
        layout.setContentsMargins(8, 4, 8, 0)
        layout.setHorizontalSpacing(10)
        layout.setVerticalSpacing(12)
        layout.addWidget(rule, 0, 0, 1, 2)
        layout.addWidget(self._icon, 1, 0, Qt.AlignmentFlag.AlignTop)
        layout.addWidget(self.label, 1, 1)
        layout.setColumnStretch(1, 1)
        theme_signal().changed.connect(self._restyle)
        self._restyle()
        self.hide()

    @Slot()
    def _restyle(self) -> None:
        self._icon.setPixmap(icon("info", current_tokens().text_muted, 20).pixmap(20, 20))

    def show_text(self, text: str) -> None:
        if text != self.label.text():
            self.label.setText(text)
        self.setVisible(bool(text))


class _Examples(QWidget):
    """What else a line can say, while there is nothing yet."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("graphClear")
        layout = QGridLayout(self)
        layout.setContentsMargins(16, 12, 8, 0)
        layout.setHorizontalSpacing(16)
        layout.setVerticalSpacing(9)
        title = QLabel("You can also type")
        title.setObjectName("graphExamplesTitle")
        layout.addWidget(title, 0, 0, 1, 2)
        self.pairs: list[tuple[QLabel, QLabel]] = []
        for row in range(1, max(len(EXAMPLES), len(PLANE_EXAMPLES)) + 1):
            name, code = QLabel(), QLabel()
            self.pairs.append((name, code))
            font = code.font()
            font.setFamilies(code_families())
            code.setFont(font)
            code.setObjectName("graphExample")
            layout.addWidget(name, row, 0)
            layout.addWidget(code, row, 1)
        layout.setColumnStretch(1, 1)
        for label in self.findChildren(QLabel):
            if not label.objectName():
                label.setProperty("role", "muted")
        self.show_plane(False)

    def show_plane(self, on: bool) -> None:
        """What to type in the complex plane, or in x and y."""
        examples = PLANE_EXAMPLES if on else EXAMPLES
        for at, pair in enumerate(self.pairs):
            for label, text in zip(
                pair, examples[at] if at < len(examples) else ("", ""), strict=True
            ):
                label.setText(text)
                label.setHidden(not text)

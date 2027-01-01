"""What the selected thing of a diagram can have (task 9.25), or what the next shape of a tool
will look like: a row for each, under the list. ``changed(name, value, typed)`` fires at once.

The rows stay while the same thing is selected, so a field that is typed in keeps the focus and
its cursor. A number that cannot be used is said under the rows, and nothing changes until it
is right.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping
from types import SimpleNamespace
from typing import Any, Final

from PySide6.QtCore import QEvent, QObject, QSize, Qt, Signal, Slot
from PySide6.QtGui import QFocusEvent, QKeyEvent, QKeySequence
from PySide6.QtWidgets import (
    QAbstractButton,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core import geometry as geo
from notes_helper.core.geometry import Arrow, Diagram, Fill, Mark, Ref, Side8, Sign, Tool
from notes_helper.core.geometry_construct import Builder
from notes_helper.core.geometry_rules import Made, listing
from notes_helper.core.graph import LineStyle
from notes_helper.ui import motion
from notes_helper.ui.colour_menu import ColourDot
from notes_helper.ui.dropdown import Dropdown
from notes_helper.ui.graph.lines import is_redo
from notes_helper.ui.shortcuts import is_mac
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon, theme_signal

LABEL_WIDTH: Final = 66
WHERE: Final[dict[Side8, str]] = {s: s.value.capitalize() for s in Side8} | {
    Side8.AUTO: "Automatic",
    Side8.CENTRE: "On the point",
}
LINES: Final = (
    (LineStyle.SOLID, "Solid", "minus"),
    (LineStyle.DASHED, "Dashed", "line_dashed"),
    (LineStyle.DOTTED, "Dotted", "line_dotted"),
)
ARROWS: Final = (
    (Arrow.NONE, "No arrow", "arrow_none"),
    (Arrow.END, "At its end", "arrow_end"),
    (Arrow.START, "At its start", "arrow_start"),
    (Arrow.BOTH, "At both ends", "arrow_both"),
)
MARKS: Final = (
    (Mark.NONE, "None", ""),
    (Mark.ONE, "One stroke: equal lengths", "mark_one"),
    (Mark.TWO, "Two strokes: equal lengths", "mark_two"),
    (Mark.THREE, "Three strokes: equal lengths", "mark_three"),
    (Mark.PARALLEL, "Arrowhead: parallel", "mark_parallel"),
    (Mark.PARALLEL_TWO, "Two arrowheads: parallel", "mark_parallel_two"),
)
SIGNS: Final = (
    (Sign.ONE, "One arc", "arcs_one"),
    (Sign.TWO, "Two arcs", "arcs_two"),
    (Sign.THREE, "Three arcs", "arcs_three"),
    (Sign.RIGHT, "Right angle", "arcs_right"),
)
FILLS: Final = (
    (Fill.NONE, "None", ""),
    (Fill.SHADE, "See-through", ""),
    (Fill.ONLY, "No edge", ""),
)
UP_DOWN: Final = ("Above", "Below")
HINTS: Final = {
    Tool.POINT: "Click where the point goes. It takes the next free letter.",
    Tool.LINE: "Click where it starts. An empty place makes a new point, and a point that is"
    " there is joined.",
    Tool.POLYGON: "Click its corners, three or more. The first one again closes the shape.",
    Tool.CIRCLE: "Click its centre, then a place on its edge.",
    Tool.ARC: "Click its centre, then where it starts and where it ends.",
    Tool.ANGLE: "Click inside a corner, or its three points with the corner second.",
    Tool.TEXT: "Click where the words go, then type them.",
}
ONE_LINE: Final = "Click a line or a side, or two points."
MADE_HINTS: Final = {  # the name of it, what to click first, and what then
    Made.MIDPOINT: ("New midpoint", ONE_LINE, ""),
    Made.FOOT: (
        "New perpendicular",
        "Click the point it starts from, then the line.",
        "It starts {0}. Now click the line, or its two points.",
    ),
    Made.PARALLEL: (
        "New parallel",
        "Click the point it goes through, then the line.",
        "It goes through {1}. Now click the line, or its two points.",
    ),
    Made.BISECTOR: ("New perpendicular bisector", ONE_LINE, ""),
    Made.ANGLE: (
        "New angle bisector",
        "Click inside a corner, or its three points with the corner second.",
        "",
    ),
    Made.TANGENT: (
        "New tangents",
        "Click the point they start from, then the circle.",
        "They start {0}. Now click the circle.",
    ),
    Made.MEET: (
        "New meeting point",
        "Click one line, then the other. Two points do for a line.",
        "Now the other line, or its two points.",
    ),
}
WITH_LINE: Final = frozenset(Made) - {Made.MIDPOINT, Made.MEET}
MAKE_FREE: Final = "Make free"
FOLLOWS: Final = "{0}. It follows {1}."
COMES_BACK: Final = "{0}. It comes back when that changes."
OWN_LABEL: Final = "Type a label to use your own instead."
CLEAR_FIRST: Final = "Clear the label to measure it."
SELECT_HINT: Final = (
    "Draw a box around what you want. {0}+click adds one thing or takes it away, and {0}+A"
    " selects everything."
)
NONE_SHARED: Final = "Nothing here that all of them have."
NOTHING: Final = "Pick a tool to draw with, or click something to change it."
NUMBER: Final = "Type a number, such as 2.5"
DEGREES: Final = "Type an angle in degrees, such as 30"
RADIUS_ENDS: Final = f"From {geo.MIN_RADIUS} to {geo.MAX_PLACE:g} squares"

Item = tuple[Any, str, str]  # the value, its name, its icon ("": the name is shown)


def _check(group: QButtonGroup, buttons: Mapping[Any, QAbstractButton], value: object) -> None:
    """The one for ``value`` on, or none of them: several things may differ."""
    group.setExclusive(value in buttons)
    for one, button in buttons.items():
        button.setChecked(one == value)
    group.setExclusive(True)


class Choices(QFrame):
    """A few choices beside each other, one of them on."""

    picked = Signal(object)

    def __init__(self, name: str, items: tuple[Item, ...], wide: int = 0) -> None:
        super().__init__()
        self.setObjectName("diagramChoices")
        self.setAccessibleName(name)
        self.setFixedHeight(36)
        row = QHBoxLayout(self)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(0)
        self.buttons: dict[Any, QPushButton] = {}
        self._icons: dict[Any, str] = {}
        self._group = group = QButtonGroup(self)
        for value, said, sign in items:
            button = QPushButton("" if sign else said)
            button.setObjectName("graphModeButton")
            button.setCheckable(True)
            button.setAutoDefault(False)
            button.setFixedHeight(30)
            button.setIconSize(QSize(20, 20))
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setAccessibleName(f"{name}: {said}")
            if sign:
                button.setToolTip(said)
                button.setFixedWidth(wide or 40)
                self._icons[value] = sign
            else:
                button.ensurePolished()
                room = 14 if wide else 24  # beside pictures it is a narrow row
                button.setFixedWidth(button.fontMetrics().horizontalAdvance(said) + room)
            button.clicked.connect(lambda _=False, value=value: self.picked.emit(value))
            group.addButton(button)
            row.addWidget(button)
            self.buttons[value] = button
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._pill = motion.SlidingPill(self, list(self.buttons.values()), design_scale.pill(30))

    def set_names(self, names: dict[Any, str]) -> None:
        """Call the choices something else."""
        for value, said in names.items():
            button = self.buttons[value]
            button.setText(said)
            button.setAccessibleName(f"{self.accessibleName()}: {said}")

    def set_value(self, value: object) -> None:
        _check(self._group, self.buttons, value)
        self._pill.sync()
        for one, button in self.buttons.items():
            if one in self._icons:
                set_icon(button, self._icons[one], "accent" if one == value else "text")


class Colours(QWidget):
    picked = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("diagramClear")
        self.setAccessibleName("Colour")
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        self._group = group = QButtonGroup(self)
        self.dots: dict[str, ColourDot] = {}
        for name in geo.COLOURS:
            dot = ColourDot("#000000", name.capitalize())
            dot.clicked.connect(lambda _=False, name=name: self.picked.emit(name))
            group.addButton(dot)
            row.addWidget(dot)
            self.dots[name] = dot
        row.addStretch()
        theme_signal().changed.connect(self._show)
        self._show()

    @Slot()
    def _show(self) -> None:
        tokens = current_tokens()
        for name, dot in self.dots.items():
            dot.colour = str(getattr(tokens, f"note_{name}"))
            dot.update()

    def set_value(self, value: object) -> None:
        _check(self._group, self.dots, value)


class Field(QLineEdit):
    """Undo and redo are the pop-up's: a field would only know its own typing."""

    entered = Signal()
    left = Signal()

    def __init__(self, name: str) -> None:
        super().__init__()
        self.setObjectName("diagramField")
        self.setAccessibleName(name)
        self.setFixedHeight(36)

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
        if event.matches(QKeySequence.StandardKey.Undo) or is_redo(event):
            event.ignore()  # up to the pop-up
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.entered.emit()
        else:
            super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if event.reason() is not Qt.FocusReason.PopupFocusReason:
            self.left.emit()


def read_number(text: str) -> float | None:
    """What a student may type for a number: ``2.5``, ``2,5`` or ``30°``."""
    try:
        value = float(
            text.strip().rstrip("\u00b0").strip().replace(",", ".").replace("\u2212", "-")
        )
    except ValueError:
        return None
    return value if math.isfinite(value) else None


class _Scroll(QScrollArea):
    """As high as what is in it, and less in a small window."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("diagramSettings")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self.setMinimumHeight(110)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.LayoutRequest:  # what is in it became higher or lower
            self.updateGeometry()
        return super().eventFilter(watched, event)

    def sizeHint(self) -> QSize:
        inside = self.widget()
        if inside is None:
            return super().sizeHint()
        wide = self.viewport().width()
        layout = inside.layout()
        high = layout.heightForWidth(wide) if layout is not None else -1
        return QSize(320, high if high > 0 else inside.sizeHint().height())


class SettingsPanel(QWidget):
    changed = Signal(str, object, bool)  # the name, its value, and whether it is being typed
    delete_requested = Signal()
    finished = Signal()  # Enter in a field: back to the drawing

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("diagramClear")
        self.title = QLabel()
        self.title.setObjectName("diagramTitle")
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setMinimumWidth(1)
        self.delete_button = QToolButton()
        self.delete_button.setObjectName("diagramDelete")
        self.delete_button.setFixedSize(36, 36)
        self.delete_button.setIconSize(QSize(18, 18))
        self.delete_button.clicked.connect(self.delete_requested)
        set_icon(self.delete_button, "delete", "text")
        header = QHBoxLayout()
        header.addWidget(self.title, 1)
        header.addWidget(self.delete_button)
        self.scroller = _Scroll()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)
        layout.addLayout(header)
        layout.addWidget(self.scroller)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        self._built: tuple[object, ...] = ()
        self._fills: list[Callable[[Any], None]] = []
        self.fields: dict[str, Field] = {}
        self.choices: dict[str, Choices | Colours | Dropdown] = {}
        self._row_labels: dict[str, QLabel] = {}
        self._wrong_field = ""

    # What is shown

    def show_thing(self, diagram: Diagram, ref: Ref) -> None:
        found = geo.item(diagram, ref)
        name = geo.ref_name(diagram, ref)
        made = found.made if isinstance(found, geo.Point) else None
        self._start(("thing", ref, made is not None, type(found)), name)
        if isinstance(found, geo.Point) and made is not None:
            said = geo.made_words(diagram, made)
            of = listing([geo.called(diagram, n) for n in made.of], "and")
            self.about.setText(FOLLOWS.format(said[0].upper() + said[1:], of))
            reason = geo.reason(diagram, found.name)
            self.lost.setText(COMES_BACK.format(reason) if reason else "")
            self.lost.setVisible(bool(reason))
        if ref.side is not None:
            whole = geo.ref_name(diagram, Ref(ref.index))
            tip = f"Delete {whole[0].lower()}{whole[1:]}"
            kind = whole.split(" ")[0].lower()
            self.hint.setText(f"Colour, dashes and fill are the {kind}\u2019s.")
        else:
            self.hint.setText(self._usual_hint)
            tip = f"Delete {name[0].lower()}{name[1:]}"
        self.delete_button.setToolTip(f"{tip} (Delete)")
        self.delete_button.setAccessibleName(tip)
        self.delete_button.show()
        if isinstance(found, geo.Point):
            self._row_labels["label"].setText("Text" if found.is_text else "Name")
        holder = found.edge if isinstance(found, geo.Line) else found
        if isinstance(holder, geo.Edge | geo.Angle) and holder.label:
            self.hint.setText(OWN_LABEL if holder.measured else CLEAR_FIRST)
        place = self.choices.get("flip")
        if isinstance(found, geo.Line) and isinstance(place, Choices):
            sides = []
            for flip in (False, True):  # an upright line has no above
                start, end = diagram.at(found.a), diagram.at(found.b)
                x, y = geo.label_way(start, end, outside=None, flip=flip)
                steep = abs(y) < 0.1
                sides.append(("Right" if x > 0 else "Left") if steep else UP_DOWN[y < 0])
            place.set_names({False: sides[0], True: sides[1]})
        for fill in self._fills:
            fill(found)
        self._fit()

    def show_things(self, diagram: Diagram, refs: tuple[Ref, ...]) -> None:
        """Several things selected: only what all of them have."""
        shared = geo.shared(diagram, refs)
        self._start(("things", tuple(shared)), f"{len(refs)} selected")
        self.hint.setText("" if shared else NONE_SHARED)
        self.delete_button.setToolTip("Delete all of them (Delete)")
        self.delete_button.setAccessibleName("Delete all of them")
        self.delete_button.show()
        for fill in self._fills:
            fill(SimpleNamespace(**shared))
        self._fit()

    def show_tool(self, pen: Builder) -> None:
        """No thing selected: what the tool does next, and how its shape will look."""
        tool = pen.tool
        if not tool.draws:
            self._start(("none",), "Nothing selected")
            ctrl = "\u2318" if is_mac() else "Ctrl"
            self.hint.setText(SELECT_HINT.format(ctrl) if tool is Tool.SELECT else NOTHING)
        else:
            look = {
                Tool.LINE: pen.looks.line,
                Tool.POLYGON: pen.looks.polygon,
                Tool.CIRCLE: pen.looks.circle,
                Tool.ARC: pen.looks.arc,
                Tool.ANGLE: pen.looks.angle,
                Tool.CONSTRUCT: pen.looks.line,
            }.get(tool)
            if tool is Tool.CONSTRUCT:
                kind = "with line" if pen.kind in WITH_LINE else "point"
                self._start(("tool", kind), MADE_HINTS[pen.kind][0])
            else:
                self._start(("tool", tool), f"New {tool.value}")
            self.hint.setText(self._next_step(pen))
            for fill in self._fills:
                fill(look)
        self.delete_button.hide()
        self._fit()

    @staticmethod
    def _next_step(pen: Builder) -> str:
        count = len(pen.spots)
        if pen.tool is Tool.CONSTRUCT:
            _, first, then = MADE_HINTS[pen.kind]
            if not count:
                return first
            start = pen.spots[0].name
            if pen.kind is Made.ANGLE:
                return "Now the corner." if count == 1 else "Now its other side."
            if pen.kind in (Made.MIDPOINT, Made.BISECTOR) or (
                pen.kind is Made.MEET and count == 1 and start
            ):
                return f"It starts at {start}. Now the other point of that line."
            return then.format(f"at {start}" if start else "there", start or "that place")
        if not count:
            return HINTS[pen.tool]
        if pen.tool is Tool.LINE:
            start = pen.spots[0].name
            return f"It starts {f'at {start}' if start else 'there'}. Now choose where it ends."
        if pen.tool is Tool.POLYGON:
            if count < 3:
                return "Now its next corner."
            return "The next corner, or the first one again to close the shape."
        if pen.tool is Tool.CIRCLE:
            return "Now a place on its edge."
        if pen.tool is Tool.ARC:
            return "Now where it starts." if count == 1 else "Now where it ends."
        return "Now the corner." if count == 1 else "Now its other side."

    # Building the rows

    def _start(self, key: tuple[object, ...], title: str) -> None:
        self.title.setText(title)
        self.title.setToolTip(title if len(title) > 26 else "")
        if key == self._built:
            return
        self._built = key
        self._fills, self.fields, self.choices, self._row_labels = [], {}, {}, {}
        self._wrong_field = ""
        inside = QWidget()
        inside.setObjectName("diagramClear")
        self._rows = QVBoxLayout(inside)
        self._rows.setContentsMargins(0, 0, 0, 0)
        self._rows.setSpacing(8)
        self.wrong = QLabel()
        self.wrong.setObjectName("diagramWrong")
        self.wrong.setWordWrap(True)
        self.wrong.hide()
        self.hint = self._words("chartHint")
        self._usual_hint = ""
        kind = key[-1]
        new = key[0] == "tool"
        if new:
            self._rows.addWidget(self.hint)
        if key[0] == "things" and isinstance(kind, tuple):
            if "colour" in kind:
                self._colour()
            if "fill" in kind:
                self._pick("fill", "Fill", FILLS)
            if "style" in kind:
                self._pick("style", "Line", LINES, 52)
            if "mark" in kind:
                self._marks()
        elif kind is geo.Point:
            if key[2]:
                self.about, self.lost = self._words("chartHint"), self._words("diagramLost")
                self._rows.addWidget(self.about)
                self._rows.addWidget(self.lost)
            self._text("Name")
            self._where()
            self._pick(
                "dot", "Dot", ((True, "Shown", ""), (False, "Hidden", "")), free=bool(key[2])
            )
            self._colour()
        elif kind is geo.Edge:
            self._text("Label")
            self._measure()
            self._pick("flip", "Place", ((False, "Outside", ""), (True, "Inside", "")))
            self._marks()
        elif kind in (geo.Line, Tool.LINE, "with line"):
            if not new:
                self._text("Label")
                self._measure()
                self._pick("flip", "Place", ((False, UP_DOWN[0], ""), (True, UP_DOWN[1], "")))
            self._colour()
            self._pick("style", "Line", LINES, 52)
            if kind != "with line":
                self._pick("arrow", "Arrow", ARROWS, 48)
            if not new:
                self._marks()
        elif kind in (geo.Polygon, Tool.POLYGON):
            self._colour()
            self._pick("fill", "Fill", FILLS)
            self._pick("style", "Line", LINES, 52)
            if not new:
                self._usual_hint = "Click a side for its own label and mark."
        elif kind in (geo.Circle, Tool.CIRCLE):
            if not new:
                self._numbers("Radius", ("radius",))
                self._usual_hint = "In squares of the grid. Or drag its edge."
            self._colour()
            self._pick("fill", "Fill", FILLS)
            self._pick("style", "Line", LINES, 52)
        elif kind in (geo.Arc, Tool.ARC):
            if not new:
                self._numbers("Radius", ("radius",))
                self._numbers("From", ("start", "end"))
            self._colour()
            self._pick("style", "Line", LINES, 52)
        elif kind in (geo.Angle, Tool.ANGLE):
            if not new:
                self._text("Label")
                self._measure()
            self._pick("sign", "Sign", SIGNS, 50)
            self._colour()
            if not new:
                self._pick("large", "Side", ((False, "Smaller", ""), (True, "Larger", "")))
        self._rows.addWidget(self.wrong)
        if not new:
            self._rows.addWidget(self.hint)
        self._rows.addStretch()
        self.scroller.setWidget(inside)
        inside.show()

    @staticmethod
    def _words(name: str) -> QLabel:
        label = QLabel()
        label.setObjectName(name)
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.PlainText)
        return label

    def _measure(self) -> None:
        """Off until it is turned on, and not for a label that the student typed."""
        self._pick("measured", "Measure", ((False, "Off", ""), (True, "On", "")))
        choices = self.choices["measured"]

        def fill(found: Any) -> None:
            holder = found.edge if isinstance(found, geo.Line) else found
            choices.setEnabled(holder.measured or not holder.label)

        self._fills.append(fill)

    def _row(self, name: str, said: str, *widgets: QWidget, stretch: bool = False) -> None:
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel(said)
        label.setObjectName("diagramRow")
        label.setFixedWidth(LABEL_WIDTH)
        row.addWidget(label)
        for widget in widgets:
            row.addWidget(widget, 1 if stretch and isinstance(widget, QLineEdit) else 0)
        if not stretch:
            row.addStretch()
        self._row_labels[name] = label
        self._rows.addLayout(row)

    def _text(self, said: str) -> None:
        field = Field(said)
        field.setMaxLength(geo.MAX_TEXT)
        field.textEdited.connect(lambda text: self.changed.emit("label", text, True))
        field.entered.connect(self.finished)
        self.fields["label"] = field
        self._row("label", said, field, stretch=True)

        def fill(found: Any) -> None:
            holder = found.edge if isinstance(found, geo.Line) else found
            label = holder.label
            if getattr(holder, "measured", False):  # typing starts a label of its own
                field.setPlaceholderText(label)
                label = ""
            else:
                field.setPlaceholderText("")
            if geo.clean(field.text()) != label:
                field.setText(label)

        self._fills.append(fill)

    def _numbers(self, said: str, names: tuple[str, ...]) -> None:
        widgets: list[QWidget] = []
        for i, name in enumerate(names):
            degrees = name != "radius"
            field = Field({"radius": "Radius", "start": "From", "end": "To"}[name])
            field.setMaxLength(12)
            field.textEdited.connect(lambda text, name=name: self._typed_number(name, text))
            field.entered.connect(self.finished)
            field.left.connect(lambda name=name: self._put_back(name))
            self.fields[name] = field
            if i:
                to = QLabel("to")
                to.setObjectName("diagramRow")
                widgets.append(to)
            widgets.append(field)

            def fill(
                found: Any, field: Field = field, name: str = name, degrees: bool = degrees
            ) -> None:
                value = getattr(found, name)
                field.setProperty("shown", _shown(value, degrees))
                if read_number(field.text()) != value:
                    field.setText(_shown(value, degrees))
                self._say_wrong(name, "")

            self._fills.append(fill)
        self._row(names[0], said, *widgets, stretch=True)

    def _typed_number(self, name: str, text: str) -> None:
        value = read_number(text)
        if value is None:
            self._say_wrong(name, NUMBER if name == "radius" else DEGREES)
            return
        if name == "radius" and not geo.MIN_RADIUS <= value <= geo.MAX_PLACE:
            self._say_wrong(name, RADIUS_ENDS)
            return
        if name != "radius" and abs(value) > 360:
            self._say_wrong(name, "From \u2212360 to 360 degrees")
            return
        self._say_wrong(name, "")
        self.changed.emit(name, geo.tidy(value), True)

    def _put_back(self, name: str) -> None:
        """A field left with something wrong in it shows the value there is."""
        field = self.fields.get(name)
        if field is not None:
            field.setText(str(field.property("shown") or ""))
            self._say_wrong(name, "")

    def _say_wrong(self, name: str, text: str) -> None:
        if not text and self._wrong_field not in ("", name):
            return
        self._wrong_field = name if text else ""
        self.wrong.setText(text)
        self.wrong.setVisible(bool(text))
        field = self.fields[name]
        if bool(field.property("wrong")) != bool(text):
            field.setProperty("wrong", bool(text))
            field.style().unpolish(field)
            field.style().polish(field)
        field.setAccessibleDescription(text)
        self._fit()

    def _where(self) -> None:
        box = Dropdown()
        box.setObjectName("boxFilter")
        box.setAccessibleName("Place")
        for side, said in WHERE.items():
            box.addItem(said, side.value)
        box.activated.connect(
            lambda _=0: self.changed.emit("side", Side8(box.currentData()), False)
        )
        self.choices["side"] = box
        self._row("side", "Place", box)
        self._fills.append(lambda p: box.setCurrentIndex(box.findData(p.side.value)))

    def _pick(
        self, name: str, said: str, items: tuple[Item, ...], wide: int = 0, *, free: bool = False
    ) -> None:
        """``free``: with the button that makes a point free at the end of the row."""
        choices = Choices(said, items, wide)
        choices.picked.connect(lambda value: self.changed.emit(name, value, False))
        self.choices[name] = choices
        widgets: list[QWidget] = [choices]
        if free:
            self.free_button = QPushButton(MAKE_FREE)
            self.free_button.setObjectName("diagramFree")
            self.free_button.setAutoDefault(False)
            self.free_button.setFixedHeight(36)
            self.free_button.setToolTip("It stays here, and follows nothing")
            self.free_button.clicked.connect(lambda: self.changed.emit("made", None, False))
            widgets.append(self.free_button)
        self._row(name, said, *widgets)

        def fill(found: Any) -> None:
            on_edge = name in ("mark", "flip", "measured") and isinstance(found, geo.Line)
            holder = found.edge if on_edge else found
            choices.set_value(getattr(holder, name))

        self._fills.append(fill)

    def _marks(self) -> None:
        self._pick("mark", "Mark", MARKS, 35)

    def _colour(self) -> None:
        colours = Colours()
        colours.picked.connect(lambda value: self.changed.emit("colour", value, False))
        self.choices["colour"] = colours
        self._row("colour", "Colour", colours)

        def fill(found: Any) -> None:
            colours.set_value(found.colour)

        self._fills.append(fill)

    def _fit(self) -> None:
        self.hint.setVisible(bool(self.hint.text()))
        inside = self.scroller.widget()
        layout = inside.layout() if inside is not None else None
        if layout is not None:
            layout.activate()
        self.scroller.updateGeometry()

    def focus_first(self, *, select: bool = False) -> bool:
        """The cursor in the first field, else the first choice. False with none."""
        if self.fields:
            field = next(iter(self.fields.values()))
            field.setFocus(Qt.FocusReason.OtherFocusReason)
            if select:
                field.selectAll()
            return True
        for choice in self.choices.values():
            buttons = (
                choice.dots.values()
                if isinstance(choice, Colours)
                else choice.buttons.values()
                if isinstance(choice, Choices)
                else ()
            )
            for button in buttons:
                if button.isChecked():
                    button.setFocus(Qt.FocusReason.OtherFocusReason)
                    return True
        return False


def _shown(value: float, degrees: bool) -> str:
    text = f"{value:.3f}".rstrip("0").rstrip(".")
    return f"{text}\u00b0" if degrees else text

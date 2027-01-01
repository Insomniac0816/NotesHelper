"""Where a geometry diagram is drawn (task 9.25): the grid, the diagram on it, the tools over it.

With the mouse: a tool places points with clicks, or by dragging from one to the next; Move
drags a point, a side, a shape or the edge of a circle, and the grid itself; Select draws a
box, and all that is wholly in it is selected. With either, Ctrl/Cmd+click adds one thing or
takes it away, and dragging one of several selected moves them all. With the keyboard: the
arrows move a cross, Enter is a click, and with Move it picks up what is under the cross, or
all that is selected, and puts it down again; with Select it starts and ends the box.
``geometry.Pen`` holds what is chosen half-way.

The diagram is not kept here: ``changed(diagram, key)`` hands over each new one, and the
sketcher gives it back with ``set_diagram``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from typing import Final

from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QFont,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QToolButton,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core import geometry as geo
from notes_helper.core.geometry import Diagram, Place, Ref, Spot, Tool
from notes_helper.core.geometry_construct import KEY_REACH, Builder
from notes_helper.core.geometry_rules import Made
from notes_helper.ui.diagram.painter import ARC, Scene, diamond
from notes_helper.ui.graph.painter import GraphLook
from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon, theme_signal

RADIUS: Final = float(design_scale.PANEL)
MARGIN: Final = 16
START_CELL: Final = 80.0  # px of a square in an empty diagram
CELLS: Final = (4.0, 400.0)
ZOOM: Final = 1.25
WHEEL_ZOOM: Final = 1.15
REACH: Final = 11.0  # px from the pointer to what it takes
DRAG: Final = 5.0  # px before a press is a drag
FINE: Final = 0.1  # a step with Shift, in squares
EDGE: Final = 30.0  # px the cross stays away from the sides
TOOLS_HEIGHT: Final = 46

TOOLS: Final = (
    (Tool.MOVE, "Move", "V", "pointer"),
    (Tool.SELECT, "Select", "S", "tool_select"),
    (Tool.POINT, "Point", "P", "tool_point"),
    (Tool.LINE, "Line", "L", "tool_line"),
    (Tool.POLYGON, "Polygon", "G", "tool_polygon"),
    (Tool.CIRCLE, "Circle", "C", "tool_circle"),
    (Tool.ARC, "Arc", "A", "tool_arc"),
    (Tool.ANGLE, "Angle", "N", "tool_angle"),
    (Tool.CONSTRUCT, "Construct", "K", "tool_construct"),
    (Tool.TEXT, "Text", "T", "tool_text"),
)
CONSTRUCTIONS: Final = (
    (Made.MIDPOINT, "Midpoint", "Click a line or a side"),
    (Made.FOOT, "Perpendicular from a point", "Click a point, then a line"),
    (Made.PARALLEL, "Parallel through a point", "Click a point, then a line"),
    (Made.BISECTOR, "Perpendicular bisector", "Click a line or a side"),
    (Made.ANGLE, "Angle bisector", "Click inside a corner"),
    (Made.TANGENT, "Tangents to a circle", "Click a point, then a circle"),
    (Made.MEET, "Where two lines meet", "Click one line, then the other"),
)
WORDS_AT: Final = 32  # px from the left of a row of the menu to its words
UNDER: Final = 96.0  # px kept free under the drawing: the hint, and the labels of its lowest side
MOVE_KEYS: Final = "Arrows move the cross  ·  Enter picks up  ·  Delete removes"
SELECT_KEYS: Final = "Arrows move the cross  ·  Enter starts a box  ·  Delete removes"
BOX_KEYS: Final = "Arrows size the box  ·  Enter selects what is in it  ·  Esc stops"
MANY_KEYS: Final = "{0} selected  ·  Enter picks them up  ·  Delete removes them  ·  Esc: none"
HELD_KEYS: Final = "Arrows move it  ·  Shift: small steps  ·  Enter drops  ·  Esc puts it back"
MADE_KEYS: Final = "{0}  ·  Enter picks  ·  Esc stops"
MADE_KEYS_BACK: Final = "{0}  ·  Enter picks  ·  Backspace goes back  ·  Esc stops"
MADE_BACK: Final = "{0}  ·  Right-click to go back"
DRAW_KEYS: Final = "Arrows move  ·  Shift: small steps  ·  Enter places  ·  Esc stops"
VIEW_KEYS: Final = "Arrows move the drawing  ·  + and \u2212 zoom  ·  0 shows all of it"
EMPTY: Final = "Click to place the first point"
NOTHING_THERE: Final = "There is nothing here to pick up"
NOTHING_INSIDE: Final = "Nothing is wholly in the box"
ON_CIRCLE: Final = "On the circle"


@dataclass
class _Held:
    """What is being moved, and the diagram as it was before."""

    before: Diagram
    names: tuple[str, ...]
    grab: Place  # where it was taken
    circle: int | None = None  # its edge: the radius changes
    keyboard: bool = False
    landing: Diagram | None = None  # by mouse: once let go, on the grid
    click: Ref | None = None  # one of several: it is selected alone if nothing moved

    @property
    def lead(self) -> Place:
        return self.before.at(self.names[0])


@dataclass
class _Box:
    """The box that Select draws."""

    start: Place
    end: Place
    before: tuple[Ref, ...]  # selected when it was started: put back with Escape
    adds: bool = False  # to those
    keyboard: bool = False
    click: Ref | None = None  # the shape it was started inside of: selected if nothing moved


class MenuTool(QToolButton):
    """A tool that opens a menu: a small arrow beside its icon says so."""

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        tokens = current_tokens()
        colour = tokens.accent if self.isChecked() else tokens.text
        painter = QPainter(self)
        icon("chevron_down", colour, 13).paint(painter, self.width() - 20, 14, 13, 13)
        painter.end()


class ConstructMenu(QMenu):
    """The constructions, each with what to click under its name."""

    def paintEvent(self, event: QPaintEvent) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        font = QFont(self.font())
        font.setPixelSize(design_scale.HINT)
        painter.setFont(font)
        painter.setPen(QColor(current_tokens().text_muted))
        for action in self.actions():
            row = self.actionGeometry(action).adjusted(WORDS_AT, 0, -8, -8)
            painter.drawText(
                row, Qt.AlignmentFlag.AlignBottom | Qt.AlignmentFlag.AlignLeft, action.statusTip()
            )
        painter.end()


class DiagramArea(QWidget):
    changed = Signal(object, str)  # the Diagram, and which change it goes on with ("" for none)
    step_ended = Signal()
    made = Signal(object)  # the Ref of a new thing
    picked = Signal(object)  # the Ref clicked, or None
    chosen = Signal(object)  # a tuple of Refs: all that is selected now
    delete_requested = Signal()
    tool_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("diagramArea")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)
        self.setMinimumSize(300, 200)
        self.pen = Builder()
        self.snap = True
        self._diagram = Diagram()
        self._refs: tuple[Ref, ...] = ()
        self._cell = START_CELL
        self._centre: Place = (0.0, 0.0)  # of the plane, in the middle of the area
        self._fitted = False
        self._keys = True  # used with the keyboard last
        self._raw: Place = (0.0, 0.0)  # the cross, before it snaps
        self._spot: Spot | None = Spot(0.0, 0.0)
        self._pointer: Place = (0.0, 0.0)
        self._loose = False  # what is drawn follows the pointer, and only lands on the grid
        self._held: _Held | None = None
        self._box: _Box | None = None
        self._pan: tuple[QPointF, Place] | None = None
        self._press: QPointF | None = None
        self._message = ""
        self._editable = True
        self._stuck: Ref | None = None  # pressed, but it follows other points
        self._build_tools()
        self.zoom_in_button = self._round("plus", "Zoom in (+)")
        self.zoom_out_button = self._round("minus", "Zoom out (\u2212)")
        self.fit_button = self._round("reset", "Show all of it (0)")
        self.zoom_in_button.clicked.connect(lambda: self.zoom_by(ZOOM))
        self.zoom_out_button.clicked.connect(lambda: self.zoom_by(1 / ZOOM))
        self.fit_button.clicked.connect(self.show_all)
        self.hint = QLabel(self)
        self.hint.setObjectName("graphKeysHint")
        self.hint.setMinimumHeight(34)  # or its corners are square
        self.hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        theme_signal().changed.connect(self.update)
        self._describe()

    def _build_tools(self) -> None:
        self.tools = QFrame(self)
        self.tools.setObjectName("diagramTools")
        self.tools.setAccessibleName("Tools")
        row = QHBoxLayout(self.tools)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.tool_buttons: dict[Tool, QToolButton] = {}
        group = QButtonGroup(self)
        for tool, name, key, _ in TOOLS:
            kind = MenuTool if tool is Tool.CONSTRUCT else QToolButton
            button = self._tool_button(name, f"{name} ({key})", kind)
            if tool is Tool.CONSTRUCT:
                button.setProperty("menu", True)
                button.setFixedSize(52, 40)
                button.clicked.connect(self.open_constructions)
            else:
                button.clicked.connect(lambda _=False, tool=tool: self.pick_tool(tool))
            group.addButton(button)
            row.addWidget(button)
            self.tool_buttons[tool] = button
        rule = QFrame()
        rule.setObjectName("diagramRule")
        rule.setFixedSize(1, 22)
        row.addSpacing(4)
        row.addWidget(rule)
        row.addSpacing(4)
        self.snap_button = self._tool_button("Snap to the grid", "Snap to the grid (hold Alt: off)")
        self.snap_button.setChecked(True)
        self.snap_button.clicked.connect(self._set_snap)
        row.addWidget(self.snap_button)
        self.constructions = ConstructMenu(self)
        self.constructions.setObjectName("diagramMenu")
        for made, name, what in CONSTRUCTIONS:
            action = self.constructions.addAction(name)
            action.setStatusTip(what)
            action.setObjectName(made.value)
            set_icon(action, f"made_{made.value}", "text")
            action.triggered.connect(lambda _=False, made=made: self.construct(made))
        self.constructions.aboutToHide.connect(self._show_tool)  # closed, and nothing picked
        self.tools.adjustSize()
        self._show_tool()

    @Slot()
    def open_constructions(self) -> None:
        """The menu under its button, on the construction used last."""
        button = self.tool_buttons[Tool.CONSTRUCT]
        button.setChecked(True)
        actions = {a.objectName(): a for a in self.constructions.actions()}
        self.constructions.setActiveAction(actions[self.pen.kind.value])
        self.constructions.popup(button.mapToGlobal(QPoint(0, button.height() + 8)))

    def construct(self, kind: Made) -> None:
        """Draw with one of the constructions."""
        self.pen.kind = kind
        self.pick_tool(Tool.CONSTRUCT)

    def _tool_button(
        self, name: str, tip: str, kind: type[QToolButton] = QToolButton
    ) -> QToolButton:
        button = kind()
        button.setObjectName("diagramTool")
        button.setCheckable(True)
        button.setFixedSize(40, 40)
        button.setIconSize(QSize(20, 20))
        button.setToolTip(tip)
        button.setAccessibleName(name)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        return button

    def _round(self, name: str, tip: str) -> QToolButton:
        button = QToolButton(self)
        button.setObjectName("graphRound")
        button.setProperty("role", "iconRound")
        button.setProperty("floating", True)  # over the drawing: it keeps its fill
        button.setFixedSize(40, 40)
        button.setIconSize(QSize(20, 20))
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        set_icon(button, name, "text")
        return button

    # What is shown

    @property
    def diagram(self) -> Diagram:
        return self._diagram

    @property
    def tool(self) -> Tool:
        return self.pen.tool

    @property
    def busy(self) -> bool:
        """Half-way: a shape or a box is being drawn, or something is held."""
        return bool(self.pen.spots) or self._held is not None or self._box is not None

    @property
    def spot(self) -> Spot | None:
        """Where the next point goes."""
        return self._spot

    @property
    def message(self) -> str:
        return self._message

    def say(self, message: str) -> None:
        """Say something where the keys are explained, until the next key or click."""
        self._message = message
        self._describe()
        self._show_hint()

    def set_diagram(self, diagram: Diagram, refs: tuple[Ref, ...] = ()) -> None:
        """Show ``diagram`` with ``refs`` selected."""
        self._diagram, self._refs = diagram, refs
        self._describe()
        if self.tool is Tool.CONSTRUCT:  # what there is to build on may have changed
            self._show_hint()
        self.update()

    def set_editable(self, on: bool) -> None:
        """Off beside the LaTeX: the drawing can only be moved about and zoomed."""
        if on != self._editable:
            self.stop()
            self._editable = on
            self._message = ""
            self.tools.setVisible(on)
            self._place_buttons()
            self._show_hint()
            self.update()

    def go_to(self, ref: Ref) -> None:
        """Put the cross on ``ref``: in the middle of a side, on the centre of a circle. It stays
        where it is when the student draws, so that the next line can start there."""
        diagram = self._diagram
        places = [diagram.at(n) for n in geo.points_of(diagram, ref)]
        at = places[0]
        if ref.side is not None or (not ref.point and len(places) == 2):
            at = ((at[0] + places[1][0]) / 2, (at[1] + places[1][1]) / 2)
        name = geo.near_point(diagram, at, 1e-6)
        self._raw = at
        self._spot = Spot(geo.tidy(at[0]), geo.tidy(at[1]), name)

    def _describe(self) -> None:
        self.setAccessibleName("Drawing")
        self.setAccessibleDescription(f"{geo.description(self._diagram)}. {self._hint_text()}")

    # The plane and the widget

    def _origin(self) -> QPointF:
        middle = QRectF(self.rect()).center()
        return QPointF(
            middle.x() - self._centre[0] * self._cell, middle.y() + self._centre[1] * self._cell
        )

    def to_px(self, at: Place) -> QPointF:
        origin = self._origin()
        return QPointF(origin.x() + at[0] * self._cell, origin.y() - at[1] * self._cell)

    def to_place(self, point: QPointF) -> Place:
        origin = self._origin()
        return (point.x() - origin.x()) / self._cell, (origin.y() - point.y()) / self._cell

    @Slot()
    def show_all(self) -> None:
        """All of the drawing in the middle, under the tools."""
        bounds = geo.bounds(self._diagram)
        cell = START_CELL
        top = TOOLS_HEIGHT + MARGIN + 34.0
        wide, high = self.width() - 150.0, self.height() - top - UNDER
        if bounds.width > 0:
            cell = min(cell, wide / bounds.width)
        if bounds.height > 0:
            cell = min(cell, high / bounds.height)
        self._cell = min(max(cell, CELLS[0]), CELLS[1])
        lower = (top - UNDER) / 2 / self._cell
        self._centre = (
            (bounds.left + bounds.right) / 2,
            (bounds.bottom + bounds.top) / 2 + lower,
        )
        self.update()

    def show_if_away(self) -> None:
        """After the LaTeX changed: all of it, if some is out of sight."""
        bounds = geo.bounds(self._diagram)
        corners = (self.to_px((bounds.left, bounds.top)), self.to_px((bounds.right, bounds.bottom)))
        if not all(self.rect().contains(c.toPoint()) for c in corners):
            self.show_all()

    def zoom_by(self, factor: float, at: QPointF | None = None) -> None:
        at = at or QRectF(self.rect()).center()
        before = self.to_place(at)
        self._cell = min(max(self._cell * factor, CELLS[0]), CELLS[1])
        after = self.to_place(at)
        self._centre = (
            self._centre[0] + before[0] - after[0],
            self._centre[1] + before[1] - after[1],
        )
        self.update()

    def _keep_in_view(self, at: Place) -> None:
        point = self.to_px(at)
        inside = QRectF(self.rect()).adjusted(EDGE, EDGE + TOOLS_HEIGHT + MARGIN, -EDGE, -EDGE)
        across = min(point.x() - inside.left(), 0) + max(point.x() - inside.right(), 0)
        down = min(point.y() - inside.top(), 0) + max(point.y() - inside.bottom(), 0)
        if across or down:
            x, y = self._centre
            self._centre = (x + across / self._cell, y - down / self._cell)

    # Tools

    def pick_tool(self, tool: Tool, *, focus: bool = True) -> None:
        self._drop()
        self._end_box()
        self.pen.pick(tool)
        if tool is Tool.CONSTRUCT and self._spot is not None:
            self._spot = self._taken(self._spot)
        self._message = ""
        self._show_tool()
        self._describe()
        self._show_hint()
        self.tool_changed.emit()
        if focus:
            self.setFocus(Qt.FocusReason.OtherFocusReason)
        self.update()

    @Slot()
    def _show_tool(self) -> None:
        for tool, _, _, name in TOOLS:
            button = self.tool_buttons[tool]
            button.setChecked(tool is self.pen.tool)
            if tool is Tool.CONSTRUCT and tool is self.pen.tool:
                name = f"made_{self.pen.kind.value}"
            set_icon(button, name, "accent" if tool is self.pen.tool else "text")
        self.snap_button.setChecked(self.snap)
        set_icon(self.snap_button, "snap", "accent" if self.snap else "text")
        self.setCursor(
            Qt.CursorShape.CrossCursor if self.pen.tool.draws else Qt.CursorShape.ArrowCursor
        )

    @Slot(bool)
    def _set_snap(self, on: bool) -> None:
        self.snap = on
        self._show_tool()
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def stop(self) -> bool:
        """Leave what is half-way: the shape being drawn, or what is held goes back. False if
        there was nothing."""
        box, self._box = self._box, None
        if box is not None:
            self.chosen.emit(box.before)
            self._after_step()
            return True
        held = self._held
        if held is not None:
            self._held = None
            self._raw = held.grab
            self._spot = Spot(*held.grab, geo.near_point(held.before, held.grab, 1e-6))
            self.changed.emit(held.before, "drag")
            self.step_ended.emit()
            self._after_step()
            return True
        if self.pen.stop():
            self._after_step()
            self.tool_changed.emit()
            return True
        return False

    def step_back(self) -> bool:
        """Take back the last place chosen for what is being drawn. False if there is none."""
        if not self.pen.step_back():
            return False
        self._message = ""
        if self.tool is Tool.CONSTRUCT and self._spot is not None and self._keys:
            self._spot = self._taken(self._spot)
        self._after_step()
        self.tool_changed.emit()
        return True

    def _after_step(self) -> None:
        self._describe()
        self._show_hint()
        self.update()

    def _place(self, spot: Spot, pointer: Place) -> None:
        """A click, or Enter, with a tool."""
        placed = self.pen.place(self._diagram, spot, pointer)
        self._message = placed.message
        if placed.diagram != self._diagram:
            self.changed.emit(placed.diagram, "")
            self.step_ended.emit()
            name = geo.near_point(self._diagram, spot.at, 1e-6)
            self._spot = replace(spot, name=name, on=None)
        if placed.ref is not None:
            self.made.emit(placed.ref)
        else:
            self.tool_changed.emit()  # what is half-way is not the thing selected before
        self._after_step()

    # Moving things

    def _take(self, ref: Ref, at: Place, *, edge: bool = False, keyboard: bool = False) -> None:
        shape = None if ref.point else self._diagram.shapes[ref.index]
        ring = edge and isinstance(shape, geo.Circle | geo.Arc)
        names = geo.points_of(self._diagram, ref)
        if not ring:
            names = geo.free(self._diagram, names)
        if not names:
            self._stuck = ref
            return
        self._held = _Held(
            self._diagram,
            names,
            at,
            ref.index if ring else None,
            keyboard,
        )

    def _take_all(self, at: Place, ref: Ref | None = None, *, keyboard: bool = False) -> None:
        """All that is selected is held, by ``ref`` if it was taken there."""
        refs = self._refs if ref is None else (ref, *self._refs)
        found = (n for r in refs for n in geo.points_of(self._diagram, r))
        names = dict.fromkeys(geo.free(self._diagram, found))
        if not names:
            self._stuck = refs[0]
            return
        self._held = _Held(self._diagram, tuple(names), at, keyboard=keyboard, click=ref)

    def _is_chosen(self, ref: Ref) -> bool:
        """Whether ``ref`` is selected, a side also with its polygon."""
        return ref in self._refs or (ref.side is not None and Ref(ref.index) in self._refs)

    def _toggle(self, ref: Ref) -> None:
        """Ctrl/Cmd+click: one more selected, or one less."""
        if self._is_chosen(ref):
            gone = (ref, Ref(ref.index, ref.point))
            self.chosen.emit(tuple(r for r in self._refs if r not in gone))
        else:
            self.chosen.emit((*self._refs, ref))

    def _size_box(self, to: Place) -> None:
        box = self._box
        if box is None:
            return
        box.end = to
        found = geo.inside(self._diagram, box.start, to, ARC / self._cell)
        refs = tuple(dict.fromkeys((*box.before, *found))) if box.adds else found
        if refs != self._refs:
            self.chosen.emit(refs)
        self.update()

    def _end_box(self) -> None:
        """What is in the box stays selected."""
        box, self._box = self._box, None
        if box is not None:
            self._after_step()

    def _move_to(self, at: Place, snap: bool) -> None:
        """What is held, with the pointer at ``at``. It follows the pointer smoothly, and lands
        on the grid when it is let go."""
        held = self._held
        if held is None:
            return
        before = held.before
        shape = before.shapes[held.circle] if held.circle is not None else None
        if held.circle is not None and isinstance(shape, geo.Circle | geo.Arc):
            size = math.dist(before.at(shape.centre), at)
            even = round(size / FINE) * FINE if snap else size
            made, held.landing = (
                geo.with_value(before, Ref(held.circle), "radius", geo.tidy(radius))
                for radius in (max(size, geo.MIN_RADIUS), max(even, geo.MIN_RADIUS))
            )
            self.changed.emit(made, "drag")
            self._tell_lost(before)
            return
        lead = held.lead
        target = lead[0] + at[0] - held.grab[0], lead[1] + at[1] - held.grab[1]
        if len(held.names) == 1:
            skip = geo.followers(before, held.names) | set(held.names)
            spot = geo.snapped(before, target, REACH / self._cell, snap=snap, skip=skip)
            lands = spot.at
            if spot.name is not None:
                target = spot.at  # another point holds it: let go here, they join
            self._spot = Spot(*spot.at, on_circle=spot.on_circle)
        else:
            lands = (geo.to_grid(target[0]), geo.to_grid(target[1])) if snap else target
        held.landing = self._shifted(held, lands)
        self.changed.emit(self._shifted(held, target), "drag")
        self._tell_lost(before)

    def _tell_lost(self, before: Diagram) -> None:
        """Say why something that was drawn ``before`` this move has no place now."""
        had = {p.name for p in before.points if p.lost}
        gone = next((p.name for p in self._diagram.points if p.lost and p.name not in had), None)
        message = geo.reason(self._diagram, gone) if gone is not None else ""
        if message != self._message:
            self.say(message)

    def _say_stuck(self) -> bool:
        """Say why what was taken does not move. False if it does."""
        ref, self._stuck = self._stuck, None
        if ref is not None:
            self.say(geo.held_words(self._diagram, ref))
        return ref is not None

    def _shift(self, target: Place) -> None:
        """The first point held goes to ``target``, and the others with it."""
        if self._held is not None:
            self.changed.emit(self._shifted(self._held, target), "drag")
            self._tell_lost(self._held.before)

    @staticmethod
    def _shifted(held: _Held, target: Place) -> Diagram:
        by = target[0] - held.lead[0], target[1] - held.lead[1]
        return geo.move(held.before, held.names, by)

    def _drop(self) -> None:
        """Let go of what is held. A point put on another one joins it."""
        held, self._held = self._held, None
        if held is None:
            return
        if held.click is not None and held.landing is None:
            self.picked.emit(held.click)  # a click on one of several: only that one
            self._after_step()
            return
        if held.landing is not None and held.landing != self._diagram:
            self.changed.emit(held.landing, "drag")
            self._tell_lost(held.before)
        if held.circle is None and len(held.names) == 1:
            joined = geo.merged(self._diagram, held.names[0])
            if joined != self._diagram:
                at = self._diagram.at(held.names[0])
                self.changed.emit(joined, "drag")
                name = geo.near_point(joined, at, 1e-6)
                index = joined.index_of(name) if name is not None else None
                self.picked.emit(Ref(index, point=True) if index is not None else None)
        self.step_ended.emit()
        self._after_step()

    # Mouse

    def _snaps(self, event: QMouseEvent) -> bool:
        return self.snap and not event.modifiers() & Qt.KeyboardModifier.AltModifier

    def _follow(self, event: QMouseEvent) -> None:
        self._pointer = self.to_place(event.position())
        spot = geo.snapped(
            self._diagram, self._pointer, REACH / self._cell, snap=self._snaps(event)
        )
        if self.tool is Tool.POLYGON and self.pen.spots:
            first = self.pen.spots[0]
            if math.dist(first.at, self._pointer) <= REACH / self._cell:
                spot = first  # on the point that closes it, which is not in the diagram yet
        if self.tool is Tool.CONSTRUCT:
            spot = self.pen.aimed(self._diagram, spot, self._pointer, REACH / self._cell)
        held = spot.name is not None or spot.on_circle or spot in self.pen.spots
        held = held or spot.on is not None
        self._spot, self._raw, self._loose = spot, spot.at, not held

    def _by_mouse(self) -> None:
        if self._keys:
            self._keys = False
            self._show_hint()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._by_mouse()
        self._message = ""
        left = event.button() == Qt.MouseButton.LeftButton
        middle = event.button() == Qt.MouseButton.MiddleButton
        event.accept()
        if self._held is not None and self._held.keyboard:
            self._drop()
        self._end_box()
        if middle or (left and not self._editable):
            self._pan = event.position(), self._centre
            return
        if not left:
            if event.button() == Qt.MouseButton.RightButton and self.step_back():
                self._follow(event)
            self._show_hint()
            return
        self._press = event.position()
        self._stuck = None
        self._follow(event)
        if self.tool.draws and self._spot is not None:
            self._place(self._spot, self._pointer)
            return
        reach = REACH / self._cell
        ref = geo.hit(self._diagram, self._pointer, reach, ARC / self._cell)
        adds = bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier)
        around = None  # with Select, a drag inside a shape draws a box in it
        if self.tool is Tool.SELECT and ref is not None and not self._is_chosen(ref):
            hit = geo.hit(self._diagram, self._pointer, reach, ARC / self._cell, insides=False)
            around, ref = (ref, None) if hit is None else (None, ref)
        if ref is None:
            if not adds:
                self.picked.emit(None)
            if self.tool is Tool.SELECT:
                self._box = _Box(self._pointer, self._pointer, self._refs, adds, click=around)
            else:
                self._pan = event.position(), self._centre
        elif adds:
            self._toggle(ref)
        elif len(self._refs) > 1 and self._is_chosen(ref):
            self._take_all(self._pointer, ref)
        else:
            self.picked.emit(ref)
            shape = None if ref.point else self._diagram.shapes[ref.index]
            ring = isinstance(shape, geo.Circle | geo.Arc)
            centre = self._diagram.at(shape.joined[0]) if shape is not None and ring else (0, 0)
            radius = getattr(shape, "radius", 0.0)
            edge = ring and abs(math.dist(centre, self._pointer) - radius) <= reach
            self._take(ref, self._pointer, edge=edge)
        self._show_hint()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        event.accept()
        if self._pan is not None:
            start, centre = self._pan
            by = event.position() - start
            self._centre = (centre[0] - by.x() / self._cell, centre[1] + by.y() / self._cell)
            self.update()
            return
        if self._box is not None and not self._box.keyboard:
            if self._press is None or _far(event.position(), self._press) >= DRAG:
                self._press = None
                self._size_box(self.to_place(event.position()))
            return
        if self._stuck is not None and self._press is not None:
            if _far(event.position(), self._press) >= DRAG:
                self._say_stuck()
            return
        if self._held is not None and not self._held.keyboard:
            if self._press is not None and _far(event.position(), self._press) < DRAG:
                return
            self._press = None
            self._move_to(self.to_place(event.position()), self._snaps(event))
            return
        if self.tool.draws and self._editable:
            self._by_mouse()
            self._follow(event)
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()
        press, self._press = self._press, None
        if self._stuck is not None:
            self._stuck = None
            return
        if self._pan is not None:
            self._pan = None
            return
        if self._box is not None and not self._box.keyboard:
            click, adds = self._box.click, self._box.adds
            self._end_box()
            if press is not None and click is not None:  # it was not dragged
                if adds:
                    self._toggle(click)
                else:
                    self.picked.emit(click)
            return
        if self._held is not None and not self._held.keyboard:
            self._drop()
            return
        dragged = press is not None and _far(event.position(), press) > REACH
        if self.pen.spots and dragged and event.button() == Qt.MouseButton.LeftButton:
            self._follow(event)  # dragged from one point to the next
            if self._spot is not None:
                self._place(self._spot, self._pointer)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.mousePressEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        super().leaveEvent(event)
        self.update()

    def wheelEvent(self, event: QWheelEvent) -> None:
        turned = event.angleDelta().y()
        if turned:
            self.zoom_by(WHEEL_ZOOM ** (turned / 120), event.position())
        event.accept()

    # Keyboard

    def keyPressEvent(self, event: QKeyEvent) -> None:
        mods = event.modifiers() & ~(
            Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.KeypadModifier
        )
        if mods or not self._key(event):
            super().keyPressEvent(event)
            return
        event.accept()

    def _key(self, event: QKeyEvent) -> bool:
        """Whether the key ``event`` is one of the area's own, and done."""
        key = Qt.Key(event.key())
        ways = {
            Qt.Key.Key_Left: (-1, 0),
            Qt.Key.Key_Right: (1, 0),
            Qt.Key.Key_Up: (0, 1),
            Qt.Key.Key_Down: (0, -1),
        }
        if key in ways:
            fine = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self._step(*ways[key], fine)
        elif key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal):
            self.zoom_by(ZOOM)
        elif key in (Qt.Key.Key_Minus, Qt.Key.Key_Underscore):
            self.zoom_by(1 / ZOOM)
        elif key == Qt.Key.Key_0:
            self.show_all()
        elif not self._editable:
            return False
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self._enter()
        elif key == Qt.Key.Key_Escape:
            self._message = ""
            if self.stop():
                return True
            if self.tool is Tool.MOVE or len(self._refs) > 1:
                return False  # the pop-up's own
            self.pick_tool(Tool.MOVE)
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            if key == Qt.Key.Key_Backspace and self.step_back():
                self._by_keys()
            elif not self.busy:
                self.delete_requested.emit()
        else:
            tool = next((t for t, _, letter, _ in TOOLS if key == Qt.Key[f"Key_{letter}"]), None)
            if tool is None:
                return False
            if tool is Tool.CONSTRUCT:
                self._by_keys()
                self.open_constructions()
                return True
            self.pick_tool(tool)
        self._by_keys()
        return True

    def _taken(self, spot: Spot) -> Spot:
        """What the construction takes where the cross is: a point there before a line."""
        name = spot.name or geo.near_point(self._diagram, spot.at, 1e-6)
        plain = replace(spot, name=name, on=None)
        return self.pen.aimed(self._diagram, plain, spot.at, KEY_REACH)

    def _by_keys(self) -> None:
        self._keys = True
        self._show_hint()
        self.update()

    def _step(self, across: int, up: int, fine: bool) -> None:
        self._message = ""
        if not self._editable:
            x, y = self._centre
            self._centre = (x + across * 0.5, y + up * 0.5)
            return
        size = FINE if fine else geo.GRID
        x, y = self._raw
        self._raw = geo.stepped(x, across, size), geo.stepped(y, up, size)
        if self._box is not None:
            self._spot = Spot(*self._raw)
            self._size_box(self._raw)
            self._keep_in_view(self._raw)
            return
        held = self._held
        names = held.names if held is not None else ()
        skip = geo.followers(self._diagram, names) | set(names)
        spot = geo.key_spot(self._diagram, self._raw, across != 0, size, snap=self.snap, skip=skip)
        for chosen in self.pen.spots:  # those that are not in the diagram yet
            if math.dist(chosen.at, self._raw) <= size / 2 + 1e-6:
                spot = chosen
        if self.tool is Tool.CONSTRUCT:
            spot = self._taken(spot)
        self._spot = spot
        if held is not None and len(held.names) == 1:
            self._shift(spot.at)
        elif held is not None:
            by = self._raw[0] - held.grab[0], self._raw[1] - held.grab[1]
            self._shift((held.lead[0] + by[0], held.lead[1] + by[1]))
        self._keep_in_view(spot.at)

    def _enter(self) -> None:
        self._message = ""
        if self._held is not None:
            self._drop()
            return
        if self._box is not None:
            self._enter_box(self._box)
            return
        spot = self._spot or Spot(*self._raw)
        if self.tool is Tool.CONSTRUCT:  # what it takes here changed with the last one chosen
            spot = self._spot = self._taken(spot)
        if self.tool.draws:
            self._place(spot, spot.at)
            return
        if len(self._refs) > 1:  # wherever the cross is: it goes to the first of them
            self.go_to(self._refs[0])
            self._take_all(self._raw, keyboard=True)
            self._say_stuck()
            self._keep_in_view(self._raw)
            return
        ref = self._refs[0] if self._refs else None
        there = ref is not None and self._on(ref, spot.at)
        if self.tool is Tool.SELECT and not there:
            self._raw, self._spot = spot.at, Spot(*spot.at)
            self._box = _Box(spot.at, spot.at, self._refs, keyboard=True)
            self.picked.emit(None)
            return
        if not there:
            ref = geo.hit(self._diagram, spot.at, 0.12, ARC / self._cell)
        if ref is None:
            self._message = NOTHING_THERE
            self.picked.emit(None)
            return
        self.picked.emit(ref)
        self._take(ref, spot.at, keyboard=True)
        self._say_stuck()
        self._raw = spot.at

    def _enter_box(self, box: _Box) -> None:
        """Enter ends the box; with no size it is a click on what is under the cross."""
        self._box = None
        if box.start == box.end:
            self.picked.emit(geo.hit(self._diagram, box.end, 0.12, ARC / self._cell))
        if not self._refs:
            self._message = NOTHING_INSIDE
        elif len(self._refs) == 1:
            self.go_to(self._refs[0])  # so that Enter picks it up

    def _on(self, ref: Ref, at: Place) -> bool:
        """Whether the cross is still where ``go_to`` put it for ``ref``."""
        if not geo.has(self._diagram, ref):
            return False
        raw, spot = self._raw, self._spot
        self.go_to(ref)
        there, self._raw, self._spot = self._raw, raw, spot
        return math.dist(there, at) < 0.01

    # Hints

    def _hint_text(self) -> str:
        if self._message:
            return self._message
        if not self._editable:
            return VIEW_KEYS
        if self._held is not None:
            return HELD_KEYS
        if self._box is not None:
            return BOX_KEYS
        if len(self._refs) > 1:
            return MANY_KEYS.format(len(self._refs))
        if self.tool is Tool.SELECT:
            return SELECT_KEYS
        if self.tool is Tool.CONSTRUCT:
            step, started = self.pen.step(self._diagram), bool(self.pen.spots)
            if self._keys and not self.pen.missing(self._diagram):
                return (MADE_KEYS_BACK if started else MADE_KEYS).format(step)
            return MADE_BACK.format(step) if started else step
        return DRAW_KEYS if self.tool.draws else MOVE_KEYS

    def _show_hint(self) -> None:
        text = self._hint_text()
        self.hint.setText(text)
        always = self._editable and self.tool is Tool.CONSTRUCT  # it says what to click
        keys = self._keys and self.hasFocus()
        self.hint.setVisible(bool(self._message) or always or keys)
        self.hint.adjustSize()
        self.hint.move(MARGIN, self.height() - MARGIN - self.hint.height())

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        if event.reason() in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            self._keys = True
        self._show_hint()
        self.update()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if self._held is not None and self._held.keyboard:
            self._drop()
        if self._box is not None and self._box.keyboard:
            self._end_box()
        self._show_hint()
        self.update()

    # Drawing it

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if not self._fitted and self.width() > 300:
            self._fitted = True
            self.show_all()
        self.tools.move(MARGIN, 14)
        self._place_buttons()
        self._show_hint()

    def _place_buttons(self) -> None:
        """In the corner, or under the tools if there is no room beside them."""
        tools = self.tools.geometry()
        beside = tools.right() + 8 < self.width() - 14 - self.fit_button.width()
        top = 14 if beside or not self._editable else tools.bottom() + 8
        for i, button in enumerate((self.zoom_in_button, self.zoom_out_button, self.fit_button)):
            button.move(self.width() - 14 - button.width(), top + i * 46)

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        look = GraphLook.of(tokens)
        rect = QRectF(self.rect())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        shape = QPainterPath()
        shape.addRoundedRect(rect, RADIUS, RADIUS)
        painter.fillPath(shape, QColor(look.ground))
        painter.save()
        painter.setClipPath(shape)
        self._paint_grid(painter, look)
        drawing = self.tool.draws and self._editable
        aimed = drawing and (self.underMouse() or self._keys)
        end = Spot(*self._pointer) if self._loose and not self._keys else self._spot
        shown = self.pen.preview(self._diagram, end if aimed else None)
        scene = Scene(shown, self._cell, self._origin(), look.label)
        refs = () if self.pen.spots else self._refs
        if self.tool is Tool.CONSTRUCT:
            refs = (*refs, *self.pen.marked(self._spot if aimed else None))
        scene.paint(painter, look, refs, tokens.accent, sketch=True)
        if self._editable:
            self._paint_hidden(painter, shown, tokens.text_muted)
            keyboard = self._keys and self.hasFocus()
            if self._spot is not None and (keyboard or (drawing and self.underMouse())):
                self._paint_aim(painter, self._spot, tokens.accent, cross=keyboard)
            if self.tool is Tool.CONSTRUCT:
                painter.setPen(QPen(QColor(tokens.accent), 2))
                for chosen in self.pen.spots:
                    if chosen.on is None:
                        painter.drawEllipse(self.to_px(chosen.at), 10, 10)
            self._paint_landing(painter, tokens.accent)
            self._paint_box(painter, tokens.accent)
        if self._diagram.is_blank() and not self.busy and self._editable:
            painter.setPen(QColor(tokens.text_muted))
            font = QPainter.font(painter)
            font.setPixelSize(design_scale.BODY)
            painter.setFont(font)
            below = rect.adjusted(0, rect.height() * 0.62, 0, 0)
            making = self.tool is Tool.CONSTRUCT
            said = self.pen.missing(self._diagram) if making else EMPTY
            painter.drawText(below, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, said)
        painter.restore()
        painter.setBrush(Qt.BrushStyle.NoBrush)
        focus = self.hasFocus() and self._keys
        painter.setPen(QPen(QColor(tokens.accent if focus else tokens.border), 2 if focus else 1))
        inset = 1.0 if focus else 0.5
        painter.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset), RADIUS, RADIUS)
        painter.end()

    def _paint_grid(self, painter: QPainter, look: GraphLook) -> None:
        step = 1.0
        while step * self._cell < 24:  # far out: a line for every 5 or 10 squares
            step *= 5 if step in (1.0, 10.0, 100.0) else 2
        painter.setPen(QPen(QColor(look.grid), 1))
        left, top = self.to_place(QPointF(0, 0))
        right, bottom = self.to_place(QPointF(self.width(), self.height()))
        for i in range(math.ceil(left / step), math.floor(right / step) + 1):
            x = round(self.to_px((i * step, 0)).x()) + 0.5
            painter.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        for i in range(math.ceil(bottom / step), math.floor(top / step) + 1):
            y = round(self.to_px((0, i * step)).y()) + 0.5
            painter.drawLine(QPointF(0, y), QPointF(self.width(), y))

    def _paint_hidden(self, painter: QPainter, shown: Diagram, colour: str) -> None:
        """Points with no dot, so that they can be found: only here, never in the note."""
        painter.setPen(QPen(QColor(colour), 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for point in shown.points:
            if point.dot or point.is_text or point.lost:
                continue
            if point.made is not None:
                painter.drawPolygon(diamond(self.to_px(point.at), 5))
            else:
                painter.drawEllipse(self.to_px(point.at), 4, 4)

    def _paint_landing(self, painter: QPainter, colour: str) -> None:
        """A ring where each point that is dragged lands once it is let go."""
        held = self._held
        if held is None or held.landing is None or held.circle is not None:
            return
        painter.setPen(QPen(QColor(colour), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        for name in held.names:
            painter.drawEllipse(self.to_px(held.landing.at(name)), 10, 10)

    def _paint_box(self, painter: QPainter, colour: str) -> None:
        if self._box is None:
            return
        rect = QRectF(self.to_px(self._box.start), self.to_px(self._box.end)).normalized()
        ground = QColor(colour)
        ground.setAlphaF(0.12)
        painter.setPen(QPen(QColor(colour), 1.5))
        painter.setBrush(ground)
        painter.drawRect(rect)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    def _paint_aim(self, painter: QPainter, spot: Spot, colour: str, *, cross: bool) -> None:
        at = self.to_px(spot.at)
        painter.setPen(QPen(QColor(colour), 2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(at, 10, 10)
        if cross:
            for x, y in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                way = QPointF(x, y)
                painter.drawLine(at + way * 10, at + way * 24)
        if not spot.on_circle:
            return
        tokens = current_tokens()
        font = self.font()
        font.setPixelSize(design_scale.HINT)
        painter.setFont(font)
        wide = painter.fontMetrics().horizontalAdvance(ON_CIRCLE) + 24
        box = QRectF(at.x() + 24, at.y() + 12, wide, 30)
        if box.right() > self.width() - 8:
            box.moveRight(at.x() - 24)
        painter.setPen(QPen(QColor(tokens.border), 1))
        painter.setBrush(QColor(tokens.surface))
        painter.drawRoundedRect(box, design_scale.SMALL, design_scale.SMALL)
        painter.setPen(QColor(tokens.text))
        painter.drawText(box, Qt.AlignmentFlag.AlignCenter, ON_CIRCLE)


def _far(a: QPointF, b: QPointF) -> float:
    return math.hypot(a.x() - b.x(), a.y() - b.y())

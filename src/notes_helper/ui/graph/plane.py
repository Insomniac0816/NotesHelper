"""The plane of the graph sketcher (task 8.10): the graph drawn live, moved and zoomed.

By mouse: drag to move, wheel to zoom at the pointer. By keyboard: the arrows move, ``+``
and ``-`` zoom, ``0`` goes back to the start (Shift+arrow moves a little). By button: zoom
in, zoom out, back to the start, and the axes. ``moved(view)`` fires for each of them; the
sketcher keeps the view and hands the graph back with ``set_graph``.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QEvent, QPointF, QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
    QWheelEvent,
)
from PySide6.QtWidgets import QLabel, QToolButton, QWidget

from notes_helper.core import design_scale
from notes_helper.core.graph import Graph, GraphRead, View, read_graph
from notes_helper.core.graph_angles import usual_view
from notes_helper.core.graph_region import meeting
from notes_helper.core.graph_shade import description
from notes_helper.ui.graph.painter import PLANE_LINE, GraphLook, paint_graph
from notes_helper.ui.theme import ThemeTokens, current_tokens
from notes_helper.ui.themed import set_icon, theme_signal

RADIUS: Final = float(design_scale.PANEL)
MOVE: Final = 0.1  # an arrow moves by this share of the plane
FINE_MOVE: Final = 0.02  # with Shift
ZOOM: Final = 1.25  # a key or a button zooms by this
WHEEL_ZOOM: Final = 1.15  # a notch of the wheel
KEYS_HINT: Final = "Arrows move  ·  + and \u2212 zoom  ·  0 goes back to the start"
BUTTON: Final = 40
BUTTON_STEP: Final = 48
MARGIN: Final = 16
BUTTON_ROOM: Final = 72.0  # the x label stays clear of the buttons


class PlaneView(QWidget):
    moved = Signal(object)  # the View to show now
    axes_requested = Signal()
    clicked = Signal()  # a press on the plane itself
    resized = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("graphPlane")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        self.setMinimumSize(240, 200)
        self._graph = Graph()
        self._read = GraphRead()
        self._line: int | None = None
        self._start = View()
        self._drag: tuple[QPointF, View] | None = None
        self._picture: QPixmap | None = None
        self._picture_key: tuple[object, ...] = ()
        self.zoom_in_button = self._button("plus", "Zoom in (+)")
        self.zoom_out_button = self._button("minus", "Zoom out (\u2212)")
        self.start_button = self._button("locate", "Back to the start (0)")
        self.axes_button = self._button("settings", "Axes and grid")
        self.zoom_in_button.clicked.connect(self.zoom_in)
        self.zoom_out_button.clicked.connect(self.zoom_out)
        self.start_button.clicked.connect(self.go_to_start)
        self.axes_button.clicked.connect(self.axes_requested)
        self._added: list[QToolButton] = []  # under these (``add_button``)
        self._corner: QToolButton | None = None  # at the top left (``set_corner_button``)
        self.hint = QLabel(KEYS_HINT, self)
        self.hint.setObjectName("graphKeysHint")
        self.hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hint.hide()
        theme_signal().changed.connect(self._restyle)
        self._describe()

    def _button(self, name: str, tip: str) -> QToolButton:
        button = QToolButton(self)
        button.setObjectName("graphRound")
        button.setProperty("role", "iconRound")
        button.setProperty("floating", True)  # over the drawing: it keeps its fill
        button.setFixedSize(BUTTON, BUTTON)
        button.setIconSize(QSize(20, 20))
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        set_icon(button, name, "text")
        return button

    @property
    def buttons(self) -> tuple[QToolButton, ...]:
        """The ones down the right side."""
        own = (self.zoom_in_button, self.zoom_out_button, self.start_button, self.axes_button)
        return (*own, *self._added)

    def add_button(self, name: str, tip: str) -> QToolButton:
        """One more button, under the plane's own."""
        button = self._button(name, tip)
        self._added.append(button)
        self._place_buttons()
        return button

    def add_corner_button(self, name: str, tip: str) -> QToolButton:
        """A button at the top left, hidden until ``show_corner_button``."""
        button = self._corner = self._button(name, tip)
        button.move(MARGIN, MARGIN)
        button.hide()
        return button

    def show_corner_button(self, shown: bool) -> None:
        if self._corner is not None:
            self._corner.setVisible(shown)
            self.update()  # the y label keeps clear of it

    # What is shown

    @property
    def graph(self) -> Graph:
        return self._graph

    def set_graph(self, graph: Graph, read: GraphRead | None = None) -> None:
        self._graph = graph
        self._read = read or read_graph(graph)
        self._describe()
        self.update()

    def set_start(self, view: View) -> None:
        """The view "back to the start" goes to: the one the graph was opened with."""
        self._start = view

    def set_line(self, index: int | None) -> None:
        """The line being typed: drawn thicker."""
        if index != self._line:
            self._line = index
            self.update()

    def shown_view(self) -> View:
        """The part of the plane that shows, which is at least the graph's own view."""
        return self._graph.as_drawn().view.fitted(self.width(), self.height())

    def _describe(self) -> None:
        self.setAccessibleName("Graph plane")
        said = description(self._graph, self.shown_view(), (self.width(), self.height()))
        self.setAccessibleDescription(f"{said}. {KEYS_HINT}")

    def meeting(self) -> str:
        """What to say about the overlap of the regions in the part shown."""
        return meeting(self._graph, self._read, self.shown_view(), self.width(), self.height())

    @Slot()
    def _restyle(self) -> None:
        self._picture = None
        self.update()

    # Moving and zooming

    def _base(self) -> View:
        """The view a move starts from: what shows, so that is what a note gets. A view
        with its own scales (x from 0 to 100, y from 0 to 1) keeps its shape."""
        shown, view = self.shown_view(), self._graph.as_drawn().view
        return shown if view.equal and shown.equal else view

    def _go(self, view: View) -> None:
        view = view.tidy()
        if view != self._graph.view:
            self.moved.emit(view)

    def move_by(self, across: float, up: float) -> None:
        self._go(self._base().moved(across, up))

    def zoom_by(self, factor: float, at: QPointF | None = None) -> None:
        """Show ``factor`` times as much, the place ``at`` (px) staying where it is."""
        base = self._base()
        if at is None:
            self._go(base.zoomed(factor))
            return
        shown = self.shown_view()
        x = shown.x_min + at.x() / max(self.width(), 1) * shown.width
        y = shown.y_max - at.y() / max(self.height(), 1) * shown.height
        share = ((x - base.x_min) / base.width, (y - base.y_min) / base.height)
        self._go(base.zoomed(factor, share))

    @Slot()
    def zoom_in(self) -> None:
        self.zoom_by(1 / ZOOM)

    @Slot()
    def zoom_out(self) -> None:
        self.zoom_by(ZOOM)

    @Slot()
    def go_to_start(self) -> None:
        """The view the graph was opened with; from there, the usual one around 0."""
        at_start = self._graph.view == self._start.tidy()
        self._go(usual_view(self._graph) if at_start else self._start)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        held = event.modifiers() & ~(
            Qt.KeyboardModifier.ShiftModifier | Qt.KeyboardModifier.KeypadModifier
        )
        if held:
            super().keyPressEvent(event)
            return
        fine = event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        step = FINE_MOVE if fine else MOVE
        match event.key():
            case Qt.Key.Key_Left:
                self.move_by(-step, 0)
            case Qt.Key.Key_Right:
                self.move_by(step, 0)
            case Qt.Key.Key_Up:
                self.move_by(0, step)
            case Qt.Key.Key_Down:
                self.move_by(0, -step)
            case Qt.Key.Key_Plus | Qt.Key.Key_Equal:
                self.zoom_in()
            case Qt.Key.Key_Minus | Qt.Key.Key_Underscore:
                self.zoom_out()
            case Qt.Key.Key_0:
                self.go_to_start()
            case _:
                super().keyPressEvent(event)
                return
        event.accept()

    def wheelEvent(self, event: QWheelEvent) -> None:
        turned = event.angleDelta().y()
        if turned:
            self.zoom_by(WHEEL_ZOOM ** (-turned / 120), event.position())
        event.accept()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = (event.position(), self._base())
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.clicked.emit()
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._drag is None:
            return
        start, view = self._drag
        shown = view.fitted(self.width(), self.height())
        by = event.position() - start
        # The plane follows the pointer, so the view goes the other way.
        across = -by.x() / max(self.width(), 1) * shown.width / view.width
        up = by.y() / max(self.height(), 1) * shown.height / view.height
        self._go(view.moved(across, up))

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._drag = None
        self.setCursor(Qt.CursorShape.OpenHandCursor)
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        self.mousePressEvent(event)

    # Focus

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.hint.setVisible(event.reason() != Qt.FocusReason.MouseFocusReason)
        self.update()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.hint.hide()
        self.update()

    # Drawing

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place_buttons()
        self._place_hint()
        self._describe()
        self.resized.emit()

    def _place_buttons(self) -> None:
        for index, button in enumerate(self.buttons):
            button.move(self.width() - MARGIN - BUTTON, MARGIN + index * BUTTON_STEP)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._place_hint()

    def _place_hint(self) -> None:
        if not hasattr(self, "hint"):
            return
        self.hint.adjustSize()
        self.hint.move(MARGIN, self.height() - MARGIN - self.hint.height())

    def _corner_shown(self) -> bool:
        return self._corner is not None and not self._corner.isHidden()

    def _under_buttons(self) -> list[QRectF]:
        height = 2 * MARGIN + len(self.buttons) * BUTTON_STEP
        found = [QRectF(self.width() - BUTTON_ROOM, 0, BUTTON_ROOM, height)]
        if self._corner_shown():
            found.append(QRectF(0, 0, BUTTON_ROOM, BUTTON_ROOM))
        return found

    def _label_room(self) -> float:
        """How far the x label stays from the right side: clear of the buttons if its
        axis runs beside them."""
        view = self.shown_view()
        axis = view.y_max / view.height * self.height()
        beside = axis - 30 < MARGIN + len(self.buttons) * BUTTON_STEP
        return BUTTON_ROOM if beside else 18.0

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.drawPixmap(0, 0, self._drawn(tokens))
        if self.hasFocus():
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(tokens.accent), 2))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            ring = QRectF(self.rect()).adjusted(1, 1, -1, -1)
            painter.drawRoundedRect(ring, RADIUS - 1, RADIUS - 1)

    def _drawn(self, tokens: ThemeTokens) -> QPixmap:
        """The graph as a picture, kept while nothing in it changes."""
        ratio = self.devicePixelRatioF()
        corner = self._corner_shown()
        key = (self._graph, self._line, self.size(), ratio, corner)
        if self._picture is None or key != self._picture_key:
            picture = QPixmap(self.size() * ratio)
            picture.setDevicePixelRatio(ratio)
            picture.fill(Qt.GlobalColor.transparent)
            painter = QPainter(picture)
            paint_graph(
                painter,
                QRectF(self.rect()),
                self._graph,
                GraphLook.of(tokens),
                read=self._read,
                line_width=PLANE_LINE,
                radius=RADIUS,
                focused=self._line,
                label_right=self._label_room(),
                label_left=BUTTON_ROOM if corner else 0.0,
                covered=self._under_buttons(),
            )
            painter.end()
            self._picture, self._picture_key = picture, key
        return self._picture

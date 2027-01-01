"""Geometry diagrams in a note (task 9.25), with real keys and clicks: drawn with the mouse and
with the keyboard alone, changed, moved, undone, typed as LaTeX, cancelled and copied. The focus is
checked after every action (CLAUDE.md)."""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtGui import QInputMethodEvent, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core import geometry as geo
from notes_helper.core.geometry import (
    Angle,
    Arrow,
    Circle,
    Diagram,
    Edge,
    Fill,
    Line,
    Mark,
    Point,
    Polygon,
    Ref,
    Side8,
    Sign,
    Tool,
    angle,
)
from notes_helper.core.graph import LineStyle
from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.ui.diagram.area import ON_CIRCLE, TOOLS
from notes_helper.ui.diagram.popup import ESCAPE_AGAIN, FIX_FIRST, NOTHING_DRAWN, DiagramPopup
from notes_helper.ui.diagram.settings import (
    DEGREES,
    NONE_SHARED,
    NUMBER,
    RADIUS_ENDS,
    Choices,
    Colours,
)
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.editor.toolbar import EditToolbar
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.overlay import PopupOverlay
from notes_helper.ui.reader.graph_row import GraphRow
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.theme import DARK
from window_size import resize_fully

LEFT = Qt.MouseButton.LeftButton
NONE = Qt.KeyboardModifier.NoModifier
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
ALT = Qt.KeyboardModifier.AltModifier
Key = Qt.Key
TRIANGLE = Diagram(
    (Point("A", 0, 3, "A"), Point("B", 0, 0, "B"), Point("C", 4, 0, "C")),
    (
        Polygon(("A", "B", "C"), (Edge("3 cm"), Edge("4 cm"), Edge("5 cm"))),
        angle("A", "B", "C", sign=Sign.RIGHT),
        angle("A", "C", "B", label="θ"),
    ),
)


def focused() -> QWidget:
    widget = QApplication.focusWidget()
    assert widget is not None
    return widget


def press(*keys: Qt.Key, mods: Qt.KeyboardModifier = NONE, times: int = 1) -> None:
    for key in keys:
        for _ in range(times):
            QTest.keyClick(focused(), key, mods)


def type_in(text: str) -> None:
    QTest.keyClicks(focused(), text)


def click(widget: QWidget) -> None:
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, LEFT)


def choose(name: str, open_menu: Callable[[], object]) -> None:
    """Pick the entry called ``name`` in the menu that ``open_menu`` shows, with Enter."""
    found: list[bool] = []

    def pick() -> None:
        menu = QApplication.activePopupWidget()
        assert isinstance(menu, QMenu)
        action = next((a for a in menu.actions() if a.objectName() == name), None)
        found.append(action is not None and action.isEnabled())
        if action is None:
            menu.close()
            return
        menu.setActiveAction(action)
        QTest.keyClick(menu, Key.Key_Return)

    QTimer.singleShot(100, pick)
    open_menu()
    assert found == [True]


Show = Callable[..., "Hand"]


class Hand:
    """The pop-up, used as a student does."""

    def __init__(self, popup: DiagramPopup) -> None:
        self.popup = popup
        self.area = popup.area
        self.done: list[object] = []

    def px(self, x: float, y: float) -> QPoint:
        return self.area.to_px((x, y)).toPoint()

    def click(self, *places: tuple[float, float], mods: Qt.KeyboardModifier = NONE) -> None:
        for place in places:
            QTest.mouseClick(self.area, LEFT, mods, self.px(*place))

    def drag(
        self,
        start: tuple[float, float],
        *way: tuple[float, float],
        mods: Qt.KeyboardModifier = NONE,
    ) -> None:
        QTest.mousePress(self.area, LEFT, mods, self.px(*start))
        for place in way:
            QTest.mouseMove(self.area, self.px(*place))
            QApplication.processEvents()
        QTest.mouseRelease(self.area, LEFT, mods, self.px(*way[-1]))

    def in_list(self, row: int, mods: Qt.KeyboardModifier = NONE) -> None:
        """Click a row of the list."""
        things = self.popup.things
        item = things.item(row)
        things.scrollToItem(item)
        at = things.visualItemRect(item).center()
        QTest.mouseClick(things.viewport(), LEFT, mods, at)

    def tool(self, tool: Tool) -> None:
        click(self.area.tool_buttons[tool])
        assert self.area.tool is tool and self.area.hasFocus()

    def pick(self, name: str, value: object) -> None:
        """Click a choice in the settings."""
        row = self.popup.settings.choices[name]
        self.popup.settings.scroller.ensureWidgetVisible(row)
        if isinstance(row, Colours):
            click(row.dots[str(value)])
        else:
            assert isinstance(row, Choices)
            click(row.buttons[value])

    @property
    def diagram(self) -> Diagram:
        return self.popup.diagram

    @property
    def refs(self) -> list[Ref]:
        """All that is selected."""
        return list(self.popup.selection)

    @property
    def last(self) -> geo.Shape:
        return self.diagram.shapes[-1]

    def is_last(self, shape: geo.Shape) -> bool:
        return self.last == shape


@pytest.fixture
def alone(qtbot: QtBot) -> Iterator[Show]:
    """The pop-up on its own, with ``finished`` in ``popup.done``."""
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    apply_theme(app, DARK)
    done: list[object] = []

    def show(diagram: Diagram | None = None, size: tuple[int, int] = (1080, 720)) -> Hand:
        popup = DiagramPopup(diagram)
        qtbot.addWidget(popup)
        popup.finished_diagram.connect(done.append)
        popup.resize(*size)
        popup.show()
        qtbot.waitExposed(popup)
        resize_fully(popup, *size)
        popup.activateWindow()
        qtbot.waitUntil(popup.isActiveWindow)
        popup.initial_focus().setFocus(Qt.FocusReason.PopupFocusReason)
        hand = Hand(popup)
        hand.done = done
        return hand

    yield show


# Drawn with the mouse


def test_a_labelled_right_triangle_with_the_mouse(alone: Show) -> None:
    hand = alone()
    hand.tool(Tool.POLYGON)
    hand.click((-2, 2), (-2, -1), (2, -1))
    assert hand.diagram == Diagram()  # not there until it is closed
    hand.click((-2, 2))
    (shape,) = hand.diagram.shapes
    assert isinstance(shape, Polygon) and shape.points == ("A", "B", "C")
    assert hand.diagram.places() == {"A": (-2, 2), "B": (-2, -1), "C": (2, -1)}
    hand.tool(Tool.ANGLE)
    hand.click((-1.7, -0.7))  # inside the corner at B
    assert hand.last == angle("A", "B", "C")
    hand.pick("sign", Sign.RIGHT)
    hand.click((2, -1), (-2, -1), (-2, 2))  # the same one again: only selected
    assert len(hand.diagram.shapes) == 2 and hand.popup.selected == Ref(1)
    hand.click((1.5, -0.85))
    assert isinstance(hand.last, Angle) and hand.last.vertex == "C"
    click(hand.popup.settings.fields["label"])
    type_in("x")
    hand.tool(Tool.MOVE)
    hand.click((0, -1))  # on side BC
    assert hand.popup.selected == Ref(0, side=1)
    click(hand.popup.settings.fields["label"])
    type_in("4 cm")
    done = hand.diagram
    first = done.shapes[0]
    assert isinstance(first, Polygon) and first.edges[1] == Edge("4 cm")
    assert geo.description(done).endswith("angle ABC, right angle; angle ACB x")
    click(hand.popup.done_button)
    assert hand.done == [done]


def test_a_circle_with_a_chord_with_the_mouse(alone: Show) -> None:
    hand = alone()
    hand.tool(Tool.CIRCLE)
    hand.click((0, 0), (2, 0))
    assert hand.last == Circle("A", 2)
    hand.tool(Tool.LINE)
    hand.drag((-1.98, 0.05), (0, 1), (1.17, 1.63))  # from one place on the edge to another
    assert hand.is_last(Line("B", "C"))
    assert hand.diagram.at("B") == (-2, 0)
    x, y = hand.diagram.at("C")
    assert x * x + y * y == pytest.approx(4, abs=0.01)


def test_alt_or_the_button_turns_snapping_off(alone: Show) -> None:
    hand = alone()
    hand.tool(Tool.POINT)
    hand.click((0.2, 0.2))
    hand.click((1.2, 1.2), mods=ALT)
    assert hand.diagram.at("A") == (0, 0)
    assert hand.diagram.at("B") == pytest.approx((1.2, 1.2), abs=0.02)
    click(hand.area.snap_button)
    assert not hand.area.snap and hand.area.hasFocus()
    hand.click((2.2, 0.2))
    assert hand.diagram.at("C") == pytest.approx((2.2, 0.2), abs=0.02)


# Drawn with the keyboard alone


def test_a_labelled_right_triangle_with_the_keyboard(alone: Show) -> None:
    hand = alone()
    press(Key.Key_G)
    assert hand.area.tool is Tool.POLYGON
    press(Key.Key_Return)
    press(Key.Key_Down, times=6)
    press(Key.Key_Return)
    press(Key.Key_Right, times=8)
    press(Key.Key_Return)
    press(Key.Key_Left, times=8)
    press(Key.Key_Up, times=6)
    press(Key.Key_Return)  # on the first point again
    assert hand.diagram.places() == {"A": (0, 0), "B": (0, -3), "C": (4, -3)}
    assert hand.diagram.shapes == (Polygon(("A", "B", "C")),)
    press(Key.Key_N)  # the angle, by its three points
    press(Key.Key_Return)
    press(Key.Key_Down, times=6)
    press(Key.Key_Return)
    press(Key.Key_Right, times=8)
    press(Key.Key_Return)
    assert hand.last == angle("A", "B", "C")
    # To its sign with Tab, and along it with the arrow keys.
    sign = hand.popup.settings.choices["sign"]
    assert isinstance(sign, Choices)
    for _ in range(40):
        if focused() is sign.buttons[Sign.ONE]:
            break
        press(Key.Key_Tab)
    press(Key.Key_Right, times=3)
    assert isinstance(hand.last, Angle) and hand.last.sign is Sign.RIGHT
    # A side by the list, then Enter for its label, and Enter again back to the drawing.
    hand.popup.things.setFocus(Qt.FocusReason.TabFocusReason)
    press(Key.Key_Home)
    press(Key.Key_Down, times=4)
    assert hand.popup.selected == Ref(0, side=0)
    press(Key.Key_Return)
    type_in("3 cm")
    press(Key.Key_Return)
    assert hand.area.hasFocus()
    first = hand.diagram.shapes[0]
    assert isinstance(first, Polygon) and first.edges[0] == Edge("3 cm")


def test_a_circle_with_a_chord_with_the_keyboard(alone: Show) -> None:
    hand = alone()
    press(Key.Key_C, Key.Key_Return)
    press(Key.Key_Right, times=4)
    press(Key.Key_Return)
    assert hand.last == Circle("A", 2)
    press(Key.Key_L, Key.Key_Return)  # from where the cross is, on the edge
    press(Key.Key_Left, times=4)
    press(Key.Key_Up, times=4)
    spot = hand.area.spot
    assert spot is not None and spot.on_circle and spot.at == (0, 2), ON_CIRCLE
    press(Key.Key_Return)
    assert hand.is_last(Line("B", "C"))
    assert hand.diagram.at("B") == (2, 0) and hand.diagram.at("C") == (0, 2)


def test_every_tool_has_its_letter(alone: Show) -> None:
    hand = alone(TRIANGLE)
    assert hand.area.tool is Tool.MOVE
    for tool, name, letter, _ in TOOLS:
        press(getattr(Key, f"Key_{letter}"))
        if tool is Tool.CONSTRUCT:  # its menu: see test_geometry_construct_ui.py
            assert hand.area.constructions.isVisible()
            hand.area.constructions.close()
            hand.area.construct(hand.area.pen.kind)
            QApplication.processEvents()
            hand.popup.activateWindow()
            QApplication.processEvents()
        assert hand.area.tool is tool and hand.area.hasFocus()
        button = hand.area.tool_buttons[tool]
        assert button.isChecked() and button.toolTip() == f"{name} ({letter})"


def test_words_are_typed_where_they_were_put(alone: Show) -> None:
    hand = alone(TRIANGLE)
    press(Key.Key_T)
    hand.click((2, 3))
    assert focused() is hand.popup.settings.fields["label"]
    type_in("not to scale")  # over the word that was there
    press(Key.Key_Return)
    assert hand.area.hasFocus()
    point = hand.diagram.points[-1]
    assert point.is_text and point.label == "not to scale" and point.side is Side8.CENTRE


# Moved


def test_moving_a_point_is_one_step_and_takes_all_along(alone: Show) -> None:
    hand = alone(TRIANGLE)
    hand.drag((4, 0), (4.4, 0.5), (5, 0.8), (5.1, 1.1))
    assert hand.diagram.at("C") == (5, 1) and hand.diagram.shapes == TRIANGLE.shapes
    assert hand.popup.selected == Ref(2, point=True) and hand.area.hasFocus()
    press(Key.Key_Z, mods=CTRL)
    assert hand.diagram == TRIANGLE and not hand.popup.undo_button.isEnabled()
    press(Key.Key_Y, mods=CTRL)
    assert hand.diagram.at("C") == (5, 1)


def test_what_is_dragged_follows_the_pointer_and_lands_on_the_grid(alone: Show) -> None:
    hand = alone(TRIANGLE)
    QTest.mousePress(hand.area, LEFT, NONE, hand.px(4, 0))
    seen = []
    for step in range(1, 11):
        QTest.mouseMove(hand.area, hand.px(4 + step * 0.07, 0.2))
        QApplication.processEvents()
        seen.append(hand.diagram.at("C")[0])
    steps = [b - a for a, b in itertools.pairwise(seen)]
    assert max(steps) < 0.12 and seen[-1] == pytest.approx(4.7, abs=0.03)
    QTest.mouseRelease(hand.area, LEFT, NONE, hand.px(4.7, 0.2))
    assert hand.diagram.at("C") == (4.5, 0)
    press(Key.Key_Z, mods=CTRL)
    assert hand.diagram == TRIANGLE and not hand.popup.undo_button.isEnabled()


def test_a_short_drag_that_lands_where_it_began_is_no_step(alone: Show) -> None:
    hand = alone(TRIANGLE)
    hand.drag((4, 0), (4.6, 0.4), (4.15, 0.1))
    assert hand.diagram == TRIANGLE and not hand.popup.undo_button.isEnabled()


def test_escape_puts_back_what_is_dragged(alone: Show) -> None:
    hand = alone(TRIANGLE)
    QTest.mousePress(hand.area, LEFT, NONE, hand.px(4, 0))
    QTest.mouseMove(hand.area, hand.px(4.7, 0.3))
    press(Key.Key_Escape)
    QTest.mouseRelease(hand.area, LEFT, NONE, hand.px(4.7, 0.3))
    assert hand.diagram == TRIANGLE and not hand.popup.finished


def test_a_point_is_picked_up_and_put_down_with_enter(alone: Show) -> None:
    hand = alone(TRIANGLE)
    hand.popup.things.setFocus(Qt.FocusReason.TabFocusReason)
    press(Key.Key_Home, Key.Key_Down)
    press(Key.Key_Down)
    assert hand.popup.selected == Ref(2, point=True)
    hand.area.setFocus(Qt.FocusReason.TabFocusReason)
    press(Key.Key_Return)
    press(Key.Key_Right, times=2)
    press(Key.Key_Up, mods=SHIFT)
    assert hand.diagram.at("C") == (5, 0.1)
    press(Key.Key_Escape)  # put back
    assert hand.diagram == TRIANGLE and not hand.popup.finished
    press(Key.Key_Return, Key.Key_Left, Key.Key_Return)
    assert hand.diagram.at("C") == (3.5, 0)
    press(Key.Key_Z, mods=CTRL)
    assert hand.diagram == TRIANGLE


def test_a_whole_shape_and_the_edge_of_a_circle_are_dragged(alone: Show) -> None:
    hand = alone(
        Diagram((*TRIANGLE.points, Point("O", 7, 1, "O")), (*TRIANGLE.shapes, Circle("O", 1)))
    )
    hand.drag((1, 0.9), (2, 0.9), (2.1, 1.9))
    assert [hand.diagram.at(n) for n in "ABC"] == [(1, 4), (1, 1), (5, 1)]
    hand.drag((8, 1), (8.3, 1), (8.62, 1))
    circle = hand.diagram.shapes[3]
    assert isinstance(circle, Circle) and circle.radius == pytest.approx(1.6, abs=0.11)


def test_a_point_dropped_on_another_joins_it(alone: Show) -> None:
    lines = Diagram((*TRIANGLE.points, Point("D", 2, 2, "D")), (Line("A", "D"), Line("B", "C")))
    hand = alone(lines)
    hand.drag((2, 2), (3, 1), (4, 0))
    assert [p.name for p in hand.diagram.points] == ["A", "B", "C"]
    assert hand.diagram.shapes == (Line("A", "C"), Line("B", "C"))
    press(Key.Key_Z, mods=CTRL)
    assert hand.diagram == lines


# Several at once

A, B, C = (Ref(i, point=True) for i in range(3))
WHOLE, RIGHT, THETA = Ref(0), Ref(1), Ref(2)
PAIR = Diagram(  # a triangle, and a circle beside it
    (*TRIANGLE.points, Point("O", 7, 1, "O")), (*TRIANGLE.shapes, Circle("O", 1))
)
MIDDLE, RING = Ref(3, point=True), Ref(3)


def test_a_box_selects_what_is_wholly_in_it(alone: Show) -> None:
    hand = alone(PAIR)
    popup = hand.popup
    hand.tool(Tool.SELECT)
    hand.drag((5.5, 2.5), (7, 1), (8.4, -0.4))
    assert set(hand.refs) == {MIDDLE, RING} and hand.area.hasFocus()
    assert popup.settings.title.text() == "2 selected"
    hand.drag((3.2, 1.2), (5, -0.5))  # two sides are only partly in it
    assert hand.refs == [C, THETA]
    hand.drag((5.5, 2.5), (8.4, -0.4), mods=CTRL)  # to those
    assert set(hand.refs) == {C, THETA, MIDDLE, RING}
    hand.drag((5.4, 3.4), (5.9, 2.9))
    assert hand.refs == [] and hand.diagram == PAIR
    assert not popup.undo_button.isEnabled()  # to select is no change
    hand.drag((-0.7, 3.4), (8.4, -0.7))
    assert hand.refs == list(geo.every(PAIR))


def test_inside_a_shape_a_click_selects_it_and_a_drag_draws_a_box(alone: Show) -> None:
    hand = alone(PAIR)
    hand.tool(Tool.SELECT)
    hand.click((1, 1))
    assert hand.popup.selected == WHOLE
    hand.click((5.5, 2.5))
    hand.drag((0.6, 0.6), (0.2, 0.2), (-0.3, -0.3))  # started in the triangle
    assert hand.refs == [B, RIGHT] and hand.diagram == PAIR
    hand.click((1, 1), mods=CTRL)
    assert hand.refs == [B, RIGHT, WHOLE]
    hand.click((1, 1))
    hand.drag((1, 1), (1.5, 1), (2, 1))  # selected, it is moved
    assert hand.diagram.at("A") == (1, 3) and hand.popup.selected == WHOLE


def test_what_is_selected_is_moved_together_in_one_step(alone: Show) -> None:
    hand = alone(PAIR)
    popup = hand.popup
    hand.tool(Tool.SELECT)
    hand.drag((5.5, 2.5), (8.4, -0.4))
    hand.click((4, 0), mods=CTRL)
    assert set(hand.refs) == {C, MIDDLE, RING}
    QTest.mousePress(hand.area, LEFT, NONE, hand.px(8, 1))  # by the edge of the circle
    QTest.mouseMove(hand.area, hand.px(8.3, 1.45))
    x, y = hand.diagram.at("C")
    assert (x, y) == pytest.approx((4.3, 0.45), abs=0.03)  # smoothly
    QTest.mouseRelease(hand.area, LEFT, NONE, hand.px(8.3, 1.45))
    assert hand.diagram.at("C") == (4.5, 0.5) and hand.diagram.at("O") == (7.5, 1.5)
    assert hand.diagram.at("A") == (0, 3) and hand.last == Circle("O", 1)
    assert set(hand.refs) == {C, MIDDLE, RING}  # still, to move them again
    press(Key.Key_Z, mods=CTRL)
    assert hand.diagram == PAIR and not popup.undo_button.isEnabled()
    assert set(hand.refs) == {C, MIDDLE, RING}
    hand.click((8, 1))  # a click on one of them: only that one
    assert popup.selected == RING and hand.diagram == PAIR


def test_escape_puts_back_all_that_is_dragged(alone: Show) -> None:
    hand = alone(PAIR)
    press(Key.Key_A, mods=CTRL)
    QTest.mousePress(hand.area, LEFT, NONE, hand.px(4, 0))
    QTest.mouseMove(hand.area, hand.px(4.7, 0.3))
    assert hand.diagram != PAIR
    press(Key.Key_Escape)
    QTest.mouseRelease(hand.area, LEFT, NONE, hand.px(4.7, 0.3))
    assert hand.diagram == PAIR and hand.refs == list(geo.every(PAIR))
    press(Key.Key_Escape)  # nothing selected, and only then the pop-up
    assert hand.refs == [] and not hand.popup.finished and hand.area.hasFocus()
    press(Key.Key_Escape)
    assert hand.popup.finished


def test_ctrl_click_adds_and_takes_away_with_move_too(alone: Show) -> None:
    hand = alone(PAIR)
    hand.click((0, 3))
    hand.click((4, 0), (2, 1.5), mods=CTRL)
    assert hand.refs == [A, C, Ref(0, side=2)]
    hand.click((4, 0), mods=CTRL)
    assert hand.refs == [A, Ref(0, side=2)]
    hand.click((5.5, 2.5), mods=CTRL)  # beside everything
    assert hand.refs == [A, Ref(0, side=2)] and hand.area.hasFocus()
    centre = hand.area.to_place(hand.area.rect().center().toPointF())
    hand.drag((5.5, 2.5), (6, 3))  # Move still moves the grid
    assert hand.refs == []
    assert hand.area.to_place(hand.area.rect().center().toPointF()) != centre
    hand.click((1, 1))  # the triangle, and a click on its side takes it away again
    hand.click((7, 1), mods=CTRL)
    hand.click((2, 0), mods=CTRL)
    assert hand.refs == [MIDDLE]


def test_a_range_in_the_list_with_shift_and_ctrl(alone: Show) -> None:
    hand = alone(PAIR)
    things = hand.popup.things
    rows = things.refs
    hand.in_list(0)
    hand.in_list(2, SHIFT)
    assert hand.refs == list(rows[:3]) and things.hasFocus()
    hand.in_list(1, CTRL)
    hand.in_list(8, CTRL)
    assert hand.refs == [rows[0], rows[2], rows[8]] and things.hasFocus()
    hand.click((4, 0))  # in the drawing: the range starts there now
    start = rows.index(C)
    hand.in_list(start + 2, SHIFT)
    assert hand.refs == list(rows[start : start + 3])
    hand.in_list(1)
    assert hand.refs == [B]


def test_a_range_in_the_list_with_the_keyboard(alone: Show) -> None:
    hand = alone(PAIR)
    popup, things = hand.popup, hand.popup.things
    rows = things.refs
    things.setFocus(Qt.FocusReason.TabFocusReason)
    press(Key.Key_Home)
    press(Key.Key_Down, mods=SHIFT, times=2)
    assert hand.refs == list(rows[:3])
    press(Key.Key_Up, mods=SHIFT)
    assert hand.refs == list(rows[:2])
    press(Key.Key_Down, mods=CTRL, times=2)
    press(Key.Key_Space, mods=CTRL)
    assert hand.refs == [*rows[:2], rows[3]] and things.hasFocus()
    press(Key.Key_Space, mods=CTRL)
    press(Key.Key_Up, times=2, mods=CTRL)
    press(Key.Key_Space, mods=CTRL)
    assert hand.refs == [rows[0]] and things.currentRow() == 1  # it stays on its row
    press(Key.Key_Down)
    assert hand.refs == [rows[2]]
    press(Key.Key_A, mods=CTRL)
    assert hand.refs == list(geo.every(PAIR)) and things.hasFocus()
    press(Key.Key_Escape)
    assert hand.refs == [] and things.hasFocus() and not popup.finished


def test_a_box_and_a_move_with_the_keyboard(alone: Show) -> None:
    hand = alone(PAIR)
    popup = hand.popup
    press(Key.Key_S)
    spot = hand.area.spot
    assert spot is not None and spot.at == (0, 0)
    press(Key.Key_Left, Key.Key_Down)
    press(Key.Key_Return)
    press(Key.Key_Right, times=10)
    press(Key.Key_Up, times=8)
    assert "Enter selects" in hand.area.hint.text()
    press(Key.Key_Return)
    assert hand.refs == [A, B, C, WHOLE, RIGHT, THETA] and hand.area.hasFocus()
    press(Key.Key_Return)  # picks them all up
    press(Key.Key_Right, Key.Key_Up)
    press(Key.Key_Return)
    assert [hand.diagram.at(n) for n in "ABCO"] == [(0.5, 3.5), (0.5, 0.5), (4.5, 0.5), (7, 1)]
    press(Key.Key_Z, mods=CTRL)
    assert hand.diagram == PAIR and not popup.undo_button.isEnabled()
    press(Key.Key_Escape)
    assert hand.refs == [] and hand.area.tool is Tool.SELECT
    press(Key.Key_Return, Key.Key_Left, Key.Key_Escape)  # a box stopped half-way
    assert hand.refs == [] and hand.area.tool is Tool.SELECT and not hand.area.busy
    press(Key.Key_Escape)
    assert hand.area.tool_buttons[Tool.MOVE].isChecked() and not popup.finished


def test_all_selected_are_deleted_in_one_step(alone: Show) -> None:
    hand = alone(PAIR)
    hand.tool(Tool.SELECT)
    hand.drag((5.5, 2.5), (8.4, -0.4))
    hand.click((0.25, 0.25), mods=CTRL)
    assert set(hand.refs) == {MIDDLE, RING, RIGHT}
    press(Key.Key_Delete)
    assert hand.diagram == Diagram(TRIANGLE.points, (TRIANGLE.shapes[0], TRIANGLE.shapes[2]))
    assert hand.area.hasFocus() and len(hand.refs) == 1
    press(Key.Key_Z, mods=CTRL)
    assert hand.diagram == PAIR and not hand.popup.undo_button.isEnabled()
    hand.popup.things.setFocus(Qt.FocusReason.TabFocusReason)
    press(Key.Key_A, mods=CTRL)
    press(Key.Key_Delete)
    assert hand.diagram == Diagram() and hand.area.hasFocus()


def test_the_settings_are_those_all_of_them_have(alone: Show) -> None:
    hand = alone(PAIR)
    settings = hand.popup.settings
    hand.click((1, 1))
    hand.click((8, 1), mods=CTRL)
    assert list(settings.choices) == ["colour", "fill", "style"] and not settings.fields
    hand.pick("colour", "green")
    hand.pick("fill", Fill.SHADE)
    first, ring = hand.diagram.shapes[0], hand.diagram.shapes[3]
    assert isinstance(first, Polygon) and isinstance(ring, Circle)
    assert (first.colour, first.fill) == (ring.colour, ring.fill) == ("green", Fill.SHADE)
    press(Key.Key_Z, mods=CTRL)
    press(Key.Key_Z, mods=CTRL)
    assert hand.diagram == PAIR and hand.refs == [WHOLE, RING]
    hand.click((8, 1))
    hand.pick("colour", "red")
    hand.click((1, 1), mods=CTRL)
    colours = settings.choices["colour"]
    assert isinstance(colours, Colours)
    assert not any(dot.isChecked() for dot in colours.dots.values())  # they differ
    hand.click((5.5, 2.5))
    hand.click((0, 1.5), (2, 0), mods=CTRL)  # two sides: marked as equal
    assert list(settings.choices) == ["mark"]
    hand.pick("mark", Mark.ONE)
    first = hand.diagram.shapes[0]
    assert isinstance(first, Polygon)
    assert [e.mark for e in first.edges] == [Mark.ONE, Mark.ONE, Mark.NONE]
    hand.click((4, 0), mods=CTRL)
    assert settings.choices == {} and settings.hint.text() == NONE_SHARED


# What is selected


def test_settings_change_the_thing_and_keep_the_focus(alone: Show) -> None:
    hand = alone(Diagram(TRIANGLE.points, (Line("A", "C"),)))
    hand.click((2, 1.5))
    hand.pick("colour", "green")
    hand.pick("style", LineStyle.DASHED)
    hand.pick("arrow", Arrow.END)
    hand.pick("flip", True)
    hand.pick("flip", False)
    hand.pick("mark", Mark.TWO)
    assert hand.last == Line(
        "A", "C", Edge("", False, Mark.TWO), Arrow.END, LineStyle.DASHED, "green"
    )
    field = hand.popup.settings.fields["label"]
    click(field)
    type_in("5 c")
    event = QInputMethodEvent()  # as an input method sends it
    event.setCommitString("m")
    QApplication.sendEvent(field, event)
    assert hand.last.edge.label == "5 cm" and focused() is field
    press(Key.Key_Z, mods=CTRL)  # the whole word, and the field shows it
    assert hand.last.edge.label == "" and field.text() == ""
    assert focused() is field


def test_a_label_goes_to_the_other_side_of_its_line(alone: Show) -> None:
    hand = alone(Diagram(TRIANGLE.points, (Line("B", "C", Edge("4")), Line("A", "B"))))
    hand.click((2, 0))
    place = hand.popup.settings.choices["flip"]
    assert isinstance(place, Choices)
    assert [b.text() for b in place.buttons.values()] == ["Above", "Below"]
    hand.pick("flip", True)
    assert hand.diagram.shapes[0] == Line("B", "C", Edge("4", True))
    hand.click((0, 1.5))
    place = hand.popup.settings.choices["flip"]
    assert isinstance(place, Choices)
    assert [b.text() for b in place.buttons.values()] == ["Left", "Right"]


def test_the_name_of_a_point_is_its_name_everywhere(alone: Show) -> None:
    hand = alone(TRIANGLE)
    hand.click((4, 0))
    click(hand.popup.settings.fields["label"])
    press(Key.Key_A, mods=CTRL)
    type_in("P")
    assert hand.diagram.shapes[0].joined == ("A", "B", "P")
    assert "Triangle ABP" in [geo.ref_name(hand.diagram, r) for r in hand.popup.things.refs]


def test_a_number_that_is_wrong_is_said_and_changes_nothing(alone: Show) -> None:
    hand = alone()
    press(Key.Key_C, Key.Key_Return, Key.Key_Right, Key.Key_Right, Key.Key_Return)
    settings = hand.popup.settings
    field = settings.fields["radius"]
    click(field)
    press(Key.Key_A, mods=CTRL)
    for text, said in (("two", NUMBER), ("0", RADIUS_ENDS), ("2,5", "")):
        press(Key.Key_A, mods=CTRL)
        type_in(text)
        assert settings.wrong.text() == said and settings.wrong.isVisible() == bool(said)
    assert hand.last == Circle("A", 2.5)
    press(Key.Key_A, mods=CTRL)
    type_in("x")
    press(Key.Key_Return)
    assert hand.area.hasFocus() and field.text() == "2.5" and not settings.wrong.isVisible()
    press(Key.Key_A, Key.Key_Return, Key.Key_Right, Key.Key_Return, Key.Key_Up, Key.Key_Return)
    start = hand.popup.settings.fields["start"]
    click(start)
    press(Key.Key_A, mods=CTRL)
    type_in("a")
    assert hand.popup.settings.wrong.text() == DEGREES


def test_the_next_shape_looks_as_the_last(alone: Show) -> None:
    hand = alone()
    hand.pick("colour", "red")  # before the first line
    hand.tool(Tool.LINE)
    hand.click((0, 0), (1, 0))
    hand.pick("style", LineStyle.DOTTED)  # of the line just drawn
    hand.click((0, 1), (1, 1))
    assert isinstance(hand.last, Line)
    assert (hand.last.colour, hand.last.style) == ("red", LineStyle.DOTTED)


def test_delete_goes_to_the_next_thing(alone: Show) -> None:
    hand = alone(TRIANGLE)
    hand.click((4, 0))
    press(Key.Key_Delete)  # with all that is joined to it
    assert hand.diagram == Diagram(TRIANGLE.points[:2]) and hand.area.hasFocus()
    press(Key.Key_Z, mods=CTRL)
    assert hand.diagram == TRIANGLE
    hand.popup.things.setFocus(Qt.FocusReason.TabFocusReason)
    press(Key.Key_End, Key.Key_Delete)
    assert hand.popup.selected == Ref(1) and hand.popup.things.hasFocus()
    click(hand.popup.settings.delete_button)
    assert hand.diagram.shapes == TRIANGLE.shapes[:1] and hand.popup.things.hasFocus()
    hand.click((1, 1))
    hand.pick("fill", Fill.ONLY)
    assert isinstance(hand.last, Polygon) and hand.last.fill is Fill.ONLY


# Escape and Insert


def test_escape_stops_the_line_then_the_tool_then_asks(alone: Show) -> None:
    hand = alone(TRIANGLE)
    press(Key.Key_L, Key.Key_Return, Key.Key_Escape)
    assert not hand.area.pen.spots and hand.area.tool_buttons[Tool.LINE].isChecked()
    press(Key.Key_Escape)
    assert hand.area.tool is Tool.MOVE and not hand.popup.finished
    hand.click((4, 0))
    press(Key.Key_Delete, Key.Key_Escape)
    assert not hand.popup.finished and hand.area.hint.text() == ESCAPE_AGAIN
    press(Key.Key_Escape)
    assert hand.popup.finished and hand.done == []


def test_an_empty_one_is_not_inserted(alone: Show) -> None:
    hand = alone()
    button = hand.popup.done_button
    assert not button.isEnabled() and button.toolTip() == NOTHING_DRAWN
    press(Key.Key_Escape, Key.Key_Escape)  # the Line tool, then the pop-up: nothing to lose
    assert hand.popup.finished


# LaTeX


def test_latex_and_back_changes_nothing(alone: Show) -> None:
    odd = Diagram(TRIANGLE.points, (Polygon(("A", "B", "C"), fill=Fill.NONE), Line("A", "B")))
    hand = alone(odd)
    popup = hand.popup
    click(popup.latex_button)
    assert popup.in_latex and focused() is popup.latex.box and not hand.area.tools.isVisible()
    click(popup.drawing_button)
    assert not popup.in_latex and hand.area.hasFocus() and hand.area.tools.isVisible()
    assert popup.diagram is odd and not popup.undo_button.isEnabled()


def test_latex_that_is_wrong_waits(alone: Show) -> None:
    hand = alone(TRIANGLE)
    popup = hand.popup
    click(popup.latex_button)
    box = popup.latex.box  # not by key: End and Ctrl+End do something else on a Mac
    for move in (QTextCursor.MoveOperation.End, QTextCursor.MoveOperation.Up):
        box.moveCursor(move)
    box.moveCursor(QTextCursor.MoveOperation.EndOfLine)
    press(Key.Key_Return)
    type_in(r"\draw[red] (A) .. (C);")
    assert "has a curve (..)" in popup.problem()
    assert not popup.done_button.isEnabled() and popup.done_button.toolTip() == FIX_FIRST
    assert "back to Drawing" in popup.latex.problem.more_label.text()
    click(popup.drawing_button)
    assert popup.in_latex and popup.latex_button.isChecked()
    assert focused() is popup.latex.box
    assert popup.diagram == TRIANGLE  # the rest is still drawn
    press(Key.Key_Left, times=5)
    press(Key.Key_Backspace, times=2)
    type_in("--")
    assert popup.problem() == "" and hand.last == Line("A", "C", colour="red")
    click(popup.drawing_button)
    assert not popup.in_latex and popup.done_button.isEnabled()
    press(Key.Key_Z, mods=CTRL)
    assert popup.diagram == TRIANGLE


# In a note


class App:
    def __init__(self, qtbot: QtBot, folder: Path) -> None:
        self.qtbot = qtbot
        self.repo = Repository(connect(folder / "library.db"))
        book = self.repo.create_notebook("Maths")
        self.note = self.repo.create_note(book.id, "Triangles").id
        self.first = self.repo.add_node(self.note, NodeType.LINE, "First").id
        self.last = self.repo.add_node(self.note, NodeType.LINE, "Last").id
        settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        self.window = MainWindow(
            ImportScreen(self.repo, folder / "library.db", folder),
            notebooks_screen=NotebooksScreen(self.repo, folder, settings=settings),
        )
        qtbot.addWidget(self.window)
        self.window.resize(1280, 800)
        self.window.show()
        qtbot.waitExposed(self.window)
        self.window.activateWindow()
        qtbot.waitUntil(self.window.isActiveWindow)
        self.window.open_notebook(book.id, self.note)
        assert self.reader.enter_edit_mode()

    @property
    def reader(self) -> ReaderScreen:
        assert self.window.reader is not None
        return self.window.reader

    def row(self, node_id: int) -> NodeRow:
        row = self.reader.note_view.row(node_id)
        assert row is not None
        return row

    def on_row(self, node_id: int) -> None:
        row = self.row(node_id)
        QTest.mouseClick(row, LEFT, NONE, row.outline_rect().center().toPoint())

    def from_menu(self, node_id: int, name: str) -> None:
        row = self.row(node_id)
        menu = self.reader.note_view.menus.row_menu(row)
        choose(name, lambda: menu.exec(row.mapToGlobal(QPoint(40, 10))))

    def hand(self) -> Hand:
        self.qtbot.waitUntil(lambda: bool(self.window.findChildren(PopupOverlay)))
        popup = self.window.findChildren(PopupOverlay)[-1].popup
        assert isinstance(popup, DiagramPopup)
        self.qtbot.waitUntil(popup.area.hasFocus)
        return Hand(popup)

    def closed(self) -> None:
        self.qtbot.waitUntil(lambda: not self.window.findChildren(PopupOverlay))

    def drawn(self) -> list[GraphRow]:
        rows = [self.row(i) for i in self.reader.note_view.shown_ids()]
        return [r for r in rows if isinstance(r, GraphRow)]


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> Iterator[App]:
    application = QApplication.instance()
    assert isinstance(application, QApplication)
    apply_theme(application, DARK)
    yield App(qtbot, tmp_path)


def insert_line(app: App) -> GraphRow:
    """A diagram of one line after the first row, by keyboard."""
    app.on_row(app.first)
    app.from_menu(app.first, "insertDiagram")
    hand = app.hand()
    press(Key.Key_Return)
    press(Key.Key_Right, times=4)
    press(Key.Key_Return)
    click(hand.popup.done_button)
    app.closed()
    (row,) = app.drawn()
    return row


def test_insert_puts_it_in_the_note_with_the_focus_on_it(app: App) -> None:
    row = insert_line(app)
    assert focused() is row and row.diagram is not None
    assert row.diagram.shapes == (Line("A", "B"),)
    assert app.reader.note_view.shown_ids()[1] == row.node_id
    assert row.accessibleName() == "Diagram: line AB"
    press(Key.Key_Z, mods=CTRL)  # the whole diagram, in one step
    assert app.drawn() == []
    assert app.reader.note_view.isAncestorOf(focused())
    press(Key.Key_Y, mods=CTRL)
    assert len(app.drawn()) == 1


def test_enter_changes_it_in_one_step(app: App) -> None:
    row = insert_line(app)
    press(Key.Key_Return)
    hand = app.hand()
    assert hand.popup.done_button.text() == "Update" and hand.area.tool is Tool.MOVE
    hand.click((1, 0))
    hand.pick("colour", "blue")
    hand.pick("mark", Mark.ONE)
    click(hand.popup.done_button)
    app.closed()
    assert focused() is app.row(row.node_id)
    changed = app.drawn()[0].diagram
    assert changed is not None and changed.shapes[0].colour == "blue"
    press(Key.Key_Z, mods=CTRL)
    before = app.drawn()[0].diagram
    assert before is not None and before.shapes == (Line("A", "B"),)
    assert focused() is app.row(row.node_id)


def test_cancel_changes_nothing_and_gives_the_focus_back(app: App) -> None:
    row = insert_line(app)
    app.from_menu(row.node_id, "editDiagram")
    hand = app.hand()
    hand.click((1, 0))
    press(Key.Key_Delete)
    click(hand.popup.cancel_button)
    app.closed()
    assert focused() is app.row(row.node_id)
    kept = app.drawn()[0].diagram
    assert kept is not None and kept.shapes == (Line("A", "B"),)


def test_it_is_copied_with_its_row_and_saved(app: App) -> None:
    row = insert_line(app)
    press(Key.Key_C, mods=CTRL)
    press(Key.Key_V, mods=CTRL)
    assert len(app.drawn()) == 2 and app.drawn()[1].diagram == row.diagram
    press(Key.Key_S, mods=CTRL)
    nodes = [i.node for top in app.repo.load_tree(app.note) for i in top.walk()]
    assert row.diagram is not None
    assert [n.graph for n in nodes if n.graph] == [row.diagram.to_json()] * 2


def test_the_insert_button_has_it(app: App) -> None:
    app.on_row(app.first)
    bar = app.reader.findChild(EditToolbar)
    assert bar is not None
    click(bar.insert_button)
    app.qtbot.waitUntil(bar.diagram_item.isVisible)
    click(bar.diagram_item)
    hand = app.hand()
    assert hand.area.tool is Tool.LINE
    press(Key.Key_Escape, Key.Key_Escape)
    app.closed()
    back = focused()  # the cursor is in the text of the row again
    assert isinstance(back, InlineEditor) and back.parent() is app.row(app.first)


@pytest.mark.parametrize("size", [(928, 568), (1080, 720)])
def test_a_small_window_has_everything(alone: Show, size: tuple[int, int]) -> None:
    hand = alone(TRIANGLE, size=size)
    popup = hand.popup
    assert (popup.width(), popup.height()) == size
    hand.click((2, 1.5))
    settings = popup.settings
    for row in settings.choices.values():  # by scrolling, if there is no room
        settings.scroller.ensureWidgetVisible(row)
        inside = row.mapTo(settings.scroller, QPoint(row.width(), row.height()))
        assert inside.x() <= settings.scroller.width() and inside.y() <= settings.scroller.height()
    tools = hand.area.tools.geometry()
    assert hand.area.rect().contains(tools)
    assert not tools.intersects(hand.area.zoom_in_button.geometry())
    assert popup.things.height() >= 60

"""Constructions and measures in the diagram pop-up (task 10.5), with real clicks and keys: each one
made with the mouse and with the keyboard alone, what a drag of a made point says, and the focus
after every action (CLAUDE.md)."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterator

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core import geometry as geo
from notes_helper.core.geometry import (
    Angle,
    Circle,
    Diagram,
    Edge,
    Line,
    Point,
    Polygon,
    Ref,
    Sign,
    Tool,
)
from notes_helper.core.geometry_rules import Made, Rule
from notes_helper.ui.diagram.popup import DiagramPopup
from notes_helper.ui.diagram.settings import CLEAR_FIRST, OWN_LABEL, Choices
from notes_helper.ui.theme import DARK
from window_size import resize_fully

LEFT = Qt.MouseButton.LeftButton
Key = Qt.Key
Spot = tuple[float, float]

FIELD = Diagram(
    (
        Point("A", 1, 3, "A"),
        Point("B", 0, 0, "B"),
        Point("C", 4, 0, "C"),
        Point("O", -3, 1, "O"),
        Point("P", -2, -2, "P"),
    ),
    (Polygon(("A", "B", "C")), Circle("O", 1.5)),
)


class Hand:
    def __init__(self, popup: DiagramPopup) -> None:
        self.popup, self.area = popup, popup.area

    def px(self, at: Spot) -> QPoint:
        return self.area.to_px(at).toPoint()

    def click(self, *places: Spot) -> None:
        for place in places:
            QTest.mouseMove(self.area, self.px(place))
            QTest.mouseClick(self.area, LEFT, Qt.KeyboardModifier.NoModifier, self.px(place))

    def drag(self, *way: Spot, release: bool = True) -> None:
        QTest.mousePress(self.area, LEFT, Qt.KeyboardModifier.NoModifier, self.px(way[0]))
        for place in way[1:]:
            QTest.mouseMove(self.area, self.px(place))
            QApplication.processEvents()
        if release:
            QTest.mouseRelease(self.area, LEFT, Qt.KeyboardModifier.NoModifier, self.px(way[-1]))

    def go(self, to: Spot) -> None:
        """The cross to ``to``, with the arrow keys alone."""
        for _ in range(60):
            x, y = self.area._raw
            if abs(to[0] - x) > 0.01:
                press(Key.Key_Right if to[0] > x else Key.Key_Left)
            elif abs(to[1] - y) > 0.01:
                press(Key.Key_Up if to[1] > y else Key.Key_Down)
            else:
                return
        raise AssertionError(f"the cross does not reach {to}")

    @property
    def diagram(self) -> Diagram:
        return self.popup.diagram

    @property
    def rules(self) -> list[Rule]:
        return [p.made for p in self.diagram.points if p.made is not None]

    def choice(self, name: str) -> Choices:
        row = self.popup.settings.choices[name]
        assert isinstance(row, Choices)
        self.popup.settings.scroller.ensureWidgetVisible(row)
        return row


def focused() -> QWidget:
    widget = QApplication.focusWidget()
    assert widget is not None
    return widget


def press(*keys: Qt.Key) -> None:
    for key in keys:
        QTest.keyClick(focused(), key)


def click(widget: QWidget) -> None:
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, LEFT)


Show = Callable[..., Hand]


@pytest.fixture
def alone(qtbot: QtBot) -> Iterator[Show]:
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    apply_theme(app, DARK)

    def show(diagram: Diagram = FIELD, size: tuple[int, int] = (1080, 720)) -> Hand:
        popup = DiagramPopup(diagram)
        qtbot.addWidget(popup)
        popup.resize(*size)
        popup.show()
        qtbot.waitExposed(popup)
        resize_fully(popup, *size)
        popup.activateWindow()
        qtbot.waitUntil(popup.isActiveWindow)
        popup.initial_focus().setFocus(Qt.FocusReason.PopupFocusReason)
        return Hand(popup)

    yield show


def by_mouse(hand: Hand, kind: Made) -> None:
    """Pick ``kind`` in the menu of its button."""
    click(hand.area.tool_buttons[Tool.CONSTRUCT])
    menu = hand.area.constructions
    assert menu.isVisible()
    action = next(a for a in menu.actions() if a.objectName() == kind.value)
    QTest.mouseClick(
        menu, LEFT, Qt.KeyboardModifier.NoModifier, menu.actionGeometry(action).center()
    )
    _picked(hand, kind)


def by_keys(hand: Hand, kind: Made) -> None:
    press(Key.Key_K)
    menu = hand.area.constructions
    assert menu.isVisible()
    names = [a.objectName() for a in menu.actions()]
    start = menu.activeAction()
    assert start is not None and start.objectName() == hand.area.pen.kind.value
    for _ in range((names.index(kind.value) - names.index(start.objectName())) % len(names)):
        QTest.keyClick(menu, Key.Key_Down)
    QTest.keyClick(menu, Key.Key_Return)
    _picked(hand, kind)


def _closed(hand: Hand) -> None:
    """Off-screen, Qt does not make the window active again once a menu closes."""
    if QApplication.platformName() == "offscreen":
        QApplication.processEvents()
        hand.popup.activateWindow()
        QApplication.processEvents()


def _picked(hand: Hand, kind: Made) -> None:
    _closed(hand)
    assert not hand.area.constructions.isVisible()
    assert hand.area.tool is Tool.CONSTRUCT and hand.area.pen.kind is kind
    assert hand.area.hasFocus()
    assert hand.area.tool_buttons[Tool.CONSTRUCT].isChecked()


BC = ("B", "C")
MOUSE: dict[Made, tuple[tuple[Spot, ...], tuple[Rule, ...], int]] = {
    # where it is clicked, what it makes, and how many shapes more
    Made.MIDPOINT: (((2.6, 0.05),), (Rule(Made.MIDPOINT, BC),), 0),
    Made.FOOT: (((1, 3), (2.6, 0.05)), (Rule(Made.FOOT, ("A", *BC)),), 2),
    Made.PARALLEL: (
        ((1, 3), (2.6, -0.05)),
        (Rule(Made.PARALLEL, ("A", *BC)), Rule(Made.PARALLEL, ("A", *BC), -1)),
        1,
    ),
    Made.BISECTOR: (
        ((2.6, 0),),
        (Rule(Made.MIDPOINT, BC), Rule(Made.BISECTOR, BC), Rule(Made.BISECTOR, BC, -1)),
        2,
    ),
    Made.ANGLE: (((0.6, 0.5),), (Rule(Made.ANGLE, ("C", "B", "A")),), 1),
    Made.TANGENT: (
        ((-2, -2), (-3, 2.5)),
        (Rule(Made.TANGENT, ("P", "O"), -1, 1), Rule(Made.TANGENT, ("P", "O"), 1, 1)),
        2,
    ),
    Made.MEET: (((2.6, 0), (2.5, 1.5)), (Rule(Made.MEET, (*BC, "C", "A")),), 0),
}
KEYS: dict[Made, tuple[Spot, ...]] = {  # a line by its two points
    Made.MIDPOINT: ((0, 0), (4, 0)),
    Made.FOOT: ((1, 3), (0, 0), (4, 0)),
    Made.PARALLEL: ((1, 3), (0, 0), (4, 0)),
    Made.BISECTOR: ((0, 0), (4, 0)),
    Made.ANGLE: ((4, 0), (0, 0), (1, 3)),
    Made.TANGENT: ((-2, -2), (-3, 1)),  # the circle by its centre
    Made.MEET: ((0, 0), (4, 0), (4, 0), (1, 3)),
}


@pytest.mark.parametrize("kind", MOUSE, ids=[k.value for k in MOUSE])
@pytest.mark.parametrize("keyboard", [False, True], ids=["mouse", "keys"])
def test_each_construction(alone: Show, kind: Made, keyboard: bool) -> None:
    hand = alone()
    clicks, rules, shapes = MOUSE[kind]
    if keyboard:
        by_keys(hand, kind)
        for place in KEYS[kind]:
            assert hand.diagram == FIELD  # nothing until it is whole
            hand.go(place)
            press(Key.Key_Return)
    else:
        by_mouse(hand, kind)
        hand.click(*clicks)
    for made, rule in zip(hand.rules, rules, strict=True):
        assert made.is_same(rule), (made, rule)
    assert len(hand.diagram.shapes) == len(FIELD.shapes) + shapes
    assert hand.area.hasFocus() and hand.popup.selected is not None
    press(Key.Key_V)
    click(hand.popup.undo_button)  # all of it in one step
    assert hand.diagram == FIELD
    click(hand.popup.redo_button)
    assert len(hand.rules) == len(rules)


def test_the_menu_closes_with_nothing_changed(alone: Show) -> None:
    hand = alone()
    press(Key.Key_L, Key.Key_K)
    QTest.keyClick(hand.area.constructions, Key.Key_Escape)
    _closed(hand)
    assert hand.area.tool is Tool.LINE and hand.area.hasFocus()
    assert hand.area.tool_buttons[Tool.LINE].isChecked()
    assert not hand.area.tool_buttons[Tool.CONSTRUCT].isChecked()


def test_escape_stops_half_way_and_then_the_tool(alone: Show) -> None:
    hand = alone()
    by_keys(hand, Made.FOOT)
    hand.go((1, 3))
    press(Key.Key_Return)
    assert hand.area.pen.spots and "It starts at A" in hand.popup.settings.hint.text()
    press(Key.Key_Escape)
    assert not hand.area.pen.spots and hand.diagram == FIELD
    press(Key.Key_Escape)
    assert hand.area.tool is Tool.MOVE and hand.area.hasFocus()


def test_a_click_beside_a_line_says_what_is_wanted(alone: Show) -> None:
    hand = alone()
    by_mouse(hand, Made.MIDPOINT)
    hand.click((3, -2.2))
    assert "Click a line" in hand.area.message and hand.diagram == FIELD
    by_mouse(hand, Made.FOOT)
    hand.click((0, 0), (2.5, 0))  # B is on that line already
    assert "already" in hand.area.message and hand.diagram == FIELD
    hand.click((2.5, 1.5))  # another line does
    assert hand.rules == [Rule(Made.FOOT, ("B", "C", "A"))]


def test_a_made_point_is_not_dragged_and_says_why(alone: Show) -> None:
    hand = alone()
    by_mouse(hand, Made.MIDPOINT)
    hand.click((2.6, 0))
    press(Key.Key_V)
    there = hand.diagram
    hand.drag((2, 0), (2.5, 1), (3, 2))
    assert hand.diagram == there and hand.popup.selected == Ref(5, point=True)
    assert hand.area.message == "M is the midpoint of BC. Move B or C, or make M free."
    hand.drag((4, 0), (4, 1), (4, 2))  # what it comes from moves it
    assert hand.diagram.at("M") == (2, 1) and hand.area.message == ""
    hand.click((2, 1))
    assert hand.area.message == ""  # a click only selects it
    press(Key.Key_Return)  # the keyboard picks it up no more than the mouse
    assert "make M free" in hand.area.message and not hand.area.busy
    press(Key.Key_Up)
    assert hand.diagram.at("M") == (2, 1)


def test_make_free_and_back(alone: Show) -> None:
    hand = alone()
    by_mouse(hand, Made.MIDPOINT)
    hand.click((2.6, 0))
    press(Key.Key_V)
    hand.click((2, 0))
    settings = hand.popup.settings
    assert settings.about.text() == "The midpoint of BC. It follows B and C."
    settings.scroller.ensureWidgetVisible(settings.free_button)
    click(settings.free_button)
    assert hand.rules == [] and hand.area.hasFocus()
    hand.drag((2, 0), (2, 1), (2, 2))
    assert hand.diagram.at("M") == (2, 2)
    press(Key.Key_V)
    click(hand.popup.undo_button)
    click(hand.popup.undo_button)
    assert hand.rules == [Rule(Made.MIDPOINT, BC)]


def test_a_tangent_hides_says_why_and_comes_back(alone: Show) -> None:
    hand = alone()
    by_mouse(hand, Made.TANGENT)
    hand.click((-2, -2), (-3, 2.5))
    press(Key.Key_V)
    there = hand.diagram
    hand.drag((-2, -2), (-2.5, 0), (-2.5, 1), release=False)
    assert hand.area.message == "P is inside the circle, so it has no tangent"
    things = hand.popup.things
    notes = [geo.ref_note(hand.diagram, r) for r in things.refs]
    assert notes.count("no place") == 2 and notes.count("hidden") == 2
    for place in ((-2, -1), (-2, -2)):
        QTest.mouseMove(hand.area, hand.px(place))
    assert hand.area.message == ""
    QTest.mouseMove(hand.area, hand.px((-2.5, 1)))
    QTest.mouseRelease(hand.area, LEFT, Qt.KeyboardModifier.NoModifier, hand.px((-2.5, 1)))
    lost = next(i for i, p in enumerate(hand.diagram.points) if p.lost)
    row = things.refs.index(Ref(lost, point=True))
    things.setCurrentRow(row)
    assert "inside the circle" in hand.popup.settings.lost.text()
    assert hand.popup.settings.lost.isVisible()
    click(hand.popup.undo_button)
    assert hand.diagram == there


def test_deleting_leaves_free_points_in_one_step(alone: Show) -> None:
    hand = alone()
    by_mouse(hand, Made.MIDPOINT)
    hand.click((2.6, 0))
    press(Key.Key_V)
    there = hand.diagram
    hand.click((4, 0))
    press(Key.Key_Delete)
    assert hand.diagram.index_of("C") is None
    assert hand.rules == [] and hand.diagram.at("M") == (2, 0)
    click(hand.popup.undo_button)
    assert hand.diagram == there


def test_a_measure_with_the_mouse_and_a_label_of_ones_own(alone: Show) -> None:
    hand = alone()
    press(Key.Key_V)
    hand.click((2.5, 1.5))  # side CA
    assert hand.popup.selected == Ref(0, side=2)
    measure = hand.choice("measured")
    assert measure.buttons[False].isChecked()
    click(measure.buttons[True])
    side = Ref(0, side=2)
    assert geo.item(hand.diagram, side) == Edge("4.2", measured=True)
    assert hand.choice("measured").buttons[True].isChecked()
    field = hand.popup.settings.fields["label"]
    assert (field.text(), field.placeholderText()) == ("", "4.2")
    assert hand.popup.settings.hint.text() == OWN_LABEL
    hand.drag((1, 3), (1, 3.4), (1, 4))
    assert geo.item(hand.diagram, side) == Edge("5", measured=True)
    hand.click((2.5, 2))
    click(hand.popup.settings.fields["label"])
    QTest.keyClicks(focused(), "x + 2")
    assert geo.item(hand.diagram, side) == Edge("x + 2")
    assert not hand.choice("measured").isEnabled()
    assert hand.popup.settings.hint.text() == CLEAR_FIRST
    hand.drag((1, 4), (1, 3.5), (1, 3))
    assert geo.item(hand.diagram, side) == Edge("x + 2")


def test_a_measure_with_the_keyboard(alone: Show) -> None:
    hand = alone()
    by_keys(hand, Made.FOOT)
    for place in KEYS[Made.FOOT]:
        hand.go(place)
        press(Key.Key_Return)
    assert isinstance(geo.item(hand.diagram, Ref(2)), Line)  # its line is selected
    buttons = hand.choice("measured").buttons
    for _ in range(60):
        if focused() is buttons[False]:
            break
        press(Key.Key_Tab)
    press(Key.Key_Right)
    line = geo.item(hand.diagram, Ref(2))
    assert isinstance(line, Line) and line.edge == Edge("3", measured=True)
    assert focused() is buttons[True]


def test_an_angle_is_measured(alone: Show) -> None:
    hand = alone()
    press(Key.Key_N)
    hand.click((0.6, 0.5))
    click(hand.choice("measured").buttons[True])
    made = hand.diagram.shapes[-1]
    assert isinstance(made, Angle) and made.label == "71.6°" and made.sign is Sign.ONE


def test_latex_and_back_changes_nothing(alone: Show) -> None:
    hand = alone()
    for kind in Made:
        by_mouse(hand, kind)
        hand.click(*MOUSE[kind][0])
    there = hand.diagram
    assert len(hand.rules) == 10  # the midpoint is used again
    click(hand.popup.latex_button)
    assert hand.popup.problem() == ""
    assert hand.area.zoom_in_button.y() == 14  # no tools beside the LaTeX to keep clear of
    text = hand.popup.latex.box.toPlainText()
    hand.popup.latex.box.setPlainText(text + "\n")  # read again, and not as it was written
    click(hand.popup.drawing_button)
    assert hand.diagram == there and hand.area.hasFocus()


@pytest.mark.parametrize("size", [(928, 568), (1080, 720)])
def test_a_small_window_has_everything(alone: Show, size: tuple[int, int]) -> None:
    hand = alone(size=size)
    by_mouse(hand, Made.MIDPOINT)
    hand.click((2.6, 0))
    area, tools = hand.area, hand.area.tools.geometry()
    assert area.rect().contains(tools)
    for zoom in (area.zoom_in_button, area.zoom_out_button, area.fit_button):
        assert area.rect().contains(zoom.geometry())
        assert not tools.intersects(zoom.geometry())
    settings = hand.popup.settings
    settings.scroller.ensureWidgetVisible(settings.free_button)
    button = settings.free_button
    inside = button.mapTo(settings.scroller, QPoint(button.width(), button.height()))
    assert inside.x() <= settings.scroller.width() and inside.y() <= settings.scroller.height()


def test_a_made_point_is_a_diamond_here(alone: Show) -> None:
    hand = alone()
    by_mouse(hand, Made.MIDPOINT)
    hand.click((2.6, 0))
    press(Key.Key_V, Key.Key_Escape)
    hand.popup.select(None)
    QTest.mouseMove(hand.area, QPoint(5, hand.area.height() - 5))
    picture: QImage = hand.area.grab().toImage()
    share = picture.devicePixelRatio()

    def lit(at: Spot, x: float, y: float) -> bool:
        point = hand.area.to_px(at)
        colour = picture.pixelColor(int((point.x() + x) * share), int((point.y() + y) * share))
        return colour.lightness() > 180

    assert lit((2, 0), 0, 4.5) and not lit((2, 0), 3.6, 3.6)
    assert lit((4, 0), 0, 3) and lit((4, 0), 2.4, 2.4)


def test_a_drag_does_not_stutter(alone: Show) -> None:
    """The largest diagram, with what follows the point that is dragged and its measures."""
    points = [Point(f"Q{i}", i % 8 - 4, i // 8 - 2, f"Q{i}") for i in range(20)]
    points += [
        Point(f"M{i}", 0, 0, f"M{i}", made=Rule(Made.MIDPOINT, ("Q0", f"Q{i + 1}")))
        for i in range(19)
    ]
    points += [
        Point(f"F{i}", 0, 0, f"F{i}", made=Rule(Made.FOOT, (f"M{i}", "Q0", "Q19")))
        for i in range(1, 18)
    ]
    shapes = [
        Line(f"M{i % 19}", f"Q{(i * 7) % 20}", Edge(measured=True)) for i in range(geo.MAX_SHAPES)
    ]
    hand = alone(Diagram(tuple(points), tuple(shapes)))
    start = hand.diagram.at("Q0")
    QTest.mousePress(hand.area, LEFT, Qt.KeyboardModifier.NoModifier, hand.px(start))
    times = []
    for i in range(1, 25):
        began = time.perf_counter()
        QTest.mouseMove(hand.area, hand.px((start[0] + i * 0.06, start[1] - i * 0.04)))
        hand.area.repaint()
        times.append(time.perf_counter() - began)
    QTest.mouseRelease(hand.area, LEFT, Qt.KeyboardModifier.NoModifier, hand.px((-2.5, -3)))
    assert hand.diagram.at("Q0") != start
    middle = sorted(times)[len(times) // 2]
    print(f"a move of the largest diagram: {middle * 1000:.1f} ms")
    assert middle < 0.1  # generous: other tests may be running beside it


def right_click(hand: Hand, at: Spot) -> None:
    QTest.mouseMove(hand.area, hand.px(at))
    QTest.mouseClick(
        hand.area, Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, hand.px(at)
    )


def test_the_drawing_says_each_step_and_a_right_click_goes_back(alone: Show) -> None:
    hand = alone()
    by_mouse(hand, Made.FOOT)
    hint = hand.area.hint
    QTest.mouseMove(hand.area, hand.px((3, 2.5)))
    hand.click((1, 3))
    assert hint.isVisible()
    assert hint.text() == "2 of 2: click the line  ·  Right-click to go back"
    right_click(hand, (2.6, 0.05))
    assert hint.text() == "1 of 2: click the point it starts from"
    assert not hand.area.pen.spots and hand.diagram == FIELD
    right_click(hand, (2.6, 0.05))  # nothing to take back: the tool stays
    assert hand.area.tool is Tool.CONSTRUCT and hand.area.hasFocus()
    hand.click((0, 0), (2.5, 1.5))
    assert hand.rules == [Rule(Made.FOOT, ("B", "C", "A"))]


def test_backspace_goes_back_and_deletes_nothing(alone: Show) -> None:
    hand = alone()
    by_keys(hand, Made.FOOT)
    for place in KEYS[Made.FOOT][:2]:
        hand.go(place)
        press(Key.Key_Return)
    assert "Backspace goes back" in hand.area.hint.text()
    press(Key.Key_Backspace)
    assert hand.area.hint.text().startswith("2 of 2: click the line")
    press(Key.Key_Backspace)
    assert hand.area.hint.text().startswith("1 of 2")
    assert hand.diagram == FIELD and hand.area.hasFocus()


def test_a_right_click_takes_back_one_corner_of_a_shape(alone: Show) -> None:
    hand = alone(Diagram())
    press(Key.Key_G)
    hand.click((0, 0), (2, 0), (2, 2))
    right_click(hand, (1, 1))
    assert [s.at for s in hand.area.pen.spots] == [(0, 0), (2, 0)]
    hand.click((1, 2), (0, 0))
    assert [p.at for p in hand.diagram.points] == [(0, 0), (2, 0), (1, 2)]


def test_an_empty_drawing_says_what_to_draw_first(alone: Show) -> None:
    hand = alone(Diagram())
    by_mouse(hand, Made.TANGENT)
    assert hand.area.hint.isVisible() and hand.area.hint.text() == "Draw a circle first"
    hand.click((1, 1))
    assert hand.diagram == Diagram() and hand.area.hint.text() == "Draw a circle first"
    press(Key.Key_C)
    assert not hand.area.hint.text().startswith("Draw a circle")

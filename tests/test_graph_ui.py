"""The graph sketcher (task 8.10) on its own, with real keys, clicks and wheel turns: the
lines, the plane, LaTeX, and where the focus ends up."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QInputMethodEvent, QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.graph import Graph, GraphLine, LineStyle, View
from notes_helper.core.graph_edit import Sketch
from notes_helper.core.graph_tikz import to_tikz
from notes_helper.ui.graph.lines import LineField, LineRow
from notes_helper.ui.graph.menus import NUMBER_ERROR, ORDER_ERROR, AxesMenu, LineLookMenu
from notes_helper.ui.graph.plane import PlaneView
from notes_helper.ui.graph.sketcher import GraphSketcher
from notes_helper.ui.theme import DARK, LIGHT

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
Key = Qt.Key


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


@pytest.fixture
def sketcher(qtbot: QtBot) -> GraphSketcher:
    widget = GraphSketcher()
    qtbot.addWidget(widget)
    widget.resize(1144, 604)
    widget.show()
    qtbot.waitExposed(widget)
    widget.activateWindow()
    qtbot.waitUntil(widget.isActiveWindow)
    widget.focus_start()
    return widget


def focused() -> QWidget:
    widget = QApplication.focusWidget()
    assert widget is not None
    return widget


def press(key: Qt.Key, mods: Qt.KeyboardModifier = NONE) -> None:
    QTest.keyClick(focused(), key, mods)


def type_in(text: str) -> None:
    QTest.keyClicks(focused(), text)


def texts(sketcher: GraphSketcher) -> list[str]:
    return [line.text for line in sketcher.graph.lines]


def row(sketcher: GraphSketcher, index: int) -> LineRow:
    return sketcher.lines.rows[index]


def on_line(sketcher: GraphSketcher, index: int) -> LineField:
    """The keyboard is in line ``index``."""
    field = row(sketcher, index).field
    assert focused() is field
    return field


def start(sketcher: GraphSketcher, *lines: GraphLine) -> None:
    sketcher.start(Sketch(Graph(lines)))
    sketcher.focus_start()


def ime(text: str, *, preedit: str = "") -> None:
    """What an input method such as Pinyin sends, instead of key presses."""
    event = QInputMethodEvent(preedit, [])
    event.setCommitString(text)
    QApplication.sendEvent(focused(), event)


# Lines


def test_typing_draws_and_enter_goes_on_to_the_next_line(sketcher: GraphSketcher) -> None:
    on_line(sketcher, 0)
    assert sketcher.lines.examples.isVisible()
    type_in("y = x^2")
    assert not sketcher.lines.examples.isVisible()
    assert sketcher.plane.graph.lines[0].text == "y = x^2"  # live, at every key
    press(Key.Key_Return)
    on_line(sketcher, 1)
    type_in("(1, 2)")
    assert texts(sketcher) == ["y = x^2", "(1, 2)"]
    assert [line.colour for line in sketcher.graph.lines] == ["blue", "green"]
    assert row(sketcher, 0).field.typeset() and not row(sketcher, 1).field.typeset()


def test_an_input_method_types_too_and_its_signs_are_read(sketcher: GraphSketcher) -> None:
    ime("", preedit="y")
    assert texts(sketcher) == []  # not said yet
    ime("ｙ＝（ｘ＋１）＾２")  # noqa: RUF001 (full-width signs)
    line = row(sketcher, 0)
    assert not line.read.error and sketcher.plane.graph.lines[0].text
    press(Key.Key_Return)
    on_line(sketcher, 1)


def test_an_error_shows_beside_its_line_and_the_rest_is_drawn(sketcher: GraphSketcher) -> None:
    type_in("y = x")
    press(Key.Key_Return)
    type_in("y = sqrt(x")
    first, second = row(sketcher, 0), row(sketcher, 1)
    assert second.error_label.isVisible() and "closing bracket" in second.error_label.text()
    assert not first.error_label.isVisible()
    type_in(")")
    assert not second.error_label.isVisible()


def test_a_letter_gets_a_slider_moved_by_mouse_and_keys(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = a x"), GraphLine("a = 1"))
    slider = row(sketcher, 1).slider
    assert slider.isVisible() and not row(sketcher, 0).slider.isVisible()
    QTest.mouseClick(slider, LEFT, NONE, QPoint(slider.width() - 8, 10))
    assert texts(sketcher)[1] == "a = 5" and focused() is slider
    press(Key.Key_Left)
    press(Key.Key_Left)
    assert texts(sketcher)[1] == "a = 4.8"
    press(Key.Key_Home)
    assert texts(sketcher)[1] == "a = -5"
    press(Key.Key_Z, CTRL)  # keys on one slider in a row are one step
    assert texts(sketcher)[1] == "a = 5" and focused() is slider


def test_dragging_a_slider_is_one_step(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = a x"), GraphLine("a = 1"))
    slider = row(sketcher, 1).slider
    QTest.mousePress(slider, LEFT, NONE, QPoint(round(slider.handle_x()), 10))
    for x in range(20, 100, 10):
        QTest.mouseMove(slider, QPoint(x, 10))
    QTest.mouseRelease(slider, LEFT, NONE, QPoint(100, 10))
    assert texts(sketcher)[1] != "a = 1"
    press(Key.Key_Z, CTRL)
    assert texts(sketcher)[1] == "a = 1"


def test_the_ends_of_a_slider_are_typed(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("a = 1"))
    high = row(sketcher, 0).high_field
    QTest.mouseDClick(high, LEFT)
    type_in("20")
    press(Key.Key_Return)
    assert sketcher.graph.lines[0].high == 20
    high.selectAll()
    type_in("nonsense(")
    press(Key.Key_Return)
    assert sketcher.graph.lines[0].high == 20 and high.text() == "20"


def test_moving_between_lines_and_taking_them_out(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = 1"), GraphLine("y = 2"), GraphLine("y = 3"))
    press(Key.Key_Down)
    press(Key.Key_Down)
    on_line(sketcher, 2)
    press(Key.Key_Down)
    on_line(sketcher, 2)  # the last one
    press(Key.Key_Up)
    field = on_line(sketcher, 1)
    field.selectAll()
    press(Key.Key_Backspace)
    press(Key.Key_Backspace)  # in an empty line: gone, and up
    assert texts(sketcher) == ["y = 1", "y = 3"]
    on_line(sketcher, 0)
    button = row(sketcher, 0).remove_button
    assert button.isVisible() and not row(sketcher, 1).remove_button.isVisible()
    QTest.mouseClick(button, LEFT)
    assert texts(sketcher) == ["y = 3"]
    on_line(sketcher, 0)
    QTest.mouseClick(row(sketcher, 0).remove_button, LEFT)
    assert texts(sketcher) == [] and len(sketcher.lines.rows) == 1  # one to type in
    on_line(sketcher, 0)


def test_add_line_does_not_pile_up_empty_lines(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = 1"))
    for _ in range(3):
        QTest.mouseClick(sketcher.lines.add_button, LEFT)
        on_line(sketcher, 1)
    assert len(sketcher.lines.rows) == 2


def test_undo_and_redo_with_keys_and_buttons(sketcher: GraphSketcher) -> None:
    type_in("y = x")
    press(Key.Key_Return)
    type_in("y = 2")
    press(Key.Key_Z, CTRL)
    assert texts(sketcher) == ["y = x"]
    press(Key.Key_Z, CTRL)  # the line itself goes: the cursor is in the one left
    on_line(sketcher, 0)
    press(Key.Key_Z, CTRL)
    assert texts(sketcher) == [] and not sketcher.undo_button.isEnabled()
    QTest.mouseClick(sketcher.redo_button, LEFT)
    assert texts(sketcher) == ["y = x"]
    press(Key.Key_Y, CTRL)
    press(Key.Key_Z, CTRL | SHIFT)
    assert texts(sketcher) == ["y = x", "y = 2"] and sketcher.isAncestorOf(focused())


def test_colour_line_style_and_hide(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = x"))
    key = row(sketcher, 0).key_button
    QTest.mouseClick(key, LEFT)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, LineLookMenu)
    QTest.mouseClick(menu.dots["red"], LEFT)
    QTest.mouseClick(menu.style_buttons[LineStyle.DASHED], LEFT)
    line = sketcher.graph.lines[0]
    assert (line.colour, line.style) == ("red", LineStyle.DASHED)
    QTest.keyClick(menu, Key.Key_Escape)
    qtbot.waitUntil(lambda: QApplication.focusWidget() is key)
    # And by keyboard only: Down to "Hide this line".
    press(Key.Key_Return)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, LineLookMenu) and menu.dots["red"].hasFocus()
    QTest.keyClick(menu, Key.Key_Down)
    assert menu.style_buttons[LineStyle.DASHED].hasFocus()
    QTest.keyClick(menu, Key.Key_Down)  # past the shade
    QTest.keyClick(menu, Key.Key_Down)
    QTest.keyClick(menu, Key.Key_Return)
    assert sketcher.graph.lines[0].hidden
    qtbot.waitUntil(lambda: QApplication.focusWidget() is key)
    press(Key.Key_Z, CTRL)
    assert not sketcher.graph.lines[0].hidden


def test_a_point_has_no_line_style(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("(1, 2)"))
    QTest.mouseClick(row(sketcher, 0).key_button, LEFT)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, LineLookMenu)
    assert not any(b.isVisible() for b in menu.style_buttons.values())  # until it has a line
    menu.close()


# The plane


def view(sketcher: GraphSketcher) -> View:
    return sketcher.session.graph.view


def tab_to_plane(sketcher: GraphSketcher) -> PlaneView:
    start(sketcher, GraphLine("y = x"))
    for _ in range(12):
        press(Key.Key_Tab)
        if focused() is sketcher.plane:
            break
    assert focused() is sketcher.plane and sketcher.plane.hint.isVisible()
    return sketcher.plane


def test_every_move_and_zoom_has_a_key(sketcher: GraphSketcher) -> None:
    plane = tab_to_plane(sketcher)
    first = plane.shown_view()
    press(Key.Key_Right)
    assert view(sketcher).x_min > first.x_min and view(sketcher).y_min == first.tidy().y_min
    press(Key.Key_Left)
    press(Key.Key_Up)
    assert view(sketcher).y_min > first.y_min
    press(Key.Key_Down)
    assert view(sketcher).y_min == pytest.approx(first.y_min, abs=0.02)
    press(Key.Key_Plus)
    smaller = view(sketcher).width
    assert smaller < first.width
    press(Key.Key_Minus)
    press(Key.Key_Minus)
    assert view(sketcher).width > first.width
    press(Key.Key_0)
    assert view(sketcher) == View() and focused() is plane
    assert not sketcher.session.can_undo  # looking around changes nothing


def test_the_wheel_zooms_where_the_pointer_is(sketcher: GraphSketcher) -> None:
    plane = sketcher.plane
    at = QPointF(plane.width() * 0.75, plane.height() * 0.25)

    def under() -> tuple[float, float]:
        shown = plane.shown_view()
        return shown.x_min + 0.75 * shown.width, shown.y_max - 0.25 * shown.height

    before, width = under(), plane.shown_view().width
    event = QWheelEvent(
        at, QPointF(plane.mapToGlobal(at.toPoint())), QPoint(), QPoint(0, 120),
        Qt.MouseButton.NoButton, NONE, Qt.ScrollPhase.NoScrollPhase, False,
    )  # fmt: skip
    QApplication.sendEvent(plane, event)
    assert plane.shown_view().width < width
    assert under() == pytest.approx(before, abs=0.05)


def test_a_drag_moves_the_plane_with_the_pointer(sketcher: GraphSketcher) -> None:
    plane = sketcher.plane
    shown = plane.shown_view()
    QTest.mousePress(plane, LEFT, NONE, QPoint(300, 300))
    QTest.mouseMove(plane, QPoint(400, 250))
    QTest.mouseRelease(plane, LEFT, NONE, QPoint(400, 250))
    moved = plane.shown_view()
    unit = shown.width / plane.width()
    assert moved.x_min == pytest.approx(shown.x_min - 100 * unit, abs=0.05)
    assert moved.y_min == pytest.approx(shown.y_min - 50 * unit, abs=0.05)
    assert focused() is plane and not plane.hint.isVisible()


def test_the_buttons_on_the_plane(sketcher: GraphSketcher) -> None:
    plane = sketcher.plane
    width = plane.shown_view().width
    QTest.mouseClick(plane.zoom_in_button, LEFT)
    assert plane.shown_view().width < width
    QTest.mouseClick(plane.zoom_out_button, LEFT)
    QTest.mouseClick(plane.zoom_out_button, LEFT)
    assert plane.shown_view().width > width
    QTest.mouseClick(plane.start_button, LEFT)
    assert view(sketcher) == View()
    plane.zoom_in_button.setFocus()
    press(Key.Key_Return)  # Enter presses a button, as Space does
    assert plane.shown_view().width < width


def test_axes_and_grid(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = x"))
    button = sketcher.plane.axes_button
    QTest.mouseClick(button, LEFT)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, AxesMenu) and focused() is menu.ends[0]
    type_in("0")  # what was there is selected
    press(Key.Key_Tab)
    type_in("2pi")
    assert view(sketcher).x_min == 0 and view(sketcher).x_max == pytest.approx(6.2832, abs=0.001)
    type_in("+")
    assert menu.error_label.text() == NUMBER_ERROR
    menu.ends[1].selectAll()
    type_in("-4")
    assert menu.error_label.text() == ORDER_ERROR and view(sketcher).x_min == 0
    menu.ends[1].selectAll()
    type_in("10")
    assert not menu.error_label.isVisible() and view(sketcher).x_max == 10
    menu.x_label_edit.setFocus()
    menu.x_label_edit.selectAll()
    type_in("time (s)")
    QTest.mouseClick(menu.grid_check, LEFT, NONE, QPoint(12, menu.grid_check.height() // 2))
    assert sketcher.graph.x_label == "time (s)" and not sketcher.graph.grid
    press(Key.Key_Escape)
    qtbot.waitUntil(lambda: QApplication.focusWidget() is button)
    QTest.mouseClick(sketcher.undo_button, LEFT)
    assert sketcher.graph.grid or sketcher.graph.x_label != "time (s)"


# LaTeX


def test_the_same_graph_as_latex_and_back(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = a x^2"), GraphLine("a = 2"))
    before = sketcher.graph
    QTest.mouseClick(sketcher.latex_button, LEFT)
    assert sketcher.in_latex and focused() is sketcher.latex.box
    assert sketcher.latex.text == to_tikz(before)
    QTest.mouseClick(sketcher.lines_button, LEFT)
    assert not sketcher.in_latex and sketcher.graph == before
    on_line(sketcher, 0)


def test_latex_typed_is_drawn_and_what_is_not_supported_says_so(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = x"))
    sketcher.set_latex(True)
    box = sketcher.latex.box
    box.go_to_line(sketcher.latex.text.splitlines().index("]") + 1)
    press(Key.Key_Return)
    QTest.keyClicks(box, r"\addplot[red] {x^2};")
    assert texts(sketcher) == ["y = x^2", "y = x"] and not sketcher.problem()
    press(Key.Key_Return)
    QTest.keyClicks(box, r"\addplot3 {x*y};")
    assert "is not supported" in sketcher.latex.problem.text_label.text()
    assert "3D" in sketcher.problem() and texts(sketcher) == ["y = x^2", "y = x"]
    # Lines cannot show it: the switch stays, with the cursor on the line to change.
    QTest.mouseClick(sketcher.lines_button, LEFT)
    assert sketcher.in_latex and sketcher.latex_button.isChecked()
    assert focused() is box and r"\addplot3" in box.textCursor().block().text()
    for _ in range(20):
        press(Key.Key_Z, CTRL)
        if not sketcher.problem():
            break
    assert not sketcher.problem()
    QTest.mouseClick(sketcher.lines_button, LEFT)
    assert not sketcher.in_latex
    press(Key.Key_Z, CTRL)  # what was typed there is one step here
    assert texts(sketcher) == ["y = x"]


def test_moving_the_plane_changes_the_limits_in_the_latex(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = x"))
    sketcher.set_latex(True)
    sketcher.latex.box.appendPlainText("% mine")
    QTest.mouseClick(sketcher.plane.zoom_in_button, LEFT)
    assert "% mine" in sketcher.latex.text and "xmin=-8," not in sketcher.latex.text
    assert sketcher.session.graph.view.width < 16


def test_a_theme_change_leaves_the_lines_alone(sketcher: GraphSketcher) -> None:
    """Qt reports new colours in the code box as an edit: it must not be read back."""
    start(sketcher, GraphLine("y = a x"), GraphLine("a = 2"))
    before = sketcher.graph
    sketcher.set_latex(True)
    sketcher.set_latex(False)
    app = QApplication.instance()
    assert isinstance(app, QApplication)
    apply_theme(app, LIGHT)
    QTest.qWait(50)
    assert sketcher.graph == before and not sketcher.session.can_undo


def test_unfinished_latex_is_kept_as_a_draft(sketcher: GraphSketcher) -> None:
    sketcher.set_latex(True)
    QTest.keyClicks(sketcher.latex.box, r"\addplot {")
    draft = sketcher.draft()
    assert draft is not None and r"\addplot {" in draft
    sketcher.start(Sketch(sketcher.graph), draft)
    assert sketcher.in_latex and sketcher.latex.text == draft and sketcher.problem()

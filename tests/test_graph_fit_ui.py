"""The line of best fit, pasted columns and the normal curve in the graph sketcher (task
9.24) with real clicks and keys, how they are painted, and that they go along into a note, a
copy and the PDF."""

from __future__ import annotations

import platform
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QAction, QColor, QContextMenuEvent, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core import clipboard
from notes_helper.core.graph import (
    MAX_LINES,
    FitLabel,
    Graph,
    GraphLine,
    LineStyle,
    Shade,
    ShadeValue,
    View,
    read_graph,
)
from notes_helper.core.graph_edit import Sketch
from notes_helper.core.graph_fit import text
from notes_helper.core.model import NodeType
from notes_helper.core.theme_styles import (
    HIGH_CONTRAST_DARK,
    HIGH_CONTRAST_LIGHT,
    AccentName,
    StyleName,
)
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui.graph.lines import LineRow
from notes_helper.ui.graph.menus import FIT_LINE, NO_FIT, DistributionMenu, LineLookMenu
from notes_helper.ui.graph.painter import GraphLook, fit_place, fit_rows, paint_graph
from notes_helper.ui.graph.sketcher import GraphSketcher
from notes_helper.ui.reader.pdf_export import PdfLook, paper_tokens, write_pdf
from notes_helper.ui.text_formats import load_maths_fonts, math_font_file
from notes_helper.ui.theme import DARK, LIGHT, ThemeTokens
from pdf_builder import open_pdf

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
NONE = Qt.KeyboardModifier.NoModifier
Key = Qt.Key
RGB = ("red", "green", "blue")
R2, EQUATION = FitLabel.R_SQUARED, FitLabel.EQUATION
LAB = "(1, 2.3), (2, 3.6), (3, 6.4), (4, 7.7), (5, 10.4), (6, 11.8), (7, 14.3), (8, 15.6)"
SHEET = "Load (N)\tStretch (mm)\r\n1\t2.3\r\n2\t3.6\r\n4\tn/a\r\n5\t10.4\r\n"


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


@pytest.fixture
def sketcher(qtbot: QtBot) -> GraphSketcher:
    widget = GraphSketcher()
    qtbot.addWidget(widget)
    widget.resize(1144, 640)
    widget.show()
    qtbot.waitExposed(widget)
    widget.activateWindow()
    qtbot.waitUntil(widget.isActiveWindow)
    return widget


def start(sketcher: GraphSketcher, *lines: GraphLine) -> None:
    sketcher.start(Sketch(Graph(lines)))
    sketcher.focus_start()


def row(sketcher: GraphSketcher, index: int = 0) -> LineRow:
    return sketcher.lines.rows[index]


def focused() -> QWidget:
    widget = QApplication.focusWidget()
    assert widget is not None
    return widget


def press(key: Qt.Key, mods: Qt.KeyboardModifier = NONE) -> None:
    QTest.keyClick(focused(), key, mods)


def click(widget: QWidget) -> None:
    assert widget.isVisible()
    QTest.mouseClick(widget, LEFT)


def open_menu(sketcher: GraphSketcher, index: int = 0) -> LineLookMenu:
    click(row(sketcher, index).key_button)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, LineLookMenu)
    return menu


def paste(sketcher: GraphSketcher, source: str) -> None:
    QApplication.clipboard().setText(source)
    assert sketcher.isAncestorOf(focused())
    press(Key.Key_V, CTRL)


# The menu


def test_best_fit_by_mouse(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine(LAB))
    assert not row(sketcher).fit_label.isVisible()
    menu = open_menu(sketcher)
    assert menu.fit_buttons[NO_FIT].isChecked()
    assert not menu.style_buttons[LineStyle.SOLID].isVisible()  # there is no line yet
    click(menu.fit_buttons[FIT_LINE])
    assert sketcher.graph.lines[0].fit is R2 and menu.label_buttons[R2].isChecked()
    assert row(sketcher).fit_label.isVisible() and "1.97" in row(sketcher).fit_label.text()
    click(menu.style_buttons[LineStyle.DASHED])
    click(menu.label_buttons[EQUATION])
    click(menu.label_buttons[EQUATION])  # pressed again it stays chosen
    assert menu.label_buttons[EQUATION].isChecked()
    assert sketcher.graph.lines[0] == GraphLine(LAB, style=LineStyle.DASHED, fit=EQUATION)
    QTest.keyClick(menu, Key.Key_Escape)
    key = row(sketcher).key_button
    qtbot.waitUntil(lambda: QApplication.focusWidget() is key)
    assert "dashed line of best fit" in key.accessibleName()
    for wanted in (R2, R2, None):  # one step each: the label, the style, the line
        press(Key.Key_Z, CTRL)
        assert sketcher.graph.lines[0].fit is wanted
    assert sketcher.graph.lines[0] == GraphLine(LAB)


@pytest.mark.usefixtures("tab_reaches_buttons")
def test_best_fit_by_keyboard(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("(0, 1), (1, 3)"))
    press(Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    key = row(sketcher).key_button
    assert focused() is key
    press(Key.Key_Space)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, LineLookMenu)
    QTest.keyClick(menu, Key.Key_Down)
    assert menu.fit_buttons[NO_FIT].hasFocus()
    QTest.keyClick(menu, Key.Key_Right)
    QTest.keyClick(menu, Key.Key_Return)
    assert sketcher.graph.lines[0].fit is R2
    QTest.keyClick(menu, Key.Key_Down)
    assert menu.style_buttons[LineStyle.SOLID].hasFocus()
    QTest.keyClick(menu, Key.Key_Tab)
    assert menu.label_buttons[R2].hasFocus()
    QTest.keyClick(menu, Key.Key_Left)
    QTest.keyClick(menu, Key.Key_Left)
    QTest.keyClick(menu, Key.Key_Space)
    assert sketcher.graph.lines[0].fit is FitLabel.NONE
    QTest.keyClick(menu, Key.Key_Down)
    assert menu.hide_button.hasFocus()
    QTest.keyClick(menu, Key.Key_Return)
    qtbot.waitUntil(lambda: QApplication.focusWidget() is key)
    assert sketcher.graph.lines[0].hidden and not row(sketcher).fit_label.isVisible()


def test_a_curve_has_no_best_fit_to_choose(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = x"))
    menu = open_menu(sketcher)
    assert not menu.fit_buttons and menu.style_buttons[LineStyle.SOLID].isVisible()
    menu.close()


def test_the_row_says_why_there_is_no_line(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("(1, 2)", fit=R2))
    line = row(sketcher)
    assert "two or more points" in line.note_label.text() and not line.fit_label.isVisible()
    line.field.end(False)
    QTest.keyClicks(line.field, ", (2, 4)")
    assert not line.note_label.isVisible() and line.fit_label.isVisible()


def test_how_many_points_there_are_makes_room_for_the_remove_button(
    sketcher: GraphSketcher,
) -> None:
    start(sketcher, GraphLine("y = x"), GraphLine(LAB))
    line = row(sketcher, 1)
    assert line.count_label.isVisible() and line.count_label.text() == "8 points"
    click(line.field)
    assert not line.count_label.isVisible() and line.remove_button.isVisible()


# Pasting


def _context_event(widget: QWidget) -> QContextMenuEvent:
    middle = widget.rect().center()
    return QContextMenuEvent(
        QContextMenuEvent.Reason.Mouse, middle, widget.mapToGlobal(middle), NONE
    )


def test_pasted_columns_are_points_in_one_step(sketcher: GraphSketcher) -> None:
    start(sketcher)
    paste(sketcher, SHEET)
    line = row(sketcher)
    assert sketcher.graph.lines == (GraphLine("(1, 2.3), (2, 3.6), (5, 10.4)"),)
    assert focused() is line.field and sketcher.graph.view != View()
    said = line.note_label.text().replace("\u00a0", " ")
    assert line.note_label.isVisible() and said.endswith("2 rows left out: “Load (N)”, “n/a”")
    press(Key.Key_Z, CTRL)
    assert sketcher.graph == Graph() and not row(sketcher).note_label.isVisible()
    assert focused() is row(sketcher).field


def test_what_was_left_out_is_said_until_something_else_is_done(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = x"))
    paste(sketcher, SHEET)
    assert focused() is row(sketcher, 1).field  # a new line below
    assert row(sketcher, 1).note_label.isVisible()
    QTest.keyClicks(focused(), ", (6, 6)")
    assert not row(sketcher, 1).note_label.isVisible()
    assert len(read_graph(sketcher.graph).lines[1].points) == 4


def test_a_long_line_is_not_cut(sketcher: GraphSketcher) -> None:
    start(sketcher)
    paste(sketcher, "".join(f"{i}.123456\t{i}.654321\n" for i in range(200)))
    assert len(read_graph(sketcher.graph).lines[0].points) == 200
    assert row(sketcher).field.text() == sketcher.graph.lines[0].text


def test_other_text_is_pasted_as_it_is(sketcher: GraphSketcher) -> None:
    start(sketcher)
    paste(sketcher, "y = x^2")
    assert sketcher.graph.lines[0].text == "y = x^2"


def test_paste_in_the_right_click_menu(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    start(sketcher)
    QApplication.clipboard().setText(SHEET)
    field = row(sketcher).field
    QApplication.sendEvent(field, _context_event(field))
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, QMenu)
    action = menu.findChild(QAction, "edit-paste")
    assert isinstance(action, QAction)
    QTest.mouseClick(menu, LEFT, NONE, menu.actionGeometry(action).center())
    # No line at all until it is pasted, which a slow Mac does a moment later
    qtbot.waitUntil(lambda: [len(x.points) for x in read_graph(sketcher.graph).lines[:1]] == [3])
    qtbot.waitUntil(lambda: QApplication.focusWidget() is row(sketcher).field)


# The normal curve


def test_add_normal_curve_by_mouse(sketcher: GraphSketcher) -> None:
    start(sketcher)
    click(sketcher.lines.distribution_button)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, DistributionMenu)
    click(menu.buttons[0])
    assert [one.text for one in sketcher.graph.lines] == ["y = normal(m, s)", "m = 0", "s = 1"]
    assert focused() is row(sketcher).field and sketcher.graph.view.y_max < 1
    press(Key.Key_Z, CTRL)
    assert sketcher.graph == Graph()  # with its sliders and its view, one step
    assert focused() is row(sketcher).field


def test_add_normal_curve_by_keyboard_and_move_its_sliders(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = x"))
    sketcher.lines.add_button.setFocus(Qt.FocusReason.TabFocusReason)
    press(Key.Key_Tab)
    assert focused() is sketcher.lines.distribution_button
    press(Key.Key_Return)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, DistributionMenu)
    QTest.keyClick(menu, Key.Key_Return)
    assert focused() is row(sketcher, 1).field
    slider = row(sketcher, 3).slider
    slider.setFocus(Qt.FocusReason.TabFocusReason)
    press(Key.Key_Home)
    assert sketcher.graph.lines[3].text == "s = 0.1"  # the slider never comes to 0
    assert not row(sketcher, 1).note_label.isVisible()
    field = row(sketcher, 3).field
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, "s = 0")
    assert "must be above 0" in row(sketcher, 1).note_label.text()


def test_a_full_graph_takes_no_more(sketcher: GraphSketcher) -> None:
    start(sketcher, *[GraphLine("y = x")] * (MAX_LINES - 2))
    assert sketcher.lines.add_button.isEnabled()
    assert not sketcher.lines.distribution_button.isEnabled()


def test_lines_latex_lines(sketcher: GraphSketcher) -> None:
    lines = (
        GraphLine(LAB, "green", LineStyle.DOTTED, fit=EQUATION),
        GraphLine("y = normal(m, s) {-1 < x < 1}", shade=Shade(None, ShadeValue.AREA)),
        GraphLine("m = 0"),
        GraphLine("s = 1", low=0.1),
    )
    start(sketcher, *lines)
    click(sketcher.latex_button)
    assert "best fit" in sketcher.latex.text and not sketcher.problem()
    QTest.keyClicks(sketcher.latex.box, " ")  # read again, not just kept
    click(sketcher.lines_button)
    assert not sketcher.in_latex and sketcher.graph.lines == lines


# Painting


def painted(graph: Graph, tokens: ThemeTokens) -> QImage:
    image = QImage(640, 480, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    paint_graph(painter, QRectF(0, 0, 640, 480), graph, GraphLook.of(tokens), border=False)
    painter.end()
    return image


@pytest.mark.parametrize("tokens", [DARK, LIGHT, HIGH_CONTRAST_DARK, HIGH_CONTRAST_LIGHT])
def test_the_line_and_its_label_show(tokens: ThemeTokens) -> None:
    line = GraphLine("(-3, -2), (3, 4)", "red")
    without = painted(Graph((line,)), tokens)
    bare = painted(Graph((GraphLine(line.text, "red", fit=FitLabel.NONE),)), tokens)
    full = painted(Graph((GraphLine(line.text, "red", fit=R2),)), tokens)
    at = QPoint(320, 200)  # (0, 1): 40 px to a unit
    for image in (bare, full):
        here, wanted = image.pixelColor(at), QColor(tokens.note_red)
        assert all(abs(getattr(here, c)() - getattr(wanted, c)()) <= 8 for c in RGB)
    assert without.pixelColor(at) != bare.pixelColor(at)
    assert bare != full  # the label


def test_what_the_label_says() -> None:
    def rows(fit: FitLabel | None) -> list[str]:
        graph = Graph((GraphLine("(0, 1), (1, 3)", fit=fit),))
        return [text(one) for one in fit_rows(graph, read_graph(graph), 0)]

    assert rows(R2) == ["y = 2x + 1", "r² = 1"]
    assert rows(EQUATION) == ["y = 2x + 1"]
    assert rows(FitLabel.NONE) == rows(None) == []


@pytest.mark.parametrize(
    "ends", [((0, 600), (800, 0)), ((0, 0), (800, 600)), ((0, 300), (800, 300))]
)
def test_the_label_is_clear_of_the_line_the_points_and_other_labels(
    ends: tuple[tuple[float, float], tuple[float, float]],
) -> None:
    left, right = QPointF(*ends[0]), QPointF(*ends[1])
    room, size = QRectF(6, 6, 788, 588), QSizeF(150, 54)
    first = fit_place((left, right), size, room, [], [])
    crowd = [first.center(), first.topLeft()]
    other = fit_place((left, right), size, room, crowd, [])
    last = fit_place((left, right), size, room, crowd, [other])
    for box in (first, other, last):
        assert room.contains(box)
        slope = (right.y() - left.y()) / 800
        corners = (box.topLeft(), box.topRight(), box.bottomLeft(), box.bottomRight())
        sides = {c.y() > left.y() + slope * c.x() for c in corners}
        assert len(sides) == 1  # all of it on one side of the line
    assert not any(other.contains(p) or last.contains(p) for p in crowd)
    assert not last.intersects(other)


def test_a_slider_moves_the_line_without_a_stutter(sketcher: GraphSketcher) -> None:
    """The heavy case: 200 points and their line, with one of them on a slider."""
    many = ", ".join(f"({i / 20 - 5}, {(i * 7 % 11) / 4})" for i in range(199))
    start(sketcher, GraphLine(f"(6, a), {many}", fit=R2), GraphLine("a = 1"))
    slider = row(sketcher, 1).slider
    QTest.mousePress(slider, LEFT, NONE, QPoint(round(slider.handle_x()), 10))
    times: list[float] = []
    for x in range(60, 220, 4):
        begun = time.perf_counter()
        QTest.mouseMove(slider, QPoint(x, 10))
        sketcher.plane.repaint()
        times.append(time.perf_counter() - begun)
    QTest.mouseRelease(slider, LEFT, NONE, QPoint(220, 10))
    typical = sorted(times)[len(times) // 2]
    print(f"a step of the slider: {typical * 1000:.1f} ms, the longest {max(times) * 1000:.1f}")
    # GitHub's Intel Mac is slow, and has taken 53 ms (task 9.20).
    slow = sys.platform == "darwin" and platform.machine() == "x86_64"
    assert typical < (0.1 if slow else 0.05)


# In a note, a copy and the PDF


def test_in_a_note_a_copy_and_the_pdf(qapp: QApplication, tmp_path: Path) -> None:
    lines = (GraphLine(LAB, fit=R2), GraphLine("y = 40normal(5, 1.5)", "red"))
    graph = Graph(lines, View(-1.4, 10.4, -2.2, 18.5))
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Physics").id, "Springs").id
    repo.add_node(note, NodeType.IMAGE, "", graph=graph.to_json())
    forest = repo.load_tree(note)
    assert Graph.from_json(forest[0].node.graph or "") == graph
    copied = clipboard.copy_rows(Tree.from_forest(forest), [forest[0].node.id], lambda _: None)
    assert copied is not None
    assert Graph.from_json(copied.nodes[0].graph or "") == graph
    assert "8 points, best fit y = 1.97x + 0.1464" in clipboard.plain_text(copied)
    load_maths_fonts()
    tokens = paper_tokens(StyleName.DEFAULT, AccentName.OWN)
    look = PdfLook(tokens=tokens, family="Arial", math_font=math_font_file())
    write_pdf(forest, tmp_path, tmp_path / "n.pdf", look)
    with open_pdf(tmp_path / "n.pdf") as document:
        found = document[0].get_textpage().get_text_range()
        image = document[0].render(scale=2).to_pil().convert("RGB")
    assert "1.97" in found and "0.9944" in found
    colours = {colour: n for n, colour in image.getcolors(1 << 24)}
    for name in ("note_blue", "note_red"):  # the line, and the normal curve
        own = QColor(str(getattr(tokens, name)))
        assert colours.get((own.red(), own.green(), own.blue()), 0) > 500

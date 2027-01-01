"""Distributions and curves of best fit in the graph sketcher (task 10.4) with real clicks and
keys, how they are painted, and that they go along into a note and the PDF."""

from __future__ import annotations

import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.graph import (
    FitCurve,
    FitLabel,
    Graph,
    GraphLine,
    LineStyle,
    View,
    read_graph,
)
from notes_helper.core.graph_chance import PRESETS
from notes_helper.core.graph_edit import Sketch
from notes_helper.core.model import NodeType
from notes_helper.core.theme_styles import (
    HIGH_CONTRAST_DARK,
    HIGH_CONTRAST_LIGHT,
    AccentName,
    StyleName,
)
from notes_helper.db import Repository, connect
from notes_helper.ui.graph.lines import LineRow
from notes_helper.ui.graph.menus import (
    FIT_EXPONENTIAL,
    FIT_LINE,
    FIT_QUADRATIC,
    NO_FIT,
    DistributionMenu,
    LineLookMenu,
)
from notes_helper.ui.graph.painter import GraphLook, chance_place, paint_graph
from notes_helper.ui.graph.sketcher import GraphSketcher
from notes_helper.ui.reader.pdf_export import PdfLook, paper_tokens, write_pdf
from notes_helper.ui.text_formats import load_maths_fonts, math_font_file
from notes_helper.ui.theme import DARK, LIGHT, ThemeTokens
from pdf_builder import open_pdf

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
NONE = Qt.KeyboardModifier.NoModifier
Key = Qt.Key
R2 = FitLabel.R_SQUARED
QUADRATIC, EXPONENTIAL = FitCurve.QUADRATIC, FitCurve.EXPONENTIAL
BALL = "(0, 1.1), (0.5, 5.9), (1, 8.3), (1.5, 8.2), (2, 5.5), (2.5, 0.6)"
PART = "y = binomial(10, 0.5) {4 <= x <= 6}"
VIEW = View(-1, 11, -0.03, 0.29)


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


def look_menu(sketcher: GraphSketcher, index: int = 0) -> LineLookMenu:
    click(row(sketcher, index).key_button)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, LineLookMenu)
    return menu


def the_list() -> DistributionMenu:
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, DistributionMenu)
    return menu


# Adding one


@pytest.mark.parametrize("which", range(len(PRESETS)), ids=[one.title for one in PRESETS])
def test_add_each_by_mouse(sketcher: GraphSketcher, which: int) -> None:
    start(sketcher, GraphLine("y = x"))
    before = sketcher.graph
    button = sketcher.lines.distribution_button
    click(button)
    menu = the_list()
    assert button.property("open") == "true"
    click(menu.buttons[which])
    preset = PRESETS[which]
    assert sketcher.graph.lines[1].text == f"y = {preset.sample()}"
    assert len(sketcher.graph.lines) == 2 + len(preset.sliders)
    assert sketcher.graph.view.y_max < 1 and button.property("open") == "false"
    assert focused() is row(sketcher, 1).field
    press(Key.Key_Z, CTRL)
    assert sketcher.graph == before  # with its sliders and its view, one step


@pytest.mark.usefixtures("tab_reaches_buttons")
@pytest.mark.parametrize("which", range(len(PRESETS)), ids=[one.title for one in PRESETS])
def test_add_each_by_keyboard(sketcher: GraphSketcher, which: int) -> None:
    start(sketcher, GraphLine("y = x"))
    sketcher.lines.add_button.setFocus(Qt.FocusReason.TabFocusReason)
    press(Key.Key_Tab)
    assert focused() is sketcher.lines.distribution_button
    press(Key.Key_Return)
    menu = the_list()
    assert menu.buttons[0].hasFocus()
    for _ in range(which):
        QTest.keyClick(menu, Key.Key_Down)
    assert menu.buttons[which].hasFocus()
    QTest.keyClick(menu, Key.Key_Return)
    assert sketcher.graph.lines[1].text == f"y = {PRESETS[which].sample()}"
    assert focused() is row(sketcher, 1).field


def test_the_list_closes_with_nothing_added(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = x"))
    button = sketcher.lines.distribution_button
    click(button)
    menu = the_list()
    QTest.keyClick(menu, Key.Key_Up)
    assert menu.buttons[-1].hasFocus()  # round from the first to the last
    QTest.keyClick(menu, Key.Key_Escape)
    qtbot.waitUntil(lambda: QApplication.focusWidget() is button)
    assert len(sketcher.graph.lines) == 1 and button.property("open") == "false"


def test_a_slider_moves_its_bars_in_whole_steps(sketcher: GraphSketcher) -> None:
    start(sketcher)
    click(sketcher.lines.distribution_button)
    click(the_list().buttons[1])
    slider = row(sketcher, 1).slider
    slider.setFocus(Qt.FocusReason.TabFocusReason)
    press(Key.Key_Right)
    assert sketcher.graph.lines[1].text == "n = 11"
    press(Key.Key_Home)
    assert sketcher.graph.lines[1].text == "n = 1"
    assert not row(sketcher).note_label.isVisible()


# A part


def test_the_probability_shows_as_it_is_typed(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = binomial(10, 0.5)"))
    line = row(sketcher)
    assert not line.fit_label.isVisible() and "bars" in line.key_button.accessibleName()
    line.field.setFocus()
    press(Key.Key_End)
    QTest.keyClicks(line.field, " {4 <= x <= 6}")
    assert line.fit_label.isVisible() and "0.65625" in line.fit_label.text()
    menu = look_menu(sketcher)
    assert not menu.shade_buttons and not menu.style_buttons  # bars have no dashes
    click(menu.number_buttons[False])
    assert not sketcher.graph.lines[0].number and not line.fit_label.isVisible()
    click(menu.number_buttons[True])
    assert sketcher.graph.lines[0].number and line.fit_label.isVisible()
    QTest.keyClick(menu, Key.Key_Escape)


def test_the_menu_of_a_curve_by_keyboard(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = tdist(5) {x >= 2}"))
    menu = look_menu(sketcher)
    QTest.keyClick(menu, Key.Key_Down)
    assert menu.style_buttons[LineStyle.SOLID].hasFocus() and not menu.shade_buttons
    QTest.keyClick(menu, Key.Key_Down)
    assert menu.number_buttons[True].hasFocus()
    QTest.keyClick(menu, Key.Key_Left)
    QTest.keyClick(menu, Key.Key_Space)
    assert not sketcher.graph.lines[0].number
    QTest.keyClick(menu, Key.Key_Escape)
    key = row(sketcher).key_button
    qtbot.waitUntil(lambda: QApplication.focusWidget() is key)
    press(Key.Key_Z, CTRL)
    assert sketcher.graph.lines[0].number


def test_without_a_part_there_is_no_label_to_choose(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = tdist(5)"), GraphLine("y = 2tdist(5)"))
    menu = look_menu(sketcher)
    assert not menu.number_buttons and not menu.shade_buttons
    menu.close()
    menu = look_menu(sketcher, 1)
    assert not menu.number_buttons and menu.shade_buttons  # a curve like any other
    menu.close()


def test_the_row_says_why_it_is_not_drawn(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = binomial(n, 0.5)"), GraphLine("n = 2.5"))
    assert "whole number from 1 to 1000" in row(sketcher).note_label.text()


# Best fit


def test_a_curve_of_best_fit_by_mouse(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine(BALL))
    menu = look_menu(sketcher)
    click(menu.fit_buttons[FIT_QUADRATIC])
    assert sketcher.graph.lines[0] == GraphLine(BALL, fit=R2, fit_curve=QUADRATIC)
    assert "4.921" in row(sketcher).fit_label.text() and "0.9998" in row(sketcher).fit_label.text()
    click(menu.label_buttons[FitLabel.EQUATION])
    click(menu.fit_buttons[FIT_EXPONENTIAL])
    line = GraphLine(BALL, fit=FitLabel.EQUATION, fit_curve=EXPONENTIAL)
    assert sketcher.graph.lines[0] == line  # the label stays as chosen
    assert "<sup>" in row(sketcher).fit_label.text()
    QTest.keyClick(menu, Key.Key_Escape)
    key = row(sketcher).key_button
    qtbot.waitUntil(lambda: QApplication.focusWidget() is key)
    assert "exponential of best fit" in key.accessibleName()
    press(Key.Key_Z, CTRL)
    assert sketcher.graph.lines[0].fit_curve is QUADRATIC
    menu = look_menu(sketcher)
    click(menu.fit_buttons[NO_FIT])
    assert sketcher.graph.lines[0] == GraphLine(BALL)
    menu.close()


def test_a_curve_of_best_fit_by_keyboard(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("(0, 1), (1, 3)"))
    menu = look_menu(sketcher)
    QTest.keyClick(menu, Key.Key_Down)
    for name in (FIT_LINE, FIT_QUADRATIC):
        QTest.keyClick(menu, Key.Key_Right)
        assert menu.fit_buttons[name].hasFocus()
    QTest.keyClick(menu, Key.Key_Return)
    assert sketcher.graph.lines[0].fit_curve is QUADRATIC
    assert "three or more points" in row(sketcher).note_label.text()
    QTest.keyClick(menu, Key.Key_Right)
    QTest.keyClick(menu, Key.Key_Return)
    assert sketcher.graph.lines[0].fit_curve is EXPONENTIAL
    assert row(sketcher).fit_label.isVisible()
    QTest.keyClick(menu, Key.Key_Escape)


def test_lines_latex_lines(sketcher: GraphSketcher) -> None:
    lines = (
        GraphLine(PART, "green"),
        GraphLine("y = tdist(v) {x >= 2}", "red", LineStyle.DASHED, number=False),
        GraphLine("v = 5", low=1, high=100),
        GraphLine(BALL, fit=R2, fit_curve=QUADRATIC),
    )
    start(sketcher, *lines)
    click(sketcher.latex_button)
    assert "distribution" in sketcher.latex.text and not sketcher.problem()
    QTest.keyClicks(sketcher.latex.box, " ")  # read again, not just kept
    click(sketcher.lines_button)
    assert not sketcher.in_latex and sketcher.graph.lines == lines


# Painting


def painted(graph: Graph, tokens: ThemeTokens = DARK) -> QImage:
    image = QImage(960, 640, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    paint_graph(painter, QRectF(0, 0, 960, 640), graph, GraphLook.of(tokens), border=False)
    painter.end()
    return image


def colour(image: QImage, x: float, y: float) -> tuple[int, int, int]:
    """At a place of ``VIEW``, in ``image``."""
    view = VIEW.fitted(image.width(), image.height())
    across = (x - view.x_min) / view.width * image.width()
    down = (view.y_max - y) / view.height * image.height()
    found = image.pixelColor(round(across), round(down))
    return found.red(), found.green(), found.blue()


@pytest.mark.parametrize("tokens", [DARK, LIGHT, HIGH_CONTRAST_DARK, HIGH_CONTRAST_LIGHT])
def test_the_part_stands_out_from_the_other_bars(tokens: ThemeTokens) -> None:
    image = painted(Graph((GraphLine(PART),), VIEW), tokens)
    ground = QColor(GraphLook.of(tokens).ground)
    empty = (ground.red(), ground.green(), ground.blue())

    def far(one: tuple[int, int, int]) -> int:
        return sum(abs(a - b) for a, b in zip(one, empty, strict=True))

    chosen, other = colour(image, 5.2, 0.13), colour(image, 7.2, 0.05)
    gap = colour(image, 5.5, 0.13)
    assert far(chosen) > 3 * max(far(other), 1) and far(other) > far(gap)
    whole = colour(painted(Graph((GraphLine("y = binomial(10, 0.5)"),), VIEW), tokens), 5.2, 0.13)
    assert far(chosen) > far(whole) > far(other)


def test_the_label_can_be_off() -> None:
    on = painted(Graph((GraphLine(PART),), VIEW))
    off = painted(Graph((GraphLine(PART, number=False),), VIEW))
    assert on != off


@pytest.mark.parametrize("centre", [20.0, 300.0, 590.0])
def test_the_label_is_clear_of_the_bars_and_of_what_is_there(centre: float) -> None:
    rect, size = QRectF(0, 0, 600, 400), QSizeF(150, 28)
    spans = [(x * 60.0 + 6, x * 60.0 + 54, 390.0 - 30 * min(x, 9 - x)) for x in range(10)]
    first = chance_place(rect, size, centre, spans, [])
    second = chance_place(rect, size, centre, spans, [first])
    assert not first.intersects(second)
    for box in (first, second):
        assert rect.contains(box)
        assert not any(box.intersects(QRectF(QPointF(a, t), QPointF(b, 390))) for a, b, t in spans)


def test_full_of_bars_the_label_still_has_a_place() -> None:
    rect, size = QRectF(0, 0, 600, 400), QSizeF(150, 28)
    assert rect.contains(chance_place(rect, size, 300, [(0, 600, -20)], []))


@pytest.mark.parametrize(
    "line", ["y = binomial(1000, 0.3) {x <= 290}", "y = poisson(900) {x > 900}"]
)
def test_a_thousand_bars_are_painted_without_a_stutter(line: str) -> None:
    graph = Graph((GraphLine(line),), View(-4, 1004, -0.003, 0.03))
    times: list[float] = []
    for _ in range(9):
        begun = time.perf_counter()
        painted(graph)
        times.append(time.perf_counter() - begun)
    print(f"{line}: {sorted(times)[4] * 1000:.1f} ms")
    assert sorted(times)[4] < 0.1


# In a note and the PDF


def test_in_a_note_and_the_pdf(qapp: QApplication, tmp_path: Path) -> None:
    graph = Graph((GraphLine(PART), GraphLine("y = tdist(5) {x < -0.5}", "red")), VIEW)
    fitted = Graph((GraphLine(BALL, fit=R2, fit_curve=QUADRATIC),), View(-0.5, 3, -1, 10))
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Statistics").id, "Chance").id
    for one in (graph, fitted):
        repo.add_node(note, NodeType.IMAGE, "", graph=one.to_json())
    forest = repo.load_tree(note)
    assert [Graph.from_json(tree.node.graph or "") for tree in forest] == [graph, fitted]
    assert not read_graph(graph).errors()
    load_maths_fonts()
    tokens = paper_tokens(StyleName.DEFAULT, AccentName.OWN)
    look = PdfLook(tokens=tokens, family="Arial", math_font=math_font_file())
    write_pdf(forest, tmp_path, tmp_path / "n.pdf", look)
    with open_pdf(tmp_path / "n.pdf") as document:
        pages = [document[at] for at in range(len(document))]
        found = " ".join(page.get_textpage().get_text_range() for page in pages)
        image = pages[0].render(scale=2).to_pil().convert("RGB")
    assert "0.65625" in found and "4.921" in found and "0.9998" in found
    own = QColor(str(tokens.note_blue))
    colours = {one: n for n, one in image.getcolors(1 << 24)}
    assert colours.get((own.red(), own.green(), own.blue()), 0) > 500

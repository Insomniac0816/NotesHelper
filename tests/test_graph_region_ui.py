"""Inequalities in the graph sketcher (task 10.3): the line's menu and key, the two switches
beside the axes, what is said under the lines, and what is painted. With real clicks and keys."""

from __future__ import annotations

import platform
import sys
import time
from collections.abc import Iterator
from itertools import combinations
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core import clipboard
from notes_helper.core.graph import Graph, GraphLine, LineStyle, Shade, View
from notes_helper.core.graph_edit import Sketch
from notes_helper.core.model import NodeType
from notes_helper.core.theme_styles import (
    HIGH_CONTRAST_DARK,
    HIGH_CONTRAST_LIGHT,
    AccentName,
    StyleName,
    contrast,
)
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui.graph.lines import LineRow
from notes_helper.ui.graph.menus import EDGE_TEXT, AxesMenu, LineLookMenu
from notes_helper.ui.graph.painter import GraphLook, Places, paint_graph
from notes_helper.ui.graph.sketcher import GraphSketcher
from notes_helper.ui.reader.pdf_export import PdfLook, paper_tokens, write_pdf
from notes_helper.ui.text_formats import load_maths_fonts, math_font_file
from notes_helper.ui.theme import DARK, LIGHT, ThemeTokens
from pdf_builder import open_pdf

Key = Qt.Key
LEFT = Qt.MouseButton.LeftButton
NONE = Qt.KeyboardModifier.NoModifier
CTRL = Qt.KeyboardModifier.ControlModifier
THREE = ("y < 2x + 1", "x + y <= 5", "y >= 0.5x - 1")
COLOURS = ("blue", "green", "yellow", "red")
TOKENS = [DARK, LIGHT, HIGH_CONTRAST_DARK, HIGH_CONTRAST_LIGHT]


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


def start(sketcher: GraphSketcher, *lines: GraphLine | str) -> None:
    made = tuple(GraphLine(one) if isinstance(one, str) else one for one in lines)
    sketcher.start(Sketch(Graph(made)))
    sketcher.focus_start()


def row(sketcher: GraphSketcher, index: int = 0) -> LineRow:
    return sketcher.lines.rows[index]


def click(widget: QWidget) -> None:
    assert widget.isVisible()
    QTest.mouseClick(widget, LEFT)


def undo(sketcher: GraphSketcher) -> None:
    focused = QApplication.focusWidget()
    assert focused is not None and sketcher.isAncestorOf(focused)
    QTest.keyClick(focused, Key.Key_Z, CTRL)


def write(sketcher: GraphSketcher, index: int, text: str) -> None:
    field = row(sketcher, index).field
    QTest.mouseClick(field, LEFT)
    field.selectAll()
    QTest.keyClicks(field, text)


def axes_menu(sketcher: GraphSketcher) -> AxesMenu:
    click(sketcher.plane.axes_button)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, AxesMenu)
    return menu


def said(sketcher: GraphSketcher) -> str:
    meeting = sketcher.lines.meeting
    assert meeting.isVisible() == bool(meeting.label.text())
    return meeting.label.text()


# A line


def test_typed_it_is_a_region(sketcher: GraphSketcher) -> None:
    start(sketcher, "")
    QTest.keyClicks(row(sketcher).field, "y<=2x+1")
    assert not row(sketcher).error_label.isVisible()
    key = row(sketcher).key_button
    assert "region with a solid edge" in key.accessibleName()
    write(sketcher, 0, "y<2x+1")
    assert "region with a dashed edge" in key.accessibleName()
    assert "the region y<2x+1" in sketcher.plane.accessibleDescription()
    write(sketcher, 0, "y=2x+1")
    assert "region" not in key.accessibleName()


def test_a_region_has_only_a_colour_to_choose(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    line = GraphLine("y < 2x + 1", style=LineStyle.DOTTED, shade=Shade())
    start(sketcher, line)
    click(row(sketcher).key_button)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, LineLookMenu)
    assert not menu.style_buttons and not menu.shade_buttons
    assert menu.edge_label.text() == EDGE_TEXT and menu.edge_label.isVisible()
    QTest.keyClick(menu, Key.Key_Down)
    assert menu.hide_button.hasFocus()
    QTest.keyClick(menu, Key.Key_Up)
    QTest.keyClick(menu, Key.Key_Right)
    QTest.keyClick(menu, Key.Key_Return)
    now = sketcher.graph.lines[0]
    assert now.colour != "blue"
    # What a curve has is kept for when it is one again.
    assert (now.style, now.shade) == (LineStyle.DOTTED, Shade())
    QTest.keyClick(menu, Key.Key_Escape)
    key = row(sketcher).key_button
    qtbot.waitUntil(lambda: QApplication.focusWidget() is key)
    undo(sketcher)
    assert sketcher.graph.lines == (line,)


# The switches


def test_the_switches_are_there_for_a_region_only(sketcher: GraphSketcher) -> None:
    start(sketcher, "y = x")
    menu = axes_menu(sketcher)
    assert menu.unwanted_check is None and menu.corners_check is None
    menu.close()
    start(sketcher, "y < x")
    menu = axes_menu(sketcher)
    assert menu.unwanted_check is not None and not menu.unwanted_check.isChecked()
    assert menu.corners_check is not None and not menu.corners_check.isChecked()
    menu.close()


def test_each_switch_is_a_step(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    start(sketcher, *THREE)
    menu = axes_menu(sketcher)
    assert menu.unwanted_check is not None and menu.corners_check is not None
    click(menu.unwanted_check)
    assert sketcher.graph.unwanted and not sketcher.graph.corners
    menu.corners_check.setFocus()
    QTest.keyClick(menu.corners_check, Key.Key_Space)
    assert sketcher.graph.unwanted and sketcher.graph.corners
    QTest.keyClick(menu, Key.Key_Escape)
    button = sketcher.plane.axes_button
    qtbot.waitUntil(lambda: QApplication.focusWidget() is button)
    undo(sketcher)
    assert sketcher.graph.unwanted and not sketcher.graph.corners
    undo(sketcher)
    assert not sketcher.graph.unwanted
    assert not sketcher.undo_button.isEnabled()


# What is said under the lines


def test_no_overlap_is_said(sketcher: GraphSketcher) -> None:
    start(sketcher, "y > x + 2", "y <= x - 2")
    assert said(sketcher) == "No overlap: no place is in both regions"
    write(sketcher, 1, "y <= x + 4")
    assert said(sketcher) == ""
    assert QApplication.focusWidget() is row(sketcher, 1).field


def test_an_overlap_out_of_view_is_said_until_it_shows(sketcher: GraphSketcher) -> None:
    start(sketcher, "x > 9", "y > 0")
    wide = said(sketcher)
    assert wide.startswith("The overlap is outside") or wide == ""
    start(sketcher, "x > 30", "y > 0")
    assert said(sketcher) != ""
    for _ in range(8):
        click(sketcher.plane.zoom_out_button)
    assert said(sketcher) == ""


def test_lines_latex_lines(sketcher: GraphSketcher) -> None:
    lines = (GraphLine("y < 2x + 1"), GraphLine("x^2 + y^2 <= 4", "red"), GraphLine("x > 0"))
    start(sketcher, *lines)
    click(sketcher.latex_button)
    assert "-- cycle; % y < 2x + 1" in sketcher.latex.text and not sketcher.problem()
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


def regions(*texts: str, unwanted: bool = False, corners: bool = False) -> Graph:
    lines = (GraphLine(t, c) for t, c in zip(texts, COLOURS, strict=False))
    return Graph(tuple(lines), unwanted=unwanted, corners=corners)


def pixel(image: QImage, x: float, y: float) -> QColor:
    return image.pixelColor(Places(View(), QRectF(0, 0, 640, 480)).point((x, y)).toPoint())


def apart(one: QColor, other: QColor) -> int:
    pairs = ((one.red(), other.red()), (one.green(), other.green()), (one.blue(), other.blue()))
    return max(abs(a - b) for a, b in pairs)


@pytest.mark.parametrize("tokens", TOKENS)
@pytest.mark.parametrize("colour", ["blue", "green", "yellow", "red", "white"])
def test_a_region_shows_and_hides_nothing(tokens: ThemeTokens, colour: str) -> None:
    image = painted(Graph((GraphLine("y < 2x + 1", colour),)), tokens)
    inside, ground = pixel(image, 4.25, 1.75), QColor(tokens.window_bg)
    assert apart(inside, ground) >= 20
    assert pixel(image, -4.25, 1.75) == ground
    assert contrast(str(getattr(tokens, f"note_{colour}")), inside.name()) >= 2.5
    assert contrast(tokens.text, inside.name()) >= 4.5


@pytest.mark.parametrize("tokens", TOKENS)
def test_the_overlap_stands_out(tokens: ThemeTokens) -> None:
    """From every part beside it, and what is on it can be read."""
    image = painted(regions(*THREE), tokens)
    overlap = pixel(image, 1.25, 1.25)
    beside = [(-4.25, 2.75), (3.25, 5.25), (1.25, -3.25), (-5.25, -5.75), (6.75, 0.25)]
    others = [pixel(image, x, y) for x, y in beside]
    assert all(apart(overlap, other) >= 24 for other in others)
    assert all(one != other for one, other in combinations(others, 2))
    assert contrast(tokens.text, overlap.name()) >= 4
    for colour in COLOURS:
        assert contrast(str(getattr(tokens, f"note_{colour}")), overlap.name()) >= 1.8


@pytest.mark.parametrize("tokens", TOKENS)
def test_the_overlap_of_many_is_as_clear(tokens: ThemeTokens) -> None:
    """Of five, beside places that are in four of them: it gets no darker."""
    five = ("x > 0", "y > 0", "x + y < 6", "x < 4", "y < 4")
    lines = tuple(GraphLine(t, c) for t, c in zip(five, (*COLOURS, "white"), strict=True))
    image = painted(Graph(lines), tokens)
    overlap = pixel(image, 1.25, 1.25)
    assert overlap == pixel(painted(regions(*THREE), tokens), 1.25, 1.25)
    for x, y in ((-1.25, 1.25), (1.25, -1.25), (4.75, 0.75), (0.75, 4.75), (3.25, 3.25)):
        assert apart(overlap, pixel(image, x, y)) >= 24


@pytest.mark.parametrize("tokens", TOKENS)
def test_the_part_wanted_is_left_clear(tokens: ThemeTokens) -> None:
    image = painted(regions(*THREE, unwanted=True), tokens)
    ground = QColor(tokens.window_bg)
    assert pixel(image, 1.25, 1.25) == ground
    for x, y in ((-4.25, 2.75), (3.25, 5.25), (1.25, -3.25), (6.75, 0.25)):
        assert apart(pixel(image, x, y), ground) >= 20


def test_corners_are_marked() -> None:
    plain, marked = painted(regions(*THREE), DARK), painted(regions(*THREE, corners=True), DARK)
    assert pixel(marked, 4, 1) == QColor(DARK.note_white)  # a dot: (4, 1) is in all three
    middle = pixel(marked, 4 / 3, 11 / 3)
    assert middle != QColor(DARK.note_white) and middle != pixel(plain, 4 / 3, 11 / 3)  # a ring


def test_a_slider_moves_regions_without_a_stutter(sketcher: GraphSketcher) -> None:
    start(
        sketcher,
        "y < a x + 1",
        "a = -4",
        GraphLine("y > x^2/4 - 2", "red"),
        GraphLine("x^2 + y^2 <= 16", "green"),
    )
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
    slow = sys.platform == "darwin" and platform.machine() == "x86_64"
    assert typical < (0.16 if slow else 0.08)


# In a note, a copy and the PDF


def test_in_a_note_a_copy_and_the_pdf(qapp: QApplication, tmp_path: Path) -> None:
    graph = regions("y < 2x + 1", corners=True)
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Algebra").id, "Inequalities").id
    repo.add_node(note, NodeType.IMAGE, "", graph=graph.to_json())
    forest = repo.load_tree(note)
    assert Graph.from_json(forest[0].node.graph or "") == graph
    copied = clipboard.copy_rows(Tree.from_forest(forest), [forest[0].node.id], lambda _: None)
    assert copied is not None
    assert Graph.from_json(copied.nodes[0].graph or "") == graph
    assert "the region y < 2x + 1" in clipboard.plain_text(copied)
    load_maths_fonts()
    tokens = paper_tokens(StyleName.DEFAULT, AccentName.OWN)
    look = PdfLook(tokens=tokens, family="Arial", math_font=math_font_file())
    write_pdf(forest, tmp_path, tmp_path / "n.pdf", look)
    with open_pdf(tmp_path / "n.pdf") as document:
        image = document[0].render(scale=2).to_pil().convert("RGB")
    there = pixel(painted(graph, tokens), 4.25, 1.75)
    wanted = (there.red(), there.green(), there.blue())
    near = sum(
        n
        for n, colour in image.getcolors(1 << 24)
        if all(abs(a - b) <= 3 for a, b in zip(colour, wanted, strict=True))
    )
    assert near > 2000

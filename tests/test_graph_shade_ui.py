"""Shading an area in the graph sketcher (task 9.23) with real clicks and keys, how it is
painted, and that it goes along into a note, a copy and the PDF."""

from __future__ import annotations

import platform
import sys
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core import clipboard
from notes_helper.core.graph import Graph, GraphLine, Shade, ShadeValue, View, read_graph
from notes_helper.core.graph_edit import Sketch
from notes_helper.core.graph_shade import shades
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
from notes_helper.ui.graph.menus import NO_SHADE, TO_AXIS, TO_LINE, LineLookMenu
from notes_helper.ui.graph.painter import GraphLook, Places, paint_graph, value_place
from notes_helper.ui.graph.sketcher import GraphSketcher
from notes_helper.ui.reader.pdf_export import PdfLook, paper_tokens, write_pdf
from notes_helper.ui.text_formats import load_maths_fonts, math_font_file
from notes_helper.ui.theme import DARK, LIGHT, ThemeTokens
from pdf_builder import open_pdf

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
NONE = Qt.KeyboardModifier.NoModifier
Key = Qt.Key
AREA, INTEGRAL = ShadeValue.AREA, ShadeValue.INTEGRAL
PARABOLA = GraphLine("y = x^2 {0 < x < 3}")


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


def shade(sketcher: GraphSketcher, index: int = 0) -> Shade | None:
    return sketcher.graph.lines[index].shade


def open_menu(sketcher: GraphSketcher, index: int = 0) -> LineLookMenu:
    QTest.mouseClick(row(sketcher, index).key_button, LEFT)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, LineLookMenu)
    return menu


def click(widget: QWidget) -> None:
    assert widget.isVisible()
    QTest.mouseClick(widget, LEFT)


def undo(sketcher: GraphSketcher) -> None:
    focused = QApplication.focusWidget()
    assert focused is not None and sketcher.isAncestorOf(focused)
    QTest.keyClick(focused, Key.Key_Z, CTRL)


# The menu


def test_shade_and_value_by_mouse(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    start(sketcher, PARABOLA)
    menu = open_menu(sketcher)
    assert menu.shade_buttons[NO_SHADE].isChecked()
    assert not menu.value_buttons[AREA].isVisible()
    assert not menu.shade_buttons[TO_LINE].isEnabled()  # there is no other curve
    click(menu.shade_buttons[TO_AXIS])
    assert shade(sketcher) == Shade()  # no number until one is wanted
    click(menu.value_buttons[INTEGRAL])
    assert shade(sketcher) == Shade(None, INTEGRAL)
    click(menu.value_buttons[AREA])
    click(menu.value_buttons[AREA])  # again: it stays
    assert shade(sketcher) == Shade(None, AREA) and menu.value_buttons[AREA].isChecked()
    QTest.keyClick(menu, Key.Key_Escape)
    key = row(sketcher).key_button
    qtbot.waitUntil(lambda: QApplication.focusWidget() is key)
    assert "shaded" in key.accessibleName()
    # Each choice was one step.
    for before in (Shade(None, INTEGRAL), Shade(), None):
        undo(sketcher)
        assert shade(sketcher) == before
    assert not sketcher.undo_button.isEnabled()
    assert "shaded" not in key.accessibleName()


def test_between_two_curves_by_keyboard(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    start(
        sketcher,
        GraphLine("y = x + 2 {-1 < x < 2}"),
        GraphLine("(1, 1)", "red"),
        GraphLine("y = 1", "yellow"),
        GraphLine("y = x^2", "green", hidden=True),
    )
    key = row(sketcher).key_button
    key.setFocus()
    QTest.keyClick(key, Key.Key_Return)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, LineLookMenu)
    assert list(menu.curve_buttons) == [2, 3]  # curves only, a hidden one too

    def press(*keys: Qt.Key) -> None:
        for one in keys:
            QTest.keyClick(menu, one)

    press(Key.Key_Down, Key.Key_Down)
    assert menu.shade_buttons[NO_SHADE].hasFocus()
    press(Key.Key_Right, Key.Key_Right, Key.Key_Return)
    assert shade(sketcher) == Shade(2) and menu.shade_buttons[TO_LINE].hasFocus()
    press(Key.Key_Down)
    assert menu.curve_buttons[2].hasFocus()
    press(Key.Key_Down, Key.Key_Space)
    assert shade(sketcher) == Shade(3) and menu.curve_buttons[3].hasFocus()
    press(Key.Key_Tab)
    assert not menu.value_buttons[INTEGRAL].isVisible()  # one curve's only
    press(Key.Key_Right, Key.Key_Return)
    assert shade(sketcher) == Shade(3, AREA)
    press(Key.Key_Down)
    assert menu.hide_button.hasFocus()
    press(Key.Key_Escape)
    qtbot.waitUntil(lambda: QApplication.focusWidget() is key)
    undo(sketcher)
    assert shade(sketcher) == Shade(3)


def test_an_integral_becomes_an_area_between_two_curves(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = x {0 < x < 1}", shade=Shade(None, INTEGRAL)), PARABOLA)
    menu = open_menu(sketcher)
    click(menu.shade_buttons[TO_LINE])
    assert shade(sketcher) == Shade(1, AREA) and menu.value_buttons[AREA].isChecked()
    click(menu.shade_buttons[NO_SHADE])
    assert shade(sketcher) is None and not menu.value_buttons[AREA].isVisible()
    menu.close()


@pytest.mark.parametrize("text", ["(1, 2)", "x = 2", "x^2 + y^2 = 4"])
def test_other_lines_have_no_shade_to_choose(sketcher: GraphSketcher, text: str) -> None:
    start(sketcher, GraphLine(text), PARABOLA)
    menu = open_menu(sketcher)
    assert not menu.shade_buttons and menu.hide_button.isVisible()
    menu.close()


def test_the_menu_grows_and_stays_on_the_screen(sketcher: GraphSketcher) -> None:
    start(sketcher, *(GraphLine(f"y = {n}") for n in range(12)))
    menu = open_menu(sketcher)
    small = menu.height()
    click(menu.shade_buttons[TO_LINE])
    assert menu.height() > small
    screen = menu.screen().availableGeometry()
    assert screen.contains(menu.geometry())
    assert screen.height() < 700 or menu.height() < 620  # many curves scroll
    menu.close()


# The rows


def test_the_row_says_why_there_is_no_number(sketcher: GraphSketcher) -> None:
    start(sketcher, GraphLine("y = 1/x {-1 < x < 2}", shade=Shade(None, AREA)))
    first = row(sketcher)
    assert first.note_label.isVisible() and not first.error_label.isVisible()
    assert first.note_label.text() == "No area: the curve has a gap at x = 0"
    assert first.field.accessibleDescription() == first.note_label.text()
    first.field.selectAll()
    QTest.keyClicks(first.field, "y = x^2 {0 < x < 3}")
    assert not first.note_label.isVisible() and shade(sketcher) == Shade(None, AREA)


def test_taking_out_the_other_line_and_undo(sketcher: GraphSketcher) -> None:
    lines = (GraphLine("y = 5"), GraphLine("y = x {0<x<1}", shade=Shade(2, AREA)), PARABOLA)
    start(sketcher, *lines)
    click_remove(sketcher, 2)
    assert shade(sketcher, 1) is None
    undo(sketcher)
    assert sketcher.graph.lines == lines
    click_remove(sketcher, 0)
    assert shade(sketcher, 0) == Shade(1, AREA)


def click_remove(sketcher: GraphSketcher, index: int) -> None:
    QTest.mouseClick(row(sketcher, index).field, LEFT)
    click(row(sketcher, index).remove_button)


def test_an_empty_line_above_does_not_change_the_other_edge(sketcher: GraphSketcher) -> None:
    start(sketcher, PARABOLA, GraphLine("y = x {0<x<1}", shade=Shade(0, AREA)))
    QTest.mouseClick(row(sketcher).field, LEFT)
    QTest.keyClick(row(sketcher).field, Key.Key_Return)  # an empty line between them
    assert len(sketcher.lines.rows) == 3
    assert sketcher.graph.lines[1].shade == Shade(0, AREA)


def test_lines_latex_lines(sketcher: GraphSketcher) -> None:
    lines = (PARABOLA, GraphLine("y = x {0<x<1}", "red", shade=Shade(0, AREA)))
    start(sketcher, *lines)
    click(sketcher.latex_button)
    assert "fill between" in sketcher.latex.text and not sketcher.problem()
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
@pytest.mark.parametrize("colour", ["blue", "green", "yellow", "red", "white"])
def test_the_shade_shows_and_hides_nothing(tokens: ThemeTokens, colour: str) -> None:
    """40 px to a unit. The shade is seen beside the ground; its curve, another curve's
    colour as a line and the axis numbers are read on it."""
    line = GraphLine("y = 3.3 {0 < x < 5}", colour, shade=Shade())
    image = painted(Graph((line,)), tokens)
    places = Places(View(), QRectF(0, 0, 640, 480))
    inside = places.point((2.25, 1.75)).toPoint()
    here, ground = image.pixelColor(inside), QColor(tokens.window_bg)
    apart = [abs(getattr(here, c)() - getattr(ground, c)()) for c in ("red", "green", "blue")]
    assert max(apart) >= 20
    own = str(getattr(tokens, f"note_{colour}"))
    assert contrast(own, here.name()) >= 2.5
    assert contrast(tokens.text, here.name()) >= 4.5
    outside = places.point((-2.25, 1.75)).toPoint()
    assert image.pixelColor(outside) == ground


def test_high_contrast_has_a_stronger_shade() -> None:
    assert GraphLook.of(HIGH_CONTRAST_DARK).shade > GraphLook.of(DARK).shade


def test_where_the_number_goes() -> None:
    places = Places(View(), QRectF(0, 0, 800, 600))
    size = QSizeF(80, 26)

    def place(*lines: GraphLine) -> tuple[float, float]:
        graph = Graph(lines)
        (area,) = shades(graph, read_graph(graph), View(), 800, 600)
        found = value_place(places, area, size)
        assert found is not None
        return found.x(), found.y()

    wide = GraphLine("y = 3 {0 < x < 4}", shade=Shade(None, AREA))
    assert place(wide) == pytest.approx((places.x(2), places.y(1.5)), abs=2)
    thin = GraphLine("y = 0.2 {0 < x < 4}", shade=Shade(None, AREA))
    assert place(thin)[1] < places.y(0.2) - 13  # no room: above it
    both = GraphLine("y = 2sin(x) {0 < x < 2pi}", shade=Shade(None, INTEGRAL))
    assert place(both)[1] < places.y(1.4) - 13  # above it, not in one of the halves
    zero = GraphLine("y = 0 {0 < x < 4}", shade=Shade(None, AREA))
    assert place(zero)[1] < places.y(0)


def test_a_slider_moves_the_shade_without_a_stutter(sketcher: GraphSketcher) -> None:
    """The heavy case: two shades on a full plane, each with its number."""
    start(
        sketcher,
        GraphLine("y = 2sin(x) + 1 {a < x < b}", shade=Shade(None, AREA)),
        GraphLine("a = -4"),
        GraphLine("b = 1"),
        GraphLine("y = x^2/4 - 2 {a < x < b}", "red", shade=Shade(0, AREA)),
    )
    slider = row(sketcher, 2).slider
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
    graph = Graph((GraphLine("y = x^2 {0 < x < 3}", shade=Shade(None, AREA)),), View(-4, 6, -2, 9))
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Calculus").id, "Integrals").id
    repo.add_node(note, NodeType.IMAGE, "", graph=graph.to_json())
    forest = repo.load_tree(note)
    assert Graph.from_json(forest[0].node.graph or "") == graph
    copied = clipboard.copy_rows(Tree.from_forest(forest), [forest[0].node.id], lambda _: None)
    assert copied is not None
    assert Graph.from_json(copied.nodes[0].graph or "") == graph
    assert "shaded to the x-axis, area 9" in clipboard.plain_text(copied)
    load_maths_fonts()
    tokens = paper_tokens(StyleName.DEFAULT, AccentName.OWN)
    look = PdfLook(tokens=tokens, family="Arial", math_font=math_font_file())
    write_pdf(forest, tmp_path, tmp_path / "n.pdf", look)
    with open_pdf(tmp_path / "n.pdf") as document:
        assert "Area" in document[0].get_textpage().get_text_range()
        image = document[0].render(scale=2).to_pil().convert("RGB")
    blue = QColor(tokens.note_blue)
    paper = QColor(GraphLook.of(tokens).ground)
    share = GraphLook.of(tokens).shade
    wanted = [
        round(getattr(blue, c)() * share + getattr(paper, c)() * (1 - share))
        for c in ("red", "green", "blue")
    ]
    near = sum(
        n
        for n, colour in image.getcolors(1 << 24)
        if all(abs(a - b) <= 3 for a, b in zip(colour, wanted, strict=True))
    )
    assert near > 2000  # filled, and see-through

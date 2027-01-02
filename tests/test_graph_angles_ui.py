"""The unit of the angles in the graph sketcher (task 10.8): chosen with the mouse and with
the keyboard, one undo step, and the numbers of the axes as painted."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from itertools import combinations
from pathlib import Path

import pytest
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core import clipboard
from notes_helper.core.graph import Graph, GraphLine, View
from notes_helper.core.graph_angles import in_unit
from notes_helper.core.graph_edit import Sketch
from notes_helper.core.model import NodeType
from notes_helper.core.theme_styles import AccentName, StyleName
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui.graph import painter as painting
from notes_helper.ui.graph.menus import AxesMenu
from notes_helper.ui.graph.painter import GraphLook, paint_graph
from notes_helper.ui.graph.sketcher import GraphSketcher
from notes_helper.ui.reader.pdf_export import PdfLook, paper_tokens, write_pdf
from notes_helper.ui.text_formats import load_maths_fonts, math_font_file
from notes_helper.ui.theme import DARK
from pdf_builder import open_pdf

Key = Qt.Key
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
SINE = ("y = sin(x + pi/6)", "y = x^2")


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


def start(sketcher: GraphSketcher, *lines: str) -> Graph:
    graph = Graph(tuple(map(GraphLine, lines)))
    sketcher.start(Sketch(graph))
    sketcher.focus_start()
    return graph


def texts(sketcher: GraphSketcher) -> list[str]:
    return [line.text for line in sketcher.graph.lines if line.text]


def click(widget: QWidget) -> None:
    assert widget.isVisible()
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)


def axes_menu() -> AxesMenu:
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, AxesMenu)
    return menu


def focused() -> QWidget:
    widget = QApplication.focusWidget()
    assert widget is not None
    return widget


def close_and_undo(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    QTest.keyClick(axes_menu(), Key.Key_Escape)
    qtbot.waitUntil(lambda: QApplication.activePopupWidget() is None)
    assert sketcher.isAncestorOf(focused())
    QTest.keyClick(focused(), Key.Key_Z, CTRL)


def test_the_unit_with_the_mouse_is_one_step(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    before = start(sketcher, *SINE)
    click(sketcher.plane.axes_button)
    menu = axes_menu()
    assert menu.radians_button.isChecked() and not menu.x_check.isChecked()
    assert menu.x_check.text() == "Multiples of π on the x-axis"
    click(menu.degrees_button)
    assert sketcher.graph == in_unit(before, True)
    assert texts(sketcher) == ["y = sin(x + 30)", "y = x^2"]
    assert menu.x_check.isChecked() and menu.x_check.text() == "Degrees on the x-axis"
    assert [end.text() for end in menu.ends] == ["-458.4", "458.4", "-6", "6"]
    assert [end.in_degrees for end in menu.ends] == [True, True, False, False]
    close_and_undo(qtbot, sketcher)
    assert sketcher.graph.lines[:2] == before.lines and sketcher.graph.view == before.view
    assert not sketcher.graph.degrees and not sketcher.graph.x_angle


def test_the_unit_with_the_keyboard_alone(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    before = start(sketcher, *SINE)
    for _ in range(40):
        if focused() is sketcher.plane.axes_button:
            break
        QTest.keyClick(focused(), Key.Key_Tab)
    QTest.keyClick(sketcher.plane.axes_button, Key.Key_Space)
    menu = axes_menu()
    for _ in range(20):
        if focused() is menu.radians_button:
            break
        QTest.keyClick(focused(), Key.Key_Tab)
    assert focused() is menu.radians_button
    QTest.keyClick(focused(), Key.Key_Right)
    assert focused() is menu.degrees_button and sketcher.graph == in_unit(before, True)
    QTest.keyClick(focused(), Key.Key_Left)
    assert focused() is menu.radians_button and texts(sketcher) == list(SINE)
    QTest.keyClick(focused(), Key.Key_Right)
    QTest.keyClick(focused(), Key.Key_Tab)
    assert focused() is menu.x_check
    QTest.keyClick(focused(), Key.Key_Space)
    assert sketcher.graph.degrees and not sketcher.graph.x_angle
    assert not menu.ends[0].in_degrees
    close_and_undo(qtbot, sketcher)
    assert sketcher.graph.degrees and sketcher.graph.x_angle  # the tick was a step of its own


def test_ends_typed_after_the_unit_keep_the_lines(sketcher: GraphSketcher) -> None:
    start(sketcher, *SINE)
    click(sketcher.plane.axes_button)
    menu = axes_menu()
    click(menu.degrees_button)
    menu.ends[1].setFocus()
    menu.ends[1].selectAll()
    QTest.keyClicks(menu.ends[1], "720")
    assert sketcher.graph.view.x_max == 720 and sketcher.graph.degrees
    assert texts(sketcher) == ["y = sin(x + 30)", "y = x^2"]


def test_only_a_line_with_an_angle_has_the_sign(sketcher: GraphSketcher) -> None:
    start(sketcher, *SINE)
    rows = sketcher.lines.rows
    assert not any(row.unit_label.isVisible() for row in rows)
    click(sketcher.plane.axes_button)
    click(axes_menu().degrees_button)
    assert [row.unit_label.isVisible() for row in sketcher.lines.rows[:2]] == [True, False]
    assert "In degrees" in sketcher.lines.rows[0].field.accessibleDescription()


def test_back_to_the_start_fits_degrees(sketcher: GraphSketcher) -> None:
    graph = in_unit(Graph((GraphLine("y = sin(x)"),), View(-4, 4, -3, 3)), True)
    sketcher.start(Sketch(graph))
    click(sketcher.plane.start_button)
    assert sketcher.graph.view.x_max == pytest.approx(458.4)


def test_the_unit_in_the_latex_view(sketcher: GraphSketcher) -> None:
    before = start(sketcher, *SINE)
    click(sketcher.latex_button)
    click(sketcher.plane.axes_button)
    click(axes_menu().degrees_button)
    QTest.keyClick(axes_menu(), Key.Key_Escape)
    assert "trig format plots=deg" in sketcher.latex.text and not sketcher.problem()
    QTest.keyClicks(sketcher.latex.box, " ")  # read again, not just kept
    click(sketcher.lines_button)
    assert sketcher.graph == in_unit(before, True)


# Painting


def painted(
    graph: Graph, monkeypatch: pytest.MonkeyPatch, width: int = 640, height: int = 480
) -> list[QRectF]:
    """Where the numbers were painted."""
    found: list[QRectF] = []
    real = painting._paint_axes

    def spy(*args: object) -> list[QRectF]:
        found[:] = real(*args)  # type: ignore[arg-type]
        return found

    monkeypatch.setattr(painting, "_paint_axes", spy)
    image = QImage(width, height, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    paint_graph(painter, QRectF(0, 0, width, height), graph, GraphLook.of(DARK), border=False)
    painter.end()
    monkeypatch.undo()
    return list(found)


@pytest.mark.parametrize("degrees", [True, False])
def test_numbers_never_overlap_at_any_zoom(degrees: bool, monkeypatch: pytest.MonkeyPatch) -> None:
    lines = tuple(map(GraphLine, ("y = sin(x)", "y = 2cos(x)", "y = arctan(x)")))
    graph = in_unit(Graph(lines), degrees)
    graph = replace(graph, x_angle=True, y_angle=True)
    for k in range(-12, 24):
        by = 1.25**k
        view = graph.view
        zoomed = View(view.x_min * by, view.x_max * by, view.y_min * by, view.y_max * by)
        for width, height in ((640, 480), (300, 225)):
            boxes = painted(replace(graph, view=zoomed), monkeypatch, width, height)
            assert boxes
            for one, other in combinations(boxes, 2):
                assert not one.intersects(other), (k, width, one, other)
            whole = QRectF(0, 0, width, height)
            assert all(whole.contains(box) for box in boxes)


@pytest.mark.parametrize("degrees", [True, False])
def test_the_numbers_sine_goes_through_are_all_there(
    degrees: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    graph = in_unit(Graph((GraphLine("y = sin(x)"),), x_angle=True), degrees)
    boxes = painted(graph, monkeypatch, 800, 600)
    bare = painted(replace(graph, lines=()), monkeypatch, 800, 600)
    assert len(boxes) == len(bare) and boxes != bare  # some stepped aside, none is missing


def test_in_a_note_a_copy_and_the_pdf(qapp: QApplication, tmp_path: Path) -> None:
    graph = in_unit(Graph((GraphLine("y = sin(x)"),)), True)
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Trig").id, "Waves").id
    repo.add_node(note, NodeType.IMAGE, "", graph=graph.to_json())
    forest = repo.load_tree(note)
    assert Graph.from_json(forest[0].node.graph or "") == graph
    copied = clipboard.copy_rows(Tree.from_forest(forest), [forest[0].node.id], lambda _: None)
    assert copied is not None and Graph.from_json(copied.nodes[0].graph or "") == graph
    assert "angles in degrees" in clipboard.plain_text(copied)
    load_maths_fonts()
    look = PdfLook(
        tokens=paper_tokens(StyleName.DEFAULT, AccentName.OWN),
        family="Arial",
        math_font=math_font_file(),
    )
    write_pdf(forest, tmp_path, tmp_path / "n.pdf", look)
    with open_pdf(tmp_path / "n.pdf") as document:
        text = document[0].get_textpage().get_text_bounded()
    assert "180°" in text and "360°" in text

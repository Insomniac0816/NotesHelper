"""The complex plane in the graph sketcher (task 10.9): switched on and used with the mouse and
with the keyboard, one undo step for the switch, what the rows, the menus and the picture say,
and the same drawing in a note, a copy and the PDF."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from itertools import combinations
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core import clipboard
from notes_helper.core.graph import Graph, GraphLine, LineStyle, View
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
from notes_helper.ui.graph import painter as painting
from notes_helper.ui.graph.lines import PLACEHOLDER, PLANE_EXAMPLES, PLANE_PLACEHOLDER, LineRow
from notes_helper.ui.graph.menus import AxesMenu, LineLookMenu
from notes_helper.ui.graph.painter import GraphLook, graph_image, paint_graph
from notes_helper.ui.graph.sketcher import GraphSketcher
from notes_helper.ui.reader.pdf_export import PdfLook, paper_tokens, write_pdf
from notes_helper.ui.text_formats import load_maths_fonts, math_font_file
from notes_helper.ui.theme import DARK, LIGHT, ThemeTokens
from pdf_builder import open_pdf

Key = Qt.Key
CTRL = Qt.KeyboardModifier.ControlModifier
NONE = Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton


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


def plane(*lines: str | GraphLine, view: View | None = None) -> Graph:
    made = tuple(GraphLine(one) if isinstance(one, str) else one for one in lines)
    return Graph(made, view=view or View()).in_complex(True)


def start(sketcher: GraphSketcher, graph: Graph) -> Graph:
    sketcher.start(Sketch(graph))
    sketcher.focus_start()
    return graph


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


def tick(check: QWidget) -> None:
    """Click its box: the widget is as wide as the menu, and only the box and text take it."""
    assert check.isVisible()
    QTest.mouseClick(check, LEFT, NONE, QPoint(12, check.height() // 2))


def tab_to(widget: QWidget) -> None:
    for _ in range(40):
        if focused() is widget:
            return
        press(Key.Key_Tab)
    raise AssertionError(f"Tab never comes to {widget.accessibleName()}")


def axes_menu() -> AxesMenu:
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, AxesMenu)
    return menu


def look_menu(sketcher: GraphSketcher, index: int = 0) -> LineLookMenu:
    click(row(sketcher, index).key_button)
    menu = QApplication.activePopupWidget()
    assert isinstance(menu, LineLookMenu)
    return menu


# The switch


def test_the_switch_by_mouse_is_one_step(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    before = start(
        sketcher, Graph((GraphLine("i = 2"), GraphLine("y = i x")), view=View(-9, 9, -2, 2))
    )
    click(sketcher.plane.axes_button)
    menu = axes_menu()
    assert not menu.complex_check.isChecked() and menu.x_check.isVisible()
    tick(menu.complex_check)
    assert sketcher.graph == before.in_complex(True)
    assert [one.text() for one in menu.letters] == ["Re", "Im"]
    assert menu.x_label_edit.text() == "Re" and menu.x_label_edit.accessibleName() == "Label for Re"
    assert not menu.x_check.isVisible() and not menu.y_check.isVisible()
    assert "imaginary unit" in row(sketcher).error_label.text()
    assert sketcher.plane.shown_view().equal
    QTest.keyClick(menu, Key.Key_Escape)
    qtbot.waitUntil(lambda: QApplication.activePopupWidget() is None)
    assert sketcher.isAncestorOf(focused())
    press(Key.Key_Z, CTRL)
    assert sketcher.graph == before and not row(sketcher).error_label.isVisible()


def test_all_of_it_with_the_keyboard_alone(qtbot: QtBot, sketcher: GraphSketcher) -> None:
    start(sketcher, Graph((GraphLine(""),)))
    tab_to(sketcher.plane.axes_button)
    press(Key.Key_Space)
    menu = axes_menu()
    tab_to(menu.complex_check)
    press(Key.Key_Space)
    assert sketcher.graph.complex and focused() is menu.complex_check
    press(Key.Key_Escape)
    qtbot.waitUntil(lambda: focused() is sketcher.plane.axes_button)
    sketcher.focus_start()
    for text in ("w = 3 + 4i", "|z - 2| = 3"):
        QTest.keyClicks(focused(), text)
        press(Key.Key_Return)
    assert [line.text for line in sketcher.graph.lines][:2] == ["w = 3 + 4i", "|z - 2| = 3"]
    assert not sketcher.plane._read.errors()
    press(Key.Key_Up)
    press(Key.Key_Up)
    key = row(sketcher).key_button
    press(Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
    assert focused() is key
    press(Key.Key_Space)
    look = QApplication.activePopupWidget()
    assert isinstance(look, LineLookMenu)
    press(Key.Key_Down)
    assert focused() is look.style_buttons[LineStyle.SOLID]
    press(Key.Key_Down)
    assert focused() is look.number_buttons[False]
    press(Key.Key_Right)
    press(Key.Key_Space)
    assert sketcher.graph.lines[0].polar
    press(Key.Key_Escape)
    qtbot.waitUntil(lambda: focused() is key)
    press(Key.Key_Z, CTRL)
    assert not sketcher.graph.lines[0].polar and sketcher.graph.complex


def test_the_menu_of_a_number_by_mouse(sketcher: GraphSketcher) -> None:
    start(sketcher, plane("w = 3 + 4i", "w^2", "z^3 = 8", "|z| < 2", "|z| = 1"))
    menu = look_menu(sketcher)
    assert not sketcher.graph.lines[0].polar
    button = menu.number_buttons[True]
    assert button.text() == "Modulus and argument"
    font = button.font()
    font.setBold(True)
    assert button.width() > button.fontMetrics().horizontalAdvance(button.text()) + 12
    click(button)
    click(menu.style_buttons[LineStyle.DOTTED])
    assert sketcher.graph.lines[0].polar and sketcher.graph.lines[0].style is LineStyle.DOTTED
    menu.close()
    assert "dotted arrow" in row(sketcher).key_button.accessibleName()
    menu = look_menu(sketcher, 2)
    assert not menu.style_buttons and not menu.number_buttons  # roots are dots
    menu.close()
    for index in (3, 4):
        menu = look_menu(sketcher, index)
        assert not menu.number_buttons and not menu.shade_buttons
        menu.close()


def test_the_rows_say_what_a_number_comes_to(sketcher: GraphSketcher) -> None:
    start(sketcher, plane("w = 3 + 4i", "a = 2", "w + a", "z^3 = 8"))
    assert not row(sketcher).fit_label.isVisible()
    assert row(sketcher, 2).fit_label.isVisible() and "5 + 4" in _plain(row(sketcher, 2))
    assert "= 5 + 4i" in row(sketcher, 2).field.accessibleDescription()
    slider = row(sketcher, 1).slider
    slider.setFocus()
    press(Key.Key_End)
    assert "10 + 4" in _plain(row(sketcher, 2)) or "8 + 4" in _plain(row(sketcher, 2))
    assert "3 roots, each with modulus 2" in row(sketcher, 3).note_label.text()
    assert not row(sketcher, 3).count_label.text()


def _plain(one: LineRow) -> str:
    return one.fit_label.text().replace("&nbsp;", " ")


def test_what_to_type_in_an_empty_plane(sketcher: GraphSketcher) -> None:
    start(sketcher, Graph((GraphLine(""),)))
    examples = sketcher.lines.examples
    assert row(sketcher).field.placeholderText() == PLACEHOLDER
    click(sketcher.plane.axes_button)
    tick(axes_menu().complex_check)
    assert row(sketcher).field.placeholderText() == PLANE_PLACEHOLDER
    assert [(a.text(), b.text()) for a, b in examples.pairs] == list(PLANE_EXAMPLES)
    tick(axes_menu().complex_check)
    assert row(sketcher).field.placeholderText() == PLACEHOLDER
    assert examples.pairs[-1][0].isHidden() and examples.isVisible()
    axes_menu().close()


def test_moving_and_zooming_keep_circles_round(sketcher: GraphSketcher) -> None:
    start(sketcher, plane("|z| = 2", view=View(0, 100, 0, 1)))
    shown = sketcher.plane.shown_view()
    assert shown.equal and shown.x_min <= 0 and shown.x_max >= 100
    sketcher.plane.setFocus()
    press(Key.Key_Right)
    press(Key.Key_Plus)
    assert sketcher.graph.view.equal and sketcher.plane.shown_view().equal
    assert sketcher.plane.shown_view().width < shown.width


def test_the_latex_view(sketcher: GraphSketcher) -> None:
    before = start(sketcher, plane(GraphLine("w = 3 + 4i", polar=True), "|z - 2| = 3", "z^3 = 8"))
    click(sketcher.latex_button)
    assert "% complex plane" in sketcher.latex.text
    QTest.keyClicks(sketcher.latex.box, " ")  # read again, not just kept
    sketcher.plane.setFocus()
    press(Key.Key_Left)
    click(sketcher.lines_button)
    assert sketcher.graph.lines[:3] == before.lines and sketcher.graph.complex
    click(sketcher.latex_button)
    click(sketcher.plane.axes_button)
    tick(axes_menu().complex_check)
    QTest.keyClick(axes_menu(), Key.Key_Escape)
    assert "% complex plane" not in sketcher.latex.text
    click(sketcher.lines_button)
    assert sketcher.graph.lines[:3] == before.lines and not sketcher.graph.complex


# Painting


def paint(graph: Graph, tokens: ThemeTokens = DARK, width: int = 640, height: int = 480) -> QImage:
    load_maths_fonts()
    image = QImage(width, height, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    paint_graph(painter, QRectF(0, 0, width, height), graph, GraphLook.of(tokens), border=False)
    painter.end()
    return image


def near(image: QImage, at: QPointF, colour: str, reach: int = 3) -> bool:
    """Whether ``colour`` is within ``reach`` pixels of ``at``."""
    wanted = QColor(colour)
    for x in range(round(at.x()) - reach, round(at.x()) + reach + 1):
        for y in range(round(at.y()) - reach, round(at.y()) + reach + 1):
            there = image.pixelColor(x, y)
            far = (
                abs(there.red() - wanted.red())
                + abs(there.green() - wanted.green())
                + abs(there.blue() - wanted.blue())
            )
            if far < 24:
                return True
    return False


THEMES = {
    "dark": DARK,
    "light": LIGHT,
    "high contrast dark": HIGH_CONTRAST_DARK,
    "high contrast light": HIGH_CONTRAST_LIGHT,
}


@pytest.mark.parametrize("tokens", THEMES.values(), ids=THEMES)
def test_it_is_readable_in_each_theme(tokens: ThemeTokens) -> None:
    look = GraphLook.of(tokens)
    assert contrast(look.label, look.ground) >= 4.5
    for colour, drawn in look.lines.items():
        assert contrast(drawn, look.ground) >= 3, colour
        image = paint(plane(GraphLine("3 + 2i", colour), GraphLine("z^2 = -4", colour)), tokens)
        for x, y in ((1.5, 1.0), (2.9, 1.93), (0, 2), (0, -2)):
            at = QPointF(320 + 40 * x, 240 - 40 * y)
            assert near(image, at, drawn), (colour, x, y)


@pytest.mark.parametrize("size", [(640, 480), (340, 255), (1200, 800)])
def test_names_never_cover_an_arrow_or_each_other(
    size: tuple[int, int], monkeypatch: pytest.MonkeyPatch
) -> None:
    found: list[tuple[QRectF, QPointF]] = []
    real = painting._name_place

    def spy(tip: QPointF, *args: object) -> object:
        done = real(tip, *args)  # type: ignore[arg-type]
        found.append((done[0], tip))
        return done

    monkeypatch.setattr(painting, "_name_place", spy)
    for turn in range(24):
        found.clear()
        lines = [
            GraphLine(f"{name} = {length}e^(i pi {turn + 8 * k}/12)", polar=True)
            for k, (name, length) in enumerate((("z", 4), ("w", 3), ("u", 2.5)))
        ]
        paint(plane(*lines), width=size[0], height=size[1])
        assert len(found) == 3
        room = QRectF(0, 0, *size)
        assert all(room.contains(box) for box, _ in found)
        for (one, _), (other, _) in combinations(found, 2):
            assert not one.intersects(other), turn
        for box, _ in found:
            assert not any(box.contains(tip) for _, tip in found), turn


def test_a_number_far_outside_draws_at_once() -> None:
    far = plane(GraphLine("10^9 + 10^9 i", style=LineStyle.DASHED), "z^2 = 10^16", "w = 10^(-9) i")
    image = paint(far)
    assert near(image, QPointF(320 + 80, 240 - 80), DARK.note_blue, 12)


def test_a_small_picture_has_the_arrows_but_no_names() -> None:
    image = QImage(160, 120, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    look = GraphLook.of(DARK)
    paint_graph(
        painter, QRectF(0, 0, 160, 120), plane("3 + 2i"), look, line_width=1.5, detail=False
    )
    painter.end()
    assert near(image, QPointF(80 + 15, 60 - 10), look.lines["blue"])


def test_a_note_is_as_wide_as_a_plane_with_equal_units_needs() -> None:
    wide = plane("|z| = 2", view=View(-4, 4, -1, 1))
    image = graph_image(wide, GraphLook.of(DARK), 1.0)
    view = wide.as_drawn().view.fitted(image.width(), image.height())
    assert view.equal


# Kept


def test_in_a_note_a_copy_and_the_pdf(qapp: QApplication, tmp_path: Path) -> None:
    graph = replace(plane(GraphLine("z = 2i", polar=True), "|w| < 2", "u^3 = 8"))
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Algebra").id, "Argand").id
    repo.add_node(note, NodeType.IMAGE, "", graph=graph.to_json())
    forest = repo.load_tree(note)
    assert Graph.from_json(forest[0].node.graph or "") == graph
    copied = clipboard.copy_rows(Tree.from_forest(forest), [forest[0].node.id], lambda _: None)
    assert copied is not None and Graph.from_json(copied.nodes[0].graph or "") == graph
    assert "Complex plane" in clipboard.plain_text(copied)
    load_maths_fonts()
    look = PdfLook(
        tokens=paper_tokens(StyleName.DEFAULT, AccentName.OWN),
        family="Arial",
        math_font=math_font_file(),
    )
    write_pdf(forest, tmp_path, tmp_path / "n.pdf", look)
    with open_pdf(tmp_path / "n.pdf") as document:
        text = document[0].get_textpage().get_text_bounded()
    assert "Re" in text and "Im" in text and "π/2" in text

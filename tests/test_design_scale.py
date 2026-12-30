"""One scale for corners and text (task 9.16): nothing in the interface has a size outside
``core/design_scale.py``, no label turns square, text with no rule of its own is on the scale
too, and the import form is made like the other screens."""

from __future__ import annotations

import ast
import re
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtGui import QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFrame,
    QLabel,
    QLineEdit,
    QPushButton,
    QToolButton,
    QWidget,
)
from pytestqt.qtbot import QtBot

import notes_helper.ui
from notes_helper.app import apply_theme
from notes_helper.core import design_scale
from notes_helper.ui.settings.controls import ROW_MIN_HEIGHT
from notes_helper.ui.theme import DARK, LIGHT, build_qss, qss
from notes_helper.ui.themed import app_sheet
from qss_rules import corner, rules
from test_reader_header import App
from test_small_window import SCREENS

UI = Path(notes_helper.ui.__file__).parent
SIZE = re.compile(r"(?:font-size|radius):\s*([^;}]+)")

# What is no part of the interface's own look, and why it keeps a size of its own.
DRAWINGS = {
    "chart/painter.py": "a chart in a note",
    "diagram/painter.py": "a diagram in a note",
    "graph/painter.py": "a graph in a note",
    "reader/pdf_export.py": "a printed page",
    "workshop/card_art.py": "the cards of a concept map, also saved as a picture",
}
OWN_SIZES = {
    "INITIALS_PX": "the letters of a plain cover: a picture",
    "GLYPH_SIZE": "a symbol to pick: it must be read, not match the text",
}


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path, qapp: QApplication) -> Iterator[App]:
    apply_theme(qapp, DARK)
    qapp.setStyleSheet(app_sheet(DARK))
    made = App(qtbot, tmp_path)
    yield made
    made.reader.leave_edit_mode()
    made.window.close()
    qapp.setStyleSheet("")


# Every size comes from the scale


def test_the_scale_is_five_of_each() -> None:
    for sizes in (design_scale.CORNERS, design_scale.TEXT_SIZES):
        values = list(sizes.values())
        assert len(values) == 5 and values == sorted(set(values))


def test_the_style_sheet_names_its_sizes() -> None:
    """``$corner_...``, ``$size_...`` and ``$round_...``: never a number, but 0."""
    for template in (qss._QSS_TEMPLATE.template, qss._GLASS_SOLID.template):
        found = SIZE.findall(template)
        assert found
        wrong = [s for s in found if s != "0" and not re.fullmatch(r"\$(corner|size|round)_\w+", s)]
        assert wrong == []


def _numbers(node: ast.expr) -> list[float]:
    """The bare numbers in ``node`` that are a size by themselves, not a step from one."""
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return [node.value]
    return []


def _own_sizes(source: str) -> list[str]:
    """The corners and text sizes ``source`` paints with that are bare numbers, or a constant
    of the module set to one."""
    tree = ast.parse(source)
    constants: dict[str, float] = {}
    for statement in tree.body:
        if not isinstance(statement, ast.AnnAssign) or statement.value is None:
            continue
        numbers = _numbers(statement.value)
        if numbers and isinstance(statement.target, ast.Name):
            constants[statement.target.id] = numbers[0]
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        name = node.func.attr if isinstance(node.func, ast.Attribute) else ""
        if isinstance(node.func, ast.Name):
            name = node.func.id
        if name in ("drawRoundedRect", "addRoundedRect"):
            sizes = node.args[-2:]
        elif name == "setPixelSize":
            sizes = node.args
        elif name in ("paint_rounded", "SlidingPill"):
            sizes = [node.args[2]]
        elif name in ("_font", "font", "write", "_paint_panel"):  # the size is one of these
            sizes = node.args
        else:
            continue
        for size in sizes:
            if any(number for number in _numbers(size)):
                found.append(f"line {node.lineno}: {name}({ast.unparse(size)})")
            own = constants.get(size.id) if isinstance(size, ast.Name) else None
            if own and ast.unparse(size) not in OWN_SIZES:
                found.append(f"line {node.lineno}: {ast.unparse(size)} = {own:g}")
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            written = [size for size in SIZE.findall(node.value) if re.match(r"\d*[1-9]", size)]
            found += [f"line {node.lineno}: {size}" for size in written]
    return found


def test_what_is_painted_by_hand_is_on_it() -> None:
    wrong = {}
    for path in sorted(UI.rglob("*.py")):
        name = path.relative_to(UI).as_posix()
        if name not in DRAWINGS and (found := _own_sizes(path.read_text(encoding="utf-8"))):
            wrong[name] = found
    assert wrong == {}


def test_a_size_outside_the_scale_is_found() -> None:
    """The test above can fail: each way a size is written."""
    for line in (
        "painter.drawRoundedRect(box, 9, 9)",
        "font.setPixelSize(15)",
        "RADIUS: Final = 7.0\npainter.drawRoundedRect(box, RADIUS, RADIUS)",
        "sheet = 'border-radius: 9px;'",
        "sheet = f'font-size: 15px; {colour}'",
        "paint_rounded(painter, area, 10, draw)",
    ):
        assert _own_sizes(line), line
    assert not _own_sizes("painter.drawRoundedRect(box, design_scale.SMALL, design_scale.SMALL)")


def test_text_with_no_size_of_its_own_is_on_it(qapp: QApplication, qtbot: QtBot) -> None:
    """It was the system's: 12 px on Windows, 13 on a Mac."""
    qapp.setFont(QFont("Segoe UI", 9))
    apply_theme(qapp, DARK)
    plain = QLabel("Notebook")
    qtbot.addWidget(plain)
    plain.show()
    assert plain.fontInfo().pixelSize() == design_scale.BODY
    # macOS has a font for each of these, and a new style sheet brings it back.
    apply_theme(qapp, LIGHT)
    apply_theme(qapp, DARK)
    for made in (QLabel(), QPushButton(), QToolButton(), QCheckBox(), QLineEdit()):
        qtbot.addWidget(made)
        made.ensurePolished()
        assert made.fontInfo().pixelSize() == design_scale.BODY, type(made).__name__


# Round corners


def square(window: QWidget) -> list[str]:
    """The visible widgets of ``window`` whose corner is over half their height or width: Qt
    draws those square."""
    sheet = rules(build_qss(DARK))
    found = set()
    for widget in window.findChildren(QWidget):
        if widget.objectName() == "qt_spinbox_lineedit":
            continue  # the inside of a number box: Qt draws no border there
        if widget.isVisible() and widget.width() and widget.height():
            size, selector = corner(widget, sheet)
            if 2 * size > min(widget.width(), widget.height()):
                found.add(f"{selector}: {size:g} px, on {widget.width()}x{widget.height()}")
    return sorted(found)


@pytest.mark.parametrize("screen", SCREENS)
def test_nothing_turns_square(app: App, screen: str) -> None:
    SCREENS[screen](app)
    QTest.qWait(50)
    assert square(app.window) == []


def test_a_square_row_is_found(qtbot: QtBot) -> None:
    box = QWidget()
    qtbot.addWidget(box)
    row = QFrame(box)
    row.setObjectName("settingRow")
    row.setProperty("place", "only")
    row.resize(400, 47)
    box.show()
    assert len(square(box)) == 1
    row.resize(400, ROW_MIN_HEIGHT)
    assert square(box) == []


# The import form


def test_the_import_form_is_like_the_other_pop_ups(app: App) -> None:
    app.window.show_import(app.book)
    form = app.window.import_screen
    assert form is not None
    for width in (960, 1500):
        app.wide(width)
        QTest.qWait(20)
        assert abs(form.x() - (app.window.width() - form.x() - form.width())) <= 1
        assert form.width() == 640
    # The buttons of a pop-up: all one height, close to that of the fields beside them
    buttons = (form.import_button, form.cancel_button, form.open_button)
    heights = {form.import_button.height()}
    for button in buttons[1:]:  # one of them at a time, under Import
        button.show()
        QTest.qWait(20)
        heights.add(button.height())
        button.hide()
    assert len(heights) == 1
    assert form.choose_button.height() < form.import_button.height()  # it is in a line of text
    assert abs(form.import_button.height() - form.notebook_combo.sizeHint().height()) <= 4
    for button in (form.choose_button, *buttons):
        assert button.fontInfo().pixelSize() == design_scale.BODY

"""Formulas in the bundled maths font (task 7.23): the look (STIX Two, italic letters and
upright digits, the tint only while editing) and typing ``$...$`` with real keys (one undo
step, prices and code left alone, the focus kept on the row)."""

# ruff: noqa: RUF001

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent, QTextCharFormat, QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.core.marks import Format, Mark
from notes_helper.ui.settings import store
from notes_helper.ui.text_formats import (
    MATH_FAMILIES,
    MATH_ITALIC_FAMILIES,
    char_format,
    format_ranges,
    formats_of,
    load_maths_fonts,
)
from test_formatting_ui import Window
from test_formatting_ui import _theme as _theme

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
LINE = "Internal memory is often main memory"
M, C = Format.MATH, Format.CODE


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Window:
    return Window(qtbot, tmp_path)


# The look


def test_the_bundled_stix_fonts_load(qapp: QApplication) -> None:
    families = load_maths_fonts()
    assert "STIX Two Math" in families and "STIX Two Text" in families
    assert MATH_FAMILIES[0] == "STIX Two Math"
    assert MATH_ITALIC_FAMILIES[0] == "STIX Two Text"


def _looks(text: str, *, tint: bool = True) -> list[tuple[str, QTextCharFormat]]:
    ranges = format_ranges(text, (Mark(0, len(text), M),), tint=tint)
    return [(text[r.start : r.start + r.length], QTextCharFormat(r.format)) for r in ranges]


def test_a_formula_has_italic_letters_and_upright_digits_and_operators(
    qapp: QApplication,
) -> None:
    looks = _looks("2x+sin y")
    assert [part for part, _ in looks] == ["2", "x", "+sin ", "y"]
    for part, look in looks:
        italic = part in ("x", "y")
        assert look.fontItalic() is italic, part
        assert look.fontFamilies()[0] == ("STIX Two Text" if italic else "STIX Two Math")
        assert formats_of(look) == {M}  # read back as marks


def test_the_tint_shows_only_while_editing(qapp: QApplication) -> None:
    assert char_format(frozenset({M})).background().style() != Qt.BrushStyle.NoBrush
    assert char_format(frozenset({M}), tint=False).background().style() == Qt.BrushStyle.NoBrush
    # Code keeps its tint everywhere.
    assert char_format(frozenset({C}), tint=False).background().style() != Qt.BrushStyle.NoBrush


# Typing $...$


def _at_end(window: Window, name: str) -> int:
    node_id = window.type_in(name)
    QTest.keyClick(window.focused(), Qt.Key.Key_End)
    return node_id


def test_typing_dollars_makes_a_formula_and_undo_puts_them_back(window: Window) -> None:
    node_id = _at_end(window, LINE)
    QTest.keyClicks(window.focused(), " $x^2$")
    node = window.editor.tree[node_id]
    assert node.content == LINE + " x^2"
    assert node.marks == (Mark(len(LINE) + 1, len(LINE) + 4, M),)
    assert window.editor.session.history.undo_label == "Formula"
    assert window.text_box.textCursor().position() == len(LINE) + 4  # after the formula
    window.assert_editing(node_id)

    QTest.keyClicks(window.focused(), " is")  # typing on is not in the formula
    node = window.editor.tree[node_id]
    assert node.content == LINE + " x^2 is"
    assert node.marks == (Mark(len(LINE) + 1, len(LINE) + 4, M),)


def test_undo_straight_after_brings_the_dollars_back(window: Window) -> None:
    node_id = _at_end(window, LINE)
    QTest.keyClicks(window.focused(), " $y$")
    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)
    node = window.editor.tree[node_id]
    assert node.content == LINE + " $y$"
    assert node.marks == ()
    window.assert_editing(node_id)


def test_the_letters_typed_in_a_formula_stay_italic(window: Window) -> None:
    node_id = _at_end(window, LINE)
    QTest.keyClicks(window.focused(), " $a2$")
    assert window.editor.tree[node_id].content == LINE + " a2"
    QTest.keyClick(window.focused(), Qt.Key.Key_Left)  # into the formula, after "a"
    QTest.keyClicks(window.focused(), "b")  # takes the look of "a" before the restyle
    QTest.keyClick(window.focused(), Qt.Key.Key_Left)
    QTest.keyClicks(window.focused(), "3")  # takes the look of "a", italic, before it
    assert window.editor.tree[node_id].content == LINE + " a3b2"
    doc = window.text_box.document()
    looks = []
    for offset in range(4):  # the look of "a", "3", "b" and "2"
        cursor = QTextCursor(doc)
        cursor.setPosition(len(LINE) + 2 + offset)  # the look of the character before
        looks.append(cursor.charFormat().fontItalic())
    assert looks == [True, False, True, False]


@pytest.mark.parametrize(
    "typed",
    ["costs $5 and $10", "$ x$", "$$", "a lone $"],
)
def test_prices_and_lone_dollars_are_left_alone(window: Window, typed: str) -> None:
    node_id = _at_end(window, LINE)
    QTest.keyClicks(window.focused(), " " + typed)
    node = window.editor.tree[node_id]
    assert node.content == LINE + " " + typed
    assert not any(m.format is M for m in node.marks)


def test_dollars_in_code_are_never_converted(window: Window) -> None:
    node_id = _at_end(window, LINE)
    QTest.keyClicks(window.focused(), " ")
    QTest.keyClick(window.focused(), Qt.Key.Key_C, CTRL | SHIFT)  # code for what comes next
    QTest.keyClicks(window.focused(), "$x$")
    node = window.editor.tree[node_id]
    assert node.content == LINE + " $x$"
    assert not any(m.format is M for m in node.marks)


def test_a_typed_name_inside_a_formula_becomes_its_symbol(window: Window) -> None:
    node_id = _at_end(window, LINE)
    QTest.keyClicks(window.focused(), " $\\sigma$")
    node = window.editor.tree[node_id]
    assert node.content == LINE + " σ"
    assert node.marks == (Mark(len(LINE) + 1, len(LINE) + 2, M),)
    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)  # the dollars first
    assert window.editor.tree[node_id].content == LINE + " $σ$"
    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)  # then the name
    assert window.editor.tree[node_id].content == LINE + " $\\sigma$"
    window.assert_editing(node_id)


def _commit(window: Window, text: str) -> None:
    """Type as an input method does (Microsoft Pinyin): each character committed, with no
    key press the text box sees."""
    for char in text:
        event = QInputMethodEvent("", [])
        event.setCommitString(char)
        QApplication.sendEvent(window.focused(), event)


def test_an_input_method_converts_formulas_and_names_too(window: Window) -> None:
    node_id = _at_end(window, LINE)
    _commit(window, " $\\alpha x$")
    node = window.editor.tree[node_id]
    assert node.content == LINE + " α x"
    assert node.marks == (Mark(len(LINE) + 1, len(LINE) + 4, M),)
    assert window.editor.session.history.undo_label == "Formula"
    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)  # the dollars come back
    assert window.editor.tree[node_id].content == LINE + " $α x$"
    window.assert_editing(node_id)


def test_the_typed_names_setting_turns_it_off(window: Window) -> None:
    window.reader.prefs.set(store.SYMBOL_NAMES, False)
    node_id = _at_end(window, LINE)
    QTest.keyClicks(window.focused(), " $x$")
    assert window.editor.tree[node_id].content == LINE + " $x$"


def test_a_formula_saves_and_is_found_by_search(window: Window) -> None:
    node_id = _at_end(window, LINE)
    QTest.keyClicks(window.focused(), " $q+1$")
    QTest.keyClick(window.focused(), Qt.Key.Key_S, CTRL)
    saved = window.repo.get_node(node_id)
    assert saved is not None
    assert saved.content == LINE + " q+1"
    assert any(m.format is M for m in saved.marks)
    assert node_id in [n.id for n in window.repo.search("q+1")]

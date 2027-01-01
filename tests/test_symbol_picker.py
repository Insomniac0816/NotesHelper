"""The symbol picker and typed LaTeX names in the editor (task 7.22), with real keys and
clicks: the text, one undo step each, the focus back on the row, code left alone, the
setting, and typed symbols found by search."""

# ruff: noqa: RUF001

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QListWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.marks import Format
from notes_helper.core.symbols import SYMBOLS, Group
from notes_helper.core.theme_styles import AccentName, StyleName, resolve
from notes_helper.ui import shortcuts
from notes_helper.ui.editor.symbol_picker import SymbolPickerPopup, has_glyph, symbol_font
from notes_helper.ui.settings import store
from notes_helper.ui.shortcuts import tip_text
from test_formatting_ui import Window
from test_formatting_ui import _theme as _theme
from test_pill import _choose_in_popup

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
LEFT = Qt.MouseButton.LeftButton
LINE = "Internal memory is often main memory"
CACHE = "Cache is another form of internal memory"


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Window:
    return Window(qtbot, tmp_path)


def _at_end(window: Window, name: str) -> int:
    node_id = window.type_in(name)
    QTest.keyClick(window.focused(), Qt.Key.Key_End)
    return node_id


def _open(qtbot: QtBot, window: Window) -> SymbolPickerPopup:
    QTest.keyClick(window.focused(), Qt.Key.Key_G, CTRL | SHIFT)
    qtbot.waitUntil(lambda: window.reader.text_tools.symbol_picker is not None)
    picker = window.reader.text_tools.symbol_picker
    assert picker is not None
    qtbot.waitUntil(lambda: QApplication.focusWidget() is picker.search)
    return picker


def _click_symbol(grid: QListWidget, char: str) -> None:
    for i in range(grid.count()):
        item = grid.item(i)
        if item.text() == char:
            QTest.mouseClick(grid.viewport(), LEFT, pos=grid.visualItemRect(item).center())
            return
    raise AssertionError(f"{char} is not shown")


def test_the_key_is_on_the_shortcuts_card_and_clashes_with_nothing() -> None:
    assert shortcuts.shortcut("symbol").keys == ("Ctrl+Shift+G",)
    assert shortcuts.default_clashes() == []


# Typed names


def test_a_typed_latex_name_becomes_its_symbol_and_undo_puts_it_back(window: Window) -> None:
    node_id = _at_end(window, LINE)
    QTest.keyClicks(window.focused(), " \\sigma ")
    assert window.editor.tree[node_id].content == LINE + " σ "
    assert window.text_box.text == LINE + " σ "
    assert window.text_box.textCursor().position() == len(LINE) + 3  # after the space
    assert window.editor.session.history.undo_label == "Symbol"
    assert window.row(LINE).changed  # the green changed-row mark
    window.assert_editing(node_id)

    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)  # straight after: the name again
    assert window.editor.tree[node_id].content == LINE + " \\sigma "
    window.assert_editing(node_id)
    QTest.keyClicks(window.focused(), "x")  # typing on leaves the name as it is
    assert window.editor.tree[node_id].content == LINE + " \\sigma x"


@pytest.mark.parametrize(
    ("typed", "shown"),
    [
        ("\\Delta.", "Δ."),
        ("\\int)", "∫)"),
        ("\\pm,", "±,"),
        ("\\to ", "→ "),
        ("\\leq ", "≤ "),
        ("\\alpha\\beta ", "αβ "),
        ("\\sigmax ", "\\sigmax "),  # not a name: stays
        ("\\sigma2", "\\sigma2"),  # a digit does not end the name
    ],
)
def test_names_end_at_a_space_or_punctuation(window: Window, typed: str, shown: str) -> None:
    node_id = _at_end(window, CACHE)
    QTest.keyClicks(window.focused(), " " + typed)
    assert window.editor.tree[node_id].content == CACHE + " " + shown


def test_a_name_inside_code_is_never_converted(window: Window) -> None:
    node_id = _at_end(window, LINE)
    QTest.keyClicks(window.focused(), " ")
    QTest.keyClick(window.focused(), Qt.Key.Key_C, CTRL | SHIFT)  # code for what comes next
    QTest.keyClicks(window.focused(), "\\pi ")
    node = window.editor.tree[node_id]
    assert node.content == LINE + " \\pi "
    assert any(m.format is Format.CODE for m in node.marks)


def test_marks_around_a_converted_name_shift(window: Window) -> None:
    node_id = _at_end(window, LINE)
    QTest.keyClick(window.focused(), Qt.Key.Key_B, CTRL)  # bold for what comes next
    QTest.keyClicks(window.focused(), " \\Omega x")
    node = window.editor.tree[node_id]
    assert node.content == LINE + " Ω x"
    bold = [m for m in node.marks if m.format is Format.BOLD]
    assert [(m.start, m.end) for m in bold] == [(len(LINE), len(LINE) + 4)]


def test_the_setting_turns_typed_names_off(window: Window) -> None:
    window.reader.prefs.set(store.SYMBOL_NAMES, False)
    node_id = _at_end(window, LINE)
    QTest.keyClicks(window.focused(), " \\sigma ")
    assert window.editor.tree[node_id].content == LINE + " \\sigma "
    window.reader.prefs.set(store.SYMBOL_NAMES, True)
    QTest.keyClicks(window.focused(), "\\mu ")
    assert window.editor.tree[node_id].content == LINE + " \\sigma μ "


# The picker


def test_the_picker_inserts_with_the_keyboard_and_gives_the_focus_back(
    qtbot: QtBot, window: Window
) -> None:
    node_id = _at_end(window, LINE)
    QTest.keyClicks(window.focused(), " ")
    picker = _open(qtbot, window)
    QTest.keyClicks(picker.search, "sigma")
    assert picker.shown()[0] == "σ"
    QTest.keyClick(picker.search, Qt.Key.Key_Return)
    assert window.editor.tree[node_id].content == LINE + " σ"
    assert window.editor.session.history.undo_label == "Typing"
    assert picker.isVisible()  # it stays open for the next one
    # The arrow keys move through the results while the search keeps the focus.
    QTest.keyClick(picker.search, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is picker.search
    second = picker.current()
    assert second is not None and second != "σ"
    QTest.keyClick(picker.search, Qt.Key.Key_Return)
    assert window.editor.tree[node_id].content == LINE + " σ" + second
    assert picker.recent()[:2] == [second, "σ"]

    QTest.keyClick(picker.search, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: window.reader.text_tools.symbol_picker is None)
    window.assert_editing(node_id)
    assert window.text_box.textCursor().position() == len(LINE) + 3  # after both
    # Each insert is one undo step.
    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)
    assert window.editor.tree[node_id].content == LINE + " σ"
    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)
    assert window.editor.tree[node_id].content == LINE + " "
    window.assert_editing(node_id)


def test_clicking_a_symbol_replaces_the_selection(qtbot: QtBot, window: Window) -> None:
    node_id = window.type_in(CACHE)
    window.select_last_word()  # "memory"
    picker = _open(qtbot, window)
    QTest.mouseClick(picker.group_buttons[Group.ARROWS], LEFT)
    assert picker.group_buttons[Group.ARROWS].isChecked()
    _click_symbol(picker.grid, "⇌")
    assert window.editor.tree[node_id].content == CACHE[:-6] + "⇌"
    QTest.mouseClick(picker.close_button, LEFT)
    qtbot.waitUntil(lambda: window.reader.text_tools.symbol_picker is None)
    window.assert_editing(node_id)
    assert window.text_box.textCursor().position() == len(CACHE) - 5
    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)  # one step: the word is back
    assert window.editor.tree[node_id].content == CACHE


def test_the_recent_row_is_kept_in_the_settings(qtbot: QtBot, window: Window) -> None:
    node_id = _at_end(window, LINE)
    picker = _open(qtbot, window)
    assert picker.recent() == [] and picker.no_recent.isVisible()
    QTest.keyClicks(picker.search, "infinity")
    QTest.keyClick(picker.search, Qt.Key.Key_Return)
    QTest.keyClick(picker.search, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: window.reader.text_tools.symbol_picker is None)
    assert window.reader.prefs.get(store.RECENT_SYMBOLS) == "∞"

    picker = _open(qtbot, window)  # again: Recent holds it, and a click picks it
    assert picker.recent() == ["∞"] and picker.recent_grid.isVisible()
    _click_symbol(picker.recent_grid, "∞")
    assert window.editor.tree[node_id].content == LINE + "∞∞"
    QTest.keyClick(picker.search, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: window.reader.text_tools.symbol_picker is None)
    window.assert_editing(node_id)


def test_symbol_in_the_format_menu_opens_the_picker(qtbot: QtBot, window: Window) -> None:
    node_id = _at_end(window, LINE)
    seen: list[str] = []
    _choose_in_popup("format_symbol", seen)
    QTest.mouseClick(window.reader.toolbar.format_button, LEFT)
    qtbot.waitUntil(lambda: window.reader.text_tools.symbol_picker is not None)
    assert f"Symbol…\t{tip_text('Ctrl+Shift+G')}" in seen
    picker = window.reader.text_tools.symbol_picker
    assert picker is not None
    qtbot.waitUntil(lambda: QApplication.focusWidget() is picker.search)
    QTest.keyClicks(picker.search, "pm")
    QTest.keyClick(picker.search, Qt.Key.Key_Return)
    QTest.keyClick(picker.search, Qt.Key.Key_Escape)
    qtbot.waitUntil(lambda: window.reader.text_tools.symbol_picker is None)
    assert window.editor.tree[node_id].content == LINE + "±"
    window.assert_editing(node_id)


def test_without_a_row_being_typed_in_the_key_says_how(window: Window) -> None:
    window.reader.note_view.setFocus()
    QTest.keyClick(window.reader.note_view, Qt.Key.Key_G, CTRL | SHIFT)
    assert window.reader.text_tools.symbol_picker is None
    assert "click into it" in window.reader.edit_status.text()


def test_typed_symbols_are_found_by_search(window: Window) -> None:
    node_id = _at_end(window, CACHE)
    QTest.keyClicks(window.focused(), " \\sigma ")
    window.assert_editing(node_id)
    assert window.reader.save_edits()
    found = window.repo.search("σ", window.ids["note"])
    assert [n.id for n in found] == [node_id]


# Look


@pytest.mark.parametrize("light", [False, True], ids=["dark", "light"])
@pytest.mark.parametrize("style", list(StyleName))
def test_the_picker_takes_its_colours_from_every_style(
    qtbot: QtBot, qapp: QApplication, style: StyleName, light: bool
) -> None:
    tokens = resolve(style, AccentName.OWN, light=light)
    apply_theme(qapp, tokens)
    picker = SymbolPickerPopup(["σ"], QFont(), None)
    qtbot.addWidget(picker)
    picker.show()
    qtbot.waitExposed(picker)
    assert picker.shown()[0] == "α"
    body = picker.grab().toImage()
    assert body.pixelColor(body.width() // 2, body.height() - 4) == QColor(tokens.surface)
    grid = picker.grid.grab().toImage()  # Greek leaves the grid's last row empty
    empty = grid.pixelColor(grid.width() // 2, grid.height() - 10)
    assert empty == QColor(tokens.surface_sunken)
    picker.close()


def test_every_symbol_has_a_font_that_draws_it() -> None:
    base = QFont()
    missing = [s.char for s in SYMBOLS if not has_glyph(symbol_font(base, s.char), s.char)]
    assert missing == []


def test_its_labels_have_no_strip_behind_them(qtbot: QtBot) -> None:
    picker = SymbolPickerPopup([], QFont())
    qtbot.addWidget(picker)
    picker.show()
    qtbot.waitExposed(picker)
    image = picker.grab().toImage()
    scale = image.devicePixelRatio()

    def colour(x: int, y: int) -> str:
        return image.pixelColor(round(x * scale), round(y * scale)).name()

    behind = colour(6, picker.height() // 2)  # the pop-up's own colour, left of the grid
    labels = [label for label in picker.findChildren(QLabel) if label.isVisible()]
    assert len(labels) == 4  # the title, Recent, no recent symbols yet, the symbol's name
    for label in labels:
        # The right end of a label is empty: only what is behind the text shows there.
        end = label.mapTo(picker, label.rect().topRight())
        assert colour(end.x() - 2, end.y() + 2) == behind, label.text()

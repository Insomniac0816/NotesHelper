"""Typing subscripts and superscripts (task 7.20): the conversion and its toggle back (no
Qt), then Ctrl/Cmd+= and Ctrl/Cmd+Shift+= and the Format menu with real keys and clicks,
one undo step each, the focus and selection kept, and the PDF pane's Ctrl/Cmd+= still
zooming."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from pytestqt.qtbot import QtBot

from notes_helper.core.marks import Format, Mark
from notes_helper.core.scripts import NO_FORM_MESSAGES, SUB, SUPER, Script, convert, plain
from notes_helper.ui import shortcuts
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.shortcuts import tip_text
from test_formatting_ui import Window
from test_formatting_ui import _theme as _theme
from test_original_pdf import _kept_pdf, _ready
from test_pill import _choose_in_popup
from test_reader_screen import Setup, _lecture, _open
from test_reader_screen import setup as setup

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
LEFT = Qt.MouseButton.LeftButton
LINE = "Internal memory is often main memory"
CACHE = "Cache is another form of internal memory"

# Pure conversion


def test_digits_signs_and_brackets_become_scripts_and_back() -> None:
    assert convert("2", Script.SUB).text == "₂"
    assert convert("(n+1)", Script.SUPER).text == "⁽ⁿ⁺¹⁾"
    assert convert("2-", Script.SUPER).text == "²⁻"
    assert convert("4\u2212", Script.SUB).text == "₄₋"  # the minus sign, as imported
    # Every character with a form is already a script: they turn back (a toggle).
    back = convert("²⁻", Script.SUPER)
    assert back.text == "2-" and back.back and not back.no_form
    assert convert("₄", Script.SUB).text == "4"


def test_the_whole_formula_selected_toggles_only_its_scripts() -> None:
    # Only the 2 has a form: once it is a subscript, the key turns it back.
    first = convert("H2O", Script.SUB)
    assert first.text == "H₂O" and first.no_form and not first.back
    second = convert("H₂O", Script.SUB)
    assert second.text == "H2O" and second.back and not second.no_form
    # A mix of normal and script characters becomes all script first.
    assert convert("2²", Script.SUPER).text == "²²"
    # The other kind of script changes kind.
    assert convert("²", Script.SUB).text == "₂"


def test_characters_with_no_form_stay_and_are_reported() -> None:
    letters = convert("x", Script.SUPER)
    assert letters.text == "x" and letters.no_form
    assert convert("n", Script.SUB).text == "n" and convert("n", Script.SUB).no_form
    assert convert("ⁿ", Script.SUB).text == "ⁿ"
    spaced = convert("1 2", Script.SUB)
    assert spaced.text == "₁ ₂" and not spaced.no_form  # a space is not missing a form


def test_every_script_is_one_character_and_turns_back() -> None:
    for table in (SUB, SUPER):
        for normal, script in table.items():
            assert len(script) == 1
            assert plain(script) in (normal, "-")


def test_the_keys_are_on_the_shortcuts_card_and_clash_with_nothing() -> None:
    assert shortcuts.shortcut("subscript").keys == ("Ctrl+=",)
    assert shortcuts.shown_forms(shortcuts.shortcut("superscript")) == ["Ctrl+Shift+="]
    assert shortcuts.default_clashes() == []


# In the editor, with real keys


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Window:
    return Window(qtbot, tmp_path)


def _type_at_end(window: Window, name: str, text: str) -> int:
    node_id = window.type_in(name)
    QTest.keyClick(window.focused(), Qt.Key.Key_End)
    QTest.keyClicks(window.focused(), text)
    return node_id


def _select_back(window: Window, count: int) -> None:
    for _ in range(count):
        QTest.keyClick(window.focused(), Qt.Key.Key_Left, SHIFT)


def test_ctrl_equals_makes_the_selection_a_subscript_as_one_undo_step(window: Window) -> None:
    node_id = _type_at_end(window, LINE, " H2O")
    QTest.keyClick(window.focused(), Qt.Key.Key_Left)  # before the O
    _select_back(window, 1)  # the 2
    before = window.editor.session.history.undo_label
    QTest.keyClick(window.focused(), Qt.Key.Key_Equal, CTRL)
    assert window.editor.tree[node_id].content == LINE + " H₂O"
    assert window.text_box.text == LINE + " H₂O"
    assert window.editor.session.history.undo_label == "Subscript"
    window.assert_editing(node_id)
    assert window.text_box.textCursor().selectedText() == "₂"  # still selected
    row = window.row(LINE)
    assert row.text == LINE + " H₂O" and row.changed  # the green changed-row mark
    assert window.reader.edit_status.text() == ""  # nothing to say

    QTest.keyClick(window.focused(), Qt.Key.Key_Equal, CTRL)  # again: back
    assert window.editor.tree[node_id].content == LINE + " H2O"
    assert window.text_box.textCursor().selectedText() == "2"

    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)  # undo takes one step back
    assert window.editor.tree[node_id].content == LINE + " H₂O"
    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)
    assert window.editor.tree[node_id].content == LINE + " H2O"
    assert window.editor.session.history.undo_label == before  # the typing
    window.assert_editing(node_id)


@pytest.mark.parametrize("key", [Qt.Key.Key_Equal, Qt.Key.Key_Plus])
def test_ctrl_shift_equals_makes_a_superscript(window: Window, key: Qt.Key) -> None:
    # Ctrl+Shift+= comes as Ctrl+Shift++ on most layouts: both work.
    node_id = _type_at_end(window, LINE, " x2")
    _select_back(window, 2)
    QTest.keyClick(window.focused(), key, CTRL | SHIFT)
    assert window.editor.tree[node_id].content == LINE + " x²"
    assert window.editor.session.history.undo_label == "Superscript"
    # The x has no superscript form: it stays, and the status line says so once.
    assert window.reader.edit_status.text() == NO_FORM_MESSAGES[Script.SUPER]
    window.assert_editing(node_id)
    assert window.text_box.textCursor().selectedText() == "x²"


def test_letters_alone_change_nothing_but_are_reported(window: Window) -> None:
    node_id = window.type_in(LINE)
    window.select_last_word()
    QTest.keyClick(window.focused(), Qt.Key.Key_Equal, CTRL)
    assert window.editor.tree[node_id].content == LINE
    assert not window.editor.can_undo
    assert window.reader.edit_status.text() == NO_FORM_MESSAGES[Script.SUB]
    window.assert_editing(node_id)
    assert window.text_box.textCursor().selectedText() == "memory"


def test_marks_on_the_changed_characters_stay(window: Window) -> None:
    node_id = _type_at_end(window, LINE, " SO4")
    _select_back(window, 3)
    QTest.keyClick(window.focused(), Qt.Key.Key_B, CTRL)
    bold = (Mark(len(LINE) + 1, len(LINE) + 4, Format.BOLD),)
    assert window.editor.tree[node_id].marks == bold
    QTest.keyClick(window.focused(), Qt.Key.Key_End)
    _select_back(window, 1)
    QTest.keyClick(window.focused(), Qt.Key.Key_Equal, CTRL)
    assert window.editor.tree[node_id].content == LINE + " SO₄"
    assert window.editor.tree[node_id].marks == bold
    assert window.row(LINE).marks == bold


def test_with_nothing_selected_typed_digits_come_out_as_scripts(window: Window) -> None:
    node_id = _type_at_end(window, LINE, " H")
    QTest.keyClick(window.focused(), Qt.Key.Key_Equal, CTRL)
    assert window.reader.edit_status.text().startswith("Subscript on")
    QTest.keyClicks(window.focused(), "2")
    QTest.keyClick(window.focused(), Qt.Key.Key_Equal, CTRL)  # off again
    assert window.reader.edit_status.text() == "Subscript off."
    QTest.keyClicks(window.focused(), "O ")
    QTest.keyClick(window.focused(), Qt.Key.Key_Equal, CTRL | SHIFT)
    QTest.keyClicks(window.focused(), "n+1")  # the + and the n too; letters stay plain
    assert window.editor.tree[node_id].content == LINE + " H₂O ⁿ⁺¹"
    QTest.keyClick(window.focused(), Qt.Key.Key_Left)  # moving the cursor ends it
    QTest.keyClick(window.focused(), Qt.Key.Key_End)
    QTest.keyClicks(window.focused(), "2")
    assert window.editor.tree[node_id].content == LINE + " H₂O ⁿ⁺¹2"
    window.assert_editing(node_id)


def test_the_format_menu_has_subscript_and_superscript(qtbot: QtBot, window: Window) -> None:
    node_id = _type_at_end(window, LINE, " CO2")
    _select_back(window, 1)
    seen: list[str] = []
    _choose_in_popup("format_subscript", seen)
    QTest.mouseClick(window.reader.toolbar.format_button, LEFT)
    qtbot.waitUntil(lambda: window.editor.tree[node_id].content.endswith("CO₂"))
    assert (
        f"Subscript\t{tip_text('Ctrl+=')}" in seen
        and f"Superscript\t{tip_text('Ctrl+Shift+=')}" in seen
    )
    assert window.editor.session.history.undo_label == "Subscript"
    window.assert_editing(node_id)  # the menu gave the focus back to the text
    assert window.text_box.textCursor().selectedText() == "₂"


def test_typed_h2o_is_found_by_search(window: Window) -> None:
    node_id = _type_at_end(window, CACHE, " H2O")
    QTest.keyClick(window.focused(), Qt.Key.Key_Left)
    _select_back(window, 1)
    QTest.keyClick(window.focused(), Qt.Key.Key_Equal, CTRL)
    window.assert_editing(node_id)
    assert window.reader.save_edits()
    found = window.repo.search("H₂O", window.ids["note"])
    assert [n.id for n in found] == [node_id]
    assert window.repo.search("H2O", window.ids["note"]) == []


def test_without_a_row_being_typed_in_the_key_says_how(window: Window) -> None:
    window.reader.note_view.setFocus()
    QTest.keyClick(window.reader.note_view, Qt.Key.Key_Equal, CTRL)
    assert "click into it" in window.reader.edit_status.text()


def test_ctrl_equals_in_the_pdf_zooms_and_leaves_the_note(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _kept_pdf(setup, ids["note"])
    _open(setup, ids)
    _ready(qtbot, setup.reader)
    reader = setup.reader
    assert reader.enter_edit_mode()
    reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    assert reader.note_view.edit(ids[LINE])
    pane = reader.pdf_pane
    pane.focus_page()
    zoom = pane.zoom
    QTest.keyClick(pane.area, Qt.Key.Key_Equal, CTRL)
    assert pane.zoom > zoom
    editor = reader.editor
    assert editor is not None and not editor.can_undo
    assert reader.edit_status.text() == ""

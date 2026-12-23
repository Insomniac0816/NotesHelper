"""Highlights in edit mode (task 6.16), driven with real clicks and keys: the Highlight
popover and Ctrl/Cmd+Shift+H over selected text and selected rows, one undo step each,
the focus back in the note, Save and reopen, and the fixed Default text-colour swatch."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.core.marks import HIGHLIGHTS, Format, Mark
from notes_helper.core.model import Style
from notes_helper.ui.editor.toolbar import NoColourSwatch
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.shortcuts import tip_text
from notes_helper.ui.text_formats import char_format, read_marks
from notes_helper.ui.theme import DARK, LIGHT
from notes_helper.ui.theme.tokens import ThemeTokens
from test_formatting_ui import (  # noqa: F401 (fixtures)
    CACHE,
    CTRL,
    LEFT,
    LINE,
    SHIFT,
    Window,
    _middle,
    _theme,
)
from test_pill import _choose_in_popup

Y, G, BL, P, OR = HIGHLIGHTS
B = Format.BOLD


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Window:
    return Window(qtbot, tmp_path)


def _word(text: str, fmt: Format) -> tuple[Mark, ...]:
    return (Mark(len(text) - 6, len(text), fmt),)


def _choose(qtbot: QtBot, window: Window, colour: Format | None) -> None:
    """Open the Highlight popover with a click and click ``colour``'s swatch in it."""
    bar = window.reader.toolbar
    QTest.mouseClick(bar.highlight_button, LEFT)
    qtbot.waitUntil(bar.highlight_popover.isVisible)
    QTest.mouseClick(bar.highlight_swatches[colour], LEFT)
    assert not bar.highlight_popover.isVisible()


def _close(a: QColor, b: QColor, tolerance: int = 60) -> bool:
    return abs(a.red() - b.red()) + abs(a.green() - b.green()) + abs(a.blue() - b.blue()) <= (
        tolerance
    )


def _key(window: Window) -> None:
    QTest.keyClick(window.focused(), Qt.Key.Key_H, CTRL | SHIFT)


def test_each_colour_highlights_the_selected_text_from_the_button(
    qtbot: QtBot, window: Window
) -> None:
    node_id = window.type_in(CACHE)
    window.select_last_word()
    for colour in HIGHLIGHTS:
        _choose(qtbot, window, colour)
        assert window.editor.tree[node_id].marks == _word(CACHE, colour)
        assert window.editor.session.history.undo_label == "Highlight"
        window.assert_editing(node_id)  # the focus went back to the text
        assert window.text_box.textCursor().selectedText() == "memory"
        assert read_marks(window.text_box.document()) == _word(CACHE, colour)
        assert window.row(CACHE).marks == _word(CACHE, colour)  # the row draws it too
    _choose(qtbot, window, None)  # No highlight
    assert window.editor.tree[node_id].marks == ()
    window.assert_editing(node_id)


def test_the_key_applies_the_last_colour_or_takes_the_highlight_away(
    qtbot: QtBot, window: Window
) -> None:
    node_id = window.type_in(CACHE)
    window.select_last_word()
    _key(window)  # yellow first
    assert window.editor.tree[node_id].marks == _word(CACHE, Y)
    window.assert_editing(node_id)
    _key(window)  # fully highlighted: off
    assert window.editor.tree[node_id].marks == ()
    window.assert_editing(node_id)

    _choose(qtbot, window, P)
    _key(window)
    assert window.editor.tree[node_id].marks == ()
    _key(window)  # the last colour chosen
    assert window.editor.tree[node_id].marks == _word(CACHE, P)
    window.assert_editing(node_id)


def test_highlight_in_the_format_menu_acts_like_the_key(qtbot: QtBot, window: Window) -> None:
    node_id = window.type_in(CACHE)
    window.select_last_word()
    seen: list[str] = []
    _choose_in_popup("format_highlight", seen)
    QTest.mouseClick(window.reader.toolbar.format_button, LEFT)
    qtbot.waitUntil(lambda: bool(window.editor.tree[node_id].marks))
    assert seen[-3:] == [
        f"Highlight\t{tip_text('Ctrl+Shift+H')}",
        "Hide in study mode",  # 6.17's eye
        "Callout",  # 8.13
    ]
    assert window.editor.tree[node_id].marks == _word(CACHE, Y)
    window.assert_editing(node_id)


def test_each_change_is_one_undo_step_that_redo_brings_back(window: Window) -> None:
    node_id = window.type_in(CACHE)
    window.select_last_word()
    QTest.keyClick(window.focused(), Qt.Key.Key_B, CTRL)
    _key(window)
    both = (Mark(len(CACHE) - 6, len(CACHE), B), Mark(len(CACHE) - 6, len(CACHE), Y))
    assert window.editor.tree[node_id].marks == both
    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)
    assert window.editor.tree[node_id].marks == _word(CACHE, B)  # only the highlight went
    window.assert_editing(node_id)
    QTest.keyClick(window.focused(), Qt.Key.Key_Y, CTRL)
    assert window.editor.tree[node_id].marks == both
    window.assert_editing(node_id)
    assert node_id in window.reader.note_view.changed_ids  # the green change bar


def test_the_key_on_selected_rows_highlights_their_whole_text(window: Window) -> None:
    QTest.mouseClick(
        window.row(CACHE), LEFT, Qt.KeyboardModifier.NoModifier, _middle(window, CACHE)
    )
    window.reader.note_view.close_editor()
    QTest.mouseClick(window.row(LINE), LEFT, CTRL, _middle(window, LINE))
    window.reader.note_view.close_editor()
    focused = window.focused()
    assert isinstance(focused, NodeRow)
    _key(window)
    tree = window.editor.tree
    assert tree[window.ids[CACHE]].marks == (Mark(0, len(CACHE), Y),)
    assert tree[window.ids[LINE]].marks == (Mark(0, len(LINE), Y),)
    after = window.focused()
    assert isinstance(after, NodeRow) and after.node_id == focused.node_id  # focus kept
    QTest.keyClick(after, Qt.Key.Key_Z, CTRL)  # one step for both
    assert window.editor.tree[window.ids[CACHE]].marks == ()
    assert window.editor.tree[window.ids[LINE]].marks == ()


def test_highlights_survive_save_and_show_after_reopening(qtbot: QtBot, window: Window) -> None:
    node_id = window.type_in(CACHE)
    window.select_last_word()
    _choose(qtbot, window, G)
    QTest.keyClick(window.focused(), Qt.Key.Key_S, CTRL)
    assert window.reader.editor is None  # saved, out of edit mode
    (root,) = window.repo.load_tree(window.ids["note"])
    stored = next(i.node for i in root.walk() if i.node.id == node_id)
    assert stored.marks == _word(CACHE, G)
    assert window.row(CACHE).marks == stored.marks  # the reading view draws it
    book = window.repo.list_notebooks()[0]
    assert window.reader.show_notebook(book.id, window.ids["note"])  # open it again
    assert window.row(CACHE).marks == _word(CACHE, G)


def test_typing_paste_takes_the_format_where_it_lands(window: Window) -> None:
    """As text colour: pasted text is plain text and takes the look of the place it goes."""
    node_id = window.type_in(LINE)
    QApplication.clipboard().setText("new")
    QTest.keyClick(window.focused(), Qt.Key.Key_End)
    QTest.keyClick(window.focused(), Qt.Key.Key_V, CTRL)
    assert window.editor.tree[node_id].content == LINE + "new"
    assert window.editor.tree[node_id].marks == ()


def test_swatches_never_take_the_focus(window: Window) -> None:
    bar = window.reader.toolbar
    assert list(bar.highlight_swatches) == [*HIGHLIGHTS, None]
    for swatch in bar.highlight_swatches.values():
        assert swatch.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert bar.highlight_swatches[None].toolTip() == "No highlight"
    assert isinstance(bar.highlight_swatches[None], NoColourSwatch)


def test_the_default_swatch_looks_like_no_colour_and_clears_it(
    qtbot: QtBot, window: Window
) -> None:
    node_id = window.type_in(CACHE)
    bar = window.reader.toolbar
    default = bar.swatches[None]
    assert isinstance(default, NoColourSwatch)
    assert default.toolTip() == "Default colour"
    QTest.mouseClick(bar.colour_button, LEFT)
    qtbot.waitUntil(bar.colour_popover.isVisible)
    # Hollow and crossed by a slash: the middle is the slash's colour, a point off the
    # slash inside the square is not filled (no accent fill any more).
    image = default.grab().toImage()
    scale = image.width() / default.width()

    def near(x: float, y: float) -> list[QColor]:
        cx, cy = round(x * scale), round(y * scale)
        return [image.pixelColor(cx + dx, cy + dy) for dx in (-1, 0, 1) for dy in (-1, 0, 1)]

    assert any(_close(c, QColor(DARK.danger)) for c in near(14.5, 14.5))  # on the slash
    inside = near(10, 10)  # above the slash, inside the square
    assert not any(_close(c, QColor(DARK.danger)) for c in inside)
    assert not any(_close(c, QColor(DARK.accent)) for c in inside)
    QTest.mouseClick(bar.swatches["red"], LEFT)
    assert window.editor.tree[node_id].style == Style(colour="red")
    QTest.mouseClick(bar.colour_button, LEFT)
    qtbot.waitUntil(bar.colour_popover.isVisible)
    QTest.mouseClick(default, LEFT)
    assert window.editor.tree[node_id].style == Style()
    window.assert_editing(node_id)


def test_highlight_colours_come_from_the_theme(window: Window) -> None:
    from notes_helper.app import apply_theme

    themes: tuple[ThemeTokens, ...] = (DARK, LIGHT)
    for tokens in themes:
        apply_theme(QApplication.instance(), tokens)  # type: ignore[arg-type]
        for colour in HIGHLIGHTS:
            look = char_format(frozenset({colour}))
            assert look.background().color().name() == getattr(tokens, colour.value)
    apply_theme(QApplication.instance(), DARK)  # type: ignore[arg-type]


def test_a_mouse_drag_shows_plainly_which_words_are_selected(window: Window) -> None:
    """Selected text is drawn on the strong accent, over a highlight too, so a drag that
    took (or missed) words shows at a glance."""
    node_id = window.type_in(CACHE)
    window.select_last_word()
    _key(window)  # "memory" highlighted
    box = window.text_box
    QTest.keyClick(box, Qt.Key.Key_Home)
    start = box.cursorRect(box.textCursor()).center()
    cursor = box.textCursor()
    cursor.setPosition(len(CACHE))
    end = box.cursorRect(cursor).center()
    viewport = box.viewport()
    QTest.mousePress(viewport, LEFT, Qt.KeyboardModifier.NoModifier, start)
    QTest.mouseMove(viewport, end)
    QTest.mouseRelease(viewport, LEFT, Qt.KeyboardModifier.NoModifier, end)
    assert box.textCursor().selectedText() == CACHE
    assert window.editor.tree[node_id].content == CACHE  # a drag, not a move

    image = viewport.grab().toImage()
    scale = image.width() / viewport.width()
    accent = QColor(DARK.accent)
    for x in (start.x() + 4, (start.x() + end.x()) // 2, end.x() - 4):  # plain and highlighted
        column = [
            image.pixelColor(round(x * scale), round(y * scale))
            for y in range(start.y() - 6, start.y() + 7)
        ]
        assert sum(_close(c, accent) for c in column) >= 4, x

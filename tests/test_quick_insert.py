"""Quick insert shortcuts (task 6.6), with real keys.

Ctrl/Cmd+Alt and a digit inserts a chapter, heading, block, line or picture after the
selected row, the cursor in the new row. Typing "# " at the very start of a row makes it
a heading, as one undo step after the typing: undo brings the "# " back. No other
Markdown trigger: "1. ", "- " and "> " stay text. A key that AltGr turns into a character
(Windows reports AltGr as Ctrl+Alt) types it instead of inserting.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core import toolbar
from notes_helper.core.editing import heading_mark
from notes_helper.core.model import NodeType
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.theme import DARK
from test_reader_screen import Setup, _lecture, _open, _reader

LINE = "Internal memory is often main memory"
HEADING = "1. Key Characteristics of Computer Memory"
CTRL = Qt.KeyboardModifier.ControlModifier
ALT = Qt.KeyboardModifier.AltModifier
NONE = Qt.KeyboardModifier.NoModifier
DIGITS = {
    NodeType.CHAPTER: Qt.Key.Key_1,
    NodeType.HEADING: Qt.Key.Key_2,
    NodeType.BLOCK: Qt.Key.Key_3,
    NodeType.LINE: Qt.Key.Key_4,
    NodeType.IMAGE: Qt.Key.Key_5,
}


# The rule


@pytest.mark.parametrize("kind", [NodeType.CHAPTER, NodeType.BLOCK, NodeType.LINE])
def test_hash_space_makes_a_text_row_a_heading(kind: NodeType) -> None:
    assert heading_mark("# Enzymes", kind) == "Enzymes"
    assert heading_mark("# ", kind) == ""


@pytest.mark.parametrize("kind", [NodeType.HEADING, NodeType.IMAGE, NodeType.TABLE])
def test_hash_space_leaves_headings_captions_and_tables(kind: NodeType) -> None:
    assert heading_mark("# Enzymes", kind) is None


@pytest.mark.parametrize("text", ["1. Enzymes", "- Enzymes", "> Enzymes", "#Enzymes", " # x"])
def test_no_other_markdown_trigger(text: str) -> None:
    assert heading_mark(text, NodeType.BLOCK) is None


def test_every_insert_key_is_ctrl_alt_and_a_digit() -> None:
    assert toolbar.INSERT_KEYS == {
        NodeType.CHAPTER: "Ctrl+Alt+1",
        NodeType.HEADING: "Ctrl+Alt+2",
        NodeType.BLOCK: "Ctrl+Alt+3",
        NodeType.LINE: "Ctrl+Alt+4",
        NodeType.IMAGE: "Ctrl+Alt+5",
    }
    assert set(toolbar.INSERT_KEYS) <= set(dict(toolbar.INSERT_TYPES))  # each in Insert too


# In the reader


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Setup:
    repo = Repository(connect(tmp_path / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    return Setup(repo, tmp_path, settings, _reader(qtbot, repo, tmp_path, settings))


def _edit(setup: Setup) -> tuple[dict[str, int], NoteEditor]:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup, ids)
    assert setup.reader.enter_edit_mode()
    editor = setup.reader.editor
    assert editor is not None
    return ids, editor


def _press(key: Qt.Key, mods: Qt.KeyboardModifier = NONE) -> None:
    widget = QApplication.focusWidget()
    assert widget is not None
    QTest.keyClick(widget, key, mods)


def _type(text: str) -> None:
    widget = QApplication.focusWidget()
    assert widget is not None
    QTest.keyClicks(widget, text)


def _click_text(setup: Setup, node_id: int) -> None:
    """Click the row's text: typing in it, at the click."""
    row = setup.reader.note_view.row(node_id)
    assert row is not None
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, NONE, row.outline_rect().center().toPoint())


def _typing_in(setup: Setup) -> tuple[int, InlineEditor]:
    """The row the keyboard focus is typing in, and the text box."""
    view = setup.reader.note_view
    focused = QApplication.focusWidget()
    assert isinstance(focused, InlineEditor), focused
    assert focused is view.editor and focused.isVisible()
    assert view.editing_row is not None
    return view.editing_row.node_id, focused


def _new_id(editor: NoteEditor, before: set[int]) -> int:
    (new_id,) = [n.id for n in editor.tree.walk() if n.id not in before]
    return new_id


@pytest.mark.parametrize(
    "kind", [NodeType.CHAPTER, NodeType.HEADING, NodeType.BLOCK, NodeType.LINE]
)
@pytest.mark.parametrize("typing", [False, True], ids=["row", "typing"])
def test_each_insert_key_adds_its_type_after_the_row(
    setup: Setup, kind: NodeType, typing: bool
) -> None:
    ids, editor = _edit(setup)
    _click_text(setup, ids[LINE])
    if not typing:
        _press(Qt.Key.Key_Escape)
    before = {n.id for n in editor.tree.walk()}

    _press(DIGITS[kind], CTRL | ALT)

    new_id = _new_id(editor, before)
    new, line = editor.tree[new_id], editor.tree[ids[LINE]]
    assert new.type is kind and new.content == "" and new.source_page is None
    assert new.parent_id == line.parent_id and new.position == line.position + 1
    assert _typing_in(setup)[0] == new_id  # the cursor is in the new row
    assert editor.tree[ids[LINE]].content == LINE  # nothing typed into the old one

    _type("Enzymes")
    assert editor.tree[new_id].content == "Enzymes"
    _press(Qt.Key.Key_Z, CTRL)
    _press(Qt.Key.Key_Z, CTRL)
    assert new_id not in editor.tree
    view = setup.reader.note_view
    focused = QApplication.focusWidget()
    assert focused is view or (focused is not None and view.isAncestorOf(focused))


def test_the_image_key_picks_a_picture(
    setup: Setup, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ids, editor = _edit(setup)
    file = tmp_path / "diagram.png"
    image = QImage(40, 20, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    assert image.save(str(file))
    asked: list[str] = []

    def pick(*args: object, **_kwargs: object) -> tuple[str, str]:
        asked.append(str(args[1]))
        return str(file), ""

    monkeypatch.setattr(QFileDialog, "getOpenFileName", pick)
    _click_text(setup, ids[LINE])
    _press(Qt.Key.Key_Escape)
    before = {n.id for n in editor.tree.walk()}

    _press(DIGITS[NodeType.IMAGE], CTRL | ALT)

    assert asked == ["Insert image"]
    assert editor.tree[_new_id(editor, before)].type is NodeType.IMAGE


def test_insert_keys_do_nothing_outside_edit_mode(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup, ids)
    setup.reader.note_view.setFocus()
    before = setup.repo.load_tree(ids["note"])
    _press(Qt.Key.Key_2, CTRL | ALT)
    assert setup.repo.load_tree(ids["note"]) == before
    assert setup.reader.editor is None


def test_insert_menu_items_show_their_keys(setup: Setup) -> None:
    tips = {b.text(): b.toolTip() for b in setup.reader.toolbar.insert_popover.buttons()}
    assert "Ctrl+Alt+1" in tips["+ Chapter"] or "⌥⌘1" in tips["+ Chapter"]
    assert tips["+ Image"].startswith("Insert an image (")
    assert "T" in tips["+ Table"]


def test_hash_space_turns_a_new_block_into_a_heading_and_undo_brings_it_back(
    setup: Setup,
) -> None:
    ids, editor = _edit(setup)
    _click_text(setup, ids[LINE])
    before = {n.id for n in editor.tree.walk()}
    _press(DIGITS[NodeType.BLOCK], CTRL | ALT)
    block_id = _new_id(editor, before)

    _type("# ")
    node = editor.tree[block_id]
    assert node.type is NodeType.HEADING and node.content == ""
    row_id, box = _typing_in(setup)
    assert row_id == block_id and box.toPlainText() == "" and box.position == 0

    _type("Enzymes")
    assert editor.tree[block_id].content == "Enzymes"
    _press(Qt.Key.Key_Z, CTRL)  # the typing after the conversion
    assert editor.tree[block_id].type is NodeType.HEADING
    _press(Qt.Key.Key_Z, CTRL)  # the conversion: the typed "# " is back
    node = editor.tree[block_id]
    assert node.type is NodeType.BLOCK and node.content == "# "
    assert _typing_in(setup)[0] == block_id
    _press(Qt.Key.Key_Z, CTRL | Qt.KeyboardModifier.ShiftModifier)  # redo
    assert editor.tree[block_id].type is NodeType.HEADING


def test_hash_space_before_existing_text_keeps_the_text(setup: Setup) -> None:
    ids, editor = _edit(setup)
    _click_text(setup, ids[LINE])
    _press(Qt.Key.Key_Home)
    _type("# ")
    node = editor.tree[ids[LINE]]
    assert node.type is NodeType.HEADING and node.content == LINE
    row_id, box = _typing_in(setup)
    assert row_id == ids[LINE] and box.position == 0
    _press(Qt.Key.Key_Z, CTRL)
    node = editor.tree[ids[LINE]]
    assert node.type is NodeType.LINE and node.content == f"# {LINE}"


def test_hash_space_in_a_heading_stays_text(setup: Setup) -> None:
    ids, editor = _edit(setup)
    _click_text(setup, ids[HEADING])
    _press(Qt.Key.Key_Home)
    _type("# ")
    assert editor.tree[ids[HEADING]].content == f"# {HEADING}"


def test_hash_space_later_in_the_row_stays_text(setup: Setup) -> None:
    ids, editor = _edit(setup)
    _click_text(setup, ids[LINE])
    _press(Qt.Key.Key_End)
    _type(" # ")
    node = editor.tree[ids[LINE]]
    assert node.type is NodeType.LINE and node.content == f"{LINE} # "


@pytest.mark.parametrize("mark", ["1. ", "- ", "> "])
def test_list_and_quote_marks_stay_plain_text(setup: Setup, mark: str) -> None:
    ids, editor = _edit(setup)
    _click_text(setup, ids[LINE])
    before = {n.id for n in editor.tree.walk()}
    _press(DIGITS[NodeType.LINE], CTRL | ALT)
    line_id = _new_id(editor, before)
    _type(f"{mark}Enzymes")
    node = editor.tree[line_id]
    assert node.type is NodeType.LINE and node.content == f"{mark}Enzymes"
    assert len(editor.tree) == len(before) + 1


def test_altgr_digit_types_its_character_instead_of_inserting(setup: Setup) -> None:
    """A French keyboard's AltGr+3 is "#", reported on Windows as Ctrl+Alt+3."""
    ids, editor = _edit(setup)
    _click_text(setup, ids[LINE])
    _press(Qt.Key.Key_End)
    count = len(editor.tree)
    _, box = _typing_in(setup)
    QTest.sendKeyEvent(QTest.KeyAction.Click, box, Qt.Key.Key_3, "#", CTRL | ALT)
    assert len(editor.tree) == count
    assert editor.tree[ids[LINE]].content == f"{LINE}#"

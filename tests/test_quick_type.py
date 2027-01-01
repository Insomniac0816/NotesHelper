"""Quick type switch (task 8.3), with real keys.

Ctrl+Shift and a digit (Control+Shift on macOS) makes the selected rows chapters,
headings, blocks or lines, as one undo step. Pictures, tables and equations stay as they
are, and the keyboard focus stays on the row, in the text if it was being typed in.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QSettings, Qt
from PySide6.QtGui import QInputMethodEvent, QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core import toolbar
from notes_helper.core.model import NodeType
from notes_helper.core.table import Table
from notes_helper.db import Repository, connect
from notes_helper.ui import shortcuts
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.theme import DARK
from test_reader_screen import Setup, _lecture, _open, _reader

BLOCK = "Location"
REFERS = "Refers to whether memory is internal or external"
LINE = "Internal memory is often main memory"
CHILD = "Registers are local memory"
CACHE = "Cache is another form of internal memory"
PICTURE = "Memory hierarchy"
TABLE = Table.new().to_json()
EQUATION = "x^2"

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
META = Qt.KeyboardModifier.MetaModifier
NONE = Qt.KeyboardModifier.NoModifier
HELD = (META if shortcuts.is_mac() else CTRL) | SHIFT
DIGITS = {
    NodeType.CHAPTER: Qt.Key.Key_1,
    NodeType.HEADING: Qt.Key.Key_2,
    NodeType.BLOCK: Qt.Key.Key_3,
    NodeType.LINE: Qt.Key.Key_4,
}


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    shortcuts.set_custom({})
    qapp.setStyleSheet("")


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Setup:
    repo = Repository(connect(tmp_path / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    return Setup(repo, tmp_path, settings, _reader(qtbot, repo, tmp_path, settings))


def _read(setup: Setup) -> dict[str, int]:
    """The lecture, with a table and an equation at the end of its first block."""
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    for kind, text in ((NodeType.TABLE, TABLE), (NodeType.EQUATION, EQUATION)):
        ids[text] = setup.repo.add_node(ids["note"], kind, text, parent_id=ids[BLOCK]).id
    _open(setup, ids)
    return ids


def _edit(setup: Setup) -> tuple[dict[str, int], NoteEditor]:
    ids = _read(setup)
    assert setup.reader.enter_edit_mode()
    editor = setup.reader.editor
    assert editor is not None
    return ids, editor


def _row(setup: Setup, node_id: int) -> NodeRow:
    row = setup.reader.note_view.row(node_id)
    assert row is not None
    return row


def _click(setup: Setup, node_id: int, mods: Qt.KeyboardModifier = NONE) -> None:
    row = _row(setup, node_id)
    point: QPoint = row.outline_rect().center().toPoint()
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, mods, point)


def _press(key: Qt.Key, mods: Qt.KeyboardModifier = NONE) -> None:
    widget = QApplication.focusWidget()
    assert widget is not None
    QTest.keyClick(widget, key, mods)


def _switch(kind: NodeType) -> None:
    _press(DIGITS[kind], HELD)


# The keys


def test_each_type_the_chooser_lists_has_a_key() -> None:
    kinds = [kind for kind, _ in toolbar.BLOCK_TYPES]
    assert list(toolbar.TYPE_KEYS) == list(toolbar.MAC_TYPE_KEYS) == kinds
    assert list(toolbar.TYPE_KEYS.values()) == [f"Ctrl+Shift+{n}" for n in range(1, 5)]
    for kind in kinds:
        name = shortcuts.type_name(kind)
        assert shortcuts.can_record(name)
        assert shortcuts.check_keys(name, shortcuts.keys(name)[0]) is None


@pytest.mark.parametrize("mac", [False, True], ids=["windows", "mac"])
def test_the_keys_clash_with_nothing(monkeypatch: pytest.MonkeyPatch, mac: bool) -> None:
    monkeypatch.setattr(shortcuts, "is_mac", lambda: mac)
    assert shortcuts.default_clashes() == []
    # Cmd+Shift+3 and 4 take screenshots on macOS.
    assert shortcuts.tip_keys("type_block") == ("⌃⇧3" if mac else "Ctrl+Shift+3")


def _pressed(key: Qt.Key, mods: Qt.KeyboardModifier, native: int, text: str = "") -> QKeyEvent:
    return QKeyEvent(QEvent.Type.KeyPress, key, mods, 0, native, 0, text)


@pytest.mark.parametrize(
    ("mac", "native"), [(False, (0x31, 0x32, 0x33, 0x34)), (True, (0x12, 0x13, 0x14, 0x15))]
)
def test_a_digit_with_shift_is_read_as_the_digit(
    monkeypatch: pytest.MonkeyPatch, mac: bool, native: tuple[int, ...]
) -> None:
    """Shift+1 is reported as "!" (Shift+2 as a quote on a UK keyboard): the same key."""
    monkeypatch.setattr(shortcuts, "is_mac", lambda: mac)
    typed = (Qt.Key.Key_Exclam, Qt.Key.Key_QuoteDbl, Qt.Key.Key_NumberSign, Qt.Key.Key_Dollar)
    held, prefix = (META | SHIFT, "Meta+Shift") if mac else (CTRL | SHIFT, "Ctrl+Shift")
    for n, (key, code) in enumerate(zip(typed, native, strict=True), start=1):
        event = _pressed(key, held, code)
        assert shortcuts.event_keys(event) == f"{prefix}+{n}"
        problem = shortcuts.check_keys("outline", shortcuts.event_keys(event))
        assert problem is not None and "already used by “Change to" in problem


def test_other_keys_are_read_as_before() -> None:
    assert shortcuts.event_keys(_pressed(Qt.Key.Key_Exclam, SHIFT, 0x31)) == "Shift+!"
    assert shortcuts.event_keys(_pressed(Qt.Key.Key_BraceLeft, CTRL | SHIFT, 0xDB)) == (
        "Ctrl+Shift+{"
    )
    assert shortcuts.event_keys(_pressed(Qt.Key.Key_1, CTRL, 0x31)) == "Ctrl+1"


# In the reader


@pytest.mark.parametrize("kind", list(DIGITS))
@pytest.mark.parametrize("typing", [False, True], ids=["row", "typing"])
def test_each_key_changes_the_row_and_keeps_the_focus(
    setup: Setup, kind: NodeType, typing: bool
) -> None:
    ids, editor = _edit(setup)
    view = setup.reader.note_view
    # A line, which has a child; for the line key, a block.
    text = BLOCK if kind is NodeType.LINE else LINE
    node_id = ids[text]
    _click(setup, node_id)
    if typing:
        _press(Qt.Key.Key_Home)
        _press(Qt.Key.Key_Right)
    else:
        _press(Qt.Key.Key_Escape)
    before = editor.tree
    children = [n.id for n in before.children(node_id)]
    assert children

    _switch(kind)

    node = editor.tree[node_id]
    assert node.type is kind and node.content == text
    assert [n.id for n in editor.tree.children(node_id)] == children
    assert setup.reader.tools.selected_ids() == (node_id,)
    focused = QApplication.focusWidget()
    if typing:
        assert isinstance(focused, InlineEditor) and focused is view.editor
        assert view.editing_row is _row(setup, node_id)
        assert focused.textCursor().position() == 1
        _press(Qt.Key.Key_X)  # typing goes on where it was
        assert editor.tree[node_id].content == f"{text[0]}x{text[1:]}"
        _press(Qt.Key.Key_Z, CTRL)
    else:
        assert focused is _row(setup, node_id) and view.editing_row is None
    _press(Qt.Key.Key_Z, CTRL)
    assert editor.tree == before and not editor.can_undo


def test_a_selection_is_one_undo_step_and_skips_what_has_no_text_type(setup: Setup) -> None:
    ids, editor = _edit(setup)
    _click(setup, ids[REFERS])
    for text in (LINE, CACHE, TABLE, EQUATION, PICTURE):
        _click(setup, ids[text], CTRL)
    chosen = setup.reader.tools.selected_ids()
    assert set(chosen) == {ids[t] for t in (REFERS, LINE, CACHE, TABLE, EQUATION, PICTURE)}
    focused = QApplication.focusWidget()
    assert focused is _row(setup, ids[PICTURE])
    before = editor.tree

    _switch(NodeType.HEADING)

    for text in (REFERS, LINE, CACHE):
        assert editor.tree[ids[text]].type is NodeType.HEADING
    for text in (TABLE, EQUATION, PICTURE, CHILD):
        assert editor.tree[ids[text]] == before[ids[text]]
    assert setup.reader.tools.selected_ids() == chosen
    assert QApplication.focusWidget() is _row(setup, ids[PICTURE])

    _press(Qt.Key.Key_Z, CTRL)
    assert editor.tree == before and not editor.can_undo


@pytest.mark.parametrize("text", [PICTURE, TABLE, EQUATION], ids=["picture", "table", "equation"])
@pytest.mark.parametrize("kind", list(DIGITS))
def test_a_picture_table_or_equation_keeps_its_type_and_the_focus(
    setup: Setup, text: str, kind: NodeType
) -> None:
    ids, editor = _edit(setup)
    _click(setup, ids[text], CTRL)  # selected, not typed in
    assert setup.reader.tools.selected_ids() == (ids[text],)
    focused, before = QApplication.focusWidget(), editor.tree
    assert focused is not None
    _switch(kind)
    assert editor.tree == before and not editor.can_undo
    assert QApplication.focusWidget() is focused


def test_the_same_type_changes_nothing(setup: Setup) -> None:
    ids, editor = _edit(setup)
    _click(setup, ids[LINE])
    focused, before = QApplication.focusWidget(), editor.tree
    _switch(NodeType.LINE)
    assert editor.tree == before and not editor.can_undo
    assert QApplication.focusWidget() is focused


def test_the_keys_do_nothing_while_reading(setup: Setup) -> None:
    ids = _read(setup)
    _click(setup, ids[LINE])
    before = setup.repo.load_tree(ids["note"])
    for kind in DIGITS:
        _switch(kind)
    assert setup.repo.load_tree(ids["note"]) == before
    assert setup.reader.editor is None


def test_a_mark_from_an_input_method_is_typed(setup: Setup) -> None:
    """Microsoft Pinyin commits "!" as text, not as a key press: it is only typed."""
    ids, editor = _edit(setup)
    _click(setup, ids[LINE])
    _press(Qt.Key.Key_End)
    box = QApplication.focusWidget()
    assert isinstance(box, InlineEditor)
    event = QInputMethodEvent()
    event.setCommitString("!")
    QApplication.sendEvent(box, event)
    node = editor.tree[ids[LINE]]
    assert node.type is NodeType.LINE and node.content == f"{LINE}!"
    _switch(NodeType.HEADING)  # and the keys still work after it
    assert editor.tree[ids[LINE]].type is NodeType.HEADING
    assert QApplication.focusWidget() is box


def test_the_type_chooser_shows_the_keys_as_recorded(setup: Setup) -> None:
    ids, editor = _edit(setup)
    _click(setup, ids[LINE])
    menu = setup.reader.toolbar.type_button.menu()
    menu.aboutToShow.emit()
    shown = dict(a.text().split("\t") for a in menu.actions() if "\t" in a.text())
    assert shown == {
        label: shortcuts.tip_keys(shortcuts.type_name(kind)) for kind, label in toolbar.BLOCK_TYPES
    }

    shortcuts.set_custom({"type_heading": "Ctrl+Alt+H"})
    menu.aboutToShow.emit()
    assert menu.actions()[1].text() == f"Heading\t{shortcuts.tip_text('Ctrl+Alt+H')}"
    _switch(NodeType.HEADING)  # the old key is free
    assert editor.tree[ids[LINE]].type is NodeType.LINE
    _press(Qt.Key.Key_H, CTRL | Qt.KeyboardModifier.AltModifier)
    assert editor.tree[ids[LINE]].type is NodeType.HEADING

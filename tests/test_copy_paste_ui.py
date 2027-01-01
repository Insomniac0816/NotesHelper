"""Copy, cut and paste rows in the reader (task 6.5), with real keys.

Checks the "Done when" list: copy and paste within and across notes keeps types, style
and children with new ids; a paste is one undo step, and undo removes the copied picture
files; ``source_page`` is kept in the same note only; other apps get plain text, and text
from them becomes rows; Ctrl/Cmd+Shift+F10 opens the row menu while typing, keeping the
focus on that row. Also: cut within a note is a move, and typing keeps text copy.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPoint, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core import clipboard
from notes_helper.core.history import SetStyle
from notes_helper.core.model import NodeType, Style
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.theme import DARK
from test_reader_screen import Setup, _lecture, _open, _reader

LOCATION = "Location"
CAPACITY = "Capacity"
LINE = "Internal memory is often main memory"
REGISTERS = "Registers are local memory"
PICTURE = "Memory hierarchy"

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Setup:
    repo = Repository(connect(tmp_path / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    QApplication.clipboard().clear()
    return Setup(repo, tmp_path, settings, _reader(qtbot, repo, tmp_path, settings))


def _two_notes(setup: Setup) -> tuple[dict[str, int], dict[str, int]]:
    book = setup.repo.create_notebook("General Notes")
    first = _lecture(setup.repo, book.id)
    second = _lecture(setup.repo, book.id, "Chapter 5 Cache")
    return first, second


def _editor(setup: Setup) -> NoteEditor:
    editor = setup.reader.editor
    assert editor is not None
    return editor


def _edit_note(setup: Setup, ids: dict[str, int]) -> NoteEditor:
    _open(setup, ids)
    assert setup.reader.enter_edit_mode()
    return _editor(setup)


def _select(setup: Setup, node_id: int) -> None:
    """Click the row, then Escape to stop typing: selected and focused, not typed in."""
    view = setup.reader.note_view
    view.reveal(node_id)
    row = view.row(node_id)
    assert row is not None
    rect = row.outline_rect()
    QTest.mouseClick(
        row,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
        QPoint(round(rect.center().x()), round(rect.center().y())),
    )
    _press(Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier)
    assert setup.reader.tools.selected_ids() == (node_id,)
    assert _focused_row_id(setup) == node_id
    assert view.editor is None or not view.editor.hasFocus()


def _focused_row_id(setup: Setup) -> int | None:
    view = setup.reader.note_view
    widget = QApplication.focusWidget()
    if widget is not None and widget is view.editor and view.editing_row is not None:
        return view.editing_row.node_id
    while widget is not None and widget is not view:
        if widget in view.rows():
            return widget.node_id
        widget = widget.parentWidget()
    return None


def _press(key: Qt.Key, mods: Qt.KeyboardModifier = CTRL) -> None:
    widget = QApplication.focusWidget()
    assert widget is not None
    QTest.keyClick(widget, key, mods)


def _subtree(tree: Tree, node_id: int) -> list[tuple[object, ...]]:
    """What a copy keeps of a subtree: depth, type, text, style, marks."""
    top = tree.subtree(node_id)
    depth = {node_id: 0}
    out: list[tuple[object, ...]] = []
    for node in top:
        if node.id != node_id:
            assert node.parent_id is not None
            depth[node.id] = depth[node.parent_id] + 1
        out.append((depth[node.id], node.type, node.content, node.style, node.marks))
    return out


# Within a note


def test_copy_and_paste_in_the_note_keeps_the_subtree_with_new_ids(setup: Setup) -> None:
    ids, _ = _two_notes(setup)
    editor = _edit_note(setup, ids)
    editor.session.push(SetStyle(ids[LOCATION], Style(size="large", colour="red")))
    editor.show()
    before = editor.tree
    _select(setup, ids[LOCATION])
    _press(Qt.Key.Key_C)
    assert editor.tree == before  # copying changes nothing
    data = QApplication.clipboard().mimeData()
    assert data is not None and data.hasFormat(clipboard.MIME_TYPE)
    assert data.text().splitlines()[:3] == [
        LOCATION,
        "  Refers to whether memory is internal or external",
        f"  {LINE}",
    ]

    _press(Qt.Key.Key_V)
    tree = editor.tree
    location = tree[ids[LOCATION]]
    pasted = tree.children(location.parent_id)[location.position + 1]
    assert pasted.id < 0 and pasted.id not in before
    assert _subtree(tree, pasted.id) == _subtree(before, ids[LOCATION])
    assert pasted.style == Style(size="large", colour="red")
    assert {n.source_page for n in tree.subtree(pasted.id)} == {3, 4}  # same note: kept
    # The pasted rows are selected, the first with the focus, to paste again or move.
    assert setup.reader.tools.selected_ids() == (pasted.id,)
    assert _focused_row_id(setup) == pasted.id

    _press(Qt.Key.Key_Z)  # one undo step takes the whole paste back
    assert editor.tree == before
    assert _focused_row_id(setup) is not None


def test_cut_and_paste_in_the_note_moves_the_rows(setup: Setup) -> None:
    ids, _ = _two_notes(setup)
    editor = _edit_note(setup, ids)
    before = editor.tree
    _select(setup, ids[LINE])
    _press(Qt.Key.Key_X)
    assert ids[LINE] not in editor.tree and ids[REGISTERS] not in editor.tree
    assert _focused_row_id(setup) is not None  # on the nearest row still shown

    _select(setup, ids[CAPACITY])
    _press(Qt.Key.Key_V)
    tree = editor.tree
    moved = tree[ids[LINE]]  # the same ids: a move, pages kept
    assert moved.parent_id == tree[ids[CAPACITY]].parent_id
    assert moved.position == tree[ids[CAPACITY]].position + 1
    assert tree[ids[REGISTERS]].parent_id == ids[LINE]
    assert moved.source_page == before[ids[LINE]].source_page
    assert len(tree) == len(before)
    assert _focused_row_id(setup) == ids[LINE]

    _press(Qt.Key.Key_V)  # again: now a copy, with new ids
    assert len(editor.tree) == len(before) + 2

    for _ in range(3):  # paste, move, cut: one step each
        _press(Qt.Key.Key_Z)
    assert editor.tree == before


def test_typing_in_a_row_keeps_text_copy_and_paste(setup: Setup) -> None:
    ids, _ = _two_notes(setup)
    editor = _edit_note(setup, ids)
    assert setup.reader.note_view.edit(ids[LOCATION], 0)
    typing = setup.reader.note_view.editor
    assert typing is not None and typing.hasFocus()
    QTest.keyClick(typing, Qt.Key.Key_End, SHIFT)  # select "Location"
    before = editor.tree
    _press(Qt.Key.Key_C)
    data = QApplication.clipboard().mimeData()
    assert data is not None and not data.hasFormat(clipboard.MIME_TYPE)
    assert data.text() == LOCATION
    assert editor.tree == before and typing.hasFocus()


# Across notes, pictures


def test_paste_into_another_note_copies_pictures_and_undo_removes_them(
    setup: Setup,
) -> None:
    first, second = _two_notes(setup)
    stored = f"notes/{first['note']}/images/a.png"
    (setup.folder / stored).parent.mkdir(parents=True, exist_ok=True)
    (setup.folder / stored).write_bytes(b"\x89PNG picture bytes")

    source = _edit_note(setup, first)
    copied_from = source.tree
    _select(setup, first[CAPACITY])
    _press(Qt.Key.Key_C)
    assert setup.reader.save_edits()

    target = _edit_note(setup, second)
    before = target.tree
    _select(setup, second[LOCATION])
    _press(Qt.Key.Key_V)
    tree = target.tree
    location = tree[second[LOCATION]]
    pasted = tree.children(location.parent_id)[location.position + 1]
    assert pasted.id not in copied_from
    assert _subtree(tree, pasted.id) == _subtree(copied_from, first[CAPACITY])
    assert {n.note_id for n in tree.subtree(pasted.id)} == {second["note"]}
    assert {n.source_page for n in tree.subtree(pasted.id)} == {None}  # another note
    image = next(n for n in tree.subtree(pasted.id) if n.type is NodeType.IMAGE)
    assert image.image_path is not None
    assert image.image_path.startswith(f"notes/{second['note']}/images/")
    copy = setup.folder / image.image_path
    assert copy.read_bytes() == b"\x89PNG picture bytes"

    _press(Qt.Key.Key_Z)
    assert target.tree == before and not copy.exists()
    _press(Qt.Key.Key_Y)
    assert copy.exists()
    assert setup.reader.save_edits()
    stored_tree = Tree.from_forest(setup.repo.load_tree(second["note"]))
    assert len(stored_tree) == len(before) + 3
    assert copy.exists()


def test_cut_into_another_note_is_a_delete_there_and_a_copy_here(setup: Setup) -> None:
    first, second = _two_notes(setup)
    source = _edit_note(setup, first)
    _select(setup, first[LINE])
    _press(Qt.Key.Key_X)
    assert first[LINE] not in source.tree
    assert setup.reader.save_edits()

    target = _edit_note(setup, second)
    before = target.tree
    _select(setup, second[CAPACITY])
    _press(Qt.Key.Key_V)
    pasted = [n for n in target.tree.walk() if n.id not in before]
    assert [(n.content, n.source_page) for n in pasted] == [(LINE, None), (REGISTERS, None)]
    assert all(n.id < 0 for n in pasted)


# Other apps


def test_text_from_another_app_becomes_blocks(setup: Setup) -> None:
    ids, _ = _two_notes(setup)
    editor = _edit_note(setup, ids)
    before = editor.tree
    QApplication.clipboard().setText("• First point\n\nSecond point\n")
    _select(setup, ids[LOCATION])
    _press(Qt.Key.Key_V)
    pasted = [n for n in editor.tree.walk() if n.id not in before]
    assert [(n.type, n.content, n.parent_id) for n in pasted] == [
        (NodeType.BLOCK, "First point", before[ids[LOCATION]].parent_id),
        (NodeType.BLOCK, "Second point", before[ids[LOCATION]].parent_id),
    ]
    assert setup.reader.tools.selected_ids() == tuple(n.id for n in pasted)
    _press(Qt.Key.Key_Z)
    assert editor.tree == before


def test_foreign_data_in_our_mime_type_falls_back_to_its_text(setup: Setup) -> None:
    ids, _ = _two_notes(setup)
    editor = _edit_note(setup, ids)
    data = QMimeData()
    data.setData(clipboard.MIME_TYPE, b"not rows")
    data.setText("Just text")
    QApplication.clipboard().setMimeData(data)
    _select(setup, ids[LOCATION])
    _press(Qt.Key.Key_V)
    assert any(n.content == "Just text" and n.type is NodeType.BLOCK for n in editor.tree.walk())


def test_row_keys_do_nothing_when_reading(setup: Setup) -> None:
    ids, _ = _two_notes(setup)
    _open(setup, ids)
    QApplication.clipboard().setText("unchanged")
    row = setup.reader.note_view.row(ids[LOCATION])
    assert row is not None
    setup.reader.note_view.focus_row(row)
    _press(Qt.Key.Key_C)
    assert QApplication.clipboard().text() == "unchanged"
    assert not setup.reader.tools.copy_rows() and not setup.reader.tools.paste_rows()


# The row menu while typing


def test_ctrl_shift_f10_opens_the_row_menu_while_typing(setup: Setup) -> None:
    ids, _ = _two_notes(setup)
    _edit_note(setup, ids)
    view = setup.reader.note_view
    assert view.edit(ids[LINE], 3)
    typing = view.editor
    assert typing is not None and typing.hasFocus()
    seen: list[str] = []

    def close(tries: int = 50) -> None:
        popup = QApplication.activePopupWidget()
        if not isinstance(popup, QMenu):
            if tries:
                QTimer.singleShot(20, lambda: close(tries - 1))
            return
        seen.extend(a.objectName() or a.text() for a in popup.actions())
        QTest.keyClick(popup, Qt.Key.Key_Escape)

    QTimer.singleShot(0, close)
    _press(Qt.Key.Key_F10, CTRL | SHIFT)
    assert "togglePill" in seen  # the row menu, not the text menu
    assert view.editor is typing and typing.hasFocus()  # still typing in that row
    assert _focused_row_id(setup) == ids[LINE]
    assert typing.textCursor().position() == 3


def test_the_row_menu_shortcut_is_listed() -> None:
    from notes_helper.core.guide import guide_shortcuts
    from notes_helper.ui import shortcuts

    assert shortcuts.keys("row_menu") == ("Ctrl+Shift+F10",)
    assert {"copy_rows", "cut_rows", "paste_rows", "row_menu"} <= guide_shortcuts()
    assert {"copy_rows", "cut_rows", "paste_rows", "row_menu"} <= {
        s.name for s in shortcuts.SHORTCUTS
    }

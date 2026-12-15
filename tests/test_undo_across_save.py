"""Undo across Save in the reader (task 6.10).

Checks the "Done when" list with real input: after Save, entering edit mode again lets
Ctrl/Cmd+Z undo past the Save and redo works; undoing past a Save says "(before last
Save)" on the Undo button's label and in the edit bar; Cancel still goes back to the last
Save; a version restore or any other change outside edit mode drops the kept history; and
the focus ends on the row an undo changed.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.history import SetContent
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.theme import DARK
from test_reader_screen import Setup, _lecture, _open, _reader

CACHE = "Cache is another form of internal memory"
LINE = "Internal memory is often main memory"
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
    return Setup(repo, tmp_path, settings, _reader(qtbot, repo, tmp_path, settings))


def _start(setup: Setup) -> dict[str, int]:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup, ids)
    _enter(setup)
    return ids


def _enter(setup: Setup) -> NoteEditor:
    """The pencil, clicked."""
    reader = setup.reader
    QTest.mouseClick(reader.edit_button, Qt.MouseButton.LeftButton)
    editor = reader.editor
    assert editor is not None
    return editor


def _focused() -> QWidget:
    widget = QApplication.focusWidget()
    assert widget is not None
    return widget


def _key(key: Qt.Key, mods: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:
    """A key pressed wherever the focus is, as the student would."""
    QTest.keyClick(_focused(), key, mods)


def _box(setup: Setup, node_id: int, position: int | None = None) -> InlineEditor:
    assert setup.reader.note_view.edit(node_id, position)
    box = setup.reader.note_view.editor
    assert box is not None
    return box


def _stored(setup: Setup, note_id: int) -> list[str]:
    return [n.content for n in Tree.from_forest(setup.repo.load_tree(note_id)).walk()]


def _undo_tip(setup: Setup) -> str:
    return setup.reader.undo_button.toolTip()


def _focus_on(setup: Setup, node_id: int) -> None:
    """The cursor is in the row ``node_id``: typing goes on there."""
    box = setup.reader.note_view.editor
    assert box is not None and box.node_id == node_id
    assert _focused() is box


def test_undo_steps_back_past_save_and_redo_comes_back(setup: Setup) -> None:
    ids = _start(setup)
    note_id = ids["note"]
    reader = setup.reader
    box = _box(setup, ids[CACHE])
    QTest.keyClicks(box, " too")
    _key(Qt.Key.Key_S, CTRL)
    assert not reader.is_editing()
    assert CACHE + " too" in _stored(setup, note_id)

    editor = _enter(setup)
    assert reader.undo_button.isEnabled() and not reader.redo_button.isEnabled()
    assert _undo_tip(setup).startswith("Undo Typing (before last Save) (")
    _key(Qt.Key.Key_Z, CTRL)  # "too"
    assert editor.tree[ids[CACHE]].content == CACHE + " "
    assert reader.edit_status.text() == "Undo Typing (before last Save)"
    _focus_on(setup, ids[CACHE])
    _key(Qt.Key.Key_Z, CTRL)  # the space
    assert editor.tree[ids[CACHE]].content == CACHE
    _focus_on(setup, ids[CACHE])
    assert not reader.undo_button.isEnabled()
    assert _undo_tip(setup).startswith("Undo (")

    _key(Qt.Key.Key_Z, CTRL | SHIFT)
    _key(Qt.Key.Key_Z, CTRL | SHIFT)
    assert editor.tree[ids[CACHE]].content == CACHE + " too"
    _focus_on(setup, ids[CACHE])
    _key(Qt.Key.Key_Z, CTRL)
    _key(Qt.Key.Key_S, CTRL)
    assert CACHE + " " in _stored(setup, note_id)  # each Save is stored


def test_new_rows_saved_with_real_ids_can_be_undone_after_save(setup: Setup) -> None:
    ids = _start(setup)
    note_id = ids["note"]
    reader = setup.reader
    before = _stored(setup, note_id)
    _box(setup, ids[LINE], 9)
    _key(Qt.Key.Key_Return)  # a new row, stored on Save under a real id
    QTest.keyClicks(_focused(), "new ")
    _key(Qt.Key.Key_S, CTRL)
    assert "new memory is often main memory" in _stored(setup, note_id)

    editor = _enter(setup)
    assert all(n.id > 0 for n in editor.tree.walk())
    while reader.undo_button.isEnabled():
        _key(Qt.Key.Key_Z, CTRL)
    assert [n.content for n in editor.tree.walk()] == before
    _focus_on(setup, ids[LINE])  # the split taken back: the cursor in the row it joined
    _key(Qt.Key.Key_S, CTRL)
    assert _stored(setup, note_id) == before

    editor = _enter(setup)  # and forward again, past that Save
    while reader.redo_button.isEnabled():
        _key(Qt.Key.Key_Z, CTRL | SHIFT)
    assert "new memory is often main memory" in [n.content for n in editor.tree.walk()]
    _key(Qt.Key.Key_S, CTRL)
    assert "new memory is often main memory" in _stored(setup, note_id)


def test_a_new_edit_after_undoing_past_save_clears_redo(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    QTest.keyClicks(_box(setup, ids[CACHE]), " too")
    _key(Qt.Key.Key_S, CTRL)
    _enter(setup)
    _key(Qt.Key.Key_Z, CTRL)
    assert reader.redo_button.isEnabled()
    QTest.keyClicks(_focused(), "X")
    assert not reader.redo_button.isEnabled()
    assert _undo_tip(setup).startswith("Undo Typing (")
    assert "before last Save" not in _undo_tip(setup)
    _key(Qt.Key.Key_Z, CTRL)  # the X: after the Save, so the message goes
    assert reader.edit_status.text() == ""
    _key(Qt.Key.Key_Z, CTRL)
    assert reader.edit_status.text() == "Undo Typing (before last Save)"


def test_cancel_still_goes_back_to_the_last_save(setup: Setup) -> None:
    ids = _start(setup)
    note_id = ids["note"]
    reader = setup.reader
    QTest.keyClicks(_box(setup, ids[CACHE]), " too")
    _key(Qt.Key.Key_S, CTRL)
    saved = _stored(setup, note_id)

    _enter(setup)
    _key(Qt.Key.Key_Z, CTRL)
    _key(Qt.Key.Key_Z, CTRL)
    QTest.mouseClick(reader.cancel_button, Qt.MouseButton.LeftButton)
    assert not reader.is_editing()
    assert _stored(setup, note_id) == saved
    row = reader.note_view.row(ids[CACHE])
    assert row is not None and row.text == CACHE + " too"

    editor = _enter(setup)  # the history as it was at the Save
    assert _undo_tip(setup).startswith("Undo Typing (before last Save) (")
    assert not reader.redo_button.isEnabled()
    _key(Qt.Key.Key_Z, CTRL)
    assert editor.tree[ids[CACHE]].content == CACHE + " "


def test_a_version_restore_drops_the_kept_history(setup: Setup) -> None:
    ids = _start(setup)
    note_id = ids["note"]
    reader = setup.reader
    QTest.keyClicks(_box(setup, ids[CACHE]), " too")
    _key(Qt.Key.Key_S, CTRL)
    first = setup.repo.list_versions(note_id)[-1]
    assert reader.restore_version(first.id)
    _enter(setup)
    assert not reader.undo_button.isEnabled() and not reader.redo_button.isEnabled()

    # Restoring the version the note already is drops it too.
    QTest.keyClicks(_box(setup, ids[LINE]), "!")
    _key(Qt.Key.Key_S, CTRL)
    latest = setup.repo.list_versions(note_id)[0]
    assert reader.restore_version(latest.id)
    _enter(setup)
    assert not reader.undo_button.isEnabled()


def test_any_change_outside_edit_mode_drops_the_kept_history(setup: Setup) -> None:
    ids = _start(setup)
    note_id = ids["note"]
    reader = setup.reader
    QTest.keyClicks(_box(setup, ids[CACHE]), " too")
    _key(Qt.Key.Key_S, CTRL)

    # Something else wrote the note (a backup restore, another window...).
    tree = Tree.from_forest(setup.repo.load_tree(note_id))
    setup.repo.save_tree(note_id, SetContent(ids[LINE], "changed").apply(tree))
    reader.reload_note()
    _enter(setup)
    assert not reader.undo_button.isEnabled()
    QTest.mouseClick(reader.cancel_button, Qt.MouseButton.LeftButton)

    # A rename from the sidebar, outside edit mode, is a change too.
    QTest.keyClicks(_box_after_enter(setup, ids[CACHE]), "!")
    _key(Qt.Key.Key_S, CTRL)
    setup.repo.update_note(note_id, title="Renamed elsewhere")
    reader.reload_note()
    _enter(setup)
    assert not reader.undo_button.isEnabled()


def _box_after_enter(setup: Setup, node_id: int) -> InlineEditor:
    _enter(setup)
    return _box(setup, node_id)


def test_a_resumed_draft_drops_the_kept_history(setup: Setup) -> None:
    ids = _start(setup)
    note_id = ids["note"]
    reader = setup.reader
    QTest.keyClicks(_box(setup, ids[CACHE]), " too")
    _key(Qt.Key.Key_S, CTRL)
    editor = _enter(setup)
    QTest.keyClicks(_box(setup, ids[LINE]), "!")
    editor.autosave_now()
    reader.leave_edit_mode()  # what the side rail does
    assert setup.repo.load_draft(note_id) is not None
    reader.show_notebook(setup.repo.list_notebooks()[0].id, note_id)  # resumes the draft
    resumed = reader.editor
    assert resumed is not None and resumed.tree[ids[LINE]].content == LINE + "!"
    assert not reader.undo_button.isEnabled()


def test_a_pasted_picture_undone_before_save_comes_back_by_redo(setup: Setup) -> None:
    ids = _start(setup)
    note_id = ids["note"]
    reader = setup.reader
    assert reader.note_view.edit(ids[CACHE])
    image = QImage(40, 20, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    assert reader.insert_picture(image)
    editor = reader.editor
    assert editor is not None
    (picture,) = [n for n in editor.tree.walk() if n.id < 0 and n.image_path]
    assert picture.image_path is not None
    file = setup.folder / picture.image_path
    assert file.exists()
    _key(Qt.Key.Key_Z, CTRL)
    assert not file.exists()
    _key(Qt.Key.Key_S, CTRL)

    _enter(setup)
    _key(Qt.Key.Key_Z, CTRL | SHIFT)  # redo, past the Save
    assert file.exists()
    _key(Qt.Key.Key_S, CTRL)
    stored = Tree.from_forest(setup.repo.load_tree(note_id))
    assert any(n.image_path == picture.image_path for n in stored.walk())
    assert file.exists()

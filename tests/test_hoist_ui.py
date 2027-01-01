"""Hoisting in the reader and edit mode (task 6.2).

Checks the "Done when" list: hoisting shows only the branch, reading and editing, and the
breadcrumb, Escape and Alt+Left lead back out; the hoist keys clash with no other key;
undo, Save and Cancel behave the same while hoisted; deleting the hoisted node leaves the
reader on its parent. Also: search stays in the branch and says what is outside, Enter in
the hoisted node's text makes a first child, and the hoist is kept with the view state.
"""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QSettings, Qt, QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui import shortcuts
from notes_helper.ui.reader.focus_mode import HOIST_KEYS, STEP_OUT_KEYS
from notes_helper.ui.theme import DARK
from test_reader_screen import Setup, _lecture, _open, _reader

# Focus mode keys: Alt+arrow, and Option+Cmd+arrow on macOS (Option+arrow moves by word).
HOIST_MODS = (
    Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ControlModifier
    if sys.platform == "darwin"
    else Qt.KeyboardModifier.AltModifier
)

TITLE = "Chapter 4 Memory"
HEADING = "1. Key Characteristics of Computer Memory"
LOCATION = "Location"
CAPACITY = "Capacity"
INTERNAL = "Internal memory is often main memory"
REGISTERS = "Registers are local memory"
REFERS = "Refers to whether memory is internal or external"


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
    return ids


def _shown(setup: Setup) -> list[str]:
    return [row.text for row in setup.reader.note_view.rows()]


def _crumbs(setup: Setup) -> list[str]:
    bar = setup.reader.hoist_bar
    return [b.text() for b in bar.crumbs] + [bar.current_label.text()]


def _stored(setup: Setup, note_id: int) -> Tree:
    return Tree.from_forest(setup.repo.load_tree(note_id))


# Reading


def test_hoisting_shows_only_the_branch_and_the_breadcrumb_leads_out(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    assert not reader.hoist_bar.isVisible()
    assert reader.focus_mode.hoist(ids[LOCATION])
    assert _shown(setup)[0] == LOCATION
    assert HEADING not in _shown(setup) and CAPACITY not in _shown(setup)
    assert REGISTERS in _shown(setup)
    assert reader.hoist_bar.isVisible()
    assert _crumbs(setup) == [TITLE, TITLE, HEADING[:31] + "…", LOCATION]  # note, chapter, ...

    reader.hoist_bar.crumbs[2].click()  # the heading: hoist there
    assert reader.note_view.hoist == ids[HEADING]
    assert CAPACITY in _shown(setup) and TITLE not in _shown(setup)
    reader.hoist_bar.crumbs[0].click()  # the note's title: the whole note
    assert reader.note_view.hoist is None and not reader.hoist_bar.isVisible()
    assert _shown(setup)[0] == TITLE


def test_the_header_button_hoists_the_focused_row(setup: Setup) -> None:
    ids = _start(setup)
    view = setup.reader.note_view
    row = view.row(ids[CAPACITY])
    assert row is not None
    view.focus_row(row)
    setup.reader.hoist_button.click()
    assert view.hoist == ids[CAPACITY]


def _focused_row_id(setup: Setup) -> int | None:
    """The node of the row holding the keyboard focus, or None (focus off the rows)."""
    widget = QApplication.focusWidget()
    view = setup.reader.note_view
    while widget is not None and widget is not view:
        if widget in view.rows():
            return widget.node_id
        widget = widget.parentWidget()
    return None


def test_clicking_a_row_then_the_button_hoists_it(qtbot: QtBot, setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    row = reader.note_view.row(ids[CAPACITY])
    assert row is not None
    QTest.mouseClick(row, Qt.MouseButton.LeftButton)  # real clicks: the focus moves as in use
    QTest.mouseClick(reader.hoist_button, Qt.MouseButton.LeftButton)
    assert reader.note_view.hoist == ids[CAPACITY]
    assert _focused_row_id(setup) == ids[CAPACITY]  # the keyboard carries on in the branch


def test_the_button_with_no_row_chosen_hoists_nothing(setup: Setup) -> None:
    _start(setup)
    reader = setup.reader
    reader.search.setFocus()
    QTest.mouseClick(reader.hoist_button, Qt.MouseButton.LeftButton)
    assert reader.note_view.hoist is None


def test_the_keys_hoist_and_step_out(setup: Setup) -> None:
    ids = _start(setup)
    view = setup.reader.note_view
    row = view.row(ids[LOCATION])
    assert row is not None
    view.focus_row(row)
    QTest.keyClick(row, Qt.Key.Key_Right, HOIST_MODS)
    assert view.hoist == ids[LOCATION]
    focused = QApplication.focusWidget()
    assert focused is not None
    QTest.keyClick(focused, Qt.Key.Key_Left, HOIST_MODS)
    assert view.hoist == ids[HEADING]


def test_escape_steps_out_one_level(setup: Setup) -> None:
    ids = _start(setup)
    view = setup.reader.note_view
    setup.reader.focus_mode.hoist(ids[INTERNAL])
    view.setFocus()
    QTest.keyClick(view, Qt.Key.Key_Escape)
    assert view.hoist == ids[LOCATION]
    row = view.row(ids[INTERNAL])
    assert row is not None and row.hasFocus()  # the focus stays on where the student was
    QTest.keyClick(row, Qt.Key.Key_Escape)
    assert view.hoist == ids[HEADING]


def test_the_row_menu_hoists_and_steps_out(setup: Setup) -> None:
    ids = _start(setup)
    view = setup.reader.note_view
    row = view.row(ids[LOCATION])
    assert row is not None
    menu = view.menus.row_menu(row)
    actions = {a.text().split("\t")[0]: a for a in menu.actions() if not a.isSeparator()}
    assert set(actions) == {"Focus on section", "Make a flashcard"}  # task 8.8
    actions["Focus on section"].trigger()
    assert view.hoist == ids[LOCATION]
    row = view.row(ids[INTERNAL])
    assert row is not None
    menu = view.menus.row_menu(row)
    actions = {a.text().split("\t")[0]: a for a in menu.actions() if not a.isSeparator()}
    assert set(actions) == {
        "Focus on section",
        "Step out one level",
        "Leave focus mode",
        "Make a flashcard",
    }
    actions["Leave focus mode"].trigger()
    assert view.hoist is None


def test_the_row_menu_is_deleted_once_closed(setup: Setup) -> None:
    """One menu is made for every opening: they must not pile up in a long session, and
    the focus goes back to the row each time (task 7.1)."""
    ids = _start(setup)
    view = setup.reader.note_view
    row = view.row(ids[LOCATION])
    assert row is not None
    view.focus_row(row)
    opened: list[QMenu] = []

    def close(tries: int = 50) -> None:
        popup = QApplication.activePopupWidget()
        if not isinstance(popup, QMenu):
            if tries:
                QTimer.singleShot(20, lambda: close(tries - 1))
            return
        opened.append(popup)
        QTest.keyClick(popup, Qt.Key.Key_Escape)

    for _ in range(3):
        QTimer.singleShot(0, close)
        focused = QApplication.focusWidget()
        assert focused is not None
        QTest.keyClick(
            focused,
            Qt.Key.Key_F10,
            Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier,
        )
        assert QApplication.focusWidget() is row
    assert len(opened) == 3
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    assert view.findChildren(QMenu) == []


def test_the_hoist_keys_clash_with_no_other_key() -> None:
    """In the shortcut table since task 6.15, and no other action has their keys."""
    assert shortcuts.shortcut("hoist").keys == HOIST_KEYS
    assert shortcuts.shortcut("step_out").keys == STEP_OUT_KEYS
    taken = {
        QKeySequence(key).toString()
        for shortcut in shortcuts.SHORTCUTS
        if shortcut.name not in ("hoist", "step_out")
        for key in shortcut.keys
    }
    for key in (*HOIST_KEYS, *STEP_OUT_KEYS):
        assert QKeySequence(key).toString() not in taken
    assert {"Ctrl+Shift+Up", "Ctrl+Shift+Down"} <= taken  # moving rows keeps its keys


def test_the_hoist_is_kept_with_the_view_state(qtbot: QtBot, setup: Setup) -> None:
    ids = _start(setup)
    setup.reader.focus_mode.hoist(ids[LOCATION])
    other = _reader(qtbot, setup.repo, setup.folder, setup.settings)  # the app opened again
    notebook = setup.repo.list_notebooks()[0]
    assert other.show_notebook(notebook.id, ids["note"])
    assert other.note_view.hoist == ids[LOCATION]
    assert other.hoist_bar.isVisible()
    assert setup.repo.load_tree(ids["note"])  # nothing of it is in the tree


def test_search_stays_in_the_branch_and_says_what_is_outside(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    reader.focus_mode.hoist(ids[LOCATION])
    reader.search.setText("memory")
    assert all(m.node_id != ids[HEADING] for m in reader.note_view.matches)
    outside = reader.hoist_bar.outside_label
    assert outside.isVisible() and "outside" in outside.text()
    assert "more outside this section" in outside.toolTip()
    assert "outside" not in reader.match_count.text()
    reader.focus_mode.hoist(None)
    assert not outside.isVisible()


# Editing


def test_editing_while_hoisted_shows_only_the_branch(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    reader.focus_mode.hoist(ids[LOCATION])
    assert reader.enter_edit_mode()
    assert _shown(setup)[0] == LOCATION and HEADING not in _shown(setup)
    assert reader.hoist_bar.isVisible()


def test_outdenting_past_the_hoisted_node_is_not_possible(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    reader.focus_mode.hoist(ids[LOCATION])
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    assert not editor.outdent([ids[INTERNAL]])  # it would leave the branch
    assert editor.outdent([ids[REGISTERS]])  # one level up, still inside
    assert editor.tree[ids[INTERNAL]].parent_id == ids[LOCATION]
    editor.move_up([ids[REFERS]])  # the first child: never above the hoisted node
    assert editor.tree[ids[REFERS]].parent_id == ids[LOCATION]
    assert editor.move_down([ids[REFERS]])  # moving inside the branch works as before


def test_move_under_lists_only_the_branch(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    reader.focus_mode.hoist(ids[LOCATION])
    assert reader.enter_edit_mode()
    row = reader.note_view.row(ids[REGISTERS])
    assert row is not None
    reader.note_view.focus_row(row)
    popup = reader.tools.move_under()
    assert popup is not None
    ids_listed = {t.node_id for t in popup._targets}
    assert ids_listed and ids[CAPACITY] not in ids_listed and ids[HEADING] not in ids_listed
    assert ids_listed <= {ids[LOCATION], ids[INTERNAL], ids[REGISTERS], *ids.values()}


def test_enter_in_the_hoisted_node_makes_a_first_child(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    reader.focus_mode.hoist(ids[LOCATION])
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    editor.split_node(ids[LOCATION], len(LOCATION))
    first = editor.tree.children(ids[LOCATION])[0]
    assert first.id < 0 and first.content == ""
    assert reader.note_view.hoist == ids[LOCATION]
    editor.paste_lines(ids[LOCATION], ["one", "two"])
    assert [n.content for n in editor.tree.children(ids[LOCATION])][:2] == ["one", "two"]


def test_undo_and_save_behave_the_same_while_hoisted(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    reader.focus_mode.hoist(ids[LOCATION])
    before = _stored(setup, ids["note"])
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    assert editor.drop_blocks([ids[REGISTERS]])
    reader.editing.undo()
    assert ids[REGISTERS] in editor.tree
    assert editor.drop_blocks([ids[REGISTERS]])
    reader.editing.undo()
    assert reader.save_edits()  # nothing changed: the note as it was, still hoisted
    assert _stored(setup, ids["note"]) == before
    assert reader.note_view.hoist == ids[LOCATION] and REGISTERS in _shown(setup)

    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    editor.split_node(ids[LOCATION], len(LOCATION))  # a new node, then hoist into it
    new_id = editor.tree.children(ids[LOCATION])[0].id
    assert reader.focus_mode.hoist(new_id)
    assert reader.save_edits()  # Save: stored, and the hoist follows the real id
    hoisted = reader.note_view.hoist
    assert hoisted is not None and hoisted > 0
    assert _stored(setup, ids["note"])[hoisted].parent_id == ids[LOCATION]


def test_undo_takes_a_hoisted_new_node_away_and_leaves_its_parent(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    reader.focus_mode.hoist(ids[LOCATION])
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    editor.split_node(ids[LOCATION], len(LOCATION))
    assert reader.focus_mode.hoist(editor.tree.children(ids[LOCATION])[0].id)
    reader.editing.undo()
    assert reader.note_view.hoist == ids[LOCATION]
    assert reader.save_edits()
    assert reader.note_view.hoist == ids[LOCATION]


def test_deleting_the_hoisted_node_leaves_the_reader_on_its_parent(setup: Setup) -> None:
    ids = _start(setup)
    reader = setup.reader
    reader.focus_mode.hoist(ids[LOCATION])
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    row = reader.note_view.row(ids[INTERNAL])
    assert row is not None
    QTest.mouseClick(row, Qt.MouseButton.LeftButton)  # the student is working in the branch
    assert editor.drop_blocks([ids[LOCATION]])
    assert reader.note_view.hoist == ids[HEADING]
    # The focus stays on the page, on the row that took the block's place: no click needed.
    assert _focused_row_id(setup) == ids[CAPACITY]
    assert _crumbs(setup)[-1] == HEADING[:31] + "…"
    assert CAPACITY in _shown(setup) and LOCATION not in _shown(setup)
    reader.editing.undo()  # it comes back; the reader stays on the parent
    assert LOCATION in _shown(setup) and reader.note_view.hoist == ids[HEADING]
    assert reader.save_edits()
    assert reader.note_view.hoist == ids[HEADING]

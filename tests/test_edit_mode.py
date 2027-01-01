"""Edit mode in the reader (task 4.1).

Checks the "Done when" list: undoing many edits restores the note exactly; a crash
while editing recovers the draft; Enter, Shift+Enter, Backspace at the start and Up/Down at
the edges type like one document, and one undo takes back each split or merge; a note never
runs out of somewhere to type; a 15-line paste makes 15 nodes in one undo step; renaming
the note in edit mode reaches the header, the sidebar and the matching chapter; and search
keeps up with typing.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QTextLayout
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.history import DropBlock, SetContent
from notes_helper.core.model import Node, NodeType, TreeNode
from notes_helper.core.settings_defs import Motion
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui import motion
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.reader.state import DRAG_HANDLES_SETTING
from notes_helper.ui.theme import DARK
from test_reader_screen import Setup, _lecture, _lit, _long_note, _open, _reader, _search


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


LINE = "Internal memory is often main memory"
CACHE = "Cache is another form of internal memory"
REFERS = "Refers to whether memory is internal or external"
REGISTERS = "Registers are local memory"


def _stored(repo: Repository, note_id: int) -> list[tuple[object, ...]]:
    """Everything stored about a note's nodes, in reading order."""
    tree = Tree.from_forest(repo.load_tree(note_id))
    return [
        (n.id, n.parent_id, n.position, n.type, n.content, n.style, n.source_page, n.image_path)
        for n in tree.walk()
    ]


def _start(setup: Setup) -> tuple[dict[str, int], NoteEditor]:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup, ids)
    assert setup.reader.enter_edit_mode()
    editor = setup.reader.editor
    assert editor is not None
    return ids, editor


def _editor(setup: Setup) -> InlineEditor:
    editor = setup.reader.note_view.editor
    assert editor is not None and editor.isVisible()
    return editor


def _edit(setup: Setup, node_id: int, position: int | None = None) -> InlineEditor:
    assert setup.reader.note_view.edit(node_id, position)
    return _editor(setup)


def _texts(setup: Setup) -> list[str]:
    return [row.text for row in setup.reader.note_view.rows()]


def _key(widget: QWidget, key: Qt.Key, mods: Qt.KeyboardModifier | None = None) -> None:
    QTest.keyClick(widget, key, mods or Qt.KeyboardModifier.NoModifier)


CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


# Entering and leaving


def test_pencil_enters_edit_mode_with_label_outlines_and_handles(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup, ids)
    reader = setup.reader
    assert reader.edit_button.isEnabled() and not reader.is_editing()
    assert not reader.edit_bar.isVisible()

    reader.edit_button.click()
    assert reader.is_editing()
    assert reader.edit_bar.isVisible()
    # The note's title becomes a field in the sidebar; the header keeps the notebook name.
    field = reader.sidebar.rename_field()
    assert field is not None and field.isVisible() and field.text() == "Chapter 4 Memory"
    assert reader.title_label.isVisible() and reader.title_label.full_text == "General Notes"
    assert reader.edit_button.property("active") is True
    rows = reader.note_view.rows()
    assert all(row.editing and row.handles for row in rows)
    assert not reader.undo_button.isEnabled() and not reader.redo_button.isEnabled()

    # Clicking a row's text edits it in place.
    row = reader.note_view.row(ids[LINE])
    assert row is not None
    point = row.span_rect(8, 1).center().toPoint()
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, point)
    editor = _editor(setup)
    assert editor.node_id == ids[LINE] and row.editor_active
    assert 0 < editor.position < len(LINE)

    # The pencil again saves and leaves edit mode.
    reader.edit_button.click()
    assert not reader.is_editing() and not reader.edit_bar.isVisible()
    assert not any(row.editing for row in reader.note_view.rows())


def test_drag_handles_follow_the_setting(setup: Setup) -> None:
    setup.settings.setValue(DRAG_HANDLES_SETTING, False)
    _start(setup)
    rows = setup.reader.note_view.rows()
    assert all(row.editing and not row.handles for row in rows)


def test_typing_changes_the_row_and_is_undone_a_word_at_a_time(setup: Setup) -> None:
    ids, editor = _start(setup)
    box = _edit(setup, ids[CACHE])
    QTest.keyClicks(box, " too")
    row = setup.reader.note_view.row(ids[CACHE])
    assert row is not None and row.text == CACHE + " too"
    assert editor.tree[ids[CACHE]].content == CACHE + " too"
    assert setup.reader.undo_button.isEnabled()
    _key(box, Qt.Key.Key_Z, CTRL)  # the word, then the space before it
    assert editor.tree[ids[CACHE]].content == CACHE + " "
    _key(_editor(setup), Qt.Key.Key_Z, CTRL)
    assert editor.tree[ids[CACHE]].content == CACHE
    assert _editor(setup).text == CACHE
    _key(_editor(setup), Qt.Key.Key_Z, CTRL | SHIFT)
    _key(_editor(setup), Qt.Key.Key_Z, CTRL | SHIFT)
    assert editor.tree[ids[CACHE]].content == CACHE + " too"


def test_undoing_many_edits_restores_the_original_exactly(setup: Setup) -> None:
    ids, editor = _start(setup)
    note_id = ids["note"]
    before = _stored(setup.repo, note_id)
    reader = setup.reader
    box = _edit(setup, ids[LINE], 8)
    QTest.keyClicks(box, "typed ")
    _key(box, Qt.Key.Key_Return)  # split
    _key(_editor(setup), Qt.Key.Key_Backspace)  # merge it back
    _key(_editor(setup), Qt.Key.Key_Return)  # and split again
    box = _edit(setup, ids[CACHE], 0)
    _key(box, Qt.Key.Key_Backspace)  # merge into "Registers ..." above
    paste = QMimeData()
    paste.setText("one\ntwo\nthree")
    _editor(setup).insertFromMimeData(paste)
    assert reader.note_list.rename_note("Renamed")
    editor.autosave_now()
    assert setup.repo.load_draft(note_id) is not None
    assert _stored(setup.repo, note_id) == before  # edits are not stored until Save

    while reader.undo_button.isEnabled():
        reader.editing.undo()
    reader.edit_button.click()
    assert not reader.is_editing()
    assert setup.repo.list_versions(note_id) == []  # nothing changed, nothing saved
    assert _stored(setup.repo, note_id) == before
    note = setup.repo.get_note(note_id)
    assert note is not None and note.title == "Chapter 4 Memory"
    assert setup.repo.load_draft(note_id) is None
    assert reader.sidebar.entry_texts() == ["Chapter 4 Memory"]
    assert reader.sidebar.rename_field() is None
    assert LINE in _texts(setup) and CACHE in _texts(setup)


def test_save_keeps_the_changes_and_leaves_edit_mode(setup: Setup) -> None:
    ids, _ = _start(setup)
    box = _edit(setup, ids[LINE], 9)
    _key(box, Qt.Key.Key_Return)
    QTest.keyClicks(_editor(setup), "new ")
    _key(_editor(setup), Qt.Key.Key_S, CTRL)
    reader = setup.reader
    assert not reader.is_editing()
    texts = [n.content for root in setup.repo.load_tree(ids["note"]) for n in _walk(root)]
    assert "Internal " in texts and "new memory is often main memory" in texts
    assert setup.repo.load_draft(ids["note"]) is None
    assert all(node_id > 0 for node_id in _ids(setup))


def _walk(root: TreeNode) -> list[Node]:
    return [item.node for item in root.walk()]


def _ids(setup: Setup) -> list[int]:
    return [row.node_id for row in setup.reader.note_view.rows()]


def test_crash_while_editing_recovers_the_draft(qtbot: QtBot, setup: Setup) -> None:
    ids, _ = _start(setup)
    box = _edit(setup, ids[CACHE])
    QTest.keyClicks(box, " (L1, L2)")
    _key(box, Qt.Key.Key_Return)
    QTest.keyClicks(_editor(setup), "Written after a split")
    setup.reader.note_list.rename_note("Memory systems")
    # Autosave writes the draft shortly after the last change, with no Save.
    qtbot.waitUntil(lambda: setup.repo.load_draft(ids["note"]) is not None, timeout=3000)
    qtbot.waitUntil(
        lambda: (
            (draft := setup.repo.load_draft(ids["note"])) is not None
            and any(n.content == "Written after a split" for n in draft.nodes)
        ),
        timeout=3000,
    )

    # The app dies: no Save, no shutdown. A new reader opens the library.
    reopened = _reader(qtbot, setup.repo, setup.folder, setup.settings)
    assert reopened.show_notebook(setup.repo.list_notebooks()[0].id, ids["note"])
    assert reopened.is_editing()
    # It says what changed, and marks it: the typed line and the line added by the split.
    # The rename changed no row: the title is the note's alone.
    status = reopened.edit_status.text()
    assert status.startswith("Recovered unsaved changes (1 edited, 1 added; note renamed)")
    view = reopened.note_view
    added = next(row.node_id for row in view.rows() if row.text == "Written after a split")
    assert view.marked_ids() == {ids[CACHE], added}
    assert all(row.changed == (row.node_id in view.marked_ids()) for row in view.rows())
    field = reopened.sidebar.rename_field()
    assert field is not None and field.text() == "Memory systems"
    texts = [row.text for row in reopened.note_view.rows()]
    assert CACHE + " (L1, L2)" in texts and "Written after a split" in texts
    assert reopened.sidebar.note_entries()[ids["note"]].text() == "Memory systems"

    assert reopened.save_edits()
    note = setup.repo.get_note(ids["note"])
    assert note is not None and note.title == "Memory systems"
    stored = [n.content for root in setup.repo.load_tree(ids["note"]) for n in _walk(root)]
    assert "Written after a split" in stored


def test_a_draft_left_by_an_older_version_still_opens(setup: Setup) -> None:
    """Before task 8.29 leaving a note kept a draft: it carries on in edit mode."""
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    tree = Tree.from_forest(setup.repo.load_tree(ids["note"]))
    edited = SetContent(ids[CACHE], CACHE + "!").apply(tree)
    setup.repo.save_draft(ids["note"], "Chapter 4 Memory", edited)
    _open(setup, ids)
    reader = setup.reader
    assert reader.is_editing() and CACHE + "!" in _texts(setup)
    assert reader.leave_edit_mode()
    assert setup.repo.load_draft(ids["note"]) is None
    node = setup.repo.get_node(ids[CACHE])
    assert node is not None and node.content == CACHE + "!"


def test_untouched_edit_mode_leaves_no_draft(setup: Setup) -> None:
    ids, editor = _start(setup)
    editor.autosave_now()
    assert setup.repo.load_draft(ids["note"]) is None


# Traditional Chinese lecture prose (written for the test), fullwidth punctuation included.
CJK = (
    "記憶體是電腦中用來儲存資料與程式的硬體元件，依存取速度與容量分為暫存器、快取記憶體、"  # noqa: RUF001
    "主記憶體以及輔助記憶體等層級，越接近處理器的層級速度越快但容量越小而且每位元成本越高。"  # noqa: RUF001
) * 3
# Prose as PDFs give it: Latin commas and stray spaces between the CJK. 絕 (in 絕對位址) is
# missing from the usual Windows CJK fallback, so a third font with its own line gap draws
# it: that gap once made the editor's lines taller than the row's.
MIXED = (
    "作業系統負責管理硬體資源, 並提供程式執行的環境。程式使用絕對位址或相對位址存取資料。"
    "行程排 程決定哪個工作先使用處理器, "
    "常見的方法有先到先服務、最短工作優先以及輪流排程, 各有優點與限制。記憶體管理則以分頁 "
    "與分段配置空間, 讓多個程式能同時執行, 而虛擬記憶體使程式可使用比實體記憶體更大的位址空間, "
    "但頻繁的分頁置換會 降低效能。"
) * 2


def _line_places(layout: QTextLayout, x: float, y: float) -> list[tuple[int, float, float]]:
    return [
        (layout.lineAt(i).textStart(), x + layout.lineAt(i).x(), y + layout.lineAt(i).y())
        for i in range(layout.lineCount())
    ]


@pytest.mark.parametrize("width", [520, 1000])  # 520: as narrow as the note gets in split
@pytest.mark.parametrize("text", [CJK, MIXED])
@pytest.mark.parametrize("size", [14, 16, 18])
def test_the_editor_lays_long_cjk_text_out_exactly_as_the_row(
    setup: Setup, size: int, text: str, width: int
) -> None:
    ids, _ = _start(setup)
    view = setup.reader.note_view
    view.set_text_size(size)
    setup.reader.resize(width, 800)
    for node_id in ids.values():
        editor = _edit(setup, node_id)
        editor.selectAll()
        editor.textCursor().insertText(text)
        QApplication.processEvents()  # the row grows to the new text
        row = view.row(node_id)
        assert row is not None
        layout, _ = row._text_layout(row._text_width(row.width()))
        origin = row._text_origin()
        block = editor.document().firstBlock()
        top = editor.mapTo(row, QPoint(0, 0))
        block_y = editor.document().documentLayout().blockBoundingRect(block).y()
        # Same line breaks, at the same places to the pixel: no jump on starting to edit.
        assert _line_places(block.layout(), top.x(), top.y() + block_y) == _line_places(
            layout, origin.x(), origin.y()
        )
        # It wraps at the row's width, with room to the right so no glyph is clipped.
        wrap = editor.lineWrapColumnOrWidth()
        assert wrap == round(row.editor_rect().width())
        assert editor.viewport().width() > wrap
        # And its text is no taller than the row makes room for: no last line cut off.
        room = round(row.editor_rect().height()) + row.leading // 2
        assert editor.content_height() <= room
        view.close_editor()


# Keyboard flow


def test_enter_splits_into_a_sibling_with_the_same_type_and_one_undo(setup: Setup) -> None:
    ids, editor = _start(setup)
    box = _edit(setup, ids["Location"], 3)
    _key(box, Qt.Key.Key_Return)
    tree = editor.tree
    location = tree[ids["Location"]]
    new = tree.children(location.parent_id)[location.position + 1]
    assert (location.content, new.content, new.type) == ("Loc", "ation", NodeType.BLOCK)
    assert [c.content for c in tree.children(ids["Location"])] == [REFERS, LINE, CACHE]
    box = _editor(setup)
    assert box.node_id == new.id and box.position == 0
    assert setup.reader.undo_button.isEnabled()
    _key(box, Qt.Key.Key_Z, CTRL)
    assert editor.tree[ids["Location"]].content == "Location"
    assert new.id not in editor.tree


def test_shift_enter_breaks_the_line_inside_the_node(setup: Setup) -> None:
    ids, editor = _start(setup)
    box = _edit(setup, ids[LINE], 8)
    rows_before = len(_ids(setup))
    _key(box, Qt.Key.Key_Return, SHIFT)
    assert editor.tree[ids[LINE]].content == "Internal\n memory is often main memory"
    assert len(_ids(setup)) == rows_before
    row = setup.reader.note_view.row(ids[LINE])
    assert row is not None
    two_lines = row.heightForWidth(row.width())
    row.set_node(replace(editor.tree[ids[LINE]], content=LINE))
    assert two_lines > row.heightForWidth(row.width())  # the break shows on the page


def test_backspace_at_the_start_merges_into_the_node_above(setup: Setup) -> None:
    ids, editor = _start(setup)
    box = _edit(setup, ids[CACHE], 0)
    _key(box, Qt.Key.Key_Backspace)
    tree = editor.tree
    assert ids[CACHE] not in tree
    merged = tree[ids[REGISTERS]]  # the node shown above, inside "Internal memory ..."
    assert merged.content == REGISTERS + CACHE and merged.type is NodeType.LINE
    box = _editor(setup)
    assert box.node_id == ids[REGISTERS] and box.position == len(REGISTERS)
    _key(box, Qt.Key.Key_Z, CTRL)
    assert editor.tree[ids[CACHE]].content == CACHE
    assert editor.tree[ids[REGISTERS]].content == REGISTERS


def test_merged_children_move_to_the_end_of_the_node_above(setup: Setup) -> None:
    ids, editor = _start(setup)
    _key(_edit(setup, ids["Capacity"], 0), Qt.Key.Key_Backspace)
    # "Capacity" joins "Cache ..." (the last node shown above it); its line and
    # picture go under it.
    tree = editor.tree
    assert tree[ids[CACHE]].content == CACHE + "Capacity"
    assert [c.content for c in tree.children(ids[CACHE])] == [
        "Expressed in bytes or words",
        "Memory hierarchy",
    ]


def test_backspace_with_a_selection_or_inside_the_text_only_deletes(setup: Setup) -> None:
    ids, editor = _start(setup)
    box = _edit(setup, ids[CACHE], 5)
    _key(box, Qt.Key.Key_Backspace)
    assert editor.tree[ids[CACHE]].content == "Cach is another form of internal memory"
    assert len(editor.tree) == len(Tree.from_forest(setup.repo.load_tree(ids["note"])))


def test_backspace_at_the_start_of_the_first_node_does_nothing(setup: Setup) -> None:
    ids, editor = _start(setup)
    tree = editor.tree
    box = _edit(setup, ids["Chapter 4 Memory"], 0)
    _key(box, Qt.Key.Key_Backspace)
    assert editor.tree == tree and not editor.can_undo


def test_pictures_neither_merge_nor_absorb(setup: Setup) -> None:
    ids, editor = _start(setup)
    tree = editor.tree
    # The caption of the picture: Backspace only moves up to the line above.
    box = _edit(setup, ids["Memory hierarchy"], 0)
    _key(box, Qt.Key.Key_Backspace)
    assert editor.tree == tree
    box = _editor(setup)
    assert box.node_id == ids["Expressed in bytes or words"]
    assert box.position == len("Expressed in bytes or words")
    # The node below a picture moves into its caption instead of merging.
    box = _edit(setup, ids["A diagram on its own"], 0)
    _key(box, Qt.Key.Key_Backspace)
    assert editor.tree == tree and _editor(setup).node_id == ids["Memory hierarchy"]


def test_up_and_down_at_the_edges_move_between_nodes(setup: Setup) -> None:
    ids, _ = _start(setup)
    box = _edit(setup, ids[LINE], 3)
    _key(box, Qt.Key.Key_Down)
    box = _editor(setup)
    assert box.node_id == ids[REGISTERS]
    _key(box, Qt.Key.Key_Up)
    assert _editor(setup).node_id == ids[LINE]
    _key(_editor(setup), Qt.Key.Key_Up)
    assert _editor(setup).node_id == ids[REFERS]


def test_up_inside_a_wrapped_node_stays_in_it(setup: Setup) -> None:
    ids, _ = _start(setup)
    long_text = " ".join(["memory"] * 60)
    box = _edit(setup, ids[CACHE])
    box.selectAll()
    QTest.keyClicks(box, long_text)
    box = _edit(setup, ids[CACHE])  # the end: on the last of several lines
    assert box.content_height() > 2 * box.fontMetrics().height()
    _key(box, Qt.Key.Key_Up)
    assert _editor(setup).node_id == ids[CACHE]


def test_up_and_down_skip_collapsed_subtrees(setup: Setup) -> None:
    ids, _ = _start(setup)
    view = setup.reader.note_view
    view.collapse(ids[LINE])  # hides "Registers ..."
    box = _edit(setup, ids[LINE], 3)
    _key(box, Qt.Key.Key_Down)
    assert _editor(setup).node_id == ids[CACHE]
    _key(_editor(setup), Qt.Key.Key_Up)
    assert _editor(setup).node_id == ids[LINE]


def test_up_at_the_first_node_and_down_at_the_last_stay(setup: Setup) -> None:
    ids, _ = _start(setup)
    box = _edit(setup, ids["Chapter 4 Memory"], 0)
    _key(box, Qt.Key.Key_Up)
    assert _editor(setup).node_id == ids["Chapter 4 Memory"]
    box = _edit(setup, ids["A diagram on its own"])
    _key(box, Qt.Key.Key_Down)
    assert _editor(setup).node_id == ids["A diagram on its own"]


def test_escape_stops_editing_and_keeps_the_row_focused(setup: Setup) -> None:
    ids, _ = _start(setup)
    box = _edit(setup, ids[CACHE])
    _key(box, Qt.Key.Key_Escape)
    view = setup.reader.note_view
    assert not box.isVisible() and view.editing_row is None
    assert view.current_row is view.row(ids[CACHE])


# Always somewhere to type


def test_a_note_with_no_nodes_shows_one_empty_block_to_type_in(setup: Setup) -> None:
    book = setup.repo.create_notebook("General Notes")
    # With a PDF: a note with neither is a new blank note (task 4.6, test_blank_notes).
    note = setup.repo.create_note(book.id, "Blank", f"notes/{book.id}/source.pdf")
    reader = setup.reader
    assert reader.show_notebook(book.id, note.id)
    assert reader.note_view.rows() == []
    assert reader.enter_edit_mode()
    (row,) = reader.note_view.rows()
    assert row.item.node.type is NodeType.BLOCK and row.text == ""
    box = _editor(setup)
    assert box.node_id == row.node_id
    # Untouched, it is not a change: Cancel and Save leave the note empty.
    reader.save_edits()
    assert setup.repo.load_tree(note.id) == []
    reader.enter_edit_mode()
    QTest.keyClicks(_editor(setup), "First thought")
    reader.save_edits()
    (stored,) = setup.repo.load_tree(note.id)
    assert stored.node.content == "First thought" and stored.node.source_page is None


def test_deleting_every_node_leaves_one_empty_block_and_one_undo_restores(setup: Setup) -> None:
    ids, editor = _start(setup)
    original = editor.tree
    assert editor.push(DropBlock(ids["Chapter 4 Memory"]))
    (row,) = setup.reader.note_view.rows()
    assert row.text == "" and row.item.node.type is NodeType.BLOCK
    setup.reader.editing.undo()
    assert editor.tree == original
    assert len(setup.reader.note_view.rows()) == len(original)


# Paste


def test_pasting_a_15_line_list_makes_15_siblings_in_one_undo_step(setup: Setup) -> None:
    ids, editor = _start(setup)
    lines = [f"• Point {n}" if n % 2 else f"{n}. Numbered" for n in range(1, 16)]
    QApplication.clipboard().setText("\n".join(lines) + "\n\n")
    box = _edit(setup, ids[REFERS], 4)
    box.paste()
    location = editor.tree.children(ids["Location"])
    contents = [n.content for n in location]
    assert contents[0] == REFERS  # the node pasted into is unchanged
    pasted = contents[1:16]
    assert pasted == [f"Point {n}" if n % 2 else f"{n}. Numbered" for n in range(1, 16)]
    assert all(n.type is NodeType.LINE and n.source_page is None for n in location[1:16])
    assert contents[16:] == [LINE, CACHE]
    assert _editor(setup).node_id == location[15].id
    assert editor.session.history.undo_label == "Paste"
    _key(_editor(setup), Qt.Key.Key_Z, CTRL)
    assert [n.content for n in editor.tree.children(ids["Location"])] == [REFERS, LINE, CACHE]


def test_pasting_one_line_goes_in_at_the_cursor(setup: Setup) -> None:
    ids, editor = _start(setup)
    QApplication.clipboard().setText("big \n")
    _edit(setup, ids[CACHE], 0).paste()
    assert editor.tree[ids[CACHE]].content == "big " + CACHE


# Rename


def test_renaming_in_the_sidebar_renames_the_note_only(qtbot: QtBot, setup: Setup) -> None:
    ids, editor = _start(setup)
    reader = setup.reader
    field = reader.sidebar.rename_field()
    assert field is not None
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, "Memory Systems")
    _key(field, Qt.Key.Key_Return)
    assert reader.title_label.full_text == "General Notes"  # the notebook stays
    assert field.text() == "Memory Systems"
    assert reader.sidebar.rename_field() is field  # the same field, not a new one
    assert reader.sidebar.note_entries()[ids["note"]].text() == "Memory Systems"
    # The chapter on the page that read as the old title is left as it was.
    assert editor.tree[ids["Chapter 4 Memory"]].content == "Chapter 4 Memory"
    assert not editor.session.summary().edited and reader.note_view.marked_ids() == set()
    assert reader.sidebar.entry_texts() == ["Memory Systems"]  # note titles only

    reader.editing.undo()  # one undo step
    assert editor.title == "Chapter 4 Memory" and field.text() == "Chapter 4 Memory"
    assert reader.sidebar.note_entries()[ids["note"]].text() == "Chapter 4 Memory"
    reader.editing.redo()
    assert editor.title == "Memory Systems"

    reader.editing.undo()
    reader.save_edits()
    assert reader.sidebar.entry_texts() == ["Chapter 4 Memory"]
    note = setup.repo.get_note(ids["note"])
    assert note is not None and note.title == "Chapter 4 Memory"

    reader.enter_edit_mode()
    assert reader.note_list.rename_note("Memory Systems")
    reader.save_edits()
    reopened = _reader(qtbot, setup.repo, setup.folder, setup.settings)  # a restart
    reopened.show_notebook(setup.repo.list_notebooks()[0].id, ids["note"])
    assert reopened.sidebar.entry_texts() == ["Memory Systems"]
    node = setup.repo.get_node(ids["Chapter 4 Memory"])
    assert node is not None and node.content == "Chapter 4 Memory"


def test_escape_or_a_blank_title_puts_the_old_title_back(setup: Setup) -> None:
    _, editor = _start(setup)
    field = setup.reader.sidebar.rename_field()
    assert field is not None
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, "Oops")
    _key(field, Qt.Key.Key_Escape)
    assert field.text() == "Chapter 4 Memory" and not editor.can_undo
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, "   ")
    _key(field, Qt.Key.Key_Return)
    assert field.text() == "Chapter 4 Memory" and editor.title == "Chapter 4 Memory"
    assert not editor.can_undo


def test_leaving_the_title_field_commits_it(setup: Setup) -> None:
    ids, editor = _start(setup)
    field = setup.reader.sidebar.rename_field()
    assert field is not None
    field.setFocus()
    field.selectAll()
    QTest.keyClicks(field, "Lecture 4")
    _edit(setup, ids[CACHE])  # focus moves to the page
    assert editor.title == "Lecture 4"


def test_typing_in_the_first_chapter_leaves_the_note_title(setup: Setup) -> None:
    ids, editor = _start(setup)
    _edit(setup, ids["Chapter 4 Memory"]).selectAll()
    QTest.keyClicks(_editor(setup), "Chapter 4")
    assert editor.tree[ids["Chapter 4 Memory"]].content == "Chapter 4"
    assert editor.title == "Chapter 4 Memory"  # only the sidebar renames the note
    reader = setup.reader
    field = reader.sidebar.rename_field()
    assert field is not None and field.text() == "Chapter 4 Memory"
    assert reader.sidebar.entry_texts() == ["Chapter 4 Memory"]
    assert reader.save_edits()
    note = setup.repo.get_note(ids["note"])
    assert note is not None and note.title == "Chapter 4 Memory"


# Search while editing


def test_search_finds_typed_text_and_the_current_match_stays_put(setup: Setup) -> None:
    ids, _ = _start(setup)
    reader, view = setup.reader, setup.reader.note_view
    _search(setup, "memory")
    reader.finder.next_match()
    reader.finder.next_match()
    current = view.matches[view.current_match or 0]
    count = len(view.matches)

    box = _edit(setup, ids["Location"])
    QTest.keyClicks(box, " of memory")
    assert len(view.matches) == count + 1
    assert ids["Location"] in _lit(setup)
    assert len(box.extraSelections()) == 1  # the editor shows the match too
    assert view.matches[view.current_match or 0] == current  # still the same one
    assert reader.match_count.text() == f"{(view.current_match or 0) + 1} of {count + 1}"

    _key(_editor(setup), Qt.Key.Key_Return)  # a split rebuilds the page: still found
    assert len(view.matches) == count + 1
    assert view.matches[view.current_match or 0].node_id == current.node_id


def test_ctrl_s_saves_from_anywhere_in_the_reader(setup: Setup) -> None:
    ids, _ = _start(setup)
    QTest.keyClicks(_edit(setup, ids[CACHE]), "!")
    setup.reader.note_view.close_editor()
    row = setup.reader.note_view.row(ids[CACHE])
    assert row is not None
    QTest.keyClick(row, Qt.Key.Key_S, CTRL)
    assert not setup.reader.is_editing()
    node = setup.repo.get_node(ids[CACHE])
    assert node is not None and node.content == CACHE + "!"


def test_deleting_the_note_while_editing_drops_its_draft(setup: Setup) -> None:
    ids, editor = _start(setup)
    QTest.keyClicks(_edit(setup, ids[CACHE]), "!")
    editor.autosave_now()
    popup = setup.reader.note_list.delete_note()
    assert popup is not None
    popup.accepted.emit()
    assert not setup.reader.is_editing()
    assert setup.repo.load_draft(ids["note"]) is None


@pytest.mark.parametrize("enter", [Qt.Key.Key_Return, Qt.Key.Key_F2])
def test_enter_or_f2_on_a_focused_row_edits_it(setup: Setup, enter: Qt.Key) -> None:
    ids, _ = _start(setup)
    view = setup.reader.note_view
    row = view.row(ids[CACHE])
    assert row is not None
    view.focus_row(row)
    QTest.keyClick(row, enter)
    assert _editor(setup).node_id == ids[CACHE]
    assert _editor(setup).position == len(CACHE)


def test_clicking_a_row_puts_the_cursor_where_clicked(setup: Setup) -> None:
    ids, _ = _start(setup)
    row = setup.reader.note_view.row(ids[CACHE])
    assert row is not None
    rect = row.editor_rect()
    setup.reader.note_view.edit_row(row, QPointF(rect.left() + 1, rect.center().y()))
    assert _editor(setup).position == 0


def test_reader_without_a_note_cannot_edit(qtbot: QtBot, tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "x.db"))
    settings = QSettings(str(tmp_path / "s.ini"), QSettings.Format.IniFormat)
    reader: ReaderScreen = _reader(qtbot, repo, tmp_path, settings)
    book = repo.create_notebook("Empty")
    reader.show_notebook(book.id)
    assert not reader.edit_button.isEnabled()
    assert not reader.enter_edit_mode()
    assert not reader.save_edits() and reader.leave_edit_mode()


def test_rows_changed_since_save_are_marked_while_editing(setup: Setup) -> None:
    ids, _ = _start(setup)
    view = setup.reader.note_view
    assert view.marked_ids() == set()
    box = _edit(setup, ids[CACHE])
    QTest.keyClicks(box, "!")
    assert view.marked_ids() == {ids[CACHE]}
    row = view.row(ids[CACHE])
    assert row is not None and row.changed
    assert "changed since the last save" in row.accessibleDescription()
    # Typed back to what was saved: no longer marked.
    _key(_editor(setup), Qt.Key.Key_Backspace)
    assert view.marked_ids() == set() and not row.changed
    # A collapsed row is marked when it hides a change.
    QTest.keyClicks(_edit(setup, ids[REGISTERS]), "!")
    view.collapse(ids["Location"])
    assert view.marked_ids() == {ids["Location"]}
    view.expand(ids["Location"])
    assert view.marked_ids() == {ids[REGISTERS]}
    # Save: nothing differs any more.
    setup.reader.save_edits()
    assert setup.reader.enter_edit_mode()
    assert view.marked_ids() == set()


def test_a_recovered_draft_shows_its_first_change(qtbot: QtBot, setup: Setup) -> None:
    book = setup.repo.create_notebook("Computer Organization")
    note_id = _long_note(setup.repo, book.id, "Long", 40)
    reader = setup.reader
    reader.show_notebook(book.id, note_id)
    reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    target = next(n for n in editor.tree.walk() if n.content == "Block 35")
    reader.note_view.collapse(target.id)
    QTest.keyClicks(_edit(setup, target.id), " (changed)")
    reader.note_view.collapse(target.parent_id or target.id)
    editor.autosave_now()

    reopened = _reader(qtbot, setup.repo, setup.folder, setup.settings)
    reopened.show_notebook(book.id, note_id)
    assert reopened.is_editing()
    assert "(1 edited)" in reopened.edit_status.text()
    view = reopened.note_view
    row = view.row(target.id)
    assert row is not None and not view.is_hidden(target.id) and row.changed
    top = view.verticalScrollBar().value()
    assert top < view.row_y(row) < top + view.viewport().height()


def test_typing_after_a_merge_keeps_the_row_as_tall_as_its_text(setup: Setup, qtbot: QtBot) -> None:
    """A redraw moved rows between layouts and left their old layout items alive, so a row
    typed in afterwards kept its old height and the next row drew over it."""
    ids, _ = _start(setup)
    _key(_edit(setup, ids[CACHE], 0), Qt.Key.Key_Backspace)  # merge into the row above
    for _ in range(3):
        QTest.keyClicks(_editor(setup), "word word word word word word word ")
    qtbot.wait(150)
    row = setup.reader.note_view.row(ids[REGISTERS])
    assert row is not None
    card = row.parentWidget()
    layout = card.layout() if card is not None else None
    assert layout is not None
    items = [layout.itemAt(i) for i in range(layout.count())]
    item = next(it for it in items if it is not None and it.widget() is row)
    assert item.heightForWidth(row.width()) == row.heightForWidth(row.width())
    assert row.height() == row.heightForWidth(row.width())


def test_equation_editor_after_an_indent_grows_its_row(setup: Setup, qtbot: QtBot) -> None:
    """Indenting a row into a block redraws it; the equation editor opened after that
    must still make its row (and block) as tall as the editor, not draw over the rows."""
    ids, _ = _start(setup)
    editor = setup.reader.editor
    assert editor is not None and editor.indent([ids["Capacity"]])
    qtbot.wait(100)
    view = setup.reader.note_view
    assert view.equations.new_equation(ids["Capacity"])
    box = view.equations.equation_editor
    assert box is not None
    for _ in range(5):
        QTest.keyClicks(box.focusWidget(), "x^2 + y^2")
        _key(box.focusWidget(), Qt.Key.Key_Return, SHIFT)
        qtbot.wait(60)
    qtbot.wait(150)
    row = view.row(ids["Capacity"])
    assert row is not None
    assert row.height() >= row.heightForWidth(row.width())  # it grew with the editor


def test_enter_on_the_last_row_leaves_no_ghost_row_while_the_page_scrolls(
    setup: Setup, qtbot: QtBot
) -> None:
    """The row slide paints pictures of the page; the page then scrolls to the new last row,
    so the pictures showed it a second time, below the real one, until the slide ended."""
    motion.set_override(Motion.FULL)
    try:
        book = setup.repo.create_notebook("Long")
        note = _long_note(setup.repo, book.id, "Long", 6)
        reader = setup.reader
        reader.show_notebook(book.id, note)
        assert reader.enter_edit_mode()
        view = reader.note_view
        qtbot.wait(200)
        bar = view.verticalScrollBar()
        bar.setValue(bar.maximum())
        qtbot.wait(300)
        assert view.edit(view.visible_rows()[-1].node_id, None)
        # Not quite at the end, so the new row is out of view whatever the font: it scrolls.
        bar.setValue(bar.maximum() - 20)
        before = bar.value()
        _key(_editor(setup), Qt.Key.Key_Return)
        qtbot.wait(60)
        assert bar.value() > before
        overlays = [
            w for w in view.viewport().findChildren(QWidget, "motionSlide") if w.isVisible()
        ]
        assert overlays == []  # the scroll ended the slide
    finally:
        motion.set_override(None)

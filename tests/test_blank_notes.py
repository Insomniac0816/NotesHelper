"""Blank notes (task 4.6): a note written from scratch, with no lecture PDF.

Checks the "Done when" list: New note from the + menu and from the empty notebook opens a
note in edit mode with the cursor in an empty block under a chapter holding the title; a
written and saved blank note is the same after a restart and is found by search; Cancel on
an untouched new note leaves nothing, and asks after typing; a crash before the first Save
recovers the note from its draft; and a blank note shows no page tags or PDF actions.
Leaving an untouched new note any other way deletes it too.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.blank_note import (
    BLOCK_ID,
    CHAPTER_ID,
    DEFAULT_TITLE,
    is_new_note,
    note_title,
    starting_tree,
)
from notes_helper.core.model import NodeType, Note
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.overlay import ConfirmPopup, NamePopup, Popup, PopupOverlay
from notes_helper.ui.reader.reader_screen import (
    DISCARD_TITLE,
    IMPORT_PDF_TEXT,
    NEW_NOTE_TEXT,
    ReaderScreen,
    delete_note_message,
)
from notes_helper.ui.theme import DARK
from test_reader_screen import Setup, _lecture, _reader

WAIT_MS = 5_000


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


def _book(setup: Setup, *, lecture: bool = False) -> int:
    book = setup.repo.create_notebook("Biology")
    if lecture:  # an imported lecture to sit beside the new note
        ids = _lecture(setup.repo, book.id, "Lecture 1")
        setup.repo.update_note(ids["note"], source_pdf=f"notes/{ids['note']}/source.pdf")
    assert setup.reader.show_notebook(book.id)
    return book.id


def _popup(reader: ReaderScreen) -> Popup:
    overlays = [o for o in reader.window().findChildren(PopupOverlay) if not o._closing]
    assert overlays
    return overlays[-1].popup


def _gone(qtbot: QtBot, reader: ReaderScreen) -> None:
    qtbot.waitUntil(lambda: not reader.window().findChildren(PopupOverlay), timeout=WAIT_MS)


def popup_shown(reader: ReaderScreen) -> bool:
    return any(not o._closing for o in reader.window().findChildren(PopupOverlay))


def _create(qtbot: QtBot, setup: Setup, title: str | None = None) -> Note:
    """New note > (title) > Enter. Returns the new note."""
    reader = setup.reader
    popup = reader.new_note()
    assert isinstance(popup, NamePopup)
    if title is not None:
        popup.name_edit.setText(title)
    QTest.keyClick(popup.name_edit, Qt.Key.Key_Return)
    _gone(qtbot, reader)
    note = reader.note
    assert note is not None
    return note


def _editor(setup: Setup) -> InlineEditor:
    editor = setup.reader.note_view.editor
    assert editor is not None and editor.isVisible()
    return editor


def _note_ids(setup: Setup, notebook_id: int) -> list[int]:
    return [n.id for n in setup.repo.list_notes(notebook_id)]


def _stored(repo: Repository, note_id: int) -> list[tuple[object, ...]]:
    tree = Tree.from_forest(repo.load_tree(note_id))
    return [(n.type, n.content, n.source_page) for n in tree.walk()]


# The core


def test_a_new_note_starts_with_a_chapter_holding_the_title_and_an_empty_block() -> None:
    tree = starting_tree(7, "Cells")
    chapter, block = tree.walk()
    assert (chapter.id, chapter.type, chapter.content, chapter.parent_id) == (
        CHAPTER_ID,
        NodeType.CHAPTER,
        "Cells",
        None,
    )
    assert (block.id, block.type, block.content, block.parent_id) == (
        BLOCK_ID,
        NodeType.BLOCK,
        "",
        CHAPTER_ID,
    )
    assert all(n.note_id == 7 and n.source_page is None for n in tree.walk())
    assert starting_tree(7, "Cells") == tree  # the same every time, so drafts compare


def test_a_blank_title_becomes_the_default() -> None:
    assert note_title("  Cells ") == "Cells"
    assert note_title("   ") == DEFAULT_TITLE == "Untitled note"


def test_only_a_note_with_no_pdf_and_no_nodes_is_new(setup: Setup) -> None:
    book = setup.repo.create_notebook("Biology")
    blank = setup.repo.create_note(book.id, "Blank")
    imported = setup.repo.create_note(book.id, "Lecture", "notes/2/source.pdf")
    assert is_new_note(blank, [])
    assert not is_new_note(imported, [])
    assert not is_new_note(blank, setup.repo.load_tree(_lecture(setup.repo, book.id)["note"]))


# Making a note


def test_the_add_menu_offers_new_note_and_import(setup: Setup) -> None:
    _book(setup)
    menu = setup.reader.add_button.menu()
    assert menu is not None
    assert [a.text() for a in menu.actions()] == [NEW_NOTE_TEXT, IMPORT_PDF_TEXT]


def test_import_from_the_menu_asks_for_a_pdf(setup: Setup, qtbot: QtBot) -> None:
    book_id = _book(setup)
    with qtbot.waitSignal(setup.reader.import_requested) as signal:
        setup.reader.import_action.trigger()
    assert signal.args == [book_id]


def test_new_note_asks_for_a_title_with_the_default_selected(setup: Setup) -> None:
    _book(setup)
    setup.reader.new_note_action.trigger()
    popup = _popup(setup.reader)
    assert isinstance(popup, NamePopup)
    assert popup.name_edit.text() == DEFAULT_TITLE
    assert popup.name_edit.hasFocus() and popup.name_edit.selectedText() == DEFAULT_TITLE
    assert popup.confirm_button.text() == "Create"
    popup.reject()


def test_new_note_opens_in_edit_mode_on_an_empty_block_under_its_title(
    qtbot: QtBot, setup: Setup
) -> None:
    book_id = _book(setup, lecture=True)
    before = _note_ids(setup, book_id)
    note = _create(qtbot, setup, "Cell structure")
    reader = setup.reader
    assert _note_ids(setup, book_id) == [*before, note.id]  # after the other notes
    assert note.title == "Cell structure" and note.source_pdf is None
    assert reader.is_editing() and reader.is_new_note()
    assert reader.title_edit.text() == "Cell structure"
    chapter, block = reader.note_view.rows()
    assert chapter.item.node.type is NodeType.CHAPTER and chapter.text == "Cell structure"
    assert block.item.node.type is NodeType.BLOCK and block.text == ""
    assert block.item.node.parent_id == chapter.node_id
    box = _editor(setup)
    assert box.node_id == block.node_id and box.hasFocus()
    assert reader.note_view.marked_ids() == set()  # nothing changed yet
    assert setup.repo.load_tree(note.id) == []  # nothing stored before Save


def test_new_note_takes_the_default_title_when_left_blank(qtbot: QtBot, setup: Setup) -> None:
    _book(setup)
    assert _create(qtbot, setup, "   ").title == DEFAULT_TITLE


def test_escape_or_cancel_makes_no_note(qtbot: QtBot, setup: Setup) -> None:
    book_id = _book(setup, lecture=True)
    before = _note_ids(setup, book_id)
    popup = setup.reader.new_note()
    assert popup is not None
    QTest.keyClick(popup.name_edit, Qt.Key.Key_Escape)
    _gone(qtbot, setup.reader)
    popup = setup.reader.new_note()
    assert popup is not None
    QTest.mouseClick(popup.cancel_button, Qt.MouseButton.LeftButton)
    _gone(qtbot, setup.reader)
    assert _note_ids(setup, book_id) == before and not setup.reader.is_editing()


def test_the_empty_notebook_has_new_note_and_import_buttons(qtbot: QtBot, setup: Setup) -> None:
    book_id = _book(setup)
    reader = setup.reader
    assert reader.is_empty()
    assert reader.empty_new_button.isVisible() and reader.empty_import_button.isVisible()
    with qtbot.waitSignal(reader.import_requested):
        QTest.mouseClick(reader.empty_import_button, Qt.MouseButton.LeftButton)
    QTest.mouseClick(reader.empty_new_button, Qt.MouseButton.LeftButton)
    popup = _popup(reader)
    assert isinstance(popup, NamePopup)
    QTest.keyClick(popup.name_edit, Qt.Key.Key_Return)
    _gone(qtbot, reader)
    assert not reader.is_empty() and reader.is_editing()
    assert _editor(setup).node_id == BLOCK_ID
    assert [n.title for n in setup.repo.list_notes(book_id)] == [DEFAULT_TITLE]


def test_typing_enter_and_the_toolbar_work_at_once(qtbot: QtBot, setup: Setup) -> None:
    _book(setup)
    note = _create(qtbot, setup, "Cells")
    QTest.keyClicks(_editor(setup), "Organelles")
    QTest.keyClick(_editor(setup), Qt.Key.Key_Return)
    QTest.keyClicks(_editor(setup), "Mitochondria make energy")
    reader = setup.reader
    assert reader.selected_ids()
    reader.note_view.edit(BLOCK_ID)  # back to the first block, which the toolbar acts on
    assert reader.selected_ids() == (BLOCK_ID,)
    reader.toolbar.type_chosen.emit(NodeType.HEADING)  # Block type > Heading
    assert setup.reader.save_edits()
    assert _stored(setup.repo, note.id) == [
        (NodeType.CHAPTER, "Cells", None),
        (NodeType.HEADING, "Organelles", None),
        (NodeType.BLOCK, "Mitochondria make energy", None),
    ]


# Save, restart and search


def test_a_saved_blank_note_survives_a_restart_and_is_found_by_search(
    qtbot: QtBot, setup: Setup
) -> None:
    book_id = _book(setup)
    note = _create(qtbot, setup, "Photosynthesis")
    QTest.keyClicks(_editor(setup), "Chlorophyll absorbs light")
    assert setup.reader.save_edits()
    assert not setup.reader.is_editing() and not setup.reader.is_new_note()

    reopened = _reader(qtbot, setup.repo, setup.folder, setup.settings)
    assert reopened.show_notebook(book_id, note.id)
    assert not reopened.is_editing()  # saved: it opens to read, like any note
    assert reopened.title_label.full_text == "Photosynthesis"
    assert [(r.item.node.type, r.text) for r in reopened.note_view.rows()] == [
        (NodeType.CHAPTER, "Photosynthesis"),
        (NodeType.BLOCK, "Chlorophyll absorbs light"),
    ]
    assert [n.content for n in setup.repo.search("chlorophyll")] == ["Chlorophyll absorbs light"]
    reopened.search.setText("chlorophyll")
    assert len(reopened.note_view.matches) == 1


def test_save_keeps_an_untouched_new_note(qtbot: QtBot, setup: Setup) -> None:
    book_id = _book(setup)
    note = _create(qtbot, setup, "To fill in")
    assert setup.reader.save_edits()
    assert note.id in _note_ids(setup, book_id)
    assert _stored(setup.repo, note.id) == [
        (NodeType.CHAPTER, "To fill in", None),
        (NodeType.BLOCK, "", None),
    ]
    # Saved once, it is a normal note: editing it again and cancelling keeps it.
    assert setup.reader.enter_edit_mode() and setup.reader.cancel_edits()
    assert note.id in _note_ids(setup, book_id)


# Cancel and leaving


def test_cancel_on_an_untouched_new_note_leaves_nothing(qtbot: QtBot, setup: Setup) -> None:
    book_id = _book(setup, lecture=True)
    before = _note_ids(setup, book_id)
    note = _create(qtbot, setup)
    assert setup.reader.cancel_edits()
    assert _note_ids(setup, book_id) == before
    assert setup.repo.get_note(note.id) is None and setup.repo.load_draft(note.id) is None
    reader = setup.reader
    assert not reader.is_editing() and reader.note_id == before[-1]  # the note before it
    assert not popup_shown(reader)


def test_cancel_on_the_only_note_shows_the_empty_notebook(qtbot: QtBot, setup: Setup) -> None:
    book_id = _book(setup)
    _create(qtbot, setup)
    assert setup.reader.cancel_edits()
    assert _note_ids(setup, book_id) == [] and setup.reader.is_empty()


def test_cancel_after_typing_asks_before_discarding(qtbot: QtBot, setup: Setup) -> None:
    book_id = _book(setup, lecture=True)
    before = _note_ids(setup, book_id)
    note = _create(qtbot, setup)
    reader = setup.reader
    QTest.keyClicks(_editor(setup), "A thought")
    assert reader.cancel_edits()
    popup = _popup(reader)
    assert isinstance(popup, ConfirmPopup) and popup.objectName() == "discardPopup"
    assert popup.confirm_button.text() == "Discard"
    assert popup.cancel_button.text() == "Keep editing" and popup.cancel_button.hasFocus()
    assert DISCARD_TITLE == "Discard this new note?"

    # Keep editing: back to the note as it was.
    QTest.mouseClick(popup.cancel_button, Qt.MouseButton.LeftButton)
    _gone(qtbot, reader)
    assert reader.is_editing() and reader.note_id == note.id
    assert [r.text for r in reader.note_view.rows()][-1] == "A thought"

    # Discard: the note goes, with its draft.
    assert reader.editor is not None
    reader.editor.autosave_now()
    assert setup.repo.load_draft(note.id) is not None
    reader.cancel_edits()
    popup = _popup(reader)
    assert isinstance(popup, ConfirmPopup)
    QTest.mouseClick(popup.confirm_button, Qt.MouseButton.LeftButton)
    _gone(qtbot, reader)
    assert _note_ids(setup, book_id) == before and setup.repo.load_draft(note.id) is None
    assert not reader.is_editing()


def test_renaming_counts_as_typing(qtbot: QtBot, setup: Setup) -> None:
    _book(setup)
    _create(qtbot, setup)
    assert setup.reader.rename_note("Genetics")
    setup.reader.cancel_edits()
    assert isinstance(_popup(setup.reader), ConfirmPopup)
    _popup(setup.reader).reject()


@pytest.mark.parametrize("leave", ["another note", "back", "close", "new note"])
def test_leaving_an_untouched_new_note_deletes_it(qtbot: QtBot, setup: Setup, leave: str) -> None:
    book_id = _book(setup, lecture=True)
    lecture = _note_ids(setup, book_id)[0]
    note = _create(qtbot, setup)
    reader = setup.reader
    if leave == "another note":
        reader.open_note(lecture)
        assert reader.note_id == lecture and not reader.is_editing()
        assert reader.sidebar.note_order() == [lecture]
    elif leave == "back":
        with qtbot.waitSignal(reader.back_requested):
            QTest.mouseClick(reader.back_button, Qt.MouseButton.LeftButton)
    elif leave == "close":
        reader.shutdown()
    else:
        _create(qtbot, setup, "Second")  # SQLite may give it the deleted note's id
        assert [n.title for n in setup.repo.list_notes(book_id)] == ["Lecture 1", "Second"]
        return
    assert setup.repo.get_note(note.id) is None


def test_leaving_a_new_note_after_typing_keeps_its_draft(qtbot: QtBot, setup: Setup) -> None:
    book_id = _book(setup, lecture=True)
    lecture = _note_ids(setup, book_id)[0]
    note = _create(qtbot, setup)
    QTest.keyClicks(_editor(setup), "Keep me")
    setup.reader.open_note(lecture)
    assert note.id in _note_ids(setup, book_id)
    draft = setup.repo.load_draft(note.id)
    assert draft is not None and "Keep me" in [n.content for n in draft.nodes]
    # Back to it: still new, still in edit mode, with what was typed.
    setup.reader.open_note(note.id)
    assert setup.reader.is_editing() and setup.reader.is_new_note()
    assert [r.text for r in setup.reader.note_view.rows()] == [DEFAULT_TITLE, "Keep me"]


# Crash


def test_a_crash_before_the_first_save_recovers_the_new_note(qtbot: QtBot, setup: Setup) -> None:
    book_id = _book(setup)
    note = _create(qtbot, setup, "Enzymes")
    QTest.keyClicks(_editor(setup), "Catalysts")
    QTest.keyClick(_editor(setup), Qt.Key.Key_Return)
    QTest.keyClicks(_editor(setup), "Lower activation energy")
    editor = setup.reader.editor
    assert editor is not None
    editor.autosave_now()  # what the autosave timer does; then the app dies

    reopened = _reader(qtbot, setup.repo, setup.folder, setup.settings)
    assert reopened.show_notebook(book_id, note.id)
    assert reopened.is_editing() and reopened.is_new_note()
    assert [r.text for r in reopened.note_view.rows()] == [
        "Enzymes",
        "Catalysts",
        "Lower activation energy",
    ]
    assert "Recovered unsaved changes" in reopened.edit_status.text()
    # Only what was typed is marked: the starting chapter is not a change.
    view = reopened.note_view
    marked = {row.text for row in view.rows() if row.node_id in view.marked_ids()}
    assert "Enzymes" not in marked and "Lower activation energy" in marked
    assert reopened.save_edits()
    assert [c for _, c, _ in _stored(setup.repo, note.id)] == [
        "Enzymes",
        "Catalysts",
        "Lower activation energy",
    ]


def test_a_crash_with_nothing_typed_reopens_the_new_note_to_write(
    qtbot: QtBot, setup: Setup
) -> None:
    book_id = _book(setup)
    note = _create(qtbot, setup, "Later")
    reopened = _reader(qtbot, setup.repo, setup.folder, setup.settings)
    assert reopened.show_notebook(book_id, note.id)
    assert reopened.is_editing() and reopened.is_new_note()
    assert reopened.note_view.editor is not None
    assert reopened.note_view.editor.node_id == BLOCK_ID
    assert reopened.cancel_edits() and setup.repo.get_note(note.id) is None


# No PDF, no PDF features


def test_a_blank_note_shows_no_page_tags_and_no_page_preview(qtbot: QtBot, setup: Setup) -> None:
    _book(setup)
    _create(qtbot, setup, "Cells")
    QTest.keyClicks(_editor(setup), "Membranes")
    for row in setup.reader.note_view.rows():  # editing
        assert row.page is None and row.page_tag() == ""
    assert setup.reader.save_edits()
    for row in setup.reader.note_view.rows():  # reading
        assert row.page is None and row.page_tag() == ""
        assert setup.reader.open_page(row.node_id) is None
    assert not popup_shown(setup.reader)


def test_deleting_a_blank_note_does_not_mention_a_pdf(qtbot: QtBot, setup: Setup) -> None:
    _book(setup)
    _create(qtbot, setup, "Cells")
    QTest.keyClicks(_editor(setup), "Membranes")
    setup.reader.save_edits()
    popup = setup.reader.delete_note()
    assert popup is not None
    assert popup.message_label.text() == delete_note_message("Cells", has_pdf=False)
    assert "PDF" not in popup.message_label.text()
    assert "PDF" in delete_note_message("Lecture")
    popup.reject()


# The title chapter and the note title are one thing


def test_editing_the_title_chapter_renames_the_note_with_no_extra_sidebar_entry(
    qtbot: QtBot, setup: Setup
) -> None:
    book_id = _book(setup)
    note = _create(qtbot, setup)  # "Untitled note"
    reader = setup.reader
    box = _editor(setup)
    QTest.keyClicks(box, "Cells")
    assert reader.note_view.edit(CHAPTER_ID)
    _editor(setup).selectAll()
    QTest.keyClicks(_editor(setup), "Chapter 1")
    assert reader.title_edit.text() == "Chapter 1"
    assert reader.sidebar.entry_texts() == ["Chapter 1"]
    # Other chapters are not listed: the sidebar holds note titles only.
    QTest.keyClick(_editor(setup), Qt.Key.Key_End)
    QTest.keyClick(_editor(setup), Qt.Key.Key_Return)
    QTest.keyClicks(_editor(setup), "Part 2")
    part = reader.note_view.editing_row
    assert part is not None and reader.editor is not None
    reader.editor.set_type([part.node_id], NodeType.CHAPTER)
    assert reader.save_edits()
    assert reader.sidebar.entry_texts() == ["Chapter 1"]
    assert [n.title for n in setup.repo.list_notes(book_id)] == ["Chapter 1"]
    assert reader.title_label.full_text == "Chapter 1" and reader.note_id == note.id

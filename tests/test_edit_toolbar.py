"""The edit toolbar in the reader (task 4.2).

Checks the "Done when" list: every control acts on the selection; controls are disabled
when nothing is selected; pasting a screenshot makes a picture node whose PNG is in the
note's images folder; after undo the PNG is gone, and redo brings it back.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QMimeData, QSettings, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.model import NodeType, Style
from notes_helper.core.toolbar import IMAGES_DIR, NOTES_DIR
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.editor.toolbar import EditToolbar
from notes_helper.ui.overlay import ConfirmPopup, PopupOverlay
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.row_look import note_colour
from notes_helper.ui.settings.store import CONFIRM_DELETE
from notes_helper.ui.theme import DARK, LIGHT
from test_reader_screen import WAIT_MS, Setup, _lecture, _long_note, _open, _reader

CACHE = "Cache is another form of internal memory"
LINE = "Internal memory is often main memory"
REGISTERS = "Registers are local memory"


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


def _start(setup: Setup) -> tuple[dict[str, int], NoteEditor]:
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    _open(setup, ids)
    assert setup.reader.enter_edit_mode()
    editor = setup.reader.editor
    assert editor is not None
    return ids, editor


def _select(setup: Setup, node_id: int) -> None:
    assert setup.reader.note_view.edit(node_id)
    assert setup.reader.tools.selected_ids() == (node_id,)


def _screenshot() -> QImage:
    image = QImage(40, 20, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    return image


def _images(setup: Setup, note_id: int) -> set[str]:
    folder = setup.folder / NOTES_DIR / str(note_id) / IMAGES_DIR
    return {p.name for p in folder.glob("pasted-*.png")} if folder.is_dir() else set()


def test_controls_are_disabled_until_something_is_selected(setup: Setup) -> None:
    ids, _ = _start(setup)
    bar = setup.reader.toolbar
    assert not any(c.isEnabled() for c in bar.selection_controls)

    _select(setup, ids[CACHE])
    assert all(c.isEnabled() for c in bar.selection_controls)
    assert bar.type_button.text() == "Line"


def test_type_size_and_colour_act_on_the_selection(setup: Setup) -> None:
    ids, editor = _start(setup)
    bar = setup.reader.toolbar
    _select(setup, ids[CACHE])

    bar.type_chosen.emit(NodeType.HEADING)
    assert editor.tree[ids[CACHE]].type is NodeType.HEADING
    assert bar.type_button.text() == "Heading"
    assert setup.reader.tools.selected_ids() == (ids[CACHE],)  # still selected after the redraw

    plain = setup.reader.note_view.row(ids[CACHE])
    assert plain is not None
    plain_size = plain.text_font.pixelSize()
    bar.size_chosen.emit("huge")
    bar.swatches["red"].click()
    assert editor.tree[ids[CACHE]].style == Style(size="huge", colour="red")
    row = setup.reader.note_view.row(ids[CACHE])
    assert row is not None
    assert row.text_font.pixelSize() > plain_size
    assert row.text_colour().name() == DARK.note_red
    bar.swatches[None].click()
    assert editor.tree[ids[CACHE]].style == Style(size="huge")

    # Each control was one undo step; the others did not change.
    for _ in range(4):
        setup.reader.undo_button.click()
    assert editor.tree[ids[CACHE]].type is NodeType.LINE
    assert editor.tree[ids[CACHE]].style == Style()
    assert editor.tree[ids[LINE]].style == Style()


def test_white_swatch_stays_legible_in_light(setup: Setup) -> None:
    assert note_colour(LIGHT, "white") == LIGHT.note_white != "#ffffff"
    assert note_colour(DARK, None) is None


def test_indent_outdent_insert_and_delete_act_on_the_selection(setup: Setup) -> None:
    setup.settings.setValue(CONFIRM_DELETE.key, False)  # Remove line and Drop block act at once
    ids, editor = _start(setup)
    bar = setup.reader.toolbar
    _select(setup, ids[CACHE])
    bar.indent_clicked.emit()
    assert editor.tree[ids[CACHE]].parent_id == ids[LINE]
    assert setup.reader.tools.selected_ids() == (ids[CACHE],)
    bar.outdent_clicked.emit()
    assert editor.tree.parent(ids[CACHE]) == editor.tree.parent(ids[LINE])

    bar.insert_chosen.emit(NodeType.HEADING)
    (new_id,) = setup.reader.tools.selected_ids()
    new = editor.tree[new_id]
    assert new.type is NodeType.HEADING and new.content == ""
    assert new.parent_id == editor.tree[ids[CACHE]].parent_id
    assert new.position == editor.tree[ids[CACHE]].position + 1

    _select(setup, ids[LINE])
    bar.remove_line_clicked.emit()
    assert ids[LINE] not in editor.tree and ids[REGISTERS] in editor.tree  # promoted
    setup.reader.editing.undo()
    _select(setup, ids[LINE])
    bar.drop_block_clicked.emit()
    assert ids[LINE] not in editor.tree and ids[REGISTERS] not in editor.tree


@pytest.mark.parametrize("confirm", [True, False])
def test_drop_block_keeps_the_place_when_its_row_is_scrolled_past(
    qtbot: QtBot, setup: Setup, confirm: bool
) -> None:
    """Drop block with the block's row scrolled up past the top (reading down its lines)
    used to jump to the note's start: the row at the top was deleted, so the scroll had
    nothing to go back to, and after the question the focus was left on the reader. Now
    the row below the dropped block takes its place and the focus."""
    setup.settings.setValue(CONFIRM_DELETE.key, confirm)
    book = setup.repo.create_notebook("Computer Organization")
    note_id = _long_note(setup.repo, book.id, "Long", 40)
    reader = setup.reader
    reader.show_notebook(book.id, note_id)
    assert reader.enter_edit_mode()
    editor = reader.editor
    assert editor is not None
    view = reader.note_view
    block = next(n for n in editor.tree.walk() if n.content == "Block 20")
    after = next(n for n in editor.tree.walk() if n.content == "Block 21")
    row = view.row(block.id)
    assert row is not None
    rect = row.outline_rect()
    QTest.mouseClick(
        row, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, rect.center().toPoint()
    )
    view_editor = view.editor
    assert view_editor is not None
    QTest.keyClick(view_editor, Qt.Key.Key_Escape)
    assert reader.tools.selected_ids() == (block.id,)
    bar = view.verticalScrollBar()
    bar.setValue(view.row_y(row) + 150)  # down into the block's lines
    assert view.row_at_top() is not row and view.row_y(row) < bar.value()
    toolbar = reader.toolbar
    QTest.mouseClick(toolbar.delete_button, Qt.MouseButton.LeftButton)
    item = next(b for b in toolbar.delete_popover.buttons() if b.text() == "Drop Block")
    QTest.mouseClick(item, Qt.MouseButton.LeftButton)
    if confirm:
        overlays = [o for o in reader.window().findChildren(PopupOverlay) if not o._closing]
        popup = overlays[-1].popup
        assert isinstance(popup, ConfirmPopup)
        QTest.mouseClick(popup.confirm_button, Qt.MouseButton.LeftButton)
        qtbot.waitUntil(lambda: not reader.window().findChildren(PopupOverlay), timeout=WAIT_MS)
    assert block.id not in editor.tree
    below = view.row(after.id)
    assert below is not None
    # The row below the block is where the block's row was: near the top, not at the
    # note's start. (Choosing from the Delete popover scrolls the selected row back into
    # view first, as giving it the focus does.)
    top = bar.value()
    assert top > 0 and top <= view.row_y(below) <= top + 60
    focused = QApplication.focusWidget()
    assert isinstance(focused, NodeRow) and focused.node_id == after.id


def test_popovers_hold_the_mockup_items(setup: Setup) -> None:
    bar = setup.reader.toolbar
    assert [b.text() for b in bar.insert_popover.buttons()] == [
        "+ Chapter",  # task 6.6
        "+ Heading",
        "+ Block",
        "+ Line",  # task 6.6
        "+ Image",
        "+ Table",  # task 6.9
        "+ Graph…",  # task 8.10
        "+ Chart…",  # task 9.21
        "+ Diagram…",  # task 9.25
    ]
    assert [b.text() for b in bar.delete_popover.buttons()] == ["Remove Line", "Drop Block"]
    assert list(bar.swatches) == ["white", "blue", "green", "yellow", "red", None]


def test_pasted_screenshot_lives_and_dies_with_its_node(setup: Setup) -> None:
    ids, editor = _start(setup)
    note_id = ids["note"]
    inline = setup.reader.note_view
    _select(setup, ids[CACHE])
    mime = QMimeData()
    mime.setImageData(_screenshot())
    assert inline.editor is not None
    inline.editor.insertFromMimeData(mime)

    pictures = [n for n in editor.tree.walk() if n.type is NodeType.IMAGE and n.source_page is None]
    assert len(pictures) == 1
    picture = pictures[0]
    assert picture.parent_id == editor.tree[ids[CACHE]].parent_id
    assert picture.position == editor.tree[ids[CACHE]].position + 1
    assert picture.image_path is not None
    assert picture.image_path.startswith(f"{NOTES_DIR}/{note_id}/{IMAGES_DIR}/")
    file = setup.folder / picture.image_path
    assert QImage(str(file)).size() == _screenshot().size()

    setup.reader.editing.undo()  # one step
    assert picture.id not in editor.tree and not file.exists()
    setup.reader.editing.redo()
    assert file.exists()

    setup.reader.editing.undo()
    assert setup.reader.leave_edit_mode()
    assert not file.exists() and _images(setup, note_id) == set()


def test_saved_pictures_stay_and_an_unchanged_edit_keeps_them(setup: Setup) -> None:
    ids, _ = _start(setup)
    note_id = ids["note"]
    _select(setup, ids[CACHE])
    assert setup.reader.tools.insert_picture(_screenshot())
    (name,) = _images(setup, note_id)
    assert setup.reader.save_edits()
    stored = Tree.from_forest(setup.repo.load_tree(note_id))
    assert any(n.image_path and n.image_path.endswith(name) for n in stored.walk())

    assert setup.reader.enter_edit_mode()
    assert setup.reader.leave_edit_mode()
    assert _images(setup, note_id) == {name}


def test_imported_pictures_are_never_deleted(setup: Setup) -> None:
    ids, _ = _start(setup)
    imported = setup.folder / NOTES_DIR / str(ids["note"]) / IMAGES_DIR / "a.png"
    imported.parent.mkdir(parents=True, exist_ok=True)
    imported.write_bytes(b"x")
    _select(setup, ids[CACHE])
    assert setup.reader.tools.insert_picture(_screenshot())
    setup.reader.editing.undo()
    assert setup.reader.save_edits()
    assert imported.exists() and _images(setup, ids["note"]) == set()


def test_nothing_selected_pastes_nothing(setup: Setup) -> None:
    ids, editor = _start(setup)
    before = editor.tree
    assert not setup.reader.tools.insert_picture(_screenshot())
    assert editor.tree == before and _images(setup, ids["note"]) == set()


# The status banner


def test_status_banner_is_hidden_until_there_is_a_message(qtbot: QtBot) -> None:
    bar = EditToolbar("Undo", "Redo")
    qtbot.addWidget(bar)
    bar.resize(1000, 60)
    bar.show()
    empty_height = bar.sizeHint().height()
    assert not bar.status.isVisible()

    bar.status.setText("Recovered unsaved changes (2 edited, 1 added; note renamed). " * 3)
    assert bar.status.isVisible() and bar.sizeHint().height() > empty_height

    QTest.mouseClick(bar.status.dismiss_button, Qt.MouseButton.LeftButton)
    assert not bar.status.isVisible() and bar.status.text() == ""
    assert bar.sizeHint().height() == empty_height


def test_a_long_message_leaves_the_controls_on_one_unsquashed_row(qtbot: QtBot) -> None:
    bar = EditToolbar("Undo", "Redo")
    qtbot.addWidget(bar)
    bar.status.setText("Recovered unsaved changes (12 edited, 3 added; note renamed). " * 4)
    bar.resize(bar.minimumSizeHint().width(), 200)
    bar.show()
    qtbot.waitExposed(bar)
    controls = [tool for tool in (*bar.row.tools(), bar.more_button) if tool.isVisible()]
    assert controls == [bar.undo_button, bar.redo_button, bar.more_button]  # as narrow as it gets
    centres = {c.geometry().center().y() for c in controls}
    assert max(centres) - min(centres) <= 1  # one row
    for control in controls:  # no label cut short
        assert control.width() >= control.minimumSizeHint().width()
    assert bar.status.geometry().top() >= max(c.geometry().bottom() for c in controls)
    assert bar.status.width() > bar.width() - 40  # the whole bar's


def test_leaving_edit_mode_clears_the_message(setup: Setup) -> None:
    _start(setup)
    setup.reader.edit_status.setText("That file is not a picture the app can read.")
    assert setup.reader.save_edits()
    assert setup.reader.edit_status.text() == ""
    assert setup.reader.enter_edit_mode()
    assert not setup.reader.edit_status.isVisible()
    setup.reader.edit_status.setText("Something")
    assert setup.reader.leave_edit_mode()
    assert setup.reader.edit_status.text() == ""

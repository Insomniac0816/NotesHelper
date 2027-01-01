"""The crop tool in the PDF pane (task 8.2), driven with real mouse and key input.

Checks: a box drawn with the mouse or the keyboard, Esc leaving crop mode; Insert as
cropped image adds a sharp picture row with ``source_page`` as one undo step; Extract text
adds the visible text as lines with ``source_page``; the menu offers only the image for a
box with no text and says why; a tiny box is ignored; a box across two pages stays on the
first; from PDF only the note comes back (Split); outside edit mode, edit mode starts and
Cancel takes the insert back; no crop for a blank note or a missing PDF; and the focus
ends on the inserted row every time.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QPalette
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QWidgetAction
from pytestqt.qtbot import QtBot

from notes_helper.core.crop import PICTURE_LABEL, TEXT_LABEL
from notes_helper.core.graph import Graph, GraphLine
from notes_helper.core.model import NodeType
from notes_helper.core.theme_tokens import DARK
from notes_helper.db.files import note_dir
from notes_helper.importer.crop import CROP_SCALE
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.reader.pdf_crop import (
    END_OF_NOTE_TEXT,
    END_TIP,
    KEY_STEP_PT,
    PICTURE_TEXT_ACTION_TEXT,
    PICTURE_TEXT_TIP,
    START_SHARE,
    CropOverlay,
)
from notes_helper.ui.reader.pdf_pages import Load
from notes_helper.ui.reader.pdf_pane import PdfPane
from notes_helper.ui.reader.pdf_place import PdfMode, ScrollMode
from pdf_builder import PageSpec, build_pdf, read_png
from test_reader_screen import WAIT_MS, Setup, _lecture, _open
from test_reader_screen import _theme as _theme
from test_reader_screen import setup as setup

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
WIDTH, HEIGHT = 600.0, 800.0
TEXT_BOX = (30.0, 85.0, 260.0, 150.0)  # "Alpha line" and "Beta line"
PICTURE_BOX = (30.0, 290.0, 250.0, 410.0)  # the blue picture alone
CURRENT = "Refers to whether memory is internal or external"


def _page() -> PageSpec:
    return (
        PageSpec(WIDTH, HEIGHT)
        .text("Alpha line", 40, 100)
        .text("Beta line", 40, 130)
        .image(40, 300, 200, 100, (20, 20), (0, 120, 200), False)
    )


@pytest.fixture
def crop(setup: Setup, qtbot: QtBot) -> tuple[Setup, dict[str, int]]:
    """The lecture with a kept three-page PDF, open in Split, reading."""
    book = setup.repo.create_notebook("General Notes")
    ids = _lecture(setup.repo, book.id)
    for n in range(50):  # long enough that the end of the note is out of view
        setup.repo.add_node(ids["note"], NodeType.LINE, f"Filler {n}", source_page=3)
    folder = note_dir(setup.folder, ids["note"])
    folder.mkdir(parents=True, exist_ok=True)
    build_pdf(folder / "source.pdf", [_page(), _page(), _page()])
    setup.repo.update_note(ids["note"], source_file=f"notes/{ids['note']}/source.pdf")
    _open(setup, ids)
    reader = setup.reader
    qtbot.waitUntil(lambda: reader.pdf.pdf_pages.load is Load.READY, timeout=WAIT_MS)
    assert reader.pdf.set_pdf_mode(PdfMode.SPLIT)
    qtbot.waitUntil(lambda: reader.pdf_pane.canvas.slot(1) is not None, timeout=WAIT_MS)
    return setup, ids


def _pane(setup: Setup) -> PdfPane:
    return setup.reader.pdf_pane


def _overlay(setup: Setup) -> CropOverlay:
    return setup.reader.pdf_pane.crop_overlay


def _at(pane: PdfPane, page: int, x: float, y: float) -> QPoint:
    """Points on ``page`` as a point on the canvas (and so on the overlay)."""
    slot = pane.canvas.slot(page)
    assert slot is not None
    return QPoint(
        round(slot.left() + x * slot.width() / WIDTH),
        round(slot.top() + y * slot.height() / HEIGHT),
    )


def _drag(pane: PdfPane, start: QPoint, end: QPoint) -> None:
    overlay = pane.crop_overlay
    QTest.mousePress(overlay, LEFT, NONE, start)
    middle = QPoint((start.x() + end.x()) // 2, (start.y() + end.y()) // 2)
    QTest.mouseMove(overlay, middle)
    QTest.mouseMove(overlay, end)
    QTest.mouseRelease(overlay, LEFT, NONE, end)


def _drag_box(pane: PdfPane, box: tuple[float, float, float, float], page: int = 1) -> None:
    _drag(pane, _at(pane, page, box[0], box[1]), _at(pane, page, box[2], box[3]))


def _menu(qtbot: QtBot, pane: PdfPane) -> QMenu:
    qtbot.waitUntil(lambda: pane.crop_menu is not None and pane.crop_menu.isVisible())
    menu = pane.crop_menu
    assert menu is not None
    return menu


def _key(key: Qt.Key, mods: Qt.KeyboardModifier = NONE) -> None:
    widget = QApplication.focusWidget()
    assert widget is not None
    QTest.keyClick(widget, key, mods)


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


def _saved_ids(setup: Setup, note_id: int) -> set[int]:
    return {n.node.id for r in setup.repo.load_tree(note_id) for n in r.walk()}


def _row_in_view(setup: Setup, node_id: int) -> bool:
    view = setup.reader.note_view
    row = view.row(node_id)
    if row is None or not row.isVisible():
        return False
    top = row.mapTo(view.viewport(), QPoint(0, 0)).y()
    return top >= 0 and top + row.height() <= view.viewport().height()


def _new_nodes(editor: NoteEditor, before: set[int]) -> list[int]:
    return [n.id for n in editor.tree.walk() if n.id not in before]


def _editor(setup: Setup) -> NoteEditor:
    editor = setup.reader.editor
    assert editor is not None
    return editor


def _click_row(qtbot: QtBot, setup: Setup, node_id: int) -> None:
    row = setup.reader.note_view.row(node_id)
    assert row is not None
    QTest.mouseClick(row, LEFT, NONE, QPoint(row.width() // 2, row.height() // 2))
    qtbot.waitUntil(lambda: _focused_row_id(setup) == node_id)


# Drawing a box, and the picture


def test_a_box_drawn_with_the_mouse_inserts_a_sharp_picture_as_one_undo_step(
    qtbot: QtBot, crop: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = crop
    reader, pane = setup.reader, _pane(setup)
    assert not reader.is_editing()
    QTest.mouseClick(pane.crop_button, LEFT)
    assert pane.crop_mode and _overlay(setup).isVisible()
    assert QApplication.focusWidget() is pane.area  # the page, for the box's keys
    tree_ids = _saved_ids(setup, ids["note"])
    _drag_box(pane, PICTURE_BOX)
    box = _overlay(setup).box
    assert box is not None and _overlay(setup).page == 1
    assert box == pytest.approx(PICTURE_BOX, abs=2)
    menu = _menu(qtbot, pane)
    image, text = pane.crop_actions()
    # A box over a picture alone: the image, or the text read from it (task 8.4).
    assert image.isEnabled() and text.isEnabled()
    assert text.text() == PICTURE_TEXT_ACTION_TEXT and text.toolTip() == PICTURE_TEXT_TIP
    assert menu.activeAction() is image
    QTest.keyClick(menu, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: reader.is_editing())  # edit mode started for it
    editor = _editor(setup)
    (new,) = _new_nodes(editor, tree_ids)
    node = editor.tree[new]
    assert node.type is NodeType.IMAGE and node.source_page == 1
    assert editor.session.history.undo_label == PICTURE_LABEL
    assert not pane.crop_mode
    qtbot.waitUntil(lambda: _focused_row_id(setup) == new)
    assert _row_in_view(setup, new)  # at the end of the long note, scrolled to
    assert node.image_path is not None
    picture = read_png(setup.folder / node.image_path)
    assert picture.width == pytest.approx((PICTURE_BOX[2] - PICTURE_BOX[0]) * CROP_SCALE, abs=12)
    _key(Qt.Key.Key_Z, CTRL)  # one undo takes it all back
    assert new not in editor.tree
    assert not editor.can_undo


def test_a_box_drawn_with_the_keyboard_extracts_its_text_after_the_row_in_focus(
    qtbot: QtBot, crop: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = crop
    reader, pane, overlay = setup.reader, _pane(setup), _overlay(setup)
    _click_row(qtbot, setup, ids[CURRENT])
    _key(Qt.Key.Key_R, CTRL | SHIFT)
    assert pane.crop_mode and QApplication.focusWidget() is pane.area
    _key(Qt.Key.Key_Right)  # the first arrow puts a box in the middle of the page
    box = overlay.box
    assert box is not None
    side = WIDTH * START_SHARE
    assert box == pytest.approx(
        ((WIDTH - side) / 2, HEIGHT * 0.3, (WIDTH + side) / 2, HEIGHT * 0.7)
    )
    for _ in range(18):
        _key(Qt.Key.Key_Left)
        _key(Qt.Key.Key_Up)
    box = overlay.box
    assert box is not None and box[0] == 0 and box[1] == pytest.approx(240 - 18 * KEY_STEP_PT)
    _key(Qt.Key.Key_Right)
    _key(Qt.Key.Key_Right, CTRL)  # one point
    _key(Qt.Key.Key_Down, SHIFT)  # taller
    _key(Qt.Key.Key_Left, SHIFT)  # narrower
    box = overlay.box
    assert box is not None
    assert box[0] == pytest.approx(KEY_STEP_PT + 1)
    assert box[2] - box[0] == pytest.approx(side - KEY_STEP_PT)
    assert box[3] - box[1] == pytest.approx(HEIGHT * START_SHARE + KEY_STEP_PT)
    # The box holds both lines and the picture under them: only the text comes.
    _key(Qt.Key.Key_Return)
    menu = _menu(qtbot, pane)
    _, text = pane.crop_actions()
    assert text.isEnabled()
    QTest.keyClick(menu, Qt.Key.Key_Down)
    QTest.keyClick(menu, Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: reader.is_editing())
    editor = _editor(setup)
    parent = editor.tree[ids[CURRENT]].parent_id
    siblings = [n.id for n in editor.tree.children(parent)]
    at = siblings.index(ids[CURRENT])
    first, second = siblings[at + 1 : at + 3]
    assert [(editor.tree[i].type, editor.tree[i].content, editor.tree[i].source_page)
            for i in (first, second)] == [
        (NodeType.LINE, "Alpha line", 1),
        (NodeType.LINE, "Beta line", 1),
    ]  # fmt: skip
    assert editor.session.history.undo_label == TEXT_LABEL
    qtbot.waitUntil(lambda: _focused_row_id(setup) == first)


def test_in_edit_mode_the_crop_goes_after_the_selected_row(
    qtbot: QtBot, crop: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = crop
    reader, pane = setup.reader, _pane(setup)
    QTest.mouseClick(reader.edit_button, LEFT)
    assert reader.is_editing()
    _click_row(qtbot, setup, ids[CURRENT])
    assert reader.tools.selected_ids() == (ids[CURRENT],)
    QTest.mouseClick(pane.crop_button, LEFT)
    _drag_box(pane, TEXT_BOX, page=1)
    menu = _menu(qtbot, pane)
    QTest.keyClick(menu, Qt.Key.Key_Down)
    QTest.keyClick(menu, Qt.Key.Key_Return)
    editor = _editor(setup)
    parent = editor.tree[ids[CURRENT]].parent_id
    siblings = [n.id for n in editor.tree.children(parent)]
    new = siblings[siblings.index(ids[CURRENT]) + 1]
    assert editor.tree[new].content == "Alpha line"
    qtbot.waitUntil(lambda: _focused_row_id(setup) == new)


def test_undo_takes_back_an_insert_that_started_edit_mode(
    qtbot: QtBot, crop: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = crop
    reader, pane = setup.reader, _pane(setup)
    before = _saved_ids(setup, ids["note"])
    QTest.mouseClick(pane.crop_button, LEFT)
    _drag_box(pane, PICTURE_BOX)
    QTest.keyClick(_menu(qtbot, pane), Qt.Key.Key_Return)
    qtbot.waitUntil(lambda: reader.is_editing())
    (new,) = _new_nodes(_editor(setup), before)
    picture = _editor(setup).tree[new].image_path
    assert picture is not None and (setup.folder / picture).is_file()
    QTest.mouseClick(reader.undo_button, LEFT)
    QTest.mouseClick(reader.edit_button, LEFT)
    assert not reader.is_editing()
    after = _saved_ids(setup, ids["note"])
    assert after == before
    assert not (setup.folder / picture).exists()


# Leaving crop mode, and boxes that are not taken


def test_esc_leaves_crop_mode_and_a_click_or_tiny_box_is_ignored(
    qtbot: QtBot, crop: tuple[Setup, dict[str, int]]
) -> None:
    setup, _ids = crop
    pane, overlay = _pane(setup), _overlay(setup)
    QTest.mouseClick(pane.crop_button, LEFT)
    start = _at(pane, 1, 100, 100)
    QTest.mouseClick(overlay, LEFT, NONE, start)  # a click
    _drag(pane, start, start + QPoint(3, 3))  # a few pixels
    assert overlay.box is None and pane.crop_menu is None and pane.crop_mode
    _drag_box(pane, PICTURE_BOX)
    menu = _menu(qtbot, pane)
    QTest.keyClick(menu, Qt.Key.Key_Escape)  # the menu closes; the box stays
    qtbot.waitUntil(lambda: not menu.isVisible())
    qtbot.waitUntil(lambda: QApplication.focusWidget() is pane.area)
    assert pane.crop_mode and overlay.box is not None
    _key(Qt.Key.Key_Escape)
    assert not pane.crop_mode and not overlay.isVisible() and overlay.box is None
    assert QApplication.focusWidget() is pane.area
    assert not setup.reader.is_editing()
    _key(Qt.Key.Key_R, CTRL | SHIFT)  # the key starts it again and leaves it again
    assert pane.crop_mode
    _key(Qt.Key.Key_R, CTRL | SHIFT)
    assert not pane.crop_mode


def test_a_box_across_two_pages_stays_on_the_page_it_started_on(
    qtbot: QtBot, crop: tuple[Setup, dict[str, int]]
) -> None:
    setup, _ids = crop
    pane, overlay = _pane(setup), _overlay(setup)
    pane.set_scroll_mode(ScrollMode.CONTINUOUS)
    qtbot.waitUntil(lambda: pane.canvas.slot(2) is not None)
    QTest.mouseClick(pane.crop_button, LEFT)
    _drag(pane, _at(pane, 1, 100, 700), _at(pane, 2, 300, 100))
    box = overlay.box
    assert overlay.page == 1 and box is not None
    assert box == pytest.approx((100, 700, 300, HEIGHT), abs=2)
    _menu(qtbot, pane).close()


def test_from_pdf_only_the_note_comes_back_with_the_focus_on_the_new_row(
    qtbot: QtBot, crop: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = crop
    reader, pane = setup.reader, _pane(setup)
    assert reader.pdf.set_pdf_mode(PdfMode.PDF)
    qtbot.waitUntil(lambda: not reader.note_panel.isVisible())
    before = _saved_ids(setup, ids["note"])
    QTest.mouseClick(pane.crop_button, LEFT)
    _drag_box(pane, TEXT_BOX)
    menu = _menu(qtbot, pane)
    # No row picked and the note hidden: the menu warns where the crop will go.
    _image, _text, warning = pane.crop_actions()
    assert warning.text() == END_OF_NOTE_TEXT and not warning.isEnabled()
    assert warning.toolTip() == END_TIP
    assert isinstance(warning, QWidgetAction)
    label = warning.defaultWidget()
    assert isinstance(label, QLabel) and END_OF_NOTE_TEXT in label.text()
    assert label.isVisible()
    colour = label.palette().color(QPalette.ColorRole.WindowText).name()
    assert colour == DARK.danger.lower()  # red, not the grey of a disabled item
    QTest.keyClick(menu, Qt.Key.Key_Down)
    QTest.keyClick(menu, Qt.Key.Key_Return)
    assert reader.pdf.effective_pdf_mode() is PdfMode.SPLIT
    assert reader.is_editing()
    editor = _editor(setup)
    new = _new_nodes(editor, before)
    assert [editor.tree[i].content for i in new] == ["Alpha line", "Beta line"]
    # With no row picked, the text goes at the end of the note.
    assert [n.id for n in editor.tree.children(None)][-2:] == new
    qtbot.wait(100)  # the note settles once shown (a deferred scroll)
    qtbot.waitUntil(lambda: _focused_row_id(setup) == new[0])
    assert _row_in_view(setup, new[0])  # the note jumped to it, at the end


# When there is no crop


def test_no_crop_for_a_blank_note_or_a_missing_pdf(
    qtbot: QtBot, crop: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = crop
    reader = setup.reader
    book = setup.repo.list_notebooks()[0]
    blank = setup.repo.create_note(book.id, "Blank")
    setup.repo.add_node(blank.id, NodeType.BLOCK, "typed", source_page=None)
    assert reader.show_notebook(book.id, blank.id)
    assert not reader.page_tools.toggle_crop()
    assert not reader.pdf_pane.isVisible() and not reader.pdf_pane.crop_mode
    _key(Qt.Key.Key_R, CTRL | SHIFT)
    assert not reader.pdf_pane.crop_mode
    Path(note_dir(setup.folder, ids["note"]) / "source.pdf").unlink()
    assert reader.show_notebook(book.id, ids["note"])
    qtbot.waitUntil(lambda: reader.pdf.pdf_pages.load is Load.FAILED, timeout=WAIT_MS)
    assert not reader.page_tools.toggle_crop()
    assert not reader.pdf_pane.crop_mode


def test_from_pdf_only_a_graph_from_the_workshop_brings_the_note_back(
    qtbot: QtBot, crop: tuple[Setup, dict[str, int]]
) -> None:
    """Task 8.10: "Insert into note" follows the same rules as a crop."""
    setup, ids = crop
    reader = setup.reader
    _click_row(qtbot, setup, ids[CURRENT])
    assert reader.pdf.set_pdf_mode(PdfMode.PDF)
    qtbot.waitUntil(lambda: not reader.note_panel.isVisible())
    graph = Graph((GraphLine("y = x^2"),))
    assert reader.drawings.insert_graph(graph)
    assert reader.pdf.effective_pdf_mode() is PdfMode.SPLIT and reader.is_editing()
    tree = _editor(setup).tree
    siblings = [n.id for n in tree.children(tree[ids[CURRENT]].parent_id)]
    new = siblings[siblings.index(ids[CURRENT]) + 1]
    assert tree[new].graph == graph.to_json()
    qtbot.waitUntil(lambda: _focused_row_id(setup) == new and _row_in_view(setup, new))


def test_no_end_of_note_warning_when_a_row_is_picked_or_the_note_shows(
    qtbot: QtBot, crop: tuple[Setup, dict[str, int]]
) -> None:
    setup, ids = crop
    reader, pane = setup.reader, _pane(setup)
    QTest.mouseClick(pane.crop_button, LEFT)  # Split: the student sees the note
    _drag_box(pane, TEXT_BOX)
    assert len(pane.crop_actions()) == 2
    QTest.keyClick(_menu(qtbot, pane), Qt.Key.Key_Escape)
    _key(Qt.Key.Key_Escape)
    _click_row(qtbot, setup, ids[CURRENT])  # a row picked, then PDF only
    assert reader.pdf.set_pdf_mode(PdfMode.PDF)
    qtbot.waitUntil(lambda: not reader.note_panel.isVisible())
    QTest.mouseClick(pane.crop_button, LEFT)
    _drag_box(pane, TEXT_BOX)
    menu = _menu(qtbot, pane)
    assert len(pane.crop_actions()) == 2  # it goes after that row: no warning
    QTest.keyClick(menu, Qt.Key.Key_Down)
    QTest.keyClick(menu, Qt.Key.Key_Return)
    editor = _editor(setup)
    siblings = [n.id for n in editor.tree.children(editor.tree[ids[CURRENT]].parent_id)]
    new = siblings[siblings.index(ids[CURRENT]) + 1]
    assert editor.tree[new].content == "Alpha line"
    qtbot.waitUntil(lambda: _focused_row_id(setup) == new)

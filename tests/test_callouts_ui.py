"""Callouts on the page (task 8.13), with real clicks and keys: the Format and row menus,
the box around a row and everything under it, folding, moving, Save, and the PDF."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QMarginsF, QPoint, QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QContextMenuEvent, QHelpEvent, QPageSize, QPdfWriter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QToolTip
from pytestqt.qtbot import QtBot

from notes_helper.core import toolbar as choices
from notes_helper.core.callout import CALLOUTS, Callout, fill
from notes_helper.core.history import SetMarks
from notes_helper.core.marks import Format, Mark
from notes_helper.core.model import NodeType, Style
from notes_helper.core.toolbar import drop_levels
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui.reader.node_row import NodeRow, RowKind
from notes_helper.ui.reader.note_view import Card
from notes_helper.ui.reader.pdf_export import (
    PAGE_MARGIN,
    SOURCE_DPI,
    WRITER_DPI,
    build_document,
    page_boxes,
    print_pages,
)
from notes_helper.ui.theme import DARK
from test_formatting_ui import (  # noqa: F401 (fixtures)
    CACHE,
    CTRL,
    LEFT,
    Window,
    _theme,
)
from test_pdf_export import _look

TIP, WARNING = Callout.TIP, Callout.WARNING
MAIN = "Internal memory is often main memory"  # in "Location"; "Registers..." is under it
REGISTERS = "Registers are local memory"
REFERS = "Refers to whether memory is internal or external"


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Window:
    return Window(qtbot, tmp_path)


def _keys_to(menu: QMenu, name: str) -> None:
    """Press Down until the entry ``name`` is active."""
    for _ in range(len(menu.actions()) + 1):
        active = menu.activeAction()
        if active is not None and name in (active.objectName(), _menu_name(active.menu())):
            return
        QTest.keyClick(menu, Qt.Key.Key_Down)
    raise AssertionError(f"no {name} in the menu")


def _menu_name(menu: object) -> str:
    return menu.objectName() if isinstance(menu, QMenu) else ""


def _pick(name: str, seen: list[str], errors: list[str]) -> None:
    """Once a menu is open: go to Callout, open it with Right, and choose ``name``."""

    def step(tries: int = 100) -> None:
        popup = QApplication.activePopupWidget()
        if not isinstance(popup, QMenu):
            if tries:
                QTimer.singleShot(20, lambda: step(tries - 1))
            return
        try:
            if popup.objectName() != "calloutMenu":
                _keys_to(popup, "calloutMenu")
                QTest.keyClick(popup, Qt.Key.Key_Right)
                QTimer.singleShot(20, lambda: step(tries - 1))
                return
            seen.extend(a.text() for a in popup.actions() if not a.isSeparator())
            _keys_to(popup, name)
            QTest.keyClick(popup, Qt.Key.Key_Return)
        except AssertionError as error:
            errors.append(str(error))
            while (left := QApplication.activePopupWidget()) is not None:
                left.close()

    QTimer.singleShot(0, step)


def _choose(qtbot: QtBot, window: Window, name: str) -> list[str]:
    """Format > Callout > ``name`` with the mouse and the keys; the entries' texts."""
    seen: list[str] = []
    errors: list[str] = []
    _pick(name, seen, errors)
    QTest.mouseClick(window.reader.toolbar.format_button, LEFT)
    qtbot.waitUntil(lambda: bool(seen or errors) and QApplication.activePopupWidget() is None)
    assert errors == []
    return seen


def _set(window: Window, name: str, preset: Callout | None) -> None:
    assert window.reader.set_callout((window.ids[name],), preset)


def _box(row: NodeRow) -> tuple[int, Callout] | None:
    return None if row.callout is None else (row.callout.root_id, row.callout.preset)


def test_every_preset_from_the_format_menu_and_back(qtbot: QtBot, window: Window) -> None:
    node_id = window.type_in(CACHE)
    before = window.editor.tree
    for preset, label in CALLOUTS:
        _choose(qtbot, window, f"callout_{preset.value}")
        assert window.editor.tree[node_id].style.callout == preset
        assert _box(window.row(CACHE)) == (node_id, preset)
        assert window.row(CACHE).kind is RowKind.LINE
        assert f"{label} callout" in window.row(CACHE).accessibleDescription()
        assert window.editor.session.history.undo_label == "Callout"
        window.assert_editing(node_id)  # typing goes on in the row
    seen = _choose(qtbot, window, "callout_none")
    assert seen == ["Note", "Definition", "Tip", "Important", "Warning\t✓", "No callout"]
    assert window.editor.tree == before
    assert window.row(CACHE).callout is None
    window.assert_editing(node_id)


def test_one_undo_takes_the_box_off_and_redo_brings_it_back(qtbot: QtBot, window: Window) -> None:
    node_id = window.type_in("Location")
    _choose(qtbot, window, "callout_tip")
    card = window.reader.note_view.card(node_id)
    assert card is not None and card.callout is TIP
    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)
    assert card.callout is None and window.row(CACHE).callout is None
    window.assert_editing(node_id)
    QTest.keyClick(window.focused(), Qt.Key.Key_Y, CTRL)
    assert card.callout is TIP
    window.assert_editing(node_id)


def test_the_box_wraps_everything_under_a_block(window: Window) -> None:
    _set(window, "Location", WARNING)
    root = window.ids["Location"]
    for name in ("Location", REFERS, MAIN, REGISTERS, CACHE):
        assert _box(window.row(name)) == (root, WARNING)
        assert window.row(name).callout_rect().isEmpty()  # the card paints it
    assert window.row("Capacity").callout is None
    assert not window.row("Location").callout_icon_rect().isEmpty()
    assert window.row(REFERS).callout_icon_rect().isEmpty()
    # The title is in the text colour: the accent would be hard to read on the tint.
    assert window.row("Location").text_colour() == QColor(DARK.text)
    assert window.row("Capacity").text_colour() == QColor(DARK.accent)


def test_a_line_on_the_page_gets_a_card_and_keeps_its_look(window: Window) -> None:
    view = window.reader.note_view
    chip = window.ids["CS1234:"]
    assert window.row("CS1234:").kind is RowKind.CHIP
    _set(window, "CS1234:", TIP)
    card = view.card(chip)
    assert card is not None and card.callout is TIP
    assert window.row("CS1234:").kind is RowKind.LINE
    _set(window, "CS1234:", None)
    assert view.card(chip) is None
    assert window.row("CS1234:").kind is RowKind.CHIP


def test_inside_a_card_the_rows_paint_one_box_and_folding_closes_it(window: Window) -> None:
    view = window.reader.note_view
    plain = window.row(MAIN).height()
    _set(window, MAIN, TIP)
    top, child = window.row(MAIN), window.row(REGISTERS)
    assert window.row(CACHE).callout is None and window.row(REFERS).callout is None
    assert top.callout_rect().top() > 0 and top.callout_rect().bottom() > top.height()
    assert child.callout_rect().top() < 0 and child.callout_rect().bottom() < child.height()
    assert top.callout_rect().left() == child.callout_rect().left()
    assert plain < top.height()

    colour = QColor(fill(DARK, TIP)).name()
    for row in (top, child):  # painted there, and not on the next row
        image = row.grab().toImage()
        ratio = image.devicePixelRatio()
        x = round((row.callout_rect().right() - 2) * ratio)
        assert image.pixelColor(x, round(row.height() / 2 * ratio)).name() == colour

    view.collapse(window.ids[MAIN])
    assert top.callout_rect().bottom() < top.height()  # the box closes under the one row
    view.expand(window.ids[MAIN])
    assert top.callout_rect().bottom() > top.height()


def test_a_callout_inside_a_callout_is_refused_with_a_message(qtbot: QtBot, window: Window) -> None:
    _set(window, "Location", TIP)
    node_id = window.type_in(REGISTERS)
    before = window.editor.tree
    _choose(qtbot, window, "callout_warning")
    assert window.editor.tree == before
    assert window.reader.edit_status.text() == choices.INSIDE_CALLOUT_TEXT
    window.assert_editing(node_id)
    _set(window, "Location", None)
    assert window.reader.edit_status.text() == ""


def test_a_callout_moved_into_another_shows_again_once_moved_out(window: Window) -> None:
    _set(window, CACHE, WARNING)
    _set(window, "Capacity", TIP)
    editor = window.editor
    moved, target = window.ids[CACHE], window.ids["Capacity"]
    assert editor.move_under((moved,), target)
    assert _box(window.row(CACHE)) == (target, TIP)
    assert window.row(CACHE).callout_icon_rect().isEmpty()
    assert editor.tree[moved].style.callout == "warning"
    editor.undo()
    assert _box(window.row(CACHE)) == (moved, WARNING)


def test_enter_in_a_callout_starts_an_ordinary_row(window: Window) -> None:
    _set(window, CACHE, TIP)
    window.type_in(CACHE)
    QTest.keyClick(window.focused(), Qt.Key.Key_End)
    QTest.keyClick(window.focused(), Qt.Key.Key_Return)
    QTest.keyClicks(window.focused(), "Next")
    view = window.reader.note_view
    assert view.editing_row is not None and view.editing_row.text == "Next"
    assert view.editing_row.callout is None
    assert _box(window.row(CACHE)) == (window.ids[CACHE], TIP)


def _row_menu_choose(qtbot: QtBot, window: Window, row: NodeRow, name: str) -> None:
    seen: list[str] = []
    errors: list[str] = []
    _pick(name, seen, errors)
    point = row.outline_rect().center().toPoint()
    event = QContextMenuEvent(QContextMenuEvent.Reason.Mouse, point, row.mapToGlobal(point))
    QApplication.sendEvent(row, event)
    qtbot.waitUntil(lambda: bool(seen or errors) and QApplication.activePopupWidget() is None)
    assert errors == []


def test_the_row_menu_boxes_the_row_and_keeps_the_focus(qtbot: QtBot, window: Window) -> None:
    node_id = window.type_in(CACHE)
    QTest.keyClick(window.focused(), Qt.Key.Key_Escape)
    row = window.row(CACHE)
    assert row.hasFocus()
    _row_menu_choose(qtbot, window, row, "callout_important")
    assert window.editor.tree[node_id].style.callout == "important"
    assert window.focused() is window.row(CACHE)


def test_only_lines_and_blocks_offer_a_callout(window: Window) -> None:
    view = window.reader.note_view
    for name, offered in ((CACHE, True), ("Location", True), ("Memory hierarchy", False)):
        menus = [_menu_name(a.menu()) for a in view.row_menu(window.row(name)).actions()]
        assert ("calloutMenu" in menus) == offered
    window.type_in("1. Key Characteristics of Computer Memory")
    bar = window.reader.toolbar
    bar.format_menu.aboutToShow.emit()
    assert not bar.callout_menu.menuAction().isEnabled()
    window.type_in(CACHE)
    bar.format_menu.aboutToShow.emit()
    assert bar.callout_menu.menuAction().isEnabled()
    assert not bar.callout_menu.actions_by_preset[None].isEnabled()  # nothing to take off


def test_save_keeps_it_for_reading_and_the_version(window: Window) -> None:
    _set(window, MAIN, TIP)
    assert window.reader.save_edits()
    stored = Tree.from_forest(window.repo.load_tree(window.ids["note"]))
    assert stored[window.ids[MAIN]].style.callout == "tip"
    assert _box(window.row(REGISTERS)) == (window.ids[MAIN], TIP)
    version = window.repo.list_versions(window.ids["note"])[0]
    kept = window.repo.version_tree(version.id)
    assert kept[window.ids[MAIN]].style.callout == "tip"


def test_study_mode_covers_answers_inside_the_box(window: Window) -> None:
    reader, node_id = window.reader, window.ids[CACHE]
    _set(window, CACHE, TIP)
    hidden = (Mark(0, 5, Format.HIGHLIGHT_YELLOW), Mark(0, 5, Format.HIDDEN))
    assert window.editor.push(SetMarks(node_id, hidden))
    assert reader.save_edits()
    boxed = window.row(CACHE).height()
    QTest.mouseClick(reader.study_button, LEFT)
    row = window.row(CACHE)
    assert row.study is not None and "Cache" not in row.shown_text  # covered
    assert _box(row) == (node_id, TIP) and row.height() == boxed
    assert row.callout_rect().contains(row.cover_rect(0))
    QTest.mouseClick(reader.study_button, LEFT)
    assert _box(window.row(CACHE)) == (node_id, TIP)


def test_the_icon_says_its_name(window: Window) -> None:
    _set(window, CACHE, WARNING)
    row = window.row(CACHE)
    window.reader.note_view.ensureWidgetVisible(row)
    at = row.callout_icon_rect().center().toPoint()
    QApplication.sendEvent(row, QHelpEvent(QHelpEvent.Type.ToolTip, at, row.mapToGlobal(at)))
    assert QToolTip.text() == "Warning"
    QToolTip.hideText()


def test_a_click_on_the_text_in_a_callout_types_there(window: Window) -> None:
    _set(window, MAIN, TIP)
    row = window.row(REGISTERS)
    window.reader.note_view.ensureWidgetVisible(row)
    centre: QPointF = row.outline_rect().center()
    QTest.mouseClick(row, LEFT, pos=QPoint(round(centre.x()), round(centre.y())))
    window.assert_editing(window.ids[REGISTERS])


def test_the_drop_line_beside_a_callout_starts_out_of_its_box(window: Window) -> None:
    _set(window, MAIN, TIP)
    view = window.reader.note_view
    main, registers = window.ids[MAIN], window.ids[REGISTERS]
    levels = drop_levels(window.editor.tree, registers, window.ids[CACHE])
    lefts = {level.target_id: left for level, left in view._level_lefts(levels[:2])}
    row = window.row(MAIN)
    edge = row.mapTo(view.viewport(), QPoint(0, 0)).x() + row.callout_rect().left()
    assert set(lefts) == {main, registers}
    plain = window.row(CACHE)  # where the row would land
    assert lefts[main] == plain.mapTo(view.viewport(), QPoint(0, 0)).x() + round(
        plain.outline_rect().left()
    )
    assert lefts[main] < lefts[registers] and lefts[registers] > edge


# PDF


def test_the_pdf_draws_each_callout_and_splits_it_over_pages(
    qapp: QApplication, tmp_path: Path
) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    note = repo.create_note(repo.create_notebook("Book").id, "Trip")
    top = repo.add_node(note.id, NodeType.CHAPTER, "Chapter")
    tip = repo.add_node(
        note.id, NodeType.BLOCK, "Long tip", parent_id=top.id, style=Style(callout="tip")
    )
    for n in range(50):
        repo.add_node(note.id, NodeType.LINE, f"Step {n}", parent_id=tip.id)
    # Moved in: no box of its own.
    repo.add_node(note.id, NodeType.LINE, "In", parent_id=tip.id, style=Style(callout="note"))
    card = repo.add_node(note.id, NodeType.BLOCK, "Card", parent_id=top.id)
    repo.add_node(
        note.id, NodeType.LINE, "Careful", parent_id=card.id, style=Style(callout="warning")
    )
    repo.add_node(note.id, NodeType.LINE, "After", parent_id=card.id)
    look = _look()
    document, _ = build_document(repo.load_tree(note.id), tmp_path, look)
    writer = QPdfWriter(str(tmp_path / "trip.pdf"))
    writer.setResolution(WRITER_DPI)
    writer.setPageSize(QPageSize(look.page))
    writer.setPageMargins(QMarginsF(0, 0, 0, 0))
    print_pages(document, writer, look.tokens)
    boxes = page_boxes(document, WRITER_DPI / SOURCE_DPI)
    assert [(b.page, b.preset) for b in boxes] == [
        (0, TIP),
        (1, TIP),
        (1, None),
        (1, WARNING),
    ]
    assert [b.icon_y is not None for b in boxes] == [True, False, False, True]  # one icon each
    outer, inner = boxes[2].rect, boxes[3].rect
    assert outer.contains(inner)
    height = document.pageSize().height()
    margin = PAGE_MARGIN * WRITER_DPI / SOURCE_DPI
    assert boxes[0].rect.bottom() < height and boxes[1].rect.top() > height + margin / 2
    del writer


def test_a_card_is_plain_without_a_callout(window: Window) -> None:
    card = window.reader.note_view.card(window.ids["Capacity"])
    assert isinstance(card, Card) and card.callout is None

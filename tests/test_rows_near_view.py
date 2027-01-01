"""Only the rows near the view are made (task 9.10); the rest are made as they are needed.

A note of over a thousand rows, used with real clicks, keys, wheel turns and drags. Checks:
opening makes few rows, there is never empty room in view, and scrolling moves the text by
exactly what was asked; find, the outline, study mode, folding, the PDF sync and linked
scrolling reach rows not made yet; so do typing, undo, selecting, dragging and moving in edit
mode; the focus stays on a row scrolled away, and goes on from it; what is painted on a row
made late is what it would have had from the start; and with a screen reader every row is
made.
"""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QWheelEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.marks import HIGHLIGHTS, Format, Mark
from notes_helper.core.model import NodeType
from notes_helper.core.settings_defs import Motion
from notes_helper.db import Repository, connect
from notes_helper.db.files import note_dir
from notes_helper.ui import motion
from notes_helper.ui.reader import page_rows
from notes_helper.ui.reader.filler import Filler
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.note_view import NoteView
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.row_drag import DRAG_EDGE
from pdf_builder import PageSpec, build_pdf
from test_original_pdf import _ready
from test_outline_ui import _click_entry
from test_quick_type import HELD
from test_reader_screen import Setup, _open, _reader
from test_reader_screen import _theme as _theme
from test_responsive_edits import assert_matches_rebuild

CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
LEFT = Qt.MouseButton.LeftButton
SECTIONS = 8  # one for each page of the PDF
BLOCKS = 9
LINES = 11
BIG = 200  # lines in the block at the end of section 5: far taller than the view
WORDS = "the limit of a sum is the sum of the limits when both of them exist "


def _build(folder: Path) -> dict[str, int]:
    """The long note, and a short one beside it, in a library in ``folder``. Returns the
    node ids by text."""
    conn = connect(folder / "library.db")
    repo = Repository(conn)
    book = repo.create_notebook("Calculus")
    short = repo.create_note(book.id, "Short")
    repo.add_node(short.id, NodeType.CHAPTER, "Short")
    note = repo.create_note(book.id, "Long")
    ids = {"note": note.id, "short": short.id}

    def add(
        text: str, parent: str | None, page: int, kind: NodeType, *marks: Mark, more: str = ""
    ) -> None:
        parent_id = ids[parent] if parent else None
        ids[text] = repo.add_node(
            note.id, kind, text + more, parent_id=parent_id, source_page=page, marks=marks
        ).id

    add("Long", None, 1, NodeType.CHAPTER)
    for s in range(1, SECTIONS + 1):
        add(f"Section {s}", "Long", s, NodeType.HEADING)
        hidden = (Mark(0, 4, HIGHLIGHTS[0]), Mark(0, 4, Format.HIDDEN))
        add(f"Loose {s}", f"Section {s}", s, NodeType.LINE, *(hidden if s in (1, 7) else ()))
        for b in range(1, BLOCKS + 1):
            add(f"Block {s}.{b}", f"Section {s}", s, NodeType.BLOCK)
            for n in range(1, LINES + 1):  # from one line of text to several
                long = " " + WORDS * ((s * b * n) % 7)
                add(f"Line {s}.{b}.{n}", f"Block {s}.{b}", s, NodeType.LINE, more=long)
        if s == 5:
            add("Big", "Section 5", s, NodeType.BLOCK)
            for n in range(1, BIG + 1):
                add(f"Item {n}", "Big", s, NodeType.LINE, more=" " + WORDS * (n % 4))
    pdf = note_dir(folder, note.id) / "source.pdf"
    pdf.parent.mkdir(parents=True)
    build_pdf(pdf, [PageSpec().text(f"Slide {n}", 40, 60) for n in range(1, SECTIONS + 1)])
    repo.update_note(note.id, source_file=f"notes/{note.id}/source.pdf")
    conn.close()
    return ids


class Long:
    """The reader on the long note. ``ids``: node ids by text."""

    def __init__(self, setup: Setup, ids: dict[str, int]) -> None:
        self.setup, self.reader, self.view = setup, setup.reader, setup.reader.note_view
        self.ids = ids
        self.order = [i for text, i in ids.items() if text not in ("note", "short")]

    def open(self) -> None:
        _open(self.setup, self.ids)
        QTest.qWait(30)  # the scroll is restored once the layout has settled
        assert self.view.isVisible()

    def edit(self) -> None:
        assert self.reader.enter_edit_mode()
        QTest.qWait(10)

    def made(self, text: str) -> bool:
        return self.ids[text] in self.view.made_ids()

    def row(self, text: str) -> NodeRow:
        """A row already made: a test must not make it by asking."""
        assert self.made(text), f"{text} is not made yet"
        row = self.view.row(self.ids[text])
        assert row is not None
        return row

    def assert_in_view(self, text: str) -> NodeRow:
        """The row shows in the window, at least in part, and is the widget seen there."""
        row = self.row(text)
        view = self.view.viewport()
        top = row.mapTo(view, QPoint(0, 0)).y()
        assert top < view.height() and top + row.height() > 0, (text, top, view.height())
        self.assert_full()
        return row

    def assert_full(self) -> None:
        """There is no empty room in view: rows stand everywhere the student looks."""
        view = self.view.viewport()
        for filler in self.view.findChildren(Filler):
            if filler.isVisible():
                top = filler.mapTo(view, QPoint(0, 0)).y()
                assert top >= view.height() or top + filler.height() <= 0

    def wheel(self, notches: float) -> None:
        """Turn the wheel over the note; below 0 is down the page."""
        view = self.view.viewport()
        at = QPointF(view.rect().center())
        event = QWheelEvent(
            at,
            QPointF(view.mapToGlobal(at.toPoint())),
            QPoint(),
            QPoint(0, round(120 * notches)),
            Qt.MouseButton.NoButton,
            NONE,
            Qt.ScrollPhase.NoScrollPhase,
            False,
        )
        QApplication.sendEvent(view, event)

    def wheel_to(self, text: str) -> NodeRow:
        """Turn the wheel until the row is well inside the view, as a student looks for it."""
        view = self.view.viewport()
        for _ in range(3000):
            if self.made(text):
                row = self.row(text)
                top = row.mapTo(view, QPoint(0, 0)).y()
                if 60 <= top <= view.height() - 160:
                    return row
                self.wheel(1 if top < 60 else -1)
            else:
                shown = [r for r in self.top_rows() if r.node_id in self.order]
                below = self.order.index(self.ids[text]) > self.order.index(shown[0].node_id)
                self.wheel(-3 if below else 3)
        raise AssertionError(f"{text} was not reached")

    def top_rows(self) -> list[NodeRow]:
        """The rows in view, in order down the page."""
        view = self.view.viewport()
        rows = [r for r in self.view.findChildren(NodeRow) if r.isVisible()]
        placed = [(r.mapTo(view, QPoint(0, 0)).y(), r) for r in rows]
        seen = [(y, r) for y, r in placed if y < view.height() and y + r.height() > 0]
        return [r for _, r in sorted(seen, key=lambda pair: pair[0])]

    def click(self, text: str, modifiers: Qt.KeyboardModifier = NONE) -> None:
        row = self.assert_in_view(text)
        at = row.editor_rect().center().toPoint() if self.view.editing else QPoint(60, 8)
        QTest.mouseClick(row, LEFT, modifiers, at)

    def key(self, key: Qt.Key, modifiers: Qt.KeyboardModifier = NONE) -> None:
        focused = QApplication.focusWidget()
        assert focused is not None
        QTest.keyClick(focused, key, modifiers)

    def type(self, text: str) -> None:
        focused = QApplication.focusWidget()
        assert focused is not None
        QTest.keyClicks(focused, text)

    def assert_on(self, text: str) -> None:
        """The keyboard is on the row, or in its text."""
        assert self.focused() == self.ids[text]

    def focused(self) -> int | None:
        focus: QWidget | None = QApplication.focusWidget()
        while focus is not None and not isinstance(focus, NodeRow):
            focus = focus.parentWidget()
        return focus.node_id if focus is not None else None

    def children(self, text: str) -> list[int]:
        editor = self.reader.editor
        assert editor is not None
        return [n.id for n in editor.tree.children(self.ids[text])]


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, int]]:
    """The library, made once: each test uses a copy of its own."""
    folder = tmp_path_factory.mktemp("long")
    return folder, _build(folder)


@pytest.fixture
def note(qtbot: QtBot, tmp_path: Path, built: tuple[Path, dict[str, int]]) -> Long:
    folder, ids = built
    library = tmp_path / "library"
    shutil.copytree(folder, library)
    repo = Repository(connect(library / "library.db"))
    settings = QSettings(str(library / "settings.ini"), QSettings.Format.IniFormat)
    long = Long(Setup(repo, library, settings, _reader(qtbot, repo, library, settings)), ids)
    long.open()
    return long


@pytest.fixture
def full_motion() -> Iterator[None]:
    motion.set_override(Motion.FULL)
    yield
    motion.finish_all()
    motion.set_override(Motion.OFF)


# Opening and scrolling


def test_opening_makes_only_the_rows_near_the_view(note: Long) -> None:
    assert len(note.order) > 1000
    assert len(note.view.made_ids()) < 150
    note.assert_in_view("Long")
    assert not note.made("Line 8.9.11")
    # The scroll bar covers the whole note from the start, near enough.
    guess = note.view.verticalScrollBar().maximum()
    note.view.rows()
    QApplication.processEvents()
    real = note.view.verticalScrollBar().maximum()
    assert abs(guess - real) < real * 0.25


def test_the_wheel_moves_the_text_by_what_was_asked(note: Long) -> None:
    """Rows made above and below as the page goes by never make the text jump."""
    bar = note.view.verticalScrollBar()
    viewport = note.view.viewport()
    for _ in range(150):
        before = {r.node_id: r.mapTo(viewport, QPoint(0, 0)).y() for r in note.top_rows()}
        note.wheel(-1)
        note.assert_full()
        after = {r.node_id: r.mapTo(viewport, QPoint(0, 0)).y() for r in note.top_rows()}
        moved = {before[i] - after[i] for i in before.keys() & after.keys()}
        assert len(moved) == 1  # everything seen moved together
        step = moved.pop()
        assert step == 3 * bar.singleStep() or bar.value() == bar.maximum()


def test_the_end_and_back_to_the_top(note: Long) -> None:
    bar = note.view.verticalScrollBar()
    QTest.keyClick(bar, Qt.Key.Key_End)
    note.assert_in_view(f"Line 8.{BLOCKS}.{LINES}")
    assert bar.value() == bar.maximum()
    assert not note.made("Line 4.5.6")  # the middle was not needed
    note.wheel(5)
    note.assert_full()
    QTest.keyClick(bar, Qt.Key.Key_Home)
    note.assert_in_view("Long")
    assert bar.value() == 0


def test_dragging_the_scroll_bar_shows_rows_at_every_place(note: Long) -> None:
    bar = note.view.verticalScrollBar()
    for part in (0.5, 0.2, 0.9, 0.35, 0.7, 1.0, 0.0):
        bar.setValue(round(bar.maximum() * part))
        note.assert_full()
        assert note.top_rows()


def test_a_row_made_late_is_like_one_made_at_once(note: Long) -> None:
    note.wheel_to("Line 3.4.5")
    note.wheel_to("Item 100")
    assert_matches_rebuild(note.view)


def test_the_place_is_kept_when_the_note_opens_again(note: Long) -> None:
    note.wheel_to("Line 6.4.5")
    top = note.view.scroll_position()
    note.view.flush_scroll()
    book = note.setup.repo.list_notebooks()[0].id
    assert note.reader.show_notebook(book, note.ids["short"])
    QTest.qWait(30)
    note.open()
    assert note.view.scroll_position() == top
    assert not note.made("Line 3.4.5")
    note.assert_full()


def test_a_new_width_or_text_size_keeps_the_row_at_the_top(note: Long) -> None:
    note.wheel_to("Item 100")
    top = note.top_rows()[0].node_id
    note.reader.resize(1100, 700)
    QApplication.processEvents()
    assert note.view.scroll_position()[0] == top  # type: ignore[index]
    note.assert_full()
    note.view.set_text_size(24)
    QApplication.processEvents()
    assert note.view.scroll_position()[0] == top  # type: ignore[index]
    note.assert_full()


# Reading


def test_find_goes_to_a_match_not_made_yet(note: Long) -> None:
    QTest.keyClick(note.view, Qt.Key.Key_F, CTRL)
    QTest.keyClicks(note.reader.search, "Line 7.5.4")
    row = note.assert_in_view("Line 7.5.4")
    assert row.holds_current_match
    note.reader.search.selectAll()
    QTest.keyClicks(note.reader.search, "Loose")
    assert note.view.matches
    for _ in range(SECTIONS):  # round every section, wherever it started
        QTest.keyClick(note.reader.search, Qt.Key.Key_Return)
        current = note.view.current_match
        assert current is not None
        found = note.view.matches[current].node_id
        assert found in {r.node_id for r in note.top_rows()}
        note.assert_full()
    # A match nobody went to is lit too, once its row is made.
    note.reader.search.selectAll()
    QTest.keyClicks(note.reader.search, "Item 1")
    note.wheel_to("Item 150")
    assert note.row("Item 150").highlights == [(0, 6)]


@pytest.mark.usefixtures("full_motion")
def test_a_smooth_jump_ends_on_its_row(note: Long, qtbot: QtBot) -> None:
    QTest.keyClick(note.view, Qt.Key.Key_F, CTRL)
    QTest.keyClicks(note.reader.search, "Section")
    bar = note.view.verticalScrollBar()
    for _ in range(SECTIONS + 1):
        QTest.keyClick(note.reader.search, Qt.Key.Key_Return)
        qtbot.waitUntil(lambda: not motion.is_running(bar, "scroll"))
        current = note.view.current_match
        assert current is not None
        assert note.view.matches[current].node_id in {r.node_id for r in note.top_rows()}
        note.assert_full()


def test_an_outline_entry_goes_to_its_section(note: Long) -> None:
    if not note.reader.outliner.is_outline_open():
        note.reader.outliner.toggle_outline_for(note.ids["note"])
    QTest.qWait(30)
    _click_entry(note.setup, note.ids["Section 7"])
    row = note.assert_in_view("Section 7")
    assert 0 <= row.mapTo(note.view.viewport(), QPoint(0, 0)).y() < 60
    note.assert_on("Section 7")
    assert not note.made("Line 4.5.6")


def test_the_arrow_keys_walk_into_rows_not_made(note: Long) -> None:
    note.click("Section 1")
    for _ in range(200):
        note.key(Qt.Key.Key_Down)
    at = note.order.index(note.ids["Section 1"]) + 200
    assert note.focused() == note.order[at]
    note.assert_full()
    note.key(Qt.Key.Key_Left)  # to the block's title
    note.key(Qt.Key.Key_Left)
    assert note.focused() is not None


def test_the_focus_stays_on_a_row_scrolled_away(note: Long) -> None:
    note.click("Line 1.1.3")
    note.assert_on("Line 1.1.3")
    note.wheel_to("Line 6.4.5")
    note.assert_on("Line 1.1.3")
    note.key(Qt.Key.Key_Down)  # on from there, back in view
    note.assert_on("Line 1.1.4")
    note.assert_in_view("Line 1.1.4")
    # Edit mode draws the page again, where it is: a row in view has the keyboard now
    # (task 9.27, ``test_edit_place``).
    note.wheel_to("Line 6.4.5")
    note.key(Qt.Key.Key_E, CTRL)
    assert note.reader.is_editing()
    assert note.focused() in [row.node_id for row in note.top_rows()]
    assert note.focused() != note.ids["Line 1.1.4"]


def test_tab_goes_to_a_blank_not_made_yet(note: Long) -> None:
    QTest.mouseClick(note.reader.study_button, LEFT)
    assert note.reader.study.studying
    editor = note.view.blanks.blank_editor
    assert editor.key == (note.ids["Loose 1"], 0)
    assert not note.made("Loose 7")
    QTest.keyClicks(editor, "Loos")
    note.key(Qt.Key.Key_Return)  # checked, and on to the next one, six sections down
    assert editor.key == (note.ids["Loose 7"], 0) and editor.hasFocus()
    assert note.assert_in_view("Loose 7").study is not None
    note.key(Qt.Key.Key_Escape)
    note.assert_on("Loose 7")
    note.key(Qt.Key.Key_Up)
    note.assert_on("Section 7")


def test_folding_and_unfolding_keep_rows_in_view(note: Long) -> None:
    row = note.wheel_to("Big")
    QTest.mouseClick(row, LEFT, NONE, row.chevron_rect().center().toPoint())
    note.assert_in_view("Section 6")  # 200 rows went; what follows came up
    assert note.row("Big").badge() == f"[+{BIG}]"
    note.key(Qt.Key.Key_Space)
    note.assert_in_view("Item 1")
    note.assert_on("Big")
    note.reader.collapse_all()
    note.assert_in_view("Long")
    note.reader.expand_all()
    note.assert_full()
    note.wheel_to("Line 3.4.5")


def test_hoisting_a_block_not_made_yet(note: Long) -> None:
    assert not note.made("Big")
    assert note.reader.focus_mode.hoist(note.ids["Big"])
    note.assert_in_view("Big")
    assert len(note.view.made_ids()) < BIG
    QTest.keyClick(note.view.verticalScrollBar(), Qt.Key.Key_End)
    note.assert_in_view(f"Item {BIG}")
    assert note.reader.focus_mode.step_out()
    note.assert_in_view("Big")


# The PDF beside the note


@pytest.fixture
def split(note: Long, qtbot: QtBot) -> Long:
    _ready(qtbot, note.reader)
    QTest.mouseClick(note.reader.mode_buttons[PdfMode.SPLIT], LEFT)
    qtbot.wait(50)
    return note


def _turn_to(note: Long, page: int) -> None:
    pane = note.reader.pdf_pane
    pane.focus_page()
    pane.page_box.setText(str(page))
    QTest.keyClick(pane.page_box, Qt.Key.Key_Return)
    assert pane.page == page


def test_the_note_follows_the_pane_to_rows_not_made(split: Long, qtbot: QtBot) -> None:
    QTest.mouseClick(split.reader.pdf_pane.link_button, LEFT)
    qtbot.wait(200)
    assert not split.made("Section 6")
    _turn_to(split, 6)
    split.assert_in_view("Section 6")
    assert split.top_rows()[0].node_id == split.ids["Section 6"]
    qtbot.wait(200)
    assert split.reader.pdf_pane.page == 6  # the scroll was not taken for the student's


def test_the_pane_follows_the_note_over_rows_not_made(split: Long, qtbot: QtBot) -> None:
    QTest.mouseClick(split.reader.pdf_pane.link_button, LEFT)
    qtbot.wait(200)
    split.wheel_to("Line 4.5.6")
    qtbot.waitUntil(lambda: split.reader.pdf_pane.page == 4)


def test_a_page_turned_in_pdf_only_is_found_in_the_note(note: Long, qtbot: QtBot) -> None:
    _ready(qtbot, note.reader)
    QTest.mouseClick(note.reader.mode_buttons[PdfMode.PDF], LEFT)
    qtbot.wait(50)
    _turn_to(note, 7)
    QTest.mouseClick(note.reader.mode_buttons[PdfMode.NOTES], LEFT)
    qtbot.wait(50)
    note.assert_in_view("Section 7")
    assert note.top_rows()[0].node_id == note.ids["Section 7"]
    note.assert_on("Section 7")


# Edit mode


def test_edit_mode_starts_where_the_student_was_reading(note: Long) -> None:
    note.wheel_to("Item 100")
    top = note.top_rows()[0].node_id
    QTest.mouseClick(note.reader.edit_button, LEFT)
    assert note.reader.is_editing()
    assert note.top_rows()[0].node_id == top
    assert len(note.view.made_ids()) < 200
    note.assert_full()


def test_typing_enter_and_undo_far_down(note: Long) -> None:
    note.edit()
    note.wheel_to("Item 100")
    note.click("Item 100")
    note.key(Qt.Key.Key_End, CTRL)
    note.type("xyz")
    note.key(Qt.Key.Key_Return)  # a new line under it
    new_id = note.focused()
    assert new_id is not None and new_id not in note.order
    note.assert_full()
    big = note.children("Big")
    assert big.index(new_id) == big.index(note.ids["Item 100"]) + 1
    # Undo from somewhere else in the note comes back to it.
    QTest.keyClick(note.view.verticalScrollBar(), Qt.Key.Key_Home)
    note.key(Qt.Key.Key_Z, CTRL)
    assert new_id not in note.children("Big")
    note.assert_on("Item 101")  # the row below the one that went
    note.assert_in_view("Item 101")
    assert_matches_rebuild(note.view)


def test_up_and_down_while_typing_reach_rows_not_made(note: Long) -> None:
    note.edit()
    note.wheel_to("Item 3")
    note.click("Item 3")
    for _ in range(400):  # rows have several lines, so more keys than rows
        note.key(Qt.Key.Key_Down)
    focused = note.focused()
    assert focused is not None
    assert note.order.index(focused) > note.order.index(note.ids["Item 80"])
    note.assert_full()


def test_shift_click_selects_over_rows_not_made(note: Long) -> None:
    note.edit()
    note.click("Line 1.1.2")
    QTest.keyClick(note.view.verticalScrollBar(), Qt.Key.Key_End)
    last = f"Line 8.{BLOCKS}.{LINES}"
    assert not note.made("Line 4.5.6")
    note.click(last, SHIFT)
    ids = note.reader.tools.selected_ids()
    first = note.order.index(note.ids["Line 1.1.2"])
    assert list(ids) == note.order[first:]
    note.assert_on(last)
    # The rows between are selected when they come into view.
    note.wheel_to("Line 6.4.5")
    assert note.row("Line 6.4.5").selected


def test_shift_down_extends_the_selection_over_rows_not_made(note: Long) -> None:
    note.edit()
    note.click("Section 2") if note.made("Section 2") else note.click("Loose 1")
    start = note.focused()
    note.key(Qt.Key.Key_Escape)
    for _ in range(150):
        note.key(Qt.Key.Key_Down, SHIFT)
    assert start is not None
    at = note.order.index(start)
    assert list(note.reader.tools.selected_ids()) == note.order[at : at + 151]
    assert note.focused() == note.order[at + 150]
    note.assert_full()


def test_a_selected_block_is_tinted_to_its_last_row(note: Long) -> None:
    note.edit()
    note.wheel_to("Big")
    note.click("Big")
    note.key(Qt.Key.Key_Escape)
    note.wheel_to("Item 150")
    title = note.row("Big")
    assert note.row("Item 150").band is title
    note.wheel_to(f"Item {BIG}")
    assert note.row(f"Item {BIG}").band is title
    assert note.wheel_to("Section 6").band is None


def test_dragging_scrolls_to_rows_not_made_and_drops_there(note: Long, qtbot: QtBot) -> None:
    note.edit()
    view = note.view
    note.wheel_to("Big")
    source = note.wheel_to("Item 2")
    handle = source.handle_rect().center().toPoint()
    QTest.mousePress(source, LEFT, NONE, handle)
    QTest.mouseMove(source, handle + QPoint(0, QApplication.startDragDistance() + 1))
    assert view.drag.dragging

    def at(y: int) -> QPoint:
        point = QPoint(source.mapTo(view.viewport(), handle).x(), y)
        return source.mapFromGlobal(view.viewport().mapToGlobal(point))

    QTest.mouseMove(source, at(view.viewport().height() - 4))  # the edge scrolls the page
    qtbot.waitUntil(lambda: note.made("Item 60"), timeout=20_000)
    note.assert_full()
    QTest.mouseMove(source, at(view.viewport().height() // 2))  # stop there
    target = next(
        r
        for r in note.top_rows()
        if r.mapTo(view.viewport(), QPoint(0, 0)).y() > DRAG_EDGE + 40 and r.text.startswith("Item")
    )
    y = target.mapTo(view.viewport(), QPoint(0, 2)).y()
    QTest.mouseMove(source, at(y))
    drop = view.drag.drop_target
    assert drop is not None and drop.allowed
    QTest.mouseRelease(source, LEFT, NONE, at(y))
    big = note.children("Big")
    assert big.index(note.ids["Item 2"]) > 20
    around = big[big.index(note.ids["Item 2"]) - 1 : big.index(note.ids["Item 2"]) + 2]
    assert target.node_id in around
    note.assert_on("Item 2")
    note.assert_in_view("Item 2")
    note.key(Qt.Key.Key_Z, CTRL)  # one undo step
    assert note.children("Big").index(note.ids["Item 2"]) == 1


def test_a_change_to_rows_not_made_is_marked_when_they_come(note: Long) -> None:
    note.edit()
    note.click("Line 1.1.2")
    QTest.keyClick(note.view.verticalScrollBar(), Qt.Key.Key_End)
    note.click(f"Line 8.{BLOCKS}.{LINES}", SHIFT)
    note.key(Qt.Key.Key_2, HELD)  # Heading, all
    QApplication.processEvents()
    assert note.view.marked_ids()
    marked = note.view.marked_ids() - note.view.made_ids()
    assert marked  # some of them out of view
    note.assert_full()
    note.wheel_to("Line 6.4.5")
    assert note.row("Line 6.4.5").changed


def test_deleting_and_undoing_a_tall_block(note: Long) -> None:
    note.setup.settings.setValue("confirm_delete", False)
    note.edit()
    note.wheel_to("Big")
    note.click("Big")
    note.key(Qt.Key.Key_Escape)
    editor = note.reader.editor
    assert editor is not None
    assert editor.drop_blocks([note.ids["Big"]])
    note.assert_full()
    assert note.focused() is not None  # on the nearest row still shown
    note.key(Qt.Key.Key_Z, CTRL)
    assert len(note.children("Big")) == BIG
    note.assert_full()
    assert len(note.view.made_ids() & set(note.children("Big"))) < BIG // 2
    assert_matches_rebuild(note.view)


def test_done_far_down_keeps_the_place_and_the_focus(note: Long) -> None:
    note.edit()
    note.wheel_to("Item 100")
    note.click("Item 100")
    note.type("x")
    note.key(Qt.Key.Key_S, CTRL)
    assert not note.reader.is_editing()
    note.assert_on("Item 100")
    note.assert_in_view("Item 100")


# Screen readers


def test_with_a_screen_reader_every_row_is_made(
    note: Long, qtbot: QtBot, monkeypatch: pytest.MonkeyPatch
) -> None:
    note.wheel_to("Item 100")
    note.click("Item 100")
    top = note.top_rows()[0]
    y = top.mapTo(note.view.viewport(), QPoint(0, 0)).y()
    assert len(note.view.made_ids()) < len(note.order)
    monkeypatch.setattr(page_rows, "listening", lambda: True)
    note.key(Qt.Key.Key_Down)  # it was started while the note was open
    y = top.mapTo(note.view.viewport(), QPoint(0, 0)).y()
    qtbot.waitUntil(lambda: note.view.made_ids() == set(note.order), timeout=30_000)
    note.assert_on("Item 101")
    assert top.mapTo(note.view.viewport(), QPoint(0, 0)).y() == y  # nothing seen moved
    assert not note.view.findChildren(Filler) or all(
        f.isHidden() for f in note.view.findChildren(Filler)
    )


def test_the_view_asks_only_for_what_it_shows(qtbot: QtBot) -> None:
    """An empty note, and a note of one row: no room kept for rows that are not there."""
    view = NoteView()
    qtbot.addWidget(view)
    view.show()
    assert view.rows() == [] and view.row(1) is None and view.row_at_top() is None

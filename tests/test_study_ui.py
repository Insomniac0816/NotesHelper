"""Study mode (task 6.17) driven with real clicks and keys: the eye toggle in edit mode
(Highlight popover, Format menu, row menu), and in the reader the Study toggle, answering
blanks with Enter, Escape, Tab and Shift+Tab, Reset, Reveal all, the count, search, and
nothing written to the database."""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QToolTip, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core import marks
from notes_helper.core.marks import HIGHLIGHTS, Format, Mark
from notes_helper.core.model import NodeType
from notes_helper.core.study import BLANK_CHAR, BLANK_WIDTH, PEEK_WIDTH, Piece, Result
from notes_helper.db import Repository, connect
from notes_helper.ui.reader.blank_editor import BlankEditor
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.text_formats import study_ranges
from notes_helper.ui.theme import DARK
from notes_helper.ui.themed import ICON_PROPERTY
from test_formatting_ui import (  # noqa: F401 (fixtures)
    CACHE,
    CTRL,
    LEFT,
    SHIFT,
    Window,
    _theme,
)
from test_pill import _choose_in_popup

Y, G = HIGHLIGHTS[0], HIGHLIGHTS[1]
H = Format.HIDDEN
NONE = Qt.KeyboardModifier.NoModifier


def _icon(widget: object) -> str:
    spec = widget.property(ICON_PROPERTY)  # type: ignore[attr-defined]
    assert isinstance(spec, str)
    return spec.split("|")[0]


# Edit mode: the eye toggle


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Window:
    return Window(qtbot, tmp_path)


def _highlight_last_word(window: Window) -> int:
    node_id = window.type_in(CACHE)
    window.select_last_word()
    QTest.keyClick(window.focused(), Qt.Key.Key_H, CTRL | SHIFT)
    QTest.keyClick(window.focused(), Qt.Key.Key_Left)  # the cursor inside "memory"
    QTest.keyClick(window.focused(), Qt.Key.Key_Right)
    QTest.keyClick(window.focused(), Qt.Key.Key_Right)
    return node_id


def _word(colour: Format, *, hidden: bool) -> tuple[Mark, ...]:
    start, end = len(CACHE) - 6, len(CACHE)
    found = [Mark(start, end, colour)] + ([Mark(start, end, H)] if hidden else [])
    return marks.normalise(found, len(CACHE))


def _open_popover(qtbot: QtBot, window: Window) -> None:
    bar = window.reader.toolbar
    QTest.mouseClick(bar.highlight_button, LEFT)
    qtbot.waitUntil(bar.highlight_popover.isVisible)


def test_the_eye_in_the_popover_hides_and_shows_the_highlight_at_the_cursor(
    qtbot: QtBot, window: Window
) -> None:
    node_id = _highlight_last_word(window)
    bar = window.reader.toolbar
    _open_popover(qtbot, window)
    assert bar.hide_button.isEnabled()
    assert bar.hide_button.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert bar.hide_button.toolTip() == "Hide in study mode"
    assert _icon(bar.hide_button) == "eye_off"  # shown now: a click hides it
    QTest.mouseClick(bar.hide_button, LEFT)
    assert not bar.highlight_popover.isVisible()
    assert window.editor.tree[node_id].marks == _word(Y, hidden=True)
    assert window.editor.session.history.undo_label == "Hide in study mode"
    window.assert_editing(node_id)  # the focus went back to the text
    assert node_id in window.reader.note_view.changed_ids
    assert window.row(CACHE).study is None  # edit mode: drawn as an ordinary highlight

    _open_popover(qtbot, window)
    assert bar.hide_button.toolTip() == "Show in study mode"
    assert _icon(bar.hide_button) == "eye"  # hidden now: a click shows it
    QTest.mouseClick(bar.hide_button, LEFT)
    assert window.editor.tree[node_id].marks == _word(Y, hidden=False)
    assert window.editor.session.history.undo_label == "Show in study mode"
    window.assert_editing(node_id)


def test_hiding_is_one_undo_step_and_survives_save(qtbot: QtBot, window: Window) -> None:
    node_id = _highlight_last_word(window)
    _open_popover(qtbot, window)
    QTest.mouseClick(window.reader.toolbar.hide_button, LEFT)
    QTest.keyClick(window.focused(), Qt.Key.Key_Z, CTRL)
    assert window.editor.tree[node_id].marks == _word(Y, hidden=False)  # only the hiding
    window.assert_editing(node_id)
    QTest.keyClick(window.focused(), Qt.Key.Key_Y, CTRL)
    assert window.editor.tree[node_id].marks == _word(Y, hidden=True)
    QTest.keyClick(window.focused(), Qt.Key.Key_S, CTRL)
    assert window.reader.editor is None
    (root,) = window.repo.load_tree(window.ids["note"])
    stored = next(i.node for i in root.walk() if i.node.id == node_id)
    assert stored.marks == _word(Y, hidden=True)


def test_the_eye_is_off_where_there_is_no_highlight(qtbot: QtBot, window: Window) -> None:
    window.type_in(CACHE)
    _open_popover(qtbot, window)
    assert not window.reader.toolbar.hide_button.isEnabled()


def test_the_format_menu_has_the_eye_too(qtbot: QtBot, window: Window) -> None:
    node_id = _highlight_last_word(window)
    seen: list[str] = []
    _choose_in_popup("format_hidden", seen)
    QTest.mouseClick(window.reader.toolbar.format_button, LEFT)
    qtbot.waitUntil(
        lambda: Mark(len(CACHE) - 6, len(CACHE), H) in window.editor.tree[node_id].marks
    )
    assert "Hide in study mode" in seen
    window.assert_editing(node_id)
    window.reader.toolbar.show_hidden_state()  # as the menu does when it opens next
    assert _icon(window.reader.toolbar.hide_action) == "eye"
    assert window.reader.toolbar.hide_action.text() == "Show in study mode"


def test_the_row_menu_has_the_eye_when_the_cursor_is_in_a_highlight(
    qtbot: QtBot, window: Window
) -> None:
    node_id = _highlight_last_word(window)
    seen: list[str] = []
    _choose_in_popup("toggleHidden", seen)
    QTest.keyClick(window.focused(), Qt.Key.Key_F10, CTRL | SHIFT)
    qtbot.waitUntil(
        lambda: Mark(len(CACHE) - 6, len(CACHE), H) in window.editor.tree[node_id].marks
    )
    assert "Hide in study mode" in seen
    window.assert_editing(node_id)


# Reading: study mode

FIRST = "The cache sits near the CPU"  # "cache" and "CPU" hidden
SECOND = "Registers are the fastest store"  # "Registers" hidden
PLAIN = "Main memory backs the cache"


class Study:
    def __init__(self, qtbot: QtBot, tmp_path: Path) -> None:
        self.repo = Repository(connect(tmp_path / "library.db"))
        settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        self.reader = ReaderScreen(self.repo, tmp_path, settings=settings)
        qtbot.addWidget(self.reader)
        self.reader.resize(1500, 800)
        self.reader.show()
        qtbot.waitExposed(self.reader)
        self.reader.activateWindow()
        qtbot.waitUntil(self.reader.isActiveWindow)
        book = self.repo.create_notebook("Study")
        note = self.repo.create_note(book.id, "Memory")
        self.note_id = note.id
        chapter = self.repo.add_node(note.id, NodeType.CHAPTER, "Memory")

        def hide(text: str, *words: tuple[str, Format]) -> tuple[Mark, ...]:
            found: list[Mark] = []
            for word, colour in words:
                start = text.index(word)
                found += [Mark(start, start + len(word), colour), Mark(start, start + len(word), H)]
            return marks.normalise(found, len(text))

        self.ids = {
            FIRST: self.repo.add_node(
                note.id,
                NodeType.LINE,
                FIRST,
                parent_id=chapter.id,
                marks=hide(FIRST, ("cache", Y), ("CPU", G)),
            ).id,
            SECOND: self.repo.add_node(
                note.id,
                NodeType.LINE,
                SECOND,
                parent_id=chapter.id,
                marks=hide(SECOND, ("Registers", Y)),
            ).id,
            PLAIN: self.repo.add_node(note.id, NodeType.LINE, PLAIN, parent_id=chapter.id).id,
        }
        assert self.reader.show_notebook(book.id, note.id)
        self.stored = self.repo.load_tree(note.id)

    def row(self, text: str) -> NodeRow:
        row = self.reader.note_view.row(self.ids[text])
        assert row is not None
        return row

    def focused(self) -> QWidget:
        focused = QApplication.focusWidget()
        assert focused is not None
        return focused

    def start(self) -> None:
        QTest.mouseClick(self.reader.study_button, LEFT)
        assert self.reader.study.studying

    def blank(self) -> BlankEditor:
        editor = self.reader.note_view.blanks.blank_editor
        assert self.focused() is editor and editor.isVisible()
        return editor

    def answering(self, text: str, start: int) -> None:
        assert self.blank().key == (self.ids[text], start)

    def answer(self, typed: str) -> None:
        QTest.keyClicks(self.blank(), typed)
        QTest.keyClick(self.blank(), Qt.Key.Key_Return)


@pytest.fixture
def study(qtbot: QtBot, tmp_path: Path) -> Study:
    return Study(qtbot, tmp_path)


def test_study_covers_hidden_highlights_with_fixed_width_blocks(study: Study) -> None:
    reader = study.reader
    assert reader.study_button.isVisible() and reader.study_button.text() == "Study"
    assert not reader.reset_study_button.isVisible()
    assert study.row(FIRST).shown_text == FIRST  # off: ordinary highlights
    study.start()
    assert reader.reset_study_button.isVisible() and reader.reveal_all_button.isVisible()
    assert reader.study_count.isVisible() and reader.study_count.text() == "0 / 3 correct"
    row = study.row(FIRST)
    block = BLANK_CHAR * (BLANK_WIDTH + PEEK_WIDTH)
    assert row.shown_text == f"The {block} sits near the {block}"
    assert row.accessibleName() == "The blank sits near the blank"
    # "cache" and "CPU" differ in length; their blocks do not.
    assert row.cover_rect(0).width() == pytest.approx(row.cover_rect(1).width())
    assert study.row(PLAIN).study is None
    study.answering(FIRST, 4)  # the keyboard is in the first blank

    QTest.mouseClick(reader.study_button, LEFT)  # off again
    assert not reader.study.studying
    assert study.row(FIRST).shown_text == FIRST
    assert not reader.reset_study_button.isVisible()
    focused = study.focused()
    assert isinstance(focused, NodeRow)  # back on the note


def test_enter_checks_and_moves_on_right_green_wrong_red(study: Study) -> None:
    study.start()
    study.answer("Cache.")  # case and punctuation do not count
    study.answering(FIRST, 24)  # on to the next blank
    session = study.reader.note_view.blanks.study
    assert session is not None
    assert session.state((study.ids[FIRST], 4)).result is Result.RIGHT
    study.answer("GPU")
    assert session.state((study.ids[FIRST], 24)).result is Result.WRONG
    row = study.row(FIRST)
    assert row.shown_text == "The cache sits near the GPU CPU"
    shown = row.study
    assert shown is not None
    looks = {s.piece: s for s in shown.spans if s.blank == 1}
    assert Piece.ATTEMPT in looks  # the attempt beside the answer
    ranges = study_ranges(row.text, row.marks, shown)
    backgrounds = {r.format.background().color().name() for r in ranges}
    assert DARK.study_right in backgrounds and DARK.study_wrong in backgrounds
    assert any(r.format.fontStrikeOut() for r in ranges)
    study.answering(SECOND, 0)
    study.answer("Registrs")  # one typo in a long answer
    assert session.state((study.ids[SECOND], 0)).result is Result.RIGHT
    focused = study.focused()  # the last blank: the focus stays on its row
    assert isinstance(focused, NodeRow) and focused.node_id == study.ids[SECOND]
    assert study.reader.study_count.text() == "2 / 3 correct"


def test_tab_and_shift_tab_move_between_blanks(study: Study) -> None:
    study.start()
    study.answering(FIRST, 4)
    QTest.keyClicks(study.blank(), "cac")
    QTest.keyClick(study.blank(), Qt.Key.Key_Tab)
    study.answering(FIRST, 24)
    QTest.keyClick(study.blank(), Qt.Key.Key_Tab)
    study.answering(SECOND, 0)
    QTest.keyClick(study.blank(), Qt.Key.Key_Tab)  # the last: it stays
    study.answering(SECOND, 0)
    QTest.keyClick(study.blank(), Qt.Key.Key_Tab, SHIFT)
    study.answering(FIRST, 24)
    QTest.keyClick(study.blank(), Qt.Key.Key_Backtab, SHIFT)
    study.answering(FIRST, 4)
    assert study.blank().text() == "cac"  # what was typed stayed with its blank

    study.reader.note_view.focus_row(study.row(PLAIN))  # from a row, Shift+Tab goes back
    QTest.keyClick(study.focused(), Qt.Key.Key_Backtab, SHIFT)
    study.answering(SECOND, 0)


def test_escape_or_enter_with_nothing_typed_reveals_without_answering(study: Study) -> None:
    study.start()
    QTest.keyClick(study.blank(), Qt.Key.Key_Escape)
    session = study.reader.note_view.blanks.study
    assert session is not None
    assert session.state((study.ids[FIRST], 4)).result is Result.REVEALED
    focused = study.focused()
    assert isinstance(focused, NodeRow) and focused.node_id == study.ids[FIRST]
    assert study.row(FIRST).shown_text.startswith("The cache sits")
    QTest.keyClick(focused, Qt.Key.Key_Tab)  # Tab from the row: the next covered blank
    study.answering(FIRST, 24)
    QTest.keyClick(study.blank(), Qt.Key.Key_Return)
    assert session.state((study.ids[FIRST], 24)).result is Result.REVEALED
    study.answering(SECOND, 0)
    assert study.reader.study_count.text() == "0 / 3 correct"


def test_clicking_a_covered_blank_puts_the_keyboard_there(study: Study) -> None:
    study.start()
    row = study.row(SECOND)
    centre = row.cover_rect(0).center()
    QTest.mouseClick(row, LEFT, NONE, QPoint(round(centre.x()), round(centre.y())))
    study.answering(SECOND, 0)


def test_reset_reveal_all_and_count_and_nothing_is_saved(study: Study) -> None:
    reader = study.reader
    study.start()
    study.answer("cache")
    QTest.mouseClick(reader.reveal_all_button, LEFT)
    session = reader.note_view.blanks.study
    assert session is not None
    states = [session.state(k).result for k in reader.note_view.blanks.study_keys()]
    assert states == [Result.RIGHT, Result.REVEALED, Result.REVEALED]
    assert reader.study_count.text() == "1 / 3 correct"
    assert isinstance(study.focused(), NodeRow)  # the focus on the note
    QTest.mouseClick(reader.reset_study_button, LEFT)
    assert all(session.state(k).covered for k in reader.note_view.blanks.study_keys())
    assert reader.study_count.text() == "0 / 3 correct"
    study.answering(FIRST, 4)
    # Nothing of it is stored: the note is as it was, with no draft or version.
    assert study.repo.load_tree(study.note_id) == study.stored
    assert study.repo.load_draft(study.note_id) is None
    assert study.repo.list_versions(study.note_id) == []


def test_search_skips_hidden_text_in_study_mode_only(study: Study) -> None:
    reader = study.reader
    reader.search.setText("cache")
    assert len(reader.note_view.matches) == 2
    study.start()
    assert [m.node_id for m in reader.note_view.matches] == [study.ids[PLAIN]]
    QTest.mouseClick(reader.study_button, LEFT)
    assert len(reader.note_view.matches) == 2


def test_edit_mode_turns_study_mode_off(study: Study) -> None:
    study.start()
    QTest.keyClicks(study.blank(), "ca")
    assert study.reader.enter_edit_mode()
    assert not study.reader.study.studying
    assert not study.reader.study_button.isVisible()
    assert study.row(FIRST).shown_text == FIRST
    assert study.reader.save_edits()
    assert study.reader.study_button.isVisible() and not study.reader.study_button.isChecked()


def test_study_is_unavailable_without_hidden_highlights(qtbot: QtBot, tmp_path: Path) -> None:
    repo = Repository(connect(tmp_path / "library.db"))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    reader = ReaderScreen(repo, tmp_path, settings=settings)
    qtbot.addWidget(reader)
    reader.resize(1500, 800)
    reader.show()
    book = repo.create_notebook("Plain")
    note = repo.create_note(book.id, "Plain")
    repo.add_node(note.id, NodeType.CHAPTER, "Plain", marks=())
    assert reader.show_notebook(book.id, note.id)
    assert not reader.study_button.isEnabled()
    assert "eye" in reader.study_button.toolTip()
    assert not reader.study.set_study_mode(True)


def _centre(rect: object) -> QPoint:
    centre = rect.center()  # type: ignore[attr-defined]
    return QPoint(round(centre.x()), round(centre.y()))


def test_the_block_grows_with_a_long_answer_and_shows_all_of_it(study: Study) -> None:
    study.start()
    row = study.row(FIRST)
    empty = row.cover_rect(0).width()
    typed = "the translation lookaside buffer"
    QTest.keyClicks(study.blank(), typed)
    editor = study.blank()
    assert row.cover_rect(0).width() > empty
    assert editor.width() >= editor.fontMetrics().horizontalAdvance(typed)
    # The editor covers the blank: its left edge is the blank's, rounded down (macOS places
    # text at fractions of a pixel).
    assert editor.geometry().left() == math.floor(row.cover_rect(0).left())
    assert editor.cursorRect().right() <= editor.width()  # never scrolled out of sight
    QTest.keyClick(editor, Qt.Key.Key_Tab)  # what was typed stays in the block
    assert typed.replace(" ", "\u00a0") in row.shown_text
    QTest.keyClick(study.blank(), Qt.Key.Key_Backtab, SHIFT)
    assert study.blank().text() == typed


def test_holding_the_eye_shows_the_answer_until_let_go(qtbot: QtBot, study: Study) -> None:
    study.start()
    QTest.keyClicks(study.blank(), "AL")  # typing in the first blank
    row = study.row(FIRST)
    eye = row.peek_rect(1)
    assert not eye.isNull() and eye.left() >= row.cover_rect(1).right() - 1
    # Sent straight to the row: QTest.mouseMove moves the real pointer, which another
    # window can get first when the whole suite runs.
    at = QPointF(_centre(eye))
    move = QMouseEvent(
        QEvent.Type.MouseMove,
        at,
        row.mapToGlobal(at),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(row, move)
    assert row.toolTip() == "Hold to see the answer"
    session = study.reader.note_view.blanks.study
    assert session is not None
    QTest.mousePress(row, LEFT, NONE, _centre(eye))
    qtbot.waitUntil(lambda: QToolTip.isVisible() and QToolTip.text() == "CPU")
    assert session.state((study.ids[FIRST], 24)).covered  # a peek reveals nothing
    study.answering(FIRST, 4)  # the focus stayed in the blank being typed
    QTest.mouseRelease(row, LEFT, NONE, _centre(eye))
    qtbot.waitUntil(lambda: not QToolTip.isVisible())
    assert session.state((study.ids[FIRST], 24)).covered  # letting go reveals nothing
    assert not row.peek_rect(1).isNull()
    study.answering(FIRST, 4)
    assert study.blank().text() == "AL"

"""Typed equations in the reader (task 7.24), with real keys and clicks.

Inserting one with Ctrl/Cmd+Shift+Q, the Format menu or the row menu; changing it with a
double-click, Enter or F2; Esc; deleting it; a row typed as ``$$...$$``; "Type this
equation..." on an imported equation picture; the symbol picker typing into the source;
LaTeX the app cannot draw. Each change is one undo step, and the focus ends on the
equation row (CLAUDE.md), checked after every action.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent, QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMenu, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.marks import Format, Mark
from notes_helper.core.model import NodeType
from notes_helper.core.study import StudySession
from notes_helper.db import Repository, connect
from notes_helper.ui.editor.equation_editor import EquationEditor, SourceBox
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.editor.note_editor import NoteEditor
from notes_helper.ui.reader.equation_row import EquationRow
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import CONFIRM_DELETE
from notes_helper.ui.theme import DARK, LIGHT
from test_reader_screen import _lecture

LINE = "Internal memory is often main memory"
CACHE = "Cache is another form of internal memory"
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
NONE = Qt.KeyboardModifier.NoModifier
FRACTION = r"\frac{a}{b}"


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    yield
    qapp.setStyleSheet("")


class Window:
    def __init__(self, qtbot: QtBot, tmp_path: Path) -> None:
        self.qtbot = qtbot
        self.repo = Repository(connect(tmp_path / "library.db"))
        self.settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        self.settings.setValue(CONFIRM_DELETE.key, False)  # deletes act at once
        self.widget = QWidget()
        layout = QHBoxLayout(self.widget)
        self.home = QPushButton("Home")  # first in the focus chain, like the rail
        self.reader = ReaderScreen(self.repo, tmp_path, settings=self.settings)
        layout.addWidget(self.home)
        layout.addWidget(self.reader, 1)
        qtbot.addWidget(self.widget)
        self.widget.resize(1500, 900)
        self.widget.show()
        qtbot.waitExposed(self.widget)
        self.widget.activateWindow()
        qtbot.waitUntil(self.widget.isActiveWindow)
        book = self.repo.create_notebook("General Notes")
        self.ids = _lecture(self.repo, book.id)
        self.book = book.id

    def open(self, *, edit: bool = True) -> None:
        assert self.reader.show_notebook(self.book, self.ids["note"])
        if edit:
            assert self.reader.enter_edit_mode()

    @property
    def editor(self) -> NoteEditor:
        editor = self.reader.editor
        assert editor is not None
        return editor

    def focused(self) -> QWidget:
        focused = QApplication.focusWidget()
        assert focused is not None
        return focused

    def row(self, node_id: int) -> NodeRow:
        row = self.reader.note_view.row(node_id)
        assert row is not None
        return row

    def click_row(self, node_id: int) -> NodeRow:
        """Click the row's text (edit mode: it starts typing there), then Escape: the
        row keeps the focus, selected."""
        row = self.row(node_id)
        QTest.mouseClick(
            row, Qt.MouseButton.LeftButton, NONE, row.outline_rect().center().toPoint()
        )
        if isinstance(QApplication.focusWidget(), InlineEditor):
            self.press(Qt.Key.Key_Escape)
        return row

    def press(self, key: Qt.Key, mods: Qt.KeyboardModifier = NONE) -> None:
        QTest.keyClick(self.focused(), key, mods)

    def type(self, text: str) -> None:
        QTest.keyClicks(self.focused(), text)

    def source_box(self) -> SourceBox:
        focused = self.focused()
        assert isinstance(focused, SourceBox), focused
        assert focused.isVisible()
        return focused

    def equation_editor(self) -> EquationEditor:
        editor = self.reader.note_view.equations.equation_editor
        assert editor is not None and editor.isVisible()
        return editor

    def assert_on_equation(self, node_id: int) -> EquationRow:
        """The keyboard is on the equation's row, and it is the selection."""
        focused = self.focused()
        assert isinstance(focused, EquationRow), focused
        assert focused.node_id == node_id
        assert self.reader.tools.selected_ids() == (node_id,)
        assert self.reader.note_view.equations.equation_editor is None
        return focused

    def equations(self) -> list[int]:
        return [n.id for n in self.editor.tree.walk() if n.type is NodeType.EQUATION]

    def insert(self, after: str, source: str) -> int:
        """Ctrl/Cmd+Shift+Q on the row ``after``, type ``source``, Enter. The new id."""
        self.click_row(self.ids[after])
        before = set(self.equations())
        self.press(Qt.Key.Key_Q, CTRL | SHIFT)
        self.source_box()
        self.type(source)
        self.press(Qt.Key.Key_Return)
        (new,) = set(self.equations()) - before
        return new


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> Window:
    return Window(qtbot, tmp_path)


def _menu_action(name: str, open_menu: Callable[[], None]) -> None:
    """Open a menu and trigger its action ``name`` with the keyboard's Enter."""
    done: list[str] = []

    def pick(tries: int = 50) -> None:
        popup = QApplication.activePopupWidget()
        if not isinstance(popup, QMenu):
            if tries:
                QTimer.singleShot(20, lambda: pick(tries - 1))
            return
        action = next(a for a in popup.actions() if a.objectName() == name)
        assert action.isEnabled()
        popup.setActiveAction(action)
        QTest.keyClick(popup, Qt.Key.Key_Return)
        done.append(name)

    QTimer.singleShot(0, pick)
    open_menu()
    assert done == [name]


def _row_menu(row: NodeRow) -> Callable[[], None]:
    """A right-click on the row (it goes on to the page, which opens the row's menu)."""

    def open_menu() -> None:
        centre = row.equation_rect() if isinstance(row, EquationRow) else row.outline_rect()
        point = centre.center().toPoint()
        reason = QContextMenuEvent.Reason.Mouse
        QApplication.sendEvent(row, QContextMenuEvent(reason, point, row.mapToGlobal(point)))

    return open_menu


# Inserting


def test_insert_with_the_key_draws_the_equation_after_the_row(window: Window) -> None:
    window.open()
    line = window.ids[LINE]
    window.click_row(line)
    window.press(Qt.Key.Key_Q, CTRL | SHIFT)
    box = window.source_box()
    editor = window.equation_editor()
    assert editor.parentWidget() is window.row(line)  # under the row it follows
    window.type(FRACTION)
    editor.refresh_preview()
    assert editor.preview.problem == ""  # the live preview draws it
    assert box.toPlainText() == FRACTION
    window.press(Qt.Key.Key_Return)
    (new,) = window.equations()
    node = window.editor.tree[new]
    assert node.content == FRACTION
    assert node.parent_id == window.editor.tree[line].parent_id  # after LINE and its child
    assert node.position == window.editor.tree[line].position + 1
    row = window.assert_on_equation(new)
    assert row.readable and row.equation_rect().width() > 0
    # Centred on its row, like a LaTeX display equation.
    rect = row.equation_rect()
    left, width = row.outline_rect().left(), row.outline_rect().width()
    assert abs(rect.center().x() - (left + width / 2)) < 30
    # One undo step: the equation goes, and the focus stays in the note.
    window.press(Qt.Key.Key_Z, CTRL)
    assert window.equations() == []
    assert window.reader.note_view.isAncestorOf(window.focused())


def test_the_editor_shows_whole_even_under_the_last_row(window: Window) -> None:
    """It opens at its full height, scrolled into sight: a 1-pixel editor below the page
    looked as if the row had only lost the focus."""
    window.widget.resize(1280, 640)  # the last rows start out of sight
    window.open()
    view = window.reader.note_view
    last = window.ids["A diagram on its own"]
    view.ensureWidgetVisible(window.row(last))
    window.click_row(last)
    window.press(Qt.Key.Key_Q, CTRL | SHIFT)
    editor = window.equation_editor()
    window.qtbot.waitUntil(
        lambda: editor.visibleRegion().boundingRect().height() == editor.height()
    )
    assert editor.height() >= editor.sizeHint().height()
    assert editor.source.isVisible() and editor.source.visibleRegion().boundingRect().height() > 20
    window.type("x")
    for _ in range(4):  # it grows a line at a time, still in sight
        window.press(Qt.Key.Key_Return, SHIFT)
        window.type("y")
    window.qtbot.waitUntil(
        lambda: editor.visibleRegion().boundingRect().height() == editor.height()
    )


def test_a_focused_row_that_is_not_selected_takes_the_key_too(window: Window) -> None:
    """After Esc in the editor, an undo or a delete, a row has the focus but is not
    selected: Ctrl/Cmd+Shift+Q acts on it."""
    window.open()
    line = window.ids[LINE]
    window.click_row(line)
    window.press(Qt.Key.Key_Q, CTRL | SHIFT)
    window.press(Qt.Key.Key_Escape)
    focused = window.focused()
    assert isinstance(focused, NodeRow) and focused.node_id == line
    window.reader.note_view.clear_selection()
    assert window.reader.tools.selected_ids() == ()
    window.press(Qt.Key.Key_Q, CTRL | SHIFT)
    window.source_box()


def test_shift_enter_adds_a_line_and_esc_cancels(window: Window) -> None:
    window.open()
    line = window.ids[LINE]
    window.click_row(line)
    window.press(Qt.Key.Key_Q, CTRL | SHIFT)
    window.type("a")
    window.press(Qt.Key.Key_Return, SHIFT)
    window.type("b")
    assert window.source_box().toPlainText() == "a\nb"
    window.press(Qt.Key.Key_Escape)
    assert window.equations() == []
    assert not window.editor.can_undo  # nothing happened
    focused = window.focused()
    assert isinstance(focused, NodeRow) and focused.node_id == line


def test_format_menu_and_row_menu_open_the_editor(window: Window) -> None:
    window.open()
    line = window.ids[LINE]
    row = window.click_row(line)
    bar = window.reader.toolbar
    assert bar.format_button.isEnabled()
    _menu_action("format_equation", bar.format_button.showMenu)
    window.qtbot.waitUntil(lambda: isinstance(QApplication.focusWidget(), SourceBox))
    window.press(Qt.Key.Key_Escape)
    _menu_action("insertEquation", _row_menu(row))
    window.source_box()
    window.type(r"\int_0^1 x^2\,dx")
    window.press(Qt.Key.Key_Return)
    (new,) = window.equations()
    window.assert_on_equation(new)


# Changing


def test_double_click_enter_and_f2_reopen_the_source(window: Window) -> None:
    window.open()
    new = window.insert(LINE, FRACTION)
    row = window.assert_on_equation(new)
    QTest.mouseDClick(row, Qt.MouseButton.LeftButton, NONE, row.equation_rect().center().toPoint())
    box = window.source_box()
    assert box.toPlainText() == FRACTION
    assert box.textCursor().selectedText() == FRACTION  # typing replaces it
    window.type(r"\sqrt{x}")
    window.press(Qt.Key.Key_Return)
    assert window.editor.tree[new].content == r"\sqrt{x}"
    window.assert_on_equation(new)
    for key in (Qt.Key.Key_Return, Qt.Key.Key_F2):
        window.press(key)
        assert window.source_box().toPlainText() == r"\sqrt{x}"
        window.press(Qt.Key.Key_Escape)
        window.assert_on_equation(new)
    # The change was one undo step; the insert is the one before it.
    window.press(Qt.Key.Key_Z, CTRL)
    assert window.editor.tree[new].content == FRACTION
    window.assert_on_equation(new)
    window.press(Qt.Key.Key_Z, CTRL)
    assert new not in window.editor.tree


def test_a_click_selects_an_equation_without_opening_it(window: Window) -> None:
    window.open()
    new = window.insert(LINE, FRACTION)
    window.click_row(window.ids[CACHE])
    row = window.row(new)
    assert isinstance(row, EquationRow)
    QTest.mouseClick(row, Qt.MouseButton.LeftButton, NONE, row.equation_rect().center().toPoint())
    window.assert_on_equation(new)


def test_clicking_another_row_closes_the_editor_with_no_change(window: Window) -> None:
    window.open()
    new = window.insert(LINE, FRACTION)
    window.press(Qt.Key.Key_F2)
    window.type("x")
    cache = window.row(window.ids[CACHE])
    QTest.mouseClick(
        cache, Qt.MouseButton.LeftButton, NONE, cache.outline_rect().center().toPoint()
    )
    assert window.reader.note_view.equations.equation_editor is None
    assert window.editor.tree[new].content == FRACTION


def test_unreadable_latex_keeps_its_source(window: Window) -> None:
    window.open()
    window.click_row(window.ids[LINE])
    window.press(Qt.Key.Key_Q, CTRL | SHIFT)
    window.type(r"\frac{a}{")
    editor = window.equation_editor()
    editor.refresh_preview()
    assert "never closed" in editor.preview.problem  # the preview says what is wrong
    window.press(Qt.Key.Key_Return)  # saved all the same
    (new,) = window.equations()
    assert window.editor.tree[new].content == r"\frac{a}{"
    row = window.assert_on_equation(new)
    assert not row.readable and "never closed" in row.problem
    assert row.height() > 20  # the source shows: never an empty row


def test_deleting_an_equation_is_one_step(window: Window) -> None:
    window.open()
    new = window.insert(LINE, FRACTION)
    window.assert_on_equation(new)
    bar = window.reader.toolbar
    QTest.mouseClick(bar.delete_button, Qt.MouseButton.LeftButton)
    window.qtbot.waitUntil(bar.delete_popover.isVisible)
    remove = next(b for b in bar.delete_popover.buttons() if "Remove" in b.text())
    QTest.mouseClick(remove, Qt.MouseButton.LeftButton)
    assert new not in window.editor.tree
    focused = window.focused()
    assert isinstance(focused, NodeRow) and focused.node_id in window.editor.tree
    window.press(Qt.Key.Key_Z, CTRL)
    assert window.editor.tree[new].content == FRACTION
    window.assert_on_equation(new)


# Typing $$...$$


def test_typing_dollars_makes_an_equation_and_undo_takes_it_back(window: Window) -> None:
    window.open()
    view = window.reader.note_view
    assert view.edit(window.ids[CACHE])  # the cursor at its end
    window.press(Qt.Key.Key_Return)  # a new empty row
    window.type("$$x^2$$")
    (new,) = window.equations()
    assert window.editor.tree[new].content == "x^2"
    window.assert_on_equation(new)
    window.press(Qt.Key.Key_Z, CTRL)  # right after: the typed text comes back
    assert window.editor.tree[new].type is NodeType.LINE
    assert window.editor.tree[new].content == "$$x^2$$"
    assert isinstance(window.focused(), InlineEditor)


def test_dollars_in_running_text_stay_text(window: Window) -> None:
    window.open()
    assert window.reader.note_view.edit(window.ids[CACHE])
    window.type(" costs $$5$$ more")
    assert window.equations() == []


def test_an_input_method_makes_an_equation_too(window: Window) -> None:
    """Microsoft Pinyin commits each character with no key press the text box sees."""
    window.open()
    assert window.reader.note_view.edit(window.ids[CACHE])
    window.press(Qt.Key.Key_Return)
    for char in "$$y_1$$":
        event = QInputMethodEvent("", [])
        event.setCommitString(char)
        QApplication.sendEvent(window.focused(), event)
    (new,) = window.equations()
    assert window.editor.tree[new].content == "y_1"
    window.assert_on_equation(new)


def test_the_typed_maths_setting_turns_it_off(window: Window) -> None:
    window.reader.prefs.set(store.SYMBOL_NAMES, False)
    window.open()
    assert window.reader.note_view.edit(window.ids[CACHE])
    window.press(Qt.Key.Key_Return)
    window.type("$$x^2$$")
    assert window.equations() == []


# An imported equation picture


def test_type_this_equation_turns_a_picture_into_an_equation(window: Window) -> None:
    note = window.ids["note"]
    picture = window.repo.add_node(
        note,
        NodeType.IMAGE,
        "x = a over b",  # the caption the importer took from the PDF's text
        parent_id=window.ids["Location"],
        source_page=3,
        image_path=f"notes/{note}/images/eq.png",
    ).id
    window.open()
    row = window.click_row(picture)
    _menu_action("typeEquation", _row_menu(row))
    box = window.source_box()
    assert box.toPlainText() == "x = a over b"  # prefilled with the caption
    window.type(r"x = \frac{a}{b}")
    window.press(Qt.Key.Key_Return)
    node = window.editor.tree[picture]
    assert node.type is NodeType.EQUATION
    assert node.content == r"x = \frac{a}{b}"
    assert node.image_path is None
    window.assert_on_equation(picture)
    window.press(Qt.Key.Key_Z, CTRL)  # one undo step: the picture again
    assert window.editor.tree[picture].type is NodeType.IMAGE
    assert window.editor.tree[picture].image_path == f"notes/{note}/images/eq.png"


def test_only_imported_captioned_pictures_offer_type_this_equation(window: Window) -> None:
    note = window.ids["note"]
    own = window.repo.add_node(
        note, NodeType.IMAGE, "", parent_id=window.ids["Location"], image_path="x.png"
    ).id
    window.open()
    menu = window.reader.note_view.menus.row_menu(window.row(own))
    names = {a.objectName() for a in menu.actions()}
    assert "typeEquation" not in names and "insertEquation" in names


# The symbol picker


def test_symbol_picker_types_into_the_source(window: Window) -> None:
    window.open()
    window.click_row(window.ids[LINE])
    window.press(Qt.Key.Key_Q, CTRL | SHIFT)
    window.type("x+")
    window.press(Qt.Key.Key_G, CTRL | SHIFT)
    picker = window.reader.text_tools.symbol_picker
    assert picker is not None
    picker.chosen.emit("\u03c3")  # a pick, as a click on the grid sends it
    picker.close()
    window.qtbot.waitUntil(lambda: isinstance(QApplication.focusWidget(), SourceBox))
    assert window.source_box().toPlainText() == "x+\u03c3"
    assert window.editor.can_undo is False  # nothing in the note changed yet


# Look


def test_equation_follows_the_theme_text_colour(window: Window, qapp: QApplication) -> None:
    window.open()
    new = window.insert(LINE, FRACTION)
    row = window.row(new)
    assert isinstance(row, EquationRow)
    assert DARK.text.lower() in row.drawn().svg.lower()
    apply_theme(qapp, LIGHT)
    window.reader.note_view.restyle()
    assert LIGHT.text.lower() in row.drawn().svg.lower()


def test_a_highlight_covers_the_whole_equation_in_study_mode(window: Window) -> None:
    window.open()
    new = window.insert(LINE, FRACTION)
    window.assert_on_equation(new)
    window.press(Qt.Key.Key_H, CTRL | SHIFT)  # highlight the selected row
    marks = window.editor.tree[new].marks
    assert marks == (Mark(0, len(FRACTION), Format.HIGHLIGHT_YELLOW),)
    assert window.editor.toggle_hidden([new])
    assert window.reader.save_edits()
    view = window.reader.note_view
    view.blanks.set_study(StudySession())
    (row,) = [r for r in view.rows() if isinstance(r, EquationRow)]  # saved: a real id
    assert isinstance(row, EquationRow) and row.covered
    assert view.blanks.study_keys() == []  # not typed into, not counted
    assert window.reader.study.reveal_all_blanks()
    assert not row.covered


def test_search_finds_an_equation_by_its_source(window: Window) -> None:
    window.open()
    window.insert(LINE, r"\sigma = \frac{a}{b}")
    assert window.reader.save_edits()
    view = window.reader.note_view
    (row,) = [r for r in view.rows() if isinstance(r, EquationRow)]  # saved: a real id
    window.reader.search.setFocus()
    QTest.keyClicks(window.reader.search, "frac")
    assert row.highlights == [(10, 4)]
    # QTest cannot type a character outside Latin-1 (it takes the process down): the
    # field's text is set as a paste would.
    window.reader.search.setText("\u03c3")
    assert row.highlights == [(0, 6)]  # the match covers \sigma in the source


def test_menu_on_an_equation_offers_edit(window: Window) -> None:
    window.open()
    new = window.insert(LINE, FRACTION)
    row = window.row(new)
    _menu_action("editEquation", _row_menu(row))
    assert window.source_box().toPlainText() == FRACTION
    window.press(Qt.Key.Key_Escape)
    window.assert_on_equation(new)

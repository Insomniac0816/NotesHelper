"""The reader's header (task 8.27), in the main window with its side rail.

Checks: no two controls overlap and none is cut off at every width from 960 to 1600 px,
reading, searching, studying, editing, in PDF only and with a long name; the view buttons, ⋮
and Edit stay in place; every action of the old header can still be reached with the mouse at
960 and 1536 px, and by its keys; the focus is back on the note after each of them; the "+"
of the sidebar, open and closed. Real clicks and keys throughout.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QToolButton, QToolTip, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.marks import Format
from notes_helper.db import Repository, connect
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.reader.focus_mode import HOIST_PICK_TEXT
from notes_helper.ui.reader.header import NAME_MIN, SEARCH_MIN, EditButton, EditState
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.shortcuts import keys
from notes_helper.ui.theme import DARK
from pdf_builder import PageSpec, build_pdf
from test_reader_screen import _lecture

LEFT = Qt.MouseButton.LeftButton
Key = Qt.Key
CTRL_SHIFT = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
CHAPTER = "Chapter 4 Memory"
LINE = "Internal memory is often main memory"
LONG_NAME = "Computer Organisation and Architecture, second semester"


class App:
    def __init__(
        self,
        qtbot: QtBot,
        folder: Path,
        *,
        before_close: Callable[[QWidget], None] | None = None,
    ) -> None:
        self.qtbot = qtbot
        library = folder / "library"
        self.repo = Repository(connect(folder / "library.db"))
        settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        prefs = AppSettings(settings)
        self.book = self.repo.create_notebook("General Notes").id
        self.ids = _lecture(self.repo, self.book)
        note = self.ids["note"]
        (library / "notes" / str(note)).mkdir(parents=True)
        build_pdf(
            library / "notes" / str(note) / "source.pdf",
            [PageSpec(width=300, height=400).text(f"Slide {n}", 40, 60) for n in range(1, 7)],
        )
        self.repo.update_note(note, source_file=f"notes/{note}/source.pdf")
        self.window = MainWindow(
            ImportScreen(self.repo, folder / "library.db", library, prefs=prefs),
            notebooks_screen=NotebooksScreen(self.repo, library, settings=settings),
            prefs=prefs,
        )
        qtbot.addWidget(self.window, before_close_func=before_close)
        self.window.resize(1500, 800)
        self.window.show()
        qtbot.waitExposed(self.window)
        self.window.activateWindow()
        qtbot.waitUntil(self.window.isActiveWindow)
        self.window.open_notebook(self.book, note)
        reader = self.window.reader
        assert reader is not None
        self.reader: ReaderScreen = reader

    def wide(self, width: int) -> None:
        self.window.setMinimumWidth(width)
        self.window.resize(width, 800)
        QApplication.processEvents()
        if self.window.width() != width:
            pytest.skip(f"the screen allows a window of {self.window.width()} px, not {width}")

    def make_blank(self) -> None:
        """Highlight a line and hide it, so there is something to study."""
        reader = self.reader
        assert reader.enter_edit_mode() and reader.note_view.edit(self.ids[LINE])
        editor = reader.note_view.editor
        assert editor is not None
        editor.selectAll()
        assert (
            reader.text_tools.highlight(Format.HIGHLIGHT_YELLOW)
            and reader.text_tools.toggle_hidden()
        )
        assert reader.save_edits()

    def press_row(self, text: str) -> None:
        row = self.reader.note_view.row(self.ids[text])
        assert row is not None
        QTest.mouseClick(row, LEFT)

    def menu(self) -> QMenu:
        """⋮, opened with the mouse."""
        QTest.mouseClick(self.reader.more_button, LEFT)
        menu = self.reader.more_menu
        assert menu.isVisible()
        return menu

    def choose(self, action: QAction) -> None:
        """``action`` in ⋮, both with the mouse."""
        menu = self.menu()
        assert action in menu.actions(), action.text()
        QTest.mouseClick(menu, LEFT, pos=menu.actionGeometry(action).center())
        self.settle()

    def settle(self) -> None:
        self.qtbot.waitUntil(lambda: QApplication.activePopupWidget() is None)
        QTest.qWait(20)  # the focus goes back once the menu has closed

    def assert_focus_on_note(self) -> None:
        view, focused = self.reader.note_view, self.window.focusWidget()
        assert focused is not None and focused.isVisible()
        assert focused is view or view.isAncestorOf(focused), focused


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path, qapp: QApplication) -> Iterator[App]:
    apply_theme(qapp, DARK)
    made = App(qtbot, tmp_path)
    yield made
    made.reader.leave_edit_mode()
    made.window.close()
    qapp.setStyleSheet("")


# Nothing overlaps


def _reading(app: App) -> None:
    pass


def _searching(app: App) -> None:
    app.reader.search.setText("memory")


def _nothing_found(app: App) -> None:
    app.reader.search.setText("zzzz")


def _studying(app: App) -> None:
    app.make_blank()
    assert app.reader.study.set_study_mode(True)


def _editing(app: App) -> None:
    assert app.reader.enter_edit_mode()


def _pdf_only(app: App) -> None:
    assert app.reader.pdf.set_pdf_mode(PdfMode.PDF)


def _long_name_in_the_guide(app: App) -> None:
    app.reader.note_list.rename_notebook(LONG_NAME)
    app.reader.guide.set_guide_close("Back to your note")


def _renaming(app: App) -> None:
    assert app.reader.note_list.start_notebook_rename()


# What to show, and how many px to go wider each time.
STATES = (
    (_reading, 1),
    (_searching, 1),
    (_editing, 1),
    (_nothing_found, 8),
    (_studying, 8),
    (_pdf_only, 8),
    (_long_name_in_the_guide, 8),
    (_renaming, 8),
)


def _assert_whole(app: App, width: int) -> None:
    reader = app.reader
    header = reader.header
    shown = header.widgets()
    for one, after in itertools.pairwise(shown):
        gap = after.x() - (one.x() + one.width())
        assert gap >= 8, (width, one.objectName(), after.objectName(), gap)
    assert shown[0].x() >= 0 and shown[-1].x() + shown[-1].width() == header.width()
    assert header.mapTo(app.window, QPoint(header.width(), 0)).x() <= app.window.width()
    assert reader.search.width() >= SEARCH_MIN, width
    assert shown[0].width() >= NAME_MIN
    for widget in shown:
        if widget in (reader.title_label, reader.name_edit, reader.search):
            continue  # these give way
        assert widget.width() >= widget.minimumSizeHint().width(), (width, widget.objectName())
    tail = reader.next_button.parentWidget()
    assert tail is not None
    if tail.isVisible():  # inside the box, with room to read what is typed
        assert tail.x() + tail.width() <= reader.search.width() and tail.x() >= 100


@pytest.mark.parametrize(("state", "by"), STATES)
def test_no_control_overlaps_at_any_width(app: App, state: Callable[[App], None], by: int) -> None:
    app.wide(960)
    state(app)
    for width in range(960, 1601, by):
        app.wide(width)
        _assert_whole(app, width)


def test_the_right_end_stays_in_place(app: App) -> None:
    reader = app.reader
    kept: tuple[QWidget, ...] = (reader.view_modes, reader.more_button, reader.edit_button)
    for width in (960, 1280, 1536):
        app.wide(width)
        if reader.header.crowded_out(reader.full_button):
            continue  # a Mac's wider text at 960 px: it comes back when Study goes
        reading = [widget.geometry() for widget in kept]
        box = reader.search.geometry()
        reader.search.setText("memory")
        QApplication.processEvents()
        assert [widget.geometry() for widget in kept] == reading
        assert reader.search.geometry() == box  # starting a search moves nothing
        reader.search.clear()
        assert reader.enter_edit_mode()
        QApplication.processEvents()
        assert [widget.geometry() for widget in kept] == reading
        assert reader.save_edits()


def test_what_gives_way_goes_into_the_menu(app: App) -> None:
    reader = app.reader
    app.wide(1536)
    assert reader.reading_pill.isVisible() and reader.hoist_button.isVisible()
    texts = [a.text().split("\t")[0] for a in app.menu().actions() if a.text()]
    assert texts == ["Collapse all", "Expand all", "Version history"]
    QTest.keyClick(reader.more_menu, Key.Key_Escape)
    app.settle()
    app.wide(960)
    assert not reader.reading_pill.isVisible() and not reader.hoist_button.isVisible()
    texts = [a.text().split("\t")[0] for a in app.menu().actions() if a.text()]
    # Full screen goes too where the text is wider, as on macOS 26.
    full = ["Full screen"] if reader.header.crowded_out(reader.full_button) else []
    assert texts == ["Focus mode", *full, "Collapse all", "Expand all", "Version history"]
    QTest.keyClick(reader.more_menu, Key.Key_Escape)
    app.settle()
    app.assert_focus_on_note()


def test_the_edit_button_is_an_icon_when_nothing_else_can_give_way(app: App) -> None:
    header, button = app.reader.header, app.reader.edit_button
    assert isinstance(button, EditButton) and button.width() > 48
    header.setMinimumWidth(0)
    header.resize(620, header.height())
    assert button.width() == 48
    assert button.toolButtonStyle() is Qt.ToolButtonStyle.ToolButtonIconOnly


def test_the_edit_button_has_room_for_each_of_its_texts(app: App) -> None:
    button = app.reader.edit_button
    assert isinstance(button, EditButton)
    width = button.full_width()
    for state in EditState:
        button.show_state(state)
        assert button.full_width() == width >= button.sizeHint().width()
    button.set_compact(True)
    assert button.full_width() == width  # measured as if its text was there


# Every action, with the mouse and with its keys


@pytest.mark.parametrize("width", [960, 1536])
@pytest.mark.parametrize("editing", [False, True])
def test_collapse_and_expand_from_the_menu(app: App, width: int, editing: bool) -> None:
    app.wide(width)
    reader = app.reader
    if editing:
        QTest.mouseClick(reader.edit_button, LEFT)
        assert reader.is_editing()
    app.press_row(LINE)  # a row that collapsing hides
    app.choose(reader.collapse_all_action)
    assert [r.node_id for r in reader.note_view.visible_rows()] == [app.ids[CHAPTER]]
    app.assert_focus_on_note()
    app.choose(reader.expand_all_action)
    assert reader.note_view.collapsed == set()
    app.assert_focus_on_note()


def test_the_keys_work_without_a_button(app: App) -> None:
    app.wide(960)
    reader, view = app.reader, app.reader.note_view
    app.press_row(LINE)  # collapsing hides this row
    row = app.window.focusWidget()
    assert row is not None
    QTest.keyClick(row, Key.Key_BracketLeft, CTRL_SHIFT)
    assert [r.node_id for r in view.visible_rows()] == [app.ids[CHAPTER]]
    app.assert_focus_on_note()
    focused = app.window.focusWidget()
    assert focused is not None
    QTest.keyClick(focused, Key.Key_BracketRight, CTRL_SHIFT)
    assert view.collapsed == set()
    app.press_row(LINE)
    assert not reader.hoist_button.isVisible()
    focused = app.window.focusWidget()
    assert focused is not None
    QTest.keySequence(focused, QKeySequence(keys("hoist")[0]))
    assert view.hoist == app.ids[LINE]


def test_focus_mode_from_the_menu(app: App) -> None:
    app.wide(960)
    app.press_row(LINE)
    app.choose(app.reader.hoist_action)
    assert app.reader.note_view.hoist == app.ids[LINE]
    app.assert_focus_on_note()


def test_focus_mode_from_the_menu_with_no_row_says_how(app: App) -> None:
    app.wide(960)
    app.reader.search.setFocus()
    app.choose(app.reader.hoist_action)
    assert app.reader.note_view.hoist is None
    assert QToolTip.text() == HOIST_PICK_TEXT
    app.assert_focus_on_note()


def test_version_history_from_the_menu(app: App) -> None:
    app.wide(960)
    reader = app.reader
    app.press_row(LINE)
    app.choose(reader.history_action)
    assert reader.versions.is_history_open() and reader.history_action.isChecked()
    app.assert_focus_on_note()
    app.choose(reader.history_action)
    assert not reader.versions.is_history_open() and not reader.history_action.isChecked()
    app.assert_focus_on_note()


def test_study_tools_from_the_menu(app: App) -> None:
    app.wide(960)
    app.make_blank()
    reader = app.reader
    QTest.mouseClick(reader.study_button, LEFT)
    assert reader.study.studying and reader.study_count.text() == "0 / 1"
    assert not reader.reset_study_button.isVisible() and not reader.reveal_all_button.isVisible()
    app.choose(reader.reveal_all_action)
    session = reader.note_view.blanks.study
    assert session is not None
    assert not any(session.state(key).covered for key in reader.note_view.blanks.study_keys())
    app.assert_focus_on_note()
    app.choose(reader.reset_study_action)
    assert all(session.state(key).covered for key in reader.note_view.blanks.study_keys())
    app.assert_focus_on_note()
    app.wide(1536)
    assert reader.reset_study_button.isVisible() and reader.reveal_all_button.isVisible()
    assert reader.study_count.text() == "0 / 1 correct"


def test_the_menu_from_the_keyboard(app: App) -> None:
    app.wide(960)
    reader = app.reader
    reader.more_button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(reader.more_button, Key.Key_Space)
    menu = reader.more_menu
    assert menu.isVisible()
    above = [reader.hoist_button, reader.full_button]  # those of them that ⋮ lists now
    for _ in range(1 + sum(reader.header.crowded_out(button) for button in above)):
        QTest.keyClick(menu, Key.Key_Down)
    assert menu.activeAction() is reader.collapse_all_action
    QTest.keyClick(menu, Key.Key_Return)
    app.settle()
    assert [r.node_id for r in reader.note_view.visible_rows()] == [app.ids[CHAPTER]]
    app.assert_focus_on_note()


def test_the_menu_button_closes_its_open_menu(app: App) -> None:
    menu = app.menu()
    button = app.reader.more_button
    at = menu.mapFromGlobal(button.mapToGlobal(button.rect().center()))
    QTest.mousePress(menu, LEFT, pos=at)
    assert not menu.isVisible()
    QTest.mouseRelease(button, LEFT)
    QTest.qWait(30)
    assert not menu.isVisible()
    app.menu()  # and the next click opens it
    menu.close()


def test_the_menu_is_grey_where_the_note_is_not_on_show(app: App) -> None:
    reader = app.reader
    app.wide(960)
    assert reader.pdf.set_pdf_mode(PdfMode.PDF)
    listed = [a for a in app.menu().actions() if a.text()]
    count = 4 + reader.header.crowded_out(reader.full_button)
    enabled = [a for a in listed if a.isEnabled()]
    reader.more_menu.close()  # before a failure: an open menu keeps the keyboard
    assert len(listed) == count
    assert all(a is reader.full_action for a in enabled)  # the PDF can fill the screen too
    app.settle()
    focused = app.window.focusWidget()
    assert focused is not None and reader.pdf_pane.isAncestorOf(focused)


# The search box


@pytest.mark.parametrize("width", [960, 1536])
def test_previous_and_next_are_in_the_box_while_searching(app: App, width: int) -> None:
    app.wide(width)
    reader = app.reader
    assert not reader.next_button.isVisible() and not reader.match_count.isVisible()
    QTest.mouseClick(reader.search, LEFT)
    QTest.keyClicks(reader.search, "memory")
    first, second = ("1/8", "2/8") if width == 960 else ("1 of 8", "2 of 8")
    assert reader.match_count.isVisible() and reader.match_count.text() == first
    assert reader.match_count.toolTip() == "1 of 8"
    QTest.mouseClick(reader.next_button, LEFT)
    assert reader.match_count.text() == second
    QTest.mouseClick(reader.previous_button, LEFT)
    assert reader.match_count.text() == first
    assert reader.search.hasFocus()  # typing goes on

    clear = [
        b
        for b in reader.search.findChildren(
            QToolButton, options=Qt.FindChildOption.FindDirectChildrenOnly
        )
        if b.toolTip() == "Clear the search"
    ]
    tail = reader.next_button.parentWidget()
    assert tail is not None
    assert len(clear) == 1 and clear[0].x() + clear[0].width() <= tail.x()
    QTest.mouseClick(clear[0], LEFT)
    assert reader.search.text() == "" and not reader.next_button.isVisible()
    assert reader.search.hasFocus()


# "+" in the sidebar


def _add_menu(app: App, act: Callable[[QMenu], None]) -> None:
    """Click "+", and ``act`` on its menu once it shows."""
    button = app.reader.add_button
    assert button.isVisible()
    done: list[bool] = []

    def now() -> None:
        menu = QApplication.activePopupWidget()
        if isinstance(menu, QMenu):
            act(menu)
            done.append(True)

    QTimer.singleShot(150, now)
    QTest.mouseClick(button, LEFT)
    app.qtbot.waitUntil(lambda: bool(done))
    app.settle()


@pytest.mark.parametrize("open_", [True, False])
def test_the_sidebar_adds_a_note_open_or_closed(app: App, open_: bool) -> None:
    reader = app.reader
    if not open_:
        QTest.mouseClick(reader.sidebar.toggle_button, LEFT)
    QApplication.processEvents()
    assert reader.sidebar.is_open is open_
    button, toggle = reader.add_button, reader.sidebar.toggle_button
    assert reader.sidebar.rect().contains(button.geometry())
    if open_:
        assert button.y() == toggle.y() and button.geometry().right() < toggle.x()
    else:
        assert button.x() == toggle.x() and button.y() > toggle.geometry().bottom()

    def new_note(menu: QMenu) -> None:
        QTest.mouseClick(menu, LEFT, pos=menu.actionGeometry(reader.new_note_action).center())

    _add_menu(app, new_note)
    assert reader.is_new_note() and reader.is_editing()
    focused = app.window.focusWidget()
    assert focused is not None
    where = reader.sidebar if open_ else reader.note_view
    assert where.isAncestorOf(focused)  # its title, or its first block


def test_closing_the_add_menu_gives_the_keyboard_back(app: App) -> None:
    app.reader.add_button.setFocus(Qt.FocusReason.TabFocusReason)
    _add_menu(app, lambda menu: QTest.keyClick(menu, Key.Key_Escape))
    app.assert_focus_on_note()


def test_an_empty_notebook_has_the_keyboard_on_choose_a_file(app: App) -> None:
    empty = app.repo.create_notebook("Empty")
    app.window.open_notebook(empty.id)
    assert app.reader.is_empty() and app.reader.empty_import_button.hasFocus()
    assert not app.reader.more_button.isEnabled() and not app.reader.edit_button.isEnabled()


# The texts


def test_no_text_names_the_old_places(app: App) -> None:
    app.window.help_menu.getting_started_action.trigger()
    notes = app.repo.list_notes(app.reader.notebook_id or 0)
    assert notes
    text = "\n".join(
        item.node.content
        for note in notes
        for root in app.repo.load_tree(note.id)
        for item in root.walk()
    )
    assert "pencil" not in text and "Version history in the header" not in text
    assert "⋮ in the header > Version history" in text
    assert "+ above the list of notes" in text

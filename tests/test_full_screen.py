"""Full screen for a note and for the graph sketcher (task 9.26): the key and the buttons,
folding the lines away, what Escape does first, and everything back as it was. Real clicks
and keys throughout."""

from __future__ import annotations

import platform
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.graph import Graph, GraphLine, View
from notes_helper.core.graph_edit import Sketch
from notes_helper.core.model import NodeType
from notes_helper.core.settings_defs import WorkshopTool
from notes_helper.ui import full_screen, shortcuts
from notes_helper.ui.graph.sketcher import HIDE_LINES, SHOW_LINES, GraphSketcher
from notes_helper.ui.overlay import popup_open
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.side_rail import NOTEBOOKS, WORKSHOP
from notes_helper.ui.theme import DARK
from notes_helper.ui.themed import app_sheet
from notes_helper.ui.workshop.graph_page import GraphPage
from notes_helper.ui.workshop.screen import WorkshopScreen
from test_reader_header import LINE, LONG_NAME, App

LEFT = Qt.MouseButton.LeftButton
Key = Qt.Key
CTRL = Qt.KeyboardModifier.ControlModifier


class _Slide:
    """macOS slides a window in and out of full screen, which takes a slow Mac over a second.
    A window told to turn back meanwhile stays full, and one that closes meanwhile takes the
    keyboard from every window after it: so wait for it after each change."""

    was_full = False

    @classmethod
    def wait(cls, window: QWidget) -> None:
        if shortcuts.is_mac() and window.isFullScreen() != cls.was_full:
            QTest.qWait(5000 if platform.machine() == "x86_64" else 2500)  # GitHub's is slow
            cls.was_full = window.isFullScreen()

    @classmethod
    def end(cls, window: QWidget) -> None:
        """Before the window closes."""
        cls.wait(window)
        if shortcuts.is_mac() and window.isFullScreen():
            window.setWindowState(Qt.WindowState.WindowNoState)
            cls.wait(window)


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path, qapp: QApplication) -> Iterator[App]:
    apply_theme(qapp, DARK)
    qapp.setStyleSheet(app_sheet(DARK))
    _Slide.was_full = False
    made = App(qtbot, tmp_path, before_close=_Slide.end)
    yield made
    made.reader.leave_edit_mode()
    made.window.close()
    qapp.setStyleSheet("")


def _press(app: App, key: Qt.Key, mods: Qt.KeyboardModifier | None = None) -> None:
    """A real key press where the keyboard is."""
    focus = app.window.focusWidget() or app.window
    QTest.keyClick(focus, key, mods or Qt.KeyboardModifier.NoModifier)
    QApplication.processEvents()


def _full_key(app: App) -> None:
    """The key of full screen: F11, or Control+Cmd+F on a Mac, where Qt calls Cmd Ctrl."""
    if shortcuts.is_mac():
        _press(app, Key.Key_F, CTRL | Qt.KeyboardModifier.MetaModifier)
    else:
        _press(app, Key.Key_F11)
    _Slide.wait(app.window)


def _full(app: App) -> bool:
    """Whether full screen is on, the window and what shows in it saying the same."""
    full, window = app.window.full_screen, app.window
    _Slide.wait(window)  # it may have been a click or Escape
    assert full is not None and window.side_rail is not None
    assert window.isFullScreen() == full.on
    assert window.side_rail.isHidden() == full.on
    return full.on


def _graph(app: App) -> tuple[WorkshopScreen, GraphPage, GraphSketcher]:
    rail, workshop = app.window.side_rail, app.window.workshop
    assert rail is not None and workshop is not None
    QTest.mouseClick(rail.button(WORKSHOP), LEFT)
    QTest.mouseClick(workshop.tool_buttons[WorkshopTool.GRAPH_SKETCHER], LEFT)
    QApplication.processEvents()
    page = workshop.graph_page
    assert page is not None
    page.sketcher.focus_start()
    return workshop, page, page.sketcher


def _focus(app: App) -> QWidget:
    focus = app.window.focusWidget()
    assert focus is not None and focus.isVisible()
    return focus


# A note


def test_the_key_fills_the_screen_with_the_note_and_puts_all_back(app: App) -> None:
    app.press_row(LINE)
    reader, size = app.reader, app.window.size()
    row = _focus(app)
    assert reader.sidebar.isVisible() and reader.sidebar.is_open
    _full_key(app)
    assert _full(app)
    assert reader.header.isVisible() and reader.note_view.isVisible()
    assert not reader.sidebar.isVisible()
    assert _focus(app) is row
    _full_key(app)
    assert not _full(app)
    assert reader.sidebar.isVisible() and reader.sidebar.is_open
    # macOS puts back a window as large as its screen a few pixels lower than it was.
    now = app.window.size()
    assert now.width() == size.width() and abs(now.height() - size.height()) <= 4
    assert _focus(app) is row


def test_the_button_enters_and_leaves_and_says_which(app: App) -> None:
    app.press_row(LINE)
    button, row = app.reader.full_button, _focus(app)
    assert button.toolTip() == f"Full screen ({shortcuts.tip_keys(full_screen.NAME)})"
    QTest.mouseClick(button, LEFT)
    assert _full(app)
    assert (
        button.isVisible()
        and button.toolTip() == f"Leave full screen ({shortcuts.tip_keys(full_screen.NAME)})"
    )
    assert button.accessibleName() == full_screen.LEAVE_TEXT
    assert _focus(app) is row
    QTest.mouseClick(button, LEFT)
    assert not _full(app)
    assert button.toolTip() == f"Full screen ({shortcuts.tip_keys(full_screen.NAME)})"
    assert _focus(app) is row


def test_a_maximised_window_is_maximised_again(app: App) -> None:
    app.window.showMaximized()
    app.qtbot.waitUntil(app.window.isMaximized)
    app.press_row(LINE)
    _full_key(app)
    assert _full(app)
    _full_key(app)
    assert not _full(app)
    assert app.window.isMaximized()


@pytest.mark.parametrize("is_open", [True, False])
def test_the_students_sidebar_choice_is_not_changed(app: App, is_open: bool) -> None:
    sidebar = app.reader.sidebar
    if not is_open:
        QTest.mouseClick(sidebar.toggle_button, LEFT)
    kept = app.reader.state.sidebar_open()
    app.press_row(LINE)
    _full_key(app)
    assert app.reader.state.sidebar_open() == kept
    _full_key(app)
    assert sidebar.is_open == is_open and sidebar.isVisible()
    assert app.reader.state.sidebar_open() == kept


def test_the_keyboard_comes_back_to_what_full_screen_hid(app: App) -> None:
    rail = app.window.side_rail
    assert rail is not None
    rail.button(NOTEBOOKS).setFocus(Qt.FocusReason.TabFocusReason)
    _full_key(app)
    app.assert_focus_on_note()
    _full_key(app)
    assert _focus(app) is rail.button(NOTEBOOKS)


def test_a_row_used_in_full_screen_keeps_the_keyboard_after(app: App) -> None:
    rail = app.window.side_rail
    assert rail is not None
    rail.button(NOTEBOOKS).setFocus(Qt.FocusReason.TabFocusReason)
    _full_key(app)
    app.press_row(LINE)
    _full_key(app)
    assert _focus(app) is app.reader.note_view.row(app.ids[LINE])


def test_escape_does_its_usual_job_first_while_editing(app: App) -> None:
    app.press_row(LINE)
    _full_key(app)
    QTest.mouseClick(app.reader.edit_button, LEFT)
    assert _full(app) and app.reader.is_editing()
    view = app.reader.note_view
    app.press_row(LINE)
    _press(app, Key.Key_F2)
    assert view.editor is not None and view.editor.isVisible()
    _press(app, Key.Key_Escape)  # stops typing
    assert _full(app) and view.editing_row is None
    view.select_nodes([app.ids[LINE]])
    _press(app, Key.Key_Escape)  # clears the selection
    assert _full(app) and not view.selected_ids
    row = _focus(app)
    _press(app, Key.Key_Escape)  # nothing left
    assert not _full(app)
    assert app.reader.is_editing() and _focus(app) is row


def test_escape_steps_out_of_focus_mode_first(app: App) -> None:
    app.press_row(LINE)
    _full_key(app)
    QTest.mouseClick(app.reader.hoist_button, LEFT)
    view = app.reader.note_view
    steps = 0
    while view.hoist is not None:
        assert _full(app)
        _press(app, Key.Key_Escape)
        steps += 1
    assert steps and _full(app)
    _press(app, Key.Key_Escape)
    assert not _full(app)


def test_escape_empties_the_search_box_first_and_closes_a_menu(app: App) -> None:
    _full_key(app)
    app.reader.search.setFocus()
    QTest.keyClicks(app.reader.search, "memory")
    _press(app, Key.Key_Escape)
    assert _full(app) and not app.reader.search.text()
    menu = app.menu()
    QTest.keyClick(menu, Key.Key_Escape)
    app.settle()
    assert _full(app)
    _press(app, Key.Key_Escape)
    assert not _full(app)


def test_escape_held_down_does_not_leave(app: App) -> None:
    app.press_row(LINE)
    _full_key(app)
    none = Qt.KeyboardModifier.NoModifier
    held = QKeyEvent(QEvent.Type.KeyPress, Key.Key_Escape, none, "", True)
    QApplication.sendEvent(_focus(app), held)
    assert _full(app)


def test_the_views_and_editing_stay_in_full_screen(app: App) -> None:
    app.press_row(LINE)
    _full_key(app)
    for mode in (PdfMode.SPLIT, PdfMode.PDF, PdfMode.NOTES):
        QTest.mouseClick(app.reader.mode_buttons[mode], LEFT)
        assert _full(app) and app.reader.pdf.effective_pdf_mode() is mode
        assert not app.reader.sidebar.isVisible()
    QTest.mouseClick(app.reader.edit_button, LEFT)
    assert _full(app) and app.reader.edit_bar.isVisible()
    QTest.mouseClick(app.reader.edit_button, LEFT)
    assert _full(app) and not app.reader.is_editing()


def test_the_next_note_opens_in_full_screen(app: App) -> None:
    other = app.repo.create_note(app.book, "Second").id
    app.repo.add_node(other, NodeType.CHAPTER, "Second")
    app.window.open_notebook(app.book, app.ids["note"])
    app.press_row(LINE)
    _full_key(app)
    _press(app, Key.Key_PageDown, CTRL)
    assert app.reader.note_id == other and _full(app)
    app.assert_focus_on_note()


def test_another_screen_ends_it_and_coming_back_does_not_start_it(app: App) -> None:
    app.press_row(LINE)
    _full_key(app)
    _press(app, Key.Key_Comma, CTRL)
    assert app.window.settings_shown() and not _full(app)
    assert app.reader.sidebar.isVisibleTo(app.reader)
    _press(app, Key.Key_Comma, CTRL)
    assert app.window.current_page() is app.reader and not _full(app)


def test_the_key_does_nothing_on_home(app: App) -> None:
    app.window.show_notebooks()
    _full_key(app)
    assert not _full(app)


def test_rename_and_outline_bring_the_sidebar_back(app: App) -> None:
    app.press_row(LINE)
    _full_key(app)
    _press(app, Key.Key_O, CTRL | Qt.KeyboardModifier.ShiftModifier)
    assert not _full(app)
    assert app.reader.outline.isAncestorOf(_focus(app))
    app.press_row(LINE)
    _full_key(app)
    _press(app, Key.Key_F2)
    assert not _full(app)
    assert app.reader.sidebar.isAncestorOf(_focus(app))


def test_with_no_room_the_button_is_in_the_menu(app: App) -> None:
    app.repo.update_notebook(app.book, name=LONG_NAME)
    app.window.open_notebook(app.book, app.ids["note"])
    app.wide(960)
    assert app.reader.header.crowded_out(app.reader.full_button)
    app.press_row(LINE)
    app.choose(app.reader.full_action)
    assert _full(app)
    app.assert_focus_on_note()


def test_the_systems_own_full_screen_does_the_same(app: App) -> None:
    """The green button on macOS changes the window's state, not ours."""
    app.press_row(LINE)
    app.window.setWindowState(app.window.windowState() | Qt.WindowState.WindowFullScreen)
    assert _full(app) and not app.reader.sidebar.isVisible()
    app.window.setWindowState(app.window.windowState() & ~Qt.WindowState.WindowFullScreen)
    assert not _full(app) and app.reader.sidebar.isVisible()


def test_a_window_already_full_stays_full_after(app: App) -> None:
    window, full = app.window, app.window.full_screen
    assert full is not None
    window.show_notebooks()
    window.setWindowState(window.windowState() | Qt.WindowState.WindowFullScreen)
    assert not full.on
    window.open_notebook(app.book, app.ids["note"])
    _full_key(app)
    assert full.on
    _full_key(app)
    assert not full.on and window.isFullScreen()


def test_the_mac_has_its_own_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shortcuts, "is_mac", lambda: True)
    assert shortcuts.keys(full_screen.NAME) == ("Meta+Ctrl+F",)
    assert shortcuts.tip_keys(full_screen.NAME) == "⌃⌘F"


# The graph sketcher


def test_the_key_and_the_button_fill_the_screen_with_the_graph(app: App) -> None:
    workshop, page, sketcher = _graph(app)
    line, size = _focus(app), app.window.size()
    _full_key(app)
    assert _full(app)
    assert sketcher.panel.isVisible() and sketcher.plane.isVisible()
    assert not workshop.tool_switch.isVisible() and not page.bar.isVisible()
    assert not workshop.insert_button.isVisible()
    assert _focus(app) is line
    QTest.mouseClick(page.full_button, LEFT)
    QApplication.processEvents()
    assert not _full(app)
    assert workshop.tool_switch.isVisible() and page.bar.isVisible()
    assert app.window.size() == size and _focus(app) is line
    QTest.mouseClick(page.full_button, LEFT)
    assert _full(app)
    _press(app, Key.Key_Escape)
    assert not _full(app) and _focus(app) is line


def test_the_other_workshop_tools_have_no_full_screen(app: App) -> None:
    workshop, _, _ = _graph(app)
    QTest.mouseClick(workshop.tool_buttons[WorkshopTool.FLASHCARDS], LEFT)
    _full_key(app)
    assert not _full(app)


def test_the_lines_fold_away_and_come_back(app: App) -> None:
    _, _, sketcher = _graph(app)
    fold, plane = sketcher.fold_button, sketcher.plane
    line = _focus(app)
    assert not fold.isVisible()
    _full_key(app)
    assert fold.isVisible() and fold.toolTip() == HIDE_LINES
    wide = plane.width()
    QTest.mouseClick(fold, LEFT)
    QApplication.processEvents()
    assert not sketcher.panel.isVisible() and plane.width() > wide
    assert _focus(app) is plane and fold.toolTip() == SHOW_LINES
    QTest.mouseClick(fold, LEFT)
    assert sketcher.panel.isVisible() and _focus(app) is line


def test_leaving_with_the_lines_folded_brings_them_back(app: App) -> None:
    _, _, sketcher = _graph(app)
    line = _focus(app)
    _full_key(app)
    QTest.mouseClick(sketcher.fold_button, LEFT)
    _press(app, Key.Key_Escape)
    assert not _full(app)
    assert sketcher.panel.isVisible() and not sketcher.fold_button.isVisible()
    assert _focus(app) is line


def test_undo_redo_and_save_by_key_with_the_lines_folded(app: App) -> None:
    _, _, sketcher = _graph(app)
    QTest.keyClicks(_focus(app), "y=x")
    typed = sketcher.graph
    _full_key(app)
    QTest.mouseClick(sketcher.fold_button, LEFT)
    _press(app, Key.Key_Z, CTRL)
    assert sketcher.graph != typed and _focus(app) is sketcher.plane
    _press(app, Key.Key_Y, CTRL)
    assert sketcher.graph == typed and _focus(app) is sketcher.plane
    _press(app, Key.Key_S, CTRL)
    assert popup_open(app.window)
    _full_key(app)  # the pop-up is answered first
    assert _full(app)
    _press(app, Key.Key_Return)
    app.qtbot.waitUntil(lambda: not popup_open(app.window))
    assert [g.graph for g in app.repo.list_saved_graphs()] == [typed.to_json()]
    app.qtbot.waitUntil(lambda: app.window.focusWidget() is sketcher.plane)
    assert _full(app)


def test_escape_closes_a_pop_up_of_the_graph_first(app: App) -> None:
    _, page, sketcher = _graph(app)
    sketcher.show_sketch(Sketch(Graph((GraphLine("y = x"),))))
    _full_key(app)
    page.save_as()
    assert popup_open(app.window)
    _press(app, Key.Key_Escape)
    app.qtbot.waitUntil(lambda: not popup_open(app.window))
    assert _full(app)
    app.qtbot.waitUntil(lambda: sketcher.isAncestorOf(_focus(app)))
    _press(app, Key.Key_Escape)
    assert not _full(app)


def test_the_y_label_keeps_clear_of_the_fold_button(app: App) -> None:
    """With the y-axis at the left side, its label stands beside the button."""
    _, _, sketcher = _graph(app)
    view = View(-0.1, 20, -5, 5)
    sketcher.show_sketch(Sketch(Graph((GraphLine("y = 1"),), view=view)))
    _full_key(app)
    plane, fold = sketcher.plane, sketcher.fold_button
    shown = plane.grab().toImage()
    ratio = shown.devicePixelRatio()
    ink = 0
    for x in range(fold.x() + fold.width() + 6, fold.x() + fold.width() + 40):
        for y in range(8, 32):
            at = QPoint(round(x * ratio), round(y * ratio))
            ink += shown.pixelColor(at).lightness() > 170
    assert ink > 5

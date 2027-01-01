"""Charts in a note (task 9.21), with real keys and clicks: made from + Insert, from a row's
menu and from a table, changed, undone, copied, cancelled, and put on a concept map. The focus
is checked after every action (CLAUDE.md)."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtGui import QContextMenuEvent, QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.chart import Chart, ChartKind
from notes_helper.core.model import NodeType
from notes_helper.core.table import Table
from notes_helper.db import Repository, connect
from notes_helper.ui.chart.cells import ChartCell
from notes_helper.ui.chart.popup import FIX_FIRST, NO_PIE, NOTHING_TYPED, ChartPopup
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.overlay import ConfirmPopup, PopupOverlay
from notes_helper.ui.reader.graph_row import GraphRow
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.theme import DARK

LEFT = Qt.MouseButton.LeftButton
NONE = Qt.KeyboardModifier.NoModifier
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
Key = Qt.Key
SCORES = Table((("Class", "Before", "After"), ("9A", "58", "71"), ("9B", "64", "69")))
BARS = Chart(ChartKind.BAR, SCORES)


def focused() -> QWidget:
    widget = QApplication.focusWidget()
    assert widget is not None
    return widget


def press(key: Qt.Key, mods: Qt.KeyboardModifier = NONE) -> None:
    QTest.keyClick(focused(), key, mods)


def type_in(text: str) -> None:
    QTest.keyClicks(focused(), text)


def click(widget: QWidget) -> None:
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, LEFT)


def at() -> tuple[int, int]:
    """The cell the keyboard is in."""
    cell = focused()
    assert isinstance(cell, ChartCell)
    return cell.place


def choose(name: str, open_menu: Callable[[], object]) -> None:
    """Pick the entry called ``name`` in the menu that ``open_menu`` shows, with Enter."""
    found: list[bool] = []

    def pick() -> None:
        menu = QApplication.activePopupWidget()
        assert isinstance(menu, QMenu)
        action = next((a for a in menu.actions() if a.objectName() == name), None)
        found.append(action is not None and action.isEnabled())
        if action is None:
            menu.close()
            return
        menu.setActiveAction(action)
        QTest.keyClick(menu, Key.Key_Return)

    QTimer.singleShot(100, pick)
    open_menu()
    assert found == [True]


class App:
    def __init__(self, qtbot: QtBot, folder: Path) -> None:
        self.qtbot = qtbot
        self.repo = Repository(connect(folder / "library.db"))
        book = self.repo.create_notebook("Statistics")
        self.note = self.repo.create_note(book.id, "Scores").id
        self.first = self.repo.add_node(self.note, NodeType.LINE, "First").id
        self.table = self.repo.add_node(self.note, NodeType.TABLE, SCORES.to_json()).id
        self.last = self.repo.add_node(self.note, NodeType.LINE, "Last").id
        settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        self.window = MainWindow(
            ImportScreen(self.repo, folder / "library.db", folder),
            notebooks_screen=NotebooksScreen(self.repo, folder, settings=settings),
        )
        qtbot.addWidget(self.window)
        self.window.resize(1280, 800)
        self.window.show()
        qtbot.waitExposed(self.window)
        self.window.activateWindow()
        qtbot.waitUntil(self.window.isActiveWindow)
        self.window.open_notebook(book.id, self.note)
        assert self.reader.enter_edit_mode()

    @property
    def reader(self) -> ReaderScreen:
        assert self.window.reader is not None
        return self.window.reader

    def row(self, node_id: int) -> NodeRow:
        row = self.reader.note_view.row(node_id)
        assert row is not None
        return row

    def on_row(self, node_id: int) -> None:
        row = self.row(node_id)
        QTest.mouseClick(row, LEFT, NONE, row.outline_rect().center().toPoint())

    def from_menu(self, node_id: int, name: str) -> None:
        row = self.row(node_id)
        menu = self.reader.note_view.menus.row_menu(row)
        choose(name, lambda: menu.exec(row.mapToGlobal(QPoint(40, 10))))

    def popup(self) -> ChartPopup:
        self.qtbot.waitUntil(lambda: bool(self.window.findChildren(PopupOverlay)))
        popup = self.window.findChildren(PopupOverlay)[-1].popup
        assert isinstance(popup, ChartPopup)
        return popup

    def closed(self) -> None:
        self.qtbot.waitUntil(lambda: not self.window.findChildren(PopupOverlay))

    def new(self) -> ChartPopup:
        self.on_row(self.first)
        self.from_menu(self.first, "insertChart")
        return self.popup()

    def insert(self) -> GraphRow:
        """``BARS`` after the table, made with its menu."""
        self.on_row(self.table)
        self.from_menu(self.table, "makeChart")
        click(self.popup().done_button)
        self.closed()
        return self.on_chart()

    def on_chart(self) -> GraphRow:
        """The focus is on a chart's row, and only that row is selected."""
        row = focused()
        assert isinstance(row, GraphRow) and row.is_chart
        assert self.reader.note_view.selected_ids == (row.node_id,)
        return row

    def kinds(self) -> list[str]:
        """The note as shown."""
        assert self.reader.editor is not None
        return ["chart" if n.graph else n.type.value for n in self.reader.editor.tree.walk()]


@pytest.fixture
def app(qtbot: QtBot, qapp: QApplication, tmp_path: Path) -> Iterator[App]:
    apply_theme(qapp, DARK)
    yield App(qtbot, tmp_path)
    qapp.setStyleSheet("")


# Making one


def test_a_new_one_from_the_insert_menu_by_keyboard(app: App) -> None:
    app.on_row(app.first)
    bar = app.reader.toolbar
    assert bar is not None
    click(bar.insert_button)
    app.qtbot.waitUntil(bar.chart_item.isVisible)
    click(bar.chart_item)
    popup = app.popup()
    assert at() == (1, 0) and popup.view.message() == NOTHING_TYPED
    assert not popup.done_button.isEnabled() and popup.done_button.toolTip() == NOTHING_TYPED
    type_in("4")
    press(Key.Key_Tab)
    assert at() == (1, 1)
    type_in("8")
    press(Key.Key_Return)
    assert at() == (2, 1)
    type_in("21")
    press(Key.Key_Tab, SHIFT)
    type_in("5")
    press(Key.Key_Up)
    press(Key.Key_Up)
    assert at() == (0, 0)
    type_in("pH")
    press(Key.Key_Tab)
    type_in("Rate")
    assert popup.view.message() == ""
    assert popup.view.accessibleName() == "Bar chart of Rate, by pH: 4, 8; 5, 21"
    popup.done_button.setFocus()
    press(Key.Key_Space)
    app.closed()
    made = app.on_chart().chart
    assert made is not None and made.table.rows[:3] == (("pH", "Rate"), ("4", "8"), ("5", "21"))
    assert app.kinds() == ["line", "chart", "table", "line"]
    press(Key.Key_Z, CTRL)  # one step
    assert app.kinds() == ["line", "table", "line"] and app.reader.isAncestorOf(focused())


def test_from_a_table_it_goes_after_it_with_a_copy_of_its_numbers(app: App) -> None:
    app.on_row(app.table)
    app.from_menu(app.table, "makeChart")
    popup = app.popup()
    assert popup.chart == BARS and popup.done_button.text() == "Insert"
    assert not popup.message_row.isVisible()
    click(popup.done_button)
    app.closed()
    assert app.on_chart().chart == BARS
    assert app.kinds() == ["line", "table", "chart", "line"]
    editor = app.reader.editor
    assert editor is not None and editor.tree[app.table].content == SCORES.to_json()


def test_cancelled_from_a_table_typing_in_it_goes_on(app: App) -> None:
    app.on_row(app.table)
    app.from_menu(app.table, "makeChart")
    app.popup()
    press(Key.Key_Escape)
    app.closed()
    assert app.row(app.table).isAncestorOf(focused()) or focused() is app.row(app.table)
    assert "chart" not in app.kinds()


# In the pop-up


def test_wrong_numbers_are_said_and_insert_waits(app: App) -> None:
    popup = app.new()
    type_in("Jan")
    press(Key.Key_Tab)
    type_in("none")
    cell = popup.cells.cell(1, 1)
    assert popup.message_row.isVisible() and cell.property("wrong")
    assert popup.message_label.text().startswith("“none” in Jan is not a number.")
    assert cell.accessibleDescription() == popup.message_label.text()
    assert not popup.done_button.isEnabled() and popup.done_button.toolTip() == FIX_FIRST
    cell.selectAll()
    type_in("-5")
    assert not popup.message_row.isVisible() and not cell.property("wrong")
    assert popup.done_button.isEnabled() and at() == (1, 1)
    click(popup.kind_buttons[ChartKind.PIE])
    assert "A pie cannot show a value below 0" in popup.message_label.text()
    assert popup.view.message() == NO_PIE and not popup.done_button.isEnabled()
    click(popup.kind_buttons[ChartKind.LINE])
    assert popup.done_button.isEnabled()


def test_rows_and_columns_by_button_key_and_menu(app: App) -> None:
    app.insert()
    press(Key.Key_Return)
    popup = app.popup()
    assert at() == (1, 1)
    press(Key.Key_Down)
    press(Key.Key_Return)  # in the last row: a new one
    assert at() == (3, 1) and popup.chart.row_count == 4
    press(Key.Key_Return)  # which is empty: not one more
    assert at() == (3, 1) and popup.chart.row_count == 4
    click(popup.column_button)
    assert at() == (0, 3) and popup.chart.column_count == 4
    click(popup.row_button)
    assert at() == (4, 0)
    choose("deleteRow", lambda: click(popup.delete_button))
    assert at() == (3, 0) and popup.chart.row_count == 4
    click(popup.cells.cell(1, 1))

    def menu() -> None:
        cell = focused()
        middle = cell.rect().center()
        event = QContextMenuEvent(
            QContextMenuEvent.Reason.Keyboard, middle, cell.mapToGlobal(middle)
        )
        QApplication.sendEvent(cell, event)

    choose("deleteColumn", menu)
    assert at() == (1, 1) and popup.chart.table.rows[0] == ("Class", "After", "")
    choose("rowAbove", menu)
    assert at() == (1, 1) and popup.chart.table.rows[1] == ("", "", "")
    assert popup.chart.table.rows[2][:2] == ("9A", "71")
    order = [cell for row in popup.cells.rows for cell in row]
    order[0].setFocus()
    for cell in order[1:]:  # Tab goes through them as they stand
        press(Key.Key_Tab)
        assert focused() is cell


def test_undo_in_the_pop_up_goes_back_to_the_cell(app: App) -> None:
    app.insert()
    press(Key.Key_Return)
    popup = app.popup()
    type_in("99")
    press(Key.Key_Tab)
    type_in("1")
    click(popup.kind_buttons[ChartKind.LINE])
    press(Key.Key_Z, CTRL)  # from the switch: the kind
    assert popup.chart.kind is ChartKind.BAR
    press(Key.Key_Z, CTRL)
    assert at() == (1, 2) and focused().property("text") == "71"
    press(Key.Key_Z, CTRL)
    assert at() == (1, 1) and popup.chart == BARS and not popup.undo_button.isEnabled()
    press(Key.Key_Y, CTRL)
    assert popup.chart.table.cell(1, 1) == "99"
    click(popup.undo_button)
    assert popup.chart == BARS and at() == (1, 1)
    # None of that was the note's undo.
    press(Key.Key_Escape)
    app.closed()
    assert app.on_chart().chart == BARS and app.kinds().count("chart") == 1


def test_a_pie_and_its_column(app: App) -> None:
    app.insert()
    press(Key.Key_Return)
    popup = app.popup()
    assert not popup.slices_row.isVisible()
    click(popup.kind_buttons[ChartKind.PIE])
    assert popup.slices_row.isVisible() and popup.cells.cell(1, 2).property("unused")
    popup.slices_box.setFocus()
    press(Key.Key_Down)
    assert popup.chart.slices == 2 and popup.slices_box.currentText() == "After"
    assert popup.cells.cell(1, 1).property("unused")
    click(popup.done_button)
    app.closed()
    pie = app.on_chart().chart
    assert pie == Chart(ChartKind.PIE, SCORES, 2)


def test_an_input_method_types_in_a_cell(app: App) -> None:
    popup = app.new()
    event = QInputMethodEvent()
    event.setCommitString("月份")
    QApplication.sendEvent(focused(), event)
    assert popup.chart.table.cell(1, 0) == "月份" and at() == (1, 0)


# In the note


@pytest.mark.parametrize("how", ["enter", "double-click", "menu"])
def test_it_opens_again_and_update_is_one_step(app: App, how: str) -> None:
    row = app.insert()
    if how == "enter":
        press(Key.Key_Return)
    elif how == "double-click":
        QTest.mouseDClick(row, LEFT, NONE, row.drawing_rect().center().toPoint())
    else:
        app.from_menu(row.node_id, "editChart")
    popup = app.popup()
    assert popup.chart == BARS and popup.done_button.text() == "Update"
    type_in("12")
    press(Key.Key_Tab)
    type_in("13")
    click(popup.done_button)
    app.closed()
    changed = app.on_chart().chart
    assert changed is not None and changed.table.rows[1] == ("9A", "12", "13")
    press(Key.Key_Z, CTRL)
    assert app.on_chart().chart == BARS
    press(Key.Key_Y, CTRL)
    assert app.on_chart().chart == changed


@pytest.mark.parametrize("how", ["escape", "cancel", "close"])
def test_cancel_changes_nothing(app: App, how: str) -> None:
    app.insert()
    press(Key.Key_Return)
    popup = app.popup()
    type_in("5")
    overlay = app.window.findChildren(PopupOverlay)[-1]
    QTest.mouseClick(overlay, LEFT, NONE, QPoint(5, overlay.height() - 5))
    assert app.popup() is popup and not popup.finished  # a click beside it loses nothing
    if how == "escape":
        press(Key.Key_Escape)
    else:
        click(popup.cancel_button if how == "cancel" else popup.close_button)
    app.closed()
    assert app.on_chart().chart == BARS


def test_its_caption_and_what_is_said(app: App) -> None:
    app.insert()
    press(Key.Key_F2)
    type_in("Better after")
    press(Key.Key_Escape)
    row = app.on_chart()
    assert "Better after" in row.accessibleName() and "9A, 58 and 71" in row.accessibleName()
    names = [a.objectName() for a in app.reader.note_view.menus.row_menu(row).actions()]
    assert "editChart" in names and "editGraph" not in names and "saveGraph" not in names


def test_copy_paste_delete_and_save(app: App) -> None:
    app.insert()
    press(Key.Key_C, CTRL)
    press(Key.Key_V, CTRL)
    assert app.kinds().count("chart") == 2 and app.on_chart().chart == BARS
    question = app.reader.tools.drop_blocks()
    assert isinstance(question, ConfirmPopup)
    click(question.confirm_button)
    app.closed()
    assert app.kinds().count("chart") == 1 and app.reader.isAncestorOf(focused())
    app.reader.save_edits()
    nodes = [i.node for top in app.repo.load_tree(app.note) for i in top.walk()]
    assert [n.graph for n in nodes if n.graph] == [BARS.to_json()]
    row = next(r for r in app.reader.note_view.rows() if isinstance(r, GraphRow))
    row.setFocus()
    press(Key.Key_Return)  # reading: it does not open
    assert not app.window.findChildren(PopupOverlay)
    menu = app.reader.note_view.menus.row_menu(row)
    assert "editChart" not in [a.objectName() for a in menu.actions()]

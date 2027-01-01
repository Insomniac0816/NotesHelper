"""Graphs in the whole app (task 8.10), with real keys and clicks: the Workshop's plane,
Saved graphs, a graph put into a note, changed there, undone, saved and cancelled. The
focus is checked after every action (CLAUDE.md)."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMenu, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.graph import Graph, GraphLine, View
from notes_helper.core.history import SetGraph
from notes_helper.core.model import NodeType
from notes_helper.core.settings_defs import WorkshopTool
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui.graph.popup import GraphPopup
from notes_helper.ui.graph.saved import GraphCard, SavedGraphsPopup, SaveGraphPopup
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.overlay import Popup, PopupOverlay
from notes_helper.ui.reader.graph_row import GraphRow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.side_rail import WORKSHOP
from notes_helper.ui.theme import DARK
from notes_helper.ui.workshop.graph_page import EDITED_TEXT, GraphPage
from notes_helper.ui.workshop.screen import NO_NOTE_TIP, WorkshopScreen

LEFT = Qt.MouseButton.LeftButton
NONE = Qt.KeyboardModifier.NoModifier
CTRL = Qt.KeyboardModifier.ControlModifier
Key = Qt.Key
PARABOLA = Graph((GraphLine("y = x^2"),))
WAVE = Graph((GraphLine("y = sin(x)", "green"),), View(-4, 4, -3, 3))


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


class App:
    def __init__(self, qtbot: QtBot, folder: Path) -> None:
        self.qtbot = qtbot
        self.folder = folder
        self.repo = Repository(connect(folder / "library.db"))
        book = self.repo.create_notebook("Calculus")
        self.book = book.id
        self.note = self.repo.create_note(book.id, "Inverse functions").id
        top = self.repo.add_node(self.note, NodeType.CHAPTER, "Inverse functions")
        self.lines = [
            self.repo.add_node(self.note, NodeType.LINE, text, parent_id=top.id).id
            for text in ("A reflection", "It swaps x and y", "One-to-one only")
        ]
        self.window = self.open_window()

    def open_window(self) -> MainWindow:
        settings = QSettings(str(self.folder / "settings.ini"), QSettings.Format.IniFormat)
        path = self.folder / "library.db"
        window = MainWindow(
            ImportScreen(self.repo, path, self.folder),
            notebooks_screen=NotebooksScreen(self.repo, self.folder, settings=settings),
        )
        self.qtbot.addWidget(window)
        window.resize(1280, 800)
        window.show()
        self.qtbot.waitExposed(window)
        window.activateWindow()
        self.qtbot.waitUntil(window.isActiveWindow)
        return window

    # Where we are

    @property
    def reader(self) -> ReaderScreen:
        assert self.window.reader is not None
        assert self.window.current_page() is self.window.reader
        return self.window.reader

    @property
    def shop(self) -> WorkshopScreen:
        page = self.window.current_page()
        assert isinstance(page, WorkshopScreen)
        return page

    @property
    def page(self) -> GraphPage:
        assert self.shop.graph_page is not None and self.shop.graph_page.isVisible()
        return self.shop.graph_page

    def popup(self) -> Popup:
        """The one on top, which a menu or a row opens a moment later."""
        self.qtbot.waitUntil(lambda: bool(self.window.findChildren(PopupOverlay)))
        return self.window.findChildren(PopupOverlay)[-1].popup

    def graph_popup(self) -> GraphPopup:
        popup = self.popup()
        assert isinstance(popup, GraphPopup)
        return popup

    def saved_popup(self) -> SavedGraphsPopup:
        popup = self.popup()
        assert isinstance(popup, SavedGraphsPopup)
        return popup

    def closed(self) -> None:
        self.qtbot.waitUntil(lambda: not self.window.findChildren(PopupOverlay))

    # Going there

    def open_note(self, line: int = 0) -> None:
        """The note, with row ``line`` in use."""
        self.window.open_notebook(self.book, self.note)
        row = self.reader.note_view.row(self.lines[line])
        assert row is not None
        QTest.mouseClick(row, LEFT, NONE, row.outline_rect().center().toPoint())

    def open_sketcher(self) -> GraphPage:
        rail = self.window.side_rail
        assert rail is not None
        click(rail.button(WORKSHOP))
        click(self.shop.tool_buttons[WorkshopTool.GRAPH_SKETCHER])
        return self.page

    def to_lines(self) -> GraphPage:
        """The keyboard in the first line of the Workshop's graph."""
        QTest.mouseClick(self.page.sketcher.lines.rows[0].field, LEFT)
        return self.page

    def insert(self, graph: Graph = PARABOLA) -> GraphRow:
        """``graph`` in the note, after "A reflection", in edit mode."""
        self.open_note()
        assert self.reader.drawings.insert_graph(graph)
        return self.on_graph()

    def on_graph(self) -> GraphRow:
        """The focus is on a graph's row, and only that row is selected."""
        row = focused()
        assert isinstance(row, GraphRow)
        assert self.reader.note_view.selected_ids == (row.node_id,)
        return row

    def rows(self) -> list[tuple[str, str]]:
        """The note as shown: (type, text) of every row."""
        editor = self.reader.editor
        if editor is None:
            forest = self.repo.load_tree(self.note)
            nodes = [item.node for top in forest for item in top.walk()]
        else:
            nodes = list(editor.tree.walk())
        return [("graph" if n.graph else n.type.value, n.content) for n in nodes]

    def stored(self) -> list[Graph]:
        nodes = [i.node for top in self.repo.load_tree(self.note) for i in top.walk()]
        return [Graph.from_json(n.graph) for n in nodes if n.graph]


@pytest.fixture
def app(qtbot: QtBot, qapp: QApplication, tmp_path: Path) -> Iterator[App]:
    apply_theme(qapp, DARK)
    yield App(qtbot, tmp_path)
    qapp.setStyleSheet("")


# The Workshop's plane


def test_the_plane_is_there_again_after_a_restart(app: App) -> None:
    app.open_note()
    app.open_sketcher()
    app.to_lines()
    type_in("y = x^2")
    press(Key.Key_Return)
    type_in("y = 2x")
    app.window.close()  # at once: before the timer has written it down
    window = app.window = app.open_window()
    rail = window.side_rail
    assert rail is not None
    click(rail.button(WORKSHOP))
    assert [line.text for line in app.page.sketcher.graph.lines] == ["y = x^2", "y = 2x"]


def test_save_names_it_once_then_keeps_it_up_to_date(app: App) -> None:
    app.open_note()
    page = app.open_sketcher()
    assert not page.save_button.isEnabled() and page.save_button.toolTip()
    app.to_lines()
    type_in("y = x^2")
    click(page.save_button)
    popup = app.popup()
    assert isinstance(popup, SaveGraphPopup) and popup.name_edit.selectedText() == "y = x^2"
    type_in("Parabola")
    press(Key.Key_Return)
    app.closed()
    assert page.name_label.full_text() == "Parabola" and not page.save_button.isEnabled()
    assert page.sketcher.isAncestorOf(focused())  # Save is greyed out: not on nothing
    app.to_lines()
    type_in(" + 1")
    assert page.status_label.text() == EDITED_TEXT
    press(Key.Key_S, CTRL)  # no name asked for again
    assert not app.window.findChildren(PopupOverlay)
    (saved,) = app.repo.list_saved_graphs()
    assert saved.name == "Parabola" and "+ 1" in saved.graph
    assert not page.status_label.isVisible() and page.sketcher.isAncestorOf(focused())


def test_a_line_with_an_error_is_saved_but_broken_latex_is_not(app: App) -> None:
    app.open_note()
    page = app.open_sketcher()
    app.to_lines()
    type_in("y = x")
    click(page.sketcher.latex_button)
    box = page.sketcher.latex.box
    box.go_to_line(1)
    type_in("hello ")
    assert page.sketcher.problem()
    assert not page.save_button.isEnabled() and not app.shop.insert_button.isEnabled()
    press(Key.Key_S, CTRL)
    assert app.repo.list_saved_graphs() == [] and focused() is box


def _three(app: App) -> None:
    for name, graph in (("Wave", WAVE), ("Parabola", PARABOLA), ("Line", WAVE)):
        app.repo.add_saved_graph(name, graph.to_json())
    app.repo._conn.execute(
        "UPDATE saved_graphs SET updated_at = '2026-01-0' || (4 - id) || 'T10:00:00Z'"
    )


def test_saved_graphs_by_keyboard(app: App) -> None:
    _three(app)
    app.open_note()
    page = app.open_sketcher()
    app.to_lines()
    type_in("y = 7")
    click(page.saved_button)
    popup = app.saved_popup()
    assert [card.saved.name for card in popup.cards] == ["Wave", "Parabola", "Line"]
    card = focused()
    assert isinstance(card, GraphCard) and card.saved.name == "Wave"
    press(Key.Key_Right)
    now = popup.chosen()
    assert now is not None and now.saved.name == "Parabola" and focused() is now
    # Delete acts at once; the next one is chosen, and Ctrl+Z brings it back.
    press(Key.Key_Delete)
    now = popup.chosen()
    assert now is not None and now.saved.name == "Line" and focused() is now
    assert popup.undo_button.isVisible() and len(app.repo.list_saved_graphs()) == 2
    press(Key.Key_Z, CTRL)
    now = popup.chosen()
    assert now is not None and now.saved.name == "Parabola" and focused() is now
    assert not popup.undo_button.isVisible() and len(app.repo.list_saved_graphs()) == 3
    press(Key.Key_F2)
    type_in("Bowl")
    press(Key.Key_Return)
    app.qtbot.waitUntil(lambda: len(app.window.findChildren(PopupOverlay)) == 1)
    now = popup.chosen()
    assert now is not None and now.saved.name == "Bowl"
    app.qtbot.waitUntil(lambda: popup.isAncestorOf(focused()))
    now.setFocus()
    press(Key.Key_Return)
    app.closed()
    assert page.name == "Bowl" and page.sketcher.graph == PARABOLA
    assert page.sketcher.isAncestorOf(focused())
    # Nothing was asked: undo brings back the plane as it was.
    press(Key.Key_Z, CTRL)
    assert [line.text for line in page.sketcher.graph.lines] == ["y = 7"]
    assert page.name != "Bowl"


def test_the_arrows_go_through_the_rows_of_graphs(app: App) -> None:
    for n in range(8):  # three across, two in the last row
        app.repo.add_saved_graph(f"{8 - n}", PARABOLA.to_json())
    app.open_note()
    click(app.open_sketcher().saved_button)
    popup = app.saved_popup()

    def at() -> int:
        card = focused()
        assert isinstance(card, GraphCard) and card is popup.chosen()
        return popup.cards.index(card)

    went = []
    for key in (Key.Key_Down, Key.Key_Right, Key.Key_Right, Key.Key_Down, Key.Key_Down):
        press(key)
        went.append(at())
    assert went == [3, 4, 5, 7, 7]
    press(Key.Key_Home)
    assert at() == 0
    press(Key.Key_Left)
    assert at() == 0
    press(Key.Key_End)
    press(Key.Key_Up)
    assert at() == 4


def test_search_in_saved_graphs(app: App) -> None:
    _three(app)
    app.open_note()
    click(app.open_sketcher().saved_button)
    popup = app.saved_popup()
    click(popup.search)
    type_in("PARA")
    assert [card.saved.name for card in popup.cards] == ["Parabola"]
    type_in("zz")
    assert popup.cards == [] and popup.empty_label.isVisible()
    assert not popup.open_button.isEnabled() and focused() is popup.search
    popup.search.clear()
    press(Key.Key_Down)
    assert isinstance(focused(), GraphCard)
    press(Key.Key_Escape)
    app.closed()
    assert app.page.isAncestorOf(focused()) or focused() is app.page.saved_button


def test_deleting_the_open_graph_keeps_the_plane(app: App) -> None:
    app.repo.add_saved_graph("Parabola", PARABOLA.to_json())
    app.open_note()
    page = app.open_sketcher()
    click(page.saved_button)
    QTest.mouseDClick(app.saved_popup().cards[0], LEFT)
    app.closed()
    assert page.name == "Parabola"
    click(page.saved_button)
    click(app.saved_popup().delete_button)
    assert app.saved_popup().isAncestorOf(focused())
    press(Key.Key_Escape)
    app.closed()
    assert page.sketcher.graph == PARABOLA and page.name != "Parabola"
    assert page.save_button.isEnabled()  # it can be saved again


# Into the note


def test_insert_from_the_workshop_goes_after_the_row_left(app: App) -> None:
    app.open_note(1)
    app.open_sketcher()
    app.to_lines()
    type_in("y = x^2")
    click(app.shop.insert_button)
    row = app.on_graph()
    assert row.graph.lines[0].text == "y = x^2"
    assert app.reader.editor is not None  # reading before: edit mode starts
    texts = [text for _, text in app.rows()]
    assert texts == ["Inverse functions", "A reflection", "It swaps x and y", "", "One-to-one only"]
    press(Key.Key_Z, CTRL)  # one step
    assert "graph" not in [kind for kind, _ in app.rows()]
    assert app.reader.isAncestorOf(focused())


def test_insert_from_saved_graphs(app: App) -> None:
    _three(app)
    app.open_note()
    app.open_sketcher()
    click(app.page.saved_button)
    press(Key.Key_Right)
    click(app.saved_popup().insert_button)
    assert app.on_graph().graph == PARABOLA
    # The note has its own copy: the saved one can go.
    for saved in app.repo.list_saved_graphs():
        app.repo.delete_saved_graph(saved.id)
    assert app.on_graph().graph == PARABOLA


def test_from_home_there_is_no_note_to_insert_into(app: App) -> None:
    app.repo.add_saved_graph("Parabola", PARABOLA.to_json())
    app.open_sketcher()
    app.to_lines()
    type_in("y = x")
    assert not app.shop.insert_button.isEnabled()
    assert app.shop.insert_button.toolTip() == NO_NOTE_TIP
    click(app.page.saved_button)
    assert not app.saved_popup().insert_button.isEnabled()


# In the note


def test_a_new_graph_from_the_insert_menu(app: App) -> None:
    app.open_note()
    assert app.reader.enter_edit_mode()
    bar = app.reader.toolbar
    assert bar is not None
    row = app.reader.note_view.row(app.lines[0])
    assert row is not None
    QTest.mouseClick(row, LEFT, NONE, row.outline_rect().center().toPoint())
    click(bar.insert_button)
    app.qtbot.waitUntil(bar.graph_item.isVisible)
    click(bar.graph_item)
    popup = app.graph_popup()
    assert not popup.done_button.isEnabled() and popup.sketcher.isAncestorOf(focused())
    type_in("y = x^3")
    assert popup.done_button.text() == "Insert"
    click(popup.done_button)
    app.closed()
    assert app.on_graph().graph.lines[0].text == "y = x^3"


@pytest.mark.parametrize("how", ["enter", "double-click"])
def test_it_opens_again_and_update_is_one_step(app: App, how: str) -> None:
    row = app.insert()
    if how == "enter":
        press(Key.Key_Return)
    else:
        QTest.mouseDClick(row, LEFT, NONE, row.drawing_rect().center().toPoint())
    popup = app.graph_popup()
    assert popup.sketcher.graph == PARABOLA and popup.done_button.text() == "Update"
    press(Key.Key_Return)
    type_in("y = 1")
    press(Key.Key_Return)
    type_in("y = 2")
    click(popup.done_button)
    app.closed()
    assert len(app.on_graph().graph.lines) == 3
    press(Key.Key_Z, CTRL)
    assert app.on_graph().graph == PARABOLA
    press(Key.Key_Y, CTRL)
    assert len(app.on_graph().graph.lines) == 3


@pytest.mark.parametrize("how", ["escape", "cancel", "close"])
def test_cancel_changes_nothing(app: App, how: str) -> None:
    app.insert()
    before = app.rows()
    press(Key.Key_Return)
    popup = app.graph_popup()
    type_in(" + 5")
    if how == "escape":
        press(Key.Key_Escape)
    else:
        click(popup.cancel_button if how == "cancel" else popup.close_button)
    app.closed()
    assert app.on_graph().graph == PARABOLA and app.rows() == before


def test_a_click_beside_the_pop_up_never_loses_a_changed_graph(app: App) -> None:
    app.insert()
    press(Key.Key_Return)
    popup = app.graph_popup()
    overlay = app.window.findChildren(PopupOverlay)[-1]
    type_in(" + 5")
    QTest.mouseClick(overlay, LEFT, NONE, QPoint(5, overlay.height() - 5))
    assert app.graph_popup() is popup and not popup.finished
    press(Key.Key_Backspace)
    for _ in range(3):
        press(Key.Key_Backspace)
    assert popup.sketcher.graph == PARABOLA  # as it was: nothing to lose
    QTest.mouseClick(overlay, LEFT, NONE, QPoint(5, overlay.height() - 5))
    app.closed()
    app.on_graph()


def test_a_click_selects_and_f2_edits_the_caption(app: App) -> None:
    row = app.insert()
    note = app.reader.note_view
    QTest.mouseClick(row, LEFT, NONE, row.drawing_rect().center().toPoint())
    app.on_graph()
    assert note.editor is None
    press(Key.Key_F2)
    assert note.editor is not None and focused() is note.editor
    type_in("A bowl")
    press(Key.Key_Escape)
    assert ("graph", "A bowl") in app.rows() and isinstance(focused(), GraphRow)
    assert "A bowl" in focused().accessibleName() and "y = x^2" in focused().accessibleName()


def test_its_row_menu(app: App) -> None:
    row = app.insert()
    menu = app.reader.note_view.menus.row_menu(row)
    names = [action.text().split("\t")[0] for action in menu.actions() if action.text()]
    for name in ("Edit graph…", "Edit caption", "Save to Saved graphs", "Graph…"):
        assert name in names

    def choose() -> None:
        shown = QApplication.activePopupWidget()
        assert isinstance(shown, QMenu)
        keep = next(a for a in shown.actions() if a.objectName() == "saveGraph")
        shown.setActiveAction(keep)
        QTest.keyClick(shown, Key.Key_Return)

    QTimer.singleShot(100, choose)
    menu.exec(row.mapToGlobal(QPoint(40, 40)))
    assert isinstance(app.popup(), SaveGraphPopup)
    press(Key.Key_Return)
    app.closed()
    assert [saved.name for saved in app.repo.list_saved_graphs()] == ["y = x^2"]
    app.on_graph()


def test_no_graph_actions_on_other_rows_or_while_reading(app: App) -> None:
    app.insert()
    note = app.reader.note_view
    line = note.row(app.lines[1])
    assert line is not None
    names = [a.objectName() for a in note.menus.row_menu(line).actions()]
    assert "editGraph" not in names and "insertGraph" in names
    app.reader.save_edits()
    row = next(r for r in note.rows() if isinstance(r, GraphRow))
    assert "editGraph" not in [a.objectName() for a in note.menus.row_menu(row).actions()]
    row.setFocus()
    press(Key.Key_Return)
    assert not app.window.findChildren(PopupOverlay)


def test_save_undo_and_version_history(app: App) -> None:
    app.insert()
    app.reader.save_edits()
    assert app.stored() == [PARABOLA]
    assert app.reader.enter_edit_mode()
    row = next(r for r in app.reader.note_view.rows() if isinstance(r, GraphRow))
    row.setFocus()
    press(Key.Key_Return)
    popup = app.graph_popup()
    type_in(" + 5")
    click(popup.done_button)
    app.closed()
    assert app.on_graph().graph != PARABOLA
    app.reader.editing.undo()  # back to the last save
    app.reader.save_edits()
    assert app.stored() == [PARABOLA]
    app.repo.save_tree(app.note, _changed(app, WAVE), title="Inverse functions")
    assert app.stored() == [WAVE]
    versions = app.repo.list_versions(app.note)
    app.repo.restore_version(versions[1].id)  # the save before
    assert app.stored() == [PARABOLA]


def _changed(app: App, graph: Graph) -> Tree:
    tree = Tree.from_forest(app.repo.load_tree(app.note))
    node = next(n for n in tree.walk() if n.graph)
    return SetGraph(node.id, graph.to_json()).apply(tree)


def test_copy_and_paste_and_delete(app: App) -> None:
    app.insert()
    press(Key.Key_C, CTRL)
    press(Key.Key_V, CTRL)
    assert [kind for kind, _ in app.rows()].count("graph") == 2
    app.on_graph()
    press(Key.Key_Z, CTRL)
    assert [kind for kind, _ in app.rows()].count("graph") == 1
    assert app.reader.isAncestorOf(focused())

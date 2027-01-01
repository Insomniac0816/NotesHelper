"""Task 8.11: concept maps in the Workshop. Real clicks and keys, and where the focus ends
up. The logic is tested in ``test_board.py``, the storage in ``test_board_store.py``."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent, QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLineEdit, QPlainTextEdit, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.board import Arrow, Board, Card
from notes_helper.core.model import NodeType
from notes_helper.core.settings_defs import WorkshopTool
from notes_helper.db import Repository, connect
from notes_helper.db.cleanup import Leftovers
from notes_helper.db.files import delete_note, empty_bin
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.more_menu import MoreMenu
from notes_helper.ui.overlay import ConfirmPopup, MessagePopup, NamePopup
from notes_helper.ui.reader.export_popup import ExportPopup
from notes_helper.ui.side_rail import NOTEBOOKS, SETTINGS, WORKSHOP
from notes_helper.ui.workshop.board_page import BoardPage
from notes_helper.ui.workshop.canvas import BoardCanvas, rows_mime
from notes_helper.ui.workshop.preview import PreviewPopup
from notes_helper.ui.workshop.screen import NotebookRow, WorkshopScreen
from screen_fit import needs_window

LEFT = Qt.MouseButton.LeftButton
Key = Qt.Key
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


class App:
    """The window with one notebook, Biology, its two notes, and what the tests do to it."""

    def __init__(self, qtbot: QtBot, folder: Path) -> None:
        self.qtbot, self.folder = qtbot, folder
        db_path = folder / "library.db"
        self.repo = Repository(connect(db_path))
        settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        self.book = self.repo.create_notebook("Biology").id
        self.note = self.repo.create_note(self.book, "Cells").id
        self.other = self.repo.create_note(self.book, "Energy").id
        self.cells = self.add(self.note, NodeType.CHAPTER, "Cells")
        self.membrane = self.add(self.note, NodeType.HEADING, "Cell membrane", self.cells)
        self.lets = self.add(self.note, NodeType.LINE, "Lets water through", self.membrane)
        self.mito = self.add(self.note, NodeType.HEADING, "Mitochondria", self.cells)
        self.atp = self.add(self.other, NodeType.LINE, "ATP is the energy currency")
        self.window = MainWindow(
            ImportScreen(self.repo, db_path, folder),
            notebooks_screen=NotebooksScreen(self.repo, folder, settings=settings),
        )
        qtbot.addWidget(self.window)
        self.window.resize(1280, 800)
        self.window.show()
        qtbot.waitExposed(self.window)
        self.window.activateWindow()
        qtbot.waitUntil(self.window.isActiveWindow)

    def add(self, note: int, kind: NodeType, text: str, parent: int | None = None) -> int:
        return self.repo.add_node(note, kind, text, parent_id=parent).id

    # The screens

    @property
    def shop(self) -> WorkshopScreen:
        page = self.window.current_page()
        assert isinstance(page, WorkshopScreen)
        return page

    @property
    def page(self) -> BoardPage:
        page = self.shop.board_page
        assert page is not None and page.isVisible()
        return page

    @property
    def canvas(self) -> BoardCanvas:
        return self.page.canvas

    @property
    def board(self) -> Board:
        return self.canvas.board

    def row(self) -> NotebookRow:
        return next(r for r in self.shop.rows if r.notebook_id == self.book)

    def maps(self) -> WorkshopScreen:
        """The Workshop on Concept maps, every notebook."""
        rail = self.window.side_rail
        assert rail is not None
        click(rail.button(WORKSHOP))
        if self.shop.tool is not WorkshopTool.CONCEPT_MAPS:
            click(self.shop.tool_buttons[WorkshopTool.CONCEPT_MAPS])
        if self.shop.notebook_id is not None:  # opened from its notes
            click(self.shop.crumb_button)
        return self.shop

    def new_board(self, name: str = "Map") -> int:
        """Made with the + on the notebook's row, and named."""
        self.maps()
        click(self.row().new_button)
        field = focused(QLineEdit)
        QTest.keyClicks(field, name)
        QTest.keyClick(field, Key.Key_Return)
        assert self.canvas.hasFocus() and self.page.title == name
        note_id = self.page.note_id
        assert note_id is not None
        return note_id

    def stored(self, *sources: int | str, lines: tuple[tuple[int, int], ...] = ()) -> int:
        """A saved board, "Map", with these rows or own texts beside one another."""
        info = self.repo.create_board(self.book, "Map")
        cards = tuple(
            Card(-n - 1, n * 260.0, 0, text=s)
            if isinstance(s, str)
            else Card(-n - 1, n * 260.0, 0, source=s)
            for n, s in enumerate(sources)
        )
        board = Board("Map", cards)
        for start, end in lines:
            board = board.joined(-start - 1, -end - 1)
        self.repo.save_board(info.note_id, board)
        return info.note_id

    def open(self, note_id: int) -> BoardCanvas:
        """The stored board, opened from its chip."""
        self.maps()
        chips = self.row().chips
        titles = [i.note_id for i in self.repo.list_boards(self.book)]
        click(chips[titles.index(note_id)])
        assert self.canvas.hasFocus()
        return self.canvas

    def key(self, key: Qt.Key, held: Qt.KeyboardModifier = Qt.KeyboardModifier.NoModifier) -> None:
        focus = QApplication.focusWidget()
        assert focus is not None
        QTest.keyClick(focus, key, held)

    def card(self, text: str) -> int:
        """The card with this text."""
        return next(i for i in self.board.ids() if self.canvas.name(i) == text)

    def on(self) -> str:
        """The card with the focus, which the board must have."""
        assert self.canvas.hasFocus() and self.canvas.focused is not None
        return self.canvas.name(self.canvas.focused)

    def middle(self, card: int) -> QPoint:
        return self.canvas.card_rect(card).center().toPoint()

    def versions(self, note_id: int) -> int:
        return len(self.repo.list_versions(note_id))

    def menu(self) -> MoreMenu:
        popup = QApplication.activePopupWidget()
        assert isinstance(popup, MoreMenu)
        return popup


def click(widget: QWidget) -> None:
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, LEFT)


def focused[W: QWidget](kind: type[W]) -> W:
    focus = QApplication.focusWidget()
    assert isinstance(focus, kind), focus
    return focus


def commit(widget: QWidget, text: str) -> None:
    """Text as an input method (Pinyin) hands it over."""
    event = QInputMethodEvent()
    event.setCommitString(text)
    QApplication.sendEvent(widget, event)


def popup[P: QWidget](window: MainWindow, kind: type[P]) -> P:
    found = [p for p in window.findChildren(kind) if p.isVisible() and p.isEnabled()]
    assert len(found) == 1
    return found[0]


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return App(qtbot, tmp_path)


# Making and finding boards


def test_a_new_board_takes_its_name_first_and_stays_out_of_the_sidebar(app: App) -> None:
    note_id = app.new_board("How cells get energy")
    assert app.shop.name_label.full_text() == "How cells get energy"
    assert app.page.empty.isVisible()
    assert app.shop.leave_board()
    app.window.open_notebook(app.book)
    assert note_id not in [note.id for note in app.repo.list_notes(app.book)]
    assert [info.note_id for info in app.repo.list_boards(app.book)] == [note_id]


def test_the_name_typed_with_an_input_method(app: App) -> None:
    app.maps()
    click(app.row().new_button)
    commit(focused(QLineEdit), "细胞")
    app.key(Key.Key_Return)
    assert app.page.title == "细胞"


def test_a_new_board_left_untouched_is_deleted(app: App) -> None:
    app.maps()
    click(app.row().new_button)
    app.key(Key.Key_Escape)
    assert app.canvas.hasFocus()
    click(app.shop.crumb_button)
    assert app.repo.list_boards() == [] and app.row().hasFocus()
    assert app.row().status_label.text() == "No boards yet"


def test_a_notebook_shows_its_boards_as_tiles_for_the_keyboard_too(app: App) -> None:
    first, second = app.stored("One"), app.stored("Two", "Three")
    app.repo.update_note(first, title="First")
    app.maps()
    click(app.row())
    tiles = app.shop.boards_list.tiles
    assert {t.info.note_id for t in tiles} == {second, first}
    assert tiles[0].hasFocus()
    app.key(Key.Key_Right)
    assert tiles[1].hasFocus()
    app.key(Key.Key_F2)
    popup(app.window, NamePopup)
    QTest.keyClicks(focused(QLineEdit), "Renamed")
    app.key(Key.Key_Return)
    renamed = tiles[1].info.note_id
    info = app.repo.get_board(renamed)
    assert info is not None and info.title == "Renamed"
    tile = app.shop.boards_list.tile(renamed)
    assert tile is not None and tile.hasFocus()
    app.key(Key.Key_Return)
    assert app.page.note_id == renamed and app.canvas.hasFocus()
    click(app.shop.book_button)
    tile = app.shop.boards_list.tile(renamed)
    assert tile is not None and tile.hasFocus()
    app.key(Key.Key_Delete)
    click(popup(app.window, ConfirmPopup).confirm_button)
    assert app.repo.get_board(renamed) is None
    left = app.shop.boards_list.tiles
    assert len(left) == 1 and left[0].hasFocus()


def test_the_menu_of_a_tile_exports_it(app: App) -> None:
    app.stored("One")
    app.maps()
    click(app.row())
    tile = app.shop.boards_list.tiles[0]
    click(tile.menu_button)
    app.menu().close()
    assert tile.hasFocus()
    tile.asked.emit(tile.info.note_id, "export")
    export = popup(app.window, ExportPopup)
    export.reject()


# Placing rows


def test_rows_of_any_note_are_placed_with_the_keyboard_and_arrive_unlinked(app: App) -> None:
    app.new_board()
    click(app.shop.add_rows_button)
    panel = app.page.rows_panel
    assert panel.tree.hasFocus()
    app.key(Key.Key_Down)
    app.key(Key.Key_Space)
    app.key(Key.Key_Down)
    app.key(Key.Key_Space)
    assert panel.ticked == [app.membrane, app.lets] and panel.count_label.text() == "2 ticked"
    click(panel.place_button)
    assert app.on() == "Lets water through" and app.board.lines == ()
    panel.search.setFocus()
    QTest.keyClicks(panel.search, "currency")
    app.key(Key.Key_Return)  # to the rows found, over every note
    assert panel.tree.hasFocus()
    app.key(Key.Key_Return)  # places the row it is on
    assert app.on() == "ATP is the energy currency" and app.board.lines == ()
    assert app.board.sources() == {app.membrane, app.lets, app.atp}
    click(panel.close_button)
    assert not panel.isVisible() and app.canvas.hasFocus()


def test_rows_are_ticked_with_the_mouse_and_not_placed_twice(app: App) -> None:
    app.open(app.stored(app.mito))
    click(app.shop.add_rows_button)
    panel = app.page.rows_panel
    texts = {item.text(0): item.text(1) for item in panel.tree.walk()}
    assert texts["Mitochondria"] == "On board" and texts["Cell membrane"] == ""
    item = next(i for i in panel.tree.walk() if i.text(0) == "Cell membrane")
    rect = panel.tree.visualItemRect(item)
    QTest.mouseClick(panel.tree.viewport(), LEFT, pos=QPoint(rect.left() + 12, rect.center().y()))
    assert panel.ticked == [app.membrane]
    click(panel.place_button)
    assert app.on() == "Cell membrane"
    assert not app.canvas.place_rows([app.membrane])
    app.key(Key.Key_Escape)
    app.key(Key.Key_Z, CTRL)
    assert app.board.sources() == {app.mito}
    assert {i.text(0): i.text(1) for i in panel.tree.walk()}["Cell membrane"] == ""


def test_a_row_dropped_on_the_board_lands_there(app: App) -> None:
    needs_window(app.window, 1280, 800)
    app.open(app.stored(app.mito))
    canvas, at = app.canvas, QPointF(120, 500)
    data = rows_mime([app.atp])
    copy, held = Qt.DropAction.CopyAction, Qt.KeyboardModifier.NoModifier
    QApplication.sendEvent(canvas, QDragEnterEvent(at, copy, data, LEFT, held))
    QApplication.sendEvent(canvas, QDragMoveEvent(at, copy, data, LEFT, held))
    QApplication.sendEvent(canvas, QDropEvent(at, copy, data, LEFT, held))
    assert app.on() == "ATP is the energy currency"
    assert canvas.card_rect(app.card(app.on())).contains(at)


def test_a_note_still_being_edited_is_pointed_out(app: App) -> None:
    board = app.stored(app.mito)
    app.window.open_notebook(app.book, app.note)
    reader = app.window.reader
    assert reader is not None
    reader.enter_edit_mode()
    reader.note_view.edit(app.mito, 0)
    inline = reader.note_view.editor
    assert inline is not None
    QTest.keyClicks(inline, "The ")
    app.open(board)
    click(app.shop.add_rows_button)
    assert reader.is_editing() and app.page.rows_panel.editing_label.isVisible()
    click(app.shop.back_button)  # still being edited, as it was
    assert app.window.current_page() is reader and reader.is_editing()
    app.key(Key.Key_S, CTRL)
    app.open(board)
    assert "The Mitochondria" in [app.canvas.name(i) for i in app.board.ids()]
    click(app.shop.add_rows_button)
    assert not app.page.rows_panel.editing_label.isVisible()


# A placed card and its row


def test_a_placed_card_opens_its_row_and_shows_what_is_edited_there(app: App) -> None:
    board = app.stored(app.membrane, app.mito)
    app.open(board)
    app.canvas.focus_card(app.card("Cell membrane"))
    app.key(Key.Key_Return)
    preview = popup(app.window, PreviewPopup)
    assert preview.origin_label.text() == "Cells" and preview.view.row(app.lets) is not None
    app.key(Key.Key_Escape)
    assert app.canvas.hasFocus()
    app.key(Key.Key_Return)
    click(popup(app.window, PreviewPopup).open_button)
    reader = app.window.reader
    assert reader is not None and app.window.current_page() is reader
    assert reader.note_id == app.note and reader.note_view.hoist == app.membrane
    row = reader.note_view.row(app.membrane)
    assert row is not None and row.hasFocus()
    reader.enter_edit_mode()
    reader.note_view.edit(app.membrane, 0)
    inline = reader.note_view.editor
    assert inline is not None
    QTest.keyClicks(inline, "The ")
    app.key(Key.Key_S, CTRL)
    app.open(board)
    assert "The Cell membrane" in [app.canvas.name(i) for i in app.board.ids()]


def test_a_card_whose_row_is_deleted_stays_and_links_again(app: App) -> None:
    board = app.stored(app.membrane, app.mito, lines=((0, 1),))
    app.repo.add_version(app.note)
    before = app.repo.list_versions(app.note)[0].id
    app.repo.delete_node(app.cells)
    app.open(board)
    card = app.card("Mitochondria")
    app.canvas.focus_card(card)
    assert app.canvas.deleted(card) and len(app.board.lines) == 1
    assert app.canvas.hint.isVisible()
    app.key(Key.Key_F10, SHIFT)
    assert list(app.menu().buttons) == ["keep_own", "connect", "remove"]
    app.menu().close()
    assert app.canvas.hasFocus()
    assert app.shop.leave_board()
    app.repo.restore_version(before)
    app.open(board)
    assert not any(app.canvas.deleted(i) for i in app.board.ids())


def test_keeping_a_deleted_row_as_an_own_card(app: App) -> None:
    board = app.stored(app.atp)
    app.repo.delete_note(app.other)
    app.open(board)
    app.canvas.focus_card(app.board.ids()[0])
    app.canvas.keep_own(app.board.ids()[0])
    assert app.on() == "ATP is the energy currency" and app.board.cards[0].own
    app.key(Key.Key_Return)
    QTest.keyClicks(focused(QPlainTextEdit), "!")
    app.key(Key.Key_Return)
    assert app.on() == "ATP is the energy currency!"


# Cards of its own


def test_writing_a_card_with_a_double_click_and_an_input_method(app: App) -> None:
    needs_window(app.window, 1280, 800)
    app.new_board()
    spot = QPoint(200, 420)
    QTest.mouseDClick(app.canvas, LEFT, pos=spot)
    commit(focused(QPlainTextEdit), "光合作用")
    app.key(Key.Key_Return)
    assert app.on() == "光合作用"
    assert app.canvas.card_rect(app.board.ids()[0]).contains(QPointF(spot))
    app.key(Key.Key_N)
    QTest.keyClicks(focused(QPlainTextEdit), "Makes sugar")
    app.key(Key.Key_Return)
    assert app.on() == "Makes sugar" and len(app.board.lines) == 1


def test_an_empty_new_card_is_not_kept(app: App) -> None:
    app.open(app.stored("One"))
    click(app.page.new_button)
    focused(QPlainTextEdit)
    app.key(Key.Key_Escape)
    assert app.canvas.hasFocus() and len(app.board.cards) == 1
    assert not app.canvas.history.changed


def test_a_search_from_home_opens_the_board_on_the_card(app: App) -> None:
    board = app.stored("Krebs cycle", app.mito)
    app.window.show_notebooks()
    home = app.window.notebooks_screen
    assert home is not None
    found = [n for n in app.repo.search_notes("krebs").notes if n.board]
    assert [n.note_id for n in found] == [board]
    hit = found[0].rows[0]
    app.window.open_row(app.book, board, hit.node_id, "krebs")
    assert app.page.note_id == board and app.on() == "Krebs cycle"


# Moving and joining


def test_moving_cards_with_the_mouse_and_the_keyboard(app: App) -> None:
    app.open(app.stored("One", "Two"))
    one = app.card("One")
    start = app.middle(one)
    before = app.board[one]
    QTest.mousePress(app.canvas, LEFT, pos=start)
    QTest.mouseMove(app.canvas, start + QPoint(30, 40))
    QTest.mouseMove(app.canvas, start + QPoint(60, 90))
    QTest.mouseRelease(app.canvas, LEFT, pos=start + QPoint(60, 90))
    after = app.board[one]
    zoom = app.canvas.zoom
    assert after.x == pytest.approx(before.x + 60 / zoom, abs=2)
    assert after.y == pytest.approx(before.y + 90 / zoom, abs=2) and app.on() == "One"
    app.key(Key.Key_Right, CTRL | SHIFT)
    assert app.board[one].x > after.x and app.on() == "One"
    app.key(Key.Key_Z, CTRL)
    app.key(Key.Key_Z, CTRL)
    assert app.board[one] == before and app.on() == "One"
    app.key(Key.Key_Z, CTRL | SHIFT)
    assert app.board[one] == after
    app.key(Key.Key_Right)
    assert app.on() == "Two"


def test_two_cards_moved_together_are_one_undo_step(app: App) -> None:
    app.open(app.stored("One", "Two"))
    before = app.board
    app.key(Key.Key_A, CTRL)
    app.key(Key.Key_Down, CTRL | SHIFT)
    assert all(app.board[i].y > before[i].y for i in before.ids())
    app.key(Key.Key_Z, CTRL)
    assert app.board == before


def test_connecting_with_the_keyboard_and_naming_the_line(app: App) -> None:
    app.open(app.stored("One", "Two", "Three"))
    app.canvas.focus_card(app.card("One"))
    app.key(Key.Key_C)
    assert app.canvas.connecting and app.page.connect_button.isChecked()
    app.key(Key.Key_Right)
    app.key(Key.Key_Right)
    app.key(Key.Key_Return)
    one, three = app.card("One"), app.card("Three")
    line = app.board.between(one, three)
    assert line is not None and not app.canvas.connecting
    assert app.on() in ("One", "Three")
    app.key(Key.Key_L)
    assert app.canvas.line == line.key and app.canvas.hasFocus()
    app.key(Key.Key_Return)
    field = focused(QLineEdit)
    QTest.keyClicks(field, "leads ")
    commit(field, "to")
    app.key(Key.Key_Return)
    assert app.canvas.hasFocus()
    app.key(Key.Key_Space)
    line = app.board.between(one, three)
    assert line is not None and line.label == "leads to" and line.arrow is Arrow.TO
    app.key(Key.Key_Delete)
    assert app.board.lines == () and app.canvas.hasFocus()
    app.key(Key.Key_Z, CTRL)
    assert app.board.lines == (line,)


def test_connecting_with_the_mouse(app: App) -> None:
    app.open(app.stored("One", "Two"))
    one, two = app.card("One"), app.card("Two")
    QTest.mouseClick(app.canvas, LEFT, pos=app.middle(one))
    click(app.page.connect_button)
    assert app.canvas.hasFocus() and app.canvas.connecting
    QTest.mouseClick(app.canvas, LEFT, pos=app.middle(two))
    assert app.board.between(one, two) is not None and app.canvas.hasFocus()
    app.key(Key.Key_Z, CTRL)
    assert app.board.lines == ()
    # From a dot on the card's side, dragged to the other card.
    app.canvas.focus_card(one)
    edge = app.canvas.card_rect(one)
    dot = QPointF(edge.right(), edge.center().y()).toPoint()
    QTest.mousePress(app.canvas, LEFT, pos=dot)
    QTest.mouseMove(app.canvas, dot + QPoint(30, 0))
    QTest.mouseMove(app.canvas, app.middle(two))
    QTest.mouseRelease(app.canvas, LEFT, pos=app.middle(two))
    assert app.board.between(one, two) is not None


def test_the_line_bar_with_the_mouse(app: App) -> None:
    app.open(app.stored("One", "Two", lines=((0, 1),)))
    line = app.board.lines[0]
    middle = app.canvas.to_view(app.canvas.curve(line).middle).toPoint()
    QTest.mouseClick(app.canvas, LEFT, pos=middle)
    bar = app.canvas.line_bar
    assert bar.isVisible() and app.canvas.line == line.key
    click(bar.arrow_buttons[Arrow.BOTH])
    assert app.board.lines[0].arrow is Arrow.BOTH
    click(bar.remove_button)
    assert app.board.lines == () and not bar.isVisible() and app.canvas.hasFocus()


def test_removing_cards_keeps_the_focus_on_a_card(app: App) -> None:
    app.open(app.stored(app.membrane, "Two", "Three"))
    app.canvas.focus_card(app.card("Two"))
    app.key(Key.Key_Delete)
    assert len(app.board.cards) == 2 and app.on() in ("Cell membrane", "Three")
    app.canvas.focus_card(app.card("Cell membrane"))
    app.key(Key.Key_Delete)
    assert app.repo.get_node(app.membrane) is not None  # the row stays in its note
    app.key(Key.Key_Delete)
    assert not app.board.cards and app.canvas.hasFocus() and app.page.empty.isVisible()


def test_tidy_lays_the_board_out_around_the_chosen_card(app: App) -> None:
    app.open(app.stored("One", "Two", "Three", lines=((0, 1), (0, 2))))
    before = app.board
    assert not app.page.tidy_button.isEnabled()
    two = app.card("Two")
    app.canvas.focus_card(two)
    click(app.page.tidy_button)
    assert app.canvas.hasFocus() and app.on() == "Two"
    assert app.board != before and app.board.lines == before.lines
    assert (app.board[two].x, app.board[two].y) == (before[two].x, before[two].y)
    click(app.page.undo_button)
    assert app.board == before and app.canvas.hasFocus()


# Saving


def _leave_by_rail(app: App) -> None:
    rail = app.window.side_rail
    assert rail is not None
    click(rail.button(NOTEBOOKS))


def _leave_by_settings(app: App) -> None:
    rail = app.window.side_rail
    assert rail is not None
    click(rail.button(SETTINGS))


def _close(app: App) -> None:
    app.window.close()


WAYS_OUT: list[tuple[str, Callable[[App], None]]] = [
    ("save", lambda app: app.key(Key.Key_S, CTRL)),
    ("rail", _leave_by_rail),
    ("settings", _leave_by_settings),
    ("workshop", lambda app: click(app.shop.crumb_button)),
    ("notebook", lambda app: click(app.shop.book_button)),
    ("tool", lambda app: click(app.shop.tool_buttons[WorkshopTool.FLASHCARDS])),
    ("close", _close),
]


@pytest.mark.parametrize("way", [way for _, way in WAYS_OUT], ids=[name for name, _ in WAYS_OUT])
def test_every_way_out_saves_with_a_version(app: App, way: Callable[[App], None]) -> None:
    board = app.stored("One")
    before = app.versions(board)
    app.open(board)
    app.canvas.focus_card(app.board.ids()[0])
    app.key(Key.Key_N)
    QTest.keyClicks(focused(QPlainTextEdit), "Two")  # still being written
    way(app)
    stored = app.repo.load_board(board)
    assert [card.text for card in stored.cards] == ["One", "Two"] and len(stored.lines) == 1
    assert app.versions(board) > before


def test_nothing_changed_nothing_saved(app: App) -> None:
    board = app.stored("One")
    before = app.versions(board)
    app.open(board)
    app.key(Key.Key_S, CTRL)
    _leave_by_rail(app)
    assert app.versions(board) == before


def test_undo_goes_on_past_a_save_and_after_leaving(app: App) -> None:
    board = app.stored("One")
    app.open(board)
    click(app.page.new_button)
    QTest.keyClicks(focused(QPlainTextEdit), "Two")
    app.key(Key.Key_Return)
    app.key(Key.Key_S, CTRL)
    assert app.on() == "Two" and app.canvas.focused is not None and app.canvas.focused > 0
    _leave_by_rail(app)
    app.open(board)
    app.key(Key.Key_Z, CTRL)
    assert [card.text for card in app.board.cards] == ["One"]
    app.key(Key.Key_Z, CTRL | SHIFT)
    assert [card.text for card in app.board.cards] == ["One", "Two"]


def test_a_save_that_fails_keeps_the_board_open(app: App, monkeypatch: pytest.MonkeyPatch) -> None:
    board = app.stored("One")
    app.open(board)
    app.canvas.focus_card(app.board.ids()[0])
    app.key(Key.Key_Right, CTRL | SHIFT)
    changed = app.board

    def fail(*_args: object, **_kwargs: object) -> None:
        raise sqlite3.OperationalError("disk is full")

    with monkeypatch.context() as patch:
        patch.setattr(app.repo, "save_board", fail)
        _leave_by_rail(app)
        assert app.page.note_id == board and app.canvas.hasFocus()
        assert app.window.side_rail is not None
        assert app.window.side_rail.current() == WORKSHOP
        assert app.page.notice.isVisible() and "disk is full" in app.page.save_problem
        draft = app.repo.load_board_draft(board)
        assert draft is not None and draft.board == changed
        app.window.close()
        ask = popup(app.window, ConfirmPopup)
        assert app.window.isVisible()
        ask.reject()
        assert app.canvas.hasFocus()
    app.key(Key.Key_S, CTRL)
    assert app.repo.load_board(board) == changed and not app.page.notice.isVisible()
    assert app.repo.load_board_draft(board) is None


def test_a_draft_left_by_a_crash_comes_back_as_one_undo_step(app: App) -> None:
    board = app.stored("One")
    stored = app.repo.load_board(board)
    app.repo.save_board_draft(board, stored.with_cards([Card(-7, 300, 0, text="Lost")]))
    app.open(board)
    assert [card.text for card in app.board.cards] == ["One", "Lost"]
    assert app.page.notice.isVisible()
    app.key(Key.Key_Z, CTRL)
    assert app.board == stored
    app.key(Key.Key_Z, CTRL | SHIFT)
    app.canvas.new_card(QPointF(0, 300))
    QTest.keyClicks(focused(QPlainTextEdit), "New")
    app.key(Key.Key_Return)
    assert len(set(app.board.ids())) == 3
    app.key(Key.Key_S, CTRL)
    assert len(app.repo.load_board(board).cards) == 3


def test_version_history_shows_and_restores_a_board(app: App) -> None:
    board = app.stored("One")
    app.open(board)
    app.canvas.focus_card(app.board.ids()[0])
    app.key(Key.Key_N)
    QTest.keyClicks(focused(QPlainTextEdit), "Two")
    app.key(Key.Key_Return)
    click(app.page.more_button)
    app.menu().close()
    app.page.open_history()  # saves first
    panel = app.page.history_panel
    assert panel.isVisible() and panel.list.hasFocus()
    oldest = app.repo.list_versions(board)[-1]
    assert app.page.view_version(oldest.id)
    assert [card.text for card in app.board.cards] == ["One"] and app.canvas.read_only
    assert not app.page.new_button.isEnabled()
    app.page.restore_version(oldest.id)
    assert not app.canvas.read_only and [c.text for c in app.board.cards] == ["One"]
    assert panel.list.hasFocus()
    app.page.close_history()
    assert app.canvas.hasFocus()
    assert [c.text for c in app.repo.load_board(board).cards] == ["One"]


# Coming back, menus and narrow windows


def test_settings_goes_back_to_the_open_board(app: App) -> None:
    board = app.stored("One")
    app.open(board)
    _leave_by_settings(app)
    app.window.toggle_settings()
    assert app.page.note_id == board


def test_f2_renames_the_open_board_as_one_undo_step(app: App) -> None:
    board = app.stored("One")
    app.open(board)
    app.key(Key.Key_F2)
    field = focused(QLineEdit)
    assert field.selectedText() == "Map"
    QTest.keyClicks(field, "Cells")
    app.key(Key.Key_Return)
    assert app.page.title == "Cells" and app.canvas.hasFocus()
    app.key(Key.Key_Z, CTRL)
    assert app.page.title == "Map" and app.shop.name_label.full_text() == "Map"


def test_the_menu_in_a_narrow_window_holds_tidy(app: App) -> None:
    app.open(app.stored("One", "Two", lines=((0, 1),)))
    app.canvas.focus_card(app.card("One"))
    app.window.resize(960, 640)
    QTest.qWait(20)
    assert app.window.width() == 960
    click(app.page.more_button)
    assert ("tidy" in app.menu().buttons) == app.page.tidy_button.isHidden()  # never neither
    app.menu().close()
    app.page.bar.setFixedWidth(app.page.bar.minimumSizeHint().width())  # whatever the font
    QTest.qWait(20)
    assert app.page.tidy_button.isHidden() and app.page.more_button.isVisible()
    click(app.page.more_button)
    menu = app.menu()
    names = ["tidy", "whole", "rename", "history", "export", "delete"]
    assert list(menu.buttons) == names
    menu.close()
    app.qtbot.waitUntil(app.page.more_button.hasFocus)


def test_deleting_the_open_board(app: App) -> None:
    board = app.stored("One")
    app.open(board)
    app.page.delete_board(board)
    click(popup(app.window, ConfirmPopup).confirm_button)
    assert app.repo.get_board(board) is None
    assert app.shop.new_board_button.hasFocus() and app.shop.empty_page.isVisible()


def test_export_writes_the_cards_and_the_lines(app: App, tmp_path: Path) -> None:
    board = app.stored(app.mito, "Makes energy", lines=((0, 1),))
    app.open(board)
    export = app.page.export_board(board)
    assert export is not None
    target = tmp_path / "map.md"
    text = export._export(target).markdown.read_text(encoding="utf-8")
    assert "Mitochondria (Cells)" in text or "Mitochondria" in text
    assert "Makes energy" in text and "Lines" in text
    export.reject()
    assert app.canvas.hasFocus()


# Pictures (task 9.1)


def _lost_picture(app: App) -> tuple[int, Path]:
    """A board showing a picture whose row was deleted, open; and the picture's file."""
    stored = f"notes/{app.note}/images/cell.png"
    path = app.folder / stored
    path.parent.mkdir(parents=True)
    path.write_bytes(b"a picture")
    picture = app.repo.add_node(app.note, NodeType.IMAGE, "A cell", image_path=stored)
    board = app.stored(picture.id)
    app.repo.delete_node(picture.id)
    app.open(board)
    app.canvas.focus_card(app.board.ids()[0])
    return board, path


def test_a_kept_picture_is_the_boards_own_with_undo_and_a_restart(app: App) -> None:
    board, path = _lost_picture(app)
    app.canvas.keep_own(app.board.ids()[0])
    app.key(Key.Key_Z, CTRL)
    assert app.board.cards[0].source is not None
    app.key(Key.Key_Z, CTRL | SHIFT)
    (card,) = app.board.cards
    assert card.own and card.image_path == f"notes/{board}/images/cell.png"
    assert app.canvas.hasFocus()
    app.key(Key.Key_S, CTRL)
    delete_note(app.repo, app.note, app.folder)
    Leftovers(app.repo, app.folder).remove()
    assert not path.exists()
    assert (app.folder / card.image_path).read_bytes() == b"a picture"


def test_a_picture_that_cannot_be_copied_is_not_kept_and_says_so(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    _lost_picture(app)
    before = app.board

    def full(*_: object) -> None:
        raise OSError("disk full")

    with monkeypatch.context() as patch:
        patch.setattr("notes_helper.db.files.shutil.copyfile", full)
        app.canvas.keep_own(app.board.ids()[0])
    assert app.board == before and app.canvas.hasFocus()
    assert app.page.notice.isVisible() and "disk full" in app.page.notice.label.text()


def test_a_deleted_board_keeps_its_folder_until_the_bin_is_emptied(app: App) -> None:
    board, _ = _lost_picture(app)
    app.canvas.keep_own(app.board.ids()[0])
    app.key(Key.Key_S, CTRL)
    folder = app.folder / "notes" / str(board)
    assert folder.is_dir()
    ask = app.page.delete_board(board)
    assert ask is not None
    app.repo._conn.execute("PRAGMA query_only = 1")
    click(ask.confirm_button)
    app.repo._conn.execute("PRAGMA query_only = 0")
    message = popup(app.window, MessagePopup)
    assert app.page.note_id == board and folder.is_dir()  # it failed: all is still there
    message.accept()
    ask = app.page.delete_board(board)
    assert ask is not None
    click(ask.confirm_button)
    assert folder.is_dir() and app.repo.get_board(board) is None  # in the bin (task 10.2)
    empty_bin(app.repo, app.repo.list_bin(), app.folder)
    assert not folder.exists()

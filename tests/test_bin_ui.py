"""The bin (task 10.2) in the app, with real clicks and keys, and where the focus ends up."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.model import NodeType
from notes_helper.ui.library.bin_popup import NEVER_TEXT, BinPopup, BinRow
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.overlay import ConfirmPopup, MessagePopup, Popup, PopupOverlay
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.page_storage import BIN_PLACE
from notes_helper.ui.side_rail import NOTEBOOKS
from notes_helper.ui.theme import DARK
from test_board_ui import App, click

Key = Qt.Key


class Bin(App):
    """Biology with Cells, Energy and Notes of mine, and how the tests get to the bin."""

    def __init__(self, qtbot: QtBot, folder: Path) -> None:
        super().__init__(qtbot, folder)
        self.third = self.repo.create_note(self.book, "Notes of mine").id
        self.add(self.third, NodeType.LINE, "A line of mine")

    @property
    def reader(self) -> ReaderScreen:
        assert self.window.reader is not None
        assert self.window.current_page() is self.window.reader
        return self.window.reader

    def home(self) -> NotebooksScreen:
        rail = self.window.side_rail
        assert rail is not None
        if not isinstance(self.window.current_page(), NotebooksScreen):
            click(rail.button(NOTEBOOKS))
        page = self.window.current_page()
        assert isinstance(page, NotebooksScreen)
        return page

    def top(self) -> Popup | None:
        overlays = [o for o in self.window.findChildren(PopupOverlay) if not o._closing]
        return overlays[-1].popup if overlays else None

    def open_bin(self) -> BinPopup:
        click(self.home().bin_button)
        found = self.top()
        assert isinstance(found, BinPopup)
        return found

    def asked(self) -> ConfirmPopup:
        """The question on top, with the focus on Cancel."""
        found = self.top()
        assert isinstance(found, ConfirmPopup) and focus() is found.cancel_button
        return found

    def confirm(self) -> None:
        """Tab to the button that does it, and Enter."""
        question = self.asked()
        question.confirm_button.setFocus()
        QTest.keyClick(question.confirm_button, Key.Key_Return)
        assert self.top() is not question

    def closed(self) -> None:
        self.qtbot.waitUntil(lambda: not self.window.findChildren(PopupOverlay))


def focus() -> QWidget:
    found = QApplication.focusWidget()
    assert found is not None and found.isVisible()
    return found


def names(popup: BinPopup) -> list[str]:
    return [row.item.name for row in popup.rows]


@contextmanager
def no_writes(app: App) -> Iterator[None]:
    app.repo._conn.execute("PRAGMA query_only = 1")
    try:
        yield
    finally:
        app.repo._conn.execute("PRAGMA query_only = 0")


@pytest.fixture
def app(qtbot: QtBot, qapp: QApplication, tmp_path: Path) -> Iterator[Bin]:
    apply_theme(qapp, DARK)
    made = Bin(qtbot, tmp_path)
    yield made
    for overlay in made.window.findChildren(PopupOverlay):
        overlay.popup.reject()
    made.window.close()
    qapp.setStyleSheet("")


# Into the bin


def test_a_note_goes_there_from_the_sidebar_and_back(app: Bin) -> None:
    app.window.open_notebook(app.book, app.note)
    app.reader.note_list.delete_note(app.note)
    assert app.asked().message_label.text() == (
        "“Cells” goes to the bin on the Notebooks screen. You can get it back for 30 days."
    )
    app.confirm()
    app.closed()
    assert app.reader.note_id == app.other and app.reader.sidebar.entry_texts() == [
        "Energy",
        "Notes of mine",
    ]
    assert app.reader.isAncestorOf(focus())
    popup = app.open_bin()
    assert names(popup) == ["Cells"] and focus() is popup.rows[0]
    QTest.keyClick(focus(), Key.Key_Return)
    assert popup.notice.text() == "✓  “Cells” is back in Biology." and popup.notice.isVisible()
    assert app.top() is popup and popup.nothing.isVisible()  # it opens nothing by itself
    assert focus() is popup.close_button
    QTest.keyClick(focus(), Key.Key_Return)
    app.closed()
    assert focus() is app.home().bin_button
    app.window.open_notebook(app.book)
    assert app.reader.sidebar.entry_texts() == ["Cells", "Energy", "Notes of mine"]


def test_an_open_edit_is_kept_with_the_note(app: Bin) -> None:
    app.window.open_notebook(app.book, app.third)
    reader = app.reader
    assert reader.enter_edit_mode()
    row = next(r for r in reader.note_view.rows() if r.text == "A line of mine")
    assert reader.note_view.edit(row.node_id)
    QTest.keyClicks(focus(), "More ")
    typed = reader.note_view.editing_row
    assert typed is not None
    reader.note_list.delete_note()
    app.confirm()
    assert reader.note_id == app.other and not reader.is_editing()
    app.repo.restore_note(app.third)
    (top,) = app.repo.load_tree(app.third)
    assert "More" in top.node.content
    assert app.repo.load_draft(app.third) is None and app.versions(app.third) == 2


def test_an_edit_that_cannot_be_saved_keeps_the_note_open(app: Bin) -> None:
    app.window.open_notebook(app.book, app.third)
    reader = app.reader
    assert reader.enter_edit_mode()
    assert reader.note_view.edit(next(iter(reader.note_view.rows())).node_id)
    QTest.keyClicks(focus(), "More ")
    reader.note_list.delete_note()
    with no_writes(app):
        app.confirm()
    assert reader.note_id == app.third and reader.is_editing()
    assert reader.save_banner.isVisible() and app.repo.list_bin() == []
    app.closed()
    assert reader.isAncestorOf(focus())


@pytest.mark.parametrize("editing", [False, True])
def test_a_note_that_cannot_go_there_says_so(app: Bin, editing: bool) -> None:
    """With nothing typed: there is no edit to save, and the same message."""
    app.window.open_notebook(app.book, app.third)
    reader = app.reader
    if editing:
        assert reader.enter_edit_mode()
    reader.note_list.delete_note()
    with no_writes(app):
        app.confirm()
        message = app.top()
        assert isinstance(message, MessagePopup) and "readonly" in message.message_label.text()
        QTest.keyClick(focus(), Key.Key_Return)
    app.closed()
    assert reader.note_id == app.third and app.repo.list_bin() == []
    assert reader.isAncestorOf(focus())


def test_a_note_opens_where_it_was_left(app: Bin) -> None:
    app.window.open_notebook(app.book, app.note)
    reader = app.reader
    reader.state.set_collapsed(app.note, {app.membrane})
    app.window.open_notebook(app.book, app.other)
    reader.note_list.delete_note(app.note)
    app.confirm()
    assert reader.note_id == app.other  # the one that was open stays
    assert reader.state.collapsed(app.note) == {app.membrane}
    app.repo.restore_note(app.note)
    app.window.open_notebook(app.book, app.note)
    assert reader.note_view.collapsed == {app.membrane}


def test_a_notebook_with_the_mouse(app: Bin) -> None:
    board = app.stored(app.membrane)
    home = app.home()
    home.reload()
    home.delete(app.book)
    assert app.asked().message_label.text() == (
        "“Biology” with its 3 notes and 1 concept map goes to the bin. "
        "You can get it back for 30 days."
    )
    click(app.asked().confirm_button)
    app.closed()
    assert home.cards() == [] and home.intro_box.isVisible()
    popup = app.open_bin()
    (row,) = popup.rows
    assert row.where_label.full_text() == ("Notebook with 3 notes and 1 concept map, deleted today")
    click(row.restore_button)
    assert popup.notice.text() == "✓  “Biology” is back."
    click(popup.close_button)
    app.closed()
    assert [c.notebook_id for c in home.cards()] == [app.book]
    assert app.repo.get_board(board) is not None


def test_a_board_from_its_tile_and_while_it_is_open(app: Bin) -> None:
    board = app.stored(app.membrane, "Mine")
    app.open(board)
    page = app.page
    page.rename("Cell map")  # not stored yet
    page.delete_board(board)
    text = app.asked().message_label.text()
    assert text.startswith("“Cell map” goes to the bin") and "stay in their notes" in text
    app.confirm()
    app.closed()
    assert app.shop.isAncestorOf(focus()) and app.repo.list_boards() == []
    popup = app.open_bin()
    assert names(popup) == ["Cell map"]  # what had changed was saved first
    QTest.keyClick(focus(), Key.Key_Return)
    QTest.keyClick(focus(), Key.Key_Escape)
    app.closed()
    app.open(board)
    assert len(app.board.cards) == 2 and app.page.title == "Cell map"


def test_what_was_never_used_is_deleted_at_once(app: Bin) -> None:
    app.window.open_notebook(app.book, app.note)
    reader = app.reader
    reader.note_list.new_note()
    new = reader.note_id
    assert new not in (None, app.note) and reader.leaving_deletes()
    reader.note_list.delete_note()
    assert "cannot be undone" in app.asked().message_label.text()
    app.confirm()
    app.closed()
    board = app.new_board()
    app.page.leave()
    app.shop.show_all()
    assert app.repo.get_board(board) is not None  # named: it is kept
    app.maps()
    click(app.row().new_button)
    untouched = app.page.note_id
    assert untouched is not None
    app.page.delete_board(untouched)
    assert "It is empty" in app.asked().message_label.text()
    app.confirm()
    assert app.repo.list_bin() == [] and untouched not in app.repo.note_ids()


def test_a_note_of_getting_started_is_not_kept(app: Bin) -> None:
    """The guide is made again at each start, so the bin could not keep its notes."""
    app.window.open_getting_started()
    reader = app.reader
    gone = reader.note_id
    assert gone is not None
    reader.note_list.delete_note()
    assert "cannot be undone" in app.asked().message_label.text()
    app.confirm()
    assert gone not in app.repo.note_ids() and app.repo.list_bin() == []


def test_a_write_that_fails_says_so(app: Bin) -> None:
    app.repo.bin_note(app.other)
    popup = app.open_bin()
    with no_writes(app):
        QTest.keyClick(focus(), Key.Key_Return)
        assert isinstance(app.top(), MessagePopup)
        QTest.keyClick(focus(), Key.Key_Return)
        assert names(popup) == ["Energy"] and focus() is popup.rows[0]
        QTest.keyClick(focus(), Key.Key_Delete)
        app.confirm()
        assert isinstance(app.top(), MessagePopup)
        QTest.keyClick(focus(), Key.Key_Return)
        assert focus() is popup.rows[0]
    QTest.keyClick(focus(), Key.Key_Return)
    assert popup.rows == [] and app.repo.get_note(app.other) is not None


# The pop-up


def test_the_keyboard_alone(app: Bin) -> None:
    for note in (app.note, app.other, app.third):
        app.repo.bin_note(note)
    home = app.home()
    home.bin_button.setFocus()
    QTest.keyClick(home.bin_button, Key.Key_Space)
    popup = app.top()
    assert isinstance(popup, BinPopup)
    assert names(popup) == ["Notes of mine", "Energy", "Cells"]
    assert popup.count_label.text() == "3 items"
    assert focus() is popup.rows[0]
    QTest.keyClick(focus(), Key.Key_Up)
    assert focus() is popup.rows[0]
    QTest.keyClick(focus(), Key.Key_Down)
    assert focus() is popup.rows[1]
    QTest.keyClick(focus(), Key.Key_Delete)
    assert app.asked().message_label.text() == ("“Energy” will be deleted. This cannot be undone.")
    QTest.keyClick(focus(), Key.Key_Escape)
    assert focus() is popup.rows[1] and len(popup.rows) == 3
    QTest.keyClick(focus(), Key.Key_Delete)
    app.confirm()
    assert names(popup) == ["Notes of mine", "Cells"] and focus() is popup.rows[1]
    assert app.other not in app.repo.note_ids()
    QTest.keyClick(focus(), Key.Key_Enter)
    assert names(popup) == ["Notes of mine"] and focus() is popup.rows[0]
    QTest.keyClick(focus(), Key.Key_Escape)
    app.closed()
    assert focus() is home.bin_button


def test_up_down_and_delete_on_the_buttons_of_an_item(app: Bin, tab_reaches_buttons: None) -> None:
    app.repo.bin_note(app.note)
    app.repo.bin_note(app.other)
    popup = app.open_bin()
    row = popup.rows[0]
    QTest.keyClick(focus(), Key.Key_Tab)
    assert focus() is row.restore_button
    QTest.keyClick(focus(), Key.Key_Tab)
    assert focus() is row.delete_button
    QTest.keyClick(focus(), Key.Key_Down)
    assert focus() is popup.rows[1]
    popup.rows[1].restore_button.setFocus()
    QTest.keyClick(focus(), Key.Key_Delete)
    app.confirm()
    assert names(popup) == ["Energy"] and focus() is popup.rows[0]


def test_emptying_it_asks_first(app: Bin) -> None:
    app.repo.bin_note(app.note)
    app.repo.bin_note(app.stored("Mine"))
    reader = app.window.reader
    assert reader is not None
    reader.state.set_scroll(app.note, app.cells, 40)
    popup = app.open_bin()
    click(popup.empty_button)
    assert app.asked().message_label.text() == (
        "1 note and 1 concept map will be deleted for good. This cannot be undone."
    )
    click(app.asked().cancel_button)
    assert len(popup.rows) == 2 and focus() is popup.rows[0]
    click(popup.empty_button)
    click(app.asked().confirm_button)
    assert popup.rows == [] and focus() is popup.close_button
    assert not popup.empty_button.isVisible() and not popup.scroll_area.isVisible()
    assert app.note not in app.repo.note_ids()
    assert reader.state.scroll(app.note) is None  # a new note may get its id


def test_a_note_whose_notebook_is_there_too(app: Bin) -> None:
    app.repo.bin_note(app.note)
    app.repo.bin_notebook(app.book)
    app.home().reload()
    popup = app.open_bin()
    assert names(popup) == ["Biology", "Cells"]
    QTest.keyClick(focus(), Key.Key_Down)
    QTest.keyClick(focus(), Key.Key_Return)
    question = app.asked()
    assert question.message_label.text() == (
        "“Cells” belongs to Biology, which is in the bin. Both come back, with the 2 notes "
        "Biology had."
    )
    assert question.confirm_button.property("role") == "primary"  # nothing is deleted
    QTest.keyClick(focus(), Key.Key_Escape)
    assert focus() is popup.rows[1]
    QTest.keyClick(focus(), Key.Key_Return)
    app.confirm()
    assert popup.rows == [] and focus() is popup.close_button
    assert len(app.repo.list_notes(app.book)) == 3


def test_change_opens_settings_and_comes_back(app: Bin) -> None:
    app.repo.bin_note(app.note)
    popup = app.open_bin()
    assert popup.rows[0].left_label.text() == "30 days left"
    click(popup.change_button)
    settings = app.window.settings_screen
    assert settings is not None and app.window.current_page() is settings
    app.closed()
    combo = settings.kit.controls[store.BIN_KEEP.key]
    assert focus() is combo
    titles = [s.title_label.text() for s in settings.sections("storage")]
    assert titles[BIN_PLACE[1]] == "Bin"
    top = combo.mapTo(settings.page_scroll.viewport(), QPoint(0, 0)).y()
    assert 0 <= top < settings.page_scroll.viewport().height()
    settings.kit.prefs.set(store.BIN_KEEP, 0)
    app.window.leave_settings()
    assert focus() is app.home().bin_button
    popup = app.open_bin()
    assert popup.rows[0].left_label.text() == ""
    assert NEVER_TEXT in [label.text() for label in popup.findChildren(QLabel)]
    popup.reject()
    app.closed()
    app.home().delete(app.book)
    assert "stays there until you empty it" in app.asked().message_label.text()


def test_back_to_the_note_the_search_started_in(app: Bin) -> None:
    """Escape in the search bar goes back to the note, which now has the restored one beside it."""
    app.repo.bin_note(app.third)
    app.window.open_notebook(app.book, app.note)
    app.window.search_all_notes()
    app.repo.restore_note(app.third)
    app.home().search.setFocus()
    QTest.keyClick(app.home().search, Key.Key_Escape)
    assert app.reader.note_id == app.note
    assert app.reader.sidebar.entry_texts() == ["Cells", "Energy", "Notes of mine"]


@pytest.mark.parametrize("width", [960, 1280])
def test_it_fits_in_the_window(app: Bin, width: int) -> None:
    long = app.repo.create_note(app.book, "A very long name " * 12).id
    for note in (app.note, app.other, long):
        app.repo.bin_note(note)
    for number in range(8):
        app.repo.bin_note(app.repo.create_note(app.book, f"Note {number}").id)
    app.window.resize(width, 600)
    home = app.home()
    assert home.bin_button.geometry().right() < home.new_button.geometry().left()
    assert home.new_button.geometry().right() <= home.width()
    popup = app.open_bin()
    assert app.window.rect().contains(popup.geometry())
    for row in popup.rows:
        inside = row.mapTo(popup, row.rect().bottomRight()).x()
        assert inside <= popup.width() and row.delete_button.geometry().right() <= row.width()
        assert row.left_label.width() >= row.left_label.sizeHint().width()
    for _ in popup.rows[1:]:
        QTest.keyClick(focus(), Key.Key_Down)
    last = popup.rows[-1]
    assert focus() is last  # in view: the list follows the keyboard
    view = popup.scroll_area.viewport()
    assert view.rect().contains(last.mapTo(view, last.rect().center()))


def test_each_item_says_what_it_is(app: Bin) -> None:
    """To a screen reader, the row and its buttons."""
    app.repo.bin_note(app.note)
    row = app.open_bin().rows[0]
    assert isinstance(row, BinRow)
    assert row.accessibleName() == "Cells, Note in Biology, deleted today, 30 days left"
    assert row.restore_button.accessibleName() == "Restore Cells"
    assert row.delete_button.accessibleName() == "Delete Cells for good"
    assert isinstance(row.restore_button, QPushButton)

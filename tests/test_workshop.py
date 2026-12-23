"""Task 8.7: the Workshop screen. Real clicks and keys, and where the focus ends up."""

from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.model import NodeType
from notes_helper.core.settings_defs import WorkshopTool
from notes_helper.db import Repository, connect
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import BACK_TO_WORKSHOP, MainWindow
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.side_rail import NOTEBOOKS, SETTINGS, WORKSHOP, SideRail
from notes_helper.ui.workshop.screen import NotebookRow, WorkshopScreen

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
FLASHCARDS, MAPS, GRAPHS = WorkshopTool


def _window(qtbot: QtBot, folder: Path) -> MainWindow:
    db_path = folder / "library.db"
    repo = Repository(connect(db_path))
    settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
    win = MainWindow(
        ImportScreen(repo, db_path, folder),
        notebooks_screen=NotebooksScreen(repo, folder, settings=settings),
    )
    qtbot.addWidget(win)
    win.show()
    qtbot.waitExposed(win)
    win.activateWindow()
    qtbot.waitUntil(win.isActiveWindow)
    return win


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> MainWindow:
    return _window(qtbot, tmp_path)


def _repo(window: MainWindow) -> Repository:
    assert window.notebooks_screen is not None
    return window.notebooks_screen.repo


def _rail(window: MainWindow) -> SideRail:
    assert window.side_rail is not None
    return window.side_rail


def _reader(window: MainWindow) -> ReaderScreen:
    assert window.reader is not None
    return window.reader


def _workshop(window: MainWindow) -> WorkshopScreen:
    """The Workshop, which must be the screen shown, with its rail icon lit."""
    page = window.current_page()
    assert isinstance(page, WorkshopScreen)
    assert _rail(window).current() == WORKSHOP
    return page


def _click(widget: QWidget) -> None:
    assert widget.isVisible() and widget.isEnabled()
    QTest.mouseClick(widget, LEFT)


def _press_workshop(window: MainWindow) -> None:
    _click(_rail(window).button(WORKSHOP))


def _focus() -> QWidget | None:
    return QApplication.focusWidget()


def _focused() -> QWidget:
    focus = QApplication.focusWidget()
    assert focus is not None
    return focus


def _note(window: MainWindow, notebook_id: int, title: str, lines: int = 80) -> tuple[int, int]:
    """A note with a chapter of ``lines`` lines: (note id, the third line's node id)."""
    repo = _repo(window)
    note = repo.create_note(notebook_id, title)
    chapter = repo.add_node(note.id, NodeType.CHAPTER, title)
    ids = [
        repo.add_node(note.id, NodeType.LINE, f"Line {n}", parent_id=chapter.id).id
        for n in range(lines)
    ]
    return note.id, ids[2]


def _editing(window: MainWindow, qtbot: QtBot) -> tuple[ReaderScreen, int, int]:
    """Biology's note in edit mode, "Line 2" being typed in as "Line X2" with the cursor
    before the 2: (reader, notebook id, note id)."""
    book = _repo(window).create_notebook("Biology")
    note_id, line = _note(window, book.id, "Cells")
    window.open_notebook(book.id, note_id)
    reader = _reader(window)
    reader.enter_edit_mode()
    assert reader.editor is not None
    reader.note_view.edit(line, 5)
    inline = reader.note_view.editor
    assert inline is not None and inline.hasFocus()
    QTest.keyClicks(inline, "X")
    assert _text(reader, line) == "Line X2"
    return reader, book.id, line


def _text(reader: ReaderScreen, node_id: int) -> str:
    assert reader.editor is not None
    return reader.editor.tree[node_id].content


# The overview, from Home


def test_the_rail_has_workshop_right_below_notebooks(window: MainWindow) -> None:
    rail = _rail(window)
    keys = (NOTEBOOKS, WORKSHOP, SETTINGS)
    tops = [rail.button(key).geometry().top() for key in keys]
    assert tops == sorted(tops) and tops[1] - tops[0] < 80
    assert rail.help_button.geometry().top() > tops[1]
    assert rail.button(WORKSHOP).toolTip() == rail.button(WORKSHOP).accessibleName() == "Workshop"


def test_the_rail_opens_the_workshop_with_only_the_keyboard(window: MainWindow) -> None:
    rail = _rail(window)
    rail.button(NOTEBOOKS).setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(_focused(), Qt.Key.Key_Tab)
    assert _focus() is rail.button(WORKSHOP)
    assert window.current_page() is window.notebooks_screen  # only the focus moved
    QTest.keyClick(_focused(), Qt.Key.Key_Space)
    assert _workshop(window).isAncestorOf(_focused())


def test_from_home_it_lists_every_notebook_but_getting_started(window: MainWindow) -> None:
    repo, home = _repo(window), window.notebooks_screen
    for name in ("Biology", "Physics", "Maths"):
        repo.create_notebook(name)
    window.open_getting_started()
    _click(_rail(window).button(NOTEBOOKS))
    assert home is not None and len(repo.list_notebooks()) == 4
    _press_workshop(window)
    shop = _workshop(window)
    assert shop.notebook_id is None and shop.title_label.isVisible()
    assert [r.notebook_id for r in shop.rows] == [c.notebook_id for c in home.cards()]
    assert {r.name_label.full_text() for r in shop.rows} == {"Biology", "Physics", "Maths"}
    assert {r.status_label.text() for r in shop.rows} == {"No cards yet"}
    assert shop.review_button.isVisible() and not shop.review_button.isEnabled()
    assert not shop.back_button.isVisible()  # there is no note to go back to
    assert _focus() is shop.rows[0]


def test_a_search_or_tag_filter_on_home_hides_nothing_here(window: MainWindow) -> None:
    home = window.notebooks_screen
    assert home is not None
    _repo(window).create_notebook("Biology")
    _repo(window).create_notebook("Physics")
    home.reload()
    home.search.setText("bio")
    _press_workshop(window)
    assert len(_workshop(window).rows) == 2


def test_without_notebooks_it_leads_to_the_notebooks_screen(window: MainWindow) -> None:
    _press_workshop(window)
    shop = _workshop(window)
    assert not shop.rows and _focus() is shop.notebooks_button
    QTest.keyClick(shop.notebooks_button, Qt.Key.Key_Return)
    assert window.current_page() is window.notebooks_screen
    assert _rail(window).current() == NOTEBOOKS and _focus() is not None


@pytest.mark.parametrize("key", [None, Qt.Key.Key_Return, Qt.Key.Key_Space])
def test_a_row_opens_its_notebook_and_the_breadcrumb_leads_back(
    window: MainWindow, key: Qt.Key | None
) -> None:
    for name in ("Biology", "Physics"):
        _repo(window).create_notebook(name)
    _press_workshop(window)
    shop = _workshop(window)

    def press(widget: QWidget) -> None:
        if key is None:
            _click(widget)
        else:
            widget.setFocus()
            QTest.keyClick(widget, key)

    row = shop.rows[1]
    press(row)
    assert shop.notebook_id == row.notebook_id
    assert shop.crumb_button.isVisible() and not shop.title_label.isVisible()
    assert shop.name_label.full_text() == row.name_label.full_text()
    assert shop.empty_page.isVisible() and shop.empty_page.title_label.text() == "No cards yet"
    assert not shop.review_button.isVisible() and not shop.back_button.isVisible()
    assert _focus() is shop.tool_buttons[FLASHCARDS]
    press(shop.crumb_button)
    assert shop.notebook_id is None and shop.rows_area.isVisible()
    assert _focus() is row  # the notebook just left


def test_a_click_anywhere_on_a_row_opens_it(window: MainWindow) -> None:
    _repo(window).create_notebook("Biology")
    _press_workshop(window)
    shop = _workshop(window)
    row = shop.rows[0]
    window_handle = window.windowHandle()
    middle = row.name_label.mapTo(window, row.name_label.rect().center())
    QTest.mouseClick(window_handle, LEFT, Qt.KeyboardModifier.NoModifier, middle)
    assert shop.notebook_id == row.notebook_id


def test_the_last_of_many_notebooks_is_reached_with_the_keyboard(
    qtbot: QtBot, window: MainWindow
) -> None:
    for n in range(20):
        _repo(window).create_notebook(f"Notebook {n}")
    _press_workshop(window)
    shop = _workshop(window)
    for expected in shop.rows[1:]:
        QTest.keyClick(_focused(), Qt.Key.Key_Tab)
        assert _focus() is expected
    viewport = shop.rows_area.viewport()
    qtbot.waitUntil(lambda: not shop.rows[-1].visibleRegion().isEmpty())
    assert viewport.rect().contains(shop.rows[-1].mapTo(viewport, shop.rows[-1].rect().center()))
    QTest.keyClick(shop.rows[-1], Qt.Key.Key_Return)
    _click(shop.crumb_button)
    assert _focus() is shop.rows[-1]
    assert not shop.rows[-1].visibleRegion().isEmpty()


def test_a_long_name_does_not_push_the_buttons_out(qtbot: QtBot, window: MainWindow) -> None:
    book = _repo(window).create_notebook("Computer organisation and architecture " * 6)
    note_id, _line = _note(window, book.id, "One")
    window.resize(960, 600)
    window.open_notebook(book.id, note_id)
    _press_workshop(window)
    shop = _workshop(window)
    qtbot.wait(20)
    assert window.width() == 960
    assert shop.back_button.geometry().right() <= shop.width()
    assert "…" in shop.name_label.text()
    _click(shop.crumb_button)
    assert "…" in shop.rows[0].name_label.text()
    assert shop.rows[0].status_label.isVisible()


# The switch


def test_the_switch_changes_tool_with_the_mouse_and_the_keyboard(window: MainWindow) -> None:
    _repo(window).create_notebook("Biology")
    _press_workshop(window)
    shop = _workshop(window)
    _click(shop.tool_buttons[MAPS])
    assert shop.tool is MAPS and _focus() is shop.tool_buttons[MAPS]
    assert shop.rows[0].status_label.text() == "No boards yet"
    assert not shop.review_button.isVisible()
    assert shop.tool_pill.rect().toRect() == shop.tool_buttons[MAPS].geometry()
    QTest.keyClick(shop.tool_buttons[MAPS], Qt.Key.Key_Tab)
    assert _focus() is shop.tool_buttons[GRAPHS]
    QTest.keyClick(shop.tool_buttons[GRAPHS], Qt.Key.Key_Return)
    # One page for the whole app: no notebooks to choose from.
    assert shop.tool is GRAPHS and shop.graph_page is not None and shop.graph_page.isVisible()
    assert not shop.rows_area.isVisible() and _focus() is shop.tool_buttons[GRAPHS]
    shop.tool_buttons[FLASHCARDS].setFocus()
    QTest.keyClick(shop.tool_buttons[FLASHCARDS], Qt.Key.Key_Space)
    assert shop.tool is FLASHCARDS and shop.rows_area.isVisible()


def test_a_click_on_the_tool_in_use_leaves_it_chosen(window: MainWindow) -> None:
    _press_workshop(window)
    shop = _workshop(window)
    _click(shop.tool_buttons[FLASHCARDS])
    assert shop.tool is FLASHCARDS
    assert [b.isChecked() for b in shop.tool_buttons.values()] == [True, False, False]
    assert shop.tool_pill.rect().toRect() == shop.tool_buttons[FLASHCARDS].geometry()


def test_the_tool_stays_when_the_notebook_changes_and_after_a_restart(
    qtbot: QtBot, tmp_path: Path
) -> None:
    window = _window(qtbot, tmp_path)
    _repo(window).create_notebook("Biology")
    _press_workshop(window)
    shop = _workshop(window)
    _click(shop.tool_buttons[MAPS])
    _click(shop.rows[0])
    assert shop.tool is MAPS and shop.empty_page.title_label.text() == "No boards yet"
    _click(shop.crumb_button)
    assert shop.tool is MAPS
    window.prefs.reset()  # Reset to defaults is for settings: this is not one
    window.close()
    again = _window(qtbot, tmp_path)
    assert again.prefs.get(store.WORKSHOP_TOOL) is MAPS
    _press_workshop(again)
    assert _workshop(again).tool_buttons[MAPS].isChecked()


# From a notebook, and back to notes


def test_from_a_note_it_opens_that_notebook_and_goes_back_to_the_same_place(
    qtbot: QtBot, window: MainWindow
) -> None:
    repo = _repo(window)
    repo.create_notebook("Physics")
    book = repo.create_notebook("Biology")
    _note(window, book.id, "First")
    note_id, _line = _note(window, book.id, "Second")
    window.open_notebook(book.id, note_id)
    reader = _reader(window)
    reader.sidebar.set_open(False)
    bar = reader.note_view.verticalScrollBar()
    qtbot.waitUntil(lambda: bar.maximum() > 200)
    qtbot.wait(200)
    row = reader.note_view.visible_rows()[4]
    reader.note_view.focus_row(row)
    bar.setValue(200)
    before = _focus()
    _press_workshop(window)
    shop = _workshop(window)
    assert shop.notebook_id == book.id and shop.name_label.full_text() == "Biology"
    assert _focus() is shop.tool_buttons[FLASHCARDS]
    _click(shop.crumb_button)
    _click(next(r for r in shop.rows if r.notebook_id != book.id))  # look at Physics
    assert shop.back_button.isVisible()  # and still back to the Biology note
    QTest.keyClick(shop.back_button, Qt.Key.Key_Return)
    assert window.current_page() is reader and _rail(window).current() == NOTEBOOKS
    assert reader.notebook_id == book.id and reader.note_id == note_id
    assert not reader.sidebar.is_open and not reader.is_editing()
    qtbot.wait(50)
    assert bar.value() == 200 and before is not None and _focus() is before


def test_from_an_empty_notebook_back_to_notes_goes_to_its_add_button(window: MainWindow) -> None:
    book = _repo(window).create_notebook("Biology")
    window.open_notebook(book.id)
    _press_workshop(window)
    shop = _workshop(window)
    assert shop.notebook_id == book.id
    _click(shop.back_button)
    reader = _reader(window)
    assert window.current_page() is reader and reader.notebook_id == book.id
    assert reader.isAncestorOf(_focused())


def test_from_getting_started_it_shows_every_notebook_and_goes_back(window: MainWindow) -> None:
    _repo(window).create_notebook("Biology")
    window.open_getting_started()
    reader = _reader(window)
    guide, note = reader.notebook_id, reader.note_id
    _press_workshop(window)
    shop = _workshop(window)
    assert shop.notebook_id is None and len(shop.rows) == 1
    _click(shop.back_button)
    assert window.current_page() is reader
    assert (reader.notebook_id, reader.note_id) == (guide, note)
    assert reader.close_guide_button.isVisible()  # closing the guide still goes Home
    _click(reader.close_guide_button)
    assert window.current_page() is window.notebooks_screen


def test_workshop_again_shows_every_notebook(window: MainWindow) -> None:
    book = _repo(window).create_notebook("Biology")
    window.open_notebook(book.id)
    _press_workshop(window)
    assert _workshop(window).notebook_id == book.id
    _press_workshop(window)
    shop = _workshop(window)
    assert shop.notebook_id is None and shop.back_button.isVisible()
    focus = _focus()
    assert isinstance(focus, NotebookRow) and focus.notebook_id == book.id


# In edit mode: nothing is asked, and the edit stays as it is


@pytest.mark.parametrize("autosave", [True, False], ids=["autosave", "no autosave"])
def test_an_edit_stays_open_behind_the_workshop(
    qtbot: QtBot, window: MainWindow, autosave: bool
) -> None:
    window.prefs.set(store.AUTOSAVE, autosave)
    reader, book_id, line = _editing(window, qtbot)
    session, inline = reader.editor, reader.note_view.editor
    assert inline is not None
    cursor = inline.textCursor().position()
    _press_workshop(window)
    shop = _workshop(window)  # at once: no pop-up in the way
    assert shop.notebook_id == book_id
    for tool in (MAPS, GRAPHS, FLASHCARDS):
        _click(shop.tool_buttons[tool])
    assert reader.note_id is not None
    assert _repo(window).load_draft(reader.note_id) is not None  # safe from a crash
    _click(shop.back_button)
    assert window.current_page() is reader and reader.is_editing()
    assert reader.editor is session and _focus() is inline
    assert inline.textCursor().position() == cursor
    QTest.keyClicks(inline, "Y")  # straight on with typing, no click needed
    assert _text(reader, line) == "Line XY2"
    QTest.keyClick(inline, Qt.Key.Key_Z, CTRL)
    QTest.keyClick(_focused(), Qt.Key.Key_Z, CTRL)
    assert _text(reader, line) == "Line 2"  # the undo history goes back past the visit


def test_opened_with_the_keyboard_the_focus_still_goes_back_to_the_edit(
    qtbot: QtBot, window: MainWindow
) -> None:
    reader, _book, _line = _editing(window, qtbot)
    inline = reader.note_view.editor
    button = _rail(window).button(WORKSHOP)
    button.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(button, Qt.Key.Key_Space)
    shop = _workshop(window)
    QTest.keyClick(shop.back_button, Qt.Key.Key_Space)
    assert reader.is_editing() and _focus() is inline


def test_save_and_cancel_still_work_after_the_workshop(qtbot: QtBot, window: MainWindow) -> None:
    reader, _book, line = _editing(window, qtbot)
    for save, wanted in ((True, "Line X2"), (False, "Line X2")):
        if not reader.is_editing():
            reader.enter_edit_mode()
            reader.note_view.edit(line, 0)
            QTest.keyClicks(_focused(), "Z")
            assert _text(reader, line) == "ZLine X2"
        _press_workshop(window)
        _click(_workshop(window).back_button)
        if save:
            QTest.keyClick(_focused(), Qt.Key.Key_S, CTRL)
        else:
            assert reader.cancel_edits()
        assert not reader.is_editing()
        node = _repo(window).get_node(line)
        assert node is not None and node.content == wanted


def test_an_untouched_new_note_is_still_there_after_the_workshop(window: MainWindow) -> None:
    book = _repo(window).create_notebook("Biology")
    window.open_notebook(book.id)
    reader = _reader(window)
    reader.new_note()
    note_id = reader.note_id
    assert reader.is_new_note()
    _press_workshop(window)
    _click(_workshop(window).back_button)
    assert reader.note_id == note_id and reader.is_editing()
    _press_workshop(window)
    _click(_rail(window).button(NOTEBOOKS))  # leaving for good drops it, as before
    assert _repo(window).list_notes(book.id) == []


@pytest.mark.parametrize("autosave", [True, False], ids=["autosave", "no autosave"])
def test_notebooks_from_the_workshop_ends_the_edit_as_from_the_note(
    qtbot: QtBot, window: MainWindow, autosave: bool
) -> None:
    window.prefs.set(store.AUTOSAVE, autosave)
    reader, book_id, line = _editing(window, qtbot)
    note_id = reader.note_id
    assert note_id is not None
    _press_workshop(window)
    _click(_rail(window).button(NOTEBOOKS))
    assert window.current_page() is window.notebooks_screen and not reader.is_editing()
    assert (_repo(window).load_draft(note_id) is not None) is autosave
    window.open_notebook(book_id, note_id)
    assert reader.is_editing() is autosave
    if autosave:
        assert _text(reader, line) == "Line X2"


# Settings, Help and a PDF, from the Workshop


def test_settings_closes_back_to_the_workshop(window: MainWindow) -> None:
    book = _repo(window).create_notebook("Biology")
    note_id, _line = _note(window, book.id, "Cells")
    window.open_notebook(book.id, note_id)
    _press_workshop(window)
    shop = _workshop(window)
    _click(shop.tool_buttons[MAPS])
    rail = _rail(window)
    _click(rail.button(SETTINGS))
    assert window.settings_shown() and BACK_TO_WORKSHOP in rail.button(SETTINGS).toolTip()
    _click(rail.button(SETTINGS))
    assert _workshop(window) is shop
    assert shop.notebook_id == book.id and shop.tool is MAPS
    assert _focus() is shop.tool_buttons[MAPS]
    _click(shop.back_button)  # still knows the note
    assert window.current_page() is window.reader and _reader(window).note_id == note_id


def test_settings_from_the_workshop_keeps_the_draft_of_an_edit(
    qtbot: QtBot, window: MainWindow
) -> None:
    reader, _book, line = _editing(window, qtbot)
    _press_workshop(window)
    window.open_settings()
    window.leave_settings()
    _click(_workshop(window).back_button)
    assert reader.is_editing() and _text(reader, line) == "Line X2"
    assert reader.isAncestorOf(_focused())


def test_closing_getting_started_goes_back_to_the_workshop(window: MainWindow) -> None:
    book = _repo(window).create_notebook("Biology")
    note_id, _line = _note(window, book.id, "Cells")
    window.open_notebook(book.id, note_id)
    _press_workshop(window)
    window.open_getting_started()
    reader = _reader(window)
    assert BACK_TO_WORKSHOP in reader.close_guide_button.toolTip()
    _click(reader.close_guide_button)
    shop = _workshop(window)
    assert shop.notebook_id == book.id
    _click(shop.back_button)
    assert (reader.notebook_id, reader.note_id) == (book.id, note_id)


def test_a_notebook_gone_meanwhile_leaves_no_dead_buttons(window: MainWindow) -> None:
    repo = _repo(window)
    repo.create_notebook("Physics")
    book = repo.create_notebook("Biology")
    window.open_notebook(book.id)
    _press_workshop(window)
    window.open_settings()
    repo.delete_notebook(book.id)
    window.leave_settings()
    shop = _workshop(window)
    assert shop.notebook_id is None and not shop.back_button.isVisible()
    assert shop.rows_area.isVisible() and shop.isAncestorOf(_focused())


def test_the_guide_made_again_still_leads_somewhere(window: MainWindow) -> None:
    _repo(window).create_notebook("Biology")
    window.open_getting_started()
    _press_workshop(window)  # back to notes would go to this guide
    window.open_getting_started()  # which is thrown away and made again here
    _click(_reader(window).close_guide_button)
    shop = _workshop(window)
    if shop.back_button.isVisible():  # the new guide has the old one's id
        _click(shop.back_button)
        assert window.current_page() is window.reader
    assert _focused() is not None


def test_back_from_import_returns_to_the_workshop(qtbot: QtBot, window: MainWindow) -> None:
    reader, book_id, line = _editing(window, qtbot)
    _press_workshop(window)
    window.show_import()  # as a PDF dropped on the window does
    screen = window.import_screen
    assert screen is not None and _rail(window).current() == NOTEBOOKS
    _click(screen.back_button)
    shop = _workshop(window)
    assert shop.notebook_id == book_id
    _click(shop.back_button)
    assert reader.is_editing() and _text(reader, line) == "Line X2"

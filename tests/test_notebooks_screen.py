"""The Notebooks screen, its card menu and the Change cover pop-up (ui/library)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QColor, QContextMenuEvent, QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from animated_images import animated_gif
from notes_helper.core.dates import short_day_text
from notes_helper.core.library import NotebookSort
from notes_helper.core.model import NodeType
from notes_helper.core.settings_defs import CardSize
from notes_helper.db import Repository, connect
from notes_helper.db.files import note_dir
from notes_helper.ui import animation
from notes_helper.ui.library.cover_dialog import (
    EMPTY_GALLERY_TEXT,
    PREVIEW_SIZE,
    ChangeCoverPopup,
)
from notes_helper.ui.library.cover_gallery import VIDEO_MESSAGE
from notes_helper.ui.library.notebook_card import (
    CARD_BORDER,
    CARD_SHAPES,
    CHANGE_COVER,
    DELETE,
    DUPLICATE,
    RENAME,
)
from notes_helper.ui.library.notebooks_screen import (
    SORT_SETTING,
    NotebooksScreen,
    no_match_text,
)
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.overlay import ConfirmPopup, NamePopup, PopupOverlay, popup_open

WAIT_MS = 3_000


@dataclass
class Library:
    folder: Path
    repo: Repository
    screen: NotebooksScreen
    window: MainWindow

    def ids(self) -> list[int]:
        return [card.notebook_id for card in self.screen.cards()]

    def names(self) -> list[str]:
        return [card.summary.notebook.name for card in self.screen.cards()]


@pytest.fixture(autouse=True)
def in_front(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(animation, "app_in_front", lambda: True)


@pytest.fixture
def library(qtbot: QtBot, tmp_path: Path) -> Iterator[Library]:
    repo = Repository(connect(tmp_path / "library.db"))
    screen = NotebooksScreen(repo, tmp_path)
    window = MainWindow(notebooks_screen=screen)
    qtbot.addWidget(window)
    window.show()
    qtbot.waitExposed(window)
    yield Library(tmp_path, repo, screen, window)
    for overlay in window.findChildren(PopupOverlay):
        overlay.popup.reject()


def _wait_closed(qtbot: QtBot, library: Library) -> None:
    qtbot.waitUntil(lambda: not popup_open(library.window), timeout=WAIT_MS)


def _photo(path: Path, colour: str = "#336699") -> Path:
    image = QImage(64, 48, QImage.Format.Format_RGB32)
    image.fill(QColor(colour))
    assert image.save(str(path))
    return path


# The grid


def test_cards_show_name_date_notes_and_figures(qtbot: QtBot, library: Library) -> None:
    repo = library.repo
    full = repo.create_notebook("Computer")
    note = repo.create_note(full.id, "Lecture 1")
    repo.add_node(note.id, NodeType.IMAGE, "Diagram")
    repo.add_node(note.id, NodeType.IMAGE, "Chart")
    empty = repo.create_notebook("Empty")
    library.screen.reload()
    assert library.screen.count_pill.text() == "2 notebooks"
    card = library.screen.card(full.id)
    assert card is not None
    assert card.name_label.full_text() == "Computer"
    assert "1 note" in card.accessibleName()
    assert card.tag_pills == [] and card.more_tags_pill.isHidden()  # task 8.15: no counts
    blank = library.screen.card(empty.id)
    assert blank is not None
    assert "0 notes" in blank.accessibleName()
    today = short_day_text(datetime.now(UTC))
    assert blank.about_label.full_text() == f"0 notes  ·  Changed {today}"  # task 9.6
    assert not blank.cover.shows_picture()


def _rows(library: Library) -> list[list[int]]:
    """The cards' widths, row by row (cards on a row share their top)."""
    rows: dict[int, list[int]] = {}
    for card in library.screen.cards():
        rows.setdefault(card.y(), []).append(card.width())
    return [rows[y] for y in sorted(rows)]


@pytest.mark.parametrize(
    ("size", "window_width", "per_row", "narrowed"),
    [
        (CardSize.COMPACT, 1536, [5, 1], True),  # task 9.6: cards narrow so five fit
        (CardSize.COMPACT, 1440, [4, 2], False),  # four at full size
        (CardSize.COMPACT, 960, [3, 3], True),
        (CardSize.LARGE, 1536, [4, 2], False),  # task 9.18: as in version 1.3
        (CardSize.LARGE, 960, [2, 2, 2], False),
    ],
)
def test_cards_narrow_to_fit_one_more_on_a_row(
    qtbot: QtBot,
    library: Library,
    size: CardSize,
    window_width: int,
    per_row: list[int],
    narrowed: bool,
) -> None:
    shape = CARD_SHAPES[size]
    library.screen.set_card_size(size)
    for n in range(6):
        library.repo.create_notebook(f"Notebook {n}")
    library.screen.reload()
    library.window.resize(window_width, 900)
    qtbot.waitUntil(lambda: [len(row) for row in _rows(library)] == per_row, timeout=WAIT_MS)
    widths = {card.width() for card in library.screen.cards()}
    assert len(widths) == 1  # every card the same width
    width = widths.pop()
    assert shape.min_width <= width <= shape.size.width()
    assert (width < shape.size.width()) is narrowed
    grid = library.screen._grid_host
    for card in library.screen.cards():
        assert card.height() == shape.size.height()
        assert card.geometry().right() < grid.width()  # nothing cut off at the right
        # The cover follows the card; the border is there once the app is styled.
        beside = card.width() - card.cover.width() - 2 * shape.margin
        assert beside in (0, 2 * CARD_BORDER)


def test_empty_library_says_what_the_app_does(library: Library) -> None:
    screen = library.screen
    assert not screen.intro_box.isHidden() and screen.no_match_row.isHidden()
    assert not screen.intro_new_button.isHidden()


def test_search_filters_cards(qtbot: QtBot, library: Library) -> None:
    for name in ("Computer", "computer organisation", "Biology"):
        library.repo.create_notebook(name)
    library.screen.reload()
    library.screen.search.setText("COMPUTER")
    assert sorted(library.names()) == ["Computer", "computer organisation"]
    library.screen.search.setText("chemistry")
    assert library.names() == []
    # Said once the notes were searched too, after a pause in typing (task 8.23).
    qtbot.waitUntil(lambda: not library.screen.no_match_row.isHidden(), timeout=WAIT_MS)
    assert library.screen.empty_label.text() == no_match_text("chemistry", in_notes=True)
    assert library.screen.count_pill.text() == "3 notebooks"
    library.screen.search.clear()
    assert len(library.names()) == 3 and library.screen.no_match_row.isHidden()


def test_sort_orders_cards_and_is_remembered(qtbot: QtBot, tmp_path: Path) -> None:
    repo = Repository(connect())
    for name in ("beta", "Alpha", "gamma"):
        repo.create_notebook(name)
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    screen = NotebooksScreen(repo, tmp_path, settings=settings)
    qtbot.addWidget(screen)
    assert screen.sort is NotebookSort.LAST_CHANGED
    actions = [a.text() for a in screen.sort_menu.actions() if a.isCheckable()]
    assert actions == ["Search in notes", "Last changed", "Name", "Date created"]
    screen.set_sort(NotebookSort.NAME)
    assert [c.summary.notebook.name for c in screen.cards()] == ["Alpha", "beta", "gamma"]
    settings.sync()
    assert settings.value(SORT_SETTING) == "name"
    again = NotebooksScreen(repo, tmp_path, settings=settings)
    qtbot.addWidget(again)
    assert again.sort is NotebookSort.NAME
    assert [c.summary.notebook.name for c in again.cards()] == ["Alpha", "beta", "gamma"]


def test_clicking_a_card_opens_its_notebook(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("Computer")
    library.repo.create_note(book.id, "Lecture 1")
    library.screen.reload()
    card = library.screen.card(book.id)
    assert card is not None
    with qtbot.waitSignal(library.screen.open_requested, timeout=WAIT_MS) as opened:
        QTest.mouseClick(card, Qt.MouseButton.LeftButton, pos=QPoint(40, 40))
    assert opened.args == [book.id]
    page = library.window.reader
    assert page is not None and library.window.current_page() is page
    assert page.title_label.text() == "Computer"
    assert page.sidebar.title_label.text() == "Notes"
    assert page.sidebar.entry_texts() == ["Lecture 1"]


def test_enter_opens_a_card(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("Computer")
    library.screen.reload()
    card = library.screen.card(book.id)
    assert card is not None
    card.setFocus()
    with qtbot.waitSignal(library.screen.open_requested, timeout=WAIT_MS):
        QTest.keyClick(card, Qt.Key.Key_Return)


# New notebook


def _name_popup(library: Library) -> NamePopup:
    overlays = library.window.findChildren(PopupOverlay)
    assert overlays
    popup = overlays[-1].popup
    assert isinstance(popup, NamePopup)
    return popup


def test_new_notebook_button_creates_and_opens(qtbot: QtBot, library: Library) -> None:
    QTest.mouseClick(library.screen.new_button, Qt.MouseButton.LeftButton)
    popup = _name_popup(library)
    assert popup.name_edit.text() == "Untitled notebook" and popup.name_edit.hasSelectedText()
    QTest.keyClicks(popup.name_edit, "Maths")
    with qtbot.waitSignal(library.screen.open_requested, timeout=WAIT_MS) as opened:
        QTest.keyClick(popup.name_edit, Qt.Key.Key_Return)
    [book] = library.repo.list_notebooks()
    assert book.name == "Maths" and opened.args == [book.id]
    page = library.window.reader
    assert page is not None and library.window.current_page() is page
    assert page.drop_zone.isVisible()
    _wait_closed(qtbot, library)
    library.window.show_notebooks()
    card = library.screen.card(book.id)
    assert card is not None
    assert "0 notes" in card.accessibleName()


def test_ctrl_n_opens_new_notebook_and_cancel_adds_nothing(qtbot: QtBot, library: Library) -> None:
    library.screen.new_button.setFocus()
    QTest.keyClick(library.screen.new_button, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)
    popup = _name_popup(library)
    QTest.keyClick(popup.name_edit, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)
    assert len(library.window.findChildren(PopupOverlay)) == 1  # not a second one
    QTest.keyClick(popup.name_edit, Qt.Key.Key_Escape)
    _wait_closed(qtbot, library)
    assert library.repo.list_notebooks() == []


def test_blank_name_makes_untitled_notebook(qtbot: QtBot, library: Library) -> None:
    popup = library.screen.new_notebook()
    popup.name_edit.clear()
    popup.accept()
    assert [b.name for b in library.repo.list_notebooks()] == ["Untitled notebook"]


def test_new_notebook_survives_restart(qtbot: QtBot, library: Library) -> None:
    popup = library.screen.new_notebook()
    popup.name_edit.setText("Physics")
    popup.accept()
    reopened = Repository(connect(library.folder / "library.db"))
    assert [b.name for b in reopened.list_notebooks()] == ["Physics"]


# Card menu


def test_menu_opens_from_button_and_keys(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("Computer")
    library.screen.reload()
    card = library.screen.card(book.id)
    assert card is not None
    QTest.mouseClick(card.menu_button, Qt.MouseButton.LeftButton)
    menu = card.menu
    assert menu is not None and menu.isVisible()
    labels = [b.text() for b in menu.buttons.values()]
    assert labels == [
        "Rename and initials…",
        "Change cover",
        "Colour",
        "Font…",
        "Edit tags…",
        "Duplicate",
        "Delete notebook",
    ]
    QTest.keyClick(menu, Qt.Key.Key_Down)
    with qtbot.waitSignal(card.action_chosen, timeout=WAIT_MS) as chosen:
        QTest.keyClick(menu, Qt.Key.Key_Return)
    assert chosen.args == [CHANGE_COVER, book.id]
    assert card.menu is None
    for overlay in library.window.findChildren(PopupOverlay):
        overlay.popup.reject()
    _wait_closed(qtbot, library)
    card.setFocus()
    QTest.keyClick(card, Qt.Key.Key_F10, Qt.KeyboardModifier.ShiftModifier)
    assert card.menu is not None
    QTest.keyClick(card.menu, Qt.Key.Key_Escape)
    assert card.menu is None


def test_right_click_opens_the_menu_at_the_pointer(library: Library) -> None:
    book = library.repo.create_notebook("Computer")
    library.screen.reload()
    card = library.screen.card(book.id)
    assert card is not None
    local = QPoint(60, 120)
    point = card.mapToGlobal(local)
    QApplication.sendEvent(card, QContextMenuEvent(QContextMenuEvent.Reason.Mouse, local, point))
    menu = card.menu
    assert menu is not None and menu.pos() == point
    menu.close()
    # From the keyboard (the Menu key), it opens under the ⋮ button as before.
    QApplication.sendEvent(card, QContextMenuEvent(QContextMenuEvent.Reason.Keyboard, local, point))
    menu = card.menu
    assert menu is not None
    below = card.menu_button.mapToGlobal(QPoint(0, card.menu_button.height() + 8))
    assert menu.pos() == below
    menu.close()


def test_rename(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("Computer")
    library.screen.reload()
    popup = library.screen.rename(book.id)
    assert popup is not None and popup.name_edit.text() == "Computer"
    popup.name_edit.setText("  Computer Systems ")
    popup.accept()
    assert library.names() == ["Computer Systems"]
    _wait_closed(qtbot, library)
    blank = library.screen.rename(book.id)
    assert blank is not None
    blank.name_edit.clear()
    blank.accept()  # a blank name changes nothing
    assert library.names() == ["Computer Systems"]


def test_duplicate_copies_the_notebook(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("Computer")
    note = library.repo.create_note(book.id, "Lecture 1")
    folder = note_dir(library.folder, note.id)
    folder.mkdir(parents=True)
    (folder / "source.pdf").write_bytes(b"%PDF")
    library.screen.reload()
    card = library.screen.card(book.id)
    assert card is not None
    card.action_chosen.emit(DUPLICATE, book.id)
    assert sorted(library.names()) == ["Computer", "Computer (copy)"]
    [copy] = [b for b in library.repo.list_notebooks() if b.id != book.id]
    [copied_note] = library.repo.list_notes(copy.id)
    assert (note_dir(library.folder, copied_note.id) / "source.pdf").is_file()
    assert QApplication.focusWidget() is library.screen.card(copy.id)
    card = library.screen.card(book.id)
    assert card is not None
    card.action_chosen.emit(DUPLICATE, book.id)  # task 7.10: numbered, not a second "(copy)"
    assert sorted(library.names()) == ["Computer", "Computer (copy 2)", "Computer (copy)"]


def test_delete_asks_first(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("Computer")
    library.repo.create_note(book.id, "Lecture 1")
    library.screen.reload()
    card = library.screen.card(book.id)
    assert card is not None
    card.action_chosen.emit(DELETE, book.id)
    popup = library.window.findChildren(PopupOverlay)[-1].popup
    assert isinstance(popup, ConfirmPopup)
    assert "1 note" in popup.message_label.text()
    popup.reject()
    _wait_closed(qtbot, library)
    assert library.names() == ["Computer"]
    confirm = library.screen.delete(book.id)
    assert confirm is not None
    confirm.accept()
    assert library.names() == [] and library.repo.list_notebooks() == []


def test_rename_from_the_menu_signal(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("Computer")
    library.screen.reload()
    card = library.screen.card(book.id)
    assert card is not None
    card.action_chosen.emit(RENAME, book.id)
    assert _name_popup(library).name_edit.text() == "Computer"


# Change cover


def _cover_popup(library: Library, notebook_id: int) -> ChangeCoverPopup:
    popup = library.screen.change_cover(notebook_id)
    assert popup is not None
    return popup


def test_uploaded_cover_is_saved_and_survives_restart(
    qtbot: QtBot, library: Library, tmp_path_factory: pytest.TempPathFactory
) -> None:
    book = library.repo.create_notebook("Computer")
    library.screen.reload()
    original = _photo(tmp_path_factory.mktemp("pictures") / "photo.png")
    popup = _cover_popup(library, book.id)
    assert popup.empty_label.text() == EMPTY_GALLERY_TEXT and popup.empty_label.isVisible()
    assert popup.upload(original)
    [tile] = popup.tiles
    assert tile.isChecked() and popup.cover == tile.file_name
    popup.accept()
    _wait_closed(qtbot, library)
    card = library.screen.card(book.id)
    assert card is not None and card.cover.shows_picture()
    original.unlink()
    repo = Repository(connect(library.folder / "library.db"))
    screen = NotebooksScreen(repo, library.folder)
    qtbot.addWidget(screen)
    again = screen.card(book.id)
    assert again is not None and again.cover.shows_picture()


def test_gallery_is_shared_and_no_cover_resets(qtbot: QtBot, library: Library) -> None:
    first = library.repo.create_notebook("A")
    second = library.repo.create_notebook("B")
    library.screen.reload()
    popup = _cover_popup(library, first.id)
    popup.upload(_photo(library.folder / "one.png", "#ff0000"))
    popup.upload(_photo(library.folder / "two.png", "#00ff00"))
    popup.accept()
    _wait_closed(qtbot, library)
    other = _cover_popup(library, second.id)
    assert len(other.tiles) == 2  # every picture uploaded before, on any notebook
    assert not any(t.isChecked() for t in other.tiles) and other.no_cover_button.isChecked()
    other.reject()
    _wait_closed(qtbot, library)
    chosen = library.repo.get_notebook(first.id)
    assert chosen is not None and chosen.cover is not None
    reset = _cover_popup(library, first.id)
    assert reset.tile(chosen.cover) is not None and reset.tile(chosen.cover).isChecked()  # type: ignore[union-attr]
    QTest.mouseClick(reset.no_cover_button, Qt.MouseButton.LeftButton)
    assert reset.cover is None
    reset.accept()
    assert library.repo.get_notebook(first.id).cover is None  # type: ignore[union-attr]


def test_cancel_keeps_the_old_cover_but_keeps_uploads(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("A")
    library.screen.reload()
    popup = _cover_popup(library, book.id)
    popup.upload(_photo(library.folder / "one.png"))
    QTest.mouseClick(
        library.window.findChildren(PopupOverlay)[-1],
        Qt.MouseButton.LeftButton,
        pos=QPoint(4, 4),
    )
    _wait_closed(qtbot, library)
    assert library.repo.get_notebook(book.id).cover is None  # type: ignore[union-attr]
    assert len(library.screen.gallery.photos()) == 1


def test_removing_a_picture_resets_notebooks_using_it(qtbot: QtBot, library: Library) -> None:
    a = library.repo.create_notebook("A")
    b = library.repo.create_notebook("B")
    library.screen.reload()
    photo = library.screen.gallery.add(_photo(library.folder / "one.png"))
    library.repo.update_notebook(a.id, cover=photo.file_name)
    library.repo.update_notebook(b.id, cover=photo.file_name)
    popup = _cover_popup(library, a.id)
    tile = popup.tile(photo.file_name)
    assert tile is not None
    QTest.mouseClick(tile.remove_button, Qt.MouseButton.LeftButton)
    confirm = library.window.findChildren(PopupOverlay)[-1].popup
    assert isinstance(confirm, ConfirmPopup)
    confirm.accept()
    assert popup.tiles == [] and popup.cover is None
    assert not library.screen.gallery.path(photo.file_name).exists()
    popup.reject()
    _wait_closed(qtbot, library)
    assert library.repo.get_notebook(b.id).cover is None  # type: ignore[union-attr]
    card = library.screen.card(b.id)
    assert card is not None and not card.cover.shows_picture()


def test_video_shows_its_message_and_changes_nothing(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("A")
    library.screen.reload()
    video = library.folder / "clip.mp4"
    video.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64)
    popup = _cover_popup(library, book.id)
    assert not popup.upload(video)
    assert popup.error_label.text() == VIDEO_MESSAGE and popup.error_label.isVisible()
    assert popup.tiles == []
    popup.accept()
    assert library.repo.get_notebook(book.id).cover is None  # type: ignore[union-attr]


def test_arrow_keys_move_through_the_gallery(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("A")
    library.screen.reload()
    for index in range(3):
        library.screen.gallery.add(_photo(library.folder / f"{index}.png", f"#0000{index}0"))
    popup = _cover_popup(library, book.id)
    first, second, _third = popup.tiles
    first.setFocus()
    QTest.keyClick(first, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is second
    QTest.keyClick(second, Qt.Key.Key_Return)
    assert popup.cover == second.file_name and second.isChecked()


def test_animated_cover_plays_on_the_card(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("A")
    gif = library.folder / "loop.gif"
    gif.write_bytes(animated_gif(40, 30, ["#ff0000", "#00ff00"], delay_cs=2))
    image = library.screen.gallery.add(gif)
    library.repo.update_notebook(book.id, cover=image.file_name)
    library.screen.reload()
    card = library.screen.card(book.id)
    assert card is not None and card.cover.art is not None
    qtbot.waitUntil(card.cover.art.is_playing, timeout=WAIT_MS)
    library.window.showMinimized()
    qtbot.waitUntil(lambda: not card.cover.art.is_playing(), timeout=WAIT_MS)  # type: ignore[union-attr]
    library.window.showNormal()
    qtbot.waitUntil(card.cover.art.is_playing, timeout=WAIT_MS)
    # In the gallery only the picked picture plays.
    popup = _cover_popup(library, book.id)
    [tile] = popup.tiles
    assert tile.isChecked()
    qtbot.waitUntil(tile.art.is_playing, timeout=WAIT_MS)
    popup.pick(None)
    assert not tile.art.is_playing()


# Cover position


def _tall_photo(path: Path) -> Path:
    """Red at the top, blue below: which part shows tells where the focus is."""
    image = QImage(60, 240, QImage.Format.Format_RGB32)
    image.fill(QColor("#0000ff"))
    painter = QPainter(image)
    painter.fillRect(0, 0, 60, 60, QColor("#ff0000"))
    painter.end()
    assert image.save(str(path))
    return path


def _shows_top(widget: QWidget) -> bool:
    """True if the middle of ``widget`` shows the red top of ``_tall_photo``."""
    image = widget.grab().toImage()
    colour = image.pixelColor(image.width() // 2, image.height() // 2)
    return colour.red() > 200 and colour.blue() < 60


def test_position_is_chosen_by_drag_keys_and_centre(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("A")
    library.screen.reload()
    popup = _cover_popup(library, book.id)
    assert popup.position_panel.isHidden()  # a plain cover has no position
    popup.upload(_tall_photo(library.folder / "tall.png"))
    view = popup.position_view
    assert not popup.position_panel.isHidden() and view.focus_point == (0.5, 0.5)
    # Drag the picture down: the top of it comes into view.
    middle = view.rect().center()
    QTest.mousePress(view, Qt.MouseButton.LeftButton, pos=middle)
    QTest.mouseMove(view, middle + QPoint(0, 400))
    QTest.mouseRelease(view, Qt.MouseButton.LeftButton, pos=middle + QPoint(0, 400))
    assert view.focus_point[1] < 0.2
    assert _shows_top(view)
    QTest.mouseClick(popup.centre_button, Qt.MouseButton.LeftButton)
    assert view.focus_point == (0.5, 0.5)
    view.setFocus()
    QTest.keyClick(view, Qt.Key.Key_Up)
    assert view.focus_point[1] == pytest.approx(0.45)
    QTest.keyClick(view, Qt.Key.Key_Up, Qt.KeyboardModifier.ShiftModifier)
    assert view.focus_point[1] == pytest.approx(0.44)
    QTest.keyClick(view, Qt.Key.Key_Left)  # no overflow across: nothing to move
    assert view.focus_point[0] == 0.5
    for _ in range(20):
        QTest.keyClick(view, Qt.Key.Key_Up)
    focus = popup.cover_focus
    # It stops where the top edge of the picture reaches the top of the preview.
    shown = PREVIEW_SIZE.height() / PREVIEW_SIZE.width() * 60 / 240  # share of the height
    assert focus == view.focus_point and focus[1] == pytest.approx(shown / 2)
    popup.accept()
    _wait_closed(qtbot, library)
    saved = library.repo.get_notebook(book.id)
    assert saved is not None and saved.cover_focus == pytest.approx(focus)
    card = library.screen.card(book.id)
    assert card is not None and card.cover.focus_point == saved.cover_focus
    assert _shows_top(card.cover)
    reopened = Repository(connect(library.folder / "library.db"))
    again = reopened.get_notebook(book.id)
    assert again is not None and again.cover_focus == pytest.approx(focus)


def test_cancel_keeps_the_position_and_a_new_picture_starts_centred(
    qtbot: QtBot, library: Library
) -> None:
    tall = library.screen.gallery.add(_tall_photo(library.folder / "tall.png"))
    other = library.screen.gallery.add(_photo(library.folder / "other.png"))
    book = library.repo.create_notebook("A", tall.file_name, (0.5, 0.2))
    library.screen.reload()
    popup = _cover_popup(library, book.id)
    assert popup.position_view.focus_point == pytest.approx((0.5, 0.2))
    popup.position_view.set_focus_point((0.5, 0.8))
    popup.reject()
    _wait_closed(qtbot, library)
    kept = library.repo.get_notebook(book.id)
    assert kept is not None and kept.cover_focus == pytest.approx((0.5, 0.2))
    popup = _cover_popup(library, book.id)
    popup.pick(other.file_name)
    assert popup.cover_focus == (0.5, 0.5)
    popup.pick(tall.file_name)
    assert popup.cover_focus == (0.5, 0.5)  # picking again starts centred too
    popup.pick(None)
    assert popup.position_panel.isHidden() and popup.cover_focus == (0.5, 0.5)


def _ids(library: Library) -> list[int]:
    return [card.notebook_id for card in library.screen.cards()]


@pytest.mark.usefixtures("tab_reaches_buttons")
def test_bookmark_toggle_by_click_and_keys(qtbot: QtBot, library: Library) -> None:
    """Task 8.14: the corner toggle bookmarks and unbookmarks; bookmarked cards come first;
    the focus follows the card; "last changed" stays."""
    old = library.repo.create_notebook("Old")
    new = library.repo.create_notebook("New")
    library.screen.set_sort(NotebookSort.NAME)
    library.screen.reload()
    assert _ids(library) == [new.id, old.id]
    before = library.repo.get_notebook(old.id)
    card = library.screen.card(old.id)
    assert card is not None
    button = card.bookmark_button
    assert button.isVisibleTo(card) and button.toolTip() == "Bookmark"
    corner = button.mapTo(card.cover, QPoint(button.width(), 0))
    assert corner.y() < 20 and card.cover.width() - corner.x() < 20  # top-right

    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    assert _ids(library) == [old.id, new.id]
    after = library.repo.get_notebook(old.id)
    assert after is not None and before is not None
    assert after.pinned and after.updated_at == before.updated_at
    card = library.screen.card(old.id)
    assert card is not None and card.bookmark_button.toolTip() == "Remove bookmark"
    assert QApplication.focusWidget() is card

    QTest.keyClick(card, Qt.Key.Key_Tab)  # the card, then its bookmark toggle
    assert QApplication.focusWidget() is card.bookmark_button
    QTest.keyClick(card.bookmark_button, Qt.Key.Key_Space)
    assert _ids(library) == [new.id, old.id]
    gone = library.repo.get_notebook(old.id)
    assert gone is not None and not gone.pinned
    assert QApplication.focusWidget() is library.screen.card(old.id)


def test_bookmark_survives_restart_and_is_not_duplicated(qtbot: QtBot, library: Library) -> None:
    book = library.repo.create_notebook("Computer")
    library.screen.reload()
    library.screen.toggle_bookmark(book.id)
    card = library.screen.card(book.id)
    assert card is not None
    card.action_chosen.emit(DUPLICATE, book.id)
    [copy] = [b for b in library.repo.list_notebooks() if b.id != book.id]
    assert not copy.pinned
    reopened = Repository(connect(library.folder / "library.db"))
    got = reopened.get_notebook(book.id)
    assert got is not None and got.pinned

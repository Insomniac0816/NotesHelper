"""The smallest window the app allows, 960 px wide (task 9.3): no button of a main screen is
cut off, the sidebar makes room by itself but never against the student's own choice, and
Settings fits its style cards and the data folder's path. Real clicks throughout."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QLabel, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.app import apply_theme
from notes_helper.core.notemate_idle import MAX_REACTION_PICTURES, State
from notes_helper.core.settings_defs import WorkshopTool
from notes_helper.core.theme_styles import contrast
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.reader.pdf_place import PdfMode
from notes_helper.ui.settings.appearance import TICK_SIZE, ImportTile, StyleTile
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.side_rail import SETTINGS, WORKSHOP
from notes_helper.ui.theme import DARK, LIGHT, build_qss
from notes_helper.ui.themed import app_sheet
from test_notemate_ui import _gif
from test_reader_header import LINE, App

LEFT = Qt.MouseButton.LeftButton
SMALLEST = 960


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path, qapp: QApplication) -> Iterator[App]:
    apply_theme(qapp, DARK)
    qapp.setStyleSheet(app_sheet(DARK))  # also with widgets of the test before still about
    made = App(qtbot, tmp_path)
    yield made
    made.reader.leave_edit_mode()
    made.window.close()
    qapp.setStyleSheet("")


def _settings(app: App) -> SettingsScreen:
    app.window._on_rail(SETTINGS)
    screen = app.window.current_page()
    assert isinstance(screen, SettingsScreen)
    QApplication.processEvents()
    return screen


def _sides(widget: QWidget, top: QWidget) -> tuple[int, int]:
    left = widget.mapTo(top, QPoint(0, 0)).x()
    return left, left + widget.width()


def cut_off(screen: QWidget) -> list[str]:
    """The buttons and lists of ``screen`` that reach past what is shown, or are narrower
    than what is on them. Being scrolled out of sight up or down is fine."""
    top = screen.window()
    found = []
    controls: list[QAbstractButton | QComboBox] = [
        *screen.findChildren(QAbstractButton),
        *screen.findChildren(QComboBox),
    ]
    for control in controls:
        if not control.isVisible() or not control.width():
            continue
        name = control.objectName() or control.accessibleName() or type(control).__name__
        left, right = _sides(control, top)
        around = control.parentWidget()
        while around is not None:
            start, end = _sides(around, top)
            if left < start or right > end:
                found.append(f"{name}: {left}-{right}, inside {start}-{end}")
                break
            around = around.parentWidget() if around is not top else None
        words = control.currentText() if isinstance(control, QComboBox) else control.text()
        if words and control.width() < control.minimumSizeHint().width():
            found.append(f"{name}: {control.width()} px, needs {control.minimumSizeHint().width()}")
    return found


# Every main screen


def _home(app: App) -> None:
    app.window.show_notebooks()


def _import(app: App) -> None:
    app.window.show_import(app.book)


def _notes(app: App) -> None:
    assert app.reader.pdf.set_pdf_mode(PdfMode.NOTES)


def _split(app: App) -> None:
    assert app.reader.pdf.set_pdf_mode(PdfMode.SPLIT)


def _pdf(app: App) -> None:
    assert app.reader.pdf.set_pdf_mode(PdfMode.PDF)


def _edit(app: App) -> None:
    assert app.reader.enter_edit_mode()


def _edit_split(app: App) -> None:
    _split(app)
    _edit(app)


def _history(app: App) -> None:
    app.reader.versions.set_history_open(True)


def _settings_open(app: App) -> None:
    _settings(app)


def _workshop(tool: WorkshopTool, *, inside: bool) -> Callable[[App], None]:
    def show(app: App) -> None:
        app.window._on_rail(WORKSHOP)
        workshop = app.window._workshop
        assert workshop is not None
        workshop.open(app.book if inside else None, back=True)
        QTest.mouseClick(workshop.tool_buttons[tool], LEFT)
        assert workshop.tool is tool

    return show


SCREENS: dict[str, Callable[[App], None]] = {
    "home": _home,
    "import": _import,
    "notes": _notes,
    "split": _split,
    "pdf": _pdf,
    "edit": _edit,
    "edit in split": _edit_split,
    "history": _history,
    "settings": _settings_open,
    **{
        f"workshop {tool.value}{' of a notebook' if inside else ''}": _workshop(tool, inside=inside)
        for tool in WorkshopTool
        for inside in (False, True)
    },
}


@pytest.mark.parametrize("screen", SCREENS)
def test_no_button_is_cut_off(app: App, qtbot: QtBot, screen: str) -> None:
    app.wide(SMALLEST)
    SCREENS[screen](app)
    QTest.qWait(50)
    page = app.window.current_page()
    assert page is not None and page.isVisible()

    def all_whole() -> None:
        assert cut_off(app.window) == []

    qtbot.waitUntil(all_whole)  # a slow Mac may still be laying the page out
    if page is app.reader:  # nor the note or the PDF beside it
        splitter = app.reader.splitter
        assert splitter.width() >= splitter.minimumSizeHint().width()


# The sidebar makes room by itself


def test_the_sidebar_closes_for_split_and_opens_again(app: App) -> None:
    app.wide(SMALLEST)
    reader = app.reader
    app.press_row(LINE)
    assert reader.sidebar.is_open
    QTest.mouseClick(app.reader.mode_buttons[PdfMode.SPLIT], LEFT)
    assert not reader.sidebar.is_open
    app.assert_focus_on_note()
    QTest.mouseClick(app.reader.mode_buttons[PdfMode.NOTES], LEFT)
    assert reader.sidebar.is_open
    app.assert_focus_on_note()


def test_the_sidebar_follows_the_windows_width(app: App) -> None:
    reader = app.reader
    app.wide(1500)
    app.press_row(LINE)
    QTest.mouseClick(app.reader.mode_buttons[PdfMode.SPLIT], LEFT)
    assert reader.sidebar.is_open
    app.wide(SMALLEST)
    assert not reader.sidebar.is_open
    app.assert_focus_on_note()
    app.wide(1500)
    assert reader.sidebar.is_open
    app.assert_focus_on_note()


def test_the_sidebar_closes_for_version_history(app: App) -> None:
    app.wide(SMALLEST)
    reader = app.reader
    app.press_row(LINE)
    app.choose(reader.history_action)
    assert reader.versions.is_history_open() and not reader.sidebar.is_open
    app.assert_focus_on_note()
    QTest.mouseClick(reader.history_panel.close_button, LEFT)
    assert not reader.versions.is_history_open() and reader.sidebar.is_open


def test_the_app_never_moves_it_against_the_student(app: App) -> None:
    """Opened by hand in Split, it stays open; closed by hand, it stays closed."""
    app.wide(SMALLEST)
    reader = app.reader
    QTest.mouseClick(app.reader.mode_buttons[PdfMode.SPLIT], LEFT)
    QTest.mouseClick(reader.sidebar.toggle_button, LEFT)
    assert reader.sidebar.is_open
    app.wide(1000)
    app.wide(SMALLEST)
    assert reader.sidebar.is_open
    QTest.mouseClick(reader.sidebar.toggle_button, LEFT)
    QTest.mouseClick(app.reader.mode_buttons[PdfMode.NOTES], LEFT)
    app.wide(1500)
    assert not reader.sidebar.is_open


def test_closing_it_to_make_room_is_not_remembered(app: App) -> None:
    app.wide(SMALLEST)
    reader = app.reader
    QTest.mouseClick(app.reader.mode_buttons[PdfMode.SPLIT], LEFT)
    assert not reader.sidebar.is_open and reader._state.sidebar_open()


def test_opening_a_notebook_again_starts_afresh(app: App) -> None:
    app.wide(SMALLEST)
    reader = app.reader
    QTest.mouseClick(app.reader.mode_buttons[PdfMode.SPLIT], LEFT)
    QTest.mouseClick(reader.sidebar.toggle_button, LEFT)
    assert reader.sidebar.is_open
    app.window.show_notebooks()
    app.window.open_notebook(app.book)
    QApplication.processEvents()
    assert reader.pdf.pdf_pane_shown() and not reader.sidebar.is_open


def test_a_title_being_typed_hands_the_focus_to_the_note(app: App) -> None:
    app.wide(1500)
    reader = app.reader
    QTest.mouseClick(app.reader.mode_buttons[PdfMode.SPLIT], LEFT)
    assert reader.note_list.rename_from_sidebar(app.ids["note"]) and reader.sidebar.is_open
    app.wide(SMALLEST)
    assert not reader.sidebar.is_open
    app.assert_focus_on_note()


# Settings


def test_the_style_cards_go_to_one_column(app: App) -> None:
    app.wide(SMALLEST)
    screen = _settings(app)
    picker = screen.appearance.style_picker
    tiles = list(picker.tiles.values())
    assert picker.columns == 1 and tiles[0].x() == tiles[1].x() and tiles[0].y() < tiles[1].y()
    tiles[0].setFocus()
    QTest.keyClick(tiles[0], Qt.Key.Key_Down)  # one card down, not two
    assert QApplication.focusWidget() is tiles[1]
    app.wide(1500)
    assert picker.columns == 2 and tiles[0].y() == tiles[1].y() and tiles[0].x() < tiles[1].x()
    assert QApplication.focusWidget() is tiles[1]


def _add_notemates(app: App, screen: SettingsScreen, folder: Path, count: int) -> None:
    for n in range(count):
        picture = _gif(folder, f"picture{n}.gif", 20 + n, 20)
        screen.notemate._ask_notemate_file = lambda _start, chosen=str(picture): chosen  # type: ignore[method-assign, misc]
        assert screen.notemate.add_notemate_picture(State.IDLE)
        if n < MAX_REACTION_PICTURES:
            assert screen.notemate.add_notemate_picture(State.HAPPY)
    assert len(screen.notemate.notemate_strip.tiles) == count


@pytest.mark.parametrize("pictures", [1, 3, 6])
def test_a_notemates_pictures_never_push_the_controls_out(
    app: App, qtbot: QtBot, tmp_path: Path, pictures: int
) -> None:
    """They made the whole page wider than the window: every control at its right end was
    out of reach. Made smaller step by step, and straight to the smallest."""
    app.wide(1500)
    screen = _settings(app)
    _add_notemates(app, screen, tmp_path, pictures)
    page, view = screen.page_scroll.widget(), screen.page_scroll.viewport()
    assert page is not None

    def all_fits() -> None:
        assert page.width() == view.width(), app.window.width()
        assert cut_off(app.window) == [], app.window.width()

    for width in (*range(1500, SMALLEST, -90), SMALLEST, 1500, SMALLEST):
        app.wide(width)
        # Not always at once: what wraps is laid out again after the page has its new width.
        qtbot.waitUntil(all_fits)
    panel = screen.notemate.notemate_sets[State.IDLE].panel
    assert panel.stacked or pictures == 1  # one picture may fit beside its buttons
    for tile in screen.notemate.notemate_strip.tiles:  # each picture whole, and inside the strip
        assert screen.notemate.notemate_strip.rect().contains(tile.geometry())
    # With the mouse, at the smallest size: the last picture, then Use as main.
    built = screen.notemate.notemate_sets[State.IDLE]
    if pictures > 1:
        screen.page_scroll.ensureWidgetVisible(built.use_main)
        QTest.mouseClick(built.strip, LEFT, pos=built.strip.tiles[-1].geometry().center())
        assert built.strip.current == pictures - 1 and built.use_main.isEnabled()
        last = screen._prefs.notemate_pictures()[-1]
        QTest.mouseClick(built.use_main, LEFT)
        assert screen._prefs.notemate_pictures()[0] == last
    app.wide(1900)
    assert not panel.stacked and len({t.y() for t in screen.notemate.notemate_strip.tiles}) == 1


def test_a_style_card_shows_its_whole_description(app: App) -> None:
    screen = _settings(app)
    picker = screen.appearance.style_picker
    for width in range(SMALLEST, 1601, 40):
        app.wide(width)
        QApplication.processEvents()
        tiles: list[StyleTile | ImportTile] = [*picker.tiles.values(), picker.import_tile]
        for tile in tiles:
            lines = tile.lines()
            assert not lines[-1].endswith("…"), (width, tile.width(), lines)
            assert tile.height() >= 72 + 17 * (len(lines) - 1)


def test_the_menu_button_of_a_style_card_is_the_notebook_cards(app: App) -> None:
    picker = _settings(app).appearance.style_picker
    tile = next(iter(picker.tiles.values()))
    button = tile.menu_button
    assert button.property("role") == "cardMenu"
    assert button.y() >= 20 + TICK_SIZE / 2 + 6  # room under the tick
    QTest.mouseClick(button, LEFT)
    assert picker.menu is not None and button.property("open") is True
    QTest.keyClick(picker.menu, Qt.Key.Key_Escape)
    assert picker.menu is None and button.property("open") is False
    assert QApplication.focusWidget() is tile


def test_a_long_data_folder_path_is_shortened_in_its_middle(app: App) -> None:
    screen = _settings(app)
    label = screen.storage.data_folder_row.title_label
    path = label.text()
    app.wide(SMALLEST)
    label.setText(path + "/a folder with a very long name" * 5)
    whole = label.text()
    shown = QLabel.text(label)
    assert label.shortened and "…" in shown and shown[:3] == whole[:3] and shown[-4:] == whole[-4:]
    assert label.toolTip() == whole and screen.storage.data_folder_row.title == whole
    assert cut_off(app.window) == []
    QTest.mouseClick(label, LEFT)
    QTest.keyClick(label, Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
    QTest.keyClick(label, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert QApplication.clipboard().text() == whole
    label.setText("C:/Notes" if whole[1] == ":" else "/Notes")
    assert not label.shortened and label.toolTip() == ""


def test_a_search_finds_a_shortened_path_and_leaves_it_so(app: App) -> None:
    app.wide(SMALLEST)
    screen = _settings(app)
    label = screen.storage.data_folder_row.title_label
    whole = label.text() + "/a folder with a very long name" * 5
    label.setText(whole)
    screen.search.setText("very long name")
    assert screen.storage.data_folder_row in screen.finder.matches and "…" in QLabel.text(label)
    screen.search.clear()
    assert label.text() == whole and label.shortened


# Home and the Workshop


def test_the_scroll_bar_stays_clear_of_the_cards(app: App) -> None:
    app.window.show_notebooks()
    home = app.window.current_page()
    assert isinstance(home, NotebooksScreen)
    ends = []
    for books in (0, 12):
        for n in range(books):
            app.repo.create_notebook(f"Notebook {n}")
        home.reload()
        QTest.qWait(50)
        grid = home._grid_host
        ends.append(grid.mapTo(home, QPoint(grid.width(), 0)).x())
    bar = home.scroll_area.verticalScrollBar()
    assert bar.isVisible() and bar.mapTo(home, QPoint(0, 0)).x() - ends[1] >= 8
    new = home.new_button
    assert ends[0] == ends[1] == new.x() + new.width()  # the cards end where the header does


def test_the_count_on_home_is_a_label_of_normal_height(app: App) -> None:
    app.window.show_notebooks()
    home = app.window.current_page()
    assert isinstance(home, NotebooksScreen)
    assert home.count_pill.height() == app.reader.reading_pill.height() == 32


def test_study_can_be_read_while_it_is_off() -> None:
    for tokens in (DARK, LIGHT):
        rule = build_qss(tokens).split("QPushButton#studyToggle:disabled {")[1].split("}")[0]
        assert f"color: {tokens.text_muted};" in rule
        assert contrast(tokens.text_muted, tokens.window_bg) >= 4.5


def test_saved_graphs_gives_way_to_the_tool_names(app: App) -> None:
    SCREENS["workshop graph_sketcher"](app)
    workshop = app.window._workshop
    assert workshop is not None and workshop.graph_page is not None
    saved = workshop.graph_page.saved_button
    app.wide(1500)
    assert saved.text() == "Saved graphs"
    app.wide(SMALLEST)
    assert saved.text() == "" and saved.toolTip() == saved.accessibleName() == "Saved graphs"

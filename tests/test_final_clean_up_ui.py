"""The final clean-up of version 1.4 (task 9.17) on screen: a change of look in small pieces,
and the findings of the UI and UX reviews. Real clicks and keys, and where the focus ends up."""

from __future__ import annotations

import itertools
import time
from collections import Counter
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QRectF, QSettings, QSize, Qt
from PySide6.QtGui import QColor, QImage, QImageIOHandler, QImageWriter, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFrame, QToolTip, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.settings_defs import WorkshopTool
from notes_helper.core.theme_styles import STYLES, StyleName
from notes_helper.core.toolbar import set_card
from notes_helper.core.tree import Tree
from notes_helper.db import Repository, connect
from notes_helper.ui import main_window, shortcuts, themed
from notes_helper.ui.animation import CoverArt
from notes_helper.ui.help.shortcuts_popup import ShortcutsPopup
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.overlay import Popup, PopupOverlay
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.controls import (
    GROUP_WIDGETS,
    KeyCaps,
    PercentField,
    SettingRow,
    _RowGroup,
)
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.side_rail import WORKSHOP
from notes_helper.ui.theme import DARK
from notes_helper.ui.themed import PAUSE_MS, apply_theme, finish_restyle, restyle_waiting

LEFT = Qt.MouseButton.LeftButton
CTRL = Qt.KeyboardModifier.ControlModifier
NONE = Qt.KeyboardModifier.NoModifier


class App:
    def __init__(self, qtbot: QtBot, folder: Path) -> None:
        self.qtbot, self.folder = qtbot, folder
        self.repo = Repository(connect(folder / "library.db"))
        settings = QSettings(str(folder / "settings.ini"), QSettings.Format.IniFormat)
        self.prefs = store.AppSettings(settings)
        self.home = NotebooksScreen(self.repo, folder, settings=settings)
        importer = ImportScreen(self.repo, folder / "library.db", folder, prefs=self.prefs)
        self.window = MainWindow(importer, notebooks_screen=self.home, prefs=self.prefs)
        qtbot.addWidget(self.window)
        self.window.resize(1280, 760)
        self.window.show()
        qtbot.waitExposed(self.window)
        self.window.activateWindow()
        qtbot.waitUntil(self.window.isActiveWindow)

    @property
    def reader(self) -> ReaderScreen:
        reader = self.window.reader
        assert reader is not None
        return reader

    def notebooks(self, *names: str) -> list[int]:
        ids = [self.repo.create_notebook(name).id for name in names]
        self.home.reload()
        QApplication.processEvents()
        return ids

    def settings(self) -> SettingsScreen:
        self.window.open_settings()
        page = self.window.current_page()
        assert isinstance(page, SettingsScreen)
        QApplication.processEvents()
        return page

    def key(self, key: Qt.Key, mods: Qt.KeyboardModifier = NONE) -> None:
        """A key as the student presses it: to whatever has the keyboard."""
        QTest.keyClick(self.window.windowHandle(), key, mods)

    def wait_closed(self) -> None:
        self.qtbot.waitUntil(lambda: not self.window.findChildren(PopupOverlay))

    def note(self, book: int) -> list[int]:
        """A note with a chapter, a heading, and two blocks under it: their ids."""
        note = self.repo.create_note(book, "Memory")
        nodes = [
            _node(-1, note.id, None, 0, NodeType.CHAPTER, "Chapter 1"),
            _node(-2, note.id, -1, 0, NodeType.HEADING, "Cache"),
            _node(-3, note.id, -2, 0, NodeType.BLOCK, "Direct mapped cache"),
            _node(-4, note.id, -2, 1, NodeType.BLOCK, "Associative cache"),
        ]
        ids = self.repo.save_tree(note.id, Tree(nodes))
        self.window.open_notebook(book, note.id)
        QApplication.processEvents()
        return [ids[n.id] for n in nodes]


# A slow Mac needs most of the real pause (PAUSE_MS) for the key press alone.
LONG_PAUSE_MS = 2000


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path, qapp: QApplication) -> Iterator[App]:
    apply_theme(qapp, DARK)
    made = App(qtbot, tmp_path)
    yield made
    finish_restyle()
    made.window.close()
    qapp.setStyleSheet("")


def _node(
    node_id: int, note: int, parent: int | None, place: int, kind: NodeType, text: str
) -> Node:
    return Node(node_id, note, parent, place, kind, text, Style(), None, None)


def _focus() -> QWidget | None:
    return QApplication.focusWidget()


# A change of look in small pieces


def test_no_part_of_settings_is_slow_to_restyle(app: App) -> None:
    """Each group of rows is styled in one go, and the app waits for it."""
    page = app.settings()
    groups = page.findChildren(_RowGroup)
    assert len(groups) > 25
    for group in groups:
        rows = group.findChildren(SettingRow)
        assert rows and (len(rows) == 1 or len(group.findChildren(QWidget)) <= GROUP_WIDGETS + 1)


def test_a_section_in_groups_still_looks_like_one_stack(app: App) -> None:
    page = app.settings()
    split = 0
    for sections in page.kit.sections.values():
        for section in sections:
            groups = section.findChildren(_RowGroup)
            split += len(groups) > 1
            places = [
                child.property("place")
                for group in groups
                for child in group.children()
                if isinstance(child, QFrame) and child.property("place")
            ]
            assert places, section.title_label.text()
            if len(places) == 1:
                assert places == ["only"]
            else:
                middle = ["middle"] * (len(places) - 2)
                assert places == ["first", *middle, "last"], section.title_label.text()
    assert split  # Settings has a section long enough


def test_the_parts_out_of_view_wait_while_the_student_works(
    app: App, qapp: QApplication, monkeypatch: pytest.MonkeyPatch
) -> None:
    page = app.settings()
    monkeypatch.setattr(themed, "PAUSE_MS", LONG_PAUSE_MS)
    monkeypatch.setattr(themed, "CHEAP_WIDGETS", -1)  # as with the whole app built
    apply_theme(qapp, STYLES[StyleName.SAKURA].light)
    waiting = restyle_waiting()
    assert waiting > 5
    timer = themed._restyler()._timer
    page.search.setFocus()
    QApplication.processEvents()
    app.key(Qt.Key.Key_Home)
    assert timer.isActive() and timer.interval() == LONG_PAUSE_MS
    before = restyle_waiting()
    QTest.qWait(PAUSE_MS // 5)
    assert restyle_waiting() == before  # nothing is styled just after a key
    app.qtbot.waitUntil(lambda: restyle_waiting() == 0, timeout=20_000)
    assert themed._restyler()._watched is None  # and then no input is looked at


def test_the_keys_of_a_shortcut_are_one_widget(app: App) -> None:
    """A label for each key made Keyboard shortcuts freeze the app when it opened."""
    popup = app.window.show_shortcuts()
    assert popup is not None
    QApplication.processEvents()
    for caps in popup.key_caps.values():
        assert not caps.findChildren(QWidget)
        assert caps.width() >= caps.sizeHint().width()  # no key is cut off
        assert caps.accessibleName()
    assert len(popup.findChildren(QWidget)) < 250


def test_more_keys_take_more_room_and_the_help_panels_are_closer(app: App) -> None:
    def width(*forms: str, small: bool = False) -> int:
        caps = KeyCaps(forms, app.window, mac=False, small=small)
        return caps.sizeHint().width()

    assert width("F1") < width("Ctrl+F1") < width("Ctrl+F1", "F2")
    assert width("Ctrl+F1", small=True) < width("Ctrl+F1")
    assert KeyCaps([], app.window).sizeHint().width() == 0


def _prepared(app: App) -> SettingsScreen:
    window = app.window
    app.qtbot.waitUntil(
        lambda: (
            window._settings_page is not None
            and window._settings_page.built
            and window._prepare_timer is not None
            and not window._prepare_timer.isActive()
        ),
        timeout=20_000,
    )
    assert window._settings_page is not None
    return window._settings_page


def test_settings_is_built_in_small_steps(app: App) -> None:
    """The app builds it just after the start, and a click waits for the step that runs."""
    page = app.window._make_settings(build_now=False)
    assert page is not None
    before, most, steps = len(page.findChildren(QWidget)), 0, 0
    while page.build_next():
        now = len(page.findChildren(QWidget))
        before, most, steps = now, max(most, now - before), steps + 1
    assert page.built and steps > 100
    assert most < 90  # of over a thousand widgets


def test_settings_fills_in_each_control_once_while_it_is_built(app: App) -> None:
    """All of them again in one step froze the app for almost half a second after the start."""
    page = app.window._make_settings(build_now=False)
    assert page is not None
    filled: Counter[int] = Counter()

    def counted(number: int, refresh: Callable[[], None]) -> Callable[[], None]:
        def run() -> None:
            filled[number] += 1
            refresh()

        return run

    while not hasattr(page, "reset_button"):  # the last thing made before they are filled in
        assert page.build_next()
    page.kit.refreshers[:] = [counted(n, r) for n, r in enumerate(page.kit.refreshers)]
    while page.build_next():
        pass
    assert len(filled) == len(page.kit.refreshers) > 50
    assert set(filled.values()) == {1}


def test_a_setting_changed_while_settings_is_filled_in_shows(app: App) -> None:
    page = app.window._make_settings(build_now=False)
    assert page is not None
    while not hasattr(page, "reset_button"):
        assert page.build_next()
    for _ in range(40):  # some are filled in, and some are not yet
        assert page.build_next()
    size, shown = store.NOTEMATE_SIZE, page.kit.controls[store.NOTEMATE_SIZE.key]
    share, kept = store.CARD_RETENTION, page.kit.controls[store.CARD_RETENTION.key]
    assert isinstance(shown, PercentField) and isinstance(kept, PercentField)
    page._prefs.set(size, 222)
    page._prefs.set(share, 85)
    assert shown.value() == 222 and kept.value() == 85
    page.finish_building()
    assert shown.value() == 222 and kept.value() == 85


def test_the_background_build_rests_after_each_step(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Steps one right after another were felt as one freeze."""
    window = app.window
    window.prepare_settings(delay_ms=60_000)
    window._make_settings(build_now=False)
    page, timer = window._settings_page, window._prepare_timer
    assert page is not None and timer is not None
    real = page.build_next

    def slow() -> bool:
        time.sleep(0.05)
        return real()

    monkeypatch.setattr(page, "build_next", slow)
    window._prepare_settings_step()
    assert timer.isActive() and timer.interval() >= 50 * main_window.PREPARE_REST


def test_the_background_build_waits_while_the_student_works(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(main_window, "PAUSE_MS", LONG_PAUSE_MS)
    window = app.window
    window.prepare_settings(delay_ms=0)
    app.qtbot.waitUntil(lambda: window._settings_page is not None)
    page, timer = window._settings_page, window._prepare_timer
    assert page is not None and timer is not None and not page.built
    app.key(Qt.Key.Key_Shift)
    assert timer.isActive() and timer.interval() == LONG_PAUSE_MS
    before = len(page.findChildren(QWidget))
    QTest.qWait(PAUSE_MS // 5)
    assert len(page.findChildren(QWidget)) == before
    assert _prepared(app) is page  # then it goes on by itself


def test_input_never_shortens_the_wait_at_the_start(app: App) -> None:
    app.window.prepare_settings(delay_ms=60_000)
    app.key(Qt.Key.Key_Shift)
    timer = app.window._prepare_timer
    assert timer is not None and timer.remainingTime() > 50_000


def test_settings_prepared_in_parts_is_whole_when_it_opens(app: App) -> None:
    window = app.window
    focus = QApplication.focusWidget()
    window.prepare_settings(delay_ms=0)
    page = _prepared(app)
    assert QApplication.focusWidget() is focus and not page.isVisible()
    assert app.settings() is page
    assert all(block.isVisible() for block in page._blocks.values())
    assert page.page_scroll.verticalScrollBarPolicy() == Qt.ScrollBarPolicy.ScrollBarAsNeeded


def test_opening_settings_early_ends_the_background_work(app: App) -> None:
    window = app.window
    window.prepare_settings(delay_ms=0)
    app.qtbot.waitUntil(lambda: window._settings_page is not None)
    page = app.settings()
    timer = window._prepare_timer
    assert page.built and timer is not None and not timer.isActive()


@pytest.mark.parametrize("focus", [(0.5, 0.5), (0.0, 1.0)])
@pytest.mark.parametrize("turned", [False, True])
def test_the_first_look_at_a_large_jpeg_is_the_same_picture(
    app: App, turned: bool, focus: tuple[float, float]
) -> None:
    """It is read at the shown size, which is faster; also when the camera was turned."""
    path = app.folder / "photo.jpg"
    image = QImage(1200, 800, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    for i, colour in enumerate(("#c03030", "#30c030", "#3030c0", "#c0c030")):
        painter.fillRect(i % 2 * 600, i // 2 * 400, 600, 400, QColor(colour))
    painter.end()
    writer = QImageWriter(str(path), b"jpeg")
    writer.setQuality(95)
    if turned:
        writer.setTransformation(QImageIOHandler.Transformation.TransformationRotate90)
    assert writer.write(image)

    def painted(art: CoverArt) -> QImage:
        shown = QImage(150, 120, QImage.Format.Format_RGB32)
        painter = QPainter(shown)
        assert art.paint(painter, QRectF(0, 0, 150, 120), focus)
        painter.end()
        return shown

    quick, whole = CoverArt(path, animated=False), CoverArt(path, animated=False)
    assert whole.picture_size() == (QSize(800, 1200) if turned else QSize(1200, 800))
    one, other = painted(quick), painted(whole)
    assert quick._image is None  # never read whole
    for x in range(5, 150, 14):
        for y in range(5, 120, 11):
            a, b = one.pixelColor(x, y), other.pixelColor(x, y)
            if abs(x - 75) > 6 and abs(y - 60) > 6:
                near = (a.red() - b.red(), a.green() - b.green(), a.blue() - b.blue())
                assert max(map(abs, near)) < 25, (x, y)
    assert quick.picture_size() == whole.picture_size()


def test_shortcuts_are_applied_again_only_when_they_change(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[object] = []
    monkeypatch.setattr(shortcuts, "_draw_tip", calls.append)
    shortcuts.set_custom({"help": "F6"})
    first = len(calls)
    shortcuts.set_custom({"help": "F6"})
    assert first and len(calls) == first
    shortcuts.set_custom({})
    assert len(calls) > first


def test_a_change_in_settings_does_not_read_the_whole_history(
    app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    app.note(app.notebooks("One")[0])
    reads: list[int] = []
    real = Repository.history_size

    def counted(repo: Repository) -> tuple[int, int]:
        reads.append(1)
        return real(repo)

    monkeypatch.setattr(Repository, "history_size", counted)
    app.settings()
    opened = len(reads)
    assert opened
    for on in (False, True):
        app.prefs.set(store.CONFIRM_DELETE, on)
    assert len(reads) == opened
    app.prefs.set(store.HISTORY_MOST, 10)
    assert len(reads) == opened + 1  # a lower limit takes some away


# The keyboard focus (UX review 1 to 3)


def test_after_deleting_a_notebook_the_next_one_has_the_keyboard(app: App) -> None:
    ids = app.notebooks("One", "Two", "Three")
    order = [card.notebook_id for card in app.home.cards()]
    assert sorted(order) == sorted(ids)
    for left in (order[1:], order[2:]):
        card = app.home.cards()[0]
        card.setFocus()
        popup = app.home.delete(card.notebook_id)
        assert popup is not None
        app.key(Qt.Key.Key_Tab)
        app.key(Qt.Key.Key_Return)
        app.wait_closed()
        assert _focus() is app.home.card(left[0])
    app.home.delete(order[2])
    app.key(Qt.Key.Key_Tab)
    app.key(Qt.Key.Key_Return)
    app.wait_closed()
    assert _focus() is app.home.intro_new_button


def test_a_new_notebook_is_ready_for_its_first_file(app: App) -> None:
    app.notebooks("One")
    app.key(Qt.Key.Key_N, CTRL)
    app.key(Qt.Key.Key_B)
    app.key(Qt.Key.Key_Return)
    app.wait_closed()
    assert app.window.current_page() is app.reader
    assert _focus() is app.reader.empty_import_button


def test_find_works_in_settings(app: App) -> None:
    page = app.settings()
    page.search.setText("theme")
    app.window.setFocus()
    app.key(Qt.Key.Key_F, CTRL)
    assert _focus() is page.search and page.search.selectedText() == "theme"


@pytest.mark.parametrize(
    ("words", "title"),
    [
        ("dark mode", "Theme"),
        ("font size", "Text size"),
        ("colour blind", "Style"),
        ("trash", "Restore from a backup"),
        ("auto save", "Keep every version for"),
        ("startup", "Open notes at"),
        ("privacy", "Version"),
        ("quiz", "New cards a day"),
    ],
)
def test_settings_is_searched_in_everyday_words(app: App, words: str, title: str) -> None:
    page = app.settings()
    page.search.setText(words)
    assert title in [row.title for row in page.finder.matches]


# Reading (UI review 3, UX review 6)


def test_a_double_click_while_reading_says_how_to_edit(app: App) -> None:
    ids = app.note(app.notebooks("One")[0])
    row = app.reader.note_view.row(ids[2])
    assert row is not None
    at = QPoint(80, row.height() // 2)
    QTest.mouseDClick(row, LEFT, NONE, at)
    QTest.mouseRelease(row, LEFT, NONE, at)
    key = shortcuts.tip_keys("edit")
    assert QToolTip.text() == f"Press Edit ({key}) to change this note"
    assert not app.reader.is_editing() and _focus() is row
    QToolTip.hideText()
    app.key(Qt.Key.Key_E, CTRL)
    assert app.reader.is_editing()
    row = app.reader.note_view.row(ids[2])
    assert row is not None
    QTest.mouseDClick(row, LEFT, NONE, at)
    QTest.mouseRelease(row, LEFT, NONE, at)
    assert not QToolTip.text().startswith("Press Edit")


def test_a_heading_in_use_puts_one_frame_on_the_page(app: App) -> None:
    ids = app.note(app.notebooks("One")[0])
    view = app.reader.note_view
    for node_id, bands in ((ids[0], ()), (ids[1], ()), (ids[2], (ids[2],))):
        row = view.row(node_id)
        assert row is not None
        view.focus_row(row)
        QApplication.processEvents()
        assert view._band_roots() == bands


# Small windows (UI review 1, 2 and 12)


@pytest.mark.parametrize("size", [QSize(960, 600), QSize(1280, 760)], ids=["small", "large"])
def test_nothing_is_cut_off_at_the_side_of_a_popup(app: App, size: QSize) -> None:
    app.window.resize(size)
    page = app.settings()
    popup: Popup | None = app.window.show_shortcuts()
    assert isinstance(popup, ShortcutsPopup)
    QApplication.processEvents()
    assert popup.scroll_area.horizontalScrollBar().maximum() <= 8  # its margin, at most
    popup.reject()
    app.wait_closed()
    look = page.appearance.open_customise()
    assert look is not None
    QApplication.processEvents()
    body, view = look.scroll_area.widget(), look.scroll_area.viewport()
    assert body is not None and body.width() <= view.width()
    chips = [chip.geometry() for chip in look.chips.values()]
    assert all(a.bottom() < b.top() for a, b in itertools.pairwise(chips))
    assert look.rect().contains(look.done_button.geometry())
    look.reject()
    app.wait_closed()


def test_the_search_hint_on_home_is_never_cut_off(app: App) -> None:
    app.notebooks("One")
    field = app.home.search
    whole = field.accessibleName()
    for width in (960, 1100, 1500):
        app.window.resize(width, 700)
        QApplication.processEvents()
        hint = field.placeholderText()
        assert hint in (whole, "Search") and field.accessibleName() == whole
        assert field.fontMetrics().horizontalAdvance(hint) <= field.width() - 60


# The Workshop (UX review 7)


def test_notebooks_with_cards_come_first_in_the_workshop(app: App) -> None:
    maths, art, law = app.notebooks("Maths", "Art", "Law")
    ids = app.note(art)
    note_id = app.reader.note_id
    assert note_id is not None
    tree = Tree.from_forest(app.repo.load_tree(note_id))
    line = _node(-5, note_id, ids[2], 0, NodeType.LINE, "Each block has one place")
    tree = Tree([*tree.walk(), line])
    for command in set_card(tree, [ids[2]], True):
        tree = command.apply(tree)
    app.repo.save_tree(note_id, tree)
    app.repo.create_board(law, "Courts")
    app.window.show_notebooks()  # else it opens at the notebook of the note
    app.window._on_rail(WORKSHOP)
    shop = app.window.workshop
    assert shop is not None
    home = [card.notebook_id for card in app.home.cards()]
    shop.set_tool(WorkshopTool.FLASHCARDS)
    assert [r.notebook_id for r in shop.rows] == [art, *(i for i in home if i != art)]
    assert shop.review_button.text() == "Review all 1 due"
    shop.set_tool(WorkshopTool.CONCEPT_MAPS)
    QApplication.processEvents()
    assert [r.notebook_id for r in shop.rows] == [law, *(i for i in home if i != law)]
    tops = [r.y() for r in shop.rows]
    assert tops == sorted(tops) and maths in home
    shop.rows[0].setFocus()
    app.key(Qt.Key.Key_Tab)
    focus = _focus()
    assert focus is not None and shop.rows[0].isAncestorOf(
        focus
    )  # its board, then the next notebook

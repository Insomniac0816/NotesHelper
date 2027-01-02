"""Task 8.20: the notemate. Its file (copy, replace, remove, a bad file), the overlay on
the notebook screen (focus never moves, click-through, staying on screen, playback), the
Settings card, the show/hide shortcut, and backup and restore.

Clicks and drags go through the window (``QTest`` on its ``QWindow``), as a real mouse
does: Qt then finds the widget under the pointer itself, so click-through and the
focus-on-click rules are what the student gets.
"""

from __future__ import annotations

import itertools
import threading
import time
import zipfile
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt, QTimer
from PySide6.QtGui import QColor, QImage, QWheelEvent, QWindow
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QWidget
from pytestqt.qtbot import QtBot

from animated_images import animated_gif, animated_webp
from notes_helper.app import apply_theme
from notes_helper.core import notemate as mate
from notes_helper.core.notemate import Corner
from notes_helper.core.notemate_idle import Chance
from notes_helper.core.settings_defs import Motion
from notes_helper.db import Repository, connect
from notes_helper.db.backup import FORMAT_VERSION, create_backup, read_manifest, stage_restore
from notes_helper.db.files import NOTEMATE_DIR
from notes_helper.ui import motion, shortcuts
from notes_helper.ui.animation import set_animations_enabled
from notes_helper.ui.library.import_screen import ImportScreen
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.main_window import MainWindow
from notes_helper.ui.notemate import player as player_module
from notes_helper.ui.notemate.controls import NotematePreview
from notes_helper.ui.notemate.files import (
    UNREADABLE_MESSAGE,
    VIDEO_MESSAGE,
    NotemateFileError,
    NotemateFiles,
)
from notes_helper.ui.notemate.player import Decoded, FramePlayer, Opened, _Stream
from notes_helper.ui.notemate.view import BROKEN_TEXT, Notemate
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.theme import DARK
from test_reader_screen import _lecture

LEFT = Qt.MouseButton.LeftButton
NONE = Qt.KeyboardModifier.NoModifier
COLOURS = ("#ff0000", "#00ff00", "#0000ff", "#ffff00")
CAPACITY = "Capacity"


@pytest.fixture(autouse=True)
def _theme(qapp: QApplication) -> Iterator[None]:
    apply_theme(qapp, DARK)
    set_animations_enabled(True)
    yield
    set_animations_enabled(True)
    qapp.setStyleSheet("")


def _gif(folder: Path, name: str = "cat.gif", width: int = 40, height: int = 20) -> Path:
    path = folder / name
    path.write_bytes(animated_gif(width, height, COLOURS, delay_cs=2))
    return path


def _png(folder: Path, name: str = "still.png") -> Path:
    image = QImage(30, 60, QImage.Format.Format_ARGB32)
    image.fill(QColor("#336699"))
    path = folder / name
    assert image.save(str(path))
    return path


# The file


def test_choosing_copies_the_picture_so_the_original_can_go(tmp_path: Path) -> None:
    files = NotemateFiles(tmp_path / "library")
    original = _gif(tmp_path)
    name = files.choose(original)
    original.unlink()
    assert files.path(name).is_file()
    assert files.path(name).parent == tmp_path / "library" / NOTEMATE_DIR
    assert name.endswith(".gif")  # animated: kept as it is


def test_copies_stay_until_pruned_and_remove_deletes_them(tmp_path: Path) -> None:
    files = NotemateFiles(tmp_path)
    first = files.choose(_gif(tmp_path))
    second = files.choose(_png(tmp_path))
    assert first != second
    assert files.choose(_gif(tmp_path, "again.gif")) == first  # the same picture
    assert sorted(f.name for f in files.files()) == sorted([first, second])  # task 8.21
    files.prune([second])
    assert [f.name for f in files.files()] == [second]
    files.remove()
    assert files.files() == []


@pytest.mark.parametrize("animated", [True, False])
def test_an_animated_webp_or_a_still_can_be_chosen(tmp_path: Path, animated: bool) -> None:
    source = tmp_path / ("cat.webp" if animated else "cat.png")
    if animated:
        source.write_bytes(animated_webp(20, 20, COLOURS))
    else:
        source = _png(tmp_path, "cat.png")
    files = NotemateFiles(tmp_path / "lib")
    name = files.choose(source)
    assert name.endswith(".webp" if animated else ".png")


def test_a_file_that_is_not_a_picture_is_refused_and_the_old_one_stays(tmp_path: Path) -> None:
    files = NotemateFiles(tmp_path / "lib")
    kept = files.choose(_gif(tmp_path))
    bad = tmp_path / "broken.gif"
    bad.write_bytes(b"GIF89a this is not really a picture")
    with pytest.raises(NotemateFileError) as caught:
        files.choose(bad)
    assert str(caught.value) == f'"broken.gif" can\'t be shown. {UNREADABLE_MESSAGE}'
    assert [f.name for f in files.files()] == [kept]


def test_a_video_gets_its_own_message(tmp_path: Path) -> None:
    video = tmp_path / "clip.mp4"
    video.write_bytes(b"\0\0\0\x18ftypmp42" + b"\0" * 64)
    with pytest.raises(NotemateFileError, match="Videos aren't supported"):
        NotemateFiles(tmp_path / "lib").choose(video)
    assert VIDEO_MESSAGE.startswith("Videos aren't supported")


# The overlay on the notebook screen


class Setup:
    """A notebook open in the reader, behind a focusable "Home" button standing in for the
    side rail, with a notemate chosen (bottom right, 160 px, shown). ``variants`` are
    its idle variants (task 8.21); ``clock`` and ``chance`` go to its source. Edit mode,
    Save and a finished study round reach its reactions as in the app (task 8.22)."""

    def __init__(
        self,
        qtbot: QtBot,
        tmp_path: Path,
        *,
        picture: Path | None = None,
        variants: Sequence[Path] = (),
        clock: Callable[[], float] | None = None,
        chance: Chance | None = None,
    ) -> None:
        self.tmp_path = tmp_path
        self.settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
        self.prefs = AppSettings(self.settings)
        self.repo = Repository(connect(tmp_path / "library.db"))
        self.widget = QWidget()
        row = QHBoxLayout(self.widget)
        self.home = QPushButton("Home")
        self.reader = ReaderScreen(self.repo, tmp_path, settings=self.settings, prefs=self.prefs)
        row.addWidget(self.home)
        row.addWidget(self.reader, 1)
        self.files = NotemateFiles(tmp_path)
        name = self.files.choose(picture or _gif(tmp_path))
        self.prefs.set_notemate_pictures([name, *(self.files.choose(v) for v in variants)])
        self.mate = Notemate(
            self.reader,
            self.prefs,
            self.files,
            clock=clock,
            chance=chance,
            editing=self.reader.is_editing,
        )
        # As the main window wires it (task 8.22).
        self.reader.saved.connect(self.mate.source.cheer)
        self.reader.study_round_finished.connect(self.mate.source.cheer)
        qtbot.addWidget(self.widget)
        self.widget.resize(1300, 800)
        self.widget.show()
        qtbot.waitExposed(self.widget)
        self.widget.activateWindow()
        qtbot.waitUntil(self.widget.isActiveWindow)
        book = self.repo.create_notebook("General Notes")
        self.ids = _lecture(self.repo, book.id)
        assert self.reader.show_notebook(book.id, self.ids["note"])

    @property
    def window(self) -> QWindow:
        handle = self.widget.windowHandle()
        assert handle is not None
        return handle

    def at(self, widget: QWidget, point: QPoint) -> QPoint:
        """``point`` in ``widget``, in the window's coordinates."""
        return widget.mapTo(self.widget, point)

    def mate_centre(self) -> QPoint:
        return self.at(self.mate, self.mate.rect().center())


@pytest.fixture
def setup(qtbot: QtBot, tmp_path: Path) -> Setup:
    return Setup(qtbot, tmp_path)


def _expected_rect(setup: Setup) -> tuple[int, int, int, int]:
    area = (setup.reader.width(), setup.reader.height())
    size = mate.shown_size((40, 20), setup.prefs.get(store.NOTEMATE_SIZE), area)
    return (*mate.position(area, size, setup.prefs.notemate_place()), *size)


def test_it_shows_over_the_notebook_screen_in_the_bottom_right(setup: Setup) -> None:
    item = setup.mate
    assert item.isVisible()
    assert item.parentWidget() is setup.reader  # a child, not a window of its own
    assert not item.isWindow()
    assert item.focusPolicy() == Qt.FocusPolicy.NoFocus
    geometry = item.geometry()
    assert (geometry.x(), geometry.y(), geometry.width(), geometry.height()) == _expected_rect(
        setup
    )
    assert (geometry.width(), geometry.height()) == (160, 80)  # the picture's 2:1 shape
    assert geometry.right() == setup.reader.width() - mate.MARGIN - 1
    assert geometry.bottom() == setup.reader.height() - mate.MARGIN - 1


def test_it_stays_on_screen_when_the_window_changes_size(qtbot: QtBot, setup: Setup) -> None:
    setup.prefs.set_notemate_place((0.7, 0.4))
    for width, height in ((1000, 640), (1900, 1000), (1300, 800)):
        setup.widget.resize(width, height)

        def resized(target: int = width) -> bool:
            return abs(setup.widget.width() - target) < 50

        qtbot.waitUntil(resized)
        geometry = setup.mate.geometry()
        assert setup.reader.rect().contains(geometry)
        assert (geometry.x(), geometry.y()) == _expected_rect(setup)[:2]
    assert setup.prefs.notemate_place() == (0.7, 0.4)  # the window size changes nothing kept


def test_switching_note_or_view_leaves_it_where_it_is(setup: Setup) -> None:
    before = setup.mate.geometry()
    assert setup.reader.enter_edit_mode()
    assert setup.mate.geometry() == before and setup.mate.isVisible()
    setup.reader.save_edits()
    assert setup.mate.geometry() == before and setup.mate.isVisible()


def test_a_click_on_it_leaves_the_focus_on_the_row(qtbot: QtBot, setup: Setup) -> None:
    assert setup.reader.enter_edit_mode()
    assert setup.reader.note_view.edit(setup.ids[CAPACITY])
    focused = QApplication.focusWidget()
    assert focused is not None and setup.reader.isAncestorOf(focused)
    QTest.mouseClick(setup.window, LEFT, NONE, setup.mate_centre())
    assert QApplication.focusWidget() is focused
    assert setup.reader.editor is not None  # still in edit mode, still typing there


def test_a_drag_moves_it_keeps_the_place_and_leaves_the_focus(qtbot: QtBot, setup: Setup) -> None:
    assert setup.reader.enter_edit_mode()
    assert setup.reader.note_view.edit(setup.ids[CAPACITY])
    focused = QApplication.focusWidget()
    start = setup.mate_centre()
    end = start - QPoint(400, 300)
    QTest.mousePress(setup.window, LEFT, NONE, start)
    for step in range(1, 6):
        QTest.mouseMove(setup.window, start + (end - start) * step / 5)
    QTest.mouseRelease(setup.window, LEFT, NONE, end)
    assert QApplication.focusWidget() is focused
    assert setup.mate.mapTo(setup.widget, setup.mate.rect().center()) == end
    place = setup.prefs.notemate_place()
    assert mate.corner_of(place) is None and 0 < place[0] < 1 and 0 < place[1] < 1
    again = AppSettings(QSettings(str(setup.tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    assert again.notemate_place() == pytest.approx(place)  # survives a restart


def test_a_drag_cannot_take_it_off_screen(setup: Setup) -> None:
    start = setup.mate_centre()
    QTest.mousePress(setup.window, LEFT, NONE, start)
    QTest.mouseMove(setup.window, start + QPoint(3000, 3000))
    QTest.mouseRelease(setup.window, LEFT, NONE, start + QPoint(3000, 3000))
    assert setup.prefs.notemate_place() == (1.0, 1.0)
    assert setup.reader.rect().contains(setup.mate.geometry())


def test_the_corner_handle_resizes_it_with_its_shape(setup: Setup) -> None:
    focused = QApplication.focusWidget()
    handle = setup.mate.handle_rect()
    assert handle.topLeft() == QPoint(0, 0)  # bottom right: the handle faces the middle
    bottom_right = setup.mate.geometry().bottomRight()
    start = setup.at(setup.mate, handle.center())
    end = start - QPoint(80, 0)
    QTest.mousePress(setup.window, LEFT, NONE, start)
    QTest.mouseMove(setup.window, end)
    QTest.mouseRelease(setup.window, LEFT, NONE, end)
    size = setup.prefs.get(store.NOTEMATE_SIZE)
    assert size > 200
    assert setup.mate.width() == size and setup.mate.height() == size // 2
    assert setup.mate.geometry().bottomRight() == bottom_right  # its corner stayed put
    assert QApplication.focusWidget() is focused


def test_the_wheel_resizes_it_and_not_the_note(setup: Setup) -> None:
    focused = QApplication.focusWidget()
    scroll = setup.reader.note_view.verticalScrollBar().value()
    centre = QPointF(setup.mate.rect().center())
    event = QWheelEvent(
        centre,
        QPointF(setup.mate.mapToGlobal(centre.toPoint())),
        QPoint(),
        QPoint(0, 240),
        Qt.MouseButton.NoButton,
        NONE,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(setup.mate, event)
    assert setup.prefs.get(store.NOTEMATE_SIZE) == mate.wheel_size(160, 2)
    assert setup.reader.note_view.verticalScrollBar().value() == scroll
    assert QApplication.focusWidget() is focused
    assert mate.corner_of(setup.prefs.notemate_place()) is Corner.BOTTOM_RIGHT


def _over_row(setup: Setup, text: str) -> QPoint:
    """Put the notemate over the row with ``text``; the row's middle, in the window."""
    row = setup.reader.note_view.row(setup.ids[text])
    assert row is not None
    centre = row.mapTo(setup.reader, row.rect().center())
    size = (setup.mate.width(), setup.mate.height())
    top_left = (centre.x() - size[0] // 2, centre.y() - size[1] // 2)
    area = (setup.reader.width(), setup.reader.height())
    setup.prefs.set_notemate_place(mate.fraction_at(area, size, top_left))
    assert setup.mate.geometry().contains(centre)
    return row.mapTo(setup.widget, row.rect().center())


def test_without_click_through_a_click_on_it_does_not_reach_the_row(setup: Setup) -> None:
    point = _over_row(setup, CAPACITY)
    setup.home.setFocus()
    QTest.mouseClick(setup.window, LEFT, NONE, point)
    assert QApplication.focusWidget() is setup.home  # the row under it got no click


def test_click_through_lets_the_click_reach_the_row(setup: Setup) -> None:
    setup.prefs.set(store.NOTEMATE_CLICK_THROUGH, True)
    point = _over_row(setup, CAPACITY)
    assert setup.mate.testAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
    setup.home.setFocus()
    QTest.mouseClick(setup.window, LEFT, NONE, point)
    assert QApplication.focusWidget() is setup.reader.note_view.row(setup.ids[CAPACITY])


def test_hidden_in_settings_it_does_not_show(setup: Setup) -> None:
    setup.prefs.set(store.NOTEMATE_SHOWN, False)
    assert not setup.mate.isVisible()
    assert setup.mate.toggle_shown()
    assert setup.mate.isVisible() and setup.prefs.get(store.NOTEMATE_SHOWN)


def test_opacity_and_size_follow_settings(setup: Setup) -> None:
    setup.prefs.set(store.NOTEMATE_SIZE, 300)
    assert (setup.mate.width(), setup.mate.height()) == (300, 150)
    solid = setup.mate.grab().toImage().pixelColor(150, 75)
    setup.prefs.set(store.NOTEMATE_OPACITY, 40)
    faded = setup.mate.grab().toImage().pixelColor(150, 75)
    assert solid == QColor(COLOURS[0])
    assert faded != solid


def test_a_broken_copy_shows_no_notemate_and_says_why(qtbot: QtBot, tmp_path: Path) -> None:
    setup = Setup(qtbot, tmp_path)
    file = setup.prefs.get(store.NOTEMATE_FILE)
    setup.files.path(file).write_bytes(b"not a picture any more")
    again = Notemate(setup.reader, setup.prefs, setup.files)
    assert not again.isVisible() and again.player is None
    assert again.problem == BROKEN_TEXT
    assert not again.toggle_shown()


def test_removing_it_hides_it_and_a_reset_deletes_the_copy(setup: Setup) -> None:
    file = setup.prefs.get(store.NOTEMATE_FILE)
    setup.prefs.reset()  # Reset to defaults: no notemate
    assert not setup.mate.isVisible()
    assert not setup.files.path(file).exists()


# Playback


def test_it_plays_caches_its_frames_and_pauses_when_hidden(qtbot: QtBot, setup: Setup) -> None:
    motion.set_override(Motion.FULL)
    setup.mate.apply()
    player = setup.mate.player
    assert player is not None and player.animated
    qtbot.waitUntil(player.is_playing)
    qtbot.waitUntil(lambda: player.complete, timeout=5000)
    assert player.cached_frames == len(COLOURS)  # each frame decoded once, at the shown size
    assert player.pixmap().deviceIndependentSize().toSize() == setup.mate.size()
    setup.reader.hide()  # another screen in front: the Notebooks screen, Settings
    assert not player.is_playing()
    setup.reader.show()
    qtbot.waitUntil(player.is_playing)
    setup.widget.showMinimized()
    qtbot.waitUntil(lambda: not player.is_playing())


def test_only_the_first_frame_is_decoded_on_the_ui_thread(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Task 9.14: a pack of big pictures froze Settings while they were decoded. Here each
    frame takes 80 ms, for six pictures at once, and the app's own timer still runs."""
    real = _Stream.read
    here = threading.get_ident()
    on_ui: list[bool] = []

    def slow(stream: _Stream) -> Decoded | None:
        on_ui.append(threading.get_ident() == here)
        if not on_ui[-1]:
            time.sleep(0.08)
        return real(stream)

    monkeypatch.setattr(_Stream, "read", slow)
    players = [FramePlayer(_gif(tmp_path, f"{n}.gif", 40 + n)) for n in range(6)]
    for player in players:
        player.set_target(player.picture_size)
    assert on_ui == [True] * len(players)
    ticks: list[float] = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    timer.start(10)
    for player in players:
        player.set_running(True)
    qtbot.waitUntil(lambda: all(p.complete for p in players), timeout=10000)
    timer.stop()
    assert sum(on_ui) == len(players)  # every later frame on another thread
    assert all(p.cached_frames == len(COLOURS) and p.is_playing() for p in players)
    assert max(b - a for a, b in itertools.pairwise(ticks)) < 0.4  # 24 frames took 1 s
    for player in players:
        player.close()


def test_a_picture_can_be_deleted_while_its_next_frame_is_read(
    qtbot: QtBot, tmp_path: Path
) -> None:
    path = _gif(tmp_path)
    player = FramePlayer(path)
    player.set_target(player.picture_size)
    player.set_running(True)
    player.close()  # waits for the frame being read
    path.unlink()
    qtbot.wait(50)  # a late frame goes nowhere
    assert player.frame_index == 0 and not player.is_playing()


def test_with_interface_motion_off_it_shows_its_first_frame(qtbot: QtBot, setup: Setup) -> None:
    player = setup.mate.player
    assert player is not None
    motion.set_override(Motion.FULL)
    setup.prefs.set(store.INTERFACE_MOTION, Motion.FULL)
    qtbot.waitUntil(lambda: player.frame_index > 0)
    motion.set_override(Motion.OFF)
    setup.prefs.set(store.INTERFACE_MOTION, Motion.OFF)
    assert player.frame_index == 0 and not player.is_playing()
    QTest.qWait(100)
    assert player.frame_index == 0


def test_with_play_animated_pictures_off_it_shows_its_first_frame(
    qtbot: QtBot, setup: Setup
) -> None:
    motion.set_override(Motion.FULL)
    setup.mate.apply()
    player = setup.mate.player
    assert player is not None
    qtbot.waitUntil(lambda: player.frame_index > 0)
    set_animations_enabled(False)
    assert player.frame_index == 0 and not player.is_playing()


def test_a_still_picture_shows_one_frame(qtbot: QtBot, tmp_path: Path) -> None:
    setup = Setup(qtbot, tmp_path, picture=_png(tmp_path))
    player = setup.mate.player
    assert player is not None and not player.animated
    assert (setup.mate.width(), setup.mate.height()) == (80, 160)


# Settings


@pytest.fixture
def screen(qtbot: QtBot, tmp_path: Path) -> SettingsScreen:
    prefs = AppSettings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    page = SettingsScreen(prefs, tmp_path)
    qtbot.addWidget(page)
    page.resize(1300, 900)
    page.show()
    qtbot.waitExposed(page)
    return page


def _prefs(screen: SettingsScreen) -> AppSettings:
    return screen._prefs


def test_settings_without_a_notemate_greys_out_its_rows(screen: SettingsScreen) -> None:
    assert screen.notemate.notemate_add.text() == "Add…"
    assert screen.notemate.notemate_add.isEnabled()
    assert not screen.notemate.notemate_strip.isVisible()
    assert not screen.notemate.notemate_remove.isVisible()
    assert not screen.notemate.corner_picker.isEnabled()
    assert not screen.kit.controls[store.NOTEMATE_SIZE.key].isEnabled()


def test_adding_in_settings_shows_a_playing_tile(
    qtbot: QtBot, screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "elsewhere").mkdir()
    picture = _gif(tmp_path / "elsewhere")
    monkeypatch.setattr(screen.notemate, "_ask_notemate_file", lambda _start: str(picture))
    QTest.mouseClick(screen.notemate.notemate_add, LEFT)
    prefs = _prefs(screen)
    file = prefs.get(store.NOTEMATE_FILE)
    assert file and (tmp_path / NOTEMATE_DIR / file).is_file()
    assert prefs.get(store.NOTEMATE_SHOWN)
    strip = screen.notemate.notemate_strip
    assert strip.isVisible() and len(strip.tiles) == 1
    preview = strip.tiles[0].preview
    qtbot.waitUntil(lambda: preview.player is not None)  # opened on a thread
    assert strip.tiles[0].label.text() == "Main"
    assert (
        screen.notemate.notemate_remove.isVisible() and screen.notemate.notemate_remove.isEnabled()
    )
    assert not screen.notemate.notemate_use_main.isEnabled()  # it is the main one
    assert screen.notemate.corner_picker.isEnabled()
    assert screen.notemate.corner_picker.corner is Corner.BOTTOM_RIGHT
    assert QApplication.focusWidget() is strip


def test_settings_opens_its_previews_off_the_ui_thread(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Settings is prepared just after the start, and opening a big pack's pictures then froze
    the app for over half a second. Here each takes 0.1 s, and the app's timer still runs."""
    real, here = player_module._look, threading.get_ident()
    on_ui: list[bool] = []

    def slow(*args: Any) -> Opened:
        on_ui.append(threading.get_ident() == here)
        time.sleep(0.1)
        return real(*args)

    files = NotemateFiles(tmp_path)
    names = [files.choose(_gif(tmp_path, f"{n}.gif", 40 + n)) for n in range(5)]
    prefs = AppSettings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    prefs.set_notemate_pictures(names)
    monkeypatch.setattr(player_module, "_look", slow)
    page = SettingsScreen(prefs, tmp_path, build_now=False)  # never shown
    qtbot.addWidget(page)
    while page.build_next():
        pass
    tiles = page.notemate.notemate_strip.tiles
    assert len(tiles) == 5
    ticks: list[float] = []
    timer = QTimer()
    timer.timeout.connect(lambda: ticks.append(time.monotonic()))
    timer.start(10)
    qtbot.waitUntil(lambda: all(t.preview.player is not None for t in tiles), timeout=10000)
    timer.stop()
    assert on_ui == [False] * 5  # each opened once, none here
    assert max(b - a for a, b in itertools.pairwise(ticks)) < 0.3  # all five took 0.5 s
    for tile in tiles:
        player = tile.preview.player
        assert player is not None and player.animated and player.cached_frames == 1
        shown = player.pixmap().deviceIndependentSize().toSize()
        assert max(shown.width(), shown.height()) == 68  # as large as its box
        assert not player.is_playing()


def test_a_preview_removed_while_it_opens_lets_go_of_its_file(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real, started = player_module._look, threading.Event()

    def slow(*args: Any) -> Opened:
        started.set()
        time.sleep(0.1)
        return real(*args)

    monkeypatch.setattr(player_module, "_look", slow)
    path, other = _gif(tmp_path), _gif(tmp_path, "other.gif", 30)
    preview = NotematePreview()
    qtbot.addWidget(preview)
    preview.set_path(path)
    assert started.wait(5)
    preview.set_path(other)  # waits for the first
    path.unlink()
    qtbot.waitUntil(lambda: preview.player is not None)
    assert preview.player is not None and preview.player.picture_size.width() == 30


def test_a_broken_main_picture_greys_out_the_rows_once_it_was_opened(
    qtbot: QtBot, tmp_path: Path
) -> None:
    files = NotemateFiles(tmp_path)
    name = files.choose(_gif(tmp_path))
    files.path(name).write_bytes(b"not a picture any more")
    prefs = AppSettings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    prefs.set_notemate_pictures([name])
    page = SettingsScreen(prefs, tmp_path)
    qtbot.addWidget(page)
    qtbot.waitUntil(lambda: not page.notemate.corner_picker.isEnabled())
    label = page.notemate.notemate_picture_row.description_label
    assert label.property("warning") is True
    assert page.notemate.notemate_strip.tiles[0].preview.accessibleName() == "No notemate"


def test_a_bad_file_in_settings_says_why_in_the_danger_colour(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bad = tmp_path / "clip.mp4"
    bad.write_bytes(b"\0\0\0\x18ftypisom" + b"\0" * 64)
    monkeypatch.setattr(screen.notemate, "_ask_notemate_file", lambda _start: str(bad))
    QTest.mouseClick(screen.notemate.notemate_add, LEFT)
    label = screen.notemate.notemate_picture_row.description_label
    assert label.text() == f'"clip.mp4" can\'t be shown. {VIDEO_MESSAGE}'
    assert label.property("warning") is True
    assert _prefs(screen).get(store.NOTEMATE_FILE) == ""
    assert screen.notemate.notemate_strip.tiles == []
    assert QApplication.focusWidget() is screen.notemate.notemate_add


def test_remove_in_settings_deletes_the_copy(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(screen.notemate, "_ask_notemate_file", lambda _start: str(_gif(tmp_path)))
    QTest.mouseClick(screen.notemate.notemate_add, LEFT)
    file = _prefs(screen).get(store.NOTEMATE_FILE)
    QTest.mouseClick(screen.notemate.notemate_remove, LEFT)
    assert _prefs(screen).get(store.NOTEMATE_FILE) == ""
    assert not (tmp_path / NOTEMATE_DIR / file).exists()
    assert QApplication.focusWidget() is screen.notemate.notemate_add  # not on the hidden button
    assert not screen.notemate.corner_picker.isEnabled()


def test_placement_corners_by_click_and_arrow_keys_and_reset(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(screen.notemate, "_ask_notemate_file", lambda _start: str(_gif(tmp_path)))
    QTest.mouseClick(screen.notemate.notemate_add, LEFT)
    prefs = _prefs(screen)
    picker = screen.notemate.corner_picker
    assert set(picker.buttons) == set(Corner)  # four corners, no centre
    QTest.mouseClick(picker.buttons[Corner.TOP_LEFT], LEFT)
    assert prefs.notemate_place() == (0.0, 0.0)
    assert picker.label.text() == "Top left"
    QTest.keyClick(picker.buttons[Corner.TOP_LEFT], Qt.Key.Key_Right)
    assert prefs.notemate_place() == (1.0, 0.0)
    assert picker.buttons[Corner.TOP_RIGHT].hasFocus()
    QTest.keyClick(picker.buttons[Corner.TOP_RIGHT], Qt.Key.Key_Down)
    assert mate.corner_of(prefs.notemate_place()) is Corner.BOTTOM_RIGHT
    prefs.set_notemate_place((0.3, 0.6))  # dragged on the notebook screen
    assert picker.corner is None and picker.label.text() == "Custom"
    prefs.set(store.NOTEMATE_SIZE, 300)
    QTest.mouseClick(screen.notemate.notemate_reset, LEFT)
    assert prefs.notemate_place() == mate.DEFAULT_FRACTION
    assert prefs.get(store.NOTEMATE_SIZE) == mate.DEFAULT_SIZE


def test_size_and_opacity_fields_set_the_settings(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(screen.notemate, "_ask_notemate_file", lambda _start: str(_gif(tmp_path)))
    QTest.mouseClick(screen.notemate.notemate_add, LEFT)
    prefs = _prefs(screen)
    size = screen.kit.controls[store.NOTEMATE_SIZE.key]
    size.setFocus()
    QTest.keyClick(size.focusProxy() or size, Qt.Key.Key_End)
    assert prefs.get(store.NOTEMATE_SIZE) == mate.MAX_SIZE
    opacity = screen.kit.controls[store.NOTEMATE_OPACITY.key]
    QTest.keyClick(opacity.focusProxy() or opacity, Qt.Key.Key_Home)
    assert prefs.get(store.NOTEMATE_OPACITY) == mate.MIN_OPACITY


def test_settings_search_finds_the_notemate(screen: SettingsScreen) -> None:
    screen.search.setText("notemate")
    assert screen.finder.matches
    screen.search.setText("gif")
    assert screen.notemate.notemate_picture_row in screen.finder.matches


# The window: only inside a notebook, and the shortcut


@pytest.fixture
def window(qtbot: QtBot, tmp_path: Path) -> MainWindow:
    db_path = tmp_path / "library.db"
    repo = Repository(connect(db_path))
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    files = NotemateFiles(tmp_path)
    settings.setValue(store.NOTEMATE_FILE.key, files.choose(_gif(tmp_path)))
    win = MainWindow(
        ImportScreen(repo, db_path, tmp_path),
        notebooks_screen=NotebooksScreen(repo, tmp_path, settings=settings),
    )
    qtbot.addWidget(win)
    win.resize(1300, 800)
    win.show()
    qtbot.waitExposed(win)
    win.activateWindow()
    qtbot.waitUntil(win.isActiveWindow)
    return win


def test_only_inside_a_notebook(window: MainWindow) -> None:
    item = window.notemate
    assert item is not None and window.notebooks_screen is not None
    assert not item.isVisible()  # the Notebooks screen
    repo = window.notebooks_screen.repo
    book = repo.create_notebook("Physics")
    _lecture(repo, book.id)
    window.open_notebook(book.id)
    assert item.isVisible()
    window.toggle_settings()
    assert not item.isVisible()
    window.leave_settings()
    assert item.isVisible()
    window.show_notebooks()
    assert not item.isVisible()


def test_the_shortcut_shows_and_hides_it_and_keeps_the_focus(window: MainWindow) -> None:
    assert "notemate" in shortcuts.bound_names(window)
    assert shortcuts.keys("notemate") == ("Ctrl+Shift+P",)
    assert not shortcuts.default_clashes()
    item = window.notemate
    assert item is not None and window.notebooks_screen is not None
    repo = window.notebooks_screen.repo
    book = repo.create_notebook("Physics")
    _lecture(repo, book.id)
    window.open_notebook(book.id)
    focused = QApplication.focusWidget()
    assert focused is not None
    keys = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.ShiftModifier
    QTest.keyClick(focused, Qt.Key.Key_P, keys)
    assert not item.isVisible()
    assert not window.prefs.get(store.NOTEMATE_SHOWN)
    assert QApplication.focusWidget() is focused
    QTest.keyClick(focused, Qt.Key.Key_P, keys)
    assert item.isVisible()


# Backup and restore


def test_backup_and_restore_carry_the_notemate(tmp_path: Path) -> None:
    library = tmp_path / "library"
    library.mkdir()
    connect(library / "library.db").close()
    name = NotemateFiles(library).choose(_gif(tmp_path))
    (library / "settings.ini").write_text(f"[notemate]\nfile={name}\n", encoding="utf-8")
    target = create_backup(library, tmp_path / "backup.zip")
    with zipfile.ZipFile(target) as archive:
        assert f"{NOTEMATE_DIR}/{name}" in archive.namelist()
    assert read_manifest(target).format == FORMAT_VERSION == 3  # older apps refuse it
    other = tmp_path / "other"
    other.mkdir()
    stage_restore(target, other)
    assert (other / ".restore" / NOTEMATE_DIR / name).is_file()

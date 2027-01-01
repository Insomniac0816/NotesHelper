"""The Home wallpaper's rotation (task 7.5): Default, Cycle and Slideshow, the set of
pictures, the Slideshow's speed and pause, and Reset to defaults."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.ui import animation
from notes_helper.ui.settings import store
from notes_helper.ui.settings.controls import SegmentedControl
from notes_helper.ui.settings.rotation import HomeRotation
from notes_helper.ui.settings.store import Place, Rotation
from notes_helper.ui.settings.wallpaper import (
    FEW_PICTURES_TEXT,
    ChooseWallpaperSetPopup,
    WallpaperGallery,
)
from test_settings_screen import App, _photo, _window

WAIT_MS = 3000
COLOURS = ("#ff0000", "#00ff00", "#0000ff")


@pytest.fixture(autouse=True)
def _in_front(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Tests run while other apps may be in front: count this one as active."""
    monkeypatch.setattr(animation, "app_in_front", lambda: True)
    yield


@pytest.fixture
def app(qtbot: QtBot, tmp_path: Path) -> App:
    return _window(qtbot, tmp_path)


def _pictures(app: App, count: int = 3) -> list[str]:
    gallery = WallpaperGallery(app.folder)
    return [
        gallery.add(_photo(app.folder / f"p{i}.png", colour=COLOURS[i])).file_name
        for i in range(count)
    ]


def _rotation(app: App) -> HomeRotation:
    rotation = app.window.home_rotation
    assert rotation is not None
    return rotation


def _home_file(app: App) -> str | None:
    layer = app.window.wallpaper_layer(Place.HOME)
    assert layer is not None
    return layer.wallpaper.file if layer.showing else None


def _shown(app: App) -> str:
    """The rotating picture on Home now."""
    file = _home_file(app)
    assert file is not None
    return file


def _reopen_home(app: App) -> None:
    app.window._on_rail("settings")
    app.window.leave_settings()
    assert app.window.current_page() is app.window.notebooks_screen


def test_default_shows_the_one_chosen_picture(app: App) -> None:
    first, second, _third = _pictures(app)
    app.prefs.set_wallpaper_file(Place.HOME, first, (0.2, 0.3))
    app.prefs.set_home_set([first, second])  # a set alone changes nothing
    _reopen_home(app)
    assert _home_file(app) == first
    assert app.window.wallpaper_layer(Place.HOME).wallpaper.focus == (0.2, 0.3)  # type: ignore[union-attr]


def test_cycle_shows_every_picture_once_then_goes_on_after_a_restart(
    qtbot: QtBot, tmp_path: Path
) -> None:
    app = _window(qtbot, tmp_path)
    pictures = _pictures(app)
    app.prefs.set_wallpaper_file(Place.NOTEBOOK, pictures[0], (0.5, 0.5))
    app.prefs.set_home_set(pictures)
    app.prefs.set(store.HOME_ROTATION, Rotation.CYCLE)
    seen = [_shown(app)]  # Home is open: it shows one at once
    _reopen_home(app)
    seen.append(_shown(app))
    assert len(set(seen)) == 2 and set(seen) <= set(pictures)  # no repeat yet
    space = app.window.wallpaper_layer(Place.NOTEBOOK)
    assert space is not None and space.wallpaper.file == pictures[0]  # unchanged
    app.prefs.sync()
    app.window.close()

    again = _window(qtbot, tmp_path, app.repo)  # the app starts on Home: the third picture
    seen.append(_shown(again))
    assert sorted(seen) == sorted(pictures)
    _reopen_home(again)
    assert _home_file(again) != seen[-1]  # a new round, never the same twice in a row
    assert _home_file(again) in pictures


def test_a_set_of_fewer_than_two_works_like_default(app: App) -> None:
    first, second, _third = _pictures(app)
    app.prefs.set_wallpaper_file(Place.HOME, first, (0.5, 0.5))
    app.prefs.set(store.HOME_ROTATION, Rotation.CYCLE)
    app.prefs.set_home_set([second])
    _reopen_home(app)
    assert _rotation(app).mode() is Rotation.DEFAULT
    assert _home_file(app) == first


def test_a_picture_deleted_from_the_gallery_leaves_the_set(app: App) -> None:
    first, second, third = _pictures(app)
    app.prefs.set_home_set([first, second, third])
    app.prefs.set(store.HOME_ROTATION, Rotation.SLIDESHOW)
    shown = _home_file(app)
    assert shown is not None
    app.window._on_rail("settings")
    popup = app.screen.wallpaper.choose_home_set()
    assert popup is not None
    popup.remove(shown)
    popup.reject()
    assert shown not in app.prefs.home_set() and len(app.prefs.home_set()) == 2
    assert _home_file(app) in app.prefs.home_set()
    popup = app.screen.wallpaper.choose_home_set()
    assert popup is not None
    popup.remove(app.prefs.home_set()[0])
    popup.reject()
    assert _rotation(app).mode() is Rotation.DEFAULT  # one left: Default
    assert _home_file(app) is None  # no chosen picture


def test_slideshow_changes_pictures_and_pauses_when_home_is_hidden(
    qtbot: QtBot, app: App, monkeypatch: pytest.MonkeyPatch
) -> None:
    pictures = _pictures(app)
    app.prefs.set_home_set(pictures)
    app.prefs.set(store.HOME_ROTATION, Rotation.SLIDESHOW)
    rotation = _rotation(app)
    clock = rotation.clock
    assert clock.interval_ms == 60_000 and clock.is_running()
    clock.set_interval(40)  # not a choice the student has: only to keep the test short
    first = _home_file(app)
    qtbot.waitUntil(lambda: _home_file(app) != first, timeout=WAIT_MS)

    app.window._on_rail("settings")  # Home hidden
    assert not clock.is_running()
    hidden = _home_file(app)
    QTest.qWait(200)
    assert _home_file(app) == hidden
    app.window.leave_settings()
    assert clock.is_running()

    monkeypatch.setattr(animation, "app_in_front", lambda: False)  # the app in the background
    rotation.gate.refresh()  # the app's state change calls this
    assert not clock.is_running()
    monkeypatch.setattr(animation, "app_in_front", lambda: True)
    rotation.gate.refresh()
    assert clock.is_running()

    app.prefs.set(store.ANIMATIONS, False)  # Play animations does not stop a slideshow
    assert clock.is_running()
    app.prefs.set(store.ANIMATIONS, True)

    app.prefs.set(store.HOME_SPEED, 300)
    assert clock.interval_ms == 300_000
    app.prefs.set(store.HOME_ROTATION, Rotation.CYCLE)
    assert not clock.is_running()


def test_reset_to_defaults_goes_back_to_default(app: App) -> None:
    pictures = _pictures(app)
    app.prefs.set_home_set(pictures)
    app.prefs.set(store.HOME_SPEED, 30)
    app.prefs.set(store.HOME_ROTATION, Rotation.CYCLE)
    _reopen_home(app)
    bag = app.prefs.get(store.HOME_BAG)
    assert bag
    app.prefs.reset()
    assert app.prefs.get(store.HOME_ROTATION) is Rotation.DEFAULT
    assert app.prefs.home_set() == () and app.prefs.get(store.HOME_SPEED) == 60
    assert app.prefs.get(store.HOME_BAG) == bag  # not a choice: kept, like the help keys
    assert _home_file(app) is None


# The Settings screen


def _click_segment(control: SegmentedControl, value: str) -> None:
    QTest.mouseClick(control.button(value), Qt.MouseButton.LeftButton)


def test_the_set_and_speed_rows_show_only_when_they_count(app: App) -> None:
    app.window._on_rail("settings")
    screen = app.screen
    screen.show_category("wallpaper")
    mode = screen.kit.controls[store.HOME_ROTATION.key]
    assert isinstance(mode, SegmentedControl)
    set_row, speed_row = screen.wallpaper.home_set_row, screen.wallpaper.home_speed_row
    assert set_row is not None and speed_row is not None
    assert set_row.isHidden() and speed_row.isHidden()
    _click_segment(mode, "cycle")
    assert app.prefs.get(store.HOME_ROTATION) is Rotation.CYCLE
    assert not set_row.isHidden() and speed_row.isHidden()
    assert set_row.description_label.text() == FEW_PICTURES_TEXT  # said beside the control
    _click_segment(mode, "slideshow")
    assert not set_row.isHidden() and not speed_row.isHidden()
    speed = screen.kit.controls[store.HOME_SPEED.key]
    assert speed.isVisible()
    screen.search.setText("speed")
    assert speed_row in screen.finder.matches
    screen.search.clear()
    _click_segment(mode, "default")
    assert set_row.isHidden() and speed_row.isHidden()
    screen.search.setText("slideshow speed")
    assert speed_row not in screen.finder.matches  # a hidden row is not a match


def test_ticking_pictures_in_the_gallery_picks_the_set(qtbot: QtBot, app: App) -> None:
    pictures = _pictures(app)
    app.prefs.set(store.HOME_ROTATION, Rotation.CYCLE)
    app.window._on_rail("settings")
    screen = app.screen
    screen.show_category("wallpaper")
    button = screen.wallpaper.home_set_button
    assert button is not None
    QTest.mouseClick(button, Qt.MouseButton.LeftButton)
    popup = app.window.findChild(ChooseWallpaperSetPopup)
    assert popup is not None
    qtbot.waitUntil(popup.isVisible, timeout=WAIT_MS)
    assert not popup.position_panel.isVisible()  # a rotating picture shows its centre
    tiles = popup.tiles
    assert len(tiles) == 3 and not any(t.isChecked() for t in tiles)
    for tile in tiles[:2]:
        QTest.mouseClick(tile, Qt.MouseButton.LeftButton, pos=QPoint(40, 60))
        assert QApplication.focusWidget() is tile
    assert [t.isChecked() for t in tiles] == [True, True, False]
    assert "2 pictures ticked" in popup.subtitle_label.text()
    tiles[0].setFocus()
    QTest.keyClick(tiles[0], Qt.Key.Key_Space)  # the keyboard unticks too
    assert not tiles[0].isChecked()
    QTest.keyClick(tiles[0], Qt.Key.Key_Space)
    for _ in range(2):
        focused = QApplication.focusWidget()
        assert focused is not None
        QTest.keyClick(focused, Qt.Key.Key_Right)
    assert QApplication.focusWidget() is tiles[2]
    QTest.keyClick(tiles[2], Qt.Key.Key_Space)
    assert popup.chosen == tuple(t.file_name for t in tiles)
    QTest.mouseClick(popup.no_cover_button, Qt.MouseButton.LeftButton)  # Untick all
    assert popup.chosen == ()
    QTest.mouseClick(tiles[1], Qt.MouseButton.LeftButton, pos=QPoint(40, 60))
    QTest.mouseClick(tiles[2], Qt.MouseButton.LeftButton, pos=QPoint(40, 60))
    QTest.mouseClick(popup.save_button, Qt.MouseButton.LeftButton)
    assert app.prefs.home_set() == (tiles[1].file_name, tiles[2].file_name)
    assert set(app.prefs.home_set()) <= set(pictures)
    row = screen.wallpaper.home_set_row
    assert row is not None and row.description_label.text().startswith("2 pictures")


def test_the_cover_gallery_has_no_ticks(qtbot: QtBot, app: App) -> None:
    pictures = _pictures(app, 1)
    app.window._on_rail("settings")
    popup = app.screen.wallpaper.choose_wallpaper(Place.HOME)
    assert popup is not None
    tile = popup.tile(pictures[0])
    assert tile is not None
    QTest.mouseClick(tile, Qt.MouseButton.LeftButton, pos=QPoint(40, 60))
    assert tile.isChecked() and not tile.ticks
    assert popup.position_panel.isVisibleTo(popup)  # one picture: its position as before

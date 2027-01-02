"""Task 8.21: the notemate's idle variants. The Idle set in the settings (the 8.20
notemate carries over), the player's loop end, the source switching pictures on the
notebook screen without the notemate moving, and the Settings strip (Add..., Remove,
Use as main) with real input and the focus checked."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QRect, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from animated_images import animated_gif
from notes_helper.core.notemate_idle import (
    MAX_IDLE_PICTURES,
    MAX_PICTURES,
    MAX_REACTION_PICTURES,
    State,
)
from notes_helper.core.settings_defs import Motion
from notes_helper.db import connect
from notes_helper.db.backup import FORMAT_VERSION, create_backup, read_manifest, stage_restore
from notes_helper.db.files import NOTEMATE_DIR
from notes_helper.ui import motion
from notes_helper.ui.notemate.files import NotemateFiles
from notes_helper.ui.notemate.player import FramePlayer
from notes_helper.ui.notemate.view import Notemate
from notes_helper.ui.settings import store
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.settings.store import AppSettings
from test_notemate_idle import Clock, FakeChance
from test_notemate_ui import COLOURS, Setup, _gif, _png
from test_notemate_ui import _theme as _theme  # the autouse theme fixture

LEFT = Qt.MouseButton.LeftButton


@pytest.fixture(autouse=True)
def _full_motion() -> Iterator[None]:
    motion.set_override(Motion.FULL)
    yield
    motion.set_override(None)


# The set in the settings


def test_an_8_20_notemate_carries_over_as_the_idle_main(tmp_path: Path) -> None:
    (tmp_path / "settings.ini").write_text("[notemate]\nfile=abc.gif\n", encoding="utf-8")
    prefs = AppSettings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    assert prefs.notemate_pictures() == ("abc.gif",)
    prefs.set_notemate_pictures(["abc.gif", "blink.gif"])
    assert prefs.get(store.NOTEMATE_FILE) == "abc.gif"  # an older app still shows it


def test_the_set_keeps_its_order_once_each_and_at_most_its_cap() -> None:
    prefs = AppSettings()
    names = [f"{n}.gif" for n in range(MAX_IDLE_PICTURES + 2)]
    prefs.set_notemate_pictures(["b.gif", "a.gif", "b.gif"])
    assert prefs.notemate_pictures() == ("b.gif", "a.gif")
    prefs.set_notemate_pictures(names)  # task 8.22: a pack may bring 40 for Idle
    assert prefs.notemate_pictures() == tuple(names[:MAX_IDLE_PICTURES])
    prefs.set_notemate_pictures(names, State.TYPING)  # and 4 for a reaction
    assert prefs.notemate_pictures(State.TYPING) == tuple(names[:MAX_REACTION_PICTURES])
    prefs.set_notemate_pictures([])
    assert prefs.notemate_pictures() == ()
    assert prefs.get(store.NOTEMATE_IDLE_VARIANTS) == ""


def test_a_listener_never_sees_half_a_set() -> None:
    prefs = AppSettings()
    prefs.set_notemate_pictures(["a.gif", "b.gif"])
    seen: list[tuple[str, ...]] = []
    prefs.changed.connect(lambda _key: seen.append(prefs.notemate_pictures()))
    prefs.set_notemate_pictures(["b.gif", "a.gif"])  # Use as main
    assert seen == [("b.gif", "a.gif")] * 2


# The player's loop


def test_the_player_says_when_a_loop_ends_and_how_long_it_is(qtbot: QtBot, tmp_path: Path) -> None:
    player = FramePlayer(_gif(tmp_path))
    assert player.loop_ms == len(COLOURS) * 20
    assert FramePlayer(_png(tmp_path)).loop_ms is None
    player.set_target(player.picture_size, 1.0)
    frames: list[int] = []
    player.loop_ended.connect(lambda: frames.append(player.frame_index))
    player.set_running(True)
    qtbot.waitUntil(lambda: len(frames) >= 2, timeout=3000)  # the first loop and a cached one
    assert frames[:2] == [0, 0]  # frame 0 shows again as it fires
    player.close()


# On the notebook screen


@pytest.fixture
def clock() -> Clock:
    return Clock()


def _mate(qtbot: QtBot, tmp_path: Path, clock: Clock, *, tall: bool = False) -> Setup:
    """A 40x20 main idle with one variant: a 20x40 tall one, or a 40x20 one."""
    (tmp_path / "pictures").mkdir()
    variant = tmp_path / "pictures" / "blink.gif"
    size = (20, 40) if tall else (40, 20)
    variant.write_bytes(animated_gif(*size, ["#ffffff", "#000000"], delay_cs=2))
    setup = Setup(qtbot, tmp_path, variants=[variant], clock=clock, chance=FakeChance())
    setup.mate.apply()
    return setup


def test_a_variant_plays_one_loop_after_the_minimum_then_the_main_idle(
    qtbot: QtBot, tmp_path: Path, clock: Clock
) -> None:
    setup = _mate(qtbot, tmp_path, clock)
    source = setup.mate.source
    main_file, variant_file = setup.prefs.notemate_pictures()
    main = source.main
    assert main is not None and source.animated
    qtbot.waitUntil(main.is_playing)
    loops: list[str] = []
    source.changed.connect(lambda: loops.append(source.playing))
    with qtbot.waitSignals([main.loop_ended, main.loop_ended], timeout=3000):
        pass  # two loops before the minimum: no switch
    assert source.playing == main_file
    clock.now += 60  # past the minimum (45 s) and the timer (15 s)
    qtbot.waitUntil(lambda: source.playing == variant_file, timeout=3000)
    assert not main.is_playing()  # only the variant plays
    variant = source.player
    assert variant is not None and variant is not main
    qtbot.waitUntil(lambda: source.playing == main_file, timeout=3000)  # after one loop
    qtbot.waitUntil(main.is_playing)
    assert source.schedule.on_screen() < 5  # the minimum starts again


def test_the_notemate_stays_put_whichever_picture_plays(
    qtbot: QtBot, tmp_path: Path, clock: Clock
) -> None:
    setup = _mate(qtbot, tmp_path, clock, tall=True)
    source = setup.mate.source
    box = setup.mate.geometry()
    assert (box.width(), box.height()) == (160, 80)
    assert source.picture_rect() == QRect(0, 0, 160, 80)
    clock.now += 60
    qtbot.waitUntil(lambda: source.player is not source.main, timeout=3000)
    assert setup.mate.geometry() == box  # the same place and size
    # The tall variant fits the box, against its bottom-right sides (it sits there).
    assert source.picture_rect() == QRect(120, 0, 40, 80)
    player = source.player
    assert player is not None
    assert player.pixmap().deviceIndependentSize().toSize() == source.picture_rect().size()


def test_paused_time_does_not_count_on_screen(qtbot: QtBot, tmp_path: Path, clock: Clock) -> None:
    setup = _mate(qtbot, tmp_path, clock)
    source = setup.mate.source
    assert source.main is not None
    qtbot.waitUntil(source.main.is_playing)
    clock.now += 10
    setup.reader.hide()  # another screen in front
    assert not source.schedule.running
    clock.now += 1000
    assert source.schedule.on_screen() == pytest.approx(10)
    setup.reader.show()
    qtbot.waitUntil(lambda: source.schedule.running)
    assert source.playing == setup.prefs.notemate_pictures()[0]


def test_with_animations_off_the_main_idle_shows_its_first_frame_and_never_switches(
    qtbot: QtBot, tmp_path: Path, clock: Clock
) -> None:
    setup = _mate(qtbot, tmp_path, clock)
    source = setup.mate.source
    main = source.main
    assert main is not None
    clock.now += 60
    qtbot.waitUntil(lambda: source.player is not main, timeout=3000)
    motion.set_override(Motion.OFF)
    setup.prefs.set(store.INTERFACE_MOTION, Motion.OFF)
    assert source.player is main and main.frame_index == 0  # the variant stopped at once
    clock.now += 600
    QTest.qWait(200)
    assert source.player is main and main.frame_index == 0


def test_removing_the_playing_variant_goes_back_to_the_main_idle(
    qtbot: QtBot, tmp_path: Path, clock: Clock
) -> None:
    setup = _mate(qtbot, tmp_path, clock)
    source = setup.mate.source
    main_file, variant_file = setup.prefs.notemate_pictures()
    clock.now += 60
    qtbot.waitUntil(lambda: source.playing == variant_file, timeout=3000)
    setup.prefs.set_notemate_pictures([main_file])
    assert source.playing == main_file
    assert not setup.files.path(variant_file).exists()  # its copy is pruned
    assert source.animated  # the main idle is animated: it plays on


def test_a_still_main_idle_with_variants_still_switches(qtbot: QtBot, tmp_path: Path) -> None:
    clock = Clock()
    setup = Setup(
        qtbot,
        tmp_path,
        picture=_png(tmp_path),
        variants=[_gif(tmp_path)],
        clock=clock,
        chance=FakeChance(),
    )
    source = setup.mate.source
    assert source.main is not None and not source.main.animated
    assert source.animated  # there are variants to switch to
    setup.mate.apply()
    qtbot.waitUntil(lambda: source.schedule.running)
    clock.now += 60
    source._still.timeout.emit()  # a still's "loop" (every 4 s)
    assert source.playing == setup.prefs.notemate_pictures()[1]


def test_a_new_notemate_prunes_copies_no_set_uses(qtbot: QtBot, tmp_path: Path) -> None:
    setup = Setup(qtbot, tmp_path, variants=[_png(tmp_path)])
    stray = setup.files.choose(_gif(tmp_path, "stray.gif", 30, 30))
    Notemate(setup.reader, setup.prefs, setup.files)
    assert {f.name for f in setup.files.files()} == set(setup.prefs.notemate_pictures())
    assert stray not in setup.prefs.notemate_pictures()


# Settings: the strip


@pytest.fixture
def screen(qtbot: QtBot, tmp_path: Path) -> SettingsScreen:
    prefs = AppSettings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    page = SettingsScreen(prefs, tmp_path)
    qtbot.addWidget(page)
    page.resize(1500, 900)
    page.show()
    qtbot.waitExposed(page)
    page.activateWindow()
    qtbot.waitUntil(page.isActiveWindow)
    return page


def _add(screen: SettingsScreen, monkeypatch: pytest.MonkeyPatch, picture: Path) -> None:
    monkeypatch.setattr(screen.notemate, "_ask_notemate_file", lambda _start: str(picture))
    QTest.mouseClick(screen.notemate.notemate_add, LEFT)


def _three(screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    for name, size in (("cat.gif", 40), ("blink.gif", 30), ("stretch.gif", 20)):
        _add(screen, monkeypatch, _gif(tmp_path, name, size, 20))
    names = list(screen._prefs.notemate_pictures())
    assert len(names) == 3
    return names


def test_add_puts_variants_after_the_main_one(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    names = _three(screen, tmp_path, monkeypatch)
    strip = screen.notemate.notemate_strip
    assert [t.label.text() for t in strip.tiles] == ["Main", "Variant 1", "Variant 2"]
    assert strip.current == 2  # the one just added
    assert QApplication.focusWidget() is strip
    assert screen.notemate.notemate_use_main.isEnabled()
    assert sorted(f.name for f in (tmp_path / NOTEMATE_DIR).iterdir()) == sorted(names)
    _add(screen, monkeypatch, _gif(tmp_path, "again.gif", 30, 20))  # the same as blink
    assert len(screen._prefs.notemate_pictures()) == 3
    assert strip.current == 1


def test_add_is_greyed_out_at_six(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for n in range(MAX_PICTURES):
        _add(screen, monkeypatch, _gif(tmp_path, f"p{n}.gif", 20 + n, 20))
    assert len(screen._prefs.notemate_pictures()) == MAX_PICTURES
    assert not screen.notemate.notemate_add.isEnabled()
    assert QApplication.focusWidget() is screen.notemate.notemate_strip  # not on the greyed button


def test_arrow_keys_and_clicks_pick_a_picture(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _three(screen, tmp_path, monkeypatch)
    strip = screen.notemate.notemate_strip
    QTest.keyClick(strip, Qt.Key.Key_Home)
    assert strip.current == 0 and not screen.notemate.notemate_use_main.isEnabled()
    QTest.keyClick(strip, Qt.Key.Key_Right)
    assert strip.current == 1 and screen.notemate.notemate_use_main.isEnabled()
    QTest.keyClick(strip, Qt.Key.Key_End)
    QTest.keyClick(strip, Qt.Key.Key_Right)  # stays on the last
    assert strip.current == 2
    QTest.keyClick(strip, Qt.Key.Key_Left)
    assert strip.current == 1
    screen.notemate.notemate_add.setFocus()
    tile = strip.tiles[0]
    QTest.mouseClick(tile.preview, LEFT, pos=tile.preview.rect().center())
    assert strip.current == 0
    assert QApplication.focusWidget() is strip


def test_use_as_main_by_click_keeps_the_focus_on_the_strip(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second, third = _three(screen, tmp_path, monkeypatch)
    strip = screen.notemate.notemate_strip
    QTest.keyClick(strip, Qt.Key.Key_Left)  # the second
    QTest.mouseClick(screen.notemate.notemate_use_main, LEFT)
    assert screen._prefs.notemate_pictures() == (second, first, third)
    assert screen._prefs.get(store.NOTEMATE_FILE) == second
    assert strip.current == 0
    assert not screen.notemate.notemate_use_main.isEnabled()
    assert QApplication.focusWidget() is strip
    # The keyboard way: Tab to the button, Space.
    QTest.keyClick(strip, Qt.Key.Key_End)
    screen.notemate.notemate_use_main.setFocus(Qt.FocusReason.TabFocusReason)
    QTest.keyClick(screen.notemate.notemate_use_main, Qt.Key.Key_Space)
    assert screen._prefs.notemate_pictures() == (third, second, first)
    assert QApplication.focusWidget() is strip


def test_remove_by_click_and_by_delete_prunes_the_copies(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, second, third = _three(screen, tmp_path, monkeypatch)
    strip = screen.notemate.notemate_strip
    folder = tmp_path / NOTEMATE_DIR
    QTest.keyClick(strip, Qt.Key.Key_Home)
    QTest.mouseClick(screen.notemate.notemate_remove, LEFT)  # the main one: the next is main now
    assert screen._prefs.notemate_pictures() == (second, third)
    assert not (folder / first).exists()
    assert strip.current == 0 and strip.tiles[0].label.text() == "Main"
    assert QApplication.focusWidget() is strip
    QTest.keyClick(strip, Qt.Key.Key_End)
    QTest.keyClick(strip, Qt.Key.Key_Delete)
    assert screen._prefs.notemate_pictures() == (second,)
    assert not (folder / third).exists()
    assert strip.current == 0
    assert QApplication.focusWidget() is strip
    QTest.keyClick(strip, Qt.Key.Key_Delete)  # the last: no notemate any more
    assert screen._prefs.notemate_pictures() == ()
    assert list(folder.iterdir()) == []
    assert QApplication.focusWidget() is screen.notemate.notemate_add
    assert not screen.notemate.corner_picker.isEnabled()


def test_a_broken_variant_says_so(
    qtbot: QtBot, screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _first, second, _third = _three(screen, tmp_path, monkeypatch)
    files = NotemateFiles(tmp_path)
    screen.notemate.notemate_strip.close_files()
    files.path(second).write_bytes(b"not a picture any more")
    screen.notemate._show_notemate()
    label = screen.notemate.notemate_picture_row.description_label
    qtbot.waitUntil(lambda: label.property("warning") is True)  # once its picture was opened
    assert "variant" in label.text()
    assert screen.notemate.corner_picker.isEnabled()  # the main one still shows


# Backup and restore


def test_backup_and_restore_carry_every_picture_of_the_set(tmp_path: Path) -> None:
    library = tmp_path / "library"
    library.mkdir()
    connect(library / "library.db").close()
    files = NotemateFiles(library)
    main = files.choose(_gif(tmp_path))
    variant = files.choose(_png(tmp_path))
    (library / "settings.ini").write_text(
        f"[notemate]\nfile={main}\nidle_variants={variant}\n", encoding="utf-8"
    )
    target = create_backup(library, tmp_path / "backup.zip")
    assert read_manifest(target).format == FORMAT_VERSION == 3
    other = tmp_path / "other"
    other.mkdir()
    stage_restore(target, other)
    for name in (main, variant):
        assert (other / ".restore" / NOTEMATE_DIR / name).is_file()
    restored = QSettings(str(other / ".restore" / "settings.ini"), QSettings.Format.IniFormat)
    assert AppSettings(restored).notemate_pictures() == (main, variant)

"""Task 9.14: the notemate's Liveliness (Calm, Normal, Lively). The row in Settings >
Notemate with real input and the focus checked, the notemate on the notebook screen following
it at once, a notemate from before the update left as it was, and backup and restore."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from pytestqt.qtbot import QtBot

from notes_helper.core.notemate_idle import Liveliness, State
from notes_helper.core.settings_defs import Motion
from notes_helper.db import connect
from notes_helper.db.backup import create_backup, stage_restore
from notes_helper.ui import motion
from notes_helper.ui.notemate.files import NotemateFiles
from notes_helper.ui.settings import store
from notes_helper.ui.settings.controls import SegmentedControl
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.settings.store import AppSettings
from test_notemate_idle import Clock, FakeChance
from test_notemate_reactions_settings import _idle
from test_notemate_reactions_settings import screen as screen  # the Settings fixture
from test_notemate_ui import Setup, _gif
from test_notemate_ui import _theme as _theme  # the autouse theme fixture

LEFT = Qt.MouseButton.LeftButton


@pytest.fixture(autouse=True)
def _full_motion() -> Iterator[None]:
    motion.set_override(Motion.FULL)
    yield
    motion.set_override(None)


def _control(screen: SettingsScreen) -> SegmentedControl:
    control = screen.kit.controls[store.NOTEMATE_LIVELINESS.key]
    assert isinstance(control, SegmentedControl)
    return control


def test_the_row_by_mouse_and_by_arrow_keys(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    control, prefs = _control(screen), screen._prefs
    assert not screen.notemate.notemate_liveliness_row.isEnabled()  # no notemate yet
    _idle(screen, tmp_path, monkeypatch)
    assert screen.notemate.notemate_liveliness_row.isEnabled()
    assert control.value == Liveliness.NORMAL
    lively = control.button(Liveliness.LIVELY)
    QTest.mouseClick(lively, LEFT)
    assert prefs.get(store.NOTEMATE_LIVELINESS) is Liveliness.LIVELY
    assert QApplication.focusWidget() is lively
    QTest.keyClick(lively, Qt.Key.Key_Left)
    assert prefs.get(store.NOTEMATE_LIVELINESS) is Liveliness.NORMAL
    QTest.keyClick(control.button(Liveliness.NORMAL), Qt.Key.Key_Left)
    assert prefs.get(store.NOTEMATE_LIVELINESS) is Liveliness.CALM
    assert QApplication.focusWidget() is control.button(Liveliness.CALM)


def test_search_finds_the_row(screen: SettingsScreen) -> None:
    screen.search.setText("liveliness")
    assert screen.notemate.notemate_liveliness_row in screen.finder.matches


def test_the_notemate_follows_it_at_once_and_keeps_playing(qtbot: QtBot, tmp_path: Path) -> None:
    clock = Clock()
    setup = Setup(
        qtbot,
        tmp_path,
        variants=[_gif(tmp_path, "blink.gif", 30, 20)],
        clock=clock,
        chance=FakeChance(),
    )
    source = setup.mate.source
    qtbot.waitUntil(lambda: source.schedule.running)
    main, blink = source.pictures()
    clock.now += 40  # past Lively's wait (30 s), not Normal's (60 s)
    ended: list[bool] = []
    assert source.main is not None
    source.main.loop_ended.connect(lambda: ended.append(True))
    qtbot.waitUntil(lambda: len(ended) >= 2, timeout=3000)
    assert source.playing == main
    player = source.main
    setup.prefs.set(store.NOTEMATE_LIVELINESS, Liveliness.LIVELY)
    assert source.main is player and source.playing == main  # not started again
    qtbot.waitUntil(lambda: source.playing == blink, timeout=3000)


def test_the_setting_is_read_when_the_app_starts(qtbot: QtBot, tmp_path: Path) -> None:
    (tmp_path / "settings.ini").write_text("[notemate]\nliveliness=calm\n", encoding="utf-8")
    setup = Setup(qtbot, tmp_path)
    assert setup.mate.source.schedule.liveliness is Liveliness.CALM


OLD_SETTINGS = (
    "[notemate]\nfile={main}\nidle_variants={blink}\ntyping={typing}\nreactions=false\n"
    "shown=true\nsize=220\nopacity=70\nclick_through=true\nx=0.25\ny=0.5\n"
)


def test_a_notemate_from_before_the_update_stays_as_it_was(qtbot: QtBot, tmp_path: Path) -> None:
    """1.3's settings.ini, which has no Liveliness: the same pictures, look and place, and
    the wait of 1.3."""
    files = NotemateFiles(tmp_path)
    main = files.choose(_gif(tmp_path))
    blink = files.choose(_gif(tmp_path, "blink.gif", 30, 20))
    typing = files.choose(_gif(tmp_path, "tap.gif", 20, 20))
    ini = tmp_path / "settings.ini"
    ini.write_text(OLD_SETTINGS.format(main=main, blink=blink, typing=typing), encoding="utf-8")
    prefs = AppSettings(QSettings(str(ini), QSettings.Format.IniFormat))
    page = SettingsScreen(prefs, tmp_path)
    qtbot.addWidget(page)
    page.show()
    qtbot.waitExposed(page)
    assert prefs.notemate_pictures() == (main, blink)
    assert prefs.notemate_pictures(State.TYPING) == (typing,)
    assert not prefs.get(store.NOTEMATE_REACTIONS) and prefs.get(store.NOTEMATE_SHOWN)
    assert prefs.get(store.NOTEMATE_SIZE) == 220 and prefs.get(store.NOTEMATE_OPACITY) == 70
    assert prefs.get(store.NOTEMATE_CLICK_THROUGH)
    assert prefs.notemate_place() == (0.25, 0.5)
    assert prefs.get(store.NOTEMATE_LIVELINESS) is Liveliness.NORMAL
    assert _control(page).value == Liveliness.NORMAL
    assert {f.name for f in files.files()} == {main, blink, typing}


def test_backup_and_restore_carry_it(tmp_path: Path) -> None:
    library = tmp_path / "library"
    library.mkdir()
    connect(library / "library.db").close()
    settings = QSettings(str(library / "settings.ini"), QSettings.Format.IniFormat)
    AppSettings(settings).set(store.NOTEMATE_LIVELINESS, Liveliness.CALM)
    settings.sync()
    target = create_backup(library, tmp_path / "backup.zip")
    other = tmp_path / "other"
    other.mkdir()
    stage_restore(target, other)
    restored = QSettings(str(other / ".restore" / "settings.ini"), QSettings.Format.IniFormat)
    assert AppSettings(restored).get(store.NOTEMATE_LIVELINESS) is Liveliness.CALM

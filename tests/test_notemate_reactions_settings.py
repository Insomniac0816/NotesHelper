"""Task 8.22: the Reactions rows in Settings > Notemate (real input, the focus checked),
Reset to defaults, backup, and adding a notemate pack (.zip): several states, the main
picture by its name, extras over the cap, a bad picture, an unsafe path, an oversized
entry, and the question before replacing or adding to a set."""

from __future__ import annotations

import zipfile
from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import QSettings, Qt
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
from notes_helper.core.notemate_pack import MAX_ENTRY_BYTES, NOT_A_PACK_MESSAGE
from notes_helper.core.settings_defs import Motion
from notes_helper.db import connect
from notes_helper.db.backup import create_backup, stage_restore
from notes_helper.db.files import NOTEMATE_DIR
from notes_helper.ui import motion
from notes_helper.ui.notemate.files import NotemateFiles
from notes_helper.ui.overlay import ConfirmPopup, popup_open
from notes_helper.ui.settings import store
from notes_helper.ui.settings.page_notemate import NOTEMATE_NO_PICTURES_TEXT
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.settings.store import AppSettings
from test_notemate_ui import COLOURS, Setup, _gif
from test_notemate_ui import _theme as _theme  # the autouse theme fixture

LEFT = Qt.MouseButton.LeftButton
REACTIONS = (State.TYPING, State.HAPPY, State.SLEEPING)


@pytest.fixture(autouse=True)
def _full_motion() -> Iterator[None]:
    motion.set_override(Motion.FULL)
    yield
    motion.set_override(None)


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


def _add(
    screen: SettingsScreen, monkeypatch: pytest.MonkeyPatch, picture: Path, state: State
) -> None:
    """Add... on ``state``'s row, by a click, choosing ``picture``."""
    monkeypatch.setattr(screen.notemate, "_ask_notemate_file", lambda _start: str(picture))
    button = screen.notemate.notemate_sets[state].add
    screen.notemate.notemate_sets[state].row.ensurePolished()
    QTest.mouseClick(button, LEFT)


def _idle(screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    _add(screen, monkeypatch, _gif(tmp_path, "cat.gif", 40, 20), State.IDLE)
    (name,) = screen._prefs.notemate_pictures()
    return name


# The rows


def test_reaction_rows_follow_the_notemate_and_the_switch(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = {state: screen.notemate.notemate_sets[state].row for state in REACTIONS}
    assert all(not row.isEnabled() for row in rows.values())  # no notemate yet
    assert NOTEMATE_NO_PICTURES_TEXT in rows[State.TYPING].description_label.text()
    _idle(screen, tmp_path, monkeypatch)
    assert all(row.isEnabled() for row in rows.values())
    assert screen.notemate.notemate_reactions_row.isEnabled()
    switch = screen.kit.controls[store.NOTEMATE_REACTIONS.key]
    _add(screen, monkeypatch, _gif(tmp_path, "tap.gif", 30, 20), State.TYPING)
    QTest.mouseClick(switch, LEFT, pos=switch.rect().center())
    assert not screen._prefs.get(store.NOTEMATE_REACTIONS)
    assert all(not row.isEnabled() for row in rows.values())
    assert screen._prefs.notemate_pictures(State.TYPING)  # kept while off
    QTest.mouseClick(switch, LEFT, pos=switch.rect().center())
    assert all(row.isEnabled() for row in rows.values())


def test_add_use_as_main_and_remove_on_a_reaction_row(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    idle = _idle(screen, tmp_path, monkeypatch)
    happy = screen.notemate.notemate_sets[State.HAPPY]
    _add(screen, monkeypatch, _gif(tmp_path, "jump.gif", 30, 20), State.HAPPY)
    _add(screen, monkeypatch, _gif(tmp_path, "cheer.gif", 20, 20), State.HAPPY)
    first, second = screen._prefs.notemate_pictures(State.HAPPY)
    assert QApplication.focusWidget() is happy.strip
    assert happy.strip.current == 1 and happy.row.details is not None
    assert happy.row.details.isVisible()
    assert NOTEMATE_NO_PICTURES_TEXT not in happy.row.description_label.text()
    QTest.mouseClick(happy.use_main, LEFT)
    assert screen._prefs.notemate_pictures(State.HAPPY) == (second, first)
    assert QApplication.focusWidget() is happy.strip
    assert screen._prefs.notemate_pictures() == (idle,)  # Idle untouched
    QTest.keyClick(happy.strip, Qt.Key.Key_End)
    QTest.mouseClick(happy.remove, LEFT)
    assert screen._prefs.notemate_pictures(State.HAPPY) == (second,)
    assert not (tmp_path / NOTEMATE_DIR / first).exists()
    assert QApplication.focusWidget() is happy.strip
    QTest.keyClick(happy.strip, Qt.Key.Key_Delete)
    assert screen._prefs.notemate_pictures(State.HAPPY) == ()
    assert QApplication.focusWidget() is happy.add
    assert (tmp_path / NOTEMATE_DIR / idle).exists()  # another set's copy stays


def test_reset_to_defaults_clears_every_state(qtbot: QtBot, tmp_path: Path) -> None:
    setup = Setup(qtbot, tmp_path)
    for state, size in zip(REACTIONS, (30, 20, 10), strict=True):
        name = setup.files.choose(_gif(tmp_path, f"{state}.gif", size, 20))
        setup.prefs.set_notemate_pictures([name], state)
    setup.prefs.set(store.NOTEMATE_REACTIONS, False)
    assert len(setup.files.files()) == 4
    setup.prefs.reset()
    assert all(setup.prefs.notemate_pictures(state) == () for state in State)
    assert setup.prefs.get(store.NOTEMATE_REACTIONS)
    assert setup.files.files() == []


def test_backup_and_restore_carry_every_state(tmp_path: Path) -> None:
    library = tmp_path / "library"
    library.mkdir()
    connect(library / "library.db").close()
    files = NotemateFiles(library)
    main = files.choose(_gif(tmp_path))
    typing = files.choose(_gif(tmp_path, "tap.gif", 30, 20))
    (library / "settings.ini").write_text(
        f"[notemate]\nfile={main}\ntyping={typing}\nreactions=false\n", encoding="utf-8"
    )
    target = create_backup(library, tmp_path / "backup.zip")
    other = tmp_path / "other"
    other.mkdir()
    stage_restore(target, other)
    assert (other / ".restore" / NOTEMATE_DIR / typing).is_file()
    restored = QSettings(str(other / ".restore" / "settings.ini"), QSettings.Format.IniFormat)
    prefs = AppSettings(restored)
    assert prefs.notemate_pictures(State.TYPING) == (typing,)
    assert not prefs.get(store.NOTEMATE_REACTIONS)


# The notemate pack


def _picture(width: int) -> bytes:
    return animated_gif(width, 20, COLOURS, delay_cs=2)


def _pack(path: Path, entries: dict[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in entries.items():
            archive.writestr(name, data)
    return path


def _report(qtbot: QtBot, screen: SettingsScreen) -> str:
    qtbot.waitUntil(lambda: screen.notemate.notemate_pack_report is not None)  # the question faded
    popup = screen.notemate.notemate_pack_report
    assert popup is not None
    screen.notemate.notemate_pack_report = None  # the next pack's comes anew
    qtbot.waitUntil(popup.isVisible)
    text = popup.message_label.text()
    QTest.mouseClick(popup.confirm_button, LEFT)  # OK
    qtbot.waitUntil(lambda: not popup_open(screen))
    return text


def test_a_pack_fills_each_state_and_names_what_it_skipped(
    qtbot: QtBot, screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entries = {
        "yawn.gif": _picture(21),
        "main.gif": _picture(22),
        "readme.txt": b"hello",
        "../escaped.gif": _picture(23),
        "typing/main.webp": _picture(50),  # a GIF named .webp: read by its content
        "happy/b.gif": _picture(31),
        "happy/a.gif": _picture(32),
        "happy/clip.gif": b"GIF89a but not really a picture",
        "sleeping/huge.gif": bytes(MAX_ENTRY_BYTES + 1),
        "sleeping/zzz.gif": _picture(41),
    }
    for n in range(1, 8):
        entries[f"typing/tap{n}.gif"] = _picture(50 + n)
    pack = _pack(tmp_path / "cats.zip", entries)
    _add(screen, monkeypatch, pack, State.IDLE)  # no notemate yet: only Idle's Add...
    text = _report(qtbot, screen)
    prefs = screen._prefs
    folder = tmp_path / NOTEMATE_DIR
    idle = prefs.notemate_pictures()
    typing = prefs.notemate_pictures(State.TYPING)
    happy = prefs.notemate_pictures(State.HAPPY)
    assert len(idle) == 2 and len(typing) == MAX_REACTION_PICTURES and len(happy) == 2
    assert len(prefs.notemate_pictures(State.SLEEPING)) == 1
    # Each main: Idle's main.gif, Typing's main.webp; Happy has none, so a.gif (by name).
    files = NotemateFiles(tmp_path)
    assert files.choose_data(_picture(22), "x.gif") == idle[0]
    assert files.choose_data(_picture(50), "x.gif") == typing[0]
    assert files.choose_data(_picture(32), "x.gif") == happy[0]
    assert prefs.get(store.NOTEMATE_SHOWN)
    assert {f.name for f in folder.iterdir()} == set(prefs.notemate_files_in_use())
    assert not (tmp_path / "escaped.gif").exists()
    assert text.startswith("Idle 2 pictures, Typing 4 pictures, Happy 2 pictures")
    for line in (
        '"readme.txt" not part of a pack.',
        '"../escaped.gif" not part of a pack.',
        '"sleeping/huge.gif" is larger than 30 MB.',
        '"typing/tap4.gif" Typing already has 4 pictures.',
        '"typing/tap7.gif" Typing already has 4 pictures.',
        '"happy/clip.gif" can\'t be shown.',
    ):
        assert line in text, line
    assert QApplication.focusWidget() is screen.notemate.notemate_strip
    assert all(screen.notemate.notemate_sets[state].row.isEnabled() for state in REACTIONS)


def test_a_pack_asks_before_replacing_or_adding_to_a_set(
    qtbot: QtBot, screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    idle = _idle(screen, tmp_path, monkeypatch)
    pack = _pack(tmp_path / "more.zip", {"blink.gif": _picture(25), "typing/t.gif": _picture(26)})
    prefs = screen._prefs

    def ask(question: str) -> ConfirmPopup:
        _add(screen, monkeypatch, pack, State.IDLE)
        popup = screen.notemate.notemate_pack_popup
        assert popup is not None
        qtbot.waitUntil(popup.isVisible)
        assert popup.message_label.text().startswith(question)
        return popup

    popup = ask("Idle already has pictures.")  # Typing has none yet
    QTest.mouseClick(popup.cancel_button, LEFT)
    qtbot.waitUntil(lambda: not popup_open(screen))
    assert prefs.notemate_pictures() == (idle,) and prefs.notemate_pictures(State.TYPING) == ()

    popup = ask("Idle already has pictures.")
    other = popup.other_button
    assert other is not None and other.text() == "Add to them"
    QTest.mouseClick(other, LEFT)
    _report(qtbot, screen)
    added = prefs.notemate_pictures()
    assert len(added) == 2 and added[0] == idle  # after the ones there
    assert len(prefs.notemate_pictures(State.TYPING)) == 1

    popup = ask("Idle and Typing already have pictures.")
    QTest.mouseClick(popup.confirm_button, LEFT)  # Replace them
    _report(qtbot, screen)
    assert prefs.notemate_pictures() == (added[1],)  # only the pack's
    assert not (tmp_path / NOTEMATE_DIR / idle).exists()  # the old copy is pruned
    assert QApplication.focusWidget() is screen.notemate.notemate_strip


def test_a_file_that_is_no_pack_says_so_under_the_row(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = tmp_path / "fake.zip"
    fake.write_bytes(b"not a zip")
    _add(screen, monkeypatch, fake, State.IDLE)
    label = screen.notemate.notemate_picture_row.description_label
    assert label.text() == f'"fake.zip" can\'t be shown. {NOT_A_PACK_MESSAGE}'
    assert label.property("warning") is True
    assert (
        screen.notemate.notemate_pack_popup is None and screen.notemate.notemate_pack_report is None
    )


def test_a_pack_keeps_every_copy_while_the_notemate_listens(
    qtbot: QtBot, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The notemate prunes copies no set uses as each set changes: a pack writes all its
    sets before any change fires, so none of its new copies goes."""
    setup = Setup(qtbot, tmp_path)  # a notemate on the notebook screen, same library
    screen = SettingsScreen(setup.prefs, tmp_path)
    qtbot.addWidget(screen)
    screen.resize(1500, 900)
    screen.show()
    qtbot.waitExposed(screen)
    screen.activateWindow()
    qtbot.waitUntil(screen.isActiveWindow)
    pack = _pack(
        tmp_path / "all.zip",
        {
            "blink.gif": _picture(25),
            "typing/t.gif": _picture(26),
            "happy/h.gif": _picture(27),
            "sleeping/s.gif": _picture(28),
        },
    )
    _add(screen, monkeypatch, pack, State.IDLE)
    popup = screen.notemate.notemate_pack_popup
    assert popup is not None
    qtbot.waitUntil(popup.isVisible)
    assert popup.other_button is not None
    QTest.mouseClick(popup.other_button, LEFT)  # Add to them
    _report(qtbot, screen)
    used = setup.prefs.notemate_files_in_use()
    assert len(used) == 5
    assert {f.name for f in setup.files.files()} == used  # every copy is there
    assert setup.mate.source.pictures(State.SLEEPING)  # the notemate has them too


def test_add_stops_at_four_for_a_reaction_and_six_for_idle(
    screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _idle(screen, tmp_path, monkeypatch)
    happy = screen.notemate.notemate_sets[State.HAPPY]
    for n in range(MAX_REACTION_PICTURES):
        _add(screen, monkeypatch, _gif(tmp_path, f"h{n}.gif", 20 + n, 20), State.HAPPY)
    assert len(screen._prefs.notemate_pictures(State.HAPPY)) == MAX_REACTION_PICTURES
    assert not happy.add.isEnabled()
    assert QApplication.focusWidget() is happy.strip  # not on the greyed button
    assert screen.notemate.notemate_add.isEnabled()  # Idle: 1 of 6
    assert MAX_PICTURES == 6


def test_a_pack_fills_idle_up_to_forty_shown_as_five_and_more(
    qtbot: QtBot, screen: SettingsScreen, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    entries = {f"look{n}.gif": _picture(10 + n) for n in range(MAX_IDLE_PICTURES + 2)}
    _add(screen, monkeypatch, _pack(tmp_path / "many.zip", entries), State.IDLE)
    text = _report(qtbot, screen)
    names = screen._prefs.notemate_pictures()
    assert len(names) == MAX_IDLE_PICTURES
    assert '"look40.gif" Idle already has 40 pictures.' in text
    assert '"look41.gif" Idle already has 40 pictures.' in text
    assert not screen.notemate.notemate_add.isEnabled()  # Add... stays at 6: more come by a pack
    strip = screen.notemate.notemate_strip
    # The main picture, four variants, then "+35 more": six places, as the row holds.
    assert [t.label.text() for t in strip.tiles] == ["Main"] + [f"Variant {n}" for n in range(1, 5)]
    assert strip.more.isVisible() and strip.more.box.text() == "+35"
    assert strip.hidden_count == MAX_IDLE_PICTURES - 5
    assert strip.width() <= screen.notemate.notemate_picture_row.width()  # it fits the row
    QTest.keyClick(strip, Qt.Key.Key_End)  # the last picture shown, not "+35"
    assert strip.current == 4
    QTest.keyClick(strip, Qt.Key.Key_Right)
    assert strip.current == 4
    QTest.mouseClick(strip.more.box, LEFT)  # only to show: nothing picked
    assert strip.current == 4 and QApplication.focusWidget() is strip
    assert "5 of 40" in strip.accessibleDescription()
    QTest.mouseClick(screen.notemate.notemate_remove, LEFT)  # one fewer: still "+34"
    assert len(screen._prefs.notemate_pictures()) == MAX_IDLE_PICTURES - 1
    assert strip.more.box.text() == "+34"
    assert QApplication.focusWidget() is strip

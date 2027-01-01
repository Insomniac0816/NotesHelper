"""Task 8.22: the notemate's reactions on the notebook screen, with a fake clock. Typing
(real keys and the input-method path), Save and a finished study round switch it at once;
it goes back to Idle at a loop's end; Sleeping after five quiet minutes on screen; the
priority; a state without pictures; the Reactions switch; hidden or animations off; and
the focus and the typed text never touched."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QInputMethodEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QWidget
from pytestqt.qtbot import QtBot

from notes_helper.core.marks import HIGHLIGHTS, Format, Mark
from notes_helper.core.model import NodeType
from notes_helper.core.notemate_idle import State
from notes_helper.core.notemate_react import SLEEP_AFTER, TYPING_LINGER
from notes_helper.core.settings_defs import Motion
from notes_helper.ui import motion
from notes_helper.ui.notemate.source import NotemateSource
from notes_helper.ui.settings import store
from test_notemate_idle import Clock, FakeChance
from test_notemate_ui import CAPACITY, Setup, _gif
from test_notemate_ui import _theme as _theme  # the autouse theme fixture

LEFT = Qt.MouseButton.LeftButton
SIZES = {State.TYPING: (30, 20), State.HAPPY: (20, 20), State.SLEEPING: (20, 40)}


@pytest.fixture(autouse=True)
def _full_motion() -> Iterator[None]:
    motion.set_override(Motion.FULL)
    yield
    motion.set_override(None)


@pytest.fixture
def clock() -> Clock:
    return Clock()


def _reacting(qtbot: QtBot, tmp_path: Path, clock: Clock, *states: State) -> Setup:
    """The notemate of ``Setup`` (one Idle picture), with one picture for each of
    ``states``, playing."""
    setup = Setup(qtbot, tmp_path, clock=clock, chance=FakeChance())
    for state in states:
        picture = _gif(tmp_path, f"{state}.gif", *SIZES[state])
        setup.prefs.set_notemate_pictures([setup.files.choose(picture)], state)
    setup.mate.apply()
    source = setup.mate.source
    qtbot.waitUntil(lambda: source.reactions.running)
    return setup


def _editing(setup: Setup) -> QWidget:
    assert setup.reader.enter_edit_mode()
    assert setup.reader.note_view.edit(setup.ids[CAPACITY])
    focused = QApplication.focusWidget()
    assert focused is not None and setup.reader.isAncestorOf(focused)
    return focused


def _content(setup: Setup) -> str:
    editor = setup.reader.editor
    assert editor is not None
    return editor.tree[setup.ids[CAPACITY]].content


def _commit(widget: QWidget, text: str) -> None:
    """Text from an input method (Pinyin, say), as it arrives: no key events."""
    event = QInputMethodEvent("", [])
    event.setCommitString(text)
    QApplication.sendEvent(widget, event)


def _now(source: NotemateSource) -> State:
    """The state playing (a call, so each check reads it afresh)."""
    return source.state


def _one_loop(qtbot: QtBot, source: NotemateSource) -> None:
    player = source.player
    assert player is not None
    with qtbot.waitSignal(player.loop_ended, timeout=3000):
        pass


# Typing


def test_typing_in_edit_mode_switches_at_once_and_back_at_a_loop_end(
    qtbot: QtBot, tmp_path: Path, clock: Clock
) -> None:
    setup = _reacting(qtbot, tmp_path, clock, State.TYPING)
    source = setup.mate.source
    box = setup.mate.geometry()
    focused = _editing(setup)
    before = _content(setup)
    QTest.keyClicks(focused, "abc")
    qtbot.waitUntil(lambda: source.state is State.TYPING, timeout=1000)
    assert source.playing == setup.prefs.notemate_pictures(State.TYPING)[0]
    assert QApplication.focusWidget() is focused  # the focus never moves
    assert _content(setup) != before and "abc" in _content(setup)  # every key arrived
    assert setup.mate.geometry() == box  # the same place and size: the picture is fitted
    _one_loop(qtbot, source)
    assert _now(source) is State.TYPING  # still within three seconds of the last key
    clock.now += TYPING_LINGER + 0.1
    assert _now(source) is State.TYPING  # not cut off mid-loop
    qtbot.waitUntil(lambda: source.state is State.IDLE, timeout=3000)
    assert source.playing == setup.prefs.notemate_pictures()[0]
    assert QApplication.focusWidget() is focused


def test_typing_through_an_input_method_counts_too(
    qtbot: QtBot, tmp_path: Path, clock: Clock
) -> None:
    setup = _reacting(qtbot, tmp_path, clock, State.TYPING)
    source = setup.mate.source
    focused = _editing(setup)
    _commit(focused, "你好")
    qtbot.waitUntil(lambda: source.state is State.TYPING, timeout=1000)
    assert "你好" in _content(setup)
    assert QApplication.focusWidget() is focused


def test_keys_outside_edit_mode_are_no_typing(qtbot: QtBot, tmp_path: Path, clock: Clock) -> None:
    setup = _reacting(qtbot, tmp_path, clock, State.TYPING)
    source = setup.mate.source
    row = setup.reader.note_view.row(setup.ids[CAPACITY])
    assert row is not None
    row.setFocus()
    QTest.keyClicks(row, "abc")
    QTest.keyClick(setup.home, Qt.Key.Key_A)  # outside the notebook screen
    QTest.qWait(50)
    assert _now(source) is State.IDLE


def test_a_state_without_pictures_stays_on_idle(qtbot: QtBot, tmp_path: Path, clock: Clock) -> None:
    setup = _reacting(qtbot, tmp_path, clock)  # no reaction pictures at all
    source = setup.mate.source
    focused = _editing(setup)
    QTest.keyClicks(focused, "abc")
    QTest.keyClick(focused, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)  # Save
    clock.now += SLEEP_AFTER + 1
    source.tick()
    QTest.qWait(50)
    assert _now(source) is State.IDLE
    assert source.playing == setup.prefs.notemate_pictures()[0]


# Happy


def test_save_is_happy_for_one_loop(qtbot: QtBot, tmp_path: Path, clock: Clock) -> None:
    setup = _reacting(qtbot, tmp_path, clock, State.HAPPY)
    source = setup.mate.source
    focused = _editing(setup)
    QTest.keyClick(focused, Qt.Key.Key_X)
    QTest.keyClick(focused, Qt.Key.Key_S, Qt.KeyboardModifier.ControlModifier)
    assert setup.reader.editor is None  # saved and left edit mode
    assert _now(source) is State.HAPPY  # at once
    assert source.playing == setup.prefs.notemate_pictures(State.HAPPY)[0]
    after_save = QApplication.focusWidget()
    qtbot.waitUntil(lambda: source.state is State.IDLE, timeout=3000)  # after one loop
    assert QApplication.focusWidget() is after_save  # the notemate never moves it


def _study_note(setup: Setup) -> None:
    book = setup.repo.create_notebook("Study")
    note = setup.repo.create_note(book.id, "Cache")
    text = "The cache sits near the CPU"
    hidden = (Mark(4, 9, HIGHLIGHTS[0]), Mark(4, 9, Format.HIDDEN))
    chapter = setup.repo.add_node(note.id, NodeType.CHAPTER, "Memory")
    setup.repo.add_node(note.id, NodeType.LINE, text, parent_id=chapter.id, marks=hidden)
    assert setup.reader.show_notebook(book.id, note.id)


def test_a_finished_study_round_is_happy(qtbot: QtBot, tmp_path: Path, clock: Clock) -> None:
    setup = _reacting(qtbot, tmp_path, clock, State.HAPPY)
    source = setup.mate.source
    _study_note(setup)
    reader = setup.reader
    QTest.mouseClick(reader.study_button, LEFT)
    assert reader.study.studying
    blank = QApplication.focusWidget()
    assert blank is reader.note_view.blanks.blank_editor
    QTest.keyClicks(blank, "cach")
    assert _now(source) is State.IDLE  # not finished yet
    QTest.keyClick(blank, Qt.Key.Key_Return)  # the last blank answered
    assert _now(source) is State.HAPPY
    qtbot.waitUntil(lambda: source.state is State.IDLE, timeout=3000)
    QTest.mouseClick(reader.reset_study_button, LEFT)  # a new round
    QTest.mouseClick(reader.reveal_all_button, LEFT)  # given up: no cheer
    QTest.qWait(50)
    assert _now(source) is State.IDLE


# Sleeping


def test_sleeping_after_five_quiet_minutes_and_awake_at_a_loop_end(
    qtbot: QtBot, tmp_path: Path, clock: Clock
) -> None:
    setup = _reacting(qtbot, tmp_path, clock, State.SLEEPING)
    source = setup.mate.source
    clock.now += SLEEP_AFTER - 1
    source.tick()
    assert _now(source) is State.IDLE
    clock.now += 1
    source.tick()  # the timer's check
    assert _now(source) is State.SLEEPING
    box = setup.mate.geometry()
    QTest.keyClick(setup.home, Qt.Key.Key_Shift)  # any input wakes it...
    assert _now(source) is State.SLEEPING  # ...at the end of the loop playing
    qtbot.waitUntil(lambda: source.state is State.IDLE, timeout=3000)
    assert setup.mate.geometry() == box


def test_only_time_on_screen_counts_towards_sleeping(
    qtbot: QtBot, tmp_path: Path, clock: Clock
) -> None:
    setup = _reacting(qtbot, tmp_path, clock, State.SLEEPING)
    source = setup.mate.source
    clock.now += 10
    setup.reader.hide()  # another screen in front
    assert not source.reactions.running
    clock.now += 10_000
    setup.reader.show()
    qtbot.waitUntil(lambda: source.reactions.running)
    source.tick()
    assert _now(source) is State.IDLE
    assert source.reactions.quiet() == pytest.approx(10, abs=1)


# Priority, the switch, and no switching


def test_priority_happy_over_typing_over_sleeping(
    qtbot: QtBot, tmp_path: Path, clock: Clock
) -> None:
    setup = _reacting(qtbot, tmp_path, clock, State.TYPING, State.HAPPY, State.SLEEPING)
    source = setup.mate.source
    clock.now += SLEEP_AFTER
    source.tick()
    assert _now(source) is State.SLEEPING
    focused = _editing(setup)
    QTest.keyClick(focused, Qt.Key.Key_A)
    qtbot.waitUntil(lambda: source.state is State.TYPING, timeout=1000)  # up: at once
    source.cheer()
    assert _now(source) is State.HAPPY  # up again: at once
    QTest.keyClick(focused, Qt.Key.Key_B)
    QTest.qWait(30)
    assert _now(source) is State.HAPPY  # Typing is lower: it waits
    qtbot.waitUntil(lambda: source.state is State.TYPING, timeout=3000)  # after Happy's loop
    clock.now += TYPING_LINGER + 0.1
    qtbot.waitUntil(lambda: source.state is State.IDLE, timeout=3000)


def test_the_reactions_switch_off_goes_back_to_idle_and_stays(
    qtbot: QtBot, tmp_path: Path, clock: Clock
) -> None:
    setup = _reacting(qtbot, tmp_path, clock, State.TYPING, State.HAPPY)
    source = setup.mate.source
    source.cheer()
    assert _now(source) is State.HAPPY
    setup.prefs.set(store.NOTEMATE_REACTIONS, False)
    assert _now(source) is State.IDLE  # at once
    focused = _editing(setup)
    QTest.keyClicks(focused, "abc")
    source.cheer()
    QTest.qWait(50)
    assert _now(source) is State.IDLE
    assert setup.prefs.notemate_pictures(State.TYPING)  # the pictures are kept
    setup.prefs.set(store.NOTEMATE_REACTIONS, True)
    source.cheer()
    assert _now(source) is State.HAPPY


def test_hidden_or_animations_off_never_switch(qtbot: QtBot, tmp_path: Path, clock: Clock) -> None:
    setup = _reacting(qtbot, tmp_path, clock, State.HAPPY, State.SLEEPING)
    source = setup.mate.source
    setup.reader.hide()
    source.cheer()
    clock.now += SLEEP_AFTER * 2
    source.tick()
    assert _now(source) is State.IDLE
    setup.reader.show()
    qtbot.waitUntil(lambda: source.reactions.running)
    assert _now(source) is State.IDLE  # the cheer while hidden was not kept
    source.cheer()
    assert _now(source) is State.HAPPY
    motion.set_override(Motion.OFF)
    setup.prefs.set(store.INTERFACE_MOTION, Motion.OFF)
    assert _now(source) is State.IDLE  # back to the first frame at once
    main = source.main
    assert main is not None and source.player is main and main.frame_index == 0
    source.cheer()
    clock.now += SLEEP_AFTER * 2
    source.tick()
    assert _now(source) is State.IDLE


def test_removing_the_playing_reaction_goes_back_to_idle(
    qtbot: QtBot, tmp_path: Path, clock: Clock
) -> None:
    setup = _reacting(qtbot, tmp_path, clock, State.HAPPY)
    source = setup.mate.source
    (happy,) = setup.prefs.notemate_pictures(State.HAPPY)
    source.cheer()
    assert _now(source) is State.HAPPY
    setup.prefs.set_notemate_pictures([], State.HAPPY)
    assert _now(source) is State.IDLE
    assert not setup.files.path(happy).exists()  # its copy is pruned

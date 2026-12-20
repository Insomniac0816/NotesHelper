"""Task 8.22: which state the notemate's reactions want (``core.notemate_react``), with a
fake clock: Typing for a few seconds after a key, Happy until it has played, Sleeping
after a long quiet time on screen, their priority, and a state with no pictures skipped."""

from __future__ import annotations

from collections.abc import Callable

from notes_helper.core.notemate_idle import State
from notes_helper.core.notemate_react import (
    PRIORITY,
    SLEEP_AFTER,
    TYPING_LINGER,
    Reactions,
    rank,
)
from test_notemate_idle import Clock

ALL: Callable[[State], bool] = lambda _state: True  # noqa: E731


def _running() -> tuple[Reactions, Clock]:
    clock = Clock()
    reactions = Reactions(clock)
    reactions.set_running(True)
    return reactions, clock


def _without(*missing: State) -> Callable[[State], bool]:
    return lambda state: state not in missing


def test_the_defaults_are_three_seconds_and_five_minutes() -> None:
    assert TYPING_LINGER == 3.0
    assert SLEEP_AFTER == 5 * 60


def test_priority_is_happy_typing_sleeping_idle() -> None:
    assert PRIORITY == (State.HAPPY, State.TYPING, State.SLEEPING, State.IDLE)
    ranks = [rank(state) for state in PRIORITY]
    assert ranks == sorted(ranks, reverse=True) and rank(State.IDLE) == 0


def test_nothing_done_is_idle() -> None:
    reactions, _clock = _running()
    assert reactions.wanted(ALL) is State.IDLE


def test_typing_lasts_three_seconds_after_the_last_key() -> None:
    reactions, clock = _running()
    reactions.typed()
    assert reactions.wanted(ALL) is State.TYPING
    clock.now += 2.5
    reactions.typed()  # another key: three more seconds
    clock.now += 2.9
    assert reactions.wanted(ALL) is State.TYPING
    clock.now += 0.2
    assert reactions.wanted(ALL) is State.IDLE


def test_happy_lasts_until_it_has_played() -> None:
    reactions, clock = _running()
    reactions.cheer()
    clock.now += 60
    assert reactions.wanted(ALL) is State.HAPPY
    reactions.happy_played()
    assert reactions.wanted(ALL) is State.IDLE


def test_sleeping_after_five_quiet_minutes_on_screen() -> None:
    reactions, clock = _running()
    clock.now += SLEEP_AFTER - 1
    assert reactions.wanted(ALL) is State.IDLE
    assert reactions.until_sleepy() == 1
    clock.now += 1
    assert reactions.wanted(ALL) is State.SLEEPING
    reactions.input()  # wakes
    assert reactions.wanted(ALL) is State.IDLE
    assert reactions.until_sleepy() == SLEEP_AFTER


def test_only_time_on_screen_counts_towards_sleeping() -> None:
    reactions, clock = _running()
    clock.now += 100
    reactions.set_running(False)  # hidden, minimised, or another app in front
    clock.now += 10_000
    assert reactions.quiet() == 100
    assert reactions.until_sleepy() is None
    reactions.set_running(True)
    clock.now += SLEEP_AFTER - 100
    assert reactions.wanted(ALL) is State.SLEEPING


def test_the_higher_state_wins() -> None:
    reactions, clock = _running()
    clock.now += SLEEP_AFTER
    assert reactions.wanted(ALL) is State.SLEEPING
    reactions.cheer()  # a cheer is no input: the quiet time goes on
    assert reactions.wanted(ALL) is State.HAPPY
    reactions.typed()
    assert reactions.wanted(ALL) is State.HAPPY  # Happy over Typing
    reactions.happy_played()
    assert reactions.wanted(ALL) is State.TYPING


def test_a_state_with_no_pictures_is_skipped() -> None:
    reactions, clock = _running()
    reactions.typed()
    assert reactions.wanted(_without(State.TYPING)) is State.IDLE
    clock.now += SLEEP_AFTER
    assert reactions.wanted(_without(State.SLEEPING)) is State.IDLE
    reactions.cheer()
    assert reactions.wanted(_without(State.HAPPY)) is State.SLEEPING


def test_a_happy_with_no_pictures_does_not_wait_for_some() -> None:
    reactions, _clock = _running()
    reactions.cheer()
    assert reactions.wanted(_without(State.HAPPY)) is State.IDLE
    assert reactions.wanted(ALL) is State.IDLE  # Happy pictures added later: no Happy


def test_forget_clears_what_was_pending() -> None:
    reactions, clock = _running()
    clock.now += SLEEP_AFTER
    reactions.typed()
    reactions.cheer()
    reactions.forget()
    assert reactions.wanted(ALL) is State.IDLE
    assert reactions.quiet() == 0

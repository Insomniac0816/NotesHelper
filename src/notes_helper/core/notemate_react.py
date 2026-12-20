"""The notemate's reactions (task 8.22): which state it should be in. No Qt.

Besides Idle (``core.notemate_idle``) the notemate has three states, each with its own
optional set of pictures:

- Typing: while the student types in edit mode, until ``TYPING_LINGER`` seconds after the
  last key.
- Happy: on Save and when a study round is finished; it plays one loop.
- Sleeping: after ``SLEEP_AFTER`` seconds with no keyboard or mouse input. Only time on
  screen counts (the app open, in front, inside a notebook), as for the idle variants.

When two apply, the higher in ``PRIORITY`` wins: Happy, then Typing, then Sleeping, then
Idle. A state with no pictures is skipped, so the notemate stays on the next one down
(in the end on Idle). ``Reactions`` only says which state is wanted; the source
(``ui.notemate.source``) switches at once to a higher one and waits for the end of a
loop to go down to a lower one.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final

from notes_helper.core.notemate_idle import State

TYPING_LINGER: Final = 3.0  # seconds after the last key that Typing lasts
SLEEP_AFTER: Final = 300.0  # seconds on screen with no input before Sleeping
PRIORITY: Final = (State.HAPPY, State.TYPING, State.SLEEPING, State.IDLE)
REACTIONS: Final = (State.TYPING, State.HAPPY, State.SLEEPING)  # in Settings' order


def rank(state: State) -> int:
    """Higher for a state that wins over more of the others (Idle is 0)."""
    return len(PRIORITY) - 1 - PRIORITY.index(state)


class Reactions:
    """What the student did, and so the state wanted now. Call ``set_running`` as
    playback starts and stops, so only time on screen counts towards Sleeping."""

    def __init__(self, clock: Callable[[], float]) -> None:
        self._clock = clock
        self._running = False
        self._typing_until = float("-inf")
        self._happy = False
        self._quiet_banked = 0.0  # seconds on screen with no input, before ``_quiet_since``
        self._quiet_since = clock()

    @property
    def running(self) -> bool:
        return self._running

    def set_running(self, running: bool) -> None:
        if running == self._running:
            return
        if running:
            self._quiet_since = self._clock()
        else:
            self._quiet_banked = self.quiet()
        self._running = running

    # What the student did

    def input(self) -> None:
        """Any key, click or mouse move in the app: Sleeping waits again from now."""
        self._quiet_banked = 0.0
        self._quiet_since = self._clock()

    def typed(self) -> None:
        """A key typed into the note in edit mode (also input)."""
        self.input()
        self._typing_until = self._clock() + TYPING_LINGER

    def cheer(self) -> None:
        """Saved, or a study round finished: Happy for one loop."""
        self._happy = True

    def happy_played(self) -> None:
        """Happy has played its loop."""
        self._happy = False

    def forget(self) -> None:
        """Nothing pending any more (the reactions were turned off, or the notemate
        stopped): no Happy, no Typing, and Sleeping counts from now."""
        self._happy = False
        self._typing_until = float("-inf")
        self.input()

    # What follows

    def quiet(self) -> float:
        """Seconds on screen since the last input."""
        if self._running:
            return self._quiet_banked + max(0.0, self._clock() - self._quiet_since)
        return self._quiet_banked

    def typing(self) -> bool:
        return self._clock() < self._typing_until

    def happy(self) -> bool:
        return self._happy

    def sleepy(self) -> bool:
        return self.quiet() >= SLEEP_AFTER

    def until_sleepy(self) -> float | None:
        """Seconds on screen left before Sleeping applies; None while paused."""
        if not self._running:
            return None
        return max(0.0, SLEEP_AFTER - self.quiet())

    def wanted(self, has: Callable[[State], bool]) -> State:
        """The state to be in now: the first in ``PRIORITY`` that applies and has
        pictures (``has``). A Happy with no pictures is dropped, so it does not wait for
        pictures to come and play much later."""
        if self._happy and not has(State.HAPPY):
            self._happy = False
        applies = {
            State.HAPPY: self._happy,
            State.TYPING: self.typing(),
            State.SLEEPING: self.sleepy(),
        }
        for state in PRIORITY[:-1]:
            if applies[state] and has(state):
                return state
        return State.IDLE

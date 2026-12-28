"""Which of the notemate's pictures plays (tasks 8.21, 8.22).

``NotemateSource`` holds the student's sets of pictures by state (Idle, and the reactions
Typing, Happy and Sleeping: each a main picture, then its variants) and plays one of them.
In each state the main picture plays most of the time and now and then a variant plays
one loop, as ``IdleSchedule`` (``core.notemate_idle``) decides at each loop end. Which
state plays is ``Reactions``' to say (``core.notemate_react``): a reaction starts at once
when it ranks higher than the state playing, and going down (back to Idle, say) waits for
the end of the loop playing. A state with no pictures is never played.

The overlay (``ui.notemate.view``) only draws what it gives and moves and resizes the
box: the box has the Idle main picture's shape, and every other picture is fitted into
it (``core.notemate.fit_in_box``), so the notemate never jumps.

The source is the ``Playable`` its ``PlaybackGate`` runs: it plays only while on screen
and the app is in front, and the schedule and the time towards Sleeping count only that
time. While it does not run nothing switches. With Interface motion or Play animated
pictures off it shows the Idle main picture's first frame. A still picture "loops" every
``STILL_LOOP_MS``. The clock and the random source can be given, so tests force each
outcome.
"""

from __future__ import annotations

import random
import time
from collections.abc import Callable

from PySide6.QtCore import QObject, QRect, QSize, QTimer, Signal, Slot
from PySide6.QtGui import QPixmap

from notes_helper.core import notemate as place
from notes_helper.core.notemate_idle import (
    SHORT_LOOP,
    STILL_LOOP_MS,
    Chance,
    IdleSchedule,
    State,
)
from notes_helper.core.notemate_react import REACTIONS, Reactions, rank
from notes_helper.ui.notemate.files import NotemateFiles
from notes_helper.ui.notemate.player import FramePlayer
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings

SLEEP_CHECK_SLACK_MS = 50  # the Sleeping check comes just after it is due


class NotemateSource(QObject):
    """``changed`` fires when the frame to show changes, or another picture plays."""

    changed = Signal()

    def __init__(
        self,
        prefs: AppSettings,
        files: NotemateFiles,
        parent: QObject | None = None,
        *,
        clock: Callable[[], float] = time.monotonic,
        chance: Chance | None = None,
    ) -> None:
        super().__init__(parent)
        self._prefs = prefs
        self._files = files
        self._sets: dict[State, tuple[str, ...]] = {}
        self._main_file = ""
        self._main: FramePlayer | None = None  # Idle's main picture: the box's shape
        self._state = State.IDLE
        self._lead_file = ""
        self._lead: FramePlayer | None = None  # a reaction's main picture, while it plays
        self._variant_file = ""
        self._variant: FramePlayer | None = None
        self._schedule = IdleSchedule(clock, chance or random.Random())
        self._schedule.liveliness = prefs.get(store.NOTEMATE_LIVELINESS)
        self._reactions = Reactions(clock)
        self._running = False
        self._box = QSize()
        self._ratio = 1.0
        self._fraction: place.Fraction = place.DEFAULT_FRACTION
        self._still = QTimer(self)  # a still's "loop"
        self._still.setInterval(STILL_LOOP_MS)
        self._still.timeout.connect(self._loop_ended)
        self._sleep = QTimer(self)  # when Sleeping comes due
        self._sleep.setSingleShot(True)
        self._sleep.timeout.connect(self.tick)
        self.reload()

    # What plays

    @property
    def schedule(self) -> IdleSchedule:
        return self._schedule

    @property
    def reactions(self) -> Reactions:
        return self._reactions

    @property
    def state(self) -> State:
        """The state playing now."""
        return self._state

    @property
    def main(self) -> FramePlayer | None:
        """The Idle main picture's player; None with no notemate, or one unreadable."""
        return self._main

    @property
    def player(self) -> FramePlayer | None:
        """The player of the picture showing now."""
        return self._variant or self._lead or self._main

    @property
    def playing(self) -> str:
        """The file name of the picture showing now ("" for none)."""
        if self._variant_file:
            return self._variant_file
        if self._lead is not None:
            return self._lead_file
        return self._main_file if self._main is not None else ""

    def pictures(self, state: State = State.IDLE) -> tuple[str, ...]:
        """The set of ``state``, main first."""
        return self._sets.get(state, ())

    def pixmap(self) -> QPixmap:
        player = self.player
        return player.pixmap() if player is not None else QPixmap()

    def picture_rect(self) -> QRect:
        """Where the picture showing now goes inside the box: all of it for the Idle main
        picture, fitted for any other of another shape."""
        return self._fitted(self.player)

    def _fitted(self, player: FramePlayer | None) -> QRect:
        if player is None or player is self._main:
            return QRect(0, 0, self._box.width(), self._box.height())
        size = player.picture_size
        box = (self._box.width(), self._box.height())
        return QRect(*place.fit_in_box((size.width(), size.height()), box, self._fraction))

    # Following the settings

    def reactions_on(self) -> bool:
        return bool(self._prefs.get(store.NOTEMATE_REACTIONS))

    def reload(self) -> None:
        """Read the sets (and the Reactions switch) from the settings again. A new Idle
        main picture loads; a reaction whose set changed, or that was turned off, goes
        back to Idle at once; a variant playing that left its set stops."""
        old = self._sets
        self._sets = {state: self._prefs.notemate_pictures(state) for state in State}
        if not self.reactions_on():
            self._reactions.forget()
        idle = self._sets[State.IDLE]
        main = idle[0] if idle else ""
        leave = self._state is not State.IDLE and (
            not self.reactions_on()
            or self._sets[self._state] != old.get(self._state)
            or main != self._main_file
        )
        if leave:
            self._go_to(State.IDLE, notify=False)
        self._schedule.forget(self._variants())
        if self._variant_file and (
            main != self._main_file or self._variant_file not in self._variants()
        ):
            self._drop_variant()
        if main == self._main_file and (self._main is not None or not main):
            self._drive()
            self._react()
            if leave:
                self.changed.emit()
            return
        if self._main is not None:
            self._main.close()
            self._main.deleteLater()
            self._main = None
        self._main_file = main
        self._schedule.restart()
        if main:
            player = FramePlayer(self._files.path(main), self)
            if player.ok:
                self._connect(player)
                self._main = player
                self._set_targets()
            else:
                player.deleteLater()
        self._drive()
        self._react()
        self.changed.emit()

    def follow_liveliness(self) -> None:
        """Use the Liveliness setting (task 9.14) from now on: the time already played
        counts, and what plays goes on."""
        self._schedule.liveliness = self._prefs.get(store.NOTEMATE_LIVELINESS)

    def close(self) -> None:
        """Let go of every file (before they are deleted)."""
        self._go_to(State.IDLE, notify=False)
        if self._main is not None:
            self._main.close()

    def set_box(self, box: QSize, ratio: float, fraction: place.Fraction) -> None:
        """The notemate's box on screen, its screen's pixel ratio, and where it sits (for
        which sides another picture is fitted against)."""
        self._box = QSize(box)
        self._ratio = ratio
        self._fraction = fraction
        self._set_targets()

    def _set_targets(self) -> None:
        if self._box.isEmpty():
            return
        for player in (self._main, self._lead, self._variant):
            if player is not None:
                player.set_target(self._fitted(player).size(), self._ratio)

    def _variants(self) -> tuple[str, ...]:
        return self.pictures(self._state)[1:]

    def _connect(self, player: FramePlayer) -> None:
        player.changed.connect(self.changed)
        player.loop_ended.connect(self._loop_ended)

    def _close(self, player: FramePlayer | None) -> None:
        if player is not None:
            player.close()
            player.deleteLater()

    def _drop_variant(self) -> None:
        if self._variant is None and not self._variant_file:
            return
        self._close(self._variant)
        self._variant = None
        self._variant_file = ""
        self._schedule.back_to_main()
        self._still.stop()
        self.changed.emit()

    # The reactions (task 8.22)

    def typed(self) -> None:
        """The student typed into the note in edit mode: Typing, at once."""
        self._reactions.typed()
        self._react()

    def cheer(self) -> None:
        """Saved, or a study round finished: Happy, at once, for one loop. Not while the
        notemate does not play (it never switches then)."""
        if self._running:
            self._reactions.cheer()
            self._react()

    def input(self) -> None:
        """Any input in the app: Sleeping waits again (it wakes at the loop's end)."""
        self._reactions.input()

    @Slot()
    def tick(self) -> None:
        """See whether a reaction is due now (Sleeping, after the quiet time)."""
        self._react()

    def _has(self, state: State) -> bool:
        if state is State.IDLE:
            return self._main is not None
        return self.reactions_on() and bool(self._sets.get(state))

    def _wanted(self) -> State:
        if self._main is None or not self.reactions_on():
            return State.IDLE
        return self._reactions.wanted(self._has)

    def _react(self) -> None:
        """Switch at once to a reaction that ranks higher than the state playing (going
        down waits for the loop's end), and time the next Sleeping check."""
        if self._running:
            wanted = self._wanted()
            if rank(wanted) > rank(self._state):
                self._go_to(wanted)
        self._arm_sleep()

    def _arm_sleep(self) -> None:
        left = self._reactions.until_sleepy()
        if (
            not self._running
            or left is None
            or rank(self._state) >= rank(State.SLEEPING)
            or not self._has(State.SLEEPING)
        ):
            self._sleep.stop()
            return
        self._sleep.start(int(left * 1000) + SLEEP_CHECK_SLACK_MS)

    def _go_to(self, state: State, *, notify: bool = True) -> None:
        """Play ``state``'s main picture from its start (its variants' minimum too)."""
        self._close(self._variant)
        self._variant = None
        self._variant_file = ""
        self._still.stop()
        self._close(self._lead)
        self._lead = None
        self._lead_file = ""
        self._state = State.IDLE
        if state is not State.IDLE:
            name = self._sets[state][0]
            player = FramePlayer(self._files.path(name), self)
            if player.ok:  # else its copy went bad: Idle goes on
                self._connect(player)
                self._lead = player
                self._lead_file = name
                self._state = state
            else:
                player.deleteLater()
        self._schedule.restart()
        self._schedule.forget(self._variants())
        if self._state is State.IDLE and self._main is not None:
            self._main.show_first_frame()  # it was paused: its loop starts anew
        self._set_targets()
        self._drive()
        self._arm_sleep()
        if notify:
            self.changed.emit()

    # Playable (a PlaybackGate runs it)

    @property
    def animated(self) -> bool:
        """Something to play: an animated Idle main picture, variants to switch to, or
        reactions with pictures."""
        main = self._main
        if main is None:
            return False
        reactions = self.reactions_on() and any(self._sets.get(s) for s in REACTIONS)
        return main.animated or bool(self.pictures(State.IDLE)[1:]) or reactions

    def set_running(self, running: bool) -> None:
        self._running = running
        self._schedule.set_running(running)
        self._reactions.set_running(running)
        self._drive()
        self._react()

    def show_first_frame(self) -> None:
        """The Idle main picture's first frame, and no switching."""
        self._running = False
        self._schedule.set_running(False)
        self._reactions.set_running(False)
        self._reactions.forget()
        if self._state is not State.IDLE:
            self._go_to(State.IDLE)
        self._drop_variant()
        self._drive()
        self._sleep.stop()
        if self._main is not None:
            self._main.show_first_frame()

    def _drive(self) -> None:
        """Run the picture showing now (and only it) while the source runs."""
        current = self.player
        run = self._running and current is not None
        for player in (self._main, self._lead):
            if player is not None and player is not current:
                player.set_running(False)
        if current is not None:
            current.set_running(run)
        if run and current is not None and not current.animated:
            if not self._still.isActive():
                self._still.start()
        else:
            self._still.stop()

    @Slot()
    def _loop_ended(self) -> None:
        """The picture showing has played one loop: another state, the state's main
        picture again, or one of its variants."""
        current = self.player
        if not self._running or current is None:
            return
        if current.animated:
            loop = (current.loop_ms or SHORT_LOOP * 1000) / 1000
        else:
            loop = STILL_LOOP_MS / 1000
        was_variant = self._variant is not None
        if self._state is State.HAPPY and not was_variant:
            self._reactions.happy_played()
        wanted = self._wanted()
        if wanted is not self._state:
            self._go_to(wanted)
            return
        chosen = self._schedule.loop_ended(loop, self._variants())
        if was_variant:
            self._close(self._variant)
            self._variant = None
            self._variant_file = ""
            self._still.stop()
            lead = self._lead or self._main
            if lead is not None:
                lead.show_first_frame()  # it was paused there: start the loop anew
            self._drive()
            self.changed.emit()
            return
        if chosen is None:
            return
        player = FramePlayer(self._files.path(chosen), self)
        if not player.ok:  # its copy went bad: the main picture goes on
            player.deleteLater()
            self._schedule.back_to_main()
            return
        self._connect(player)
        self._variant = player
        self._variant_file = chosen
        self._set_targets()
        self._still.stop()
        self._drive()
        self.changed.emit()

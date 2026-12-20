"""Which of the notemate's pictures plays (task 8.21).

``NotemateSource`` holds the student's sets of pictures by state (only Idle so far: the
main picture, then its variants; task 8.22 adds the others) and plays one of them: the
main idle most of the time, now and then a variant for one loop, as ``IdleSchedule``
(``core.notemate_idle``) decides at each loop end. The overlay (``ui.notemate.view``)
only draws what it gives and moves and resizes the box; every picture is fitted into
that box (``core.notemate.fit_in_box``), so the notemate never jumps.

The source is the ``Playable`` its ``PlaybackGate`` runs: it plays only while on screen
and the app is in front, and the schedule counts only that time. With Interface motion
or Play animated pictures off it shows the main idle's first frame and never switches.
A still picture "loops" every ``STILL_LOOP_MS``, so a still main idle can have variants
and a still variant shows that long. The clock and the random source can be given, so
tests force each outcome.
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
from notes_helper.ui.notemate.files import NotemateFiles
from notes_helper.ui.notemate.player import FramePlayer
from notes_helper.ui.settings.store import AppSettings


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
        self._main: FramePlayer | None = None
        self._variant_file = ""
        self._variant: FramePlayer | None = None
        self._schedule = IdleSchedule(clock, chance or random.Random())
        self._running = False
        self._box = QSize()
        self._ratio = 1.0
        self._fraction: place.Fraction = place.DEFAULT_FRACTION
        self._still = QTimer(self)  # a still's "loop"
        self._still.setInterval(STILL_LOOP_MS)
        self._still.timeout.connect(self._loop_ended)
        self.reload()

    # What plays

    @property
    def schedule(self) -> IdleSchedule:
        return self._schedule

    @property
    def main(self) -> FramePlayer | None:
        """The main idle picture's player; None with no notemate, or one unreadable."""
        return self._main

    @property
    def player(self) -> FramePlayer | None:
        """The player of the picture showing now."""
        return self._variant or self._main

    @property
    def playing(self) -> str:
        """The file name of the picture showing now ("" for none)."""
        return self._variant_file or (self._main_file if self._main is not None else "")

    def pictures(self, state: State = State.IDLE) -> tuple[str, ...]:
        """The set of ``state``, main first."""
        return self._sets.get(state, ())

    def pixmap(self) -> QPixmap:
        player = self.player
        return player.pixmap() if player is not None else QPixmap()

    def picture_rect(self) -> QRect:
        """Where the picture showing now goes inside the box: all of it for the main idle,
        fitted for a variant of another shape."""
        player = self.player
        if player is None or player is self._main:
            return QRect(0, 0, self._box.width(), self._box.height())
        size = player.picture_size
        box = (self._box.width(), self._box.height())
        return QRect(*place.fit_in_box((size.width(), size.height()), box, self._fraction))

    # Following the settings

    def reload(self) -> None:
        """Read the sets from the settings again: a new main picture loads, and a variant
        playing that left the set stops."""
        idle = self._prefs.notemate_pictures(State.IDLE)
        self._sets = {State.IDLE: idle}
        main = idle[0] if idle else ""
        self._schedule.forget(self._variants())
        if self._variant_file and (main != self._main_file or self._variant_file not in idle):
            self._drop_variant()
        if main == self._main_file and (self._main is not None or not main):
            self._drive()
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
        self.changed.emit()

    def close(self) -> None:
        """Let go of every file (before they are deleted)."""
        self._drop_variant()
        if self._main is not None:
            self._main.close()

    def set_box(self, box: QSize, ratio: float, fraction: place.Fraction) -> None:
        """The notemate's box on screen, its screen's pixel ratio, and where it sits (for
        which sides a variant is fitted against)."""
        self._box = QSize(box)
        self._ratio = ratio
        self._fraction = fraction
        self._set_targets()

    def _set_targets(self) -> None:
        if self._box.isEmpty():
            return
        if self._main is not None:
            self._main.set_target(self._box, self._ratio)
        if self._variant is not None:
            self._variant.set_target(self.picture_rect().size(), self._ratio)

    def _variants(self) -> tuple[str, ...]:
        return self.pictures(State.IDLE)[1:]

    def _connect(self, player: FramePlayer) -> None:
        player.changed.connect(self.changed)
        player.loop_ended.connect(self._loop_ended)

    def _drop_variant(self) -> None:
        if self._variant is None and not self._variant_file:
            return
        if self._variant is not None:
            self._variant.close()
            self._variant.deleteLater()
        self._variant = None
        self._variant_file = ""
        self._schedule.back_to_main()
        self._still.stop()
        self.changed.emit()

    # Playable (a PlaybackGate runs it)

    @property
    def animated(self) -> bool:
        """Something to play: an animated main idle, or variants to switch to."""
        main = self._main
        return main is not None and (main.animated or bool(self._variants()))

    def set_running(self, running: bool) -> None:
        self._running = running
        self._schedule.set_running(running)
        self._drive()

    def show_first_frame(self) -> None:
        """The main idle's first frame, and no switching."""
        self._running = False
        self._schedule.set_running(False)
        self._drop_variant()
        self._drive()
        if self._main is not None:
            self._main.show_first_frame()

    def _drive(self) -> None:
        """Run the picture showing now (and only it) while the source runs."""
        current = self.player
        run = self._running and current is not None
        if self._variant is not None and self._main is not None:
            self._main.set_running(False)
        if current is not None:
            current.set_running(run)
        if run and current is not None and not current.animated:
            if not self._still.isActive():
                self._still.start()
        else:
            self._still.stop()

    @Slot()
    def _loop_ended(self) -> None:
        """The picture showing has played one loop: the main idle again, or a variant."""
        current = self.player
        if not self._running or current is None:
            return
        if current.animated:
            loop = (current.loop_ms or SHORT_LOOP * 1000) / 1000
        else:
            loop = STILL_LOOP_MS / 1000
        was_variant = self._variant is not None
        chosen = self._schedule.loop_ended(loop, self._variants())
        if was_variant:
            if self._variant is not None:
                self._variant.close()
                self._variant.deleteLater()
            self._variant = None
            self._variant_file = ""
            self._still.stop()
            if self._main is not None:
                self._main.show_first_frame()  # it was paused there: start the loop anew
            self._drive()
            self.changed.emit()
            return
        if chosen is None:
            return
        player = FramePlayer(self._files.path(chosen), self)
        if not player.ok:  # its copy went bad: the main idle goes on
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

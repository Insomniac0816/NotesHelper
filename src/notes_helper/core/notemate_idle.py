"""When the notemate plays one of its idle variants (task 8.21). No Qt.

Idle is a set of pictures: the main one, then a few variants of it (a blink, a stretch).
The main picture plays most of the time; now and then a variant plays one loop and hands
back to it. ``IdleSchedule`` decides when, by the rule agreed on 2026-12-20:

- The main idle always plays a random ``FIRST_MINIMUM`` (45-70 s) first.
- Then, for a main loop of ``SHORT_LOOP`` (10 s) or less, a random ``SHORT_TIMER``
  (15-45 s) runs; the first loop end after it switches. A longer loop rolls a weighted
  coin at the end of each loop instead, the chance growing the longer the main idle has
  played past its minimum (``switch_chance``).
- A switch happens only at a loop end, never mid-loop. The variant plays one loop and
  hands back to the main idle, and the minimum starts again.
- A variant never plays twice in a row (unless it is the only one).
- Only time on screen counts: while paused (hidden, minimised, the app in the background)
  the minimum, the timer and the growing chance all wait.

These times are Normal's. Liveliness (task 9.14) stretches or shrinks all of them alike by
``PACES``: Calm waits twice as long, Lively half as long. The pictures themselves play at
their own speed, and when a reaction starts does not change.

The clock and the random source are given, so tests can force each outcome. A loop's
length is the sum of its frame delays: ``loop_ms`` adds them up from a GIF's or an
animated WebP's own bytes, without decoding a frame.
"""

from __future__ import annotations

import struct
from collections.abc import Callable, Sequence
from enum import StrEnum
from typing import Final, Protocol

FIRST_MINIMUM: Final = (45.0, 70.0)  # seconds of the main idle before any variant
SHORT_LOOP: Final = 10.0  # seconds: a main loop this long or shorter uses the timer
SHORT_TIMER: Final = (15.0, 45.0)  # seconds after the minimum, for a short loop
CHANCE_START: Final = 0.2  # a long loop's chance at the first loop end past the minimum
CHANCE_RAMP: Final = 60.0  # seconds past the minimum for the chance to grow by 1
STILL_LOOP_MS: Final = 4000  # a still picture "loops" this often (a variant shows this long)
MAX_PICTURES: Final = 6  # Idle's main and variants that Add… takes, one by one
# Task 8.22 (agreed 2026-12-21): a pack may fill Idle with many more, a mix of anything;
# a reaction is a short moment, so it has a few, by Add… or a pack alike.
MAX_IDLE_PICTURES: Final = 40
MAX_REACTION_PICTURES: Final = 4
MIN_DELAY_MS: Final = 20  # as ``ui.notemate.player``: what a frame's delay is played as
DEFAULT_DELAY_MS: Final = 100


class State(StrEnum):
    """What the notemate is doing; each state has its own set of pictures. The reactions
    (task 8.22, ``core.notemate_react``) follow Idle, from the lowest priority to the
    highest."""

    IDLE = "idle"
    SLEEPING = "sleeping"
    TYPING = "typing"
    HAPPY = "happy"


class Liveliness(StrEnum):
    """How often the variants play (task 9.14)."""

    CALM = "calm"
    NORMAL = "normal"
    LIVELY = "lively"


PACES: Final[dict[Liveliness, float]] = {  # how long the waits are, next to Normal's
    Liveliness.CALM: 2.0,
    Liveliness.NORMAL: 1.0,
    Liveliness.LIVELY: 0.5,
}


def max_pictures(state: State) -> int:
    """The most pictures ``state``'s set holds (main first), from a pack."""
    return MAX_IDLE_PICTURES if state is State.IDLE else MAX_REACTION_PICTURES


def add_limit(state: State) -> int:
    """The most pictures Add… puts in ``state``'s set, one by one (more come by a pack)."""
    return MAX_PICTURES if state is State.IDLE else MAX_REACTION_PICTURES


class Chance(Protocol):
    """The random source (``random.Random`` is one)."""

    def random(self) -> float: ...

    def uniform(self, a: float, b: float) -> float: ...

    def choice[T](self, seq: Sequence[T]) -> T: ...


def switch_chance(past_minimum: float) -> float:
    """A long loop's chance of a variant at a loop end ``past_minimum`` seconds after the
    minimum: ``CHANCE_START``, growing to certain after ``CHANCE_RAMP`` more seconds."""
    return min(1.0, CHANCE_START + max(0.0, past_minimum) / CHANCE_RAMP)


class IdleSchedule:
    """Says, at the end of each loop, what plays next: a variant (its name) or the main
    picture (None). Call ``set_running`` as playback starts and stops, so only time on
    screen counts."""

    def __init__(self, clock: Callable[[], float], chance: Chance) -> None:
        self._clock = clock
        self._chance = chance
        self._running = False
        self._since = 0.0  # when the clock started running
        self._banked = 0.0  # seconds on screen before then
        self._variant: str | None = None  # the variant playing; None: the main
        self._last: str | None = None  # the variant that played last
        self.liveliness = Liveliness.NORMAL  # may change at any time: it applies at once
        self.minimum = 0.0  # both in Normal's seconds
        self.timer = 0.0
        self.restart()

    @property
    def playing(self) -> str | None:
        """The variant playing now; None while the main picture plays."""
        return self._variant

    @property
    def running(self) -> bool:
        return self._running

    def on_screen(self) -> float:
        """Seconds the main idle has played on screen since it (re)started."""
        if self._running:
            return self._banked + max(0.0, self._clock() - self._since)
        return self._banked

    def set_running(self, running: bool) -> None:
        if running == self._running:
            return
        if running:
            self._since = self._clock()
        else:
            self._banked = self.on_screen()
        self._running = running

    def restart(self) -> None:
        """The main idle plays from the start: a new minimum (and timer), nothing on
        screen yet, no variant playing."""
        self._variant = None
        self._banked = 0.0
        self._since = self._clock()
        self.minimum = self._chance.uniform(*FIRST_MINIMUM)
        self.timer = self._chance.uniform(*SHORT_TIMER)

    def forget(self, names: Sequence[str]) -> None:
        """The set is now ``names``: a variant no longer in it is not 'the last one'."""
        if self._last not in names:
            self._last = None

    def loop_ended(self, loop_seconds: float, variants: Sequence[str]) -> str | None:
        """The picture playing has just finished a loop of ``loop_seconds``. The variant
        to play next, or None for the main picture (a variant always hands back)."""
        if self._variant is not None:
            self.restart()
            return None
        if not variants or not self._running:
            return None
        played = self.on_screen() / PACES[self.liveliness]  # in Normal's seconds
        if played < self.minimum:
            return None
        if loop_seconds <= SHORT_LOOP:
            switch = played >= self.minimum + self.timer
        else:
            switch = self._chance.random() < switch_chance(played - self.minimum)
        if not switch:
            return None
        choices = [v for v in variants if v != self._last] or list(variants)
        self._variant = self._last = self._chance.choice(choices)
        return self._variant

    def back_to_main(self) -> None:
        """Stop any variant now (no switching: animations off); the minimum restarts."""
        if self._variant is not None:
            self.restart()


# Loop length


def _delay(ms: int) -> int:
    return DEFAULT_DELAY_MS if ms <= 10 else max(ms, MIN_DELAY_MS)


def loop_ms(data: bytes) -> int | None:
    """The length of one loop of an animated GIF or WebP, in milliseconds: the sum of its
    frame delays, as they play. None for a still, or bytes it cannot read."""
    try:
        if data[:6] in (b"GIF87a", b"GIF89a"):
            delays = _gif_delays(data)
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            delays = _webp_delays(data)
        else:
            return None
    except (IndexError, struct.error):
        return None
    if len(delays) < 2:
        return None
    return sum(_delay(ms) for ms in delays)


def _skip_sub_blocks(data: bytes, at: int) -> int:
    while True:
        size = data[at]
        at += 1
        if size == 0:
            return at
        at += size


def _gif_delays(data: bytes) -> list[int]:
    """One delay (ms) per frame, from the Graphic Control Extension before it."""
    flags = data[10]
    at = 13
    if flags & 0x80:
        at += 3 * (2 << (flags & 0x07))
    delays: list[int] = []
    pending = 0
    while True:
        kind = data[at]
        if kind == 0x3B:  # the end
            return delays
        if kind == 0x21:  # an extension
            label = data[at + 1]
            if label == 0xF9 and data[at + 2] >= 4:
                (pending,) = struct.unpack_from("<H", data, at + 4)
            at = _skip_sub_blocks(data, at + 2)
        elif kind == 0x2C:  # a frame
            local = data[at + 9]
            at += 10
            if local & 0x80:
                at += 3 * (2 << (local & 0x07))
            at = _skip_sub_blocks(data, at + 1)  # past the LZW code size
            delays.append(pending * 10)
            pending = 0
        else:
            raise IndexError("not a GIF block")


def _webp_delays(data: bytes) -> list[int]:
    """One duration (ms) per ``ANMF`` frame chunk."""
    end = min(len(data), 8 + struct.unpack_from("<I", data, 4)[0])
    at = 12
    delays: list[int] = []
    while at + 8 <= end:
        tag = data[at : at + 4]
        (size,) = struct.unpack_from("<I", data, at + 4)
        if tag == b"ANMF":
            payload = at + 8
            delays.append(int.from_bytes(data[payload + 12 : payload + 15], "little"))
        at += 8 + size + (size & 1)
    return delays

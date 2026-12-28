"""Task 8.21: when the notemate plays an idle variant (``core.notemate_idle``), with a fake
clock and a fake random source, a loop's length from the file's own bytes, and a picture
of another shape fitted into the notemate's box."""

from __future__ import annotations

import itertools
from collections.abc import Sequence

import pytest

from animated_images import animated_gif, animated_webp
from notes_helper.core import notemate as mate
from notes_helper.core.notemate_idle import (
    CHANCE_RAMP,
    CHANCE_START,
    FIRST_MINIMUM,
    PACES,
    SHORT_TIMER,
    IdleSchedule,
    Liveliness,
    loop_ms,
    switch_chance,
)

SHORT = 2.0  # seconds: a short loop
LONG = 12.0  # seconds: a loop over 10 s
VARIANTS = ("blink.gif", "stretch.gif", "look.gif")


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class FakeChance:
    """``uniform`` gives the low end unless told otherwise; ``random`` gives the next
    roll (0.99, a miss, when none is left); ``choice`` the first offered, noting them."""

    def __init__(self, *, high: bool = False, rolls: Sequence[float] = ()) -> None:
        self.high = high
        self.rolls = list(rolls)
        self.offered: list[list[str]] = []

    def random(self) -> float:
        return self.rolls.pop(0) if self.rolls else 0.99

    def uniform(self, a: float, b: float) -> float:
        return b if self.high else a

    def choice[T](self, seq: Sequence[T]) -> T:
        self.offered.append([str(item) for item in seq])
        return seq[0]


def _running(chance: FakeChance | None = None) -> tuple[IdleSchedule, Clock, FakeChance]:
    clock = Clock()
    chance = chance or FakeChance()
    schedule = IdleSchedule(clock, chance)
    schedule.set_running(True)
    return schedule, clock, chance


def test_the_minimum_and_timer_are_drawn_in_their_ranges() -> None:
    low = IdleSchedule(Clock(), FakeChance())
    high = IdleSchedule(Clock(), FakeChance(high=True))
    assert (low.minimum, high.minimum) == FIRST_MINIMUM == (45.0, 70.0)
    assert (low.timer, high.timer) == SHORT_TIMER == (15.0, 45.0)


def test_never_before_the_minimum() -> None:
    schedule, clock, _ = _running(FakeChance(rolls=[0.0] * 10))
    clock.now += 44.9
    assert schedule.loop_ended(LONG, VARIANTS) is None  # a sure roll, but too soon
    assert schedule.loop_ended(SHORT, VARIANTS) is None


def test_a_short_loop_waits_for_the_timer_after_the_minimum() -> None:
    schedule, clock, _ = _running()
    clock.now += 45 + 14.9  # minimum 45 s, timer 15 s
    assert schedule.loop_ended(SHORT, VARIANTS) is None
    clock.now += 0.2
    assert schedule.loop_ended(SHORT, VARIANTS) == "blink.gif"
    assert schedule.playing == "blink.gif"


def test_a_ten_second_loop_still_counts_as_short() -> None:
    schedule, clock, chance = _running(FakeChance(rolls=[0.0]))
    clock.now += 50
    assert schedule.loop_ended(10.0, VARIANTS) is None  # the timer, not the sure roll
    assert chance.rolls == [0.0]


def test_a_long_loop_rolls_a_coin_whose_chance_grows() -> None:
    assert switch_chance(0) == CHANCE_START
    assert switch_chance(30) == pytest.approx(CHANCE_START + 30 / CHANCE_RAMP)
    assert switch_chance(10_000) == 1.0
    assert switch_chance(-5) == CHANCE_START
    schedule, clock, _ = _running(FakeChance(rolls=[0.25, 0.25]))
    clock.now += 45 + 1  # chance 0.2 + 1/60: 0.25 misses
    assert schedule.loop_ended(LONG, VARIANTS) is None
    clock.now += 12  # chance 0.2 + 13/60: 0.25 hits
    assert schedule.loop_ended(LONG, VARIANTS) == "blink.gif"


@pytest.mark.parametrize(
    ("liveliness", "due"),
    [(Liveliness.CALM, 120.0), (Liveliness.NORMAL, 60.0), (Liveliness.LIVELY, 30.0)],
)
def test_liveliness_scales_the_wait_of_a_short_loop(liveliness: Liveliness, due: float) -> None:
    schedule, clock, _ = _running()
    schedule.liveliness = liveliness
    clock.now += due - 0.1  # Normal's minimum 45 s and timer 15 s, scaled
    assert schedule.loop_ended(SHORT, VARIANTS) is None
    clock.now += 0.2
    assert schedule.loop_ended(SHORT, VARIANTS) == "blink.gif"


@pytest.mark.parametrize("liveliness", list(Liveliness))
def test_liveliness_scales_a_long_loops_minimum_and_chance(liveliness: Liveliness) -> None:
    pace = PACES[liveliness]
    schedule, clock, _ = _running(FakeChance(rolls=[0.0, 0.6, 0.6]))
    schedule.liveliness = liveliness
    clock.now += 44.9 * pace
    assert schedule.loop_ended(LONG, VARIANTS) is None  # too soon: no roll
    clock.now += 0.2 * pace
    assert schedule.loop_ended(LONG, ()) is None
    clock.now += 20 * pace  # chance 0.2 + 20/60: the sure roll is still unused
    assert schedule.loop_ended(LONG, VARIANTS) == "blink.gif"
    schedule.loop_ended(LONG, VARIANTS)  # the main picture again
    clock.now += (45 + 23) * pace  # chance 0.58: 0.6 misses
    assert schedule.loop_ended(LONG, VARIANTS) is None
    clock.now += 2 * pace  # chance 0.62: 0.6 hits
    assert schedule.loop_ended(LONG, VARIANTS) is not None


def test_normal_is_the_default_and_a_change_counts_the_time_already_played() -> None:
    schedule, clock, _ = _running()
    assert schedule.liveliness is Liveliness.NORMAL and PACES[Liveliness.NORMAL] == 1.0
    clock.now += 40  # Lively needs 30 s, Normal 60 s
    assert schedule.loop_ended(SHORT, VARIANTS) is None
    schedule.liveliness = Liveliness.LIVELY
    assert schedule.loop_ended(SHORT, VARIANTS) == "blink.gif"


def test_a_variant_plays_one_loop_then_the_main_idle_and_the_minimum_again() -> None:
    schedule, clock, _ = _running()
    clock.now += 60
    assert schedule.loop_ended(SHORT, VARIANTS) == "blink.gif"
    clock.now += 1
    assert schedule.loop_ended(SHORT, VARIANTS) is None  # the variant's loop ended
    assert schedule.playing is None
    assert schedule.on_screen() == 0.0
    clock.now += 59  # 45 + 15 again from here
    assert schedule.loop_ended(SHORT, VARIANTS) is None
    clock.now += 1
    assert schedule.loop_ended(SHORT, VARIANTS) is not None


def test_a_variant_is_never_the_same_twice_in_a_row() -> None:
    schedule, clock, chance = _running()
    played = []
    for _ in range(4):
        clock.now += 60
        variant = schedule.loop_ended(SHORT, VARIANTS)
        assert variant is not None
        played.append(variant)
        schedule.loop_ended(SHORT, VARIANTS)  # back to the main idle
    assert all(a != b for a, b in itertools.pairwise(played))
    assert chance.offered[0] == list(VARIANTS)
    assert chance.offered[1] == ["stretch.gif", "look.gif"]  # not blink, just played
    # The only variant may play again: the main idle played in between.
    lonely, clock, _ = _running()
    for _ in range(2):
        clock.now += 60
        assert lonely.loop_ended(SHORT, ("blink.gif",)) == "blink.gif"
        lonely.loop_ended(SHORT, ("blink.gif",))


def test_with_no_variants_the_main_idle_plays_on() -> None:
    schedule, clock, _ = _running()
    clock.now += 600
    assert schedule.loop_ended(SHORT, ()) is None
    assert schedule.loop_ended(LONG, ()) is None


def test_paused_time_does_not_count() -> None:
    schedule, clock, _ = _running(FakeChance(rolls=[0.0]))
    clock.now += 30
    schedule.set_running(False)  # hidden, minimised or in the background
    clock.now += 3600
    assert schedule.on_screen() == 30
    assert schedule.loop_ended(SHORT, VARIANTS) is None  # and no loop ends while paused
    schedule.set_running(True)
    clock.now += 14
    assert schedule.on_screen() == 44
    assert schedule.loop_ended(SHORT, VARIANTS) is None
    # The timer and the growing chance wait too.
    clock.now += 15
    schedule.set_running(False)
    clock.now += 100
    schedule.set_running(True)
    clock.now += 0.5
    assert schedule.on_screen() == pytest.approx(59.5)
    assert schedule.loop_ended(SHORT, VARIANTS) is None
    clock.now += 1
    assert schedule.loop_ended(SHORT, VARIANTS) == "blink.gif"


def test_back_to_main_stops_a_variant_and_restarts_the_minimum() -> None:
    schedule, clock, _ = _running()
    clock.now += 60
    assert schedule.loop_ended(SHORT, VARIANTS)
    schedule.back_to_main()
    assert schedule.playing is None and schedule.on_screen() == 0.0


def test_a_removed_variant_is_forgotten_as_the_last_one() -> None:
    schedule, clock, chance = _running()
    clock.now += 60
    assert schedule.loop_ended(SHORT, VARIANTS) == "blink.gif"
    schedule.loop_ended(SHORT, VARIANTS)
    schedule.forget(("stretch.gif",))
    clock.now += 60
    assert schedule.loop_ended(SHORT, ("stretch.gif",)) == "stretch.gif"
    assert chance.offered[-1] == ["stretch.gif"]


# A loop's length


def test_loop_length_is_the_sum_of_the_frame_delays() -> None:
    assert loop_ms(animated_gif(8, 8, ["#ff0000", "#00ff00", "#0000ff"], delay_cs=5)) == 150
    assert loop_ms(animated_webp(8, 8, ["#ff0000", "#00ff00"], duration_ms=700)) == 1400


def test_tiny_delays_play_as_browsers_play_them() -> None:
    assert loop_ms(animated_gif(8, 8, ["#ff0000", "#00ff00"], delay_cs=0)) == 200  # 100 each
    assert loop_ms(animated_gif(8, 8, ["#ff0000", "#00ff00"], delay_cs=2)) == 40


def test_a_still_or_unreadable_file_has_no_loop() -> None:
    assert loop_ms(animated_gif(8, 8, ["#ff0000"])) is None  # one frame
    assert loop_ms(b"\x89PNG\r\n\x1a\n") is None
    assert loop_ms(b"GIF89a\x08\x00") is None  # cut short
    assert loop_ms(b"") is None


# Another shape in the same box


def test_a_wider_variant_is_fitted_against_the_anchored_sides() -> None:
    box = (100, 100)
    assert mate.fit_in_box((200, 100), box, (1.0, 1.0)) == (0, 50, 100, 50)  # bottom right
    assert mate.fit_in_box((200, 100), box, (0.0, 0.0)) == (0, 0, 100, 50)  # top left
    assert mate.fit_in_box((50, 100), box, (1.0, 0.0)) == (50, 0, 50, 100)  # top right
    assert mate.fit_in_box((40, 40), box, (0.0, 1.0)) == (0, 0, 100, 100)  # same shape
    assert mate.fit_in_box((0, 0), box, (1.0, 1.0)) == (0, 0, 100, 100)

"""Task 8.20: the notemate's size and place maths (core/notemate.py, no Qt)."""

from __future__ import annotations

import pytest

from notes_helper.core import notemate as mate
from notes_helper.core.notemate import Corner

AREA = (1000, 600)


def test_shown_size_keeps_the_shape_and_clamps_the_size() -> None:
    assert mate.shown_size((200, 100), 160, AREA) == (160, 80)
    assert mate.shown_size((100, 200), 160, AREA) == (80, 160)
    assert mate.shown_size((200, 100), 5, AREA) == (mate.MIN_SIZE, 24)
    assert mate.shown_size((200, 100), 9999, AREA) == (mate.MAX_SIZE, 240)


def test_shown_size_fits_a_small_screen() -> None:
    width, height = mate.shown_size((100, 100), 480, (300, 200))
    assert (width, height) == (200 - 2 * mate.MARGIN, 200 - 2 * mate.MARGIN)


def test_an_unreadable_picture_has_no_size() -> None:
    assert mate.shown_size((0, 0), 160, AREA) == (0, 0)


@pytest.mark.parametrize(
    ("corner", "point"),
    [
        (Corner.TOP_LEFT, (16, 16)),
        (Corner.TOP_RIGHT, (1000 - 16 - 160, 16)),
        (Corner.BOTTOM_LEFT, (16, 600 - 16 - 80)),
        (Corner.BOTTOM_RIGHT, (1000 - 16 - 160, 600 - 16 - 80)),
    ],
)
def test_each_corner_sits_a_margin_in(corner: Corner, point: tuple[int, int]) -> None:
    assert mate.position(AREA, (160, 80), mate.CORNER_FRACTIONS[corner]) == point
    assert mate.corner_of(mate.fraction_at(AREA, (160, 80), point)) is corner


def test_the_default_is_the_bottom_right_corner_and_there_is_no_centre() -> None:
    assert mate.DEFAULT_CORNER is Corner.BOTTOM_RIGHT
    assert mate.corner_of(mate.DEFAULT_FRACTION) is Corner.BOTTOM_RIGHT
    assert mate.corner_of((0.5, 0.5)) is None
    assert len(Corner) == 4


def test_a_fraction_stays_on_screen_whatever_the_window_size() -> None:
    fraction = mate.fraction_at(AREA, (160, 80), (700, 300))
    for area in ((1000, 600), (400, 300), (2560, 1440), (200, 120)):
        size = mate.shown_size((160, 80), 160, area)
        x, y = mate.position(area, size, fraction)
        assert x >= 0 and x + size[0] <= area[0]
        assert y >= 0 and y + size[1] <= area[1]


def test_a_point_round_trips_through_its_fraction() -> None:
    point = (321, 222)
    fraction = mate.fraction_at(AREA, (160, 80), point)
    assert mate.position(AREA, (160, 80), fraction) == point


def test_clamp_point_keeps_it_inside_the_margins() -> None:
    assert mate.clamp_point(AREA, (160, 80), (-500, 9000)) == (16, 600 - 16 - 80)
    assert mate.clamp_point(AREA, (160, 80), (5000, -3)) == (1000 - 16 - 160, 16)


def test_with_no_room_it_stays_whole_on_screen() -> None:
    assert mate.position((100, 100), (90, 90), (1.0, 1.0)) == (10, 10)  # as far in as fits
    assert mate.fraction_at((100, 100), (90, 90), (50, 50)) == (0.0, 0.0)


def test_resizing_keeps_the_corner_nearest_the_edges() -> None:
    # Bottom right: its bottom-right corner stays put, so it grows up and left.
    assert mate.anchored_sides((1.0, 1.0)) == (True, True)
    assert mate.resized_point((800, 500), (100, 50), (200, 100), (1.0, 1.0)) == (700, 450)
    # Top left: its top-left corner stays put.
    assert mate.anchored_sides((0.0, 0.0)) == (False, False)
    assert mate.resized_point((16, 16), (100, 50), (200, 100), (0.0, 0.0)) == (16, 16)


def test_the_handle_follows_the_pointer_with_the_shape_kept() -> None:
    picture = (200, 100)
    assert mate.handle_size(picture, (0, 0), (300, 10)) == 300  # across decides
    assert mate.handle_size(picture, (0, 0), (10, 150)) == 300  # down decides: 150 * 2
    assert mate.handle_size(picture, (500, 500), (490, 495)) == mate.MIN_SIZE
    assert mate.handle_size(picture, (0, 0), (5000, 5000)) == mate.MAX_SIZE


def test_the_wheel_grows_and_shrinks_it_within_limits() -> None:
    assert mate.wheel_size(100, 1) == 110
    assert mate.wheel_size(110, -1) == 100
    assert mate.wheel_size(mate.MAX_SIZE, 3) == mate.MAX_SIZE
    assert mate.wheel_size(mate.MIN_SIZE, -3) == mate.MIN_SIZE
    assert mate.wheel_size(100, 0.1) == 101  # a slow wheel still moves it


def test_settings_defaults_match_the_mockup() -> None:
    from notes_helper.core import settings_defs as defs

    assert defs.NOTEMATE_SIZE.default == 160
    assert defs.NOTEMATE_OPACITY.default == 100
    assert defs.NOTEMATE_CLICK_THROUGH.default is False
    assert (defs.NOTEMATE_X.default, defs.NOTEMATE_Y.default) == (1.0, 1.0)
    assert all(s in defs.ALL_SETTINGS for s in defs.NOTEMATE_SETTINGS)

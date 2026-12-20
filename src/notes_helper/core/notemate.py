"""The notemate's size and place on the notebook screen (task 8.20). No Qt.

The notemate is a small picture over the notebook screen. Its place is kept as a fraction
of the room it can move in: (0, 0) is the top-left corner, (1, 1) the bottom-right, each
``MARGIN`` pixels in from the screen's edges. A fraction always maps to a place on screen,
so resizing or maximising the window never strands it offscreen.

Its size is the length of its longer side, ``MIN_SIZE`` to ``MAX_SIZE``, with the
picture's own shape kept; on a screen too small for it, it is shown smaller.

When it is resized (its corner handle, or the wheel), the corner of it nearest the edges it
sits by stays put, and the handle is on the opposite corner, facing the middle of the
screen, so it can always be grabbed.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

MIN_SIZE: Final = 48
MAX_SIZE: Final = 480
DEFAULT_SIZE: Final = 160
MIN_OPACITY: Final = 10  # percent: never quite invisible while it still takes clicks
DEFAULT_OPACITY: Final = 100
MARGIN: Final = 16  # pixels from the screen's edges
WHEEL_STEP: Final = 1.1  # one wheel notch makes it this much bigger or smaller

Size = tuple[int, int]  # width, height
Point = tuple[int, int]  # x, y
Fraction = tuple[float, float]  # across, down: 0..1 each


class Corner(StrEnum):
    """Where Placement puts it (no centre: there it would cover the text)."""

    TOP_LEFT = "top_left"
    TOP_RIGHT = "top_right"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM_RIGHT = "bottom_right"


CORNER_FRACTIONS: Final[dict[Corner, Fraction]] = {
    Corner.TOP_LEFT: (0.0, 0.0),
    Corner.TOP_RIGHT: (1.0, 0.0),
    Corner.BOTTOM_LEFT: (0.0, 1.0),
    Corner.BOTTOM_RIGHT: (1.0, 1.0),
}
CORNER_NAMES: Final[dict[Corner, str]] = {
    Corner.TOP_LEFT: "Top left",
    Corner.TOP_RIGHT: "Top right",
    Corner.BOTTOM_LEFT: "Bottom left",
    Corner.BOTTOM_RIGHT: "Bottom right",
}
DEFAULT_CORNER: Final = Corner.BOTTOM_RIGHT
DEFAULT_FRACTION: Final = CORNER_FRACTIONS[DEFAULT_CORNER]


def clamp_size(longer: int) -> int:
    return min(max(int(longer), MIN_SIZE), MAX_SIZE)


def _clamp01(value: float) -> float:
    return min(max(float(value), 0.0), 1.0)


def shown_size(picture: Size, longer: int, area: Size, margin: int = MARGIN) -> Size:
    """The notemate's width and height: the picture's shape with its longer side
    ``longer`` (clamped to ``MIN_SIZE``..``MAX_SIZE``), made smaller if it would not fit
    inside ``area`` less the margins. Never under 1 pixel."""
    width, height = picture
    if width <= 0 or height <= 0:
        return (0, 0)
    scale = clamp_size(longer) / max(width, height)
    room_w, room_h = area[0] - 2 * margin, area[1] - 2 * margin
    if room_w > 0 and room_h > 0:
        scale = min(scale, room_w / width, room_h / height)
    return (max(1, round(width * scale)), max(1, round(height * scale)))


def _room(area: Size, size: Size, margin: int) -> tuple[int, int]:
    """How far it can move across and down inside the margins."""
    return (area[0] - size[0] - 2 * margin, area[1] - size[1] - 2 * margin)


def position(area: Size, size: Size, fraction: Fraction, margin: int = MARGIN) -> Point:
    """The top-left point of a ``size`` notemate at ``fraction`` of the room it can move in
    on an ``area`` screen. With no room inside the margins (a tiny window), it sits as
    near the top-left margin as it can while staying whole on screen."""
    room_w, room_h = _room(area, size, margin)
    fx, fy = _clamp01(fraction[0]), _clamp01(fraction[1])
    x = margin + round(fx * room_w) if room_w >= 0 else max(0, min(margin, area[0] - size[0]))
    y = margin + round(fy * room_h) if room_h >= 0 else max(0, min(margin, area[1] - size[1]))
    return (x, y)


def fraction_at(area: Size, size: Size, point: Point, margin: int = MARGIN) -> Fraction:
    """The fraction that places a ``size`` notemate with its top-left at ``point`` (or as
    near as the margins allow). Along a side with no room it is 0."""
    room_w, room_h = _room(area, size, margin)
    fx = _clamp01((point[0] - margin) / room_w) if room_w > 0 else 0.0
    fy = _clamp01((point[1] - margin) / room_h) if room_h > 0 else 0.0
    return (fx, fy)


def clamp_point(area: Size, size: Size, point: Point, margin: int = MARGIN) -> Point:
    """``point`` moved as little as needed to keep the notemate inside the margins."""
    return position(area, size, fraction_at(area, size, point, margin), margin)


def corner_of(fraction: Fraction) -> Corner | None:
    """The Placement corner at ``fraction``; None if it was dragged elsewhere."""
    for corner, spot in CORNER_FRACTIONS.items():
        if abs(fraction[0] - spot[0]) < 1e-6 and abs(fraction[1] - spot[1]) < 1e-6:
            return corner
    return None


def anchored_sides(fraction: Fraction) -> tuple[bool, bool]:
    """Which of its sides stay put when it is resized: (right, bottom). The ones nearest
    the screen's edges: a notemate in the right half keeps its right side."""
    return (fraction[0] >= 0.5, fraction[1] >= 0.5)


def resized_point(point: Point, old: Size, new: Size, fraction: Fraction) -> Point:
    """Its new top-left point after resizing from ``old`` to ``new``, keeping the
    anchored sides (``anchored_sides``) where they were."""
    right, bottom = anchored_sides(fraction)
    x = point[0] + old[0] - new[0] if right else point[0]
    y = point[1] + old[1] - new[1] if bottom else point[1]
    return (x, y)


def fit_in_box(picture: Size, box: Size, fraction: Fraction) -> tuple[int, int, int, int]:
    """Where a picture of another shape goes inside the notemate's ``box`` (task 8.21):
    as big as fits with its own shape kept, against the box's anchored sides
    (``anchored_sides``, as a resize keeps them), so the notemate never jumps.
    Returns x, y, width, height inside the box."""
    width, height = picture
    if width <= 0 or height <= 0 or box[0] <= 0 or box[1] <= 0:
        return (0, 0, max(0, box[0]), max(0, box[1]))
    scale = min(box[0] / width, box[1] / height)
    shown = (max(1, min(box[0], round(width * scale))), max(1, min(box[1], round(height * scale))))
    right, bottom = anchored_sides(fraction)
    x = box[0] - shown[0] if right else 0
    y = box[1] - shown[1] if bottom else 0
    return (x, y, *shown)


def handle_size(picture: Size, anchor: Point, pointer: Point) -> int:
    """The longer side that makes the notemate reach from its fixed corner ``anchor`` to
    the ``pointer`` dragging its handle, with the picture's shape kept: the bigger of
    the two fits, so the handle stays under the pointer along one side."""
    width, height = picture
    if width <= 0 or height <= 0:
        return MIN_SIZE
    across, down = abs(pointer[0] - anchor[0]), abs(pointer[1] - anchor[1])
    scale = max(across / width, down / height)
    return clamp_size(round(scale * max(width, height)))


def wheel_size(longer: int, steps: float) -> int:
    """The size after ``steps`` wheel notches (up: bigger). Each notch changes it by at
    least one pixel, so slow wheels still work at the smallest size."""
    if steps == 0:
        return clamp_size(longer)
    target = round(longer * WHEEL_STEP**steps)
    if target == longer:
        target = longer + (1 if steps > 0 else -1)
    return clamp_size(target)

"""The app's one scale for corners and text (task 9.16), as numbers of logical pixels.

The style sheet names them (``$corner_small``, ``$size_body``) and what is painted by hand
imports them. A pill or a round button is no size of its own: its corner is half its height
(``pill``, ``$round_40`` for one 40 px high). Qt draws square corners when a corner is over
half the height, so a label that may be lower than that takes a smaller one.

Not on the scale: a note's own text, and what is drawn inside a graph, a chart, a diagram, a
concept map's cards or an exported PDF. ``tests/test_design_scale.py`` keeps the rest on it.
"""

from __future__ import annotations

from typing import Final

# Corners
TINY: Final = 4  # ticks, bars and other small marks
SMALL: Final = 8  # list rows, keys, small icon buttons
MEDIUM: Final = 12  # buttons, fields, menus and notices
LARGE: Final = 16  # cards and rows on a panel
PANEL: Final = 24  # panels and pop-ups
CORNERS: Final = {
    "tiny": TINY,
    "small": SMALL,
    "medium": MEDIUM,
    "large": LARGE,
    "panel": PANEL,
}

# Text
HINT: Final = 13  # descriptions, counts, tags and keys
BODY: Final = 14  # buttons, fields, menus, and all text with no other size
HEADING: Final = 17  # a card's or a section's name
TITLE: Final = 22  # a pop-up's or a page's title
SCREEN: Final = 30  # the name at the top of a screen
TEXT_SIZES: Final = {
    "hint": HINT,
    "body": BODY,
    "heading": HEADING,
    "title": TITLE,
    "screen": SCREEN,
}


def pill(height: float) -> float:
    """The corner that makes a shape of this height a pill, or a square one a circle."""
    return height / 2

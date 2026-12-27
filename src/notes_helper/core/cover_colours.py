"""The colour of a notebook's plain cover (task 9.6), worked out without Qt.

A notebook with no cover picture gets one of five colours, picked by its whole name: the
same name always gets the same one, and "Biology" and "Bahasa Inggeris", both "BI", can
differ. They are the note colours of the style in use, drawn softly over its surface, so
they suit every style, imported ones too. Nothing is stored. A notebook whose card has a
colour of its own (task 7.9) uses that one instead.
"""

from __future__ import annotations

from typing import Final
from zlib import crc32

from notes_helper.core.customise import READABLE
from notes_helper.core.theme_styles import contrast, mix
from notes_helper.core.theme_tokens import ThemeTokens

COVER_HUES: Final = ("red", "yellow", "green", "blue", "purple")
SOFT: Final = 30  # percent of the colour over the surface
OWN: Final = 55  # of the card's own colour: more than the card's tint, so the cover shows


def cover_hue(name: str) -> str:
    """Which of ``COVER_HUES`` the notebook called ``name`` gets, ignoring case. A checksum
    and not ``hash()``, which changes each time the app starts."""
    return COVER_HUES[crc32(name.strip().casefold().encode()) % len(COVER_HUES)]


def hue_colour(tokens: ThemeTokens, hue: str) -> str:
    """The full colour of ``hue`` in this style. Purple is its red and blue mixed."""
    if hue == "purple":
        return mix(tokens.note_red, tokens.note_blue, 0.45)
    return {
        "red": tokens.note_red,
        "yellow": tokens.note_yellow,
        "green": tokens.note_green,
        "blue": tokens.note_blue,
    }[hue]


def cover_fill(tokens: ThemeTokens, name: str, card_colour: str | None = None) -> str:
    """The colour of a plain cover, on which ``tokens.text`` reads."""
    if card_colour is not None:
        return _drawn_over(tokens, card_colour, OWN)
    return _drawn_over(tokens, hue_colour(tokens, cover_hue(name)), SOFT)


def ink_on(tokens: ThemeTokens, fill: str) -> str:
    """The style's text colour, or its surface colour where that reads better on ``fill``
    (a plain cover colour can be any colour)."""
    if contrast(tokens.text, fill) >= READABLE:
        return tokens.text
    return max(tokens.text, tokens.surface, key=lambda colour: contrast(colour, fill))


def _drawn_over(tokens: ThemeTokens, colour: str, most: int) -> str:
    """``colour`` over the surface, at ``most`` percent or as much as the text allows."""
    for percent in range(most, 0, -1):
        fill = mix(colour, tokens.surface, percent / 100)
        if contrast(tokens.text, fill) >= READABLE:
            return fill
    return tokens.surface

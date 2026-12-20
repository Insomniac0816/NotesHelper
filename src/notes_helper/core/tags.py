"""Notebook tags (task 8.15), worked out without Qt: their colours, names and card labels.

A tag's colour is one of a fixed set of names; each name has a soft fill and a text colour
for Dark and for Light, chosen so the text reads at 4.5:1 or better on its fill. They are
the same in every style, so a tag looks the same wherever it is shown.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from notes_helper.core.model import Tag


@dataclass(frozen=True)
class TagColour:
    name: str
    label: str
    dark_fill: str
    dark_text: str
    light_fill: str
    light_text: str


TAG_COLOURS: Final[tuple[TagColour, ...]] = (
    TagColour("tag_grey", "Grey", "#363c44", "#e3e7ec", "#e3e7ec", "#363c44"),
    TagColour("tag_red", "Red", "#4f2626", "#ffd2cc", "#fbe0dc", "#8a1f17"),
    TagColour("tag_orange", "Orange", "#4d3320", "#ffdcb8", "#fde6cf", "#83400a"),
    TagColour("tag_yellow", "Yellow", "#483f1c", "#f6e6a8", "#f8efc4", "#6b5300"),
    TagColour("tag_green", "Green", "#234029", "#c9f0c9", "#dcf3dc", "#1e5e27"),
    TagColour("tag_teal", "Teal", "#1d4040", "#b8eee6", "#d4f2ee", "#145c55"),
    TagColour("tag_blue", "Blue", "#203a5a", "#cfe2ff", "#dbe7fb", "#1a4a94"),
    TagColour("tag_purple", "Purple", "#3a2b52", "#e6d4ff", "#ebe0fb", "#5b2d9a"),
)
TAG_COLOUR_NAMES: Final = tuple(c.name for c in TAG_COLOURS)
DEFAULT_TAG_COLOUR: Final = "tag_blue"
MAX_TAG_NAME: Final = 40
CARD_TAGS_SHOWN: Final = 2


def tag_colour(name: str) -> TagColour:
    """The colour called ``name``; an unknown name (a newer app's) gets the default."""
    for colour in TAG_COLOURS:
        if colour.name == name:
            return colour
    return tag_colour(DEFAULT_TAG_COLOUR)


def tag_name(typed: str) -> str:
    """The name to store for what the student typed: spaces squeezed, at most 40
    characters. "" means nothing usable was typed."""
    return " ".join(typed.split())[:MAX_TAG_NAME].strip()


def next_colour(tags: Sequence[Tag]) -> str:
    """The colour for a new tag: the least used one, in ``TAG_COLOURS`` order (Grey last)."""
    order = [*TAG_COLOUR_NAMES[1:], TAG_COLOUR_NAMES[0]]
    used = [t.colour for t in tags]
    return min(order, key=lambda name: (used.count(name), order.index(name)))


def find_tag(tags: Sequence[Tag], name: str) -> Tag | None:
    """The tag called ``name`` ignoring case, if there is one."""
    folded = tag_name(name).casefold()
    return next((t for t in tags if t.name.casefold() == folded), None)


def card_tags(tags: Sequence[Tag]) -> tuple[list[Tag], int]:
    """What a card shows: the first two tags, and how many more ("+n"; 0 for none)."""
    return list(tags[:CARD_TAGS_SHOWN]), max(0, len(tags) - CARD_TAGS_SHOWN)

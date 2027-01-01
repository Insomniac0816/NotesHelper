"""How the rows of a note look: their kinds, sizes and spaces, and the small words they show
(``node_row``). Nothing here knows a row."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont

from notes_helper.core import design_scale
from notes_helper.core.callout import Callout
from notes_helper.ui.shortcuts import tip_keys
from notes_helper.ui.theme import ThemeTokens

GUTTER: Final = 18  # room left of the text for the chevron
INDENT_STEP: Final = 22  # per level of nesting inside a card
TAG_SPACE: Final = 56  # room kept right of the text for the page tag
TAG_FONT_PX: Final = design_scale.HINT
IMAGE_MAX_HEIGHT: Final = 360
IMAGE_GAP: Final = 8  # between a picture and its caption
LEADING: Final = 0.3  # extra space between lines of text, times the font size: Comfortable
COMPACT_LEADING: Final = 0.12  # the Compact line spacing
MATCH_BAR_WIDTH: Final = 3.0  # the accent bar left of the row holding the current match
HANDLE_SPACE: Final = 16  # edit mode: room left of the chevron for the drag handle
EDIT_PAD_X: Final = 10  # edit mode: between the dashed outline and the text
PICTURE_MISSING_TEXT: Final = "Picture missing"
EDIT_PAD_Y: Final = 5  # edit mode: extra room above and below the text
CHANGED_BAR_WIDTH: Final = 3.0  # edit mode: the bar marking a node changed since Save
BAND_OVERRUN: Final = 12.0  # edit mode: how far a block band runs past a row edge it joins at
PANEL_GAP: Final = 6  # between a row's content and a panel under it (the equation editor)
EQUATION_PAD: Final = 6.0  # how far a highlight or study cover reaches around an equation
CALLOUT_SPACE: Final = 30  # room at the left of a callout's rows for its bar and icon (8.13)
CALLOUT_ICON_LEFT: Final = 10  # from the box's left edge to the icon
CALLOUT_INSET: Final = 14  # inside a card: from the row's level to the box, near its text
CALLOUT_GAP: Final = 4  # inside a card: above and below a callout's box
CALLOUT_PAD: Final = 8  # inside a card: between the box's edge and its first and last rows
ROW_RADIUS: Final = float(design_scale.SMALL)  # the ring, tint and marks of a row
CALLOUT_RADIUS: Final = float(design_scale.MEDIUM)
CODE_PAD: Final = 4.0  # around LaTeX the app cannot draw, shown as code
CARD_MARK: Final = 18  # the mark after a flashcard's text (task 8.8)
CARD_MARK_GAP: Final = 9  # between the text and the mark


class RowKind(StrEnum):
    CHAPTER = "chapter"  # the note's big title
    HEADING = "heading"  # a section title on the page
    BLOCK_TITLE = "block_title"  # the coloured title at the top of a card
    LINE = "line"  # body text
    CHIP = "chip"  # a short line right under the chapter, such as a course code
    IMAGE = "image"  # a picture with its caption
    EQUATION = "equation"  # a typed equation, drawn from its LaTeX (task 7.24)


# Font size (times the reader's text size), weight, padding above and below the text.
ROW_LOOK: Final[dict[RowKind, tuple[float, QFont.Weight, int, int]]] = {
    RowKind.CHAPTER: (2.0, QFont.Weight.DemiBold, 4, 12),
    RowKind.HEADING: (1.35, QFont.Weight.DemiBold, 18, 8),
    RowKind.BLOCK_TITLE: (1.05, QFont.Weight.DemiBold, 4, 2),
    RowKind.LINE: (1.0, QFont.Weight.Normal, 2, 2),
    RowKind.CHIP: (0.95, QFont.Weight.DemiBold, 2, 10),
    RowKind.IMAGE: (0.9, QFont.Weight.Normal, 6, 6),
    RowKind.EQUATION: (1.0, QFont.Weight.Normal, 8, 8),
}
CHIP_PAD_X: Final = 12
CHIP_PAD_Y: Final = 6


def note_colour(tokens: ThemeTokens, colour: str | None) -> str | None:
    """The theme's value for a node colour chosen in the toolbar (None: the default)."""
    value = getattr(tokens, f"note_{colour}", None) if colour else None
    return value if isinstance(value, str) else None


def badge_text(count: int) -> str:
    return f"[+{count:,}]"


def page_tag_text(page: int) -> str:
    return f"p. {page}"


class TagMode(StrEnum):
    """When a row shows its page tag (the Page tags setting)."""

    HOVER = "hover"  # on hover or focus
    ALWAYS = "always"
    NEVER = "never"  # Enter still opens the page


class Outline(StrEnum):
    """How an edit-mode row is outlined. Selection is shown by a fill, not an outline."""

    IDLE = "idle"  # dashed, in the border colour
    FOCUS = "focus"  # keyboard focus, not typing: dashed, muted and a little heavier
    TYPING = "typing"  # an inline editor covers the text: solid accent


@dataclass(frozen=True)
class CalloutBox:
    """The callout a row is in (task 8.13). The box is a card of its own on the page; inside
    a card the rows paint it, each its part, from ``left`` (row coordinates)."""

    root_id: int  # the callout's own node: its row shows the icon
    preset: Callout
    left: int | None  # None: the card paints the box


class SelectMode(StrEnum):
    TOGGLE = "toggle"  # Ctrl/Cmd+click
    RANGE = "range"  # Shift+click


def select_mode(modifiers: Qt.KeyboardModifier) -> SelectMode | None:
    """What a click with ``modifiers`` does to the selection; None for a plain click.
    Qt reports Cmd on macOS as the Control modifier."""
    if modifiers & Qt.KeyboardModifier.ShiftModifier:
        return SelectMode.RANGE
    if modifiers & Qt.KeyboardModifier.ControlModifier:
        return SelectMode.TOGGLE
    return None


PEEK_TIP = "Hold to see the answer"


def handle_tip() -> str:
    """The drag handle's tooltip, naming the keys that move a node without the mouse."""
    return f"Drag to move. {tip_keys('move_up')} / {tip_keys('move_down')} moves up or down."


def layout_text(text: str) -> str:
    """The text as a ``QTextLayout`` draws it: a newline (Shift+Enter) breaks the line.
    Every character keeps its place, so search spans still line up."""
    return text.replace("\n", "\u2028")

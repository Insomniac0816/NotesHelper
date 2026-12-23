"""Callouts (task 8.13): a line or block boxed for emphasis, with everything under it.
Must not import Qt.

A callout is a style on the node (``Style.callout``, the name of a preset), not a node
type: taking it off gives the same row back. Only lines and blocks can be one; on a node
turned into another type the style is kept but not drawn, as with pills.

There is no callout inside a callout. Choosing a preset that would nest is refused
(``core.toolbar.callout_refusal``). A callout moved, indented or pasted into another keeps
its style, but only the outer box is drawn and exported; moved out, it shows its own again.

A preset's colours come from tokens every theme style has, imported ones too. Text in the
box is drawn in the style's text colour, a block's title as well: on the tint the accent
would be hard to read in some Light styles.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Final

from notes_helper.core.model import Node, NodeType
from notes_helper.core.theme_styles import mix
from notes_helper.core.theme_tokens import ThemeTokens


class Callout(StrEnum):
    NOTE = "note"
    DEFINITION = "definition"
    TIP = "tip"
    IMPORTANT = "important"
    WARNING = "warning"


CALLOUTS: Final[tuple[tuple[Callout, str], ...]] = (
    (Callout.NOTE, "Note"),
    (Callout.DEFINITION, "Definition"),
    (Callout.TIP, "Tip"),
    (Callout.IMPORTANT, "Important"),
    (Callout.WARNING, "Warning"),
)
CALLOUT_TYPES: Final = frozenset({NodeType.LINE, NodeType.BLOCK})
# How much of the preset's colour is in the box: at 0.10 muted text on Definition falls just
# under 4.5:1 in the Default Light style.
TINT: Final = 0.09

_TONES: Final[dict[Callout, str]] = {
    Callout.NOTE: "note_blue",
    Callout.DEFINITION: "note_white",  # the accent is too close to Note in some styles
    Callout.TIP: "note_green",
    Callout.IMPORTANT: "note_red",
    Callout.WARNING: "note_yellow",
}


def callout_of(node: Node) -> Callout | None:
    """The preset ``node`` has, or None. A name this version does not know is none."""
    if node.type not in CALLOUT_TYPES or node.style.callout is None:
        return None
    try:
        return Callout(node.style.callout)
    except ValueError:
        return None


def callout_label(preset: Callout) -> str:
    return dict(CALLOUTS)[preset]


def tone_token(preset: Callout) -> str:
    """The theme token of the preset's icon and bar."""
    return _TONES[preset]


def tone(tokens: ThemeTokens, preset: Callout) -> str:
    """The colour of the preset's icon and bar."""
    return str(getattr(tokens, _TONES[preset]))


def fill(tokens: ThemeTokens, preset: Callout) -> str:
    """The box's colour: a card, tinted."""
    return mix(tone(tokens, preset), tokens.surface_sunken, TINT)

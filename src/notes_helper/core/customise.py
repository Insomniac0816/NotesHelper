"""Customise (task 7.9): the student's own panel colours, text colour and notebook card
colours, drawn over the style. Free of Qt.

Overrides are sparse: every panel starts at the style's own colour, and only what the
student changes is kept (``Customisation``). ``customise()`` draws them over the tokens of
the style in use, so they follow a switch of style, Light or Dark, accent or True black.

- A panel colour tints the style's panel: the colour drawn over it at an opacity of
  ``MIN_OPACITY`` to ``MAX_OPACITY`` percent. The opacity stops sooner when more would
  bring a text colour on that panel under ``READABLE`` (4.5:1; 7:1 in High contrast), or
  under what the style itself gives there when that is already less (``max_opacity``).
  A colour too strong even at ``MIN_OPACITY`` is not drawn, and ``customise()`` says so.
- The text colour replaces ``text``, and ``text_muted`` is derived from it
  (``muted_for``). It must read on every surface, the edit bar, the selection, every
  highlight, search matches, study answers and over a wallpaper (``text_problems``);
  when it does not in the style in use, the style's own text colour is used and
  ``customise()`` says so. Note text colours chosen in the editor are not changed.
- A card colour tints one notebook card (``card_tint``), the same way, at
  ``CARD_OPACITY`` at most.

Panels: the side rail, the sidebar, the page and the PDF pane go into
``ThemeTokens.panels`` (the style sheet gives those frames their own background); the
Home and app background and the toolbars replace the ``window_bg`` and ``toolbar_bg``
tokens.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any, Final

from notes_helper.core.marks import HIGHLIGHTS
from notes_helper.core.theme_styles import GLASS_ALPHA, contrast, luminance, mix
from notes_helper.core.theme_tokens import ThemeTokens

READABLE: Final = 4.5  # WCAG AA: what text needs over the student's colours
HIGH_CONTRAST_READABLE: Final = 7.0  # in the High contrast style
MIN_OPACITY: Final = 10  # percent
MAX_OPACITY: Final = 60
DEFAULT_OPACITY: Final = 30
CARD_OPACITY: Final = 35  # a notebook card's tint, at most

_HEX: Final = re.compile(r"^#[0-9a-fA-F]{6}$")


def is_colour(value: object) -> bool:
    """Whether ``value`` is a ``#rrggbb`` colour."""
    return isinstance(value, str) and bool(_HEX.match(value))


class Slot(StrEnum):
    """A panel the student can colour."""

    RAIL = "rail"  # the side rail: Notebooks, Help and Settings, on every screen
    SIDEBAR = "sidebar"
    PAGE = "page"
    PDF = "pdf"
    BACKGROUND = "background"  # Home and the app background behind the panels
    TOOLBARS = "toolbars"  # the edit bar


SLOT_LABELS: Final[dict[Slot, str]] = {
    Slot.RAIL: "Side rail",
    Slot.SIDEBAR: "Sidebar",
    Slot.PAGE: "Page",
    Slot.PDF: "PDF pane",
    Slot.BACKGROUND: "Home and background",
    Slot.TOOLBARS: "Toolbars",
}

# The style's colour each panel is drawn over: (token, the name in ThemeTokens.panels, or
# None when the panel replaces the token itself).
_BASES: Final[dict[Slot, tuple[tuple[str, str | None], ...]]] = {
    Slot.RAIL: (("surface", "rail"),),
    Slot.SIDEBAR: (("surface", "sidebar"),),
    Slot.PAGE: (("surface", "page"),),
    Slot.PDF: (("surface", "pdf"), ("surface_sunken", "pdf_area")),
    Slot.BACKGROUND: (("window_bg", None),),
    Slot.TOOLBARS: (("toolbar_bg", None),),
}

# The colours drawn on each panel, which must stay readable on it.
_NOTE_COLOURS: Final = ("note_white", "note_blue", "note_green", "note_yellow", "note_red")
_ON: Final[dict[Slot, tuple[str, ...]]] = {
    Slot.RAIL: ("text", "text_muted", "accent"),
    Slot.SIDEBAR: ("text", "text_muted", "accent"),
    Slot.PAGE: ("text", "text_muted", "accent", *_NOTE_COLOURS),
    Slot.PDF: ("text", "text_muted"),
    Slot.BACKGROUND: ("text", "text_muted", "accent"),
    Slot.TOOLBARS: ("text", "text_muted"),
}
_ON_CARD: Final = ("text", "text_muted")
# The accent marks titles, the current entry and icons: large text and graphics, which
# WCAG asks 3:1 of (4.5:1 in High contrast).
_LARGE: Final = frozenset({"accent"})
LARGE_READABLE: Final = 3.0
_CARD_BASES: Final = ("surface",)  # a tinted card keeps its tint when hovered


@dataclass(frozen=True, slots=True)
class Swatch:
    name: str
    label: str
    colour: str


# Panel and card colours: mid tones, so one colour tints a light and a dark style alike.
PANEL_SWATCHES: Final = (
    Swatch("blue", "Blue", "#3b82f6"),
    Swatch("teal", "Teal", "#14b8a6"),
    Swatch("green", "Green", "#22c55e"),
    Swatch("yellow", "Yellow", "#eab308"),
    Swatch("orange", "Orange", "#f97316"),
    Swatch("red", "Red", "#ef4444"),
    Swatch("pink", "Pink", "#ec4899"),
    Swatch("purple", "Purple", "#a855f7"),
    Swatch("slate", "Slate", "#64748b"),
)
# Text colours, after the style's own: light ones for dark versions, dark ones for light.
TEXT_SWATCHES_DARK: Final = (
    Swatch("warm_white", "Warm white", "#f3ead8"),
    Swatch("cream", "Cream", "#f2e2b8"),
    Swatch("mint", "Mint", "#c9f0dd"),
    Swatch("sky", "Sky", "#cfe3ff"),
    Swatch("lavender", "Lavender", "#e1d5ff"),
    Swatch("rose", "Rose", "#ffd6e0"),
    Swatch("silver", "Silver", "#c8d0cc"),
)
TEXT_SWATCHES_LIGHT: Final = (
    Swatch("ink", "Ink", "#10213a"),
    Swatch("espresso", "Espresso", "#3b2416"),
    Swatch("forest", "Forest", "#143d26"),
    Swatch("navy", "Navy", "#13306b"),
    Swatch("plum", "Plum", "#3e1c4f"),
    Swatch("wine", "Wine", "#5a1428"),
    Swatch("graphite", "Graphite", "#2b2b2b"),
)


def text_swatches(*, light: bool) -> tuple[Swatch, ...]:
    return TEXT_SWATCHES_LIGHT if light else TEXT_SWATCHES_DARK


def swatch_label(colour: str, swatches: tuple[Swatch, ...] = PANEL_SWATCHES) -> str:
    """The name of ``colour`` if it is one of ``swatches``, else the colour itself."""
    found = next((s for s in swatches if s.colour.lower() == colour.lower()), None)
    return found.label if found is not None else colour.lower()


@dataclass(frozen=True, slots=True)
class Tint:
    colour: str  # #rrggbb
    opacity: int = DEFAULT_OPACITY  # percent, MIN_OPACITY..MAX_OPACITY


@dataclass(frozen=True, slots=True)
class Customisation:
    """What the student changed: a tint per panel they coloured, and a text colour ("":
    the style's own)."""

    panels: tuple[tuple[Slot, Tint], ...] = ()
    text: str = ""

    def tint(self, slot: Slot) -> Tint | None:
        return dict(self.panels).get(slot)

    def with_tint(self, slot: Slot, tint: Tint | None) -> Customisation:
        """A copy with ``slot`` tinted, or back to the style's own (None)."""
        panels = dict(self.panels)
        if tint is None:
            panels.pop(slot, None)
        else:
            panels[slot] = tint
        ordered = tuple((s, panels[s]) for s in Slot if s in panels)
        return replace(self, panels=ordered)

    def with_text(self, colour: str) -> Customisation:
        return replace(self, text=colour)

    @property
    def changes(self) -> int:
        """How many things differ from the style: each panel, and the text colour."""
        return len(self.panels) + (1 if self.text else 0)


def readable_ratio(*, high_contrast: bool) -> float:
    return HIGH_CONTRAST_READABLE if high_contrast else READABLE


def _fits(colours: list[tuple[str, float]], base: str, over: str) -> bool:
    """Whether each of ``colours`` reads on ``over`` (drawn over ``base``) at its ratio,
    or at least as well as on ``base`` when that is already less."""
    return all(contrast(c, over) >= min(r, contrast(c, base)) - 1e-9 for c, r in colours)


def _cap(tokens: ThemeTokens, bases: tuple[str, ...], on: tuple[str, ...], colour: str,
         ratio: float, top: int) -> int:  # fmt: skip
    large = READABLE if ratio > READABLE else LARGE_READABLE
    colours = [(getattr(tokens, name), large if name in _LARGE else ratio) for name in on]
    best = 0
    for opacity in range(MIN_OPACITY, top + 1):
        for token in bases:
            base = getattr(tokens, token)
            if not _fits(colours, base, mix(colour, base, opacity / 100)):
                return best
        best = opacity
    return best


def max_opacity(tokens: ThemeTokens, slot: Slot, colour: str, ratio: float = READABLE) -> int:
    """The strongest opacity ``colour`` can tint ``slot`` with while every colour drawn on
    that panel stays readable; 0 when even ``MIN_OPACITY`` is too much."""
    bases = tuple(token for token, _ in _BASES[slot])
    return _cap(tokens, bases, _ON[slot], colour, ratio, MAX_OPACITY)


def readable_tint_colour(
    tokens: ThemeTokens, slot: Slot | None, colour: str, ratio: float = READABLE
) -> str:
    """``colour``, or the nearest colour towards the panel's own (the card's for a None
    ``slot``) that can tint it at ``MIN_OPACITY`` at least: for a colour the student
    picked freely."""
    base = tokens.surface if slot is None else getattr(tokens, _BASES[slot][0][0])
    for weight in range(100, 0, -5):
        candidate = mix(colour, base, weight / 100)
        if _usable(tokens, slot, candidate, ratio):
            return candidate
    return base


def _usable(tokens: ThemeTokens, slot: Slot | None, colour: str, ratio: float) -> bool:
    if slot is None:
        return card_opacity(tokens, colour, ratio) >= MIN_OPACITY
    return max_opacity(tokens, slot, colour, ratio) >= MIN_OPACITY


def card_opacity(tokens: ThemeTokens, colour: str, ratio: float = READABLE) -> int:
    """How strongly ``colour`` tints a notebook card: ``CARD_OPACITY``, or less where the
    card's text would get hard to read; 0 when it cannot tint it at all."""
    return _cap(tokens, _CARD_BASES, _ON_CARD, colour, ratio, CARD_OPACITY)


def card_tint(tokens: ThemeTokens, colour: str | None, ratio: float = READABLE) -> Tint | None:
    """The tint a card in ``colour`` gets in ``tokens``; None for no colour, or one that
    cannot tint the card readably in this style."""
    if colour is None or not is_colour(colour):
        return None
    opacity = card_opacity(tokens, colour, ratio)
    return Tint(colour, opacity) if opacity >= MIN_OPACITY else None


# Text colours


def _text_backgrounds(tokens: ThemeTokens, ratio: float) -> list[tuple[str, str, float]]:
    """(label, background, ratio needed) for every place plain text is drawn."""
    rows = [
        ("the window", tokens.window_bg, ratio),
        ("the page", tokens.surface, ratio),
        ("blocks", tokens.surface_sunken, ratio),
        ("buttons", tokens.surface_raised, READABLE),
        ("the edit bar", tokens.toolbar_bg, READABLE),
        ("the selection", tokens.accent_soft, READABLE),
        ("search matches", tokens.match_bg, READABLE),
        ("right answers", tokens.study_right, READABLE),
        ("wrong answers", tokens.study_wrong, READABLE),
    ]
    rows += [(f"the {h.split('_')[1]} highlight", getattr(tokens, h), ratio) for h in HIGHLIGHTS]
    for picture in ("#ffffff", "#000000", "#ff00ff"):  # over any wallpaper
        for surface in (tokens.surface, tokens.surface_sunken):
            rows.append(("a wallpaper", mix(surface, picture, GLASS_ALPHA), ratio))
    rows += [(f"the {name.replace('_', ' ')} colour", c, ratio) for name, c in tokens.panels]
    return rows


def text_problems(
    tokens: ThemeTokens, colour: str, ratio: float = READABLE, extra: tuple[str, ...] = ()
) -> list[str]:
    """Where text in ``colour`` would be hard to read in ``tokens`` (and on the panel
    colours ``extra``), as short phrases ("the yellow highlight"); empty when it reads."""
    rows = _text_backgrounds(tokens, ratio) + [("a coloured panel", c, ratio) for c in extra]
    found: list[str] = []
    for label, background, needed in rows:
        if contrast(colour, background) < needed and label not in found:
            found.append(label)
    return found


def readable_text(
    tokens: ThemeTokens, colour: str, ratio: float = READABLE, extra: tuple[str, ...] = ()
) -> str | None:
    """``colour``, or the nearest shade of it that reads everywhere (lighter in a dark
    version, darker in a light one): for a colour the student picked freely. None if no
    shade does."""
    towards = "#000000" if luminance(tokens.surface) > 0.4 else "#ffffff"
    for weight in range(0, 101, 2):
        candidate = mix(towards, colour, weight / 100)
        if not text_problems(tokens, candidate, ratio, extra):
            return candidate
    return None


def muted_for(tokens: ThemeTokens, text: str, ratio: float = READABLE) -> str:
    """Secondary text to go with ``text``: ``text`` faded into the page as far as the
    style fades its own, and never under ``ratio`` on any surface."""
    style_fade = contrast(tokens.text_muted, tokens.surface)
    backgrounds = [tokens.window_bg, tokens.surface, tokens.surface_sunken, tokens.surface_raised]
    backgrounds += [  # over any wallpaper
        mix(surface, picture, GLASS_ALPHA)
        for surface in (tokens.surface, tokens.surface_sunken)
        for picture in ("#ffffff", "#000000", "#ff00ff")
    ]
    for weight in range(50, 101, 2):
        candidate = mix(text, tokens.surface, weight / 100)
        if contrast(candidate, tokens.surface) < style_fade - 1e-9:
            continue
        if all(contrast(candidate, b) >= ratio for b in backgrounds):
            return candidate
    return text


# Drawing it all over the style


@dataclass(frozen=True, slots=True)
class Customised:
    """The tokens with the student's colours, and what could not be drawn."""

    tokens: ThemeTokens
    notices: tuple[str, ...] = ()
    opacities: tuple[tuple[Slot, int], ...] = ()  # each panel drawn, at its opacity


def customise(
    tokens: ThemeTokens, choice: Customisation, *, high_contrast: bool = False
) -> Customised:
    """``tokens`` with ``choice`` drawn over them. Gives ``tokens`` itself when nothing
    is customised."""
    if not choice.changes:
        return Customised(tokens)
    ratio = readable_ratio(high_contrast=high_contrast)
    notices: list[str] = []
    base = tokens
    if choice.text:
        if not is_colour(choice.text) or text_problems(tokens, choice.text, ratio):
            notices.append(
                "Your text colour is hard to read in this style, so the style's own is used."
            )
        else:
            base = replace(tokens, text=choice.text, text_muted=muted_for(tokens, choice.text))
    swaps: dict[str, Any] = {}
    panels: list[tuple[str, str]] = []
    drawn: list[tuple[Slot, int]] = []
    for slot, tint in choice.panels:
        cap = max_opacity(base, slot, tint.colour, ratio) if is_colour(tint.colour) else 0
        if cap < MIN_OPACITY:
            notices.append(
                f"{SLOT_LABELS[slot]}: the colour is hard to read on in this style, "
                "so the style's own is used."
            )
            continue
        opacity = max(MIN_OPACITY, min(tint.opacity, cap))
        drawn.append((slot, opacity))
        for token, panel in _BASES[slot]:
            colour = mix(tint.colour, getattr(base, token), opacity / 100)
            if panel is None:
                swaps[token] = colour
            else:
                panels.append((panel, colour))
    result = replace(base, panels=tuple(panels), **swaps)
    if result != tokens:
        result = replace(result, name=f"{tokens.name}+custom")
    return Customised(result, tuple(notices), tuple(drawn))


def panel_colour(tokens: ThemeTokens, slot: Slot) -> str:
    """The colour ``slot`` is drawn in with ``tokens`` (customised or not)."""
    token, panel = _BASES[slot][0]
    if panel is not None:
        return tokens.panel(panel) or getattr(tokens, token)
    return str(getattr(tokens, token))

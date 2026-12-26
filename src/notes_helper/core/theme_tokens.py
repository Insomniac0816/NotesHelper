"""Theme colour tokens, free of Qt (task 7.4: ``ui/theme/qss.py`` builds the QSS from them).

Every colour the UI uses is a token here; the QSS is built from these values so a
Light (and System) theme only needs another ``ThemeTokens`` instance.
Dark values are sampled from the mockups in ``docs/design/``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, fields

_HEX_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")

# Task 9.12: the parts of a bar, in this order. The note colours are made for text, and in Light
# they are too close to each other side by side. These stay apart also for colour-blind eyes,
# in this order only, and on the card colour of every style; so a style has no set of its own.
CHART_DARK = ("#338ced", "#e76624", "#00a888", "#d28e05", "#e24d8b", "#0aac23", "#9887ef")
CHART_LIGHT = ("#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2")


@dataclass(frozen=True, slots=True)
class ThemeTokens:
    """Named colours for one theme. Colour values are ``#rrggbb`` strings."""

    name: str
    window_bg: str  # app background behind panels
    surface: str  # side rail, panels, cards
    surface_sunken: str  # blocks and inputs sitting inside a panel
    surface_raised: str  # chips, icon buttons
    border: str
    toolbar_bg: str  # edit bar: tinted so it reads as controls, not as part of the note
    toolbar_border: str  # edit bar outline
    text: str
    text_muted: str
    accent: str  # primary button, selection, block titles
    on_accent: str  # text drawn on top of ``accent``
    accent_soft: str  # selected nav item / sidebar entry background
    danger: str
    match_bg: str  # behind every search match on the page
    match_current_bg: str  # behind the match Enter went to
    on_match_current: str  # text drawn on top of ``match_current_bg``
    changed_mark: str  # edit mode: the bar beside a node that differs from the saved note
    note_white: str  # node text colours from the toolbar: neutral, legible on the page
    note_blue: str
    note_green: str
    note_yellow: str
    note_red: str
    # Behind highlighted text (task 6.16), named as the highlight's format: soft enough
    # that ``text`` stays readable, apart from ``accent_soft`` (selection) and ``match_bg``.
    highlight_yellow: str
    highlight_green: str
    highlight_blue: str
    highlight_pink: str
    highlight_orange: str
    # Study mode (task 6.17): behind a revealed blank answered right, or wrong.
    study_right: str
    study_wrong: str
    scrim: str  # dims the window behind a pop-up
    scrim_opacity: float  # 0..1, how strongly ``scrim`` covers the window
    # Task 7.9: the student's panel colours (Settings > Customise), as (panel, #rrggbb)
    # pairs already mixed over the style: "rail", "sidebar", "page", "pdf" and "pdf_area" (the
    # PDF pane's page strip). Empty: every panel in the style's own colour.
    panels: tuple[tuple[str, str], ...] = ()

    def __post_init__(self) -> None:
        for name in _colour_names(self):
            value = getattr(self, name)
            if not _HEX_COLOUR.match(value):
                raise ValueError(f"Token {name!r} must be #rrggbb, got {value!r}")
        for panel, value in self.panels:
            if not _HEX_COLOUR.match(value):
                raise ValueError(f"Panel {panel!r} must be #rrggbb, got {value!r}")
        if not 0.0 <= self.scrim_opacity <= 1.0:
            raise ValueError(f"scrim_opacity must be between 0 and 1, got {self.scrim_opacity}")

    @property
    def chart_colours(self) -> tuple[str, ...]:
        """The colours of a chart's parts, to use from the first on. What has none left is
        ``text_muted``."""
        light = _brightness(self.surface) > _brightness(self.text)
        return CHART_LIGHT if light else CHART_DARK

    def panel(self, name: str) -> str | None:
        """The student's colour for panel ``name`` (see ``panels``), or None."""
        return dict(self.panels).get(name)

    def colours(self) -> dict[str, str]:
        """Return every colour token as ``{token_name: value}``."""
        return {name: getattr(self, name) for name in _colour_names(self)}


def _brightness(colour: str) -> int:
    return sum(int(colour[i : i + 2], 16) for i in (1, 3, 5))


def _colour_names(tokens: ThemeTokens) -> list[str]:
    return [f.name for f in fields(tokens) if f.name not in _NOT_COLOURS]


_NOT_COLOURS = frozenset({"name", "scrim_opacity", "panels"})


DARK = ThemeTokens(
    name="dark",
    window_bg="#131618",
    surface="#1e2328",
    surface_sunken="#131618",
    surface_raised="#2a3038",
    border="#39414d",
    toolbar_bg="#1b2633",
    toolbar_border="#3d5a80",
    text="#e8eaed",
    text_muted="#bac1cb",
    accent="#a8c7fa",
    on_accent="#102642",
    accent_soft="#1f3043",
    danger="#f87171",
    match_bg="#4a3f1c",
    match_current_bg="#f5c451",
    on_match_current="#1b1f24",
    changed_mark="#7fd1ae",
    note_white="#e8eaed",
    note_blue="#7aa7f7",
    note_green="#6ee0b0",
    note_yellow="#fcc45a",
    note_red="#f87171",
    highlight_yellow="#6b5a12",
    highlight_green="#2b6440",
    highlight_blue="#1d5577",
    highlight_pink="#6a2a52",
    highlight_orange="#74401a",
    study_right="#1f6b45",
    study_wrong="#7a2a2a",
    scrim="#000000",
    scrim_opacity=0.5,
)

# A first Light theme, so pop-ups and screens can be checked in both. Task 5.2 adds the
# setting that switches between them.
LIGHT = ThemeTokens(
    name="light",
    window_bg="#f6f7f9",
    surface="#ffffff",
    surface_sunken="#eef0f3",
    surface_raised="#e3e7ec",
    border="#c9cfd8",
    toolbar_bg="#edf2fb",
    toolbar_border="#9fb6dc",
    text="#1b1f24",
    text_muted="#5a6470",
    accent="#2f5fb3",
    on_accent="#ffffff",
    accent_soft="#dbe6f8",
    danger="#c62828",
    match_bg="#fff0b3",
    match_current_bg="#f5b700",
    on_match_current="#1b1f24",
    changed_mark="#2e8b62",
    note_white="#3c4450",
    note_blue="#1f5fd1",
    note_green="#1a7a50",
    note_yellow="#865c00",
    note_red="#c62828",
    highlight_yellow="#ffe45c",
    highlight_green="#b7ecc6",
    highlight_blue="#a9d1ff",
    highlight_pink="#ffb3da",
    highlight_orange="#ffcf99",
    study_right="#a8e6bf",
    study_wrong="#ffc2c2",
    scrim="#0b0e12",
    scrim_opacity=0.35,
)

THEMES: dict[str, ThemeTokens] = {DARK.name: DARK, LIGHT.name: LIGHT}

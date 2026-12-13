"""Theme colour tokens.

Every colour the UI uses is a token here; the QSS is built from these values so a
Light (and System) theme only needs another ``ThemeTokens`` instance.
Dark values are sampled from the mockups in ``docs/design/``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, fields

_HEX_COLOUR = re.compile(r"^#[0-9a-fA-F]{6}$")


@dataclass(frozen=True, slots=True)
class ThemeTokens:
    """Named colours for one theme. All values are ``#rrggbb`` strings."""

    name: str
    window_bg: str  # app background behind panels
    surface: str  # side rail, panels, cards
    surface_sunken: str  # blocks and inputs sitting inside a panel
    surface_raised: str  # chips, icon buttons
    border: str
    text: str
    text_muted: str
    accent: str  # primary button, selection, block titles
    on_accent: str  # text drawn on top of ``accent``
    accent_soft: str  # selected nav item / sidebar entry background
    danger: str

    def __post_init__(self) -> None:
        for field in fields(self):
            if field.name == "name":
                continue
            value = getattr(self, field.name)
            if not _HEX_COLOUR.match(value):
                raise ValueError(f"Token {field.name!r} must be #rrggbb, got {value!r}")

    def colours(self) -> dict[str, str]:
        """Return every colour token as ``{token_name: value}``."""
        return {f.name: getattr(self, f.name) for f in fields(self) if f.name != "name"}


DARK = ThemeTokens(
    name="dark",
    window_bg="#131618",
    surface="#1e2328",
    surface_sunken="#131618",
    surface_raised="#2a3038",
    border="#39414d",
    text="#e8eaed",
    text_muted="#bac1cb",
    accent="#a8c7fa",
    on_accent="#102642",
    accent_soft="#1f3043",
    danger="#f87171",
)

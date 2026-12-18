"""Styles and accents (task 7.6), free of Qt.

A style is a family of two ``ThemeTokens`` sets, a light and a dark one: the Theme setting
(Light / Dark / System) picks the version, the Style setting the family. An accent swaps
only the accent tokens (``ACCENT_TOKENS``) of whichever style is in use; ``AccentName.OWN``
keeps the style's own.

Every set was mapped by hand from its scheme's palette, by role: surfaces, text, accent,
note colours, highlights and search matches. Where a scheme's colour was not readable
enough for its role (``tests/test_theme_styles.py`` checks the contrast of every style,
version and accent), it was darkened or lightened by hand and the comment says so.

True black (for OLED screens) swaps the surfaces of a dark version for ``TrueBlack``: the
note page, sidebar and cards (``surface``) become ``#000000``; the window behind them, the
blocks inside them and the raised chips stay a little lighter, and borders a little
stronger, so cards and pop-ups still show. Tuned by hand per style. Light is unchanged.

Notes store text and highlight colours by name (``note_blue``, ``highlight_yellow``), so a
style recolours every note without a migration.

Task 7.19 adds imported styles (``core.theme_import`` reads the files): they sit in a
registry next to ``STYLES`` (``set_imported_styles``), named ``imported-<slug>``, and
``style_of`` and ``resolve`` find them too. ``make_readable`` moves the colours of a set
that fails the contrast check by the smallest step that passes.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, fields, replace
from enum import StrEnum
from functools import cache
from typing import Any, Final

from notes_helper.core.marks import HIGHLIGHTS
from notes_helper.core.theme_tokens import DARK, LIGHT, ThemeTokens


class StyleName(StrEnum):
    DEFAULT = "default"
    PAPERMINT = "papermint"
    SAKURA = "sakura"
    KANAGAWA = "kanagawa"
    TOKYO_NIGHT = "tokyo_night"
    CATPPUCCIN = "catppuccin"
    TERMINAL = "terminal"
    HIGH_CONTRAST = "high_contrast"


class AccentName(StrEnum):
    OWN = "own"  # the style's own accent
    BLUE = "blue"
    LAVENDER = "lavender"
    MAUVE = "mauve"
    PINK = "pink"
    RED = "red"
    PEACH = "peach"
    YELLOW = "yellow"
    GREEN = "green"
    TEAL = "teal"


@dataclass(frozen=True, slots=True)
class AccentTokens:
    """The tokens an accent changes: the accent itself and the edit bar's tints."""

    accent: str
    on_accent: str
    accent_soft: str
    toolbar_bg: str
    toolbar_border: str


ACCENT_TOKENS: Final = tuple(f.name for f in fields(AccentTokens))


@dataclass(frozen=True, slots=True)
class TrueBlack:
    """The surfaces of a dark version with True black on; ``surface`` is ``#000000``."""

    window_bg: str
    surface_sunken: str
    surface_raised: str
    border: str


TRUE_BLACK_SURFACE: Final = "#000000"


@dataclass(frozen=True, slots=True)
class Credit:
    """An open-source colour scheme a style or the accents are based on."""

    scheme: str
    versions: str  # which of its versions are used
    licence: str  # SPDX id
    copyright: str  # as written in its licence file
    url: str


@dataclass(frozen=True, slots=True)
class Source:
    """Where an imported style came from (task 7.19), shown on its tile."""

    file_name: str
    author: str = ""
    licence: str = ""

    def credit_line(self) -> str:
        parts = [f"From {self.file_name}"]
        if self.author:
            parts.append(f"by {self.author}")
        if self.licence:
            parts.append(self.licence)
        return " · ".join(parts)


@dataclass(frozen=True, slots=True)
class Style:
    name: str  # a ``StyleName``, or ``imported-<slug>`` for an imported style
    label: str
    description: str
    light: ThemeTokens
    dark: ThemeTokens
    accent_light: str  # the name of the style's own accent, per version
    accent_dark: str
    true_black: TrueBlack
    credit: Credit | None = None  # None: ours
    source: Source | None = None  # task 7.19: an imported style's file

    @property
    def imported(self) -> bool:
        return self.source is not None

    def tokens(self, *, light: bool) -> ThemeTokens:
        return self.light if light else self.dark

    def accent_label(self, *, light: bool) -> str:
        return self.accent_light if light else self.accent_dark


@dataclass(frozen=True, slots=True)
class Accent:
    name: AccentName
    label: str
    light: AccentTokens
    dark: AccentTokens

    def tokens(self, *, light: bool) -> AccentTokens:
        return self.light if light else self.dark


ROSE_PINE: Final = Credit(
    "Rosé Pine", "Main and Dawn", "MIT", "Copyright (c) mvllow",
    "https://github.com/rose-pine/rose-pine-palette",
)  # fmt: skip
KANAGAWA: Final = Credit(
    "Kanagawa", "Wave and Lotus", "MIT", "Copyright (c) 2021 Tommaso Laurenzi",
    "https://github.com/rebelot/kanagawa.nvim",
)  # fmt: skip
TOKYO_NIGHT: Final = Credit(
    "Tokyo Night", "Tokyo Night and Tokyo Night Light (the VS Code theme)", "MIT",
    "Copyright (c) 2018-present Enkia", "https://github.com/tokyo-night/tokyo-night-vscode-theme",
)  # fmt: skip
CATPPUCCIN: Final = Credit(
    "Catppuccin", "Mocha and Latte, and the named accents", "MIT",
    "Copyright (c) 2021 Catppuccin", "https://github.com/catppuccin/palette",
)  # fmt: skip
FLEXOKI: Final = Credit(
    "Flexoki", "Dark and Light", "MIT", "Copyright (c) 2023 Steph Ango",
    "https://github.com/kepano/flexoki",
)  # fmt: skip

# Every scheme used, for Settings > About and the installer's notices.
CREDITS: Final = (ROSE_PINE, KANAGAWA, TOKYO_NIGHT, CATPPUCCIN, FLEXOKI)


# Papermint (ours): paper and mint. Dark: deep green-grey with a mint accent; Light: mint
# #E3F5E1 behind paper-white cards, with a deep forest green accent.
PAPERMINT_DARK: Final = ThemeTokens(
    name="papermint-dark",
    window_bg="#0f1714",
    surface="#17221e",
    surface_sunken="#0f1714",
    surface_raised="#22302a",
    border="#2f4139",
    toolbar_bg="#14291f",
    toolbar_border="#2f6650",
    text="#e4efe9",
    text_muted="#a9bdb3",
    accent="#8ce0c0",
    on_accent="#0b2a1f",
    accent_soft="#1c3a30",
    danger="#f87171",
    match_bg="#4a3f1c",
    match_current_bg="#f5c451",
    on_match_current="#1b1f24",
    changed_mark="#a3d977",
    note_white="#e4efe9",
    note_blue="#7fb2f0",
    note_green="#74dba6",
    note_yellow="#f2c661",
    note_red="#f58a8a",
    highlight_yellow="#615316",
    highlight_green="#2f6b47",
    highlight_blue="#1d4f6e",
    highlight_pink="#5e2a4c",
    highlight_orange="#6b3d1c",
    study_right="#1f6b45",
    study_wrong="#7a2a2a",
    scrim="#000000",
    scrim_opacity=0.5,
)
PAPERMINT_LIGHT: Final = ThemeTokens(
    name="papermint-light",
    window_bg="#e3f5e1",
    surface="#f7fcf6",
    surface_sunken="#eaf6e8",
    surface_raised="#d6edd4",
    border="#b5d6b3",
    toolbar_bg="#dcefdc",
    toolbar_border="#8fc28f",
    text="#17241e",
    text_muted="#4a6152",
    accent="#1e7b1e",
    on_accent="#ffffff",
    accent_soft="#def3de",
    danger="#c62828",
    match_bg="#fff0b3",
    match_current_bg="#f5b700",
    on_match_current="#1b1f24",
    changed_mark="#3d9970",
    note_white="#3c4450",
    note_blue="#1f5fd1",
    note_green="#1f7a4c",
    note_yellow="#8a5f00",
    note_red="#c62828",
    highlight_yellow="#ffe45c",
    highlight_green="#a6e3a1",
    highlight_blue="#a9d1ff",
    highlight_pink="#ffb3da",
    highlight_orange="#ffcf99",
    study_right="#a8e6bf",
    study_wrong="#ffc2c2",
    scrim="#0b0e12",
    scrim_opacity=0.35,
)

# Sakura: Rosé Pine Main (dark) and Dawn (light). Rosé Pine has no green: note_green is ours.
SAKURA_DARK: Final = ThemeTokens(
    name="sakura-dark",
    window_bg="#191724",  # base
    surface="#1f1d2e",  # surface
    surface_sunken="#191724",
    surface_raised="#26233a",  # overlay
    border="#403d52",  # highlight med
    toolbar_bg="#2b2233",
    toolbar_border="#6e5a73",
    text="#e0def4",  # text
    text_muted="#a19db9",  # subtle, lightened to read over a wallpaper
    accent="#ebbcba",  # rose
    on_accent="#191724",
    accent_soft="#3a2e3f",
    danger="#eb6f92",  # love
    match_bg="#4f4224",
    match_current_bg="#f6c177",  # gold
    on_match_current="#191724",
    changed_mark="#9ccfd8",  # foam
    note_white="#e0def4",
    note_blue="#9ccfd8",  # foam
    note_green="#95cfa3",
    note_yellow="#f6c177",  # gold
    note_red="#eb6f92",  # love
    highlight_yellow="#5e4a24",
    highlight_green="#2c6b4f",
    highlight_blue="#234f78",
    highlight_pink="#702a55",
    highlight_orange="#63391f",
    study_right="#2c5a45",
    study_wrong="#6a2a3a",
    scrim="#000000",
    scrim_opacity=0.5,
)
SAKURA_LIGHT: Final = ThemeTokens(
    name="sakura-light",
    window_bg="#faf4ed",  # base
    surface="#fffaf3",  # surface
    surface_sunken="#f4ede8",
    surface_raised="#f2e9e1",  # overlay
    border="#d4cdca",  # highlight med
    toolbar_bg="#f6e6e2",
    toolbar_border="#d9a8a3",
    text="#464261",  # text
    text_muted="#625e7d",  # subtle, darkened to read on the overlay
    accent="#a2525a",  # rose, deepened to read as text and under white
    on_accent="#ffffff",
    accent_soft="#f8eae7",
    danger="#a83a5a",  # love, deepened
    match_bg="#f8e3bd",
    match_current_bg="#ea9d34",  # gold
    on_match_current="#26233a",
    changed_mark="#286983",  # pine
    note_white="#464261",
    note_blue="#286983",  # pine
    note_green="#37703f",
    note_yellow="#8a5a10",  # gold, deepened
    note_red="#a83a5a",  # love, deepened
    highlight_yellow="#f6d796",
    highlight_green="#b5dcbb",
    highlight_blue="#a9cfe0",
    highlight_pink="#f0aabd",
    highlight_orange="#f6cfb5",
    study_right="#cbe5cf",
    study_wrong="#f3c9d2",
    scrim="#26233a",
    scrim_opacity=0.35,
)

# Kanagawa: Wave (dark) and Lotus (light).
KANAGAWA_DARK: Final = ThemeTokens(
    name="kanagawa-dark",
    window_bg="#16161d",  # sumiInk0
    surface="#1f1f28",  # sumiInk3
    surface_sunken="#16161d",
    surface_raised="#2a2a37",  # sumiInk4
    border="#3a3a4c",  # sumiInk5
    toolbar_bg="#223249",  # waveBlue1
    toolbar_border="#2d4f67",  # waveBlue2
    text="#dcd7ba",  # fujiWhite
    text_muted="#a6a69c",  # dragonGray
    accent="#7e9cd8",  # crystalBlue
    on_accent="#16161d",
    accent_soft="#223049",
    danger="#e46876",  # waveRed
    match_bg="#49443c",  # winterYellow
    match_current_bg="#e6c384",  # carpYellow
    on_match_current="#16161d",
    changed_mark="#98bb6c",  # springGreen
    note_white="#dcd7ba",
    note_blue="#7fb4ca",  # springBlue
    note_green="#98bb6c",  # springGreen
    note_yellow="#e6c384",  # carpYellow
    note_red="#e46876",  # waveRed
    highlight_yellow="#5c5230",
    highlight_green="#2c6232",
    highlight_blue="#1f5a78",
    highlight_pink="#6e2f52",
    highlight_orange="#6a4024",
    study_right="#2f5a2f",
    study_wrong="#6a2a30",
    scrim="#000000",
    scrim_opacity=0.5,
)
KANAGAWA_LIGHT: Final = ThemeTokens(
    name="kanagawa-light",
    window_bg="#e5ddb0",  # lotusWhite2
    surface="#f2ecbc",  # lotusWhite3
    surface_sunken="#ece4b5",
    surface_raised="#dcd5ac",  # lotusWhite1
    border="#c9c09a",
    toolbar_bg="#d8e2e0",
    toolbar_border="#9fb5c9",  # lotusBlue3
    text="#3a3a48",  # lotusInk1, darkened to read on the yellowed paper
    text_muted="#5a574b",  # lotusGray2, darkened
    accent="#43608f",  # lotusBlue4, deepened a little
    on_accent="#f2ecbc",
    accent_soft="#d3dcd2",
    danger="#b0303f",  # lotusRed, deepened
    match_bg="#f9d791",  # lotusYellow4
    match_current_bg="#de9800",  # lotusYellow3
    on_match_current="#1f1f28",
    changed_mark="#6f894e",  # lotusGreen
    note_white="#545464",  # lotusInk1
    note_blue="#43608f",
    note_green="#4f6a30",  # lotusGreen, deepened
    note_yellow="#6e5a20",  # lotusYellow2, deepened
    note_red="#b0303f",
    highlight_yellow="#f9d791",
    highlight_green="#b7d0ae",  # lotusGreen3
    highlight_blue="#a9c6e0",
    highlight_pink="#e8b5c4",
    highlight_orange="#f2c08a",
    study_right="#b7d0ae",
    study_wrong="#d9a594",  # lotusRed4
    scrim="#1f1f28",
    scrim_opacity=0.35,
)

# Tokyo Night: the VS Code theme's Tokyo Night (dark) and Tokyo Night Light.
TOKYO_NIGHT_DARK: Final = ThemeTokens(
    name="tokyo_night-dark",
    window_bg="#16161e",
    surface="#1a1b26",  # editor background (Night)
    surface_sunken="#16161e",
    surface_raised="#24283b",  # editor background (Storm)
    border="#414868",  # terminal black
    toolbar_bg="#1f2335",
    toolbar_border="#3b4a78",
    text="#c0caf5",  # variables
    text_muted="#9aa5ce",  # markdown text
    accent="#7aa2f7",  # function names
    on_accent="#16161e",
    accent_soft="#283457",
    danger="#f7768e",
    match_bg="#4b3d1f",
    match_current_bg="#e0af68",
    on_match_current="#16161e",
    changed_mark="#73daca",
    note_white="#c0caf5",
    note_blue="#7aa2f7",
    note_green="#9ece6a",
    note_yellow="#e0af68",
    note_red="#f7768e",
    highlight_yellow="#5a4a1f",
    highlight_green="#2c5c2e",
    highlight_blue="#1f4f7a",
    highlight_pink="#5a2d4f",
    highlight_orange="#633a22",
    study_right="#2a5a3a",
    study_wrong="#6a2a38",
    scrim="#000000",
    scrim_opacity=0.5,
)
TOKYO_NIGHT_LIGHT: Final = ThemeTokens(
    name="tokyo_night-light",
    window_bg="#d8d9e0",
    surface="#e6e7ed",  # editor background
    surface_sunken="#dfe0e7",
    surface_raised="#cfd1da",
    border="#b8bbc8",
    toolbar_bg="#dbe2f2",
    toolbar_border="#9aaedb",
    text="#343b58",  # editor foreground
    text_muted="#4f5468",  # between markdown text and comments
    accent="#2959aa",  # function names
    on_accent="#ffffff",
    accent_soft="#c9d3ea",
    danger="#8c4351",
    match_bg="#f2e3b8",
    match_current_bg="#e0af68",
    on_match_current="#343b58",
    changed_mark="#33635c",
    note_white="#343b58",
    note_blue="#2959aa",
    note_green="#385f0d",
    note_yellow="#7a5010",  # 8f5e15, deepened
    note_red="#8c4351",
    highlight_yellow="#f2dc8f",
    highlight_green="#c4e0b0",
    highlight_blue="#98bdf0",
    highlight_pink="#eeaacb",
    highlight_orange="#f5cfa8",
    study_right="#b9e0c4",
    study_wrong="#f0c0c4",
    scrim="#16161e",
    scrim_opacity=0.35,
)

# Catppuccin: Mocha (dark) and Latte (light).
CATPPUCCIN_DARK: Final = ThemeTokens(
    name="catppuccin-dark",
    window_bg="#11111b",  # crust
    surface="#1e1e2e",  # base
    surface_sunken="#181825",  # mantle
    surface_raised="#313244",  # surface0
    border="#45475a",  # surface1
    toolbar_bg="#24243a",
    toolbar_border="#585b70",  # surface2
    text="#cdd6f4",  # text
    text_muted="#a6adc8",  # subtext0
    accent="#cba6f7",  # mauve
    on_accent="#11111b",
    accent_soft="#3a3150",
    danger="#f38ba8",  # red
    match_bg="#4f4530",
    match_current_bg="#f9e2af",  # yellow
    on_match_current="#11111b",
    changed_mark="#94e2d5",  # teal
    note_white="#cdd6f4",
    note_blue="#89b4fa",
    note_green="#a6e3a1",
    note_yellow="#f9e2af",
    note_red="#f38ba8",
    highlight_yellow="#5a4f2a",
    highlight_green="#2f5a36",
    highlight_blue="#26466e",
    highlight_pink="#70305f",
    highlight_orange="#66402a",
    study_right="#2f5a3a",
    study_wrong="#6a2f3e",
    scrim="#000000",
    scrim_opacity=0.5,
)
CATPPUCCIN_LIGHT: Final = ThemeTokens(
    name="catppuccin-light",
    window_bg="#dce0e8",  # crust
    surface="#eff1f5",  # base
    surface_sunken="#e6e9ef",  # mantle
    surface_raised="#ccd0da",  # surface0
    border="#bcc0cc",  # surface1
    toolbar_bg="#e4e0f2",
    toolbar_border="#b8a6e6",
    text="#3c3f58",  # text, darkened to read on crust
    text_muted="#4f5268",  # subtext1, darkened
    accent="#8839ef",  # mauve
    on_accent="#ffffff",
    accent_soft="#efe7fb",
    danger="#d20f39",  # red
    match_bg="#f7e3b5",
    match_current_bg="#df8e1d",  # yellow
    on_match_current="#1e1e2e",
    changed_mark="#179299",  # teal
    note_white="#4c4f69",
    note_blue="#1a56d6",  # blue, deepened
    note_green="#286e1a",  # green, deepened
    note_yellow="#8a5a00",  # yellow, deepened
    note_red="#c00d34",  # red, deepened
    highlight_yellow="#f9dc98",
    highlight_green="#c5e8bd",
    highlight_blue="#a8c8fa",
    highlight_pink="#f5a8dc",
    highlight_orange="#fbd2b5",
    study_right="#c5e8bd",
    study_wrong="#f5c2c7",
    scrim="#11111b",
    scrim_opacity=0.35,
)

# Terminal: Flexoki Dark (the 400 accents) and Light (the 600 accents).
TERMINAL_DARK: Final = ThemeTokens(
    name="terminal-dark",
    window_bg="#100f0f",  # black
    surface="#1c1b1a",  # base-950
    surface_sunken="#100f0f",
    surface_raised="#282726",  # base-900
    border="#403e3c",  # base-800
    toolbar_bg="#101f1d",  # cyan-950
    toolbar_border="#143f3c",  # cyan-850
    text="#cecdc3",  # base-200
    text_muted="#9f9d96",  # base-400
    accent="#3aa99f",  # cyan-400
    on_accent="#100f0f",
    accent_soft="#122f2c",  # cyan-900
    danger="#e0645a",  # red-400, lightened
    match_bg="#3a2d04",  # yellow-900
    match_current_bg="#d0a215",  # yellow-400
    on_match_current="#100f0f",
    changed_mark="#879a39",  # green-400
    note_white="#cecdc3",
    note_blue="#5a96cc",  # blue-400, lightened
    note_green="#879a39",  # green-400
    note_yellow="#d0a215",  # yellow-400
    note_red="#e0645a",  # red-400, lightened
    # The 850 shades, brightened by hand so a selected row still shows over them.
    highlight_yellow="#503d02",  # yellow-850
    highlight_green="#3d4f0a",
    highlight_blue="#133d6b",
    highlight_pink="#63204a",
    highlight_orange="#6b300d",
    study_right="#2f4a1a",
    study_wrong="#551b18",  # red-850
    scrim="#000000",
    scrim_opacity=0.5,
)
TERMINAL_LIGHT: Final = ThemeTokens(
    name="terminal-light",
    window_bg="#f2f0e5",  # base-50
    surface="#fffcf0",  # paper
    surface_sunken="#f2f0e5",
    surface_raised="#e6e4d9",  # base-100
    border="#cecdc3",  # base-200
    toolbar_bg="#e1efe9",
    toolbar_border="#87d3c3",  # cyan-200
    text="#100f0f",  # black
    text_muted="#575653",  # base-700
    accent="#1c6c66",  # cyan-600, deepened
    on_accent="#fffcf0",
    accent_soft="#d5eee4",
    danger="#af3029",  # red-600
    match_bg="#f6e2a0",  # yellow-100
    match_current_bg="#d0a215",  # yellow-400
    on_match_current="#100f0f",
    changed_mark="#66800b",  # green-600
    note_white="#403e3c",  # base-800
    note_blue="#205ea6",  # blue-600
    note_green="#55700a",  # green-600, deepened
    note_yellow="#7a6000",  # yellow-600, deepened
    note_red="#af3029",  # red-600
    highlight_yellow="#f1d67e",  # yellow-150
    highlight_green="#dde2b2",  # green-100
    highlight_blue="#a8cbe6",  # blue-100, deepened
    highlight_pink="#f9b0c8",  # magenta-150, deepened
    highlight_orange="#fed3af",  # orange-100
    study_right="#dde2b2",
    study_wrong="#ffcabb",  # red-100
    scrim="#100f0f",
    scrim_opacity=0.35,
)

# High contrast (ours): strong edges and pure colours. Chosen by hand only: the app does
# not follow the computer's high-contrast setting on its own.
HIGH_CONTRAST_DARK: Final = ThemeTokens(
    name="high_contrast-dark",
    window_bg="#000000",
    surface="#0a0a0a",
    surface_sunken="#000000",
    surface_raised="#1f1f1f",
    border="#c0c0c0",
    toolbar_bg="#001a33",
    toolbar_border="#4da3ff",
    text="#ffffff",
    text_muted="#e0e0e0",
    accent="#ffd400",
    on_accent="#000000",
    accent_soft="#20204a",
    danger="#ff6b6b",
    match_bg="#00465c",
    match_current_bg="#00e5ff",
    on_match_current="#000000",
    changed_mark="#00ff7f",
    note_white="#ffffff",
    note_blue="#6cb6ff",
    note_green="#4dff88",
    note_yellow="#ffe14d",
    note_red="#ff7070",
    highlight_yellow="#5c4b00",
    highlight_green="#00512a",
    highlight_blue="#003f7a",
    highlight_pink="#6b0047",
    highlight_orange="#6b3500",
    study_right="#00512a",
    study_wrong="#7a0000",
    scrim="#000000",
    scrim_opacity=0.6,
)
HIGH_CONTRAST_LIGHT: Final = ThemeTokens(
    name="high_contrast-light",
    window_bg="#ffffff",
    surface="#ffffff",
    surface_sunken="#f0f0f0",
    surface_raised="#e0e0e0",
    border="#1a1a1a",
    toolbar_bg="#e6efff",
    toolbar_border="#0037a8",
    text="#000000",
    text_muted="#262626",
    accent="#0037a8",
    on_accent="#ffffff",
    accent_soft="#d6e0ff",
    danger="#a30000",
    match_bg="#ffd966",
    match_current_bg="#ff9900",
    on_match_current="#000000",
    changed_mark="#006b2e",
    note_white="#1a1a1a",
    note_blue="#0037a8",
    note_green="#006b2e",
    note_yellow="#6b4e00",
    note_red="#a30000",
    highlight_yellow="#ffff00",
    highlight_green="#9dffb0",
    highlight_blue="#8cc4ff",
    highlight_pink="#ffb3e6",
    highlight_orange="#ffc680",
    study_right="#9dffb0",
    study_wrong="#ffb3b3",
    scrim="#000000",
    scrim_opacity=0.45,
)

STYLES: Final[dict[StyleName, Style]] = {
    StyleName(style.name): style
    for style in (
        Style(
            StyleName.DEFAULT, "Default", "The Notes Helper look: cool greys and a blue accent.",
            LIGHT, DARK, "Blue", "Blue",
            TrueBlack("#0b0d0f", "#0e1114", "#1c2026", "#2e343c"),
        ),
        Style(
            StyleName.PAPERMINT, "Papermint", "Fresh paper and mint green, calm on the eyes.",
            PAPERMINT_LIGHT, PAPERMINT_DARK, "Forest green", "Mint",
            TrueBlack("#08100c", "#0b1410", "#18241f", "#263830"),
        ),
        Style(
            StyleName.SAKURA, "Sakura", "Soft rose and muted violet.",
            SAKURA_LIGHT, SAKURA_DARK, "Rose", "Rose",
            TrueBlack("#0c0b12", "#100e17", "#1e1b2b", "#34314a"), ROSE_PINE,
        ),
        Style(
            StyleName.KANAGAWA, "Kanagawa", "Ink, faded paper and wave blues.",
            KANAGAWA_LIGHT, KANAGAWA_DARK, "Lotus blue", "Crystal blue",
            TrueBlack("#0b0b10", "#0f0f15", "#1f1f28", "#2e2e3c"), KANAGAWA,
        ),
        Style(
            StyleName.TOKYO_NIGHT, "Tokyo Night", "Deep navy with bright city blues.",
            TOKYO_NIGHT_LIGHT, TOKYO_NIGHT_DARK, "Blue", "Blue",
            TrueBlack("#0b0b11", "#0e0f17", "#1a1b26", "#33395a"), TOKYO_NIGHT,
        ),
        Style(
            StyleName.CATPPUCCIN, "Catppuccin", "Soft pastels on a deep blue-grey.",
            CATPPUCCIN_LIGHT, CATPPUCCIN_DARK, "Mauve", "Mauve",
            TrueBlack("#0a0a12", "#0e0e17", "#1e1e2e", "#3a3c4e"), CATPPUCCIN,
        ),
        Style(
            StyleName.TERMINAL, "Terminal", "Warm inky tones with a cyan accent, low glare.",
            TERMINAL_LIGHT, TERMINAL_DARK, "Cyan", "Cyan",
            TrueBlack("#0b0a0a", "#100f0f", "#1c1b1a", "#343331"), FLEXOKI,
        ),
        Style(
            StyleName.HIGH_CONTRAST, "High contrast",
            "Strong edges and pure colours, for low vision.",
            HIGH_CONTRAST_LIGHT, HIGH_CONTRAST_DARK, "Blue", "Yellow",
            TrueBlack("#0f0f0f", "#0a0a0a", "#1f1f1f", "#c0c0c0"),
        ),
    )
}  # fmt: skip


def _accent(name: AccentName, label: str, light: tuple[str, ...], dark: tuple[str, ...]) -> Accent:
    return Accent(name, label, AccentTokens(*light), AccentTokens(*dark))


# The named accents, from Catppuccin: Mocha's for dark as they are; Latte's for light,
# deepened by hand so they read as text and under white on every light style.
# Each: accent, on_accent, accent_soft, toolbar_bg, toolbar_border.
ACCENTS: Final[dict[AccentName, Accent]] = {
    accent.name: accent
    for accent in (
        _accent(
            AccentName.BLUE, "Blue",
            ("#1a56c4", "#ffffff", "#e3ebfb", "#e6edfb", "#9fb6dc"),
            ("#89b4fa", "#11111b", "#1f2a40", "#1b2433", "#3d5a80"),
        ),
        _accent(
            AccentName.LAVENDER, "Lavender",
            ("#4652c8", "#ffffff", "#e7e9fb", "#e8eafb", "#a9b0e6"),
            ("#b4befe", "#11111b", "#252840", "#1e2235", "#4d5590"),
        ),
        _accent(
            AccentName.MAUVE, "Mauve",
            ("#7a2fd6", "#ffffff", "#f0e7fb", "#f0e8fb", "#c2a6ea"),
            ("#cba6f7", "#11111b", "#2b2440", "#221d33", "#5e4a85"),
        ),
        _accent(
            AccentName.PINK, "Pink",
            ("#a3307f", "#ffffff", "#f9e9f3", "#f9e8f3", "#dba6cb"),
            ("#f5c2e7", "#11111b", "#35263a", "#2a1f2c", "#7a5574"),
        ),
        _accent(
            AccentName.RED, "Red",
            ("#b00d32", "#ffffff", "#fae6ea", "#fae7ea", "#e0a3ae"),
            ("#f38ba8", "#11111b", "#38222c", "#2c1d24", "#80455a"),
        ),
        _accent(
            AccentName.PEACH, "Peach",
            ("#a34400", "#ffffff", "#fcece0", "#fbebe0", "#e6b28f"),
            ("#fab387", "#11111b", "#36281c", "#2b2119", "#80583d"),
        ),
        _accent(
            AccentName.YELLOW, "Yellow",
            ("#805300", "#ffffff", "#f8f0da", "#f8f0dc", "#d9bf80"),
            ("#f9e2af", "#11111b", "#322d20", "#29261b", "#7a6a42"),
        ),
        _accent(
            AccentName.GREEN, "Green",
            ("#2a731e", "#ffffff", "#e5f3e0", "#e6f3e2", "#9ccc92"),
            ("#a6e3a1", "#11111b", "#1e3326", "#1c2a1e", "#4a7a4a"),
        ),
        _accent(
            AccentName.TEAL, "Teal",
            ("#0b6e73", "#ffffff", "#def2f2", "#e2f2f2", "#8fcccc"),
            ("#94e2d5", "#11111b", "#1b3331", "#1a2a28", "#417a70"),
        ),
    )
}  # fmt: skip


# Task 7.19: imported styles, by name, in the order they were imported.
IMPORTED_NAME: Final = re.compile(r"imported-[a-z0-9]+(?:-[a-z0-9]+)*")
_imported: dict[str, Style] = {}


def set_imported_styles(styles: Iterable[Style]) -> None:
    """Make ``styles`` the imported styles that ``style_of`` and ``resolve`` know."""
    _imported.clear()
    for style in styles:
        _imported[style.name] = style


def imported_styles() -> tuple[Style, ...]:
    return tuple(_imported.values())


def all_styles() -> tuple[Style, ...]:
    """The built-in styles, then the imported ones."""
    return (*STYLES.values(), *_imported.values())


def is_style_name(value: str) -> bool:
    """Whether ``value`` can name a style: a built-in one, or an imported one's name."""
    return value in {s.value for s in StyleName} or bool(IMPORTED_NAME.fullmatch(value))


def style_of(name: object) -> Style:
    """The style called ``name``; Default for one this version does not know, or an
    imported one that is no longer there."""
    try:
        return STYLES[StyleName(str(name))]
    except ValueError:
        return _imported.get(str(name), STYLES[StyleName.DEFAULT])


def resolve(
    style: str, accent: AccentName, *, light: bool, true_black: bool = False
) -> ThemeTokens:
    """The tokens for ``style`` in its light or dark version, with ``accent``, and in the
    dark version with True black's surfaces if ``true_black``. The same choice always
    gives the very same object; the style's own accent without True black gives back the
    style's tokens as they are. An imported style's accents and True black, made for the
    built-in styles, are made readable on its colours (``make_readable``)."""
    return _resolve(style_of(style), accent, light, true_black and not light)


@cache
def _resolve(chosen: Style, accent: AccentName, light: bool, true_black: bool) -> ThemeTokens:
    tokens = _mixed(chosen, accent, light, true_black)
    if chosen.imported and tokens is not chosen.tokens(light=light):
        fallback = _mixed(STYLES[StyleName.DEFAULT], accent, light, true_black)
        tokens = make_readable(tokens, fallback).tokens
    return tokens


def _mixed(chosen: Style, accent: AccentName, light: bool, true_black: bool) -> ThemeTokens:
    tokens = chosen.tokens(light=light)
    if true_black:
        black = chosen.true_black
        tokens = replace(
            tokens,
            name=f"{tokens.name}+black",
            window_bg=black.window_bg,
            surface=TRUE_BLACK_SURFACE,
            surface_sunken=black.surface_sunken,
            surface_raised=black.surface_raised,
            border=black.border,
        )
    swap = ACCENTS.get(accent)
    if swap is None:
        return tokens
    colours = swap.tokens(light=light)
    return replace(
        tokens,
        name=f"{tokens.name}+{accent.value}",
        **{token: getattr(colours, token) for token in ACCENT_TOKENS},
    )


def accent_tokens(tokens: ThemeTokens) -> AccentTokens:
    """The accent tokens of ``tokens``."""
    return AccentTokens(*(getattr(tokens, token) for token in ACCENT_TOKENS))


def luminance(colour: str) -> float:
    """The relative luminance of ``#rrggbb`` (WCAG 2)."""
    channels = (int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5))
    r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in channels)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    """The WCAG contrast ratio of two ``#rrggbb`` colours, 1 to 21."""
    high, low = sorted((luminance(a), luminance(b)), reverse=True)
    return (high + 0.05) / (low + 0.05)


# How much of a surface shows over a wallpaper (task 5.2; ``ui.theme.qss`` draws with it).
GLASS_ALPHA: Final = 0.94


def distance(a: str, b: str) -> int:
    """How far apart two ``#rrggbb`` colours are: the sum of their channel differences."""
    return sum(abs(int(a[i : i + 2], 16) - int(b[i : i + 2], 16)) for i in (1, 3, 5))


def mix(top: str, under: str, alpha: float) -> str:
    """``top`` drawn over ``under`` with opacity ``alpha`` (0..1), as ``#rrggbb``."""
    parts = (
        round(int(top[i : i + 2], 16) * alpha + int(under[i : i + 2], 16) * (1 - alpha))
        for i in (1, 3, 5)
    )
    return "#" + "".join(f"{p:02x}" for p in parts)


def readability_problems(
    t: ThemeTokens, *, high_contrast: bool = False, body: float = 7.0
) -> list[str]:
    """Every contrast rule ``t`` breaks, as readable lines (task 7.6; 7.9 adds the
    student's panel colours). Empty when every text, accent and highlight reads.
    ``body``: what note text needs on the page; the styles give 7:1, the student's own
    colours (task 7.9) need 4.5:1."""
    found: list[str] = []

    def need(label: str, a: str, b: str, ratio: float) -> None:
        value = contrast(a, b)
        if value < ratio:
            found.append(f"{label}: {a} on {b} is {value:.2f}, needs {ratio}")

    page = (t.window_bg, t.surface, t.surface_sunken)
    for background in page:
        need("text", t.text, background, body)
        need("muted text", t.text_muted, background, 7.0 if high_contrast else 4.5)
    need("text on raised", t.text, t.surface_raised, 4.5)
    need("muted on raised", t.text_muted, t.surface_raised, 4.5)
    need("text on edit bar", t.text, t.toolbar_bg, 4.5)
    need("text on selection", t.text, t.accent_soft, 4.5)
    need("accent on selection", t.accent, t.accent_soft, 4.5)
    need("accent on surface", t.accent, t.surface, 4.5)
    need("accent on sunken", t.accent, t.surface_sunken, 3.0)
    need("text on accent", t.on_accent, t.accent, 4.5)
    need("danger on surface", t.danger, t.surface, 4.5)
    for name in ("note_white", "note_blue", "note_green", "note_yellow", "note_red"):
        need(name, getattr(t, name), t.surface, 4.5)
        need(f"{name} on sunken", getattr(t, name), t.surface_sunken, 4.5)
    for colour in HIGHLIGHTS:
        value = getattr(t, colour.value)
        need(colour.value, t.text, value, 7.0 if high_contrast else 4.5)
        # A selected row, selected text, the changed-row bar and the page still show.
        for other, least in (
            (t.accent_soft, 60),
            (t.accent, 150),
            (t.changed_mark, 60),
            (t.surface, 60),
        ):
            if distance(value, other) < least:
                found.append(f"{colour.value} {value} too close to {other}")
    need("search match", t.text, t.match_bg, 4.5)
    need("current match", t.on_match_current, t.match_current_bg, 4.5)
    need("right answer", t.text, t.study_right, 4.5)
    need("wrong answer", t.text, t.study_wrong, 4.5)
    for picture in ("#ffffff", "#000000", "#ff00ff"):  # over any wallpaper
        for surface in (t.surface, t.surface_sunken):
            glass = mix(surface, picture, GLASS_ALPHA)
            need(f"text over wallpaper {picture}", t.text, glass, body)
            need(f"muted over wallpaper {picture}", t.text_muted, glass, 4.5)
    # The focus ring differs from idle and typing; the edit bar has its own surface.
    if len({t.border, t.text_muted, t.accent}) != 3:
        found.append("border, muted text and accent must differ")
    if t.toolbar_bg in (t.surface, t.surface_sunken, t.surface_raised):
        found.append("edit bar must have its own surface")
    if t.toolbar_border == t.border:
        found.append("edit bar border must differ from border")
    need("border", t.border, t.surface, 1.4)  # pop-ups and menus keep their outline
    for panel, shade in t.panels:  # task 7.9: the student's panel colours
        need(f"text on {panel}", t.text, shade, 4.5)
        need(f"muted text on {panel}", t.text_muted, shade, 4.5)
    return found


# Task 7.19: making a set of tokens readable.

NOTE_TOKENS: Final = ("note_white", "note_blue", "note_green", "note_yellow", "note_red")
WALLPAPER_TESTS: Final = ("#ffffff", "#000000", "#ff00ff")
_STEP: Final = 0.02  # one step: 2 % of the way to white or black
_ROUNDS: Final = 8


@dataclass(frozen=True, slots=True)
class Fix:
    """One colour ``make_readable`` changed."""

    token: str
    old: str
    new: str


@dataclass(frozen=True, slots=True)
class Readable:
    tokens: ThemeTokens
    fixes: tuple[Fix, ...]
    fell_back: bool = False  # nothing helped: the fallback's colours were used


@dataclass(frozen=True, slots=True)
class _Rule:
    moved: str  # the token that moves
    other: str | None  # the token it is read against, if it is one
    against: Callable[[ThemeTokens], str]
    ratio: float


def with_colours(t: ThemeTokens, colours: Mapping[str, str]) -> ThemeTokens:
    """``t`` with the colour tokens in ``colours`` changed."""
    changes: dict[str, Any] = dict(colours)
    return replace(t, **changes)


def _token(name: str) -> Callable[[ThemeTokens], str]:
    return lambda t: str(getattr(t, name))


def _rules(body: float) -> list[_Rule]:
    """``readability_problems``' contrast rules, each with the token to move first."""
    rules: list[_Rule] = []

    def rule(moved: str, other: str, ratio: float) -> None:
        rules.append(_Rule(moved, other, _token(other), ratio))

    for background in ("window_bg", "surface", "surface_sunken"):
        rule("text", background, body)
        rule("text_muted", background, 4.5)
    rule("text", "surface_raised", 4.5)
    rule("text_muted", "surface_raised", 4.5)
    rule("toolbar_bg", "text", 4.5)
    rule("accent", "surface", 4.5)
    rule("accent", "surface_sunken", 3.0)
    rule("accent_soft", "text", 4.5)
    rule("accent_soft", "accent", 4.5)
    rule("on_accent", "accent", 4.5)
    rule("danger", "surface", 4.5)
    for name in NOTE_TOKENS:
        rule(name, "surface", 4.5)
        rule(name, "surface_sunken", 4.5)
    for colour in HIGHLIGHTS:
        rule(colour.value, "text", 4.5)
    rule("match_bg", "text", 4.5)
    rule("on_match_current", "match_current_bg", 4.5)
    rule("study_right", "text", 4.5)
    rule("study_wrong", "text", 4.5)
    for picture in WALLPAPER_TESTS:
        for surface in ("surface", "surface_sunken"):

            def glass(t: ThemeTokens, s: str = surface, p: str = picture) -> str:
                return mix(getattr(t, s), p, GLASS_ALPHA)

            rules.append(_Rule("text", None, glass, body))
            rules.append(_Rule("text_muted", None, glass, 4.5))
    rule("border", "surface", 1.4)
    return rules


def _away(colour: str, other: str, step: float) -> str:
    """``colour`` moved ``step`` of the way to white or black, away from ``other``."""
    target = "#ffffff" if luminance(colour) >= luminance(other) else "#000000"
    return mix(target, colour, step)


def _push(colour: str, other: str, step: float) -> str:
    """``colour`` made more different from ``other`` in hue, at about the same brightness."""
    a = [int(colour[i : i + 2], 16) for i in (1, 3, 5)]
    b = [int(other[i : i + 2], 16) for i in (1, 3, 5)]
    diff = [x - y for x, y in zip(a, b, strict=True)]
    grey = sum(diff) / 3
    tint = [d - grey for d in diff]
    if max(abs(t) for t in tint) < 4:  # no hue to push: change the brightness instead
        return _away(colour, other, step)
    scale = 1 + step * 4
    parts = (min(255, max(0, round(y + grey + t * scale))) for y, t in zip(b, tint, strict=True))
    return "#" + "".join(f"{p:02x}" for p in parts)


def _smallest_move(start: str, against: str, ratio: float) -> str | None:
    """``start`` moved by the fewest steps towards white or black (whichever is fewer) so
    that it reads on ``against`` at ``ratio``; None if neither gets there."""
    for n in range(1, round(1 / _STEP) + 1):
        for target in ("#ffffff", "#000000"):
            moved = mix(target, start, n * _STEP)
            if contrast(moved, against) >= ratio:
                return moved
    return None


def _fix_rule(t: ThemeTokens, rule: _Rule) -> ThemeTokens:
    """``t`` with ``rule`` met by the smallest step: its token moves first; if even white or
    black does not pass, the token it is read against moves instead."""
    against = rule.against(t)
    start = getattr(t, rule.moved)
    moved = _smallest_move(start, against, rule.ratio)
    if moved is not None:
        return with_colours(t, {rule.moved: moved})
    if rule.other is None:
        return with_colours(t, {rule.moved: _away(start, against, 1.0)})
    other = _smallest_move(getattr(t, rule.other), start, rule.ratio)
    return t if other is None else with_colours(t, {rule.other: other})


_APART: Final = (("accent_soft", 60), ("accent", 150), ("changed_mark", 60), ("surface", 60))


def _fix_apart(t: ThemeTokens) -> ThemeTokens:
    """Highlights far enough from the selection, the accent, the changed-row bar and the
    page; edit bar, border, muted text and accent told apart."""
    for colour in HIGHLIGHTS:
        for other, least in _APART:
            value, against = getattr(t, colour.value), getattr(t, other)
            n = 1
            while distance(value, against) < least and n <= round(1 / _STEP):
                value = _push(getattr(t, colour.value), against, n * _STEP)
                n += 1
            t = with_colours(t, {colour.value: value})
    if t.border in (t.text_muted, t.accent):
        t = replace(t, border=_away(t.border, t.text, 2 * _STEP))
    if t.text_muted == t.accent:
        t = replace(t, text_muted=_away(t.text_muted, t.surface, 2 * _STEP))
    n = 1
    while t.toolbar_bg in (t.surface, t.surface_sunken, t.surface_raised) and n < 20:
        t = replace(t, toolbar_bg=mix(t.accent, t.toolbar_bg, 0.04 * n))
        n += 1
    if t.toolbar_border == t.border:
        t = replace(t, toolbar_border=mix(t.accent, t.toolbar_border, 0.3))
    return t


def make_readable(t: ThemeTokens, fallback: ThemeTokens, *, body: float = 7.0) -> Readable:
    """``t`` with every contrast rule of ``readability_problems`` met, each failing colour
    moved by the smallest step that passes, and what changed. A colour that cannot be
    fixed so takes ``fallback``'s; if even that fails, ``fallback`` is used whole (it
    must pass). ``t`` itself when it already passes."""
    if not readability_problems(t, body=body):
        return Readable(t, ())
    rules = _rules(body)
    fixed = t
    for _ in range(_ROUNDS):
        for rule in rules:
            if contrast(getattr(fixed, rule.moved), rule.against(fixed)) < rule.ratio:
                fixed = _fix_rule(fixed, rule)
        fixed = _fix_apart(fixed)
        if not readability_problems(fixed, body=body):
            break
    fell_back = False
    if readability_problems(fixed, body=body):
        # Whatever still fails takes the fallback's colour, then the fallback is used whole.
        failing = {
            rule.moved
            for rule in rules
            if contrast(getattr(fixed, rule.moved), rule.against(fixed)) < rule.ratio
        }
        failing |= {
            colour.value
            for colour in HIGHLIGHTS
            for other, least in _APART
            if distance(getattr(fixed, colour.value), getattr(fixed, other)) < least
        }
        fixed = with_colours(fixed, {name: getattr(fallback, name) for name in failing})
        if readability_problems(fixed, body=body):
            fixed = replace(fallback, name=t.name, panels=t.panels)
            fell_back = True
    fixes = tuple(
        Fix(name, old, fixed.colours()[name])
        for name, old in t.colours().items()
        if fixed.colours()[name] != old
    )
    return Readable(fixed, fixes, fell_back)

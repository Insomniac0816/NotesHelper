"""Styles, accents and True black (task 7.6): the contrast of every combination, and how a
choice turns into tokens. Free of Qt."""

from __future__ import annotations

from dataclasses import fields
from pathlib import Path

import pytest

from notes_helper.core.theme_styles import (
    ACCENT_TOKENS,
    ACCENTS,
    CREDITS,
    STYLES,
    TRUE_BLACK_SURFACE,
    AccentName,
    StyleName,
    readability_problems,
    resolve,
    style_of,
)
from notes_helper.core.theme_tokens import DARK, LIGHT, ThemeTokens

COMBINATIONS = [
    (style, accent, light, black)
    for style in StyleName
    for accent in AccentName
    for light in (True, False)
    for black in ((False,) if light else (False, True))
]


def _id(combo: tuple[StyleName, AccentName, bool, bool]) -> str:
    style, accent, light, black = combo
    version = "light" if light else ("black" if black else "dark")
    return f"{style.value}-{version}-{accent.value}"


@pytest.mark.parametrize("combo", COMBINATIONS, ids=_id)
def test_every_style_version_and_accent_is_readable(
    combo: tuple[StyleName, AccentName, bool, bool],
) -> None:
    style, accent, light, black = combo
    tokens = resolve(style, accent, light=light, true_black=black)
    assert readability_problems(tokens, high_contrast=style is StyleName.HIGH_CONTRAST) == []


def test_default_style_with_its_own_accent_is_todays_look() -> None:
    assert resolve(StyleName.DEFAULT, AccentName.OWN, light=False) is DARK
    assert resolve(StyleName.DEFAULT, AccentName.OWN, light=True) is LIGHT


@pytest.mark.parametrize("style", list(StyleName))
@pytest.mark.parametrize("light", [True, False], ids=["light", "dark"])
def test_an_accent_changes_only_the_accent_tokens(style: StyleName, light: bool) -> None:
    own = resolve(style, AccentName.OWN, light=light)
    for accent in ACCENTS:
        swapped = resolve(style, accent, light=light)
        changed = {
            f.name
            for f in fields(ThemeTokens)
            if f.name != "name" and getattr(own, f.name) != getattr(swapped, f.name)
        }
        assert changed and changed <= set(ACCENT_TOKENS), accent
        assert swapped.accent == ACCENTS[accent].tokens(light=light).accent


@pytest.mark.parametrize("style", list(StyleName))
def test_true_black_blackens_the_page_of_the_dark_version_only(style: StyleName) -> None:
    dark = resolve(style, AccentName.OWN, light=False)
    black = resolve(style, AccentName.OWN, light=False, true_black=True)
    assert black.surface == TRUE_BLACK_SURFACE == "#000000"
    # The window, blocks and chips stay apart from the black cards.
    assert len({black.window_bg, black.surface, black.surface_sunken, black.surface_raised}) == 4
    changed = {
        f.name
        for f in fields(ThemeTokens)
        if f.name != "name" and getattr(dark, f.name) != getattr(black, f.name)
    }
    assert changed <= {"window_bg", "surface", "surface_sunken", "surface_raised", "border"}
    for light in (True,):
        assert resolve(style, AccentName.OWN, light=light, true_black=True) is resolve(
            style, AccentName.OWN, light=light
        )


def test_an_unknown_style_falls_back_to_default() -> None:
    assert style_of("solarized") is STYLES[StyleName.DEFAULT]
    assert style_of("papermint") is STYLES[StyleName.PAPERMINT]


def test_every_style_has_a_description_and_adopted_schemes_are_credited() -> None:
    assert len(STYLES) == 8
    for style in STYLES.values():
        assert style.label and style.description.endswith(".")
        assert style.accent_label(light=True) and style.accent_label(light=False)
        if style.credit is not None:
            assert style.credit in CREDITS
    for credit in CREDITS:
        assert credit.licence == "MIT" and credit.copyright.startswith("Copyright (c)")
    ours = {s.name for s in STYLES.values() if s.credit is None}
    assert ours == {
        StyleName.DEFAULT,
        StyleName.PAPERMINT,
        StyleName.GRIMOIRE,
        StyleName.CITRUS,
        StyleName.HIGH_CONTRAST,
    }


def test_every_scheme_is_credited_in_the_installer_notices() -> None:
    notices = Path(__file__).resolve().parents[1] / "installers" / "THIRD-PARTY-NOTICES.md"
    text = " ".join(notices.read_text(encoding="utf-8").split())
    assert "Permission is hereby granted, free of charge" in text  # the MIT text itself
    for credit in CREDITS:
        assert credit.scheme in text and credit.copyright in text and credit.url in text

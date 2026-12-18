"""Styles, accents and True black (task 7.6): the contrast of every combination, and how a
choice turns into tokens. Free of Qt."""

from __future__ import annotations

from dataclasses import fields
from pathlib import Path

import pytest

from notes_helper.core.marks import HIGHLIGHTS
from notes_helper.core.theme_styles import (
    ACCENT_TOKENS,
    ACCENTS,
    CREDITS,
    STYLES,
    TRUE_BLACK_SURFACE,
    AccentName,
    StyleName,
    contrast,
    resolve,
    style_of,
)
from notes_helper.core.theme_tokens import DARK, LIGHT, ThemeTokens

GLASS_ALPHA = 0.94  # ``ui.theme.qss.GLASS_ALPHA``: how much of a surface shows over a wallpaper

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


def _distance(a: str, b: str) -> int:
    return sum(abs(int(a[i : i + 2], 16) - int(b[i : i + 2], 16)) for i in (1, 3, 5))


def _mix(top: str, under: str, alpha: float) -> str:
    parts = (
        round(int(top[i : i + 2], 16) * alpha + int(under[i : i + 2], 16) * (1 - alpha))
        for i in (1, 3, 5)
    )
    return "#" + "".join(f"{p:02x}" for p in parts)


def problems(t: ThemeTokens, *, high_contrast: bool = False) -> list[str]:
    """Every contrast rule ``t`` breaks, as readable lines."""
    found: list[str] = []

    def need(label: str, a: str, b: str, ratio: float) -> None:
        value = contrast(a, b)
        if value < ratio:
            found.append(f"{label}: {a} on {b} is {value:.2f}, needs {ratio}")

    body = 7.0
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
            if _distance(value, other) < least:
                found.append(f"{colour.value} {value} too close to {other}")
    need("search match", t.text, t.match_bg, 4.5)
    need("current match", t.on_match_current, t.match_current_bg, 4.5)
    need("right answer", t.text, t.study_right, 4.5)
    need("wrong answer", t.text, t.study_wrong, 4.5)
    for picture in ("#ffffff", "#000000", "#ff00ff"):  # over any wallpaper
        for surface in (t.surface, t.surface_sunken):
            glass = _mix(surface, picture, GLASS_ALPHA)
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
    return found


@pytest.mark.parametrize("combo", COMBINATIONS, ids=_id)
def test_every_style_version_and_accent_is_readable(
    combo: tuple[StyleName, AccentName, bool, bool],
) -> None:
    style, accent, light, black = combo
    tokens = resolve(style, accent, light=light, true_black=black)
    assert problems(tokens, high_contrast=style is StyleName.HIGH_CONTRAST) == []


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
    assert ours == {StyleName.DEFAULT, StyleName.PAPERMINT, StyleName.HIGH_CONTRAST}


def test_every_scheme_is_credited_in_the_installer_notices() -> None:
    notices = Path(__file__).resolve().parents[1] / "installers" / "THIRD-PARTY-NOTICES.md"
    text = " ".join(notices.read_text(encoding="utf-8").split())
    assert "Permission is hereby granted, free of charge" in text  # the MIT text itself
    for credit in CREDITS:
        assert credit.scheme in text and credit.copyright in text and credit.url in text

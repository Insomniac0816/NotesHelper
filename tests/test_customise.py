"""Customise (task 7.9): panel, text and card colours over every style, Qt-free. Every
tinted panel and every offered text colour must pass 7.6's readability check."""

from __future__ import annotations

import pytest

from notes_helper.core.customise import (
    CARD_OPACITY,
    MAX_OPACITY,
    MIN_OPACITY,
    PANEL_SWATCHES,
    READABLE,
    Customisation,
    Slot,
    Tint,
    card_tint,
    customise,
    max_opacity,
    muted_for,
    panel_colour,
    readable_ratio,
    readable_text,
    readable_tint_colour,
    text_problems,
    text_swatches,
)
from notes_helper.core.settings_defs import Colour
from notes_helper.core.theme_styles import (
    AccentName,
    StyleName,
    contrast,
    mix,
    readability_problems,
    resolve,
)
from notes_helper.core.theme_tokens import DARK, ThemeTokens

VERSIONS = [(style, light) for style in StyleName for light in (True, False)]


def _id(version: tuple[StyleName, bool]) -> str:
    style, light = version
    return f"{style.value}-{'light' if light else 'dark'}"


def _tokens(style: StyleName, light: bool) -> ThemeTokens:
    return resolve(style, AccentName.OWN, light=light)


def _check(result: ThemeTokens, style: StyleName) -> list[str]:
    high = style is StyleName.HIGH_CONTRAST
    return readability_problems(result, high_contrast=high, body=readable_ratio(high_contrast=high))


def test_nothing_customised_gives_the_style_itself() -> None:
    assert customise(DARK, Customisation()).tokens is DARK


@pytest.mark.parametrize("version", VERSIONS, ids=_id)
def test_every_tinted_panel_keeps_text_readable(version: tuple[StyleName, bool]) -> None:
    """Each swatch on each panel at the strongest opacity: drawn at most as strong as
    text allows, and the result passes 7.6's check; one too strong is left out, said."""
    style, light = version
    base = _tokens(style, light)
    high = style is StyleName.HIGH_CONTRAST
    for slot in Slot:
        for swatch in PANEL_SWATCHES:
            choice = Customisation().with_tint(slot, Tint(swatch.colour, MAX_OPACITY))
            result = customise(base, choice, high_contrast=high)
            assert _check(result.tokens, style) == [], (slot, swatch.label)
            drawn = dict(result.opacities)
            cap = max_opacity(base, slot, swatch.colour, readable_ratio(high_contrast=high))
            if cap >= MIN_OPACITY:
                assert drawn[slot] == cap and result.notices == ()
                assert panel_colour(result.tokens, slot) != panel_colour(base, slot)
            else:
                assert slot not in drawn and len(result.notices) == 1


@pytest.mark.parametrize("version", VERSIONS, ids=_id)
def test_offered_text_colours_read_everywhere(version: tuple[StyleName, bool]) -> None:
    style, light = version
    base = _tokens(style, light)
    high = style is StyleName.HIGH_CONTRAST
    ratio = readable_ratio(high_contrast=high)
    for swatch in text_swatches(light=light):
        result = customise(base, Customisation(text=swatch.colour), high_contrast=high)
        if text_problems(base, swatch.colour, ratio):  # greyed out, and falls back
            assert result.tokens.text == base.text and result.notices
            continue
        tokens = result.tokens
        assert tokens.text == swatch.colour and result.notices == ()
        assert high or tokens.text_muted != tokens.text  # High contrast: muted may be text
        assert _check(tokens, style) == [], swatch.label
        # With every panel tinted too, the caps keep the text readable.
        choice = Customisation(text=swatch.colour)
        for slot in Slot:
            choice = choice.with_tint(slot, Tint(PANEL_SWATCHES[0].colour, MAX_OPACITY))
        assert _check(customise(base, choice, high_contrast=high).tokens, style) == []


def test_most_swatches_can_tint_most_panels() -> None:
    """The caps are not so strict that Customise offers nothing."""
    for style, light in VERSIONS:
        base = _tokens(style, light)
        usable = sum(
            max_opacity(base, slot, s.colour) >= MIN_OPACITY
            for slot in Slot
            for s in PANEL_SWATCHES
        )
        assert usable >= len(Slot) * len(PANEL_SWATCHES) // 2, (style, light)


def test_opacity_is_held_at_the_cap_and_kept_as_chosen() -> None:
    blue = PANEL_SWATCHES[0].colour
    cap = max_opacity(DARK, Slot.PAGE, blue)
    assert MIN_OPACITY <= cap < MAX_OPACITY
    choice = Customisation().with_tint(Slot.PAGE, Tint(blue, MAX_OPACITY))
    result = customise(DARK, choice)
    assert dict(result.opacities)[Slot.PAGE] == cap
    assert result.tokens.panel("page") == mix(blue, DARK.surface, cap / 100)
    weaker = customise(DARK, choice.with_tint(Slot.PAGE, Tint(blue, MIN_OPACITY)))
    assert dict(weaker.opacities)[Slot.PAGE] == MIN_OPACITY


def test_background_and_toolbars_replace_their_tokens() -> None:
    green = PANEL_SWATCHES[2].colour
    choice = (
        Customisation()
        .with_tint(Slot.BACKGROUND, Tint(green, 20))
        .with_tint(Slot.TOOLBARS, Tint(green, 20))
        .with_tint(Slot.PDF, Tint(green, 20))
    )
    tokens = customise(DARK, choice).tokens
    assert tokens.window_bg == mix(green, DARK.window_bg, 0.2)
    assert tokens.toolbar_bg == mix(green, DARK.toolbar_bg, 0.2)
    assert dict(tokens.panels) == {
        "pdf": mix(green, DARK.surface, 0.2),
        "pdf_area": mix(green, DARK.surface_sunken, 0.2),
    }
    assert tokens.surface == DARK.surface  # cards, menus and the rest keep the style's


def test_overrides_follow_a_style_switch() -> None:
    choice = Customisation(text="#f3ead8").with_tint(Slot.SIDEBAR, Tint("#3b82f6", 25))
    for style in StyleName:
        base = _tokens(style, False)
        result = customise(base, choice, high_contrast=style is StyleName.HIGH_CONTRAST)
        if dict(result.opacities).get(Slot.SIDEBAR):
            assert result.tokens.panel("sidebar") is not None
    light = customise(_tokens(StyleName.DEFAULT, True), choice)
    # Light text on a light style: unreadable, so the style's own is used, and said.
    assert light.tokens.text == _tokens(StyleName.DEFAULT, True).text
    assert any("text colour" in notice for notice in light.notices)


def test_a_custom_text_colour_is_moved_to_a_readable_shade() -> None:
    grey = "#5a5a5a"  # too dark for the dark page
    assert text_problems(DARK, grey)
    shade = readable_text(DARK, grey)
    assert shade is not None and shade != grey and not text_problems(DARK, shade)
    assert readable_text(DARK, "#f3ead8") == "#f3ead8"


def test_a_custom_panel_colour_is_moved_towards_the_panel() -> None:
    for style, light in VERSIONS:
        base = _tokens(style, light)
        for slot in Slot:
            colour = readable_tint_colour(base, slot, "#ff00ff")
            assert max_opacity(base, slot, colour) >= MIN_OPACITY or colour == panel_colour(
                base, slot
            )


def test_muted_text_reads_on_every_surface() -> None:
    muted = muted_for(DARK, "#f2e2b8")
    for surface in (DARK.window_bg, DARK.surface, DARK.surface_sunken, DARK.surface_raised):
        assert contrast(muted, surface) >= READABLE
    assert muted != "#f2e2b8"


@pytest.mark.parametrize("version", VERSIONS, ids=_id)
def test_a_card_colour_keeps_the_card_readable(version: tuple[StyleName, bool]) -> None:
    style, light = version
    base = _tokens(style, light)
    assert card_tint(base, None) is None
    for swatch in PANEL_SWATCHES:
        tint = card_tint(base, swatch.colour)
        if tint is None:
            continue
        assert MIN_OPACITY <= tint.opacity <= CARD_OPACITY
        body = mix(tint.colour, base.surface, tint.opacity / 100)
        for colour in (base.text, base.text_muted):
            assert contrast(colour, body) >= min(READABLE, contrast(colour, base.surface))


def test_customisation_keeps_only_what_changed() -> None:
    choice = Customisation()
    assert choice.changes == 0
    choice = choice.with_tint(Slot.TOOLBARS, Tint("#3b82f6", 20)).with_tint(
        Slot.SIDEBAR, Tint("#22c55e", 30)
    )
    assert [slot for slot, _ in choice.panels] == [Slot.SIDEBAR, Slot.TOOLBARS]
    assert choice.with_text("#ffffff").changes == 3
    assert choice.with_tint(Slot.SIDEBAR, None).tint(Slot.SIDEBAR) is None


def test_a_stored_colour_is_read_back_or_ignored() -> None:
    read = Colour()
    assert read("#AABBCC") == "#aabbcc"
    assert read("") == ""
    assert read("blue") is None and read(3) is None and read("#abc") is None

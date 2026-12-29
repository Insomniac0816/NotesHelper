"""Write ``docs/design/tokens.json``: the app's design data as plain JSON (task 7.4).

It holds the theme tokens per theme (Default's light and dark), every style's tokens with
its True black surfaces and every accent (task 7.6), the app's corners and text sizes
(task 9.16), the chart colours (task 9.12), the note text
size, text colour and highlight names, the notebook tag colours (task 8.15), the default
shortcuts, the icon names, every setting's key, default and valid values, and Customise's
panels, swatches and limits (task 7.9), for mockups and a later port that cannot read the
Python code.

Usage::

    uv run python tools/export_tokens.py          # write the file
    uv run python tools/export_tokens.py --check  # exit 1 if the file is out of date

``tests/test_tokens_json.py`` runs the same check, so ``uv run pytest`` fails when a token,
name, shortcut, icon or setting changes and the file was not written again.
"""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from enum import StrEnum
from pathlib import Path
from typing import Any

from notes_helper.core import customise, design_scale, settings_defs
from notes_helper.core.settings_defs import (
    ALL_SETTINGS,
    PANELS,
    WALLPAPER,
    Colour,
    EnumOf,
    Flag,
    FloatIn,
    IntIn,
    IntOf,
    Setting,
    StyleKey,
    Text,
)
from notes_helper.core.tags import TAG_COLOURS
from notes_helper.core.theme_styles import ACCENTS, IMPORTED_NAME, STYLES, StyleName
from notes_helper.core.theme_tokens import CHART_DARK, CHART_LIGHT, THEMES
from notes_helper.core.toolbar import COLOURS, HIGHLIGHT_COLOURS, SIZE_SCALE, SIZES
from notes_helper.ui import icons
from notes_helper.ui.shortcuts import SHORTCUTS

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "design" / "tokens.json"


def _plain(value: object) -> object:
    return value.value if isinstance(value, StrEnum) else value


def _themes() -> dict[str, dict[str, object]]:
    return {
        name: {f.name: getattr(tokens, f.name) for f in dataclasses.fields(tokens)}
        for name, tokens in THEMES.items()
    }


def _styles() -> dict[str, dict[str, object]]:
    return {
        name.value: {
            "label": style.label,
            "description": style.description,
            "based_on": dataclasses.asdict(style.credit) if style.credit else None,
            "accent_labels": {"light": style.accent_light, "dark": style.accent_dark},
            "light": dataclasses.asdict(style.light),
            "dark": dataclasses.asdict(style.dark),
            "true_black": dataclasses.asdict(style.true_black),
        }
        for name, style in STYLES.items()
    }


def _accents() -> dict[str, dict[str, object]]:
    return {
        name.value: {
            "label": accent.label,
            "light": dataclasses.asdict(accent.light),
            "dark": dataclasses.asdict(accent.dark),
        }
        for name, accent in ACCENTS.items()
    }


def _settings() -> list[dict[str, object]]:
    """Every ``Setting`` in ``core.settings_defs``, in the order they are defined."""
    found: list[Setting[Any]] = [
        value for value in vars(settings_defs).values() if isinstance(value, Setting)
    ]
    found += [setting for keys in WALLPAPER.values() for setting in keys.all()]
    found += [setting for keys in PANELS.values() for setting in (keys.colour, keys.opacity)]
    reset = {setting.key for setting in ALL_SETTINGS}
    rows: list[dict[str, object]] = []
    for setting in found:
        row: dict[str, object] = {"key": setting.key, "default": _plain(setting.default)}
        parse = setting.parse
        if isinstance(parse, Flag):
            row["type"] = "bool"
        elif isinstance(parse, Text):
            row["type"] = "text"
        elif isinstance(parse, Colour):
            row["type"] = "colour"
        elif isinstance(parse, IntIn):
            row |= {"type": "int", "min": parse.low, "max": parse.high}
        elif isinstance(parse, FloatIn):
            row |= {"type": "float", "min": parse.low, "max": parse.high}
        elif isinstance(parse, IntOf):
            row |= {"type": "int", "choices": list(parse.choices)}
        elif isinstance(parse, EnumOf):
            row |= {"type": "choice", "choices": [member.value for member in parse.kind]}
        elif isinstance(parse, StyleKey):  # task 7.19: or an imported style's name
            row |= {
                "type": "choice",
                "choices": [member.value for member in StyleName],
                "or_imported": IMPORTED_NAME.pattern,
            }
        else:  # a new kind of reader: teach this script to describe it
            raise TypeError(f"{setting.key}: cannot describe {parse!r}")
        row["reset_to_default"] = setting.key in reset
        rows.append(row)
    return rows


def _customise() -> dict[str, object]:
    def swatches(items: tuple[customise.Swatch, ...]) -> list[dict[str, str]]:
        return [dataclasses.asdict(item) for item in items]

    return {
        "panels": {slot.value: label for slot, label in customise.SLOT_LABELS.items()},
        "readable": customise.READABLE,
        "high_contrast_readable": customise.HIGH_CONTRAST_READABLE,
        "opacity": {
            "min": customise.MIN_OPACITY,
            "max": customise.MAX_OPACITY,
            "default": customise.DEFAULT_OPACITY,
            "card": customise.CARD_OPACITY,
        },
        "panel_swatches": swatches(customise.PANEL_SWATCHES),
        "text_swatches": {
            "light": swatches(customise.TEXT_SWATCHES_LIGHT),
            "dark": swatches(customise.TEXT_SWATCHES_DARK),
        },
    }


def _shortcuts() -> list[dict[str, object]]:
    return [
        {
            "name": item.name,
            "group": item.group.value,
            "label": item.label,
            "description": item.description,
            "keys": list(item.default_keys),
            "mac_keys": list(item.mac_keys) if item.mac_keys is not None else None,
            "standard": item.standard.name if item.standard is not None else None,
            "widget": item.widget,
        }
        for item in SHORTCUTS
    ]


def build() -> dict[str, object]:
    """Everything the file holds."""
    return {
        "themes": _themes(),
        "styles": _styles(),
        "accents": _accents(),
        "corners": design_scale.CORNERS,
        "app_text_sizes": design_scale.TEXT_SIZES,
        "chart_colours": {"light": list(CHART_LIGHT), "dark": list(CHART_DARK)},
        "text_sizes": [
            {"name": name, "label": label, "scale": SIZE_SCALE.get(name or "", 1.0)}
            for name, label in SIZES
        ],
        "text_colours": [{"name": name, "label": label} for name, label in COLOURS],
        "highlights": [{"name": fmt.value, "label": label} for fmt, label in HIGHLIGHT_COLOURS],
        "tag_colours": [dataclasses.asdict(colour) for colour in TAG_COLOURS],
        "shortcuts": _shortcuts(),
        "icons": sorted(icons.NAMES),
        "settings": _settings(),
        "customise": _customise(),
    }


def render() -> str:
    return json.dumps(build(), indent=2, ensure_ascii=False) + "\n"


def is_current() -> bool:
    return OUTPUT.exists() and OUTPUT.read_text(encoding="utf-8") == render()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--check", action="store_true", help="exit 1 if the file is stale")
    args = parser.parse_args(argv)
    if args.check:
        if is_current():
            return 0
        print(f"{OUTPUT.relative_to(ROOT)} is out of date: run tools/export_tokens.py")
        return 1
    OUTPUT.write_text(render(), encoding="utf-8", newline="\n")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

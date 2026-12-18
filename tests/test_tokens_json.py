"""``docs/design/tokens.json`` matches the code (task 7.4); regenerate it with
``uv run python tools/export_tokens.py``."""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType

from notes_helper.core.settings_defs import ALL_SETTINGS
from notes_helper.core.theme_styles import ACCENTS, STYLES
from notes_helper.core.theme_tokens import THEMES
from notes_helper.ui.shortcuts import SHORTCUTS

ROOT = Path(__file__).resolve().parents[1]


def _load() -> ModuleType:
    path = ROOT / "tools" / "export_tokens.py"
    spec = importlib.util.spec_from_file_location("export_tokens", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["export_tokens"] = module
    spec.loader.exec_module(module)
    return module


export_tokens = _load()


def test_tokens_json_is_up_to_date() -> None:
    assert export_tokens.is_current(), (
        "docs/design/tokens.json is out of date: run uv run python tools/export_tokens.py"
    )


def test_tokens_json_holds_everything() -> None:
    data = json.loads((ROOT / "docs" / "design" / "tokens.json").read_text(encoding="utf-8"))
    assert set(data["themes"]) == set(THEMES)
    assert data["themes"]["dark"]["window_bg"] == THEMES["dark"].window_bg
    assert list(data["styles"]) == [name.value for name in STYLES]
    papermint = data["styles"]["papermint"]
    assert papermint["light"]["accent"] == "#1e7b1e"
    assert papermint["based_on"] is None and data["styles"]["sakura"]["based_on"]["licence"]
    assert set(papermint["true_black"]) == {
        "window_bg",
        "surface_sunken",
        "surface_raised",
        "border",
    }
    assert list(data["accents"]) == [name.value for name in ACCENTS]
    assert [s["name"] for s in data["shortcuts"]] == [s.name for s in SHORTCUTS]
    keys = {row["key"] for row in data["settings"]}
    assert {setting.key for setting in ALL_SETTINGS} <= keys
    assert "backup/last_run" in keys  # settings Reset to defaults leaves are listed too
    theme = next(row for row in data["settings"] if row["key"] == "appearance/theme")
    assert theme == {
        "key": "appearance/theme",
        "default": "dark",
        "type": "choice",
        "choices": ["light", "dark", "system"],
        "reset_to_default": True,
    }
    assert data["icons"] and data["highlights"] and data["text_sizes"] and data["text_colours"]

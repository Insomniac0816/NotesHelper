"""Task 7.19, without the screen: reading each theme format, mapping it to the tokens,
the contrast fixes, storing imported styles, and backup and restore. The sample files are
in ``fixtures/themes/``."""

from __future__ import annotations

import json
import zipfile
from dataclasses import replace
from pathlib import Path

import pytest

from notes_helper.app import load_styles
from notes_helper.core import settings_defs
from notes_helper.core.theme_import import (
    OWN_ACCENT,
    ThemeFileError,
    Version,
    build_style,
    derive,
    export_text,
    new_name,
    opaque,
    parse_colour,
    read_theme,
    slug,
    strip_jsonc,
)
from notes_helper.core.theme_styles import (
    STYLES,
    AccentName,
    StyleName,
    contrast,
    imported_styles,
    make_readable,
    mix,
    readability_problems,
    resolve,
    set_imported_styles,
    style_of,
)
from notes_helper.core.theme_tokens import DARK
from notes_helper.db import connect
from notes_helper.db.backup import (
    DATABASE,
    FORMAT_VERSION,
    MANIFEST,
    Manifest,
    apply_pending_restore,
    create_backup,
    stage_restore,
)
from notes_helper.db.themes import ThemeStore, export_to, theme_choices
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings

THEMES = Path(__file__).resolve().parents[1] / "fixtures" / "themes"
SAMPLES = (
    "harbour-light.json",
    "ember.yaml",
    "lagoon-base24.yaml",
    "moss.json",
    "zevarix-asus.tokens.json",
    "zevarix-asus.json",
)


def _read(name: str) -> bytes:
    return (THEMES / name).read_bytes()


def _imported(name: str, style_name: str = "imported-sample"):  # type: ignore[no-untyped-def]
    theme = read_theme(_read(name), name)
    return theme, build_style(theme, style_name, name)


# Colours


def test_colours_in_every_hex_form() -> None:
    assert parse_colour("#abc") == ("#aabbcc", 1.0)
    assert parse_colour("1d1f21") == ("#1d1f21", 1.0)  # base16 writes no #
    assert parse_colour("#ABCDEF") == ("#abcdef", 1.0)
    colour, alpha = parse_colour("#11223380") or ("", 0.0)
    assert colour == "#112233" and alpha == pytest.approx(128 / 255)
    short = parse_colour("#1238") or ("", 0.0)
    assert short[0] == "#112233" and short[1] == pytest.approx(0x88 / 255)
    assert parse_colour("red") is None and parse_colour(12) is None and parse_colour("#12") is None


def test_alpha_is_drawn_onto_the_surface_under_it() -> None:
    assert opaque("#ff000080", "#000000") == mix("#ff0000", "#000000", 128 / 255)
    assert opaque("#00000000", "#ffffff") is None  # fully transparent: not a colour
    assert opaque("#123456", "#ffffff") == "#123456"


def test_jsonc_comments_and_trailing_commas() -> None:
    text = '{"a": "http://x//y", /* c */ "b": [1, 2,], // end\n}'
    assert json.loads(strip_jsonc(text)) == {"a": "http://x//y", "b": [1, 2]}


# Each format


@pytest.mark.parametrize("name", SAMPLES)
def test_each_sample_imports_as_a_readable_style(name: str) -> None:
    """Every agreed format: a style with both versions that passes 7.6's contrast check
    in Light and Dark, with every accent and with True black."""
    _theme, imported = _imported(name)
    style = imported.style
    set_imported_styles([style])
    assert style_of("imported-sample") is style
    for light in (True, False):
        for accent in AccentName:
            for black in (False, True):
                tokens = resolve(style.name, accent, light=light, true_black=black)
                assert readability_problems(tokens) == [], (light, accent, black)
                assert all(len(c) == 7 for c in tokens.colours().values())  # opaque
    assert resolve(style.name, AccentName.OWN, light=False, true_black=True).surface == "#000000"
    assert resolve(style.name, AccentName.OWN, light=True) is style.light


def test_vscode_theme_light_only() -> None:
    theme, imported = _imported("harbour-light.json")
    assert theme.kind == "VS Code theme" and theme.name == "Harbour Light"
    assert (theme.author, theme.licence) == ("Notes Helper sample", "MIT")
    assert [v.light for v in theme.versions] == [True]
    found = theme.versions[0].tokens
    assert found["surface"] == "#fbfaf7" and found["window_bg"] == "#eef0f2"
    # #3b8fd933 drawn onto the page
    assert found["accent_soft"] == mix("#3b8fd9", "#fbfaf7", 0x33 / 255)
    assert found["match_bg"] == mix("#f2c94c", "#fbfaf7", 0x66 / 255)
    style = imported.style
    assert imported.filled_from == {False: "Default"}  # the closest built-in style
    assert style.dark.colours() == STYLES[StyleName.DEFAULT].dark.colours()
    assert style.light.surface == "#fbfaf7" and style.light.text == "#2b3440"
    assert style.accent_light == OWN_ACCENT
    assert style.source is not None
    assert style.source.credit_line() == "From harbour-light.json · by Notes Helper sample · MIT"


def test_base16_classic_layout() -> None:
    theme, imported = _imported("ember.yaml")
    assert theme.kind == "base16 scheme" and theme.name == "Ember"
    assert [v.light for v in theme.versions] == [False]
    dark = imported.style.dark
    assert dark.surface == "#1c1714" and dark.surface_raised == "#28211c"
    assert dark.text == "#e6d9cc" and dark.accent == "#7fa7d9"
    assert dark.note_red == "#e5674f" and dark.danger == "#e5674f"
    assert False not in imported.filled_from and True in imported.filled_from


def test_base24_tinted_layout_uses_the_darker_backgrounds() -> None:
    theme, imported = _imported("lagoon-base24.yaml")
    assert theme.kind == "base24 scheme" and theme.name == "Lagoon"
    dark = imported.style.dark
    assert dark.window_bg == "#0a161c" == dark.surface_sunken  # base10
    assert dark.surface == "#0f1e26"


def test_own_format_fills_what_it_lacks_and_keeps_its_true_black() -> None:
    theme, imported = _imported("moss.json")
    assert theme.kind == "Notes Helper style" and theme.name == "Moss"
    assert {v.light for v in theme.versions} == {True, False}
    assert imported.filled_from == {}
    style = imported.style
    assert style.light.surface == "#f8faf5" and style.dark.accent == "#9fd18a"
    assert style.true_black.window_bg == "#080b08"
    assert style.description.startswith("A sample style")
    base = derive(theme.versions[1])
    assert "danger" not in base  # the file has no red: it comes from the closest style


@pytest.mark.parametrize("name", ["zevarix-asus.tokens.json", "zevarix-asus.json"])
def test_zevarix_palette_both_exports(name: str) -> None:
    theme, imported = _imported(name)
    assert theme.kind.startswith("Zevarix palette") and theme.name == "ASUS ROG Ally"
    assert {v.light for v in theme.versions} == {True, False}
    assert imported.filled_from == {}
    light = next(v for v in theme.versions if v.light).tokens
    # card, ground, panel, line, ink, ink-2, on-ink; the accent is an alias of ink
    assert (light["surface"], light["window_bg"], light["surface_raised"]) == (
        "#f8f8f8", "#ececec", "#dcdcdc"
    )  # fmt: skip
    assert light["text"] == light["accent"] == "#171717" and light["on_accent"] == "#ffffff"
    assert light["text_muted"] == "#4e4e4e" and light["border"] == "#cdcdcd"
    assert light["match_bg"] == "#f8edd3"  # status amber-bg
    dark = next(v for v in theme.versions if not v.light)
    assert dark.tokens["surface"] == "#232323" and dark.palette["blue"] == "#84adff"


def test_zevarix_dtcg_credit_and_picking_the_selected_palette() -> None:
    theme = read_theme(_read("zevarix-asus.tokens.json"), "themes.tokens.json")
    assert (theme.author, theme.licence) == ("Peder Klockmann", "MIT")
    data = json.loads(_read("zevarix-asus.tokens.json"))
    other = json.loads(json.dumps(data["palettes"]["rogally"]))
    other["light"]["interface"]["card"]["$value"] = {"colorSpace": "srgb", "components": [1, 1, 1]}
    other["$extensions"]["io.github.zevarix.themes"]["palette"]["label"] = "Other"
    data["palettes"] = {"other": other, "rogally": data["palettes"]["rogally"]}
    pack = json.dumps(data).encode()
    assert read_theme(pack, "pack.json").name == "ASUS ROG Ally"  # the pack's default
    data["$extensions"]["io.github.zevarix.themes"]["selectedPalette"] = {"id": "other"}
    chosen = read_theme(json.dumps(data).encode(), "pack.json")
    assert chosen.name == "Other"
    assert next(v for v in chosen.versions if v.light).tokens["surface"] == "#ffffff"


def test_zevarix_selected_palette_json() -> None:
    data = json.loads(_read("zevarix-asus.json"))
    single = {"palette": data["colorations"][0], "semantic": data["semantic"]}
    theme = read_theme(json.dumps(single).encode(), "rogally.json")
    assert theme.name == "ASUS ROG Ally" and len(theme.versions) == 2


def test_a_version_without_hues_takes_them_from_the_closest_style() -> None:
    version = Version(False, {"surface": "#202020", "text": "#eeeeee"}, {})
    made = derive(version)
    assert "note_red" not in made and made["note_white"] == "#eeeeee"


# Contrast


def test_failing_colours_move_by_the_smallest_step_and_are_listed() -> None:
    _theme, imported = _imported("harbour-light.json")
    fixes = {f.fix.token: f.fix for f in imported.fixes}
    muted = fixes["text_muted"]
    assert muted.old == "#9aa3ad"
    light = imported.style.light
    assert contrast(light.text_muted, light.surface) >= 4.5
    # A little less of a change would fail the check again (over a dark wallpaper).
    assert readability_problems(light) == []
    nearer = replace(light, text_muted=mix(muted.old, muted.new, 0.04))
    assert any(line.startswith("muted") for line in readability_problems(nearer))
    report = imported.report()
    assert "The file has no dark version, so it comes from Default." in report
    assert "Changed to be easier to read:" in report
    assert any("Muted text: #9aa3ad →" in line for line in report)


def test_colours_that_pass_are_left_as_they_are() -> None:
    result = make_readable(DARK, DARK)
    assert result.tokens is DARK and result.fixes == ()


def test_unreadable_colours_never_import_silently() -> None:
    grey = (
        b'{"type": "dark", "colors": '
        b'{"editor.background": "#777777", "editor.foreground": "#888888"}}'
    )
    imported = build_style(read_theme(grey, "grey.json"), "imported-grey", "grey.json")
    assert readability_problems(imported.style.dark) == []
    assert imported.report()  # the student is told


# Files that cannot be read


@pytest.mark.parametrize(
    ("data", "file_name", "says"),
    [
        (b"\xff\xfe\x00garbage", "x.json", "not a text file"),
        (b'{"hello": 1}', "x.json", "not a theme the app knows"),
        (b"just: [unclosed", "x.yaml", "not valid YAML"),
        (b'{"colors": {"editor.foreground": "#ffffff"}}', "x.json", "no background"),
        (b"", "x.yaml", "not a theme the app knows"),
        (b"x" * 3_000_000, "x.json", "too big"),
    ],
)
def test_a_file_that_cannot_be_read_gets_a_clear_message(
    data: bytes, file_name: str, says: str
) -> None:
    with pytest.raises(ThemeFileError, match=says):
        read_theme(data, file_name)


# VS Code themes split over files, and files that are not whole themes


def _theme_files(folder: Path, files: dict[str, object]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in files.items():
        (folder / name).write_text(json.dumps(content), encoding="utf-8")


_DEFAULTS = {"colors": {"editor.background": "#011627", "editor.foreground": "#d6deeb"}}
_TOKENS_ONLY = {
    "name": "Night Owl",
    "type": "dark",
    "include": "./dark_defaults.json",
    "tokenColors": [{"scope": "comment", "settings": {"foreground": "#637777"}}],
}


def test_a_vscode_theme_that_includes_its_colours_imports_from_its_folder(
    tmp_path: Path,
) -> None:
    """As Night Owl does: token_colors.json names dark_defaults.json for its colours."""
    themes = tmp_path / "extension" / "themes"
    _theme_files(themes, {"token_colors.json": _TOKENS_ONLY, "dark_defaults.json": _DEFAULTS})
    style = ThemeStore(tmp_path / "data").import_file(themes / "token_colors.json", []).style
    assert style.label == "Night Owl"  # the including file's name and type win
    assert style.dark.surface == "#011627" and style.dark.text == "#d6deeb"


def test_own_colours_win_over_included_ones() -> None:
    theme = dict(_TOKENS_ONLY, colors={"editor.background": "#101010"})
    read = read_theme(
        json.dumps(theme).encode(), "t.json", include=lambda _n: json.dumps(_DEFAULTS).encode()
    )
    tokens = read.versions[0].tokens
    assert tokens["surface"] == "#101010" and tokens["text"] == "#d6deeb"


def test_an_included_file_that_is_missing_or_outside_the_folder_is_explained(
    tmp_path: Path,
) -> None:
    themes = tmp_path / "themes"
    _theme_files(themes, {"token_colors.json": _TOKENS_ONLY})
    _theme_files(tmp_path, {"dark_defaults.json": _DEFAULTS})  # one folder up: not read
    escaping = dict(_TOKENS_ONLY, include="../dark_defaults.json")
    _theme_files(themes, {"escaping.json": escaping})
    store = ThemeStore(tmp_path / "data")
    for name in ("token_colors.json", "escaping.json"):
        with pytest.raises(ThemeFileError, match="takes its window colours from"):
            store.import_file(themes / name, [])


def test_a_syntax_only_file_says_to_pick_the_main_theme_file() -> None:
    colorizer = {"type": "dark", "tokenColors": [], "semanticTokenColors": {}}
    with pytest.raises(ThemeFileError, match="only holds the colours for code"):
        read_theme(json.dumps(colorizer).encode(), "colorizer.json")


def test_a_see_through_theme_says_so() -> None:
    clear = {"type": "dark", "colors": {"editor.background": "#00000000"}}
    with pytest.raises(ThemeFileError, match="see-through"):
        read_theme(json.dumps(clear).encode(), "transparent.json")


# VS Code extensions: which file is the theme


def _extension(root: Path) -> Path:
    """An extension like Night Owl and Andromeda together: two real themes (one whose
    colours are in an included file), a listed colorizer with code colours only, and a
    translated display name. Returns its folder."""
    themes = root / "ext" / "themes"
    _theme_files(
        themes,
        {
            "plain.json": {"type": "dark", "colors": {"editor.background": "#202020",
                                                      "editor.foreground": "#eeeeee"}},
            "token_colors.json": _TOKENS_ONLY,
            "dark_defaults.json": _DEFAULTS,
            "colorizer.json": {"type": "dark", "tokenColors": []},
        },
    )  # fmt: skip
    package = {
        "displayName": "%displayName%",
        "contributes": {
            "themes": [
                {"label": "Plain Dark", "uiTheme": "vs-dark", "path": "./themes/plain.json"},
                {"label": "%owl%", "uiTheme": "vs-dark", "path": "./themes/token_colors.json"},
                {"label": "Colorizer", "uiTheme": "vs-dark", "path": "./themes/colorizer.json"},
                {"label": "Outside", "path": "../outside.json"},
            ]
        },
    }
    words = {"displayName": "Owl Pack", "owl": "Night Owl+"}
    _theme_files(themes.parent, {"package.json": package, "package.nls.json": words})
    return themes.parent


def test_picking_package_json_lists_the_real_themes_by_their_vscode_names(
    tmp_path: Path,
) -> None:
    ext = _extension(tmp_path)
    choices = theme_choices(ext / "package.json")
    assert choices.extension == "Owl Pack"  # from package.nls.json
    # No colorizer (code colours only), nothing outside the extension's folder.
    assert [(c.label, c.file.name, c.light) for c in choices.themes] == [
        ("Plain Dark", "plain.json", False),
        ("Night Owl+", "token_colors.json", False),
    ]


def test_picking_any_file_of_an_extension_leads_to_its_theme(tmp_path: Path) -> None:
    themes = _extension(tmp_path) / "themes"
    labels = {
        name: [c.label for c in theme_choices(themes / name).themes]
        for name in ("plain.json", "token_colors.json", "dark_defaults.json", "colorizer.json")
    }
    assert labels == {
        "plain.json": ["Plain Dark"],
        "token_colors.json": ["Night Owl+"],
        "dark_defaults.json": ["Night Owl+"],  # the theme that includes it
        "colorizer.json": ["Plain Dark", "Night Owl+"],  # part of no theme: all of them
    }
    owl = theme_choices(themes / "dark_defaults.json").themes[0]
    style = ThemeStore(tmp_path / "data").import_file(owl.file, [], owl.label).style
    assert style.label == "Night Owl+" and style.dark.surface == "#011627"


def test_a_file_outside_an_extension_has_no_choices(tmp_path: Path) -> None:
    assert theme_choices(THEMES / "harbour-light.json").themes == ()
    _theme_files(tmp_path, {"package.json": {"name": "not-a-theme"}, "x.json": {}})
    assert theme_choices(tmp_path / "x.json").themes == ()


# Names and the setting


def test_names_are_slugs_and_unique() -> None:
    assert slug("Tokyo Night (Storm) ✨") == "tokyo-night-storm"
    assert slug("☃") == "theme"
    assert new_name("Ember", []) == "imported-ember"
    assert new_name("Ember", ["imported-ember", "imported-ember-2"]) == "imported-ember-3"


def test_the_style_setting_reads_imported_names() -> None:
    parse = settings_defs.STYLE.parse
    assert parse("papermint") is StyleName.PAPERMINT
    assert parse("imported-ember-2") == "imported-ember-2"
    assert parse("solarized") is None and parse("imported-") is None


# Export


def test_export_and_import_again_gives_the_same_colours(tmp_path: Path) -> None:
    sakura = STYLES[StyleName.SAKURA]
    path = export_to(sakura, tmp_path / "sakura")
    assert path.name == "sakura.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["kind"] == "notes-helper-style" and data["licence"] == "MIT"
    assert data["based_on"]["scheme"] == "Rosé Pine"
    again = build_style(read_theme(path.read_bytes(), path.name), "imported-sakura", path.name)
    assert again.fixes == () and again.filled_from == {}
    assert again.style.light.colours() == sakura.light.colours()
    assert again.style.dark.colours() == sakura.dark.colours()
    assert again.style.true_black == sakura.true_black
    assert again.style.source is not None and again.style.source.author.startswith("Copyright")


# Storing


def test_store_import_rename_remove_and_load(tmp_path: Path) -> None:
    themes = ThemeStore(tmp_path)
    first = themes.import_file(THEMES / "ember.yaml", []).style
    second = themes.import_file(THEMES / "ember.yaml", [first.name]).style
    assert (first.name, second.name) == ("imported-ember", "imported-ember-2")
    assert themes.path(first.name).is_file()
    renamed = themes.rename(second, "  My ember  ")
    loaded = themes.load()
    assert [s.name for s in loaded.styles] == ["imported-ember", "imported-ember-2"]
    assert loaded.styles[1].label == "My ember" == renamed.label
    assert loaded.styles[0].dark == first.dark  # the colours as imported, fixes kept
    assert loaded.styles[0].source == first.source
    themes.remove(first.name)
    assert [s.name for s in themes.load().styles] == ["imported-ember-2"]


def test_a_style_that_fails_to_load_falls_back_to_default(qapp: object, tmp_path: Path) -> None:
    themes = ThemeStore(tmp_path)
    style = themes.import_file(THEMES / "moss.json", []).style
    prefs = AppSettings()
    prefs.set(store.STYLE, style.name)
    assert load_styles(tmp_path, prefs).styles and prefs.get(store.STYLE) == style.name
    themes.path(style.name).write_text("{ broken", encoding="utf-8")
    loaded = load_styles(tmp_path, prefs)
    assert loaded.failed == (f"{style.name}.json",) and imported_styles() == ()
    assert prefs.get(store.STYLE) is StyleName.DEFAULT


def test_a_missing_style_reads_as_default() -> None:
    assert style_of("imported-gone").name is StyleName.DEFAULT
    assert resolve("imported-gone", AccentName.OWN, light=False) is DARK


# Backup and restore


def test_backup_and_restore_bring_imported_styles_back(tmp_path: Path) -> None:
    library = tmp_path / "lib"
    library.mkdir()
    connect(library / DATABASE).close()
    style = ThemeStore(library).import_file(THEMES / "lagoon-base24.yaml", []).style
    made = create_backup(library, tmp_path / "b.zip")
    with zipfile.ZipFile(made) as archive:
        assert f"themes/{style.name}.json" in archive.namelist()
        manifest = Manifest.from_json(archive.read(MANIFEST).decode())
    assert manifest.format == FORMAT_VERSION  # an app without themes says it is too new
    fresh = tmp_path / "fresh"
    fresh.mkdir()
    connect(fresh / DATABASE).close()
    stage_restore(made, fresh)
    result = apply_pending_restore(fresh)
    assert result is not None and result.restored is not None
    loaded = ThemeStore(fresh).load()
    assert [s.name for s in loaded.styles] == [style.name]
    assert loaded.styles[0].dark == style.dark
    assert export_text(loaded.styles[0]) == export_text(style)

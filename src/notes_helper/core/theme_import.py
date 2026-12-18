"""Import themes (task 7.19), free of Qt and of file access: the caller reads the file.

Three formats are read:

- a VS Code colour theme (``.json``, comments and trailing commas allowed): its ``colors``
  (workbench colours) and ``type`` (light or dark). A theme that takes its colours from
  another file (``"include": "./dark_defaults.json"``) gets them through ``include``, a
  callback the caller gives to read that file;
- a base16 or base24 scheme (``.yaml``): the old layout (``scheme``, ``base00: "1d1f21"``)
  and the tinted-theming one (``system``, ``variant``, ``palette``);
- the app's own format (``.json``), as ``export_style`` writes it and as a style sits in
  ``docs/design/tokens.json`` (``label``, ``light``, ``dark``, ``true_black``);
- a Zevarix palette (themes.zevarix.com, ``.json``): its DTCG design tokens export
  (``palettes.<id>.<mode>.interface``, ``status.<mode>``, values as
  ``{"hex": ...}`` objects or ``{alias}`` references) and its JSON export
  (``colorations[]`` and ``semantic``). A file holding a whole pack gives the palette it
  marks as selected, else its default, else its first.

Every colour is mapped to the theme tokens by role, as task 7.6 did by hand: surfaces,
text, accent, note colours, highlights and search matches. A colour with an alpha channel
is drawn onto the surface it sits on (the page surface onto black or white), so every
token is opaque; window transparency is not imported. A file with only a light or only a
dark version gets the other from the built-in style closest to it, and tokens the file
lacks come from that style too. Last, ``make_readable`` fixes what fails the contrast
check, and the fixes are listed for the student.
"""

from __future__ import annotations

import json
import re
import unicodedata
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, dataclass, fields, replace
from typing import Any, Final

import yaml

from notes_helper.core.theme_styles import (
    STYLES,
    TRUE_BLACK_SURFACE,
    Fix,
    Source,
    Style,
    TrueBlack,
    contrast,
    distance,
    luminance,
    make_readable,
    mix,
    with_colours,
)
from notes_helper.core.theme_tokens import ThemeTokens

FORMAT: Final = "notes-helper-style"  # the ``kind`` of the app's own format
FORMAT_VERSION: Final = 1
OWN_ACCENT: Final = "Accent"  # an imported style's own accent, in the Accent row
MAX_FILE_BYTES: Final = 2_000_000  # a theme is a few kilobytes; bigger is not a theme
FILE_FILTER: Final = "Theme files (*.json *.jsonc *.yaml *.yml);;All files (*)"

NOT_READABLE: Final = "This file can't be read as a theme: {detail}"
UNKNOWN_FORMAT: Final = (
    "This file is not a theme the app knows. It reads VS Code colour themes (.json), "
    "base16 and base24 schemes (.yaml), Zevarix palettes (DTCG or JSON) and styles "
    "exported from Notes Helper (.json)."
)
NO_COLOURS: Final = "This theme has no background and text colours the app can use."
SYNTAX_ONLY: Final = (
    "This VS Code file only holds the colours for code (syntax highlighting), not the "
    "window colours the app needs. Pick the theme's main file instead: the one with a "
    '"colors" section, listed under "themes" in the extension\'s package.json.'
)
INCLUDE_MISSING: Final = (
    "This VS Code theme takes its window colours from {file}, which isn't next to it. "
    "Import it straight from the extension's themes folder, where both files are."
)
SEE_THROUGH: Final = (
    "This theme is see-through: its page has no colour of its own, so the desktop shows "
    "through it. The app can't import window transparency yet."
)
MAX_INCLUDES: Final = 4  # an include of an include of ...

TOKEN_NAMES: Final = tuple(
    f.name for f in fields(ThemeTokens) if f.name not in {"name", "scrim_opacity", "panels"}
)
# Readable names for the colours, for the list of fixes.
TOKEN_LABELS: Final = {
    "window_bg": "Window background",
    "surface": "Page",
    "surface_sunken": "Blocks and fields",
    "surface_raised": "Chips and buttons",
    "border": "Borders",
    "toolbar_bg": "Edit bar",
    "toolbar_border": "Edit bar outline",
    "text": "Text",
    "text_muted": "Muted text",
    "accent": "Accent",
    "on_accent": "Text on the accent",
    "accent_soft": "Selection",
    "danger": "Warnings",
    "match_bg": "Search matches",
    "match_current_bg": "Current search match",
    "on_match_current": "Text on the current match",
    "changed_mark": "Changed-row mark",
    "note_white": "Plain note text",
    "note_blue": "Blue note text",
    "note_green": "Green note text",
    "note_yellow": "Yellow note text",
    "note_red": "Red note text",
    "highlight_yellow": "Yellow highlight",
    "highlight_green": "Green highlight",
    "highlight_blue": "Blue highlight",
    "highlight_pink": "Pink highlight",
    "highlight_orange": "Orange highlight",
    "study_right": "Right answer",
    "study_wrong": "Wrong answer",
    "scrim": "Pop-up shade",
}

Colours = dict[str, str]  # token or palette name -> #rrggbb


class ThemeFileError(Exception):
    """A file that cannot be imported; the message is for the student."""


@dataclass(frozen=True)
class Version:
    """One version (light or dark) as the file gives it: tokens it names, and the plain
    hues (red, green, ...) the other tokens are made from."""

    light: bool
    tokens: Colours
    palette: Colours


@dataclass(frozen=True)
class ThemeFile:
    """A theme file, read."""

    kind: str  # "VS Code theme", "base16 scheme", "base24 scheme" or "Notes Helper style"
    name: str
    author: str
    licence: str
    versions: tuple[Version, ...]  # one or two, at most one of each
    description: str = ""
    true_black: TrueBlack | None = None  # the app's own format only


@dataclass(frozen=True)
class VersionFix:
    light: bool
    fix: Fix


@dataclass(frozen=True)
class Imported:
    """An imported style and what the student is told about it."""

    style: Style
    kind: str
    filled_from: dict[bool, str]  # version (light?) -> the built-in style it came from
    fixes: tuple[VersionFix, ...]
    fell_back: tuple[bool, ...] = ()  # versions whose colours could not be made readable

    def report(self, limit: int = 8) -> list[str]:
        """What the student is told, line by line."""
        lines: list[str] = []
        for light, base in sorted(self.filled_from.items()):
            version = "light" if light else "dark"
            lines.append(f"The file has no {version} version, so it comes from {base}.")
        for light in self.fell_back:
            version = "Light" if light else "Dark"
            lines.append(f"{version}: the colours could not be made readable, so a built-in "
                         "style's were used.")  # fmt: skip
        fixes = [f for f in self.fixes if f.light not in self.fell_back]
        if fixes:
            lines.append("Changed to be easier to read:")
            for item in fixes[:limit]:
                version = "Light" if item.light else "Dark"
                label = TOKEN_LABELS.get(item.fix.token, item.fix.token)
                lines.append(f"• {version} · {label}: {item.fix.old} → {item.fix.new}")
            if len(fixes) > limit:
                lines.append(f"…and {len(fixes) - limit} more.")
        return lines


# Colours


_HEX: Final = re.compile(r"#?([0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")


def parse_colour(value: object) -> tuple[str, float] | None:
    """``#rgb``, ``#rgba``, ``#rrggbb`` or ``#rrggbbaa`` (the ``#`` optional, as base16
    writes them) as ``(#rrggbb, alpha)``; None for anything else."""
    if not isinstance(value, str):
        return None
    match = _HEX.fullmatch(value.strip())
    if match is None:
        return None
    digits = match.group(1).lower()
    if len(digits) <= 4:
        digits = "".join(c * 2 for c in digits)
    alpha = int(digits[6:8], 16) / 255 if len(digits) == 8 else 1.0
    return "#" + digits[:6], alpha


def opaque(value: object, under: str) -> str | None:
    """``value`` drawn onto ``under``; None if it is not a colour or fully transparent."""
    parsed = parse_colour(value)
    if parsed is None or parsed[1] <= 0.0:
        return None
    colour, alpha = parsed
    return colour if alpha >= 1.0 else mix(colour, under, alpha)


def _best_on(background: str, choices: Iterable[str]) -> str:
    """The first of ``choices`` that reads on ``background`` (4.5:1), else the one that
    reads best."""
    options = list(choices)
    for choice in options:
        if contrast(choice, background) >= 4.5:
            return choice
    return max(options, key=lambda c: contrast(c, background))


# Reading the formats


Include = Callable[[str], bytes | None]
"""``include(name)``: the bytes of the file a VS Code theme includes, or None."""


def read_theme(data: bytes, file_name: str, include: Include | None = None) -> ThemeFile:
    """Read a theme file's ``data``; ``file_name`` names it and picks the format.
    ``include`` reads a file a VS Code theme includes (none: includes are not followed)."""
    if len(data) > MAX_FILE_BYTES:
        raise ThemeFileError(NOT_READABLE.format(detail="it is too big to be a theme"))
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ThemeFileError(NOT_READABLE.format(detail="it is not a text file")) from error
    stem = re.sub(r"\.(jsonc?|ya?ml)$", "", file_name, flags=re.IGNORECASE) or file_name
    if file_name.lower().endswith((".yaml", ".yml")):
        content = _load_yaml(text)
    else:
        content = _load_json(text)
        if content is None:  # not JSON: perhaps a scheme saved under another name
            content = _load_yaml(text, quiet=True)
    if not isinstance(content, dict):
        raise ThemeFileError(UNKNOWN_FORMAT)
    content = _with_included(content, include)
    if _is_own(content):
        return _read_own(content, stem)
    if _is_zevarix(content):
        return _read_zevarix(content, stem)
    if _is_base16(content):
        return _read_base16(content, stem)
    if isinstance(content.get("colors"), dict):
        return _read_vscode(content, stem)
    if isinstance(content.get("include"), str):
        raise ThemeFileError(INCLUDE_MISSING.format(file=content["include"].lstrip("./")))
    if "tokenColors" in content or "semanticTokenColors" in content:
        raise ThemeFileError(SYNTAX_ONLY)
    raise ThemeFileError(UNKNOWN_FORMAT)


def _with_included(content: dict[str, Any], include: Include | None) -> dict[str, Any]:
    """A VS Code theme with the ``colors`` (and ``type``) of the files it includes under
    its own; the theme's own win. Unchanged when nothing is included or readable."""
    seen: set[str] = set()
    merged = content
    while include is not None and len(seen) < MAX_INCLUDES:
        name = merged.get("include")
        if not isinstance(name, str) or name in seen:
            break
        seen.add(name)
        data = include(name)
        if data is None:
            break
        try:
            included = _load_json(data.decode("utf-8-sig"))
        except UnicodeDecodeError:
            break
        if not isinstance(included, dict):
            break
        colours = {**_dict(included.get("colors")), **_dict(merged.get("colors"))}
        merged = {**included, **merged, "colors": colours}
        merged["include"] = included.get("include")  # follow the next one, if any
    return merged


def _load_yaml(text: str, *, quiet: bool = False) -> object:
    try:
        return yaml.safe_load(text)
    except yaml.YAMLError as error:
        if quiet:
            return None
        detail = "it is not valid YAML"
        mark = getattr(error, "problem_mark", None)
        if mark is not None:
            detail += f" (line {mark.line + 1})"
        raise ThemeFileError(NOT_READABLE.format(detail=detail)) from error


def strip_jsonc(text: str) -> str:
    """JSON with comments and trailing commas (as VS Code writes themes) as plain JSON."""
    out: list[str] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == '"':
            j = i + 1
            while j < n and text[j] != '"':
                j += 2 if text[j] == "\\" else 1
            out.append(text[i : j + 1])
            i = j + 1
        elif text.startswith("//", i):
            end = text.find("\n", i)
            i = n if end < 0 else end
        elif text.startswith("/*", i):
            end = text.find("*/", i + 2)
            i = n if end < 0 else end + 2
        else:
            out.append(c)
            i += 1
    return re.sub(r",(\s*[}\]])", r"\1", "".join(out))


def _load_json(text: str) -> object:
    try:
        return json.loads(strip_jsonc(text))
    except ValueError:
        return None


def _text(content: Mapping[str, Any], *keys: str) -> str:
    for key in keys:
        value = content.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()[:200]
        if isinstance(value, dict):  # npm-style {"name": ...}
            name = value.get("name")
            if isinstance(name, str) and name.strip():
                return name.strip()[:200]
    return ""


# The app's own format


def _is_own(content: Mapping[str, Any]) -> bool:
    if content.get("kind") == FORMAT:
        return True
    return any(
        isinstance(content.get(v), dict) and "surface" in content[v] for v in ("light", "dark")
    )


def _read_own(content: Mapping[str, Any], stem: str) -> ThemeFile:
    versions: list[Version] = []
    for key, light in (("light", True), ("dark", False)):
        given = content.get(key)
        if not isinstance(given, dict):
            continue
        surface = opaque(given.get("surface"), "#ffffff" if light else "#000000")
        if surface is None:
            continue
        tokens: Colours = {"surface": surface}
        for name in TOKEN_NAMES:
            colour = opaque(given.get(name), surface)
            if colour is not None and name != "surface":
                tokens[name] = colour
        versions.append(Version(light, tokens, {}))
    if not versions:
        raise ThemeFileError(NO_COLOURS)
    based_on = content.get("based_on")
    credit = based_on if isinstance(based_on, dict) else {}
    true_black = None
    black = content.get("true_black")
    if isinstance(black, dict):
        values = [opaque(black.get(f.name), "#000000") for f in fields(TrueBlack)]
        if all(values):
            true_black = TrueBlack(*(v for v in values if v is not None))
    return ThemeFile(
        "Notes Helper style",
        _text(content, "label", "name") or stem,
        _text(content, "author") or _text(credit, "copyright"),
        _text(content, "licence", "license") or _text(credit, "licence"),
        tuple(versions),
        description=_text(content, "description"),
        true_black=true_black,
    )


# VS Code extensions


@dataclass(frozen=True)
class ListedTheme:
    """A theme a VS Code extension's ``package.json`` lists under ``contributes.themes``:
    the name VS Code shows, and its file as written there (relative to the package)."""

    label: str
    path: str
    light: bool | None  # from ``uiTheme``: "vs" light, "vs-dark" or "hc-black" dark


def extension_themes(
    data: bytes, words: Mapping[str, object] | None = None
) -> tuple[str, list[ListedTheme]]:
    """The extension's name and the themes its ``package.json`` (``data``) lists; no
    themes for anything else. A name written ``%key%`` is looked up in ``words`` (its
    ``package.nls.json``), and left out if it is not there."""

    def say(text: str) -> str:
        if len(text) > 2 and text.startswith("%") and text.endswith("%"):
            found = (words or {}).get(text[1:-1])
            return found.strip()[:200] if isinstance(found, str) else ""
        return text

    try:
        content = _load_json(data.decode("utf-8-sig"))
    except UnicodeDecodeError:
        return "", []
    if not isinstance(content, dict):
        return "", []
    listed: list[ListedTheme] = []
    themes = _dict(content.get("contributes")).get("themes")
    for entry in themes if isinstance(themes, list) else []:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            continue
        ui = str(entry.get("uiTheme", "")).lower()
        light = True if ui in {"vs", "hc-light"} else False if ui else None
        label = say(_text(entry, "label")) or say(_text(entry, "id"))
        listed.append(ListedTheme(label or entry["path"].rsplit("/", 1)[-1], entry["path"], light))
    return say(_text(content, "displayName")) or say(_text(content, "name")), listed


# Zevarix

_ZEVARIX: Final = "io.github.zevarix.themes"  # its key in DTCG ``$extensions``
# Zevarix's interface and status colour names for each token.
_ZEVARIX_TOKENS: Final = {
    "window_bg": "ground",
    "surface": "card",
    "surface_sunken": "ground",
    "surface_raised": "panel",
    "border": "line",
    "text": "ink",
    "text_muted": "ink-2",
    "accent": "accent",  # an alias of ink: Zevarix palettes use the ink as their accent
    "on_accent": "on-ink",
    "danger": "red",
    "changed_mark": "green",
    "match_bg": "amber-bg",
    "match_current_bg": "amber",
}
_ZEVARIX_HUES: Final = {"red": "red", "green": "green", "yellow": "amber", "blue": "info"}


def _dict(value: object) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _zevarix_extension(content: Mapping[str, Any]) -> dict[str, Any]:
    return _dict(_dict(content.get("$extensions")).get(_ZEVARIX))


def _is_zevarix(content: Mapping[str, Any]) -> bool:
    if _zevarix_extension(content):
        return True
    palettes = content.get("palettes")
    if isinstance(palettes, dict) and isinstance(content.get("status"), dict):
        return True
    colorations = content.get("colorations")
    return isinstance(colorations, list) or (
        isinstance(content.get("palette"), dict) and isinstance(content.get("semantic"), dict)
    )


def _pick(palettes: Mapping[str, Any], *wanted: object) -> tuple[str, dict[str, Any]]:
    """The palette named by the first of ``wanted`` that is there, else the first one."""
    for name in wanted:
        if isinstance(name, dict):
            name = name.get("id")
        if isinstance(name, str) and isinstance(palettes.get(name), dict):
            return name, palettes[name]
    for name, palette in palettes.items():
        if isinstance(palette, dict) and not str(name).startswith("$"):
            return str(name), palette
    raise ThemeFileError(NO_COLOURS)


def _token_value(content: Mapping[str, Any], value: object, depth: int = 0) -> object:
    """A DTCG token's ``$value`` as a colour string: an ``{a.b.c}`` reference followed,
    a colour object as its ``hex`` (or its sRGB ``components``)."""
    if isinstance(value, str) and value.startswith("{") and value.endswith("}") and depth < 8:
        node: object = content
        for part in value[1:-1].split("."):
            node = node.get(part) if isinstance(node, dict) else None
        if isinstance(node, dict):
            return _token_value(content, node.get("$value"), depth + 1)
        return None
    if isinstance(value, dict):
        if isinstance(value.get("hex"), str):
            return value["hex"]
        parts = value.get("components")
        if (
            isinstance(parts, list)
            and len(parts) == 3
            and value.get("colorSpace", "srgb") == "srgb"
        ):
            try:
                channels = [round(min(max(float(c), 0.0), 1.0) * 255) for c in parts]
            except (TypeError, ValueError):
                return None
            return "#" + "".join(f"{c:02x}" for c in channels)
        return None
    return value


def _tokens_in(content: Mapping[str, Any], group: object) -> dict[str, object]:
    """A DTCG group's colours by name (``$``-keys left out), or a plain JSON object's."""
    if not isinstance(group, dict):
        return {}
    found: dict[str, object] = {}
    for name, token in group.items():
        if str(name).startswith("$"):
            continue
        value = token.get("$value") if isinstance(token, dict) else token
        found[str(name)] = _token_value(content, value)
    return found


def _read_zevarix(content: Mapping[str, Any], stem: str) -> ThemeFile:
    extension = _zevarix_extension(content)
    pack = _dict(extension.get("pack"))
    selected = extension.get("selectedPalette")
    default = pack.get("defaultColoration", content.get("defaultColoration"))
    status: Mapping[str, Any] = {}
    if isinstance(content.get("palettes"), dict):  # DTCG
        kind = "Zevarix palette (DTCG)"
        _id, palette = _pick(content["palettes"], selected, default)
        status = _dict(content.get("status"))

        def interface(mode: str) -> dict[str, object]:
            group = palette.get(mode)
            return _tokens_in(content, group.get("interface") if isinstance(group, dict) else None)

        info = _dict(_zevarix_extension(palette).get("palette"))
        label = _text(info, "label", "inspiration")
    else:  # JSON
        kind = "Zevarix palette (JSON)"
        if isinstance(content.get("palette"), dict):
            palette = content["palette"]
        else:
            listed = content.get("colorations") or []
            by_id = {str(c.get("id", n)): c for n, c in enumerate(listed) if isinstance(c, dict)}
            _id, palette = _pick(by_id, content.get("selectedPalette"), default)
        status = _dict(content.get("semantic"))

        def interface(mode: str) -> dict[str, object]:
            return _tokens_in(content, palette.get(mode))

        label = _text(palette, "label", "inspiration")
    versions: list[Version] = []
    for mode, light in (("light", True), ("dark", False)):
        colours = interface(mode)
        colours.update(
            {k: v for k, v in _tokens_in(content, status.get(mode)).items() if k not in colours}
        )
        if "accent" not in colours or colours["accent"] is None:
            colours["accent"] = colours.get("ink")
        surface = opaque(colours.get("card"), "#ffffff" if light else "#000000")
        if surface is None or opaque(colours.get("ink"), surface) is None:
            continue
        tokens: Colours = {}
        for token, name in _ZEVARIX_TOKENS.items():
            colour = opaque(colours.get(name), surface)
            if colour is not None:
                tokens[token] = colour
        palette_hues: Colours = {}
        for hue, name in _ZEVARIX_HUES.items():
            colour = opaque(colours.get(name), surface)
            if colour is not None:
                palette_hues[hue] = colour
        versions.append(Version(light, tokens, palette_hues))
    if not versions:
        raise ThemeFileError(NO_COLOURS)
    licence = _dict(extension.get("license"))
    holder = re.search(
        r"Copyright \(c\)\s*(?:\d{4}(?:-\d{4})?\s*)?(.+)", str(licence.get("text", ""))
    )
    return ThemeFile(
        kind,
        label or _text(pack, "name") or stem,
        holder.group(1).strip()[:200] if holder else "",
        _text(licence, "id"),
        tuple(versions),
    )


# base16 and base24


_BASE16: Final = tuple(f"base0{c}" for c in "0123456789ABCDEF")
_BASE24: Final = tuple(f"base1{c}" for c in "01234567")


def _base_palette(content: Mapping[str, Any]) -> dict[str, object]:
    palette = content.get("palette")
    source = palette if isinstance(palette, dict) else content
    # Keys are written base0A or base0a.
    return {str(k)[:4].lower() + str(k)[4:].upper(): v for k, v in source.items()}


def _is_base16(content: Mapping[str, Any]) -> bool:
    palette = _base_palette(content)
    return all(parse_colour(palette.get(key)) for key in _BASE16)


def _read_base16(content: Mapping[str, Any], stem: str) -> ThemeFile:
    raw = _base_palette(content)
    base: Colours = {}
    for key in (*_BASE16, *_BASE24):
        parsed = parse_colour(raw.get(key))
        if parsed is not None:
            base[key] = parsed[0]  # schemes have no transparency
    is24 = all(key in base for key in _BASE24) or content.get("system") == "base24"
    variant = str(content.get("variant", "")).lower()
    light = (
        variant == "light"
        if variant in {"light", "dark"}
        else luminance(base["base00"]) > luminance(base["base05"])
    )
    tokens: Colours = {
        "surface": base["base00"],
        "surface_raised": base["base01"],
        "border": base["base02"],
        "accent_soft": base["base02"],
        "text_muted": base["base04"],
        "text": base["base05"],
        "accent": base["base0D"],
        "danger": base["base08"],
        "changed_mark": base["base0B"],
        "match_current_bg": base["base0A"],
        "note_red": base["base08"],
        "note_yellow": base["base0A"],
        "note_green": base["base0B"],
        "note_blue": base["base0D"],
    }
    if is24 and "base10" in base:  # base24's darker backgrounds
        tokens["window_bg"] = base["base10"]
        tokens["surface_sunken"] = base["base10"]
    palette: Colours = {
        "red": base["base08"],
        "orange": base["base09"],
        "yellow": base["base0A"],
        "green": base["base0B"],
        "cyan": base["base0C"],
        "blue": base["base0D"],
        "magenta": base["base0E"],
    }
    return ThemeFile(
        "base24 scheme" if is24 else "base16 scheme",
        _text(content, "name", "scheme") or stem,
        _text(content, "author"),
        _text(content, "licence", "license"),
        (Version(light, tokens, palette),),
        description=_text(content, "description"),
    )


# VS Code


# Workbench colour keys for each token, the best first.
_VSCODE_TOKENS: Final = {
    "window_bg": ("sideBar.background", "activityBar.background", "panel.background"),
    "surface_sunken": ("input.background", "editorGroupHeader.tabsBackground"),
    "surface_raised": (
        "editorWidget.background",
        "dropdown.background",
        "quickInput.background",
        "list.hoverBackground",
    ),
    "border": (
        "panel.border",
        "editorGroup.border",
        "sideBar.border",
        "input.border",
        "widget.border",
        "contrastBorder",
    ),
    "text": ("editor.foreground", "foreground"),
    "text_muted": (
        "descriptionForeground",
        "tab.inactiveForeground",
        "editorLineNumber.activeForeground",
    ),
    "accent": (
        "textLink.foreground",
        "focusBorder",
        "button.background",
        "activityBarBadge.background",
        "progressBar.background",
    ),
    "accent_soft": (
        "list.activeSelectionBackground",
        "list.inactiveSelectionBackground",
        "editor.selectionBackground",
    ),
    "danger": ("errorForeground", "editorError.foreground", "terminal.ansiRed"),
    "match_bg": ("editor.findMatchHighlightBackground",),
    "match_current_bg": ("editor.findMatchBackground",),
    "changed_mark": (
        "editorGutter.modifiedBackground",
        "gitDecoration.modifiedResourceForeground",
    ),
}
_VSCODE_HUES: Final = ("red", "green", "yellow", "blue", "magenta", "cyan")


def _read_vscode(content: Mapping[str, Any], stem: str) -> ThemeFile:
    colors = content["colors"]
    kind = str(content.get("type", "")).lower()
    background = parse_colour(colors.get("editor.background"))
    if kind in {"light", "vs", "hclight"}:
        light = True
    elif kind in {"dark", "vs-dark", "hc", "hc-black", "hcdark"}:
        light = False
    elif background is not None:
        light = luminance(background[0]) > 0.4
    else:
        light = False
    surface = opaque(colors.get("editor.background"), "#ffffff" if light else "#000000")
    if surface is None:
        raise ThemeFileError(SEE_THROUGH if background is not None else NO_COLOURS)
    tokens: Colours = {"surface": surface}
    for token, keys in _VSCODE_TOKENS.items():
        for key in keys:
            colour = opaque(colors.get(key), surface)
            if colour is not None:
                tokens[token] = colour
                break
    palette: Colours = {}
    for hue in _VSCODE_HUES:
        name = hue.capitalize()
        # A dark theme's bright ANSI colours read better as text; a light theme's plain ones.
        order: tuple[str, ...] = (f"terminal.ansi{name}",) if light else ()
        order += (f"terminal.ansiBright{name}", f"terminal.ansi{name}")
        for key in order:
            colour = opaque(colors.get(key), surface)
            if colour is not None:
                palette[hue] = colour
                break
    warning = opaque(colors.get("editorWarning.foreground"), surface)
    if warning is not None:
        palette["orange"] = warning
    for hue, token in (("red", "note_red"), ("green", "note_green"), ("blue", "note_blue")):
        if hue in palette:
            tokens[token] = palette[hue]
    if "yellow" in palette:
        tokens["note_yellow"] = palette["yellow"]
    if "text" not in tokens:
        raise ThemeFileError(NO_COLOURS)
    return ThemeFile(
        "VS Code theme",
        _text(content, "name", "displayName") or stem,
        _text(content, "author", "publisher"),
        _text(content, "licence", "license"),
        (Version(light, tokens, palette),),
        description=_text(content, "description"),
    )


# Mapping to a style


def derive(version: Version) -> Colours:
    """Every token that can be made from ``version``'s colours: those it names, then the
    rest by role from its surface, text, accent and hues."""
    t = dict(version.tokens)
    p = version.palette
    surface, light = t["surface"], version.light
    text = t.get("text")
    shade = "#000000"

    def put(token: str, value: str | None) -> None:
        if value is not None and token not in t:
            t[token] = value

    put("window_bg", mix(surface, shade, 0.96 if light else 0.75))
    put("surface_sunken", t["window_bg"])
    if text is not None:
        put("surface_raised", mix(text, surface, 0.08))
        put("border", mix(text, surface, 0.2))
        put("text_muted", mix(text, surface, 0.72))
        put("note_white", text)
    accent = t.get("accent", p.get("blue"))
    if accent is not None:
        put("accent", accent)
        put("accent_soft", mix(accent, surface, 0.2))
        put("toolbar_bg", mix(accent, surface, 0.1))
        put("toolbar_border", mix(accent, surface, 0.45))
        choices = [surface, t["window_bg"], *([text] if text else []), "#ffffff", "#000000"]
        put("on_accent", _best_on(accent, choices))
    put("danger", p.get("red"))
    put("changed_mark", p.get("green"))
    for hue in ("red", "green", "yellow", "blue"):
        put(f"note_{hue}", p.get(hue))
    yellow = t.get("match_current_bg", p.get("yellow"))
    if yellow is not None:
        put("match_current_bg", yellow)
        put("match_bg", mix(yellow, surface, 0.45 if light else 0.25))
        choices = [surface, *([text] if text else []), "#000000", "#ffffff"]
        put("on_match_current", _best_on(yellow, choices))
    hues = {
        "yellow": p.get("yellow"),
        "green": p.get("green"),
        "blue": p.get("blue") or p.get("cyan"),
        "pink": p.get("magenta"),
        "orange": p.get("orange"),
    }
    if hues["orange"] is None and p.get("red") and p.get("yellow"):
        hues["orange"] = mix(p["red"], p["yellow"], 0.5)
    strength = 0.45 if light else 0.32
    for hue, colour in hues.items():
        if colour is not None:
            put(f"highlight_{hue}", mix(colour, surface, strength))
    if p.get("green"):
        put("study_right", mix(p["green"], surface, strength))
    if p.get("red"):
        put("study_wrong", mix(p["red"], surface, strength))
    return t


def closest_style(colours: Mapping[str, str], *, light: bool) -> Style:
    """The built-in style whose ``light`` or dark version is closest to ``colours``."""

    def far(style: Style) -> int:
        tokens = style.tokens(light=light).colours()
        keys = [k for k in ("surface", "text", "accent", "window_bg") if k in colours]
        return sum(distance(colours[k], tokens[k]) for k in keys)

    return min(STYLES.values(), key=far)


def default_true_black(dark: ThemeTokens) -> TrueBlack:
    """True black's surfaces for an imported dark version: its own, darkened."""
    return TrueBlack(
        mix(dark.window_bg, TRUE_BLACK_SURFACE, 0.6),
        mix(dark.surface_sunken, TRUE_BLACK_SURFACE, 0.72),
        mix(dark.surface_raised, TRUE_BLACK_SURFACE, 0.72),
        mix(dark.border, TRUE_BLACK_SURFACE, 0.82),
    )


def build_style(theme: ThemeFile, name: str, file_name: str) -> Imported:
    """``theme`` as style ``name``: mapped, filled from the closest built-in style, and
    made readable."""
    tokens: dict[bool, ThemeTokens] = {}
    fixes: list[VersionFix] = []
    fell_back: list[bool] = []
    first = theme.versions[0]
    colours = derive(first)
    closest = closest_style(colours, light=first.light)
    for version in theme.versions:
        made = derive(version)
        base = closest_style(made, light=version.light).tokens(light=version.light)
        raw = with_colours(
            replace(base, name=f"{name}-{'light' if version.light else 'dark'}"),
            {k: v for k, v in made.items() if k in TOKEN_NAMES},
        )
        readable = make_readable(raw, base)
        tokens[version.light] = readable.tokens
        fixes += [VersionFix(version.light, fix) for fix in readable.fixes]
        if readable.fell_back:
            fell_back.append(version.light)
    filled_from: dict[bool, str] = {}
    for light in (True, False):
        if light not in tokens:
            tokens[light] = replace(
                closest.tokens(light=light), name=f"{name}-{'light' if light else 'dark'}"
            )
            filled_from[light] = closest.label
    true_black = theme.true_black or default_true_black(tokens[False])
    if False in filled_from and theme.true_black is None:
        true_black = closest.true_black
    description = theme.description or f"Imported {theme.kind}."
    style = Style(
        name,
        theme.name,
        description,
        tokens[True],
        tokens[False],
        OWN_ACCENT,
        OWN_ACCENT,
        true_black,
        source=Source(file_name, theme.author, theme.licence),
    )
    return Imported(style, theme.kind, filled_from, tuple(fixes), tuple(fell_back))


def slug(label: str) -> str:
    """``label`` as the end of an imported style's name: lowercase letters, digits and
    hyphens."""
    plain = unicodedata.normalize("NFKD", label).encode("ascii", "ignore").decode()
    words = re.findall(r"[a-z0-9]+", plain.lower())
    return "-".join(words)[:40].strip("-") or "theme"


def new_name(label: str, taken: Iterable[str]) -> str:
    """A name ``imported-<slug>`` for a style called ``label`` not in ``taken``."""
    used = set(taken)
    stem = f"imported-{slug(label)}"
    name, n = stem, 2
    while name in used:
        name, n = f"{stem}-{n}", n + 1
    return name


# The app's own format


def export_style(style: Style) -> dict[str, object]:
    """``style`` (built-in or imported) in the app's own format, for a student to share."""
    credit = style.credit
    source = style.source
    author = source.author if source else (credit.copyright if credit else "Notes Helper")
    licence = source.licence if source else (credit.licence if credit else "MIT")

    def colours(tokens: ThemeTokens) -> dict[str, str]:
        return tokens.colours()

    return {
        "kind": FORMAT,
        "format": FORMAT_VERSION,
        "app": "Notes Helper",
        "label": style.label,
        "description": style.description,
        "author": author,
        "licence": licence,
        "based_on": asdict(credit) if credit else None,
        "light": colours(style.light),
        "dark": colours(style.dark),
        "true_black": asdict(style.true_black),
    }


def export_text(style: Style) -> str:
    return json.dumps(export_style(style), indent=2, ensure_ascii=False) + "\n"


def stored_style(data: bytes, name: str, file_name: str) -> Style:
    """A style the app stored (``export_text`` plus the file it came from), as ``name``.
    Raises ``ThemeFileError`` if it cannot be read; it is made readable as it loads."""
    theme = read_theme(data, f"{name}.json")
    if theme.kind != "Notes Helper style":
        raise ThemeFileError(UNKNOWN_FORMAT)
    return replace(build_style(theme, name, file_name).style, description=theme.description)

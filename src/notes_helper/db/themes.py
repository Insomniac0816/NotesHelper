"""Imported styles on disk (task 7.19). No Qt.

Each imported style is ``themes/<name>.json`` in the data folder, in the app's own format
(``core.theme_import.export_text``) plus ``source_file``, the name of the file it came
from. The folder sits with the library, so a backup holds it and a restore brings it back
(``db.backup``). Settings keep only the chosen style's name: a style whose file fails to
load is left out, and the Style setting then reads as Default.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

from notes_helper.core.theme_import import (
    MAX_FILE_BYTES,
    MAX_INCLUDES,
    NOT_READABLE,
    Imported,
    ThemeFileError,
    build_style,
    export_style,
    extension_themes,
    new_name,
    read_theme,
    stored_style,
    strip_jsonc,
)
from notes_helper.core.theme_styles import IMPORTED_NAME, Style
from notes_helper.db.files import THEMES_DIR

SUFFIX: Final = ".json"
CANT_SAVE: Final = "The style could not be saved: {detail}"
MAX_LABEL: Final = 60


@dataclass(frozen=True)
class Loaded:
    styles: tuple[Style, ...]
    failed: tuple[str, ...]  # file names that could not be read


class ThemeStore:
    """The imported styles in ``library_dir/themes``."""

    def __init__(self, library_dir: Path) -> None:
        self.folder = library_dir / THEMES_DIR

    def path(self, name: str) -> Path:
        return self.folder / f"{name}{SUFFIX}"

    def load(self) -> Loaded:
        """Every stored style, oldest import first; files that fail are left out."""
        if not self.folder.is_dir():
            return Loaded((), ())
        found: list[tuple[float, Style]] = []
        failed: list[str] = []
        for path in sorted(self.folder.glob(f"*{SUFFIX}")):
            name = path.stem
            if not IMPORTED_NAME.fullmatch(name):
                continue
            try:
                data = path.read_bytes()
                source = _source_file(data)
                style = stored_style(data, name, source or path.name)
                found.append((path.stat().st_mtime, style))
            except (OSError, ThemeFileError):
                failed.append(path.name)
        order = _order(self.folder)
        found.sort(key=lambda item: (order.get(item[1].name, len(order)), item[0]))
        return Loaded(tuple(style for _time, style in found), tuple(failed))

    def import_file(self, path: Path, taken: Iterable[str], label: str = "") -> Imported:
        """Read the theme file at ``path``, map it to a style and store it under a new
        name (not in ``taken``), called ``label`` if given (the name VS Code shows).
        Raises ``ThemeFileError`` with a message for the student."""
        try:
            size = path.stat().st_size
            if size > MAX_FILE_BYTES:
                raise ThemeFileError(NOT_READABLE.format(detail="it is too big to be a theme"))
            data = path.read_bytes()
        except OSError as error:
            raise ThemeFileError(NOT_READABLE.format(detail=error.strerror or error)) from error
        theme = read_theme(data, path.name, include=lambda name: _included(path, name))
        if label:
            theme = replace(theme, name=label[:MAX_LABEL])
        used = set(taken) | {p.stem for p in self.folder.glob(f"*{SUFFIX}")}
        imported = build_style(theme, new_name(theme.name, used), path.name)
        self.save(imported.style)
        self._set_order([*_order_list(self.folder), imported.style.name])
        return imported

    def save(self, style: Style) -> None:
        """Write ``style`` to its file, replacing it in one step."""
        data = export_style(style)
        data["source_file"] = style.source.file_name if style.source else ""
        text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            target = self.path(style.name)
            partial = target.with_name(target.name + ".part")
            partial.write_text(text, encoding="utf-8")
            os.replace(partial, target)
        except OSError as error:
            raise ThemeFileError(CANT_SAVE.format(detail=error.strerror or error)) from error

    def rename(self, style: Style, label: str) -> Style:
        """``style`` called ``label`` (trimmed, at most ``MAX_LABEL`` characters), saved."""
        renamed = replace(style, label=label.strip()[:MAX_LABEL] or style.label)
        self.save(renamed)
        return renamed

    def remove(self, name: str) -> None:
        try:
            self.path(name).unlink(missing_ok=True)
        except OSError as error:
            raise ThemeFileError(CANT_SAVE.format(detail=error.strerror or error)) from error
        self._set_order([n for n in _order_list(self.folder) if n != name])

    def _set_order(self, names: list[str]) -> None:
        try:
            self.folder.mkdir(parents=True, exist_ok=True)
            (self.folder / ORDER_FILE).write_text(
                json.dumps(names, indent=2) + "\n", encoding="utf-8"
            )
        except OSError:
            pass  # the order is a nicety: styles then sort by when their files changed


ORDER_FILE: Final = "order.json"  # the imported styles' names in the order they were imported


def _order_list(folder: Path) -> list[str]:
    try:
        names = json.loads((folder / ORDER_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [n for n in names if isinstance(n, str)] if isinstance(names, list) else []


def _order(folder: Path) -> dict[str, int]:
    return {name: index for index, name in enumerate(_order_list(folder))}


@dataclass(frozen=True)
class Choice:
    """A theme of a VS Code extension, to import from ``file``."""

    label: str
    file: Path
    light: bool | None


@dataclass(frozen=True)
class Choices:
    extension: str  # the extension's name, "" if it has none
    themes: tuple[Choice, ...]


PACKAGE: Final = "package.json"
_LEVELS_UP: Final = 2  # themes/<file> or themes/<folder>/<file> under the package


def theme_choices(path: Path) -> Choices:
    """Task 7.19: which theme a student means by picking ``path`` in a VS Code extension.
    The extension's ``package.json`` lists its real themes, by the names VS Code shows;
    the folder also holds files that are only parts of them (colours one theme includes,
    code colours alone). Picking ``package.json``: every theme. A listed theme's file:
    that one. Any other file: the themes that include it, else every theme. Themes with
    no window colours (code colours only, such as a "colorizer") are left out. No themes
    when ``path`` is not in an extension: import it as it is."""
    package = path if path.name == PACKAGE else _find_package(path)
    if package is None:
        return Choices("", ())
    try:
        name, listed = extension_themes(package.read_bytes(), _words(package))
    except OSError:
        return Choices("", ())
    root = package.parent.resolve()
    themes: list[Choice] = []
    for entry in listed:
        file = (root / entry.path).resolve()
        if file.is_relative_to(root) and file.is_file() and _has_colours(file):
            themes.append(Choice(entry.label, file, entry.light))
    if not themes or path.name == PACKAGE:
        return Choices(name, tuple(themes))
    picked = path.resolve()
    exact = [t for t in themes if t.file == picked]
    if exact:
        return Choices(name, tuple(exact[:1]))
    owners = [t for t in themes if picked in _includes(t.file)]
    return Choices(name, tuple(owners or themes))


def _find_package(path: Path) -> Path | None:
    folder = path.parent
    for _ in range(_LEVELS_UP + 1):
        candidate = folder / PACKAGE
        if candidate.is_file() and candidate.stat().st_size <= MAX_FILE_BYTES:
            return candidate
        if folder.parent == folder:
            break
        folder = folder.parent
    return None


def _words(package: Path) -> dict[str, object]:
    """The extension's ``package.nls.json``: the words its ``%key%`` names stand for."""
    try:
        words = json.loads(
            strip_jsonc((package.parent / "package.nls.json").read_text("utf-8-sig"))
        )
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    return words if isinstance(words, dict) else {}


def _has_colours(theme: Path) -> bool:
    """Whether a VS Code theme, with the files it includes, has window colours."""
    for file in (theme, *_includes(theme)):
        try:
            content = json.loads(strip_jsonc(file.read_text(encoding="utf-8-sig")))
        except (OSError, ValueError, UnicodeDecodeError):
            continue
        colours = content.get("colors") if isinstance(content, dict) else None
        if isinstance(colours, dict) and colours:
            return True
    return False


def _includes(theme: Path) -> set[Path]:
    """The files a VS Code theme includes, one through another."""
    found: set[Path] = set()
    current = theme
    for _ in range(MAX_INCLUDES):
        try:
            content = json.loads(strip_jsonc(current.read_text(encoding="utf-8-sig")))
        except (OSError, ValueError, UnicodeDecodeError):
            break
        name = content.get("include") if isinstance(content, dict) else None
        if not isinstance(name, str):
            break
        current = (current.parent / name).resolve()
        if current in found:
            break
        found.add(current)
    return found


def _included(theme: Path, name: str) -> bytes | None:
    """The file a VS Code theme at ``theme`` includes as ``name`` ("./dark_defaults.json"):
    only in its folder or below it, and only a theme-sized file."""
    folder = theme.parent.resolve()
    try:
        target = (folder / name).resolve()
        if not target.is_relative_to(folder) or target.stat().st_size > MAX_FILE_BYTES:
            return None
        return target.read_bytes()
    except (OSError, ValueError):
        return None


def _source_file(data: bytes) -> str:
    try:
        content = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        return ""
    value = content.get("source_file") if isinstance(content, dict) else None
    return value.strip()[:200] if isinstance(value, str) else ""


def export_to(style: Style, target: Path) -> Path:
    """Write ``style`` in the app's own format to ``target`` (``.json`` added if missing)."""
    if target.suffix.lower() != SUFFIX:
        target = target.with_name(target.name + SUFFIX)
    text = json.dumps(export_style(style), indent=2, ensure_ascii=False) + "\n"
    try:
        target.write_text(text, encoding="utf-8")
    except OSError as error:
        raise ThemeFileError(
            f"The style could not be exported: {error.strerror or error}"
        ) from error
    return target

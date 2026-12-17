"""The student's settings (task 5.2): what each one is, its default, and where it is kept.

``AppSettings`` reads and writes them in the settings file (``settings.ini`` in the data
folder) and fires ``changed(key)`` after each change, so open screens apply it at once.
Without a ``QSettings`` (tests) values live in memory.

Each setting is a ``Setting``: its key, its default and how to read a stored value back.
A stored value that cannot be read (an old or hand-edited file) counts as the default.
``ALL_SETTINGS`` lists every one, for Reset to defaults. View state (collapsed nodes, the
scroll position, the last export folder) is kept by ``ReaderState`` and is not reset.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, Final

from PySide6.QtCore import QObject, QSettings, Signal

from notes_helper.core.versions import MOST_CHOICES, RECENT_DAY_CHOICES, RECENT_DAYS, Retention
from notes_helper.db.backup import Schedule
from notes_helper.ui.reader.state import (
    DEFAULT_TEXT_SIZE,
    DRAG_HANDLES_SETTING,
    MAX_TEXT_SIZE,
    MIN_TEXT_SIZE,
    SELECT_BLOCKS_SETTING,
    TEXT_SIZE_SETTING,
)

Focus = tuple[float, float]


class Theme(StrEnum):
    LIGHT = "light"
    DARK = "dark"
    SYSTEM = "system"


class SidebarStart(StrEnum):
    EXPANDED = "expanded"
    COLLAPSED = "collapsed"
    LAST = "last"  # as the student last left it


class ReaderWidth(StrEnum):
    NARROW = "narrow"
    WIDE = "wide"


class LineSpacing(StrEnum):
    COMPACT = "compact"
    COMFORTABLE = "comfortable"


class PageTags(StrEnum):
    HOVER = "hover"
    ALWAYS = "always"
    NEVER = "never"


class OpenAt(StrEnum):
    FIRST_CHAPTER = "first_chapter"
    LAST_PLACE = "last_place"


class ExportFolder(StrEnum):
    LAST = "last"  # the folder used last time
    FIXED = "fixed"  # always the chosen folder


class HoistSearch(StrEnum):  # task 6.15: where search looks in focus mode (6.2)
    BRANCH = "branch"
    WHOLE = "whole"


class OutlineDepth(StrEnum):  # task 6.15: how deep the sidebar outline (6.3) goes
    CHAPTERS = "chapters"
    ONE = "1"
    TWO = "2"
    THREE = "3"
    ALL = "all"

    @property
    def headings(self) -> int | None:
        """Heading levels listed under the chapters; None for all."""
        return {"chapters": 0, "1": 1, "2": 2, "3": 3}.get(self.value)


class BlankLength(StrEnum):  # task 6.15: covered blanks in study mode (6.17)
    FIXED = "fixed"
    ANSWER = "answer"


class Place(StrEnum):
    """Where a wallpaper shows."""

    HOME = "home"  # the Notebooks screen
    NOTEBOOK = "notebook"  # inside a notebook: its notes, the reader and edit mode


@dataclass(frozen=True)
class Setting[T]:
    key: str
    default: T
    parse: Callable[[object], T | None]


def _bool(value: object) -> bool | None:
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    if isinstance(value, str):
        text = value.strip().lower()
        if text in {"true", "1", "yes"}:
            return True
        if text in {"false", "0", "no"}:
            return False
    return None


def _int_in(low: int, high: int) -> Callable[[object], int | None]:
    def parse(value: object) -> int | None:
        try:
            number = int(str(value)) if value is not None else None
        except ValueError:
            return None
        return None if number is None else min(max(number, low), high)

    return parse


def _float_in(low: float, high: float) -> Callable[[object], float | None]:
    def parse(value: object) -> float | None:
        try:
            number = float(str(value)) if value is not None else None
        except ValueError:
            return None
        return None if number is None else min(max(number, low), high)

    return parse


def _int_of(choices: tuple[int, ...]) -> Callable[[object], int | None]:
    def parse(value: object) -> int | None:
        try:
            number = int(str(value))
        except ValueError:
            return None
        return number if number in choices else None

    return parse


def _text(value: object) -> str | None:
    return value if isinstance(value, str) else None


def _enum[E: StrEnum](kind: type[E]) -> Callable[[object], E | None]:
    def parse(value: object) -> E | None:
        try:
            return kind(str(value))
        except ValueError:
            return None

    return parse


# Appearance
THEME: Final = Setting("appearance/theme", Theme.DARK, _enum(Theme))
ANIMATIONS: Final = Setting("appearance/animations", True, _bool)
# Reader
TEXT_SIZE: Final = Setting(
    TEXT_SIZE_SETTING, DEFAULT_TEXT_SIZE, _int_in(MIN_TEXT_SIZE, MAX_TEXT_SIZE)
)
# Task 6.11: the font family of note text; "" for the default.
NOTE_FONT: Final = Setting("reader/font_family", "", _text)
SIDEBAR_START: Final = Setting("reader/sidebar_start", SidebarStart.EXPANDED, _enum(SidebarStart))
READER_WIDTH: Final = Setting("reader/width", ReaderWidth.WIDE, _enum(ReaderWidth))
LINE_SPACING: Final = Setting("reader/line_spacing", LineSpacing.COMFORTABLE, _enum(LineSpacing))
PAGE_TAGS: Final = Setting("reader/page_tags", PageTags.HOVER, _enum(PageTags))
OPEN_AT: Final = Setting("reader/open_at", OpenAt.LAST_PLACE, _enum(OpenAt))
REMEMBER_COLLAPSED: Final = Setting("reader/remember_collapsed", True, _bool)
# Task 6.14: a middle-button drag pans the PDF page.
PDF_DRAG_PAN: Final = Setting("reader/pdf_drag_pan", True, _bool)
# Task 6.12: switching views goes to the same page.
SYNC_VIEWS: Final = Setting("reader/sync_views", True, _bool)
# Focus mode (6.2): the breadcrumb bar, and where search looks.
SHOW_BREADCRUMB: Final = Setting("reader/hoist_breadcrumb", True, _bool)
HOIST_SEARCH: Final = Setting("reader/hoist_search", HoistSearch.BRANCH, _enum(HoistSearch))
# The outline (6.3): how deep it goes.
OUTLINE_DEPTH: Final = Setting("reader/outline_depth", OutlineDepth.ALL, _enum(OutlineDepth))
# Study mode (6.17)
BLANK_LENGTH: Final = Setting("study/blank_length", BlankLength.FIXED, _enum(BlankLength))
STUDY_TYPOS: Final = Setting("study/typos", True, _bool)
# Editor
AUTOSAVE: Final = Setting("editor/autosave", True, _bool)
DRAG_HANDLES: Final = Setting(DRAG_HANDLES_SETTING, True, _bool)
SELECT_BLOCKS: Final = Setting(SELECT_BLOCKS_SETTING, True, _bool)
ESCAPE_LEAVES_ROWS: Final = Setting("editor/escape_leaves_rows", False, _bool)
CONFIRM_DELETE: Final = Setting("editor/confirm_delete", True, _bool)
# Import
REMOVE_WATERMARKS: Final = Setting("import/remove_watermarks", True, _bool)
REMOVE_HEADERS: Final = Setting("import/remove_headers_footers", True, _bool)
REMOVE_PAGE_NUMBERS: Final = Setting("import/remove_page_numbers", True, _bool)
REMOVE_CONTENTS: Final = Setting("import/remove_contents", True, _bool)
DEFAULT_NOTEBOOK: Final = Setting("import/default_notebook", 0, _int_in(0, 2**62))  # 0: ask
# Storage
# Version history (6.1): days every version is kept, and a cap per note (0: no limit).
HISTORY_DAYS: Final = Setting("history/recent_days", RECENT_DAYS, _int_of(RECENT_DAY_CHOICES))
HISTORY_MOST: Final = Setting("history/most", 0, _int_of((0, *MOST_CHOICES)))
EXPORT_FOLDER: Final = Setting("export/folder_mode", ExportFolder.LAST, _enum(ExportFolder))
EXPORT_FIXED_FOLDER: Final = Setting("export/fixed_folder", "", _text)
# Automatic backups (task 5.4): off until the student picks a folder.
BACKUP_SCHEDULE: Final = Setting("backup/schedule", Schedule.OFF, _enum(Schedule))
BACKUP_FOLDER: Final = Setting("backup/folder", "", _text)
BACKUP_KEEP: Final = Setting("backup/keep", 10, _int_in(1, 100))
# Not chosen by the student, so Reset to defaults leaves them: when the last automatic
# backup worked (local time, ISO 8601) and why the last one failed ("" when it worked).
LAST_BACKUP: Final = Setting("backup/last_run", "", _text)
BACKUP_ERROR: Final = Setting("backup/last_error", "", _text)
# Settings of this computer, not of the library: a restore keeps them as they are here,
# whatever the backup holds (its folders may not exist on this computer).
LOCAL_PREFIXES: Final = ("backup/", "export/")

# Help (task 5.3). Not settings the student picks, so Reset to defaults leaves them:
# which notebook is the Getting started sandbox (0: none), and whether the editing guide
# panel was left open.
GUIDE_NOTEBOOK: Final = Setting("help/guide_notebook", 0, _int_in(0, 2**62))
EDITING_GUIDE_OPEN: Final = Setting("help/editing_guide_open", False, _bool)

# Wallpaper, per place
DEFAULT_OPACITY: Final = 60
DEFAULT_DIM: Final = 20
MAX_DIM: Final = 80


@dataclass(frozen=True)
class WallpaperSettings:
    file: Setting[str]  # a file name in the wallpaper gallery; "" for none
    focus_x: Setting[float]
    focus_y: Setting[float]
    opacity: Setting[int]  # percent
    dim: Setting[int]  # percent

    def all(self) -> tuple[Setting[Any], ...]:
        return (self.file, self.focus_x, self.focus_y, self.opacity, self.dim)


def _wallpaper(place: Place) -> WallpaperSettings:
    prefix = f"wallpaper/{place.value}"
    return WallpaperSettings(
        file=Setting(f"{prefix}/file", "", _text),
        focus_x=Setting(f"{prefix}/focus_x", 0.5, _float_in(0.0, 1.0)),
        focus_y=Setting(f"{prefix}/focus_y", 0.5, _float_in(0.0, 1.0)),
        opacity=Setting(f"{prefix}/opacity", DEFAULT_OPACITY, _int_in(0, 100)),
        dim=Setting(f"{prefix}/dim", DEFAULT_DIM, _int_in(0, MAX_DIM)),
    )


WALLPAPER: Final = {place: _wallpaper(place) for place in Place}

# Which removal reasons of the import (``importer.items.RemovedReason``) each cleanup
# toggle covers. A toggle that is off keeps those items in the note.
CLEANUP: Final[tuple[tuple[Setting[bool], tuple[str, ...]], ...]] = (
    (REMOVE_WATERMARKS, ("watermark",)),
    (REMOVE_HEADERS, ("header", "footer")),
    (REMOVE_PAGE_NUMBERS, ("page_number",)),
    (REMOVE_CONTENTS, ("table_of_contents",)),
)

ALL_SETTINGS: Final[tuple[Setting[Any], ...]] = (
    THEME,
    ANIMATIONS,
    TEXT_SIZE,
    NOTE_FONT,
    SIDEBAR_START,
    READER_WIDTH,
    LINE_SPACING,
    PAGE_TAGS,
    OPEN_AT,
    REMEMBER_COLLAPSED,
    PDF_DRAG_PAN,
    SYNC_VIEWS,
    SHOW_BREADCRUMB,
    HOIST_SEARCH,
    OUTLINE_DEPTH,
    BLANK_LENGTH,
    STUDY_TYPOS,
    AUTOSAVE,
    DRAG_HANDLES,
    SELECT_BLOCKS,
    ESCAPE_LEAVES_ROWS,
    CONFIRM_DELETE,
    REMOVE_WATERMARKS,
    REMOVE_HEADERS,
    REMOVE_PAGE_NUMBERS,
    REMOVE_CONTENTS,
    DEFAULT_NOTEBOOK,
    HISTORY_DAYS,
    HISTORY_MOST,
    EXPORT_FOLDER,
    EXPORT_FIXED_FOLDER,
    BACKUP_SCHEDULE,
    BACKUP_FOLDER,
    BACKUP_KEEP,
    *(setting for keys in WALLPAPER.values() for setting in keys.all()),
)


@dataclass(frozen=True)
class Wallpaper:
    """One place's wallpaper: the gallery file (None for no wallpaper), the focus point,
    and Opacity and Dim in percent."""

    file: str | None = None
    focus: Focus = (0.5, 0.5)
    opacity: int = DEFAULT_OPACITY
    dim: int = DEFAULT_DIM


def local_values(settings: QSettings) -> dict[str, object]:
    """The settings of this computer (``LOCAL_PREFIXES``) in ``settings``, by key."""
    return {
        key: settings.value(key) for key in settings.allKeys() if key.startswith(LOCAL_PREFIXES)
    }


def keep_local_values(path: Path, values: dict[str, object]) -> None:
    """After a restore: put this computer's own settings (from ``local_values()``) back
    into the restored settings file at ``path``, in place of the backup's."""
    settings = QSettings(str(path), QSettings.Format.IniFormat)
    for key in settings.allKeys():
        if key.startswith(LOCAL_PREFIXES):
            settings.remove(key)
    for key, value in values.items():
        settings.setValue(key, value)
    settings.sync()


SHORTCUT_PREFIX: Final = "shortcuts/"
TIP_PREFIX: Final = "tips/"  # one key per one-time tip already shown (task 5.3)


def retention(prefs: AppSettings) -> Retention:
    """What version pruning keeps, from the Version history settings."""
    return Retention(prefs.get(HISTORY_DAYS), prefs.get(HISTORY_MOST))


class AppSettings(QObject):
    """``changed(key)`` fires after a setting changes (from ``set()`` or ``reset()``)."""

    changed = Signal(str)

    def __init__(self, settings: QSettings | None = None, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._settings = settings
        self._memory: dict[str, object] = {}

    @property
    def qsettings(self) -> QSettings | None:
        return self._settings

    def _raw(self, key: str) -> object:
        if self._settings is None:
            return self._memory.get(key)
        return self._settings.value(key)

    def get[T](self, setting: Setting[T]) -> T:
        value = self._raw(setting.key)
        if value is None:
            return setting.default
        parsed = setting.parse(value)
        return setting.default if parsed is None else parsed

    def set[T](self, setting: Setting[T], value: T) -> None:
        if self.get(setting) == value and self._raw(setting.key) is not None:
            return
        stored = value.value if isinstance(value, StrEnum) else value
        if self._settings is None:
            self._memory[setting.key] = stored
        else:
            self._settings.setValue(setting.key, stored)
        self.changed.emit(setting.key)

    def is_default[T](self, setting: Setting[T]) -> bool:
        return self.get(setting) == setting.default

    def reset(self) -> None:
        """Every setting back to its default, recorded shortcuts included. Wallpapers go
        back to none; the wallpaper gallery and the view state stay."""
        changed = [s.key for s in ALL_SETTINGS if self.get(s) != s.default]
        changed += [SHORTCUT_PREFIX + name for name in self.custom_shortcuts()]
        for key in [s.key for s in ALL_SETTINGS] + changed:
            if self._settings is None:
                self._memory.pop(key, None)
            else:
                self._settings.remove(key)
        for key in changed:
            self.changed.emit(key)

    # Recorded shortcuts

    def custom_shortcuts(self) -> dict[str, str]:
        """The shortcuts the student recorded: name -> keys in Qt's portable form."""
        if self._settings is None:
            found = {k: v for k, v in self._memory.items() if k.startswith(SHORTCUT_PREFIX)}
        else:
            found = {k: self._settings.value(k) for k in self._settings.allKeys()}
            found = {k: v for k, v in found.items() if k.startswith(SHORTCUT_PREFIX)}
        return {
            k.removeprefix(SHORTCUT_PREFIX): v for k, v in found.items() if isinstance(v, str) and v
        }

    def set_custom_shortcut(self, name: str, keys: str | None) -> None:
        """Record ``keys`` for shortcut ``name``; None goes back to its own keys."""
        if self.custom_shortcuts().get(name) == keys:
            return
        key = SHORTCUT_PREFIX + name
        if self._settings is None:
            if keys:
                self._memory[key] = keys
            else:
                self._memory.pop(key, None)
        elif keys:
            self._settings.setValue(key, keys)
        else:
            self._settings.remove(key)
        self.changed.emit(key)

    # One-time tips (task 5.3)

    def tip_seen(self, name: str) -> bool:
        return _bool(self._raw(TIP_PREFIX + name)) is True

    def set_tip_seen(self, name: str) -> None:
        if self.tip_seen(name):
            return
        if self._settings is None:
            self._memory[TIP_PREFIX + name] = True
        else:
            self._settings.setValue(TIP_PREFIX + name, True)
        self.changed.emit(TIP_PREFIX + name)

    def seen_tips(self) -> frozenset[str]:
        keys = list(self._memory) if self._settings is None else self._settings.allKeys()
        names = (k.removeprefix(TIP_PREFIX) for k in keys if k.startswith(TIP_PREFIX))
        return frozenset(name for name in names if self.tip_seen(name))

    def show_tips_again(self) -> None:
        """Every one-time tip shows again, once more each."""
        for name in self.seen_tips():
            if self._settings is None:
                self._memory.pop(TIP_PREFIX + name, None)
            else:
                self._settings.remove(TIP_PREFIX + name)
            self.changed.emit(TIP_PREFIX + name)

    def sync(self) -> None:
        if self._settings is not None:
            self._settings.sync()

    # Grouped values

    def wallpaper(self, place: Place) -> Wallpaper:
        keys = WALLPAPER[place]
        file = self.get(keys.file)
        return Wallpaper(
            file or None,
            (self.get(keys.focus_x), self.get(keys.focus_y)),
            self.get(keys.opacity),
            self.get(keys.dim),
        )

    def set_wallpaper_file(self, place: Place, file: str | None, focus: Focus) -> None:
        keys = WALLPAPER[place]
        self.set(keys.focus_x, min(max(float(focus[0]), 0.0), 1.0))
        self.set(keys.focus_y, min(max(float(focus[1]), 0.0), 1.0))
        self.set(keys.file, file or "")

    def removed_kept(self) -> frozenset[str]:
        """The import's removal reasons whose cleanup toggle is off: those items stay in
        the note (still flagged, so they can be removed again on the review screen)."""
        kept = (reasons for setting, reasons in CLEANUP if not self.get(setting))
        return frozenset(reason for reasons in kept for reason in reasons)

    def export_folder(self, last: Path) -> Path:
        """Where the next export goes: the chosen folder if "always use" is set and it is
        still there, else ``last`` (the folder used last time)."""
        if self.get(EXPORT_FOLDER) is ExportFolder.FIXED:
            fixed = self.get(EXPORT_FIXED_FOLDER)
            if fixed and Path(fixed).is_dir():
                return Path(fixed)
        return last

    def default_notebook(self) -> int | None:
        """The notebook imports go into unless another is picked; None: ask each time."""
        value = self.get(DEFAULT_NOTEBOOK)
        return value or None

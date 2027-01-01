"""The student's settings (task 5.2): what each one is, its default, and where it is kept.

``AppSettings`` reads and writes them in the settings file (``settings.ini`` in the data
folder) and fires ``changed(key)`` after each change, so open screens apply it at once.
Without a ``QSettings`` (tests) values live in memory.

The settings themselves (``Setting``: key, default, how a stored value is read back) live
in the Qt-free ``core.settings_defs`` (task 7.4) and are imported here, so every name
still imports from this module. View state (collapsed nodes, the
scroll position, the last export folder) is kept by ``ReaderState`` and is not reset.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final

from PySide6.QtCore import QObject, QSettings, Signal

from notes_helper.core.customise import Customisation, Tint
from notes_helper.core.flashcards import Rules
from notes_helper.core.notemate_idle import Liveliness, State, max_pictures
from notes_helper.core.settings_defs import (
    ACCENT,
    ALL_SETTINGS,
    ANIMATIONS,
    BACKUP_ERROR,
    BACKUP_FOLDER,
    BACKUP_KEEP,
    BACKUP_SCHEDULE,
    BIN_KEEP,
    BLANK_LENGTH,
    CARD_ORDER,
    CARD_RETENTION,
    CARD_SIZE,
    CLEANUP,
    CONFIRM_DELETE,
    CUSTOMISE_SETTINGS,
    DEFAULT_DIM,
    DEFAULT_OPACITY,
    DEFAULT_TEXT_SIZE,
    DRAG_HANDLES,
    DRAG_HANDLES_SETTING,
    DRILLS_COUNT,
    EDITING_GUIDE_OPEN,
    ESCAPE_LEAVES_ROWS,
    EXPORT_FIXED_FOLDER,
    EXPORT_FOLDER,
    GRADE_DATES,
    GUIDE_NOTEBOOK,
    HISTORY_DAYS,
    HISTORY_MOST,
    HOIST_SEARCH,
    HOME_BAG,
    HOME_ROTATION,
    HOME_SET,
    HOME_SPEED,
    INTERFACE_MOTION,
    LANGUAGE_FONTS,
    LAST_BACKUP,
    LINE_SPACING,
    LINK_SCROLL,
    LOCAL_PREFIXES,
    LONGEST_WAIT,
    MAX_DIM,
    MAX_RETENTION,
    MAX_TEXT_SIZE,
    MIN_RETENTION,
    MIN_TEXT_SIZE,
    NEW_CARD_CHOICES,
    NEW_CARDS,
    NOTE_FONT,
    NOTEMATE_CLICK_THROUGH,
    NOTEMATE_FILE,
    NOTEMATE_HAPPY,
    NOTEMATE_IDLE_VARIANTS,
    NOTEMATE_LIVELINESS,
    NOTEMATE_OPACITY,
    NOTEMATE_PICTURE_KEYS,
    NOTEMATE_PREFIX,
    NOTEMATE_REACTION_SETS,
    NOTEMATE_REACTIONS,
    NOTEMATE_SETTINGS,
    NOTEMATE_SHOWN,
    NOTEMATE_SIZE,
    NOTEMATE_SLEEPING,
    NOTEMATE_TYPING,
    NOTEMATE_X,
    NOTEMATE_Y,
    OPEN_AT,
    OUTLINE_DEPTH,
    PAGE_TAGS,
    PANELS,
    PDF_DRAG_PAN,
    READER_WIDTH,
    RECENT_SYMBOLS,
    REMEMBER_COLLAPSED,
    REMOVE_CONTENTS,
    REMOVE_HEADERS,
    REMOVE_PAGE_NUMBERS,
    REMOVE_SPEAKER_NOTES,
    REMOVE_WATERMARKS,
    REVIEW_CHOICES,
    REVIEW_IMPORTS,
    REVIEWS,
    SELECT_BLOCKS,
    SELECT_BLOCKS_SETTING,
    SHORTCUT_PREFIX,
    SHOW_BREADCRUMB,
    SIDEBAR_START,
    SLIDESHOW_SPEEDS,
    STUDY_TYPOS,
    STYLE,
    SYMBOL_NAMES,
    SYNC_VIEWS,
    TEXT_COLOUR,
    TEXT_SIZE,
    TEXT_SIZE_SETTING,
    THEME,
    TIP_PREFIX,
    TRUE_BLACK,
    WAIT_CHOICES,
    WALLPAPER,
    WIDTH_SETTLED,
    WORKSHOP_TOOL,
    BlankLength,
    CardOrder,
    CardSize,
    EnumOf,
    ExportFolder,
    Flag,
    FloatIn,
    Focus,
    HoistSearch,
    IntIn,
    IntOf,
    LineSpacing,
    Motion,
    OpenAt,
    OutlineDepth,
    PageTags,
    Place,
    ReaderWidth,
    Rotation,
    Schedule,
    Setting,
    SidebarStart,
    Text,
    Theme,
    WallpaperSettings,
    join_set,
    split_set,
)
from notes_helper.core.versions import Retention

_bool: Final = Flag()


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


def retention(prefs: AppSettings) -> Retention:
    """What version pruning keeps, from the Version history settings."""
    return Retention(prefs.get(HISTORY_DAYS), prefs.get(HISTORY_MOST))


def flashcard_rules(prefs: AppSettings) -> Rules:
    """How flashcards are scheduled, from Settings > Flashcards (task 8.18)."""
    return Rules(
        new_a_day=prefs.get(NEW_CARDS),
        reviews_a_day=prefs.get(REVIEWS),
        retention=prefs.get(CARD_RETENTION) / 100,
        longest_days=prefs.get(LONGEST_WAIT),
    )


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
        if self._store(setting, value):
            self.changed.emit(setting.key)

    def _store[T](self, setting: Setting[T], value: T) -> bool:
        """Write ``value`` without firing ``changed``; False if it was there already."""
        if self.get(setting) == value and self._raw(setting.key) is not None:
            return False
        stored = value.value if isinstance(value, StrEnum) else value
        if self._settings is None:
            self._memory[setting.key] = stored
        else:
            self._settings.setValue(setting.key, stored)
        return True

    def is_default[T](self, setting: Setting[T]) -> bool:
        return self.get(setting) == setting.default

    def keep_old_width(self, *, used_before: bool) -> None:
        """Reader width was Wide until task 9.16. An install in use since before then
        (``used_before``) that never chose one keeps Wide; looked at once, so Reset to
        defaults still gives the default of now. Call it before anything reads the width."""
        if self._raw(WIDTH_SETTLED) is not None:
            return
        if used_before and self._raw(READER_WIDTH.key) is None:
            self._store(READER_WIDTH, ReaderWidth.WIDE)
        if self._settings is None:
            self._memory[WIDTH_SETTLED] = True
        else:
            self._settings.setValue(WIDTH_SETTLED, True)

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

    # Customise (task 7.9)

    def customisation(self) -> Customisation:
        """The student's panel and text colours: only the panels with a colour."""
        choice = Customisation(text=self.get(TEXT_COLOUR))
        for slot, keys in PANELS.items():
            colour = self.get(keys.colour)
            if colour:
                choice = choice.with_tint(slot, Tint(colour, self.get(keys.opacity)))
        return choice

    def set_customisation(self, choice: Customisation) -> None:
        """Keep ``choice``: a panel it leaves out goes back to the style's own."""
        if choice.text:
            self.set(TEXT_COLOUR, choice.text.lower())
        else:
            self._remove(TEXT_COLOUR.key)
        for slot, keys in PANELS.items():
            tint = choice.tint(slot)
            if tint is None:
                for setting in (keys.colour, keys.opacity):
                    self._remove(setting.key)
            else:
                self.set(keys.colour, tint.colour.lower())
                self.set(keys.opacity, tint.opacity)

    def _remove(self, key: str) -> None:
        if self._raw(key) is None:
            return
        if self._settings is None:
            self._memory.pop(key, None)
        else:
            self._settings.remove(key)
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

    def home_set(self) -> tuple[str, ...]:
        """The gallery files the Home wallpaper rotates through (task 7.5), in order."""
        return split_set(self.get(HOME_SET))

    def set_home_set(self, names: Iterable[str]) -> None:
        self.set(HOME_SET, join_set(names))

    def notemate_pictures(self, state: State = State.IDLE) -> tuple[str, ...]:
        """The pictures of the notemate's ``state`` (tasks 8.21, 8.22), main first; ()
        for none. The Idle main is the 8.20 ``notemate/file``, so an older notemate
        carries over."""
        if state is State.IDLE:
            main = self.get(NOTEMATE_FILE)
            if not main:
                return ()
            stored = join_set((main, self.get(NOTEMATE_IDLE_VARIANTS)))
        else:
            stored = self.get(NOTEMATE_REACTION_SETS[state])
        return split_set(stored)[: max_pictures(state)]

    def set_notemate_pictures(self, names: Iterable[str], state: State = State.IDLE) -> None:
        """Keep ``names`` (main first) as the pictures of ``state``."""
        self.set_notemate_sets({state: names})

    def set_notemate_sets(self, sets: Mapping[State, Iterable[str]]) -> None:
        """Keep each state's pictures (main first), as ``set_notemate_pictures`` does. Every
        key is written before any change fires, so no listener sees half a set, or one
        set without the next (and prunes a file a pack has just copied in)."""
        values: list[tuple[Setting[str], str]] = []
        for state, names in sets.items():
            kept = split_set(join_set(names))[: max_pictures(state)]
            if state is State.IDLE:
                values += [
                    (NOTEMATE_IDLE_VARIANTS, join_set(kept[1:])),
                    (NOTEMATE_FILE, kept[0] if kept else ""),
                ]
            else:
                values.append((NOTEMATE_REACTION_SETS[state], join_set(kept)))
        changed = [setting.key for setting, value in values if self._store(setting, value)]
        for key in changed:
            self.changed.emit(key)

    def notemate_files_in_use(self) -> frozenset[str]:
        """Every picture any of the notemate's sets uses (the rest of its copies can go)."""
        return frozenset(name for state in State for name in self.notemate_pictures(state))

    def notemate_place(self) -> tuple[float, float]:
        """Where the notemate sits: a fraction of the room it can move in (task 8.20)."""
        return (self.get(NOTEMATE_X), self.get(NOTEMATE_Y))

    def set_notemate_place(self, fraction: tuple[float, float]) -> None:
        self.set(NOTEMATE_X, min(max(float(fraction[0]), 0.0), 1.0))
        self.set(NOTEMATE_Y, min(max(float(fraction[1]), 0.0), 1.0))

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


__all__ = [
    "ACCENT",
    "ALL_SETTINGS",
    "ANIMATIONS",
    "BACKUP_ERROR",
    "BACKUP_FOLDER",
    "BACKUP_KEEP",
    "BACKUP_SCHEDULE",
    "BIN_KEEP",
    "BLANK_LENGTH",
    "CARD_ORDER",
    "CARD_RETENTION",
    "CARD_SIZE",
    "CLEANUP",
    "CONFIRM_DELETE",
    "CUSTOMISE_SETTINGS",
    "DEFAULT_DIM",
    "DEFAULT_OPACITY",
    "DEFAULT_TEXT_SIZE",
    "DRAG_HANDLES",
    "DRAG_HANDLES_SETTING",
    "DRILLS_COUNT",
    "EDITING_GUIDE_OPEN",
    "ESCAPE_LEAVES_ROWS",
    "EXPORT_FIXED_FOLDER",
    "EXPORT_FOLDER",
    "GRADE_DATES",
    "GUIDE_NOTEBOOK",
    "HISTORY_DAYS",
    "HISTORY_MOST",
    "HOIST_SEARCH",
    "HOME_BAG",
    "HOME_ROTATION",
    "HOME_SET",
    "HOME_SPEED",
    "INTERFACE_MOTION",
    "LANGUAGE_FONTS",
    "LAST_BACKUP",
    "LINE_SPACING",
    "LINK_SCROLL",
    "LOCAL_PREFIXES",
    "LONGEST_WAIT",
    "MAX_DIM",
    "MAX_RETENTION",
    "MAX_TEXT_SIZE",
    "MIN_RETENTION",
    "MIN_TEXT_SIZE",
    "NEW_CARDS",
    "NEW_CARD_CHOICES",
    "NOTEMATE_CLICK_THROUGH",
    "NOTEMATE_FILE",
    "NOTEMATE_HAPPY",
    "NOTEMATE_IDLE_VARIANTS",
    "NOTEMATE_LIVELINESS",
    "NOTEMATE_OPACITY",
    "NOTEMATE_PICTURE_KEYS",
    "NOTEMATE_PREFIX",
    "NOTEMATE_REACTIONS",
    "NOTEMATE_REACTION_SETS",
    "NOTEMATE_SETTINGS",
    "NOTEMATE_SHOWN",
    "NOTEMATE_SIZE",
    "NOTEMATE_SLEEPING",
    "NOTEMATE_TYPING",
    "NOTEMATE_X",
    "NOTEMATE_Y",
    "NOTE_FONT",
    "OPEN_AT",
    "OUTLINE_DEPTH",
    "PAGE_TAGS",
    "PANELS",
    "PDF_DRAG_PAN",
    "READER_WIDTH",
    "RECENT_SYMBOLS",
    "REMEMBER_COLLAPSED",
    "REMOVE_CONTENTS",
    "REMOVE_HEADERS",
    "REMOVE_PAGE_NUMBERS",
    "REMOVE_SPEAKER_NOTES",
    "REMOVE_WATERMARKS",
    "REVIEWS",
    "REVIEW_CHOICES",
    "REVIEW_IMPORTS",
    "SELECT_BLOCKS",
    "SELECT_BLOCKS_SETTING",
    "SHORTCUT_PREFIX",
    "SHOW_BREADCRUMB",
    "SIDEBAR_START",
    "SLIDESHOW_SPEEDS",
    "STUDY_TYPOS",
    "STYLE",
    "SYMBOL_NAMES",
    "SYNC_VIEWS",
    "TEXT_COLOUR",
    "TEXT_SIZE",
    "TEXT_SIZE_SETTING",
    "THEME",
    "TIP_PREFIX",
    "TRUE_BLACK",
    "WAIT_CHOICES",
    "WALLPAPER",
    "WORKSHOP_TOOL",
    "AppSettings",
    "BlankLength",
    "CardOrder",
    "CardSize",
    "EnumOf",
    "ExportFolder",
    "Flag",
    "FloatIn",
    "Focus",
    "HoistSearch",
    "IntIn",
    "IntOf",
    "LineSpacing",
    "Liveliness",
    "Motion",
    "OpenAt",
    "OutlineDepth",
    "PageTags",
    "Place",
    "ReaderWidth",
    "Rotation",
    "Schedule",
    "Setting",
    "SidebarStart",
    "Text",
    "Theme",
    "Wallpaper",
    "WallpaperSettings",
    "flashcard_rules",
    "keep_local_values",
    "local_values",
    "retention",
]

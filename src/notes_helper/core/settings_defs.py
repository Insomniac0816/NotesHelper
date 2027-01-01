"""What each of the student's settings is (task 5.2): its key, its default, how a stored
value is read back, and its valid range or choices. Free of Qt (task 7.4): ``AppSettings``
in ``ui/settings/store.py`` keeps them in the settings file.

A stored value that cannot be read (an old or hand-edited file) counts as the default.
``ALL_SETTINGS`` lists every one, for Reset to defaults.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Final

from notes_helper.core import notemate
from notes_helper.core.bin import BIN_DAY_CHOICES, BIN_DAYS
from notes_helper.core.customise import DEFAULT_OPACITY as DEFAULT_TINT
from notes_helper.core.customise import MAX_OPACITY, MIN_OPACITY, Slot, is_colour
from notes_helper.core.flashcards import DEFAULT_RULES
from notes_helper.core.notemate_idle import Liveliness, State
from notes_helper.core.theme_styles import AccentName, StyleName, is_style_name
from notes_helper.core.versions import MOST_CHOICES, RECENT_DAY_CHOICES, RECENT_DAYS

# Keys and limits the reader also uses (``ui/reader/state.py``).
TEXT_SIZE_SETTING: Final = "reader/text_size"  # pixels; set by the Settings screen (5.2)
DRAG_HANDLES_SETTING: Final = "editor/drag_handles"  # set by the Settings screen (5.2)
SELECT_BLOCKS_SETTING: Final = "editor/select_blocks"  # set by the Settings screen (5.2)
DEFAULT_TEXT_SIZE: Final = 16
MIN_TEXT_SIZE: Final = 11
MAX_TEXT_SIZE: Final = 28

Focus = tuple[float, float]


class Theme(StrEnum):
    LIGHT = "light"
    DARK = "dark"
    SYSTEM = "system"


class WorkshopTool(StrEnum):
    """The Workshop's tools (task 8.7), in the order its switch shows them."""

    FLASHCARDS = "flashcards"
    CONCEPT_MAPS = "concept_maps"
    GRAPH_SKETCHER = "graph_sketcher"


class Motion(StrEnum):
    """Interface motion (task 7.8): how much the interface animates. Reduced keeps fades
    and the row glow, with no sliding or smooth scrolling."""

    SYSTEM = "system"  # follow the operating system's animation setting
    FULL = "full"
    REDUCED = "reduced"
    OFF = "off"


class SidebarStart(StrEnum):
    EXPANDED = "expanded"
    COLLAPSED = "collapsed"
    LAST = "last"  # as the student last left it


class CardSize(StrEnum):
    COMPACT = "compact"
    LARGE = "large"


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


class CardOrder(StrEnum):  # task 8.18: the order of a flashcard session
    OVERDUE = "overdue"  # the most overdue first, then the new ones
    MIXED = "mixed"


class Schedule(StrEnum):
    """How often an automatic backup runs (task 5.4)."""

    OFF = "off"
    DAILY = "daily"
    WEEKLY = "weekly"


class Place(StrEnum):
    """Where a wallpaper shows."""

    HOME = "home"  # the Notebooks screen
    NOTEBOOK = "notebook"  # inside a notebook: its notes, the reader and edit mode


class Rotation(StrEnum):
    """How the Home wallpaper changes (task 7.5)."""

    DEFAULT = "default"  # the one chosen picture
    CYCLE = "cycle"  # the next picture of the set each time Home opens
    SLIDESHOW = "slideshow"  # the next picture every so often while Home is open


@dataclass(frozen=True)
class Setting[T]:
    key: str
    default: T
    parse: Callable[[object], T | None]


@dataclass(frozen=True)
class Flag:
    """Reads a stored on/off value."""

    def __call__(self, value: object) -> bool | None:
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


@dataclass(frozen=True)
class IntIn:
    """Reads a whole number, clamped to ``low``..``high``."""

    low: int
    high: int

    def __call__(self, value: object) -> int | None:
        try:
            number = int(str(value)) if value is not None else None
        except ValueError:
            return None
        return None if number is None else min(max(number, self.low), self.high)


@dataclass(frozen=True)
class FloatIn:
    """Reads a number, clamped to ``low``..``high``."""

    low: float
    high: float

    def __call__(self, value: object) -> float | None:
        try:
            number = float(str(value)) if value is not None else None
        except ValueError:
            return None
        return None if number is None else min(max(number, self.low), self.high)


@dataclass(frozen=True)
class IntOf:
    """Reads a whole number that must be one of ``choices``."""

    choices: tuple[int, ...]

    def __call__(self, value: object) -> int | None:
        try:
            number = int(str(value))
        except ValueError:
            return None
        return number if number in self.choices else None


@dataclass(frozen=True)
class Text:
    """Reads a string."""

    def __call__(self, value: object) -> str | None:
        return value if isinstance(value, str) else None


@dataclass(frozen=True)
class EnumOf[E: StrEnum]:
    """Reads one of the values of ``kind``."""

    kind: type[E]

    def __call__(self, value: object) -> E | None:
        try:
            return self.kind(str(value))
        except ValueError:
            return None


@dataclass(frozen=True)
class StyleKey:
    """Reads a style's name (task 7.19): a ``StyleName``, or an imported style's
    ``imported-<slug>``. Whether that one is still there is ``style_of``'s to say."""

    def __call__(self, value: object) -> str | None:
        text = str(value)
        try:
            return StyleName(text)
        except ValueError:
            return text if is_style_name(text) else None


@dataclass(frozen=True)
class Colour:
    """Reads a ``#rrggbb`` colour, or "" for none."""

    def __call__(self, value: object) -> str | None:
        if value == "":
            return ""
        return value.lower() if isinstance(value, str) and is_colour(value) else None


_bool: Final = Flag()
_text: Final = Text()


# Appearance
THEME: Final = Setting("appearance/theme", Theme.DARK, EnumOf(Theme))
# Task 7.6: the style (a family with a light and a dark version), its accent, and True
# black for OLED screens (dark versions only). A style or accent this version does not
# know, from a newer version's backup, reads as the default. Task 7.19: or an imported
# style's name; one no longer there draws as Default.
STYLE: Final[Setting[str]] = Setting("appearance/style", StyleName.DEFAULT, StyleKey())
ACCENT: Final = Setting("appearance/accent", AccentName.OWN, EnumOf(AccentName))
TRUE_BLACK: Final = Setting("appearance/true_black", False, _bool)
# Task 7.9, Customise: a colour ("" for the style's own) and an opacity per panel, and the
# text colour ("" for the style's own), drawn over the style (``core.customise``).
TEXT_COLOUR: Final = Setting("appearance/text_colour", "", Colour())


@dataclass(frozen=True)
class PanelSettings:
    colour: Setting[str]
    opacity: Setting[int]  # percent


PANELS: Final = {
    slot: PanelSettings(
        Setting(f"appearance/panel_{slot.value}/colour", "", Colour()),
        Setting(
            f"appearance/panel_{slot.value}/opacity",
            DEFAULT_TINT,
            IntIn(MIN_OPACITY, MAX_OPACITY),
        ),
    )
    for slot in Slot
}
CUSTOMISE_SETTINGS: Final[tuple[Setting[Any], ...]] = (
    TEXT_COLOUR,
    *(s for keys in PANELS.values() for s in (keys.colour, keys.opacity)),
)
# "Play animated pictures": animated covers and wallpapers play (the key is older).
ANIMATIONS: Final = Setting("appearance/animations", True, _bool)
INTERFACE_MOTION: Final = Setting("appearance/motion", Motion.SYSTEM, EnumOf(Motion))
# Task 9.18: the notebook cards on Home. Large is about the size they had before 9.6.
CARD_SIZE: Final = Setting("appearance/card_size", CardSize.COMPACT, EnumOf(CardSize))
# Reader
TEXT_SIZE: Final = Setting(
    TEXT_SIZE_SETTING, DEFAULT_TEXT_SIZE, IntIn(MIN_TEXT_SIZE, MAX_TEXT_SIZE)
)
# Task 6.11: the font family of note text; "" for the default.
NOTE_FONT: Final = Setting("reader/font_family", "", _text)
# Task 9.7: the fonts of other languages, as JSON (``core.languages.read_fonts``); "" for none.
LANGUAGE_FONTS: Final = Setting("reader/language_fonts", "", _text)
SIDEBAR_START: Final = Setting("reader/sidebar_start", SidebarStart.EXPANDED, EnumOf(SidebarStart))
# Narrow since task 9.16, about 90 characters a line; an older install keeps its width
# (``AppSettings.keep_old_width``).
READER_WIDTH: Final = Setting("reader/width", ReaderWidth.NARROW, EnumOf(ReaderWidth))
LINE_SPACING: Final = Setting("reader/line_spacing", LineSpacing.COMFORTABLE, EnumOf(LineSpacing))
PAGE_TAGS: Final = Setting("reader/page_tags", PageTags.HOVER, EnumOf(PageTags))
OPEN_AT: Final = Setting("reader/open_at", OpenAt.LAST_PLACE, EnumOf(OpenAt))
REMEMBER_COLLAPSED: Final = Setting("reader/remember_collapsed", True, _bool)
# Task 6.14: a middle-button drag pans the PDF page.
PDF_DRAG_PAN: Final = Setting("reader/pdf_drag_pan", True, _bool)
# Task 6.12: switching views goes to the same page.
SYNC_VIEWS: Final = Setting("reader/sync_views", True, _bool)
# Task 8.6: in Split, the note and the PDF follow each other (also the pane's Link button).
LINK_SCROLL: Final = Setting("reader/link_scroll", False, _bool)
# Focus mode (6.2): the breadcrumb bar, and where search looks.
SHOW_BREADCRUMB: Final = Setting("reader/hoist_breadcrumb", True, _bool)
HOIST_SEARCH: Final = Setting("reader/hoist_search", HoistSearch.BRANCH, EnumOf(HoistSearch))
# The outline (6.3): how deep it goes.
OUTLINE_DEPTH: Final = Setting("reader/outline_depth", OutlineDepth.ALL, EnumOf(OutlineDepth))
# Study mode (6.17)
BLANK_LENGTH: Final = Setting("study/blank_length", BlankLength.FIXED, EnumOf(BlankLength))
STUDY_TYPOS: Final = Setting("study/typos", True, _bool)
# Editor
DRAG_HANDLES: Final = Setting(DRAG_HANDLES_SETTING, True, _bool)
SELECT_BLOCKS: Final = Setting(SELECT_BLOCKS_SETTING, True, _bool)
ESCAPE_LEAVES_ROWS: Final = Setting("editor/escape_leaves_rows", False, _bool)
CONFIRM_DELETE: Final = Setting("editor/confirm_delete", True, _bool)
# Typed LaTeX names (\sigma) become symbols (task 7.22) and $...$ a formula (task 7.23).
# Off for notes with backslashes or dollar signs.
SYMBOL_NAMES: Final = Setting("editor/symbol_names", True, _bool)
# Not chosen by the student, so Reset to defaults leaves it: the symbol picker's Recent
# row, most recent first (task 7.22).
RECENT_SYMBOLS: Final = Setting("editor/recent_symbols", "", _text)
# Not chosen in Settings either, so Reset leaves it: the Workshop tool last used (task 8.7).
WORKSHOP_TOOL: Final = Setting("workshop/tool", WorkshopTool.FLASHCARDS, EnumOf(WorkshopTool))
# Import
REMOVE_WATERMARKS: Final = Setting("import/remove_watermarks", True, _bool)
REMOVE_HEADERS: Final = Setting("import/remove_headers_footers", True, _bool)
REMOVE_PAGE_NUMBERS: Final = Setting("import/remove_page_numbers", True, _bool)
REMOVE_CONTENTS: Final = Setting("import/remove_contents", True, _bool)
# The notes under PowerPoint slides (task 8.5).
REMOVE_SPEAKER_NOTES: Final = Setting("import/remove_speaker_notes", True, _bool)
# Off: an import is saved at once, and the new note says how many items were left out.
REVIEW_IMPORTS: Final = Setting("import/review_before_saving", False, _bool)
# Flashcards (task 8.8): a drilled card that is not due gets a new date too
DRILLS_COUNT: Final = Setting("flashcards/drills_count", False, _bool)
# Task 8.18: how they are scheduled (``core.flashcards.Rules``). The two numbers a day are
# for each notebook; 0 reviews is no limit. Retention is in percent, the wait in days.
NEW_CARD_CHOICES: Final = (5, 10, 15, 20, 30, 50, 100)
REVIEW_CHOICES: Final = (20, 50, 100, 200)
WAIT_CHOICES: Final = (30, 90, 180, 365, 730, 1825)
MIN_RETENTION: Final = 80
MAX_RETENTION: Final = 95
NEW_CARDS: Final = Setting("flashcards/new_a_day", DEFAULT_RULES.new_a_day, IntOf(NEW_CARD_CHOICES))
REVIEWS: Final = Setting(
    "flashcards/reviews_a_day", DEFAULT_RULES.reviews_a_day, IntOf((0, *REVIEW_CHOICES))
)
CARD_RETENTION: Final = Setting(
    "flashcards/retention",
    round(DEFAULT_RULES.retention * 100),
    IntIn(MIN_RETENTION, MAX_RETENTION),
)
LONGEST_WAIT: Final = Setting(
    "flashcards/longest_wait", DEFAULT_RULES.longest_days, IntOf(WAIT_CHOICES)
)
GRADE_DATES: Final = Setting("flashcards/grade_dates", True, _bool)
CARD_ORDER: Final = Setting("flashcards/order", CardOrder.OVERDUE, EnumOf(CardOrder))
# Storage
# Version history (6.1): days every version is kept, and a cap per note (0: no limit).
HISTORY_DAYS: Final = Setting("history/recent_days", RECENT_DAYS, IntOf(RECENT_DAY_CHOICES))
HISTORY_MOST: Final = Setting("history/most", 0, IntOf((0, *MOST_CHOICES)))
BIN_KEEP: Final = Setting("bin/keep_days", BIN_DAYS, IntOf(BIN_DAY_CHOICES))  # 10.2; 0: never
EXPORT_FOLDER: Final = Setting("export/folder_mode", ExportFolder.LAST, EnumOf(ExportFolder))
EXPORT_FIXED_FOLDER: Final = Setting("export/fixed_folder", "", _text)
# Automatic backups (task 5.4): off until the student picks a folder.
BACKUP_SCHEDULE: Final = Setting("backup/schedule", Schedule.OFF, EnumOf(Schedule))
BACKUP_FOLDER: Final = Setting("backup/folder", "", _text)
BACKUP_KEEP: Final = Setting("backup/keep", 10, IntIn(1, 100))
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
GUIDE_NOTEBOOK: Final = Setting("help/guide_notebook", 0, IntIn(0, 2**62))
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
        focus_x=Setting(f"{prefix}/focus_x", 0.5, FloatIn(0.0, 1.0)),
        focus_y=Setting(f"{prefix}/focus_y", 0.5, FloatIn(0.0, 1.0)),
        opacity=Setting(f"{prefix}/opacity", DEFAULT_OPACITY, IntIn(0, 100)),
        dim=Setting(f"{prefix}/dim", DEFAULT_DIM, IntIn(0, MAX_DIM)),
    )


WALLPAPER: Final = {place: _wallpaper(place) for place in Place}

# Home wallpaper rotation (task 7.5). The set is gallery file names joined by
# ``SET_SEPARATOR``; with fewer than two of them, Cycle and Slideshow show the one chosen
# picture, as Default does. The speed is the seconds before the Slideshow's next picture.
SET_SEPARATOR: Final = "|"
SLIDESHOW_SPEEDS: Final = (30, 60, 300, 900)
HOME_ROTATION: Final = Setting("wallpaper/home/mode", Rotation.DEFAULT, EnumOf(Rotation))
HOME_SET: Final = Setting("wallpaper/home/set", "", _text)
HOME_SPEED: Final = Setting("wallpaper/home/speed", 60, IntOf(SLIDESHOW_SPEEDS))
# Not chosen by the student, so Reset to defaults leaves it: the shuffle bag's state
# (``core.shuffle_bag``), so Cycle goes on where it was after a restart.
HOME_BAG: Final = Setting("wallpaper/home/bag", "", _text)


def split_set(text: str) -> tuple[str, ...]:
    """The file names in a stored set, in order, each once."""
    names = (name.strip() for name in text.split(SET_SEPARATOR))
    return tuple(dict.fromkeys(name for name in names if name))


def join_set(names: Iterable[str]) -> str:
    return SET_SEPARATOR.join(dict.fromkeys(name for name in names if name))


# Notemate (task 8.20): one picture over the notebook screen for the whole app. The file
# is the name of the app's copy in ``notemate/`` ("" for none); the place is a fraction of
# the room it can move in (``core.notemate``), so (1, 1) is the bottom-right corner.
NOTEMATE_FILE: Final = Setting("notemate/file", "", _text)
# Task 8.21: each state's set of pictures, main first. ``notemate/file`` stays the Idle
# main picture (so an 8.20 notemate carries over, and an older app still shows it); the
# Idle variants follow it here, joined by ``SET_SEPARATOR``.
NOTEMATE_IDLE_VARIANTS: Final = Setting("notemate/idle_variants", "", _text)
# Task 8.22: the reactions' sets (each whole, main first, joined the same way), and the
# switch that turns the reactions off as a whole (their pictures are kept).
NOTEMATE_TYPING: Final = Setting("notemate/typing", "", _text)
NOTEMATE_HAPPY: Final = Setting("notemate/happy", "", _text)
NOTEMATE_SLEEPING: Final = Setting("notemate/sleeping", "", _text)
NOTEMATE_REACTIONS: Final = Setting("notemate/reactions", True, _bool)
# Task 9.14: how often the variants play.
NOTEMATE_LIVELINESS: Final = Setting("notemate/liveliness", Liveliness.NORMAL, EnumOf(Liveliness))
NOTEMATE_SHOWN: Final = Setting("notemate/shown", True, _bool)
NOTEMATE_SIZE: Final = Setting(
    "notemate/size", notemate.DEFAULT_SIZE, IntIn(notemate.MIN_SIZE, notemate.MAX_SIZE)
)
NOTEMATE_OPACITY: Final = Setting(
    "notemate/opacity", notemate.DEFAULT_OPACITY, IntIn(notemate.MIN_OPACITY, 100)
)
NOTEMATE_CLICK_THROUGH: Final = Setting("notemate/click_through", False, _bool)
NOTEMATE_X: Final = Setting("notemate/x", notemate.DEFAULT_FRACTION[0], FloatIn(0.0, 1.0))
NOTEMATE_Y: Final = Setting("notemate/y", notemate.DEFAULT_FRACTION[1], FloatIn(0.0, 1.0))
NOTEMATE_SETTINGS: Final[tuple[Setting[Any], ...]] = (
    NOTEMATE_FILE,
    NOTEMATE_IDLE_VARIANTS,
    NOTEMATE_TYPING,
    NOTEMATE_HAPPY,
    NOTEMATE_SLEEPING,
    NOTEMATE_REACTIONS,
    NOTEMATE_LIVELINESS,
    NOTEMATE_SHOWN,
    NOTEMATE_SIZE,
    NOTEMATE_OPACITY,
    NOTEMATE_CLICK_THROUGH,
    NOTEMATE_X,
    NOTEMATE_Y,
)
NOTEMATE_PREFIX: Final = "notemate/"
NOTEMATE_REACTION_SETS: Final[dict[State, Setting[str]]] = {
    State.TYPING: NOTEMATE_TYPING,
    State.HAPPY: NOTEMATE_HAPPY,
    State.SLEEPING: NOTEMATE_SLEEPING,
}
# The keys whose change changes a set of pictures.
NOTEMATE_PICTURE_KEYS: Final = frozenset(
    {NOTEMATE_FILE.key, NOTEMATE_IDLE_VARIANTS.key}
    | {setting.key for setting in NOTEMATE_REACTION_SETS.values()}
)

# Which removal reasons of the import (``importer.items.RemovedReason``) each cleanup
# toggle covers. A toggle that is off keeps those items in the note.
CLEANUP: Final[tuple[tuple[Setting[bool], tuple[str, ...]], ...]] = (
    (REMOVE_WATERMARKS, ("watermark",)),
    (REMOVE_HEADERS, ("header", "footer")),
    (REMOVE_PAGE_NUMBERS, ("page_number",)),
    (REMOVE_CONTENTS, ("table_of_contents",)),
    (REMOVE_SPEAKER_NOTES, ("speaker_notes",)),
)

ALL_SETTINGS: Final[tuple[Setting[Any], ...]] = (
    THEME,
    STYLE,
    ACCENT,
    TRUE_BLACK,
    *CUSTOMISE_SETTINGS,
    ANIMATIONS,
    INTERFACE_MOTION,
    CARD_SIZE,
    TEXT_SIZE,
    NOTE_FONT,
    LANGUAGE_FONTS,
    SIDEBAR_START,
    READER_WIDTH,
    LINE_SPACING,
    PAGE_TAGS,
    OPEN_AT,
    REMEMBER_COLLAPSED,
    PDF_DRAG_PAN,
    SYNC_VIEWS,
    LINK_SCROLL,
    SHOW_BREADCRUMB,
    HOIST_SEARCH,
    OUTLINE_DEPTH,
    BLANK_LENGTH,
    STUDY_TYPOS,
    NEW_CARDS,
    REVIEWS,
    CARD_RETENTION,
    LONGEST_WAIT,
    GRADE_DATES,
    CARD_ORDER,
    DRILLS_COUNT,
    DRAG_HANDLES,
    SELECT_BLOCKS,
    ESCAPE_LEAVES_ROWS,
    CONFIRM_DELETE,
    SYMBOL_NAMES,
    REMOVE_WATERMARKS,
    REMOVE_HEADERS,
    REMOVE_PAGE_NUMBERS,
    REMOVE_CONTENTS,
    REMOVE_SPEAKER_NOTES,
    REVIEW_IMPORTS,
    HISTORY_DAYS,
    HISTORY_MOST,
    BIN_KEEP,
    EXPORT_FOLDER,
    EXPORT_FIXED_FOLDER,
    BACKUP_SCHEDULE,
    BACKUP_FOLDER,
    BACKUP_KEEP,
    *(setting for keys in WALLPAPER.values() for setting in keys.all()),
    HOME_ROTATION,
    HOME_SET,
    HOME_SPEED,
    *NOTEMATE_SETTINGS,
)

SHORTCUT_PREFIX: Final = "shortcuts/"
WIDTH_SETTLED: Final = "reader/width_settled"  # True once an old install kept its width
TIP_PREFIX: Final = "tips/"  # one key per one-time tip already shown (task 5.3)

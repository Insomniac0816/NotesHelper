"""The Settings screen (task 5.2, restyled in task 6.15).

Since task 6.15 it has the look of the Getting started notebook (``docs/design/Settings —
Grouped list and search.svg``), without working like one: it is a plain Qt screen, with no
nodes, editing, undo or export.

- Left, the section list (``SettingsNav``), which can never be hidden: group headers, the
  categories with their icons, and each category's sections folding out under it like the
  reader's outline. Reset to defaults sits under it. Up and Down move between categories,
  Left and Right fold one; every category is open again each time Settings opens.
- Right, every category on one scrolling page, like a note: a category's title drawn like a
  chapter, its sections' titles like headings (none where it would repeat the first row),
  the setting rows as cards. A row has a sentence only where its name is not clear by itself
  (task 9.30); the search still finds it by the sentence it had (``found_by``). Clicking a
  category or a section scrolls there; the one in view is marked in the list.
- In the header, a search bar like the reader's finds settings by name, description,
  section and category (and shortcuts by their keys). Matching words are highlighted, the
  current match's card gets the reader's current-match tint, Enter and Shift+Enter step
  through them, and the list shows how many matches each entry holds. Nothing is hidden.

Every control writes its setting at once (``AppSettings``); the open screens listen and
apply it, so nothing needs a restart. The controls follow the settings too, so Reset to
defaults (after asking) shows the defaults straight away.

Storage holds backups (task 5.4, ``docs/design/Settings — Backup.svg``): Back up now (to a
zip the student names), Restore (after a warning; the app then restarts to swap it in), and
automatic backups: Off, Daily or Weekly into a chosen folder, keeping the last N. The work
runs in ``BackupManager``'s worker.

The header has a close button at the top right (task 5.11, ``docs/design/Settings — Close
button.svg``). It, and Esc, ask the window to go back to where Settings was opened from.

Notemate (task 8.20, ``docs/design/Settings — Notemate.svg``): the picture over the
notebook screen. Task 8.21: Idle pictures is a set, the main picture first, then its
variants. Add… copies a picture into the library (``NotemateFiles``); Remove and "Use as
main" act on the one picked in the strip, and a copy no set uses is deleted. A file that
cannot be one gets its reason under its row, in the danger colour. Task 8.22: Reactions,
a switch and a set like Idle's for each of Typing, Happy and Sleeping (greyed out while
the switch is off); Add… on any row also takes a notemate pack (.zip,
``core.notemate_pack``), which asks before replacing or adding to a set with pictures and
then names every picture it skipped.
"""

from __future__ import annotations

import html
import platform
import re
import sys
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from functools import partial
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Final

from PySide6.QtCore import QEvent, QPoint, QSize, Qt, QUrl, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QShowEvent,
    QTextDocumentFragment,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import notemate
from notes_helper.core.dates import moment_text
from notes_helper.core.languages import ABOUT
from notes_helper.core.notemate_idle import (
    MAX_IDLE_PICTURES,
    MAX_PICTURES,
    MAX_REACTION_PICTURES,
    Liveliness,
    State,
    add_limit,
    max_pictures,
)
from notes_helper.core.notemate_pack import (
    OVER_CAP_REASON,
    STATE_NAMES,
    UNREADABLE_REASON,
    NotematePack,
    PackError,
    Skipped,
)
from notes_helper.core.notemate_react import REACTIONS, SLEEP_AFTER, TYPING_LINGER
from notes_helper.core.search import count_text
from notes_helper.core.theme_import import FILE_FILTER as THEME_FILTER
from notes_helper.core.theme_import import ThemeFileError, slug
from notes_helper.core.theme_styles import (
    ACCENTS,
    CREDITS,
    AccentName,
    Credit,
    StyleName,
    all_styles,
    imported_styles,
    set_imported_styles,
    style_of,
)
from notes_helper.core.versions import MOST_CHOICES, RECENT_DAY_CHOICES
from notes_helper.db.backup import BackupError, Schedule, backup_file_name, read_manifest
from notes_helper.db.repository import Repository
from notes_helper.db.themes import ThemeStore, export_to, theme_choices
from notes_helper.error_log import ERROR_LOG_NAME
from notes_helper.ui import shortcuts
from notes_helper.ui.dropdown import Dropdown
from notes_helper.ui.help.menu import SHOW_TIPS_TEXT
from notes_helper.ui.help.tips import ALL_TIPS_ON_TEXT, tips_again_text
from notes_helper.ui.note_font import (
    PREVIEW_TEXT,
    NoteFonts,
    fonts_html,
    installed_families,
    resolve_fonts,
)
from notes_helper.ui.notemate.controls import CornerPicker, NotemateSet, NotemateStrip
from notes_helper.ui.notemate.files import FILE_FILTER as NOTEMATE_FILTER
from notes_helper.ui.notemate.files import NotemateFileError, NotemateFiles, problem_text
from notes_helper.ui.notemate.view import BROKEN_TEXT as NOTEMATE_BROKEN_TEXT
from notes_helper.ui.overlay import (
    ConfirmPopup,
    MessagePopup,
    NamePopup,
    Popup,
    popup_open,
    show_popup,
)
from notes_helper.ui.search_field import SearchField
from notes_helper.ui.settings import store
from notes_helper.ui.settings.appearance import AccentPicker, StylePicker, name_panel
from notes_helper.ui.settings.backup import BackupManager, Job, parse_time
from notes_helper.ui.settings.changelog import CHANGELOG, release_text
from notes_helper.ui.settings.controls import (
    CategoryButton,
    KeyCaps,
    PercentField,
    SegmentedControl,
    SettingRow,
    SettingsSection,
    ShortcutRecorder,
    ToggleSwitch,
)
from notes_helper.ui.settings.customise import CustomisePopup, describe
from notes_helper.ui.settings.language_fonts import LanguageFontList
from notes_helper.ui.settings.nav import NAV_WIDTH, NavCategory, SettingsNav
from notes_helper.ui.settings.store import AppSettings, Place, Setting
from notes_helper.ui.settings.theme_choice import ThemeChoicePopup
from notes_helper.ui.settings.wallpaper import (
    PLACE_NAMES,
    ChooseWallpaperPopup,
    ChooseWallpaperSetPopup,
    WallpaperGallery,
    WallpaperPreview,
    set_count_text,
)
from notes_helper.ui.shortcuts import SHORTCUTS, Group, bind, shown_forms
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import (
    is_light,
    search_field_icons,
    set_icon,
    theme_container,
    theme_signal,
)

APP_NAME: Final = "Notes Helper"
# Where leaving Settings goes (task 5.11), on the close button and the rail's Settings icon.
BACK_TO_NOTE: Final = "Back to your note"
BACK_TO_NOTEBOOKS: Final = "Back to Notebooks"
TEXT_SIZES: Final = (12, 13, 14, 15, 16, 17, 18, 20, 22, 24)
SPEED_LABELS: Final = {30: "30 seconds", 60: "1 minute", 300: "5 minutes", 900: "15 minutes"}
ROTATION_TEXT: Final = (
    "Default shows one picture. Cycle shows the next picture of a set each time the "
    "Notebooks screen opens; Slideshow changes it while the screen is open."
)
SPEED_TEXT: Final = "Time before the next picture."
STYLE_TEXT: Final = (
    "Colours for the whole app. Notes keep their text and highlight colours by name, "
    "so they follow the style."
)
ACCENT_TEXT: Final = "Buttons, selection and titles. The first is the style's own."
# Task 7.19: importing, exporting, renaming and removing styles.
IMPORT_THEME_TITLE: Final = "Import a theme"
IMPORTED_TITLE: Final = "Imported {name}"
IMPORTED_TEXT: Final = "{name} is now your style. Its colours read well as they are."
CANT_IMPORT_TITLE: Final = "Can't import this theme"
EXPORT_STYLE_TITLE: Final = "Export style"
EXPORT_FILTER: Final = "Notes Helper style (*.json)"
EXPORTED_TEXT: Final = "Exported {name} to {path}"
RENAME_STYLE_TITLE: Final = "Rename style"
REMOVE_STYLE_TITLE: Final = "Remove {name}?"
REMOVE_STYLE_MESSAGE: Final = (
    "The style is removed from this app. Notes keep their colours by name, so nothing in "
    "them changes. If it is the style in use, the app goes back to Default."
)
MOTION_TEXT: Final = (
    "Short animations that show what changed. Reduced keeps fades and the glow on the row"
    " you jump to, with no sliding. Follow system uses your computer's animation setting."
)
TRUE_BLACK_TEXT: Final = "A black page for OLED screens, in the dark version of every style."
# Everyday words a setting is found by, though the page does not say them (task 9.17).
CATEGORY_WORDS: Final = {
    "flashcards": "quiz exam test spaced repetition",
    "notemate": "pet mascot companion",
    "shortcuts": "hotkeys hot keys key bindings",
    "wallpaper": "background image",
}
OTHER_WORDS: Final = {
    ("appearance", "Theme"): "dark mode light mode night mode",
    ("appearance", "Style"): "colour scheme skin low vision colour blind accessibility",
    ("appearance", "Text size"): "font size bigger text smaller text larger zoom accessibility",
    ("appearance", "Interface motion"): "animations effects reduce motion",
    ("reader", "Open notes at"): "startup start where I stopped",
    ("editor", "Confirm before deleting blocks"): "ask warn",
    ("storage", "Keep every version for"): "auto save undo older",
    ("storage", "Restore from a backup"): "trash bin deleted undelete recover import settings",
    ("storage", "Back up now"): "export settings move to another computer",
    ("about", "Version"): "update privacy offline internet account password",
}
DATA_FOLDER_WORDS: Final = "where are my notes location move library files disk"
CREDITS_TEXT: Final = "Styles based on open-source colour schemes, used under their licences."
FLASHCARD_CREDITS_TEXT: Final = (
    "Reschedule and the graph of the Card box are inspired by WordVault, by César Del Solar"
    " (aerolith.org). The dates come from FSRS, by Open Spaced Repetition."
)
OCR_CREDITS_TEXT: Final = (
    "Text in scanned pages is read on this computer with the PP-OCRv6 models of PaddleOCR (Apache"
    " 2.0) and ONNX Runtime, by Microsoft (MIT)."
)
CREDITS_BUTTON_TEXT: Final = "Credits"
RESET_TITLE: Final = "Reset every setting?"
RESET_MESSAGE: Final = (
    "Every setting goes back to how it was when the app was new, and both wallpapers are "
    "cleared. Your notebooks, notes and wallpaper gallery stay."
)
DATA_FOLDER_TEXT: Final = (
    "The files here are the app's own copies of your lectures and pictures. Changing or "
    "deleting them can break notes; your original files are never touched. The folder "
    "can't be moved: a database in a cloud-synced folder can be corrupted."
)
WATERMARK_TEXT: Final = "Marks and credit lines repeated on every page."
HEADERS_TEXT: Final = "Lines repeated at the top or bottom of each page."
PAGE_NUMBERS_TEXT: Final = "The number printed on each page."
CONTENTS_TEXT: Final = "Contents, Outline or Agenda pages."
SPEAKER_NOTES_TEXT: Final = "The notes written under PowerPoint slides."
REVIEW_TEXT: Final = "Check each import, and restore what was left out, before it becomes a note."
CLEANUP_NOTE: Final = (
    "The new note says how many items were left out. Crop anything you miss from its original "
    "PDF, copy it from an original PowerPoint or Word file, or turn on Review before saving to "
    "restore items yourself. A type that is off stays in the note."
)
NO_FOLDER_TEXT: Final = "None chosen"
FOLDER_MISSING_TEXT: Final = "Folder missing — using the last folder used"
CHOOSE_EXPORT_TITLE: Final = "Choose the export folder"
BACKUP_NOW_TEXT: Final = (
    "Save everything in one zip: notebooks, notes, pictures, kept originals, covers, wallpapers "
    "and settings."
)
RESTORE_TEXT: Final = "Replace everything in this library with a backup. The app restarts."
RESTORE_TITLE: Final = "Replace your library with this backup?"
RESTORE_MESSAGE: Final = (
    "Everything in the app now (every notebook, note, picture and setting) is replaced by "
    "the backup made {date}. Anything since then is lost. The app restarts to finish."
)
SCHEDULE_TEXT: Final = "Back up the whole library into a folder of your choice."
KEEP_TEXT: Final = "Older automatic backups in the folder are deleted. Other files stay."
NEVER_TEXT: Final = "Never"
BACKING_UP_TEXT: Final = "Backing up…"
CHECKING_TEXT: Final = "Checking the backup…"
SAVED_TEXT: Final = "Saved to {path}"
BACKUP_FOLDER_MISSING: Final = "Folder missing — no backups until it is back"
CHOOSE_BACKUP_FOLDER_TITLE: Final = "Choose the backup folder"
SAVE_BACKUP_TITLE: Final = "Save a backup"
OPEN_BACKUP_TITLE: Final = "Restore from a backup"
ZIP_FILTER: Final = "Backups (*.zip)"
KEEP_COUNTS: Final = (3, 5, 10, 20, 50)
SHORTCUTS_INTRO: Final = (
    "Click Change, then press the keys you want; Esc cancels. Keys for moving between "
    "rows, searching and typing are fixed."
)
# The shortcuts whose name does not say when or where they work (task 9.30).
SHORTCUTS_EXPLAINED: Final = frozenset(
    (
        "full_screen",
        "scroll_table",
        "find",
        "pdf_focus",
        "pdf_page_previous",
        "pdf_page_next",
        "pdf_first_page",
        "pdf_last_page",
        "pdf_zoom_in",
        "pdf_zoom_out",
        "pdf_fit_width",
        "pdf_crop",
        "pdf_link",
        "hoist",
        "outline",
        "subscript",
        "superscript",
        "symbol",
        "link",
        "follow_link",
        "paste_rows",
        "row_menu",
        "more_tools",
        "split_row",
        "line_break",
        "join_rows",
        "stop_typing",
        "equation",
        "highlight",
        "flashcard",
        "review_show",
        "review_grade",
        "review_open",
        "board_new",
        "board_connect",
        "board_line",
        "view_zoom",
        "view_reset",
    )
)
FIXED_KEYS_TIP: Final = "Fixed: these keys can't be changed"

SEARCH_PLACEHOLDER: Final = "Find a setting (Enter / Shift+Enter to cycle)…"
CHANGELOG_BUTTON_TEXT: Final = "What's new"
# Task 7.14: reporting problems, in the browser only on a click
ISSUES_URL: Final = "https://github.com/Insomniac0816/NotesHelper/issues"
REPORT_TEXT: Final = "Report a problem or request a feature"
REPORT_HINT: Final = (
    "Opens the GitHub Issues page. For a problem, say what you did, what you expected, and "
    "the version above. Don't attach notebooks or PDFs that are private."
)
ERROR_LOG_HINT: Final = (  # task 9.1
    "If the app said that something went wrong, the details are in {path}. The app never sends "
    "this file. It can hold file names, so look through it before you share it."
)
COLUMN_GAP: Final = 32  # between the section list and the page
SCROLL_MARGIN: Final = 8  # room above a category or section scrolled to the top

APPEARANCE: Final = "appearance"  # the category the brush on Home opens (task 7.7)

# (key, group, icon, name)
CATEGORIES: Final = (
    (APPEARANCE, "App", "monitor", "Appearance"),
    ("wallpaper", "App", "image", "Wallpaper"),
    ("notemate", "App", "smile", "Notemate"),  # task 8.20
    ("reader", "Reading", "book", "Reader"),
    ("flashcards", "Reading", "cards", "Flashcards"),  # task 8.8
    ("editor", "Editing", "edit", "Editor"),
    ("shortcuts", "Editing", "keyboard", "Shortcuts"),
    ("import", "Library", "upload", "Import"),
    ("storage", "Library", "folder", "Storage"),
    ("about", "Other", "info", "About"),
)


DRILLS_TITLE: Final = "Drills count towards the schedule"  # task 8.8
DRILLS_TEXT: Final = (
    "Off: cards that are not due keep their dates, so a drill is only practice. On: every "
    "answer sets a new date. Cards that are due always count."
)

# Task 8.18: how cards are scheduled.
NEW_CARDS_TITLE: Final = "New cards a day"
NEW_CARDS_TEXT: Final = "For each notebook, so a big chapter does not all arrive at once."
REVIEWS_TITLE: Final = "Reviews a day"
REVIEWS_TEXT: Final = (
    "Cards you have learnt, for each notebook. The most overdue come first; the rest wait "
    "for the next day. New cards don't count."
)
RETENTION_TITLE: Final = "How well to remember"
RETENTION_TEXT: Final = (
    "The share of cards you should still know when they come back. Higher means more reviews. "
    "Dates already set stay; each card follows from its next answer."
)
LONGEST_WAIT_TITLE: Final = "Longest wait"
LONGEST_WAIT_TEXT: Final = "The most time before a card comes back, however well you know it."
WAIT_NAMES: Final = {
    30: "1 month",
    90: "3 months",
    180: "6 months",
    365: "1 year",
    730: "2 years",
    1825: "5 years",
}
GRADE_DATES_TITLE: Final = "Next date on the grade buttons"
GRADE_DATES_TEXT: Final = "Missed, Hard, Good and Easy each show when the card would come back."
CARD_ORDER_TITLE: Final = "Order of the cards"
CARD_ORDER_TEXT: Final = (
    "Most overdue first, with new cards last, or learnt and new cards mixed. For drills too."
)

# Notemate (task 8.20)
NOTEMATE_INTRO: Final = (
    "A small picture that keeps you company inside a notebook. Drag it to move it; drag "
    "its corner or scroll over it to resize."
)
NOTEMATE_PICTURE_TEXT: Final = (
    "The main picture plays most of the time; now and then a variant (a blink, a stretch) "
    "plays once. GIF, animated WebP, PNG or JPEG, or a notemate pack (.zip) that fills "
    "every state at once. Copies are kept in the library, so the originals can move."
)
# Task 8.22: the reactions.
NOTEMATE_REACTIONS_TEXT: Final = (
    "Switch to the pictures below as you type, save or rest. Off: the Idle pictures only."
)
NOTEMATE_STATE_NAMES: Final = STATE_NAMES
NOTEMATE_STATE_TITLES: Final = {
    State.IDLE: "Idle pictures",
    State.TYPING: "Typing",
    State.HAPPY: "Happy",
    State.SLEEPING: "Sleeping",
}
NOTEMATE_STATE_TEXTS: Final = {
    State.IDLE: NOTEMATE_PICTURE_TEXT,
    State.TYPING: (
        f"While you type in edit mode. Back to Idle {TYPING_LINGER:g} s after the last key, "
        "when its loop ends."
    ),
    State.HAPPY: "On Save and when a study round is finished. Plays one loop, then back to Idle.",
    State.SLEEPING: (
        f"After {SLEEP_AFTER / 60:g} minutes with no keyboard or mouse input in a notebook. "
        "Wakes on the next input."
    ),
}
NOTEMATE_NO_PICTURES_TEXT: Final = "No pictures: the notemate stays on Idle."
NOTEMATE_REACTION_BROKEN_TEXT: Final = "A picture here can't be read any more. Remove it."
PACK_ASK_TITLE: Final = 'Add the pack "{name}"?'
PACK_ASK_TEXT: Final = (
    "{states} already {verb} pictures. Replace them, or add the pack's after them?"
)
PACK_DONE_TITLE: Final = "Pack added"
NOTEMATE_HINT_TEXT: Final = (
    f"Up to {MAX_PICTURES} pictures, or {MAX_IDLE_PICTURES} from a pack.\n"
    "Arrow keys pick one; Delete removes it."
)
NOTEMATE_REACTION_HINT_TEXT: Final = (
    f"Up to {MAX_REACTION_PICTURES} pictures.\nArrow keys pick one; Delete removes it."
)
NOTEMATE_VARIANT_BROKEN_TEXT: Final = "A variant's picture can't be read any more. Remove it."
NOTEMATE_LIVELINESS_TITLE: Final = "Liveliness"  # task 9.14
NOTEMATE_LIVELINESS_TEXT: Final = (
    "How often a variant plays. Calm waits twice as long as Normal; Lively, half as long."
)
NOTEMATE_SHOW_TEXT: Final = "Inside a notebook only. {keys} shows or hides it there too."
NOTEMATE_SIZE_TEXT: Final = (
    f"Its longer side, from {notemate.MIN_SIZE} to {notemate.MAX_SIZE} px. Keeps the "
    "picture's shape."
)
NOTEMATE_OPACITY_TEXT: Final = "Lower lets the notes show through it."
NOTEMATE_CLICK_TEXT: Final = (
    "The notemate ignores the mouse, so clicks reach the notes under it. Move and size it "
    "here instead."
)
NOTEMATE_PLACEMENT_TEXT: Final = (
    "Start it in a corner of the notebook screen; drag it anywhere from there. Arrow keys "
    "pick a corner."
)
NOTEMATE_RESET_TEXT: Final = (
    f"Back to the bottom-right corner at {notemate.DEFAULT_SIZE} px, wherever it was dragged."
)
NOTEMATE_CHOOSE_TITLE: Final = "Choose a notemate picture"

TIPS_ROW_TEXT: Final = "Tips show once each. Show them all again, once more."
HISTORY_KEPT_TEXT: Final = "The versions of every note, together."
DEFAULT_FONT_TEXT: Final = "Default"
LANGUAGE_FONTS_TITLE: Final = "Font for other languages"  # task 9.7
LANGUAGE_FONTS_TEXT: Final = (
    "Each language you add is drawn in its own font, even inside one sentence. The others keep "
    "the note font, or the one your computer picks."
)


@dataclass
class NotemateSetRow:
    """One state's row of the notemate (tasks 8.21, 8.22): its Add… button, its strip
    of pictures, and Use as main and Remove for the picked one."""

    state: State
    row: SettingRow
    add: QPushButton
    strip: NotemateStrip
    panel: NotemateSet
    use_main: QPushButton
    remove: QPushButton


def history_text(count: int, size: int) -> str:
    """The Space used row: "12 versions, 340 KB. The versions of every note, together."."""
    if count == 0:
        return f"No versions yet. {HISTORY_KEPT_TEXT}"
    amount = f"{size / 1024:.0f} KB" if size < 1024 * 1024 else f"{size / 1024 / 1024:.1f} MB"
    if size < 1024:
        amount = f"{size} bytes"
    noun = "version" if count == 1 else "versions"
    return f"{count} {noun}, {amount}. {HISTORY_KEPT_TEXT}"


def app_version() -> str:
    try:
        return version("notes-helper")
    except PackageNotFoundError:
        return "1.3.0"


def platform_name() -> str:
    if sys.platform == "darwin":
        return "macOS"
    if sys.platform.startswith("win"):
        return "Windows"
    return platform.system() or "Desktop"


def _round_button(name: str, tip: str) -> QToolButton:
    """A round icon button, as the reader's search buttons."""
    button = QToolButton()
    button.setProperty("role", "iconRound")
    set_icon(button, name, "text")
    button.setIconSize(QSize(22, 22))
    button.setFixedSize(48, 48)
    button.setToolTip(tip)
    button.setAccessibleName(tip)
    return button


Steps = Iterator[None]
DONE: Final = object()


def _polish(root: QWidget) -> None:
    """The style sheet's work on what is new in ``root`` done now, not when it is shown."""
    root.ensurePolished()
    for widget in root.findChildren(QWidget):
        widget.ensurePolished()


class SettingsScreen(QWidget):
    """``category_changed(key)`` fires when another category comes into view.

    ``close_requested`` (task 5.11) fires when the student asks to leave: the close button
    at the top right, or Esc when nothing inside the screen used it. The window decides
    where to go back to, and names it with ``set_back_tip``."""

    category_changed = Signal(str)
    close_requested = Signal()

    def __init__(
        self,
        prefs: AppSettings,
        library_dir: Path,
        repo: Repository | None = None,
        parent: QWidget | None = None,
        *,
        wallpapers: WallpaperGallery | None = None,
        backups: BackupManager | None = None,
        build_now: bool = True,
    ) -> None:
        """With ``build_now`` False only the frame is made: ``build_next`` builds one
        category at a time (the window does that while the app is idle), and
        ``finish_building`` the rest at once."""
        super().__init__(parent)
        self.setObjectName("settingsScreen")
        self._backups = backups
        self._prefs = prefs
        self._library_dir = library_dir
        self.url_opener: Callable[[QUrl], object] = QDesktopServices.openUrl  # tests stub it
        self._repo = repo
        self._wallpapers = wallpapers or WallpaperGallery(library_dir)
        self._themes = ThemeStore(library_dir)  # imported styles (task 7.19)
        self.notemate_files = NotemateFiles(library_dir)  # task 8.20
        self._notemate_errors: dict[State, str] = {}  # why the last file chosen failed
        self.notemate_sets: dict[State, NotemateSetRow] = {}  # task 8.22: by state
        self.notemate_pack_popup: ConfirmPopup | None = None  # the last pack question
        self.notemate_pack_report: MessagePopup | None = None  # what the last pack added
        self._notemate_rows: list[SettingRow] = []  # greyed out with no notemate
        self.look_source: QWidget | None = None  # the button being picked (task 8.33)
        self._refreshers: list[Callable[[], None]] = []
        self._combo_refreshers: dict[str, Callable[[], None]] = {}
        self._rows: list[SettingRow] = []
        self.controls: dict[str, QWidget] = {}  # by setting key, for tests
        self.previews: dict[Place, WallpaperPreview] = {}
        self.choose_buttons: dict[Place, QPushButton] = {}
        self.home_set_button: QPushButton | None = None
        self.home_set_row: SettingRow | None = None
        self.home_speed_row: SettingRow | None = None
        self.sliders: dict[tuple[Place, str], QSlider] = {}
        self.percent_fields: dict[tuple[Place, str], PercentField] = {}
        self.recorders: dict[str, ShortcutRecorder] = {}
        self._fixed_caps: dict[str, KeyCaps] = {}
        self._shortcut_rows: dict[str, SettingRow] = {}
        # Where each part of the page is (task 6.15)
        self._building = ""  # the category being built
        self._blocks: dict[str, QWidget] = {}  # each category's part of the page
        self._sections: dict[str, list[SettingsSection]] = {}
        self._place: dict[SettingRow, tuple[str, int]] = {}  # row -> category, section
        self._extra_search: dict[SettingRow, str] = {}  # more words a row is found by
        self._other_words: dict[SettingRow, str] = {}
        # How many versions there are and their size: read once each time Settings opens, not at
        # every change, as it goes through the whole history (task 9.17).
        self._history: tuple[int, int] | None = None
        self._in_view: tuple[str, int | None] | None = None
        self._scroll_target: tuple[str, int | None, int] | None = None
        # Search (task 6.15)
        self.matches: list[SettingRow] = []
        self.current_match: int | None = None
        self._marked: dict[QLabel, tuple[str, str]] = {}  # label -> (plain, marked) text

        title = QLabel("Settings")
        title.setProperty("role", "screenTitle")
        title_box = QWidget()
        title_box.setObjectName("settingsTitleBox")
        title_row = QHBoxLayout(title_box)
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.addWidget(title)
        title_box.setFixedWidth(NAV_WIDTH + COLUMN_GAP)  # the search lines up with the page
        self.search = SearchField()
        self.search.setObjectName("settingsSearch")
        self.search.setAccessibleName("Find a setting")
        self.search.setPlaceholderText(SEARCH_PLACEHOLDER)
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(200)
        self.search.setMaximumWidth(560)
        search_field_icons(self.search, "Find a setting")
        self.search.textChanged.connect(self._on_search_changed)
        bind(
            self,
            "find",
            self.focus_search,
            context=Qt.ShortcutContext.WindowShortcut,
            guard=lambda: self.isVisible() and not popup_open(self),
        )
        self.search.next_requested.connect(self.next_match)
        self.search.previous_requested.connect(self.previous_match)
        self.match_count = QLabel()
        self.match_count.setObjectName("matchCount")
        self.match_count.setProperty("role", "muted")
        self.match_count.setAccessibleName("Matches")
        self.match_count.hide()
        self.previous_button = _round_button("match_previous", "Previous match")
        self.previous_button.clicked.connect(self.previous_match)
        self.next_button = _round_button("match_next", "Next match")
        self.next_button.clicked.connect(self.next_match)
        for button in (self.previous_button, self.next_button):
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the keyboard stays in the search
            button.hide()
        self.close_button = QToolButton()
        self.close_button.setObjectName("settingsCloseButton")
        self.close_button.setProperty("role", "iconRound")
        set_icon(self.close_button, "close", "text")
        self.close_button.setIconSize(QSize(22, 22))
        self.close_button.setFixedSize(48, 48)
        self.close_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_button.setAccessibleName("Close Settings")
        self.close_button.clicked.connect(self.close_requested)
        self.set_back_tip(BACK_TO_NOTEBOOKS)
        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)
        header.addWidget(title_box, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.search, 1, Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.match_count, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.previous_button, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.next_button, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addStretch(1)
        header.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignVCenter)

        # Right: every category on one page
        content = QWidget()
        content.setObjectName("settingsPage")
        page = QVBoxLayout(content)
        page.setContentsMargins(0, 0, 16, 24)
        page.setSpacing(40)
        self._builders: dict[str, Callable[[QVBoxLayout], Steps]] = {
            "appearance": self._build_appearance,
            "wallpaper": self._build_wallpaper,
            "notemate": self._build_notemate,
            "reader": self._build_reader,
            "flashcards": self._build_flashcards,
            "editor": self._build_editor,
            "shortcuts": self._build_shortcuts,
            "import": self._build_import,
            "storage": self._build_storage,
            "about": self._build_about,
        }
        self._page_layout = page
        page.addStretch(1)  # categories go in above it
        self._steps = self._build_steps()
        self._built = False
        self._laying_out = False
        self.page_scroll = QScrollArea()
        self.page_scroll.setObjectName("settingsPageScroll")
        self.page_scroll.setWidgetResizable(True)
        self.page_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.page_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.page_scroll.setWidget(content)
        theme_container(self, self.page_scroll, self.page_scroll.viewport(), content)
        self.page_scroll.verticalScrollBar().valueChanged.connect(self._on_page_scrolled)

        self._columns = QHBoxLayout()  # the section list joins when every category is built
        self._columns.setSpacing(COLUMN_GAP)
        self._columns.addWidget(self.page_scroll, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 28, 24, 24)
        layout.setSpacing(24)
        layout.addLayout(header)
        layout.addLayout(self._columns, 1)
        if build_now:
            self.finish_building()

    # Building in steps

    @property
    def built(self) -> bool:
        return self._built

    def build_next(self) -> bool:
        """Do the next small step: a few rows, styled, or a part of the section list. True
        while more is left to build."""
        if self._built:
            return False
        self._built = next(self._steps, DONE) is DONE
        return not self._built

    def _build_steps(self) -> Steps:
        """Every step, in order. Each is short: the app builds Settings just after it starts,
        and a click waits for the step that runs (task 9.17)."""
        for key, *_ in CATEGORIES:
            yield from self._build_category(key)
        yield from self._build_nav()

    @contextmanager
    def only(self, key: str) -> Iterator[None]:
        """Only the category ``key`` on the page, for a first show that nobody sees: the first
        layout of the whole page at once froze the app for a third of a second (task 9.17)."""
        self._laying_out = True
        bar = Qt.ScrollBarPolicy
        self.page_scroll.setVerticalScrollBarPolicy(bar.ScrollBarAlwaysOn)  # its usual width
        for other, block in self._blocks.items():
            block.setVisible(other == key)
        try:
            yield
        finally:
            for block in self._blocks.values():
                block.show()
            self.page_scroll.setVerticalScrollBarPolicy(bar.ScrollBarAsNeeded)
            self._laying_out = False

    def finish_building(self) -> None:
        """Build whatever is left, now."""
        while self.build_next():
            pass

    def _build_category(self, key: str) -> Steps:
        name = next(n for k, _g, _i, n in CATEGORIES if k == key)
        block = QWidget()
        block.setObjectName("settingsCategory")
        theme_container(block)
        layout = QVBoxLayout(block)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(24)
        category_title = QLabel(name)
        category_title.setObjectName("pageTitle")
        layout.addWidget(category_title)
        self._building = key
        self._sections[key] = []
        page = self._page_layout
        page.insertWidget(page.count() - 1, block)  # before the stretch
        for _ in self._builders[key](layout):
            _polish(block)
            yield
        self._building = ""
        self._blocks[key] = block
        _polish(block)
        yield

    def _build_nav(self) -> Steps:
        """The section list and Reset to defaults, then the controls filled in."""
        self.nav = SettingsNav()
        self._columns.insertWidget(0, self.nav)
        for key, group_name, icon_name, name in CATEGORIES:
            self.nav.add_category(
                NavCategory(
                    key,
                    group_name,
                    icon_name,
                    name,
                    tuple(s.title_label.text() for s in self._sections[key]),
                )
            )
            _polish(self.nav)
            yield
        self.nav.category_chosen.connect(self.show_category)
        self.nav.section_chosen.connect(self.show_section)
        self.nav.escape_pressed.connect(self.close_requested)
        self.category_buttons: dict[str, CategoryButton] = {
            key: self.nav.button(key) for key in self.nav.category_keys()
        }
        self.reset_button = QPushButton("Reset to defaults")
        self.reset_button.setObjectName("resetButton")
        set_icon(self.reset_button, "reset", "danger", 18)
        self.reset_button.setToolTip("Put every setting back as it was when the app was new")
        self.reset_button.clicked.connect(self.ask_reset)
        self.nav.add_footer(self.reset_button)
        _polish(self.nav)
        yield
        for refresh in self._refreshers:
            refresh()
            yield
        self._prefs.changed.connect(self._on_setting)
        theme_signal().changed.connect(self._restyle)
        self.refresh()
        self._show_in_view(CATEGORIES[0][0], None)

    # Categories and sections

    @property
    def category(self) -> str:
        """The category in view (its entry has the pill)."""
        return self._in_view[0] if self._in_view is not None else ""

    @property
    def in_view(self) -> tuple[str, int | None] | None:
        """The category and section in view (None: the category's title)."""
        return self._in_view

    def block(self, key: str) -> QWidget:
        """Category ``key``'s part of the page."""
        return self._blocks[key]

    def sections(self, key: str) -> list[SettingsSection]:
        return list(self._sections[key])

    @Slot(str)
    def show_category(self, key: str) -> None:
        """Scroll the page to category ``key``'s title."""
        if key in self._blocks:
            self._scroll_to(key, None, self._blocks[key])

    @Slot(str, int)
    def show_section(self, key: str, index: int) -> None:
        """Scroll the page to section ``index`` of category ``key``."""
        sections = self._sections.get(key, [])
        if 0 <= index < len(sections):
            self._scroll_to(key, index, sections[index])

    def _top_of(self, widget: QWidget) -> int:
        content = self.page_scroll.widget()
        return widget.mapTo(content, QPoint(0, 0)).y() if content is not None else 0

    def _scroll_to(self, key: str, index: int | None, widget: QWidget) -> None:
        """Bring ``widget`` to the top of the page, as far as the page goes. Near the end
        the page cannot scroll that far: the list still marks what was chosen, until the
        page is scrolled another way."""
        bar = self.page_scroll.verticalScrollBar()
        value = min(max(self._top_of(widget) - SCROLL_MARGIN, 0), bar.maximum())
        self._scroll_target = (key, index, value)
        if bar.value() != value:
            bar.setValue(value)  # its signal marks the target
        else:
            self._on_page_scrolled(value)

    @Slot(int)
    def _on_page_scrolled(self, value: int) -> None:
        target = self._scroll_target
        if target is not None and target[2] == value:
            self._show_in_view(target[0], target[1])
            return
        self._scroll_target = None
        self._show_in_view(*self._found_in_view(value))

    def _found_in_view(self, value: int) -> tuple[str, int | None]:
        """The last category title or section title at or above the top of the page."""
        line = value + SCROLL_MARGIN + 1
        found: tuple[str, int | None] = (CATEGORIES[0][0], None)
        for key, *_ in CATEGORIES:
            if self._top_of(self._blocks[key]) > line:
                break
            found = (key, None)
            for index, section in enumerate(self._sections[key]):
                if self._top_of(section) > line:
                    break
                found = (key, index)
        return found

    def _show_in_view(self, key: str, index: int | None) -> None:
        old = self._in_view
        self._in_view = (key, index)
        self.nav.set_in_view(key, index)
        if old is None or old[0] != key:
            self.category_changed.emit(key)

    def set_back_tip(self, text: str) -> None:
        """Name where leaving goes on the close button: "Back to your note", say. The
        keys of the Settings shortcut follow, as recorded."""
        shortcuts.set_tip(self.close_button, "settings", f"{text} ({{keys}})")

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Up and Down on a category move to the one above or below (the list folds one
        with Left and Right). Esc leaves Settings when it reaches the screen: a key
        recorder, the search field with text, an open dropdown or a pop-up keeps it for
        itself."""
        if event.key() == Qt.Key.Key_Escape and not event.modifiers():
            if not popup_open(self):
                self.close_requested.emit()
            event.accept()
            return
        focused = self.focusWidget()
        if isinstance(focused, CategoryButton):
            key = Qt.Key(event.key())
            step = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}.get(key)
            if step is not None:
                keys = [k for k, *_ in CATEGORIES]
                index = min(max(keys.index(focused.key) + step, 0), len(keys) - 1)
                self.show_category(keys[index])
                self.category_buttons[keys[index]].setFocus(Qt.FocusReason.TabFocusReason)
                event.accept()
                return
        super().keyPressEvent(event)

    def rows(self, key: str | None = None) -> list[SettingRow]:
        """The setting rows (of one category)."""
        if key is None:
            return list(self._rows)
        return [r for r in self._rows if self._place.get(r, ("", 0))[0] == key]

    # Building

    def _section(self, layout: QVBoxLayout, title: str, *, titled: bool = True) -> SettingsSection:
        """``titled`` False: the title is only in the section list, as on the page it would
        say the same as the first row."""
        section = SettingsSection(title, titled=titled)
        layout.addWidget(section)
        self._sections[self._building].append(section)
        return section

    def _row(
        self,
        section: SettingsSection,
        title: str,
        description: str = "",
        control: QWidget | None = None,
        *,
        found_by: str = "",
    ) -> SettingRow:
        """``found_by``: a sentence the row does not show, as its name is clear; the search
        and a screen reader still have it."""
        row = SettingRow(title, description, control, found_by=found_by)
        self._rows.append(row)
        self._place[row] = (self._building, self._sections[self._building].index(section))
        self._other_words[row] = OTHER_WORDS.get((self._building, title), "")
        return section.add(row)

    def _toggle(self, setting: Setting[bool], name: str) -> ToggleSwitch:
        switch = ToggleSwitch(name)
        switch.toggled.connect(lambda on: self._prefs.set(setting, on))

        def refresh() -> None:
            switch.blockSignals(True)
            switch.setChecked(self._prefs.get(setting))
            switch.blockSignals(False)
            switch.update()

        self._refreshers.append(refresh)
        self.controls[setting.key] = switch
        return switch

    def _set_from[T](self, source: QWidget, setting: Setting[T], value: T) -> None:
        """Set what the student picked with ``source``: a new look spreads from it."""
        self.look_source = source
        try:
            self._prefs.set(setting, value)
        finally:
            self.look_source = None

    def _segmented[E: StrEnum](
        self, setting: Setting[E], options: Sequence[tuple[E, str]], name: str
    ) -> SegmentedControl:
        control = SegmentedControl([(v.value, label) for v, label in options], name)
        kind = type(setting.default)
        control.changed.connect(
            lambda value: self._set_from(control.button(value), setting, kind(value))
        )
        self._refreshers.append(lambda: control.set_value(self._prefs.get(setting).value))
        self.controls[setting.key] = control
        return control

    def _combo[T](
        self,
        setting: Setting[T],
        options: Sequence[tuple[T, str]],
        name: str,
        pick: Callable[[T], None] | None = None,
    ) -> QComboBox:
        """A drop-down for ``setting``. Picking an option sets it, or calls ``pick`` with
        the option's value, which then decides."""
        combo = Dropdown()
        combo.setObjectName("settingCombo")
        combo.setAccessibleName(name)
        combo.setMinimumWidth(170)
        for value, label in options:
            combo.addItem(label, value)

        def picked(index: int) -> None:
            value = combo.itemData(index)
            if pick is None:
                self._prefs.set(setting, value)
            else:
                pick(value)

        combo.activated.connect(picked)

        def refresh() -> None:
            index = combo.findData(self._prefs.get(setting))
            combo.blockSignals(True)
            combo.setCurrentIndex(max(index, 0))
            combo.blockSignals(False)

        self._refreshers.append(refresh)
        self._combo_refreshers[setting.key] = refresh
        self.controls[setting.key] = combo
        return combo

    def _build_appearance(self, layout: QVBoxLayout) -> Steps:
        theme = self._section(layout, "Theme", titled=False)
        self._row(
            theme,
            "Theme",
            control=self._segmented(
                store.THEME,
                [
                    (store.Theme.LIGHT, "Light"),
                    (store.Theme.DARK, "Dark"),
                    (store.Theme.SYSTEM, "System"),
                ],
                "Theme",
            ),
            found_by=(
                "Light or dark version of the style. System follows your computer's day and night."
            ),
        )
        yield
        yield from self._build_styles(theme)
        yield
        note_text = self._section(layout, "Note text")
        self._row(
            note_text,
            "Text size",
            control=self._combo(store.TEXT_SIZE, [(s, f"{s} px") for s in TEXT_SIZES], "Text size"),
            found_by="Adjust note text without changing the rest of the app.",
        )
        self._row(
            note_text,
            "Note font",
            control=self._font_control(),
            found_by="From the fonts on this computer. Headings keep their size and weight.",
        )
        self._build_language_fonts(note_text)
        yield
        motion = self._section(layout, "Motion")
        self._row(
            motion,
            "Play animated pictures",
            control=self._toggle(store.ANIMATIONS, "Play animated pictures"),
            found_by="Animated covers and wallpapers play. Off shows their first frame.",
        )
        self._row(  # task 7.8
            motion,
            "Interface motion",
            MOTION_TEXT,
            self._combo(
                store.INTERFACE_MOTION,
                [
                    (store.Motion.SYSTEM, "Follow system"),
                    (store.Motion.FULL, "Full"),
                    (store.Motion.REDUCED, "Reduced"),
                    (store.Motion.OFF, "Off"),
                ],
                "Interface motion",
            ),
        )

    def _build_styles(self, theme: SettingsSection) -> Steps:
        """Task 7.6: Style, Accent and True black, under Theme."""
        self.style_picker = StylePicker()
        self.style_picker.picked.connect(
            lambda value: self._set_from(
                self.style_picker.tiles[value],
                store.STYLE,
                store.STYLE.parse(value) or StyleName.DEFAULT,
            )
        )
        self.style_picker.import_requested.connect(self.import_theme)
        self.style_picker.export_requested.connect(self.export_style)
        self.style_picker.rename_requested.connect(self.rename_style)
        self.style_picker.remove_requested.connect(self.remove_style)
        self.style_row = self._row(theme, "Style", found_by=STYLE_TEXT)
        self.style_row.add_details(self.style_picker)
        self.style_row.set_details_open(True)
        self._style_search()
        self.controls[store.STYLE.key] = self.style_picker
        yield
        # Task 7.9: the student's own panel and text colours, in a pop-up of their own.
        self.customise_button = QPushButton("Customise…")
        self.customise_button.setObjectName("customiseButton")
        self.customise_button.setAutoDefault(False)
        self.customise_button.clicked.connect(self.open_customise)
        self.customise_row = self._row(
            theme, "Customise", "Your own colours.", self.customise_button
        )
        self._extra_search[self.customise_row] = (
            "colour panel side rail sidebar page pdf pane home background toolbar text opacity"
        )
        self._refreshers.append(self._show_customise)
        self.accent_picker = AccentPicker()
        self.accent_picker.picked.connect(
            lambda value: self._set_from(
                self.accent_picker.swatches[AccentName(value)], store.ACCENT, AccentName(value)
            )
        )
        self.accent_row = self._row(
            theme, "Accent", control=self.accent_picker, found_by=ACCENT_TEXT
        )
        # Both know the page's width by the style cards: they need about the same room.
        self.style_picker.columns_changed.connect(
            lambda columns: self.accent_picker.set_wrapped(columns == 1)
        )
        self.accent_row.add_details(name_panel(self.accent_picker.name_label))
        self.accent_row.set_details_open(True)
        self._extra_search[self.accent_row] = " ".join(a.label for a in ACCENTS.values())
        self.controls[store.ACCENT.key] = self.accent_picker
        self.true_black_row = self._row(
            theme,
            "True black",
            TRUE_BLACK_TEXT,
            self._toggle(store.TRUE_BLACK, "True black"),
        )
        self._refreshers.append(self._show_style)

    def _show_customise(self) -> None:
        text, warning = describe(self._prefs)
        self._set_description(self.customise_row, text, warning=warning)

    @Slot()
    def open_customise(self) -> CustomisePopup | None:
        """Customise…: the pop-up; Done keeps what the student set."""
        if popup_open(self):
            return None
        popup = CustomisePopup(self._prefs)
        popup.accepted.connect(lambda: self._prefs.set_customisation(popup.choice))
        show_popup(self, popup)
        return popup

    def _style_search(self) -> None:
        self._extra_search[self.style_row] = "import export theme vscode base16 base24 " + (
            " ".join(
                f"{s.label} {s.description} {s.credit.scheme if s.credit else ''}"
                f" {s.source.credit_line() if s.source else ''}"
                for s in all_styles()
            )
        )

    # Task 7.19: imported styles

    def _styles_changed(self) -> None:
        """The imported styles changed: show them, and let search find them."""
        self.style_picker.set_styles(all_styles())
        self._style_search()
        self._show_style()
        self._show_customise()

    @Slot()
    def import_theme(self) -> Popup | None:
        """Import theme…: pick a file, map it to a style, store it and make it the style
        in use. A file in a VS Code extension leads to the extension's real theme (a list
        to pick from when it has several). Says what was changed to keep it readable, or
        why the file can't be read."""
        if popup_open(self):
            return None
        chosen = self._ask_theme_file(str(Path.home()))
        if not chosen:
            self.style_picker.import_tile.setFocus(Qt.FocusReason.OtherFocusReason)
            return None
        path = Path(chosen)
        choices = theme_choices(path)
        if len(choices.themes) > 1:
            picker = ThemeChoicePopup(choices)
            show_popup(self, picker)

            def picked() -> None:  # after the overlay put the focus back
                if picker.chosen is not None:
                    self._import_path(picker.chosen.file, picker.chosen.label)

            picker.accepted.connect(picked)
            return picker
        if choices.themes:
            return self._import_path(choices.themes[0].file, choices.themes[0].label)
        return self._import_path(path)

    def _import_path(self, path: Path, label: str = "") -> Popup:
        try:
            imported = self._themes.import_file(path, [s.name for s in imported_styles()], label)
        except ThemeFileError as error:
            self.style_picker.import_tile.setFocus(Qt.FocusReason.OtherFocusReason)
            popup: Popup = MessagePopup(CANT_IMPORT_TITLE, str(error))
            popup.setObjectName("themeErrorPopup")
            show_popup(self, popup)
            return popup
        style = imported.style
        set_imported_styles([*imported_styles(), style])
        self._styles_changed()
        self._prefs.set(store.STYLE, style.name)
        self.style_picker.focus_style(style.name)
        lines = imported.report()
        message = "\n".join(lines) if lines else IMPORTED_TEXT.format(name=style.label)
        popup = MessagePopup(IMPORTED_TITLE.format(name=style.label), message)
        popup.setObjectName("themeImportedPopup")
        show_popup(self, popup)
        return popup

    def _ask_theme_file(self, start: str) -> str:
        path, _filter = QFileDialog.getOpenFileName(self, IMPORT_THEME_TITLE, start, THEME_FILTER)
        return path

    @Slot(str)
    def export_style(self, name: str) -> Path | None:
        """Export…: write the style in the app's own format where the student says."""
        style = style_of(name)
        start = Path.home() / f"{slug(style.label)}.json"
        chosen = self._ask_export_path(str(start))
        self.style_picker.focus_style(style.name)
        if not chosen:
            return None
        try:
            path = export_to(style, Path(chosen))
        except ThemeFileError as error:
            self._set_description(self.style_row, str(error), warning=True)
            return None
        self._set_description(self.style_row, EXPORTED_TEXT.format(name=style.label, path=path))
        return path

    def _ask_export_path(self, start: str) -> str:
        path, _filter = QFileDialog.getSaveFileName(self, EXPORT_STYLE_TITLE, start, EXPORT_FILTER)
        return path

    @Slot(str)
    def rename_style(self, name: str) -> NamePopup | None:
        """Rename… an imported style."""
        style = style_of(name)
        if popup_open(self) or not style.imported:
            return None
        popup = NamePopup(RENAME_STYLE_TITLE, style.label, "Rename")
        popup.setObjectName("renameStylePopup")

        def rename() -> None:
            if not popup.name:
                return
            try:
                renamed = self._themes.rename(style, popup.name)
            except ThemeFileError as error:
                self._set_description(self.style_row, str(error), warning=True)
                return
            set_imported_styles(renamed if s.name == name else s for s in imported_styles())
            self._styles_changed()
            if self._prefs.get(store.STYLE) == name:
                self._prefs.changed.emit(store.STYLE.key)  # the label shows in other rows
            self.style_picker.focus_style(name)

        show_popup(self, popup)
        # After the overlay's own slot has put the focus back, so it lands on the tile.
        popup.accepted.connect(rename)
        return popup

    @Slot(str)
    def remove_style(self, name: str) -> ConfirmPopup | None:
        """Remove an imported style, after asking; the style in use falls back to Default.
        The focus goes to the tile before it."""
        style = style_of(name)
        if popup_open(self) or not style.imported:
            return None
        popup = ConfirmPopup(REMOVE_STYLE_TITLE.format(name=style.label), REMOVE_STYLE_MESSAGE,
                             "Remove")  # fmt: skip
        popup.setObjectName("removeStylePopup")

        def remove() -> None:
            names = list(self.style_picker.tiles)
            before = names[max(names.index(name) - 1, 0)]
            try:
                self._themes.remove(name)
            except ThemeFileError as error:
                self._set_description(self.style_row, str(error), warning=True)
                return
            set_imported_styles(s for s in imported_styles() if s.name != name)
            if self._prefs.get(store.STYLE) == name:
                self._prefs.set(store.STYLE, StyleName.DEFAULT)
            self._styles_changed()
            self.style_picker.focus_style(before)

        show_popup(self, popup)
        # After the overlay's own slot has put the focus back, so it lands on the tile.
        popup.accepted.connect(remove)
        return popup

    def _show_style(self) -> None:
        light = is_light(self._prefs.get(store.THEME).value)
        style = style_of(self._prefs.get(store.STYLE))
        if [s.name for s in all_styles()] != list(self.style_picker.tiles):
            self.style_picker.set_styles(all_styles())  # loaded after the screen was made
        self.style_picker.set_light(light)
        self.style_picker.set_value(style.name)
        self.accent_picker.set_style(style, light=light)
        self.accent_picker.set_value(self._prefs.get(store.ACCENT))

    def _font_control(self) -> QWidget:
        """The Note font list (task 6.11's setting), with a line in the chosen font that
        mixes Latin and CJK. A font no longer installed shows as Default, as it draws."""
        combo = self._combo(
            store.NOTE_FONT,
            [("", DEFAULT_FONT_TEXT), *((f, f) for f in installed_families())],
            "Note font",
        )
        combo.setMaxVisibleItems(16)
        combo.setMinimumWidth(220)
        self.font_preview = QLabel(PREVIEW_TEXT)
        self.font_preview.setObjectName("fontPreview")
        self.font_preview.setAccessibleName("Font preview")

        def show() -> None:
            fonts = self._note_fonts()
            family = fonts.family
            # A style sheet, not setFont: the app's style sheet would win over setFont.
            sheet = f"font-family: '{family}';" if family else ""
            self.font_preview.setStyleSheet(sheet)
            self.font_preview.setText(fonts_html(PREVIEW_TEXT, fonts))

        self._refreshers.append(show)
        holder = QWidget()
        holder.setObjectName("fontControl")
        column = QVBoxLayout(holder)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        column.addWidget(combo)
        column.addWidget(self.font_preview)
        return holder

    def _note_fonts(self) -> NoteFonts:
        prefs = self._prefs
        return resolve_fonts(prefs.get(store.NOTE_FONT), prefs.get(store.LANGUAGE_FONTS))

    def _build_language_fonts(self, section: SettingsSection) -> None:
        """Task 9.7: a font for each language the student adds, listed under the row."""
        fonts = LanguageFontList(self._prefs)
        self.language_fonts = fonts
        row = self._row(section, LANGUAGE_FONTS_TITLE, LANGUAGE_FONTS_TEXT, fonts.add)
        row.add_details(fonts)
        self._extra_search[row] = " ".join(about.label for about in ABOUT.values())

        def refresh() -> None:
            fonts.refresh()
            row.set_details_open(bool(fonts.entries))

        self._refreshers.append(refresh)

    def _build_wallpaper(self, layout: QVBoxLayout) -> Steps:
        intro = QLabel(
            "Your own picture behind the app. Cards, the sidebar and the reading column "
            "keep their surfaces, so text never sits on the bare picture."
        )
        intro.setObjectName("pageIntro")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        descriptions = {
            Place.HOME: (
                "Behind the Notebooks screen. Cycle and Slideshow show it while their set "
                "has fewer than two pictures."
            ),
            Place.NOTEBOOK: "Inside a notebook: its notes, the reader and edit mode.",
        }
        for place in Place:
            yield
            section = self._section(layout, PLACE_NAMES[place])
            preview = WallpaperPreview()
            choose = QPushButton("Choose…")
            choose.setObjectName("chooseWallpaper")
            choose.setAccessibleName(f"Choose the {PLACE_NAMES[place].lower()} wallpaper")
            choose.clicked.connect(lambda _=False, p=place: self.choose_wallpaper(p))
            holder = QWidget()
            holder.setObjectName("wallpaperControl")
            row = QHBoxLayout(holder)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(14)
            row.addWidget(preview)
            row.addWidget(choose, 0, Qt.AlignmentFlag.AlignVCenter)
            self.previews[place] = preview
            self.choose_buttons[place] = choose
            self._row(section, "Picture", descriptions[place], holder)
            if place is Place.HOME:
                self._build_rotation(section)
            keys = store.WALLPAPER[place]
            self._row(
                section,
                "Opacity",
                control=self._slider(place, "opacity", keys.opacity, 100),
                found_by="How much of the picture shows. Lower fades it into the background.",
            )
            self._row(
                section,
                "Dimness",
                "Darkens the picture, in Light and Dark.",
                self._slider(place, "dim", keys.dim, store.MAX_DIM),
            )
            self._refreshers.append(partial(self._show_preview, place))

    def _build_rotation(self, section: SettingsSection) -> None:
        """Task 7.5: the Home wallpaper's mode, the set of pictures for Cycle and
        Slideshow, and the Slideshow's speed. The set and speed rows show only when they
        count."""
        self._row(
            section,
            "Rotation",
            ROTATION_TEXT,
            self._segmented(
                store.HOME_ROTATION,
                [
                    (store.Rotation.DEFAULT, "Default"),
                    (store.Rotation.CYCLE, "Cycle"),
                    (store.Rotation.SLIDESHOW, "Slideshow"),
                ],
                "Homepage wallpaper rotation",
            ),
        )
        button = QPushButton("Choose…")
        button.setObjectName("chooseWallpaperSet")
        button.setAccessibleName("Choose the pictures to rotate")
        button.clicked.connect(self.choose_home_set)
        self.home_set_button = button
        self.home_set_row = self._row(section, "Pictures", "", button)
        self.home_speed_row = self._row(
            section,
            "Speed",
            control=self._combo(
                store.HOME_SPEED,
                [(seconds, SPEED_LABELS[seconds]) for seconds in store.SLIDESHOW_SPEEDS],
                "Slideshow speed",
            ),
            found_by=SPEED_TEXT,
        )
        self._refreshers.append(self._show_rotation)

    def _show_rotation(self) -> None:
        mode = self._prefs.get(store.HOME_ROTATION)
        count = len(self._home_pictures())
        if self.home_set_row is not None:
            self.home_set_row.setVisible(mode is not store.Rotation.DEFAULT)
            self._set_description(self.home_set_row, set_count_text(count), warning=count < 2)
        if self.home_speed_row is not None:
            self.home_speed_row.setVisible(mode is store.Rotation.SLIDESHOW)

    def _home_pictures(self) -> tuple[str, ...]:
        """The Home set's pictures still in the gallery."""
        return tuple(n for n in self._prefs.home_set() if self._wallpapers.path(n).is_file())

    def _drop_removed_pictures(self) -> None:
        """A picture taken out of the gallery leaves the Home set too."""
        kept = self._home_pictures()
        if kept != self._prefs.home_set():
            self._prefs.set_home_set(kept)
        self.refresh()

    def choose_home_set(self) -> ChooseWallpaperSetPopup | None:
        """Open the pop-up that ticks the pictures to rotate; Save keeps the set."""
        if popup_open(self):
            return None
        window = self.window().size() if self.window() is not self else QSize(1280, 800)
        popup = ChooseWallpaperSetPopup(self._wallpapers, self._prefs.home_set(), window)
        popup.accepted.connect(lambda: self._prefs.set_home_set(popup.chosen))
        popup.accepted.connect(self._drop_removed_pictures)
        popup.rejected.connect(self._drop_removed_pictures)
        show_popup(self, popup)
        return popup

    def _slider(self, place: Place, name: str, setting: Setting[int], top: int) -> QWidget:
        title = "Dimness" if name == "dim" else name.capitalize()
        field = PercentField(top, f"{PLACE_NAMES[place]} {title.lower()}")
        field.changed.connect(lambda number: self._prefs.set(setting, number))
        self._refreshers.append(lambda: field.set_value(self._prefs.get(setting)))
        self.sliders[(place, name)] = field.slider
        self.percent_fields[(place, name)] = field
        return field

    def _show_preview(self, place: Place) -> None:
        wallpaper = self._prefs.wallpaper(place)
        path = self._wallpapers.path(wallpaper.file) if wallpaper.file else None
        self.previews[place].set_wallpaper(path, wallpaper)
        self.choose_buttons[place].setText("Change…" if wallpaper.file else "Choose…")

    def choose_wallpaper(self, place: Place) -> ChooseWallpaperPopup | None:
        """Open the Choose… pop-up; Save sets the place's wallpaper."""
        if popup_open(self):
            return None
        window = self.window().size() if self.window() is not self else QSize(1280, 800)
        popup = ChooseWallpaperPopup(place, self._wallpapers, self._prefs.wallpaper(place), window)
        popup.accepted.connect(
            lambda: self._prefs.set_wallpaper_file(place, popup.picked, popup.focus_point)
        )
        popup.accepted.connect(self._drop_removed_pictures)
        popup.rejected.connect(self._drop_removed_pictures)
        show_popup(self, popup)
        return popup

    # Notemate (task 8.20)

    def _build_notemate(self, layout: QVBoxLayout) -> Steps:
        intro = QLabel(NOTEMATE_INTRO)
        intro.setObjectName("pageIntro")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        picture = self._section(layout, "Picture")
        # Task 8.21: the Idle set, main first, then its variants.
        idle = self._notemate_set_row(picture, State.IDLE)
        self.notemate_add = idle.add
        self.notemate_strip = idle.strip
        self.notemate_use_main = idle.use_main
        self.notemate_remove = idle.remove
        self.notemate_picture_row = idle.row
        self._extra_search[idle.row] = "gif webp animated mascot companion zip pack"
        self.notemate_liveliness_row = self._row(
            picture,
            NOTEMATE_LIVELINESS_TITLE,
            NOTEMATE_LIVELINESS_TEXT,
            self._segmented(
                store.NOTEMATE_LIVELINESS,
                [
                    (Liveliness.CALM, "Calm"),
                    (Liveliness.NORMAL, "Normal"),
                    (Liveliness.LIVELY, "Lively"),
                ],
                NOTEMATE_LIVELINESS_TITLE,
            ),
        )
        self._extra_search[self.notemate_liveliness_row] = "variants often calm lively timing"
        self.notemate_show_row = self._row(
            picture,
            "Show the notemate",
            NOTEMATE_SHOW_TEXT.format(keys=shortcuts.tip_keys("notemate")),
            self._toggle(store.NOTEMATE_SHOWN, "Show the notemate"),
        )
        # Task 8.22: the reactions, each with a set like Idle's, and their switch.
        yield
        reactions = self._section(layout, "Reactions")
        self.notemate_reactions_row = self._row(
            reactions,
            "React to what you do",
            NOTEMATE_REACTIONS_TEXT,
            self._toggle(store.NOTEMATE_REACTIONS, "React to what you do"),
        )
        self._extra_search[self.notemate_reactions_row] = "typing happy sleeping reactions"
        for state in REACTIONS:
            self._notemate_set_row(reactions, state)
        yield
        look = self._section(layout, "Size and look")
        size = PercentField(
            notemate.MAX_SIZE, "Notemate size", bottom=notemate.MIN_SIZE, suffix=" px"
        )
        size.changed.connect(lambda number: self._prefs.set(store.NOTEMATE_SIZE, number))
        self._refreshers.append(lambda: size.set_value(self._prefs.get(store.NOTEMATE_SIZE)))
        self.controls[store.NOTEMATE_SIZE.key] = size
        opacity = PercentField(100, "Notemate opacity", bottom=notemate.MIN_OPACITY)
        opacity.changed.connect(lambda number: self._prefs.set(store.NOTEMATE_OPACITY, number))
        self._refreshers.append(lambda: opacity.set_value(self._prefs.get(store.NOTEMATE_OPACITY)))
        self.controls[store.NOTEMATE_OPACITY.key] = opacity
        self._notemate_rows = [
            self.notemate_liveliness_row,
            self.notemate_show_row,
            self.notemate_reactions_row,
            self._row(look, "Size", control=size, found_by=NOTEMATE_SIZE_TEXT),
            self._row(look, "Opacity", control=opacity, found_by=NOTEMATE_OPACITY_TEXT),
            self._row(
                look,
                "Click-through",
                NOTEMATE_CLICK_TEXT,
                self._toggle(store.NOTEMATE_CLICK_THROUGH, "Click-through"),
            ),
        ]
        yield
        position = self._section(layout, "Position")
        self.corner_picker = CornerPicker()
        self.corner_picker.picked.connect(
            lambda corner: self._prefs.set_notemate_place(notemate.CORNER_FRACTIONS[corner])
        )
        self.notemate_reset = QPushButton("Reset")
        self.notemate_reset.setObjectName("resetNotemate")
        self.notemate_reset.setAccessibleName("Reset the notemate's position")
        self.notemate_reset.clicked.connect(self.reset_notemate_place)
        self._notemate_rows += [
            self._row(
                position, "Placement", control=self.corner_picker, found_by=NOTEMATE_PLACEMENT_TEXT
            ),
            self._row(
                position,
                "Reset position",
                control=self.notemate_reset,
                found_by=NOTEMATE_RESET_TEXT,
            ),
        ]
        self._refreshers.append(self._show_notemate)

    def _notemate_set_row(self, section: SettingsSection, state: State) -> NotemateSetRow:
        """A state's row: its Add… button, and below, its strip of pictures with Use as
        main and Remove (tasks 8.21, 8.22)."""
        label = NOTEMATE_STATE_TITLES[state]
        lower = label.casefold().replace(" pictures", "")
        add = QPushButton("Add…")
        add.setObjectName("addNotemate")
        add.setAccessibleName(f"Add a {lower} picture or a pack")
        add.clicked.connect(lambda: self.add_notemate_picture(state))
        strip = NotemateStrip(name=label)
        strip.picked.connect(lambda _index: self._show_notemate_buttons(state))
        strip.remove_asked.connect(lambda: self.remove_notemate_picture(state))
        idle = state is State.IDLE
        use_main = QPushButton("Use as main")
        use_main.setObjectName("useNotemateAsMain")
        use_main.setAccessibleName(f"Use the picked {lower} picture as the main one")
        use_main.clicked.connect(lambda: self.use_notemate_as_main(state))
        remove = QPushButton("Remove")
        remove.setObjectName("removeNotemate")
        remove.setAccessibleName(f"Remove the picked {lower} picture")
        remove.clicked.connect(lambda: self.remove_notemate_picture(state))
        hint = NOTEMATE_HINT_TEXT if idle else NOTEMATE_REACTION_HINT_TEXT
        holder = NotemateSet(strip, hint, (use_main, remove))
        row = self._row(section, label, NOTEMATE_STATE_TEXTS[state], add)
        row.add_details(holder)
        built = NotemateSetRow(state, row, add, strip, holder, use_main, remove)
        self.notemate_sets[state] = built
        return built

    def _show_notemate(self) -> None:
        """Each state's row and its strip, and the other rows greyed out with no
        notemate (the reactions too while they are off)."""
        prefs = self._prefs
        ok = False
        for state, built in self.notemate_sets.items():
            names = prefs.notemate_pictures(state)
            oks = built.strip.set_paths([self.notemate_files.path(n) for n in names])
            built.panel.fit()
            built.row.set_details_open(bool(names))
            built.add.setEnabled(len(names) < add_limit(state))
            self._show_notemate_buttons(state)
            if state is State.IDLE:
                ok = bool(oks) and oks[0]
                broken = NOTEMATE_BROKEN_TEXT if names and not ok else ""
            else:
                broken = NOTEMATE_REACTION_BROKEN_TEXT if not all(oks) else ""
            if not broken and not all(oks):
                broken = NOTEMATE_VARIANT_BROKEN_TEXT
            problem = self._notemate_errors.get(state, "") or broken
            text = NOTEMATE_STATE_TEXTS[state]
            if state is not State.IDLE and not names:
                text = f"{text} {NOTEMATE_NO_PICTURES_TEXT}"
            self._set_description(built.row, problem or text, warning=bool(problem))
        for row in self._notemate_rows:
            row.setEnabled(ok)
        reacting = ok and prefs.get(store.NOTEMATE_REACTIONS)
        for state in REACTIONS:
            self.notemate_sets[state].row.setEnabled(reacting)
        self.corner_picker.set_corner(notemate.corner_of(prefs.notemate_place()))
        self._set_description(
            self.notemate_show_row,
            NOTEMATE_SHOW_TEXT.format(keys=shortcuts.tip_keys("notemate")),
        )

    def _show_notemate_buttons(self, state: State = State.IDLE) -> None:
        built = self.notemate_sets[state]
        current = built.strip.current
        built.use_main.setEnabled(current > 0)
        built.remove.setEnabled(current >= 0)

    def _focus_notemate_set(self, state: State = State.IDLE) -> None:
        """The strip after an action on a picture; Add… once the set is empty."""
        built = self.notemate_sets[state]
        if built.strip.tiles:
            built.strip.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            built.add.setFocus(Qt.FocusReason.OtherFocusReason)

    def _keep_notemate_pictures(
        self, names: Sequence[str], current: int, state: State = State.IDLE
    ) -> None:
        """Keep ``names`` as ``state``'s set and pick ``current`` in its strip; copies no
        set uses any more are deleted, once the previews have let go of them."""
        self._prefs.set_notemate_pictures(names, state)
        self._show_notemate()
        built = self.notemate_sets[state]
        built.strip.set_current(current)
        self._show_notemate_buttons(state)
        self.notemate_files.prune(self._prefs.notemate_files_in_use())

    @Slot()
    def add_notemate_picture(self, state: State = State.IDLE) -> bool:
        """Ask for a picture and add it to ``state``'s set (the first Idle one is the main
        one, and shows the notemate), or a notemate pack (.zip, task 8.22) that fills
        every state's set. False if cancelled or it cannot be one: then its reason shows
        under the row and nothing else changes."""
        built = self.notemate_sets[state]
        chosen = self._ask_notemate_file(str(Path.home()))
        built.add.setFocus(Qt.FocusReason.OtherFocusReason)
        if not chosen:
            return False
        if Path(chosen).suffix.casefold() == ".zip":
            return self.add_notemate_pack(Path(chosen), state)
        try:
            name = self.notemate_files.choose(Path(chosen))
        except NotemateFileError as error:
            self._notemate_errors[state] = str(error)
            self._show_notemate()
            return False
        self._notemate_errors.pop(state, None)
        names = self._prefs.notemate_pictures(state)
        if state is State.IDLE and not names:
            self._prefs.set(store.NOTEMATE_SHOWN, True)
        if name not in names:
            names = (*names, name)
        self._keep_notemate_pictures(names, names.index(name), state)
        self._focus_notemate_set(state)
        return True

    def _ask_notemate_file(self, start: str) -> str:
        path, _filter = QFileDialog.getOpenFileName(
            self, NOTEMATE_CHOOSE_TITLE, start, NOTEMATE_FILTER
        )
        return path

    # The notemate pack (task 8.22)

    def add_notemate_pack(self, path: Path, state: State = State.IDLE) -> bool:
        """Open the pack at ``path`` (Add… on ``state``'s row). If a state in it has
        pictures already, ask first: Replace them, Add to them, or Cancel. False if it
        cannot be read (its reason shows under the row) or the question is open."""
        try:
            pack = NotematePack(path)
        except PackError as error:
            self._notemate_errors[state] = problem_text(path.name, str(error))
            self._show_notemate()
            return False
        self._notemate_errors.pop(state, None)
        filled = [s for s in pack.plan.states() if self._prefs.notemate_pictures(s)]
        if not filled:
            self._fill_from_pack(pack, state, replace=True)
            return True
        names = [NOTEMATE_STATE_NAMES[s] for s in filled]
        listed = names[0] if len(names) == 1 else f"{', '.join(names[:-1])} and {names[-1]}"
        verb = "has" if len(names) == 1 else "have"
        popup = ConfirmPopup(
            PACK_ASK_TITLE.format(name=path.name),
            PACK_ASK_TEXT.format(states=listed, verb=verb),
            "Replace them",
            danger=False,
            other_label="Add to them",
        )
        popup.setObjectName("notematePackPopup")
        self.notemate_pack_popup = popup

        answer: list[bool] = []
        popup.accepted.connect(lambda: answer.append(True))

        def closed() -> None:
            """Once the question is gone and the focus back on Add…: the pack's pictures
            go in (the strip then takes the focus), or the pack is let go."""
            if answer:
                self._fill_from_pack(pack, state, replace=not popup.chose_other)
            else:
                pack.close()

        show_popup(self, popup).closed.connect(closed)
        return False

    def _fill_from_pack(self, pack: NotematePack, state: State, *, replace: bool) -> None:
        """Copy the pack's pictures into each state's set (after the ones there, unless
        ``replace``), checked as Add… checks one, up to each state's ``max_pictures``
        (40 for Idle, 4 for a reaction). Then say what
        was added and name everything skipped."""
        skipped: list[Skipped] = list(pack.plan.skipped)
        counts: dict[State, int] = {}
        sets: dict[State, list[str]] = {}
        try:
            for each, entries in pack.plan.sets.items():
                there = list(self._prefs.notemate_pictures(each))
                names = [] if replace else list(there)
                for entry in entries:
                    if len(names) >= max_pictures(each):
                        reason = OVER_CAP_REASON.format(
                            state=NOTEMATE_STATE_NAMES[each], count=max_pictures(each)
                        )
                        skipped.append(Skipped(entry.name, reason))
                        continue
                    data = pack.read(entry)
                    if data is None:
                        skipped.append(Skipped(entry.name, UNREADABLE_REASON))
                        continue
                    try:
                        name = self.notemate_files.choose_data(data, entry.name)
                    except NotemateFileError as error:
                        reason = str(error).removeprefix(f'"{entry.name}" ')
                        skipped.append(Skipped(entry.name, reason))
                        continue
                    if name not in names:
                        names.append(name)
                if not names:  # none of its pictures could be used: the set stays
                    names = there
                sets[each] = names
                counts[each] = len(names)
        finally:
            pack.close()
        if sets.get(State.IDLE) and not self._prefs.notemate_pictures():
            self._prefs.set(store.NOTEMATE_SHOWN, True)
        self._prefs.set_notemate_sets(sets)  # all at once: no copy pruned halfway
        self._show_notemate()
        for each in counts:
            self.notemate_sets[each].strip.set_current(0, emit=False)
            self._show_notemate_buttons(each)
        self.notemate_files.prune(self._prefs.notemate_files_in_use())
        self._focus_notemate_set(state)
        self._show_pack_report(counts, skipped)

    def _show_pack_report(self, counts: dict[State, int], skipped: Sequence[Skipped]) -> None:
        """What the pack added: each state's count, then every skipped entry and why."""
        added = ", ".join(
            f"{NOTEMATE_STATE_NAMES[s]} {n} picture{'s' if n != 1 else ''}"
            for s, n in counts.items()
        )
        text = f"{added}."
        if skipped:
            text += " Skipped:\n" + "\n".join(item.text() for item in skipped)
        popup = MessagePopup(PACK_DONE_TITLE, text)
        popup.setObjectName("notematePackReport")
        popup.message_label.setTextFormat(Qt.TextFormat.PlainText)
        self.notemate_pack_report = popup
        show_popup(self, popup)

    @Slot()
    def remove_notemate_picture(self, state: State = State.IDLE) -> None:
        """Remove the picked picture (and its copy). The next one becomes the main one if
        it was; removing the last Idle one removes the notemate."""
        names = list(self._prefs.notemate_pictures(state))
        index = self.notemate_sets[state].strip.current
        if not 0 <= index < len(names):
            return
        self._notemate_errors.pop(state, None)
        del names[index]
        self._keep_notemate_pictures(names, min(index, len(names) - 1), state)
        self._focus_notemate_set(state)

    @Slot()
    def use_notemate_as_main(self, state: State = State.IDLE) -> None:
        """The picked picture becomes the main one; the old main one a variant."""
        names = list(self._prefs.notemate_pictures(state))
        index = self.notemate_sets[state].strip.current
        if not 0 < index < len(names):
            return
        names.insert(0, names.pop(index))
        self._keep_notemate_pictures(names, 0, state)
        self._focus_notemate_set(state)

    @Slot()
    def reset_notemate_place(self) -> None:
        self._prefs.set_notemate_place(notemate.DEFAULT_FRACTION)
        self._prefs.set(store.NOTEMATE_SIZE, notemate.DEFAULT_SIZE)

    def _build_reader(self, layout: QVBoxLayout) -> Steps:
        text = self._section(layout, "Text")
        self._row(
            text,
            "Line spacing",
            control=self._segmented(
                store.LINE_SPACING,
                [
                    (store.LineSpacing.COMPACT, "Compact"),
                    (store.LineSpacing.COMFORTABLE, "Comfortable"),
                ],
                "Line spacing",
            ),
            found_by="Room between the lines of a note.",
        )
        self._row(
            text,
            "Reader width",
            control=self._segmented(
                store.READER_WIDTH,
                [(store.ReaderWidth.NARROW, "Narrow"), (store.ReaderWidth.WIDE, "Wide")],
                "Reader width",
            ),
            found_by="Narrow keeps lines short and easy to read on a wide window.",
        )
        yield
        page = self._section(layout, "Layout")
        self._row(
            page,
            "Chapter sidebar",
            "Choose its starting state when you open a notebook.",
            self._combo(
                store.SIDEBAR_START,
                [
                    (store.SidebarStart.EXPANDED, "Expanded"),
                    (store.SidebarStart.COLLAPSED, "Collapsed"),
                    (store.SidebarStart.LAST, "As I left it"),
                ],
                "Chapter sidebar",
            ),
        )
        self._row(
            page,
            "Page tags",
            "The page or slide number beside each line.",
            self._segmented(
                store.PAGE_TAGS,
                [
                    (store.PageTags.HOVER, "On hover"),
                    (store.PageTags.ALWAYS, "Always"),
                    (store.PageTags.NEVER, "Never"),
                ],
                "Page tags",
            ),
        )
        yield
        opening = self._section(layout, "Opening notes")
        self._row(
            opening,
            "Open notes at",
            control=self._combo(
                store.OPEN_AT,
                [
                    (store.OpenAt.FIRST_CHAPTER, "The first chapter"),
                    (store.OpenAt.LAST_PLACE, "Where I left off"),
                ],
                "Open notes at",
            ),
            found_by="Start at the first chapter, or where you stopped reading.",
        )
        self._row(
            opening,
            "Remember collapsed sections",
            control=self._toggle(store.REMEMBER_COLLAPSED, "Remember collapsed sections"),
            found_by="Off opens every note fully expanded.",
        )
        yield
        yield from self._build_reader_v11(layout)

    def _build_reader_v11(self, layout: QVBoxLayout) -> Steps:
        """The Reader sections of v1.1's features (task 6.15)."""
        focus = self._section(layout, "Focus mode")
        self._row(
            focus,
            "Show the path bar",
            "The bar above a focused part of a note, with the way back out. "
            "Step out still works without it.",
            self._toggle(store.SHOW_BREADCRUMB, "Show the path bar"),
        )
        self._row(
            focus,
            "Search in focus mode",
            "Find only in the focused part, or in the whole note (leaves focus mode).",
            self._segmented(
                store.HOIST_SEARCH,
                [
                    (store.HoistSearch.BRANCH, "This part"),
                    (store.HoistSearch.WHOLE, "Whole note"),
                ],
                "Search in focus mode",
            ),
        )
        yield
        outline = self._section(layout, "Outline", titled=False)
        self._row(
            outline,
            "Outline depth",
            control=self._combo(
                store.OUTLINE_DEPTH,
                [
                    (store.OutlineDepth.CHAPTERS, "Chapters only"),
                    (store.OutlineDepth.ONE, "Chapters + 1 heading level"),
                    (store.OutlineDepth.TWO, "Chapters + 2 heading levels"),
                    (store.OutlineDepth.THREE, "Chapters + 3 heading levels"),
                    (store.OutlineDepth.ALL, "All levels"),
                ],
                "Outline depth",
            ),
            found_by="How deep the sidebar outline goes. Deeper headings stay in the note.",
        )
        yield
        pdf = self._section(layout, "Original PDF")
        self._row(
            pdf,
            "Same page when switching views",
            "The note and the PDF open where the other side was. Off: each keeps its place.",
            self._toggle(store.SYNC_VIEWS, "Same page when switching views"),
        )
        self._row(
            pdf,
            "Linked scrolling in Split",
            "Scroll the note or the PDF and the other follows. The Link button in Split "
            "turns it on and off too.",
            self._toggle(store.LINK_SCROLL, "Linked scrolling in Split"),
        )
        self._row(
            pdf,
            "Middle-drag moves the page",
            "Hold the middle button and drag to move a zoomed page. A click still "
            "starts autoscroll.",
            self._toggle(store.PDF_DRAG_PAN, "Middle-drag moves the page"),
        )
        yield
        study = self._section(layout, "Study mode")
        self._row(
            study,
            "Blank length",
            "The same width for every blank, so it gives nothing away, or as long as the answer.",
            self._segmented(
                store.BLANK_LENGTH,
                [
                    (store.BlankLength.FIXED, "Same width"),
                    (store.BlankLength.ANSWER, "Answer length"),
                ],
                "Blank length",
            ),
        )
        self._row(
            study,
            "Accept one typo",
            "On answers of 6 letters or more, one wrong, missing or extra letter still "
            "counts as right.",
            self._toggle(store.STUDY_TYPOS, "Accept one typo"),
        )

    def _build_flashcards(self, layout: QVBoxLayout) -> Steps:
        amount = self._section(layout, "Each day")
        self._row(
            amount,
            NEW_CARDS_TITLE,
            NEW_CARDS_TEXT,
            self._combo(
                store.NEW_CARDS,
                [(n, f"{n} cards") for n in store.NEW_CARD_CHOICES],
                NEW_CARDS_TITLE,
            ),
        )
        self._row(
            amount,
            REVIEWS_TITLE,
            REVIEWS_TEXT,
            self._combo(
                store.REVIEWS,
                [*((n, f"{n} cards") for n in store.REVIEW_CHOICES), (0, "No limit")],
                REVIEWS_TITLE,
            ),
        )
        yield
        schedule = self._section(layout, "Schedule")
        share = PercentField(store.MAX_RETENTION, RETENTION_TITLE, bottom=store.MIN_RETENTION)
        share.slider.setPageStep(5)
        share.changed.connect(lambda number: self._prefs.set(store.CARD_RETENTION, number))
        self._refreshers.append(lambda: share.set_value(self._prefs.get(store.CARD_RETENTION)))
        self.controls[store.CARD_RETENTION.key] = share
        self._row(schedule, RETENTION_TITLE, RETENTION_TEXT, share)
        self._row(
            schedule,
            LONGEST_WAIT_TITLE,
            control=self._combo(
                store.LONGEST_WAIT,
                [(days, WAIT_NAMES[days]) for days in store.WAIT_CHOICES],
                LONGEST_WAIT_TITLE,
            ),
            found_by=LONGEST_WAIT_TEXT,
        )
        yield
        session = self._section(layout, "Reviews and drills")
        self._row(
            session,
            CARD_ORDER_TITLE,
            CARD_ORDER_TEXT,
            self._segmented(
                store.CARD_ORDER,
                [
                    (store.CardOrder.OVERDUE, "Overdue first"),
                    (store.CardOrder.MIXED, "Mixed"),
                ],
                CARD_ORDER_TITLE,
            ),
        )
        self._row(
            session,
            GRADE_DATES_TITLE,
            control=self._toggle(store.GRADE_DATES, GRADE_DATES_TITLE),
            found_by=GRADE_DATES_TEXT,
        )
        toggle = self._toggle(store.DRILLS_COUNT, DRILLS_TITLE)
        self._row(session, DRILLS_TITLE, DRILLS_TEXT, toggle)

    def _build_editor(self, layout: QVBoxLayout) -> Steps:
        blocks = self._section(layout, "Blocks")
        self._row(
            blocks,
            "Show block handles",
            control=self._toggle(store.DRAG_HANDLES, "Show block handles"),
            found_by="Show drag handles beside editable blocks.",
        )
        self._row(
            blocks,
            "Select whole blocks",
            "Selecting a heading highlights its subtopics too, so you see what a move "
            "carries. Text edits still change only the rows you select.",
            self._toggle(store.SELECT_BLOCKS, "Select whole blocks"),
        )
        self._row(
            blocks,
            "Confirm before deleting blocks",
            control=self._toggle(store.CONFIRM_DELETE, "Confirm before deleting blocks"),
            found_by=(
                "Ask before Remove line and Drop block. Deleting a note or notebook can't be "
                "undone, so it always asks."
            ),
        )
        yield
        keyboard = self._section(layout, "Keyboard")
        self._row(
            keyboard,
            "Escape leaves the rows",
            "Off: Escape stops typing, then clears the selection. On: a third Escape also "
            "takes the focus off the rows.",
            self._toggle(store.ESCAPE_LEAVES_ROWS, "Escape leaves the rows"),
        )
        self._row(
            keyboard,
            "Type maths as in LaTeX",
            "Typing \\sigma, \\int or \\to then a space makes σ, ∫ or →, and $x+1$ "  # noqa: RUF001
            "makes a formula. Turn it off if you write backslashes or dollar signs in "
            "notes. Code is never changed.",
            self._toggle(store.SYMBOL_NAMES, "Type maths as in LaTeX"),
        )

    def _build_shortcuts(self, layout: QVBoxLayout) -> Steps:
        intro = QLabel(SHORTCUTS_INTRO)
        intro.setObjectName("pageIntro")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        for group in Group:
            section = self._section(layout, group.value)
            for item in SHORTCUTS:
                if item.group is not group:
                    continue
                control: QWidget
                if shortcuts.can_record(item.name):
                    recorder = ShortcutRecorder(shown_forms(item))
                    recorder.setAccessibleName(f"{item.label} keys")
                    recorder.started.connect(partial(self._stop_others, item.name))
                    recorder.recorded.connect(partial(self._on_recorded, item.name))
                    recorder.reset_clicked.connect(partial(self.reset_shortcut, item.name))
                    recorder.stopped.connect(partial(self._show_description, item.name))
                    self.recorders[item.name] = recorder
                    control = recorder
                else:
                    control = self._fixed_caps.setdefault(item.name, KeyCaps(shown_forms(item)))
                    control.setToolTip(FIXED_KEYS_TIP)
                clear = item.name not in SHORTCUTS_EXPLAINED
                row = self._row(
                    section,
                    item.label,
                    "" if clear else item.description,
                    control,
                    found_by=item.description if clear else "",
                )
                self._shortcut_rows[item.name] = row
                # Found by its keys too: "ctrl+shift+o", "alt+right".
                self._extra_search[row] = " ".join(shortcuts.keys(item.name))
                yield
        self._refreshers.append(self._show_shortcuts)

    @property
    def key_caps(self) -> dict[str, KeyCaps]:
        """The caps shown for each shortcut, by name (for tests)."""
        shown = {name: recorder.caps for name, recorder in self.recorders.items()}
        return {**self._fixed_caps, **shown}

    def record_shortcut(self, name: str) -> ShortcutRecorder:
        """Start recording keys for shortcut ``name`` (what Change does)."""
        recorder = self.recorders[name]
        recorder.start()
        return recorder

    def _stop_others(self, name: str) -> None:
        for other, recorder in self.recorders.items():
            if other != name:
                recorder.stop()

    def _on_recorded(self, name: str, keys: str) -> None:
        problem = shortcuts.check_keys(name, keys)
        if problem is not None:
            self._show_description(name, problem)  # keep recording: try other keys
            return
        own = shortcuts.shortcut(name)
        is_own = QKeySequence(keys) in [QKeySequence(k) for k in own.keys]
        self._prefs.set_custom_shortcut(name, None if is_own else keys)
        self.recorders[name].stop()

    @Slot()
    def reset_shortcut(self, name: str) -> None:
        """Back to the shortcut's own keys."""
        self._prefs.set_custom_shortcut(name, None)

    def _show_description(self, name: str, problem: str = "") -> None:
        text = shortcuts.shortcut(name).description if name in SHORTCUTS_EXPLAINED else ""
        self._set_description(self._shortcut_rows[name], problem or text, warning=bool(problem))

    def _show_shortcuts(self) -> None:
        shortcuts.set_custom(self._prefs.custom_shortcuts())  # before the keys are shown
        for name, recorder in self.recorders.items():
            item = shortcuts.shortcut(name)
            recorder.show_keys(shown_forms(item), custom=shortcuts.is_custom(name))

    def _build_import(self, layout: QVBoxLayout) -> Steps:
        cleanup = self._section(layout, "Cleanup")
        for setting, title, description, found_by in (
            (store.REMOVE_WATERMARKS, "Remove watermarks", WATERMARK_TEXT, ""),
            (store.REMOVE_HEADERS, "Remove headers and footers", "", HEADERS_TEXT),
            (store.REMOVE_PAGE_NUMBERS, "Remove page numbers", "", PAGE_NUMBERS_TEXT),
            (store.REMOVE_CONTENTS, "Remove the table of contents", "", CONTENTS_TEXT),
            (store.REMOVE_SPEAKER_NOTES, "Remove speaker notes", "", SPEAKER_NOTES_TEXT),
        ):
            self._row(cleanup, title, description, self._toggle(setting, title), found_by=found_by)
        note = QLabel(CLEANUP_NOTE)
        note.setObjectName("sectionNote")
        note.setWordWrap(True)
        layout.addWidget(note)
        yield
        review = self._section(layout, "Review", titled=False)
        title = "Review before saving"
        self._row(review, title, REVIEW_TEXT, self._toggle(store.REVIEW_IMPORTS, title))

    def _build_storage(self, layout: QVBoxLayout) -> Steps:
        data = self._section(layout, "Data folder")
        self.open_folder_button = QPushButton("Open folder")
        self.open_folder_button.setObjectName("openFolder")
        set_icon(self.open_folder_button, "open_external", "text", 18)
        self.open_folder_button.clicked.connect(self.open_data_folder)
        self.data_folder_row = self._row(
            data, str(self._library_dir), DATA_FOLDER_TEXT, self.open_folder_button
        )
        self._other_words[self.data_folder_row] = DATA_FOLDER_WORDS
        self.data_folder_row.title_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        yield
        history = self._section(layout, "Version history")
        day_names = {1: "1 day", 7: "7 days", 30: "30 days"}
        self._row(
            history,
            "Keep every version for",
            "Then one a day for a month, then one a week. Named versions are always kept.",
            self._combo(
                store.HISTORY_DAYS,
                [(d, day_names.get(d, f"{d} days")) for d in RECENT_DAY_CHOICES],
                "Keep every version for",
            ),
        )
        self._row(
            history,
            "Most versions per note",
            "Past this, a note's oldest versions go first. Named versions don't count.",
            self._combo(
                store.HISTORY_MOST,
                [*((n, f"{n} versions") for n in MOST_CHOICES), (0, "No limit")],
                "Most versions per note",
            ),
        )
        self.history_row = self._row(history, "Space used", HISTORY_KEPT_TEXT)
        self._refreshers.append(self._show_history_size)
        yield
        export = self._section(layout, "Export", titled=False)
        self._row(
            export,
            "Export folder",
            control=self._combo(
                store.EXPORT_FOLDER,
                [
                    (store.ExportFolder.LAST, "The last folder used"),
                    (store.ExportFolder.FIXED, "Always this folder"),
                ],
                "Export folder",
                self._pick_export_mode,
            ),
            found_by="Where Markdown exports are saved first.",
        )
        self.export_choose_button = QPushButton("Choose…")
        self.export_choose_button.setAccessibleName(CHOOSE_EXPORT_TITLE)
        self.export_choose_button.clicked.connect(self.choose_export_folder)
        self.export_folder_row = self._row(
            export, "Folder", NO_FOLDER_TEXT, self.export_choose_button
        )
        self._refreshers.append(self._show_export_folder)
        yield
        yield from self._build_backup(layout)

    @Slot()
    def show_tips_again(self) -> None:
        """Show tips again, and say where they will show: the tips appear later, on the
        screen each belongs to, so the click needs words of its own."""
        self._prefs.show_tips_again()
        self._show_tips_state()
        self.tips_row.description_label.setText(tips_again_text())

    @Slot(str)
    def _on_tip_changed(self, key: str) -> None:
        if key.startswith(store.TIP_PREFIX):
            self._show_tips_state()

    def _show_tips_state(self) -> None:
        """The button works only with a tip to show again; with none, the row says so."""
        seen = bool(self._prefs.seen_tips())
        self.show_tips_button.setEnabled(seen)
        self.tips_row.description_label.setText(TIPS_ROW_TEXT if seen else ALL_TIPS_ON_TEXT)

    def _show_history_size(self) -> None:
        """How much the notes' version history (task 6.1) takes in the library."""
        if self._history is None:
            self._history = self._repo.history_size() if self._repo is not None else (0, 0)
        count, size = self._history
        self.history_row.description_label.setText(history_text(count, size))

    def _show_export_folder(self) -> None:
        """The Folder row: the chosen folder's path, "None chosen", or a warning if the
        folder is gone (exports then fall back to the last folder used)."""
        fixed = self._prefs.get(store.EXPORT_FIXED_FOLDER)
        always = self._prefs.get(store.EXPORT_FOLDER) is store.ExportFolder.FIXED
        missing = bool(fixed) and not Path(fixed).is_dir()
        label = self.export_folder_row.description_label
        label.setText(f"{fixed}\n{FOLDER_MISSING_TEXT}" if missing else fixed or NO_FOLDER_TEXT)
        label.setProperty("warning", missing and always)
        label.style().unpolish(label)
        label.style().polish(label)
        self.export_folder_row.setEnabled(always)

    @property
    def export_folder_missing(self) -> bool:
        """True while the Folder row shows the missing-folder warning."""
        return self.export_folder_row.description_label.property("warning") is True

    def _pick_export_mode(self, mode: store.ExportFolder) -> None:
        """ "Always this folder" with no folder chosen opens the folder picker first;
        cancelling it leaves the setting on "The last folder used"."""
        mode = store.ExportFolder(mode)  # the drop-down gives back plain text
        unset = not self._prefs.get(store.EXPORT_FIXED_FOLDER)
        if mode is store.ExportFolder.FIXED and unset and not self.choose_export_folder():
            self._combo_refreshers[store.EXPORT_FOLDER.key]()  # back to what is set
            return
        self._prefs.set(store.EXPORT_FOLDER, mode)

    @Slot()
    def choose_export_folder(self) -> bool:
        """Ask for the export folder; False if the picker was cancelled."""
        start = self._prefs.get(store.EXPORT_FIXED_FOLDER)
        folder = self._ask_folder(start if start and Path(start).is_dir() else str(Path.home()))
        if folder:
            self._prefs.set(store.EXPORT_FIXED_FOLDER, folder)
        return bool(folder)

    def _ask_folder(self, start: str) -> str:
        return QFileDialog.getExistingDirectory(self, CHOOSE_EXPORT_TITLE, start)

    # Backups (task 5.4)

    def _build_backup(self, layout: QVBoxLayout) -> Steps:
        backup = self._section(layout, "Backup", titled=False)
        self.backup_now_button = QPushButton("Back up…")
        self.backup_now_button.setObjectName("backupNow")
        self.backup_now_button.clicked.connect(self.back_up_now)
        self.backup_now_row = self._row(
            backup, "Back up now", BACKUP_NOW_TEXT, self.backup_now_button
        )
        self.restore_button = QPushButton("Restore…")
        self.restore_button.setObjectName("restoreBackup")
        self.restore_button.clicked.connect(self.choose_restore)
        self.restore_row = self._row(
            backup, "Restore from a backup", RESTORE_TEXT, self.restore_button
        )
        yield
        automatic = self._section(layout, "Automatic backups")
        self.schedule_control = SegmentedControl(
            [(s.value, s.value.capitalize()) for s in Schedule], "Automatic backups"
        )
        self.schedule_control.changed.connect(self._pick_schedule)
        self.controls[store.BACKUP_SCHEDULE.key] = self.schedule_control
        self._row(automatic, "Back up", control=self.schedule_control, found_by=SCHEDULE_TEXT)
        self.backup_choose_button = QPushButton("Choose…")
        self.backup_choose_button.setAccessibleName(CHOOSE_BACKUP_FOLDER_TITLE)
        self.backup_choose_button.clicked.connect(self.choose_backup_folder)
        self.backup_folder_row = self._row(
            automatic, "Folder", NO_FOLDER_TEXT, self.backup_choose_button
        )
        self.keep_row = self._row(
            automatic,
            "Keep",
            KEEP_TEXT,
            self._combo(
                store.BACKUP_KEEP,
                [(n, f"The last {n}") for n in KEEP_COUNTS],
                "Backups to keep",
            ),
        )
        self.last_backup_row = self._row(automatic, "Last backup", NEVER_TEXT)
        self._refreshers.append(self._show_backups)
        if self._backups is not None:
            self._backups.started.connect(self._on_backup_started)
            self._backups.finished.connect(self._on_backup_finished)

    def _set_description(self, row: SettingRow, text: str, *, warning: bool = False) -> None:
        label = row.description_label
        label.setText(text)
        label.setVisible(bool(text))  # a row whose name is clear has one only for a problem
        label.setProperty("warning", warning)
        label.style().unpolish(label)
        label.style().polish(label)

    def _show_backups(self) -> None:
        """The automatic backup rows: the schedule, the folder (or a warning when it is
        gone), and when the last one worked, or why it failed."""
        prefs = self._prefs
        schedule = prefs.get(store.BACKUP_SCHEDULE)
        self.schedule_control.set_value(schedule.value)
        folder = prefs.get(store.BACKUP_FOLDER)
        on = schedule is not Schedule.OFF
        missing = bool(folder) and not Path(folder).is_dir()
        text = f"{folder}\n{BACKUP_FOLDER_MISSING}" if missing and on else folder
        self._set_description(
            self.backup_folder_row, text or NO_FOLDER_TEXT, warning=missing and on
        )
        self.keep_row.setEnabled(on)
        manager = self._backups
        if manager is not None and manager.job is Job.AUTOMATIC:
            self._set_description(self.last_backup_row, BACKING_UP_TEXT)
            return
        last = parse_time(prefs.get(store.LAST_BACKUP))
        when = moment_text(last) if last is not None else NEVER_TEXT
        error = prefs.get(store.BACKUP_ERROR)
        self._set_description(
            self.last_backup_row, f"{when}\n{error}" if error else when, warning=bool(error)
        )

    @property
    def backup_busy(self) -> bool:
        return self._backups is not None and self._backups.busy

    def _show_busy(self) -> None:
        busy = self.backup_busy
        self.backup_now_button.setEnabled(not busy)
        self.restore_button.setEnabled(not busy)

    def _pick_schedule(self, value: str) -> None:
        """Daily or Weekly with no folder chosen opens the folder picker first;
        cancelling it leaves automatic backups off."""
        schedule = Schedule(value)
        unset = not self._prefs.get(store.BACKUP_FOLDER)
        if schedule is not Schedule.OFF and unset and not self.choose_backup_folder():
            self._show_backups()  # back to what is set
            return
        self._prefs.set(store.BACKUP_SCHEDULE, schedule)

    @Slot()
    def choose_backup_folder(self) -> bool:
        """Ask for the backup folder; False if the picker was cancelled."""
        start = self._prefs.get(store.BACKUP_FOLDER)
        folder = self._ask_backup_folder(
            start if start and Path(start).is_dir() else str(Path.home())
        )
        if folder:
            self._prefs.set(store.BACKUP_FOLDER, folder)
        return bool(folder)

    def _ask_backup_folder(self, start: str) -> str:
        return QFileDialog.getExistingDirectory(self, CHOOSE_BACKUP_FOLDER_TITLE, start)

    @Slot()
    def back_up_now(self) -> bool:
        """Ask where to save a backup, then make it in the worker. False if cancelled or
        another backup runs."""
        manager = self._backups
        if manager is None or manager.busy:
            return False
        folder = self._prefs.get(store.BACKUP_FOLDER)
        start = Path(folder) if folder and Path(folder).is_dir() else Path.home()
        chosen = self._ask_save_path(str(start / backup_file_name(datetime.now())))
        if not chosen:
            return False
        target = Path(chosen)
        if target.suffix.lower() != ".zip":
            target = target.with_name(target.name + ".zip")
        return manager.back_up_to(target)

    def _ask_save_path(self, start: str) -> str:
        path, _filter = QFileDialog.getSaveFileName(self, SAVE_BACKUP_TITLE, start, ZIP_FILTER)
        return path

    @Slot()
    def choose_restore(self) -> ConfirmPopup | None:
        """Ask for a backup zip and, after a warning that names its date, check it in the
        worker. A zip that is not a backup, or is too new, is refused here at once."""
        manager = self._backups
        if manager is None or manager.busy or popup_open(self):
            return None
        chosen = self._ask_backup_file(str(Path.home()))
        if not chosen:
            return None
        path = Path(chosen)
        try:
            manifest = read_manifest(path)
        except BackupError as error:
            self._set_description(self.restore_row, str(error), warning=True)
            return None
        made = parse_time(manifest.created_at.replace("Z", "+00:00"))
        date = f"on {moment_text(made)}" if made else "earlier"
        popup = ConfirmPopup(RESTORE_TITLE, RESTORE_MESSAGE.format(date=date), "Replace")
        popup.setObjectName("restorePopup")
        popup.accepted.connect(lambda: manager.check_restore(path))
        show_popup(self, popup)
        return popup

    def _ask_backup_file(self, start: str) -> str:
        path, _filter = QFileDialog.getOpenFileName(self, OPEN_BACKUP_TITLE, start, ZIP_FILTER)
        return path

    @Slot(str)
    def _on_backup_started(self, job: str) -> None:
        self._show_busy()
        if job == Job.MANUAL:
            self._set_description(self.backup_now_row, BACKING_UP_TEXT)
        elif job == Job.RESTORE:
            self._set_description(self.restore_row, CHECKING_TEXT)
        else:
            self._show_backups()

    @Slot(str, bool, str)
    def _on_backup_finished(self, job: str, ok: bool, message: str) -> None:
        self._show_busy()
        if job == Job.MANUAL:
            text = SAVED_TEXT.format(path=message) if ok else message or BACKUP_NOW_TEXT
            self._set_description(self.backup_now_row, text, warning=not ok and bool(message))
        elif job == Job.RESTORE:
            if not ok:
                self._set_description(
                    self.restore_row, message or RESTORE_TEXT, warning=bool(message)
                )
        else:
            self._show_backups()

    @Slot()
    def open_data_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._library_dir)))

    def _build_about(self, layout: QVBoxLayout) -> Steps:
        help_section = self._section(layout, "Help", titled=False)
        self.show_tips_button = QPushButton(SHOW_TIPS_TEXT)
        self.show_tips_button.setObjectName("showTips")
        self.show_tips_button.clicked.connect(self.show_tips_again)
        self.tips_row = self._row(help_section, "Tips", TIPS_ROW_TEXT, self.show_tips_button)
        self._refreshers.append(self._show_tips_state)
        # A tip seen while Settings is open (or built) re-enables the button at once.
        self._prefs.changed.connect(self._on_tip_changed)
        yield
        about = self._section(layout, "Version and credits")
        for title, description, value in (
            ("Application", "", APP_NAME),
            ("Version", "Works offline: no accounts, no tracking.", app_version()),
            ("Platform", "", platform_name()),
        ):
            label = QLabel(value)
            label.setObjectName("settingValue")
            control: QWidget = label
            if title == "Version":
                control = self._version_control(label)
            row = self._row(about, title, description, control)
            if title == "Version":
                self.version_row = row
                row.add_details(self._changelog_panel())
                # The changelog is found by the search too; its match opens the panel.
                self._extra_search[row] = " ".join(release_text(r) for r in CHANGELOG)
        self._build_credits(about)
        thanks = QLabel("WordVault and FSRS")
        thanks.setObjectName("settingValue")
        self.flashcard_credits_row = self._row(about, "Flashcards", FLASHCARD_CREDITS_TEXT, thanks)
        reader = QLabel("PP-OCRv6 and ONNX Runtime")  # task 8.18, for 8.4
        reader.setObjectName("settingValue")
        self.ocr_credits_row = self._row(about, "Scanned pages", OCR_CREDITS_TEXT, reader)
        self._build_report(about)

    def _build_report(self, about: SettingsSection) -> None:
        """Task 7.14: one button opens the GitHub Issues page in the browser, for problems
        and feature requests alike, only on a click: the app sends nothing itself. The
        focus stays on the button."""
        self.report_button = QPushButton(REPORT_TEXT)
        self.report_button.setObjectName("reportButton")
        self.report_button.setToolTip(f"Opens {ISSUES_URL} in your browser")
        self.report_button.clicked.connect(lambda: self._open_issues(self.report_button))
        self.report_row = self._row(
            about,
            "Problems and ideas",
            f"{REPORT_HINT}\n{ERROR_LOG_HINT.format(path=self._library_dir / ERROR_LOG_NAME)}",
            self.report_button,
        )

    def _open_issues(self, button: QPushButton) -> None:
        self.url_opener(QUrl(ISSUES_URL))
        button.setFocus(Qt.FocusReason.OtherFocusReason)

    def _build_credits(self, about: SettingsSection) -> None:
        """Task 7.6: the colour schemes the styles are based on, with their licences."""
        self.credits_button = QPushButton(CREDITS_BUTTON_TEXT)
        self.credits_button.setObjectName("changelogButton")  # looks like What's new
        self.credits_button.setCheckable(True)
        self.credits_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.credits_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.credits_button.setToolTip("The colour schemes behind the styles")
        set_icon(self.credits_button, "chevron_right", "text_muted", 14)
        self.credits_row = self._row(about, "Colour schemes", CREDITS_TEXT, self.credits_button)
        panel = QWidget()
        panel.setObjectName("creditsPanel")
        column = QVBoxLayout(panel)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(6)
        lines = [credit_line(credit) for credit in CREDITS]
        for line in lines:
            text = QLabel(line)
            text.setObjectName("creditText")
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            column.addWidget(text)
        self.credits_row.add_details(panel)
        self._extra_search[self.credits_row] = " ".join(lines)

        def toggled(open_: bool) -> None:
            self.credits_row.set_details_open(open_)
            chevron = "chevron_down" if open_ else "chevron_right"
            set_icon(self.credits_button, chevron, "text_muted", 14)

        self.credits_button.toggled.connect(toggled)

    def _version_control(self, value: QLabel) -> QWidget:
        """The version number, then What's new: a button that opens the changelog."""
        self.changelog_button = QPushButton(CHANGELOG_BUTTON_TEXT)
        self.changelog_button.setObjectName("changelogButton")
        self.changelog_button.setCheckable(True)
        self.changelog_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.changelog_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # icon after
        self.changelog_button.setToolTip("What changed in each version")
        self.changelog_button.toggled.connect(self.set_changelog_open)
        set_icon(self.changelog_button, "chevron_right", "text_muted", 14)
        box = QWidget()
        box.setObjectName("versionValue")
        row = QHBoxLayout(box)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(14)
        row.addWidget(value)
        row.addWidget(self.changelog_button)
        return box

    def _changelog_panel(self) -> QWidget:
        panel = QWidget()
        panel.setObjectName("changelogPanel")
        column = QVBoxLayout(panel)
        column.setContentsMargins(0, 0, 0, 0)  # the row sets the indent: under the title
        column.setSpacing(6)
        for release in CHANGELOG:
            title = QLabel(f"Version {release.version}")
            title.setObjectName("changelogTitle")
            text = QLabel(release_text(release))
            text.setObjectName("changelogText")
            text.setWordWrap(True)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            column.addWidget(title)
            column.addWidget(text)
        self.changelog_texts = panel.findChildren(QLabel)
        return panel

    @property
    def changelog_open(self) -> bool:
        return self.version_row.details_open

    @Slot(bool)
    def set_changelog_open(self, open_: bool) -> None:
        """Open or close the changelog under the Version row. The page is laid out again
        before it is painted: drawn at once, the panel would flash where it was last laid out
        (over the rows above) before it moved to its place."""
        viewport = self.page_scroll.viewport()
        viewport.setUpdatesEnabled(False)
        try:
            self.version_row.set_details_open(open_)
            QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        finally:
            viewport.setUpdatesEnabled(True)
        button = self.changelog_button
        if button.isChecked() != open_:
            button.blockSignals(True)
            button.setChecked(open_)
            button.blockSignals(False)
        set_icon(button, "chevron_down" if open_ else "chevron_right", "text_muted", 14)

    # Search (task 6.15)

    @property
    def query(self) -> str:
        return " ".join(self.search.text().split())

    def search_text(self, row: SettingRow) -> str:
        """What ``row`` is found by anywhere in it: its title, its description (shown or
        not) and a shortcut's keys."""
        words = (
            row.title,
            row.description_label.text(),
            row.found_by,
            self._extra_search.get(row, ""),
        )
        return " ".join(_plain(w) for w in words)

    def heading_text(self, row: SettingRow) -> str:
        """What ``row`` is found by at the start of a word: its section and category
        ("study" finds all of Study mode; "page" does not find all of Homepage), and other
        words a student may have for them or for it (task 9.17)."""
        key, index = self._place[row]
        section = self._sections[key][index].title_label.text()
        name = next(n for k, _g, _i, n in CATEGORIES if k == key)
        also = f"{CATEGORY_WORDS.get(key, '')} {self._other_words.get(row, '')}"
        return f"{section} {name} {also}"

    def is_match(self, row: SettingRow, query: str) -> bool:
        needle = _needle(query)
        if needle.search(self.search_text(row).casefold()):
            return True
        return any(needle.match(w) for w in _word_starts(self.heading_text(row)))

    @Slot()
    def focus_search(self) -> None:
        """The cursor in the search bar, its text selected to type over."""
        self.search.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search.selectAll()

    @Slot(str)
    def _on_search_changed(self, _text: str) -> None:
        self._find()
        if self.matches:
            self._show_match()

    def _find(self) -> None:
        """Find the query again: the rows it matches, in page order. The first is the
        current match."""
        query = self.query.casefold()
        self._unmark()
        rows = [r for r in self._rows if not r.isHidden()]  # not a row that does not count
        self.matches = [r for r in rows if self.is_match(r, query)] if query else []
        self.current_match = 0 if self.matches else None
        self._mark()
        self._show_count()

    @Slot()
    def next_match(self) -> None:
        self._step(1)

    @Slot()
    def previous_match(self) -> None:
        self._step(-1)

    def _step(self, step: int) -> None:
        if not self.matches or popup_open(self):
            return
        current = self.current_match if self.current_match is not None else -step
        self.current_match = (current + step) % len(self.matches)
        self._mark()
        self._show_count()
        self._show_match()

    def _show_match(self) -> None:
        """Open the current match's category in the list and scroll its card into view."""
        if self.current_match is None:
            return
        row = self.matches[self.current_match]
        key, index = self._place[row]
        self.nav.set_open(key, True)
        if row is self.version_row and self._match_in_changelog():
            self.set_changelog_open(True)
            row_layout = row.layout()
            if row_layout is not None:
                row_layout.activate()  # its new height counts for the scroll below
        bar = self.page_scroll.verticalScrollBar()
        top = self._top_of(row)
        height = self.page_scroll.viewport().height()
        if not bar.value() <= top - SCROLL_MARGIN <= bar.value() + height - row.height():
            self._scroll_target = None
            bar.setValue(max(top - height // 3, 0))
        self._show_in_view(key, index)

    def _match_in_changelog(self) -> bool:
        query = self.query
        row = self.version_row
        shown = f"{row.title} {_plain(row.description_label.text())}".casefold()
        return bool(query) and not _needle(query).search(shown)

    def _show_count(self) -> None:
        searching = bool(self.query)
        self.match_count.setVisible(searching)
        self.match_count.setText(
            count_text(len(self.matches), self.current_match) if searching else ""
        )
        for button in (self.previous_button, self.next_button):
            button.setVisible(searching)
            button.setEnabled(len(self.matches) > 0)
        counts: dict[str, int] = {}
        per_section: dict[tuple[str, int], int] = {}
        for row in self.matches:
            key, index = self._place[row]
            counts[key] = counts.get(key, 0) + 1
            per_section[(key, index)] = per_section.get((key, index), 0) + 1
        self.nav.set_counts(counts, per_section)

    def _mark(self) -> None:
        """Highlight the query in the matching cards, and tint the current one."""
        query = self.query
        tokens = current_tokens()
        for number, row in enumerate(self.matches):
            current = number == self.current_match
            _set_property(row, "match", "current" if current else "yes")
            background = tokens.match_current_bg if current else tokens.match_bg
            colour = tokens.on_match_current if current else tokens.text
            for label in (row.title_label, row.description_label):
                if label.shortened:
                    continue  # the row's tint says it matches
                plain = self._marked.get(label, (label.text(), ""))[0]
                marked = _marked_html(plain, query, background, colour)
                if marked is None:
                    continue
                label.setTextFormat(Qt.TextFormat.RichText)
                label.setText(marked)
                self._marked[label] = (plain, marked)

    def _unmark(self) -> None:
        """Every card back to plain text. A label whose text changed since (a backup
        finished, say) keeps its new text."""
        for row in self.matches:
            _set_property(row, "match", "")
        for label, (plain, marked) in self._marked.items():
            if label.text() == marked:
                label.setText(plain)
            label.setTextFormat(Qt.TextFormat.AutoText)
        self._marked.clear()

    # Following the settings

    def refresh(self) -> None:
        """Show every setting's current value in its control."""
        self._history = None  # notes may have been saved since
        self._refresh()

    def _refresh(self) -> None:
        for refresh in self._refreshers:
            refresh()

    @Slot(str)
    def _on_setting(self, key: str) -> None:
        if key in (store.HISTORY_DAYS.key, store.HISTORY_MOST.key) and self._repo is not None:
            # A lower limit takes effect at once, so Space used goes down (cleanup v2 item 1).
            self._repo.retention = store.retention(self._prefs)
            self._repo.prune_all_versions()
            self._history = None
        self._refresh()

    @Slot()
    def _restyle(self) -> None:
        if hasattr(self, "style_picker"):  # System may have switched day and night
            self._show_style()
        if self.matches:  # the highlight colours are the theme's
            self._unmark()
            self._mark()

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)  # a theme container: its sheet paints no background
        painter.fillRect(event.rect(), QColor(current_tokens().window_bg))
        painter.end()

    def showEvent(self, event: QShowEvent) -> None:
        self.finish_building()
        super().showEvent(event)
        if self._laying_out:
            return
        self.refresh()  # notebooks may have been added or renamed
        if not event.spontaneous():  # opened again, not the window coming back
            self.nav.open_all()  # folding a category is not kept (task 6.15)
            self.search.clear()

    # Reset

    @Slot()
    def ask_reset(self) -> ConfirmPopup | None:
        if popup_open(self):
            return None
        popup = ConfirmPopup(RESET_TITLE, RESET_MESSAGE, "Reset")
        popup.setObjectName("resetPopup")
        popup.accepted.connect(self._prefs.reset)
        show_popup(self, popup)
        return popup


def _plain(text: str) -> str:
    """A label's text without the search's own markup."""
    return QTextDocumentFragment.fromHtml(text).toPlainText() if "<span" in text else text


def _word_starts(text: str) -> list[str]:
    """``text`` from the start of each of its words, in lower case: "Study mode" gives
    "study mode" and "mode"."""
    lower = text.casefold()
    return [
        lower[i:]
        for i, c in enumerate(lower)
        if c.isalnum() and (i == 0 or not lower[i - 1].isalnum())
    ]


def _needle(query: str) -> re.Pattern[str]:
    """What finds ``query`` in lower-case text. "color" and "colour" find each other (task
    8.28): the app writes "colour", and many students type "color"."""
    return re.compile(re.sub("colou?r", "colou?r", re.escape(query.casefold())))


def _marked_html(text: str, query: str, background: str, colour: str) -> str | None:
    """``text`` as rich text with each match of ``query`` (any case) highlighted, or None
    when it holds no match."""
    if not query or not text:
        return None
    lower, needle = text.casefold(), _needle(query)
    if len(lower) != len(text) or not needle.search(lower):
        return None  # casefold changed the length: no safe places to mark
    parts: list[str] = []
    at = 0
    for match in needle.finditer(lower):
        found, end = match.span()
        parts.append(html.escape(text[at:found]))
        parts.append(
            f'<span style="background-color:{background}; color:{colour};">'
            f"{html.escape(text[found:end])}</span>"
        )
        at = end
    parts.append(html.escape(text[at:]))
    return "".join(parts).replace("\n", "<br>")


def _set_property(widget: QWidget, name: str, value: str) -> None:
    if widget.property(name) == value:
        return
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def credit_line(credit: Credit) -> str:
    """One colour scheme for About: what is used, its licence and its copyright."""
    return (
        f"{credit.scheme} ({credit.versions}): {credit.licence} License, "
        f"{credit.copyright}. {credit.url}"
    )

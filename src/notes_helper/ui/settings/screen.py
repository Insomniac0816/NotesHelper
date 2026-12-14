"""The Settings screen (task 5.2).

Two columns, as in ``docs/design/settings_reference.png``, in the look of
``docs/design/Settings.png``: the categories at the left under small group labels, with
Reset to defaults at the bottom; the chosen category's sections of setting rows at the
right, scrolling on their own. Up and Down move between categories.

Every control writes its setting at once (``AppSettings``); the open screens listen and
apply it, so nothing needs a restart. The controls follow the settings too, so Reset to
defaults (after asking) shows the defaults straight away.
"""

from __future__ import annotations

import platform
import sys
from collections.abc import Callable, Sequence
from enum import StrEnum
from functools import partial
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Final

from PySide6.QtCore import QSize, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QKeyEvent, QKeySequence, QShowEvent
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from notes_helper.db.repository import Repository
from notes_helper.ui import shortcuts
from notes_helper.ui.help.guide_notebook import guide_id
from notes_helper.ui.help.menu import SHOW_TIPS_TEXT
from notes_helper.ui.overlay import ConfirmPopup, popup_open, show_popup
from notes_helper.ui.settings import store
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
from notes_helper.ui.settings.store import AppSettings, Place, Setting
from notes_helper.ui.settings.wallpaper import (
    PLACE_NAMES,
    ChooseWallpaperPopup,
    WallpaperGallery,
    WallpaperPreview,
)
from notes_helper.ui.shortcuts import SHORTCUTS, Group, shown_forms
from notes_helper.ui.themed import set_icon, theme_signal

APP_NAME: Final = "Notes Helper"
TEXT_SIZES: Final = (12, 13, 14, 15, 16, 17, 18, 20, 22, 24)
RESET_TITLE: Final = "Reset every setting?"
RESET_MESSAGE: Final = (
    "Every setting goes back to how it was when the app was new, and both wallpapers are "
    "cleared. Your notebooks, notes and wallpaper gallery stay."
)
AUTOSAVE_TEXT: Final = (
    "Keep edits without pressing Save. Off, a recovery draft is still written as you "
    "work, so a crash loses nothing, but leaving a note without Save discards its changes."
)
DATA_FOLDER_TEXT: Final = (
    "The files here are the app's own copies of your PDFs and pictures. Changing or "
    "deleting them can break notes; your original PDFs are never touched. The folder "
    "can't be moved: a database in a cloud-synced folder can be corrupted."
)
ASK_EACH_TIME: Final = "Ask each time"
WATERMARK_TEXT: Final = "Marks and credit lines repeated on every page."
HEADERS_TEXT: Final = "Lines repeated at the top or bottom of each page."
PAGE_NUMBERS_TEXT: Final = "The number printed on each page."
CONTENTS_TEXT: Final = "Contents, Outline or Agenda pages."
NO_FOLDER_TEXT: Final = "None chosen"
FOLDER_MISSING_TEXT: Final = "Folder missing — using the last folder used"
CHOOSE_EXPORT_TITLE: Final = "Choose the export folder"
SHORTCUTS_INTRO: Final = (
    "Click Change, then press the keys you want; Esc cancels. Keys for moving between "
    "rows, searching and typing are fixed."
)
FIXED_KEYS_TIP: Final = "Fixed: these keys can't be changed"

# (key, group, icon, name)
CATEGORIES: Final = (
    ("appearance", "App", "monitor", "Appearance"),
    ("wallpaper", "App", "image", "Wallpaper"),
    ("reader", "Reading", "book", "Reader"),
    ("editor", "Editing", "edit", "Editor"),
    ("shortcuts", "Editing", "keyboard", "Shortcuts"),
    ("import", "Library", "upload", "Import"),
    ("storage", "Library", "folder", "Storage"),
    ("about", "Other", "info", "About"),
)


def app_version() -> str:
    try:
        return version("notes-helper")
    except PackageNotFoundError:
        return "0.1.0"


def platform_name() -> str:
    if sys.platform == "darwin":
        return "macOS"
    if sys.platform.startswith("win"):
        return "Windows"
    return platform.system() or "Desktop"


class SettingsScreen(QWidget):
    """``category_changed(key)`` fires when another category is shown."""

    category_changed = Signal(str)

    def __init__(
        self,
        prefs: AppSettings,
        library_dir: Path,
        repo: Repository | None = None,
        parent: QWidget | None = None,
        *,
        wallpapers: WallpaperGallery | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("settingsScreen")
        self._prefs = prefs
        self._library_dir = library_dir
        self._repo = repo
        self._wallpapers = wallpapers or WallpaperGallery(library_dir)
        self._refreshers: list[Callable[[], None]] = []
        self._combo_refreshers: dict[str, Callable[[], None]] = {}
        self._rows: list[SettingRow] = []
        self.controls: dict[str, QWidget] = {}  # by setting key, for tests
        self.previews: dict[Place, WallpaperPreview] = {}
        self.choose_buttons: dict[Place, QPushButton] = {}
        self.sliders: dict[tuple[Place, str], QSlider] = {}
        self.percent_fields: dict[tuple[Place, str], PercentField] = {}
        self.recorders: dict[str, ShortcutRecorder] = {}
        self._fixed_caps: dict[str, KeyCaps] = {}
        self._shortcut_rows: dict[str, SettingRow] = {}

        title = QLabel("Settings")
        title.setProperty("role", "screenTitle")

        # Left column: the categories
        self.nav = QFrame()
        self.nav.setObjectName("settingsNavColumn")
        self._nav_group = QButtonGroup(self)
        self._nav_group.setExclusive(True)
        self.category_buttons: dict[str, CategoryButton] = {}
        nav = QVBoxLayout(self.nav)
        nav.setContentsMargins(0, 0, 0, 0)
        nav.setSpacing(4)
        group = ""
        for key, group_name, icon_name, name in CATEGORIES:
            if group_name != group:
                group = group_name
                label = QLabel(group_name)
                label.setObjectName("navGroupLabel")
                if nav.count():
                    nav.addSpacing(10)
                nav.addWidget(label)
            button = CategoryButton(key, icon_name, name)
            button.clicked.connect(lambda _=False, k=key: self.show_category(k))
            self._nav_group.addButton(button)
            self.category_buttons[key] = button
            nav.addWidget(button)
        nav.addStretch(1)
        self.reset_button = QPushButton("Reset to defaults")
        self.reset_button.setObjectName("resetButton")
        set_icon(self.reset_button, "reset", "danger", 18)
        self.reset_button.setToolTip("Put every setting back as it was when the app was new")
        self.reset_button.clicked.connect(self.ask_reset)
        nav.addWidget(self.reset_button)

        # Right column: one page per category
        self.pages = QStackedWidget()
        self.pages.setObjectName("settingsPages")
        self._pages: dict[str, QScrollArea] = {}
        builders: dict[str, Callable[[QVBoxLayout], None]] = {
            "appearance": self._build_appearance,
            "wallpaper": self._build_wallpaper,
            "reader": self._build_reader,
            "editor": self._build_editor,
            "shortcuts": self._build_shortcuts,
            "import": self._build_import,
            "storage": self._build_storage,
            "about": self._build_about,
        }
        for key, _group, _icon, name in CATEGORIES:
            self._pages[key] = self._page(name, builders[key])

        columns = QHBoxLayout()
        columns.setSpacing(32)
        columns.addWidget(self.nav)
        columns.addWidget(self.pages, 1)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 28, 24, 24)
        layout.setSpacing(24)
        layout.addWidget(title)
        layout.addLayout(columns, 1)

        prefs.changed.connect(self._on_setting)
        theme_signal().changed.connect(self._restyle)
        self.refresh()
        self.show_category(CATEGORIES[0][0])

    # Categories

    @property
    def category(self) -> str:
        button = self._nav_group.checkedButton()
        return button.key if isinstance(button, CategoryButton) else ""

    def page(self, key: str) -> QScrollArea:
        return self._pages[key]

    @Slot(str)
    def show_category(self, key: str) -> None:
        if key not in self._pages:
            return
        self.category_buttons[key].setChecked(True)
        self.pages.setCurrentWidget(self._pages[key])
        self._pages[key].verticalScrollBar().setValue(0)
        self.category_changed.emit(key)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt name)
        """Up and Down on a category move to the one above or below."""
        step = {Qt.Key.Key_Up: -1, Qt.Key.Key_Down: 1}.get(Qt.Key(event.key()))
        focused = self.focusWidget()
        if step is not None and isinstance(focused, CategoryButton):
            keys = [k for k, *_ in CATEGORIES]
            index = min(max(keys.index(focused.key) + step, 0), len(keys) - 1)
            self.show_category(keys[index])
            self.category_buttons[keys[index]].setFocus(Qt.FocusReason.TabFocusReason)
            event.accept()
            return
        super().keyPressEvent(event)

    def rows(self, key: str | None = None) -> list[SettingRow]:
        """The setting rows (of one category's page)."""
        if key is None:
            return list(self._rows)
        page = self._pages[key].widget()
        return [r for r in self._rows if page is not None and page.isAncestorOf(r)]

    # Building

    def _page(self, name: str, build: Callable[[QVBoxLayout], None]) -> QScrollArea:
        content = QWidget()
        content.setObjectName("settingsPage")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 16, 24)
        layout.setSpacing(24)
        title = QLabel(name)
        title.setObjectName("pageTitle")
        layout.addWidget(title)
        build(layout)
        layout.addStretch(1)
        area = QScrollArea()
        area.setObjectName("settingsPageScroll")
        area.setWidgetResizable(True)
        area.setFrameShape(QFrame.Shape.NoFrame)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(content)
        self.pages.addWidget(area)
        return area

    def _section(self, layout: QVBoxLayout, title: str) -> SettingsSection:
        section = SettingsSection(title)
        layout.addWidget(section)
        return section

    def _row(
        self,
        section: SettingsSection,
        icon_name: str,
        title: str,
        description: str = "",
        control: QWidget | None = None,
    ) -> SettingRow:
        row = SettingRow(icon_name, title, description, control)
        self._rows.append(row)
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

    def _segmented[E: StrEnum](
        self, setting: Setting[E], options: Sequence[tuple[E, str]], name: str
    ) -> SegmentedControl:
        control = SegmentedControl([(v.value, label) for v, label in options], name)
        kind = type(setting.default)
        control.changed.connect(lambda value: self._prefs.set(setting, kind(value)))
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
        combo = QComboBox()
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

    def _build_appearance(self, layout: QVBoxLayout) -> None:
        theme = self._section(layout, "Theme")
        self._row(
            theme,
            "palette",
            "Theme",
            "Choose the app's color scheme. System follows your computer.",
            self._segmented(
                store.THEME,
                [
                    (store.Theme.LIGHT, "Light"),
                    (store.Theme.DARK, "Dark"),
                    (store.Theme.SYSTEM, "System"),
                ],
                "Theme",
            ),
        )
        motion = self._section(layout, "Motion")
        self._row(
            motion,
            "sparkle",
            "Play animations",
            "Animated covers and wallpapers play. Off shows their first frame.",
            self._toggle(store.ANIMATIONS, "Play animations"),
        )

    def _build_wallpaper(self, layout: QVBoxLayout) -> None:
        intro = QLabel(
            "Your own picture behind the app. Cards, the sidebar and the reading column "
            "keep their surfaces, so text never sits on the bare picture."
        )
        intro.setObjectName("pageIntro")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        descriptions = {
            Place.HOME: "Behind the Notebooks screen.",
            Place.NOTEBOOK: "Inside a notebook: its notes, the reader and edit mode.",
        }
        for place in Place:
            section = self._section(layout, PLACE_NAMES[place])
            preview = WallpaperPreview()
            choose = QPushButton("Choose...")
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
            self._row(section, "image", "Picture", descriptions[place], holder)
            keys = store.WALLPAPER[place]
            self._row(
                section,
                "droplet",
                "Opacity",
                "How much of the picture shows. Lower fades it into the background.",
                self._slider(place, "opacity", keys.opacity, 100),
            )
            self._row(
                section,
                "monitor",
                "Dimness",
                "Darkens the picture, in Light and Dark.",
                self._slider(place, "dim", keys.dim, store.MAX_DIM),
            )
            self._refreshers.append(partial(self._show_preview, place))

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
        self.choose_buttons[place].setText("Change..." if wallpaper.file else "Choose...")

    def choose_wallpaper(self, place: Place) -> ChooseWallpaperPopup | None:
        """Open the Choose... pop-up; Save sets the place's wallpaper."""
        if popup_open(self):
            return None
        window = self.window().size() if self.window() is not self else QSize(1280, 800)
        popup = ChooseWallpaperPopup(place, self._wallpapers, self._prefs.wallpaper(place), window)
        popup.accepted.connect(
            lambda: self._prefs.set_wallpaper_file(place, popup.picked, popup.focus_point)
        )
        show_popup(self, popup)
        return popup

    def _build_reader(self, layout: QVBoxLayout) -> None:
        text = self._section(layout, "Text")
        self._row(
            text,
            "text_size",
            "Reader text size",
            "Adjust note text without changing the rest of the app.",
            self._combo(store.TEXT_SIZE, [(s, f"{s} px") for s in TEXT_SIZES], "Text size"),
        )
        self._row(
            text,
            "spacing",
            "Line spacing",
            "Room between the lines of a note.",
            self._segmented(
                store.LINE_SPACING,
                [
                    (store.LineSpacing.COMPACT, "Compact"),
                    (store.LineSpacing.COMFORTABLE, "Comfortable"),
                ],
                "Line spacing",
            ),
        )
        self._row(
            text,
            "width",
            "Reader width",
            "Narrow keeps lines short and easy to read on a wide window.",
            self._segmented(
                store.READER_WIDTH,
                [(store.ReaderWidth.NARROW, "Narrow"), (store.ReaderWidth.WIDE, "Wide")],
                "Reader width",
            ),
        )
        page = self._section(layout, "Layout")
        self._row(
            page,
            "sidebar_open",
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
            "tag",
            "Page tags",
            "The page number of the PDF beside each line.",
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
        opening = self._section(layout, "Opening notes")
        self._row(
            opening,
            "bookmark",
            "Open notes at",
            "Start at the first chapter, or where you stopped reading.",
            self._combo(
                store.OPEN_AT,
                [
                    (store.OpenAt.FIRST_CHAPTER, "The first chapter"),
                    (store.OpenAt.LAST_PLACE, "Where I left off"),
                ],
                "Open notes at",
            ),
        )
        self._row(
            opening,
            "collapse_all",
            "Remember collapsed sections",
            "Off opens every note fully expanded.",
            self._toggle(store.REMEMBER_COLLAPSED, "Remember collapsed sections"),
        )

    def _build_editor(self, layout: QVBoxLayout) -> None:
        saving = self._section(layout, "Saving")
        self._row(
            saving, "save", "Autosave", AUTOSAVE_TEXT, self._toggle(store.AUTOSAVE, "Autosave")
        )
        blocks = self._section(layout, "Blocks")
        self._row(
            blocks,
            "grip",
            "Show block handles",
            "Show drag handles beside editable blocks.",
            self._toggle(store.DRAG_HANDLES, "Show block handles"),
        )
        self._row(
            blocks,
            "select",
            "Select whole blocks",
            "Selecting a heading highlights its subtopics too, so you see what a move "
            "carries. Text edits still change only the rows you select.",
            self._toggle(store.SELECT_BLOCKS, "Select whole blocks"),
        )
        self._row(
            blocks,
            "delete",
            "Confirm before deleting blocks",
            "Ask before Remove line and Drop block. Deleting a note or notebook can't be "
            "undone, so it always asks.",
            self._toggle(store.CONFIRM_DELETE, "Confirm before deleting blocks"),
        )
        keyboard = self._section(layout, "Keyboard")
        self._row(
            keyboard,
            "escape",
            "Escape leaves the rows",
            "Off: Escape stops typing, then clears the selection. On: a third Escape also "
            "takes the focus off the rows.",
            self._toggle(store.ESCAPE_LEAVES_ROWS, "Escape leaves the rows"),
        )

    def _build_shortcuts(self, layout: QVBoxLayout) -> None:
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
                row = self._row(section, "keyboard", item.label, item.description, control)
                self._shortcut_rows[item.name] = row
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
        row = self._shortcut_rows[name]
        label = row.description_label
        label.setText(problem or shortcuts.shortcut(name).description)
        label.setProperty("warning", bool(problem))
        label.style().unpolish(label)
        label.style().polish(label)

    def _show_shortcuts(self) -> None:
        shortcuts.set_custom(self._prefs.custom_shortcuts())  # before the keys are shown
        for name, recorder in self.recorders.items():
            item = shortcuts.shortcut(name)
            recorder.show_keys(shown_forms(item), custom=shortcuts.is_custom(name))

    def _build_import(self, layout: QVBoxLayout) -> None:
        cleanup = self._section(layout, "Cleanup")
        for setting, icon_name, title, description in (
            (store.REMOVE_WATERMARKS, "droplet", "Remove watermarks", WATERMARK_TEXT),
            (store.REMOVE_HEADERS, "header", "Remove headers and footers", HEADERS_TEXT),
            (store.REMOVE_PAGE_NUMBERS, "hash", "Remove page numbers", PAGE_NUMBERS_TEXT),
            (store.REMOVE_CONTENTS, "list", "Remove the table of contents", CONTENTS_TEXT),
        ):
            self._row(cleanup, icon_name, title, description, self._toggle(setting, title))
        note = QLabel(
            "Removed items are still listed on the review screen, where you can restore them. "
            "A type that is off stays in the note."
        )
        note.setObjectName("sectionNote")
        note.setWordWrap(True)
        layout.addWidget(note)
        destination = self._section(layout, "Destination")
        self.notebook_combo = QComboBox()
        self.notebook_combo.setObjectName("settingCombo")
        self.notebook_combo.setAccessibleName("Default notebook for imports")
        self.notebook_combo.setMinimumWidth(200)
        self.notebook_combo.activated.connect(self._on_default_notebook)
        self.controls[store.DEFAULT_NOTEBOOK.key] = self.notebook_combo
        self._refreshers.append(self._fill_notebooks)
        self._row(
            destination,
            "notebook",
            "Default notebook",
            "Where imported PDFs go, unless you pick another.",
            self.notebook_combo,
        )

    def _fill_notebooks(self) -> None:
        combo = self.notebook_combo
        combo.blockSignals(True)
        combo.clear()
        combo.addItem(ASK_EACH_TIME, 0)
        repo = self._repo
        hidden = guide_id(repo, self._prefs) if repo is not None else None
        for notebook in repo.list_notebooks() if repo is not None else []:
            if notebook.id != hidden:  # not the Getting started sandbox
                combo.addItem(notebook.name, notebook.id)
        index = combo.findData(self._prefs.get(store.DEFAULT_NOTEBOOK))
        combo.setCurrentIndex(max(index, 0))  # a deleted notebook: ask each time
        combo.blockSignals(False)

    @Slot(int)
    def _on_default_notebook(self, index: int) -> None:
        data = self.notebook_combo.itemData(index)
        self._prefs.set(store.DEFAULT_NOTEBOOK, data if isinstance(data, int) else 0)

    def _build_storage(self, layout: QVBoxLayout) -> None:
        data = self._section(layout, "Data folder")
        self.open_folder_button = QPushButton("Open folder")
        self.open_folder_button.setObjectName("openFolder")
        set_icon(self.open_folder_button, "open_external", "text", 18)
        self.open_folder_button.clicked.connect(self.open_data_folder)
        self.data_folder_row = self._row(
            data, "folder", str(self._library_dir), DATA_FOLDER_TEXT, self.open_folder_button
        )
        self.data_folder_row.title_label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
        )
        export = self._section(layout, "Export")
        self._row(
            export,
            "export",
            "Export folder",
            "Where Markdown exports are saved first.",
            self._combo(
                store.EXPORT_FOLDER,
                [
                    (store.ExportFolder.LAST, "The last folder used"),
                    (store.ExportFolder.FIXED, "Always this folder"),
                ],
                "Export folder",
                self._pick_export_mode,
            ),
        )
        self.export_choose_button = QPushButton("Choose...")
        self.export_choose_button.setAccessibleName(CHOOSE_EXPORT_TITLE)
        self.export_choose_button.clicked.connect(self.choose_export_folder)
        self.export_folder_row = self._row(
            export, "folder", "Folder", NO_FOLDER_TEXT, self.export_choose_button
        )
        self._refreshers.append(self._show_export_folder)
        # Task 5.4 adds automatic backups to this page.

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

    @Slot()
    def open_data_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._library_dir)))

    def _build_about(self, layout: QVBoxLayout) -> None:
        help_section = self._section(layout, "Help")
        self.show_tips_button = QPushButton(SHOW_TIPS_TEXT)
        self.show_tips_button.setObjectName("showTips")
        self.show_tips_button.clicked.connect(self._prefs.show_tips_again)
        self._row(
            help_section,
            "help",
            "Tips",
            "Tips show once each. Show them all again, once more.",
            self.show_tips_button,
        )
        about = self._section(layout, "About")
        for icon_name, title, description, value in (
            ("notebook", "Application", "Organize notebooks, notes, and figures.", APP_NAME),
            ("info", "Version", "Works offline: no accounts, no tracking.", app_version()),
            ("monitor", "Platform", "A study workspace built for desktop.", platform_name()),
        ):
            label = QLabel(value)
            label.setObjectName("settingValue")
            self._row(about, icon_name, title, description, label)

    # Following the settings

    def refresh(self) -> None:
        """Show every setting's current value in its control."""
        for refresh in self._refreshers:
            refresh()

    @Slot(str)
    def _on_setting(self, _key: str) -> None:
        self.refresh()

    @Slot()
    def _restyle(self) -> None:
        for row in self._rows:
            row.restyle()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (Qt name)
        super().showEvent(event)
        self.refresh()  # notebooks may have been added or renamed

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

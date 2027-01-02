"""Top-level application window."""

from __future__ import annotations

import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from functools import partial
from pathlib import Path
from typing import Final

from PySide6.QtCore import QEvent, QObject, QPoint, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QDragEnterEvent,
    QDropEvent,
    QGuiApplication,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QMainWindow,
    QStackedWidget,
    QToolTip,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from notes_helper.core.graph import Graph
from notes_helper.db.backup import Manifest, RestoreResult
from notes_helper.importer.pipeline import ImportOutcome, save_draft
from notes_helper.ui import motion, shortcuts
from notes_helper.ui.animation import set_animations_enabled
from notes_helper.ui.full_screen import NAME as FULL_SCREEN
from notes_helper.ui.full_screen import FullScreen
from notes_helper.ui.help.guide_notebook import editing_note_id, guide_id, reset_guide
from notes_helper.ui.help.menu import HelpMenu
from notes_helper.ui.help.shortcuts_popup import ShortcutsPopup
from notes_helper.ui.help.tips import REVIEW_TIP, offer_tip, tips_again_text
from notes_helper.ui.ink import InkBlot
from notes_helper.ui.library.import_screen import ImportScreen, files_from_mime
from notes_helper.ui.library.import_worker import PendingImport, SaveFunction
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.library.review_screen import ReviewScreen
from notes_helper.ui.notemate.files import NotemateFiles
from notes_helper.ui.notemate.view import Notemate
from notes_helper.ui.overlay import ConfirmPopup, MessagePopup, popup_open, show_popup, top_popup
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.backup import BackupManager
from notes_helper.ui.settings.customise import theme_for
from notes_helper.ui.settings.page_about import app_version
from notes_helper.ui.settings.page_kit import APPEARANCE, CATEGORIES
from notes_helper.ui.settings.page_storage import BIN_PLACE
from notes_helper.ui.settings.rotation import HomeRotation
from notes_helper.ui.settings.screen import BACK_TO_NOTE, BACK_TO_NOTEBOOKS, SettingsScreen
from notes_helper.ui.settings.store import AppSettings, Place, Theme
from notes_helper.ui.settings.wallpaper import WallpaperGallery, WallpaperLayer
from notes_helper.ui.side_rail import NOTEBOOKS, SETTINGS, WORKSHOP, SideRail
from notes_helper.ui.theme import ThemeTokens, current_tokens
from notes_helper.ui.themed import (
    INPUT_EVENTS,
    PAUSE_MS,
    apply_theme,
    style_window,
    theme_container,
)
from notes_helper.ui.workshop.screen import WorkshopScreen

# Settings that change which theme tokens are used (task 7.6 adds the last three).
_THEME_KEYS = frozenset({store.THEME.key, store.STYLE.key, store.ACCENT.key, store.TRUE_BLACK.key})
# Task 7.9: Customise keeps several of these at once (Done): the theme is applied once after.
_CUSTOMISE_KEYS = frozenset(setting.key for setting in store.CUSTOMISE_SETTINGS)

APP_TITLE = "Notes Helper"
CLOSE_UNSAVED_TITLE = "Close without saving?"
RESTORED_TITLE = "Backup restored"
RESTORED_MESSAGE = "Your library is now as it was in the backup."
NOT_RESTORED_TITLE = "Backup not restored"
SETTINGS_TIP = "Settings"
BACK_TO_SETTINGS = "Back to Settings"
BACK_TO_WORKSHOP = "Back to the Workshop"


@dataclass(frozen=True)
class ReturnPlace:
    """Where leaving Settings, or closing Getting started, goes (task 5.11): the screen
    it was opened from, the rail icon that screen had, for the reader the notebook and
    note it showed and the widget that had the focus in it (task 7.18), and for Settings,
    where Settings itself goes back to. For the Workshop (task 8.7): the notebook it showed
    (None for every notebook), the board open in it (as ``note_id``, task 8.11), whether the
    Card box was open (task 9.12) and where its "Back to notes" goes."""

    page: QWidget
    rail_key: str
    notebook_id: int | None = None
    note_id: int | None = None
    settings: ReturnPlace | None = None
    focus: QWidget | None = None
    notes: ReturnPlace | None = None
    box: bool = False


SETTINGS_PREPARE_DELAY_MS = 1500
"""After start, wait this long before building Settings in the background: the first
screen gets drawn and the first clicks answered first."""
PREPARE_REST: Final = 2
"""After each step, wait this many times as long as it took: steps one right after another
are felt as one long freeze, however short each is."""


class MainWindow(QMainWindow):
    """The window.

    With a ``notebooks_screen`` it shows the side rail and starts on the Notebooks screen.
    Opening a notebook shows it in the reader, whose + opens the import form for that
    notebook, as a pop-up over it (task 9.29). Without one the window shows only the import
    form, when given one.

    With "Review before saving" on, each PDF read goes to a review screen, and the pop-up
    closes; a batch of them (task 7.11) to one review after another. Saving the review of one
    PDF opens its note; a batch ends on its summary in the pop-up, with "Open first note" (task
    8.24). An import starts inside a notebook (task 8.32): PDFs dropped on an open notebook,
    or on the import pop-up, go to the pop-up, unless a review or another pop-up is open.
    Every other screen refuses them. Closing the pop-up gives back the note as it was, with
    the focus on it.

    Settings (task 5.2) live in ``prefs``; the window applies the app-wide ones as they
    change (theme, Play animated pictures, Interface motion, the two wallpapers) and the
    screens apply their own.

    Settings opens from the rail or Ctrl/Cmd+, (task 5.11), and remembers the screen it
    was opened from. The rail icon again, Ctrl/Cmd+, , Esc or the close button go back to
    it (``leave_settings``): the note at the same place, in reading mode, or the Notebooks
    screen. In the same way, Getting started opened from Help has a
    close button that goes back to where Help was used (``close_guide``).

    Help (task 5.3): the rail's "?" and F1 open the Help menu (in edit mode, F1 opens the
    editing guide instead): Getting started, Editing guide, Keyboard shortcuts (a pop-up)
    and Show tips again. Getting started is a sandbox notebook, hidden from the Notebooks
    screen and the import form: opened from outside, it is made again clean first
    (``ui.help.guide_notebook``), and nothing is ever imported into it. The review screen
    shows its one-time tip the first time.

    Search all notes (task 8.23): Ctrl/Cmd+Shift+F goes to the Notebooks screen's search bar
    from any screen, and a row chosen there opens its note at that row (``open_row``).
    Pressed in a note, Escape in the empty bar goes back to it (``leave_search``).

    Workshop (task 8.7) opens from the rail: every notebook, or from inside one that
    notebook (``open_workshop``). The reader stays as it is behind it, an open edit
    included, so "Back to notes" just shows it again. Any other way on (Notebooks,
    Settings, Help) ends that edit as it does from the reader itself.

    Full screen (task 9.26): F11 or a button, for a note and the graph sketcher. Any other
    screen ends it (``ui.full_screen``).

    Backups (task 5.4) run in ``backups``, a ``BackupManager``. When a restore check
    passes, the window emits ``restart_requested`` and closes: the app swaps the backup
    in at its next start (``app.run``), and shows the result with ``show_restore_result``.
    """

    restart_requested = Signal()

    def __init__(
        self,
        import_screen: ImportScreen | None = None,
        parent: QWidget | None = None,
        *,
        save_fn: SaveFunction = save_draft,
        notebooks_screen: NotebooksScreen | None = None,
        prefs: AppSettings | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(APP_TITLE)
        self.setMinimumSize(960, 600)
        self.resize(1280, 800)
        self._import_screen = import_screen
        self._notebooks = notebooks_screen
        self._review: ReviewScreen | None = None
        self._save_fn = save_fn
        self._import_page: QWidget | None = None  # holds the form in a window with no library
        self._settings_return: ReturnPlace | None = None  # where leaving Settings goes
        self._search_return: ReturnPlace | None = None  # the note Ctrl/Cmd+Shift+F left
        self._guide_return: ReturnPlace | None = None  # where closing Getting started goes
        self._shown = False
        self._closing_unsaved = False  # "Close anyway", though a note could not be saved
        self._stack = QStackedWidget()
        self._stack.setObjectName("central")
        self._rail: SideRail | None = None
        self._reader: ReaderScreen | None = None
        self._workshop: WorkshopScreen | None = None
        self._workshop_notes: ReturnPlace | None = None  # where "Back to notes" goes
        self._notemate: Notemate | None = None  # task 8.20
        self.full_screen: FullScreen | None = None  # task 9.26
        self._settings_page: SettingsScreen | None = None
        self._prepare_timer: QTimer | None = None
        self._to_lay_out = [key for key, *_ in CATEGORIES]  # of Settings, once it is built
        self._theme_timer = QTimer(self)  # Customise: one restyle for every key kept
        self._theme_timer.setSingleShot(True)
        self._theme_timer.setInterval(0)
        self._theme_timer.timeout.connect(self._apply_theme_now)
        self.backups: BackupManager | None = None
        settings = notebooks_screen.settings if notebooks_screen is not None else None
        self._prefs = prefs if prefs is not None else AppSettings(settings, self)
        self._wallpapers: dict[Place, WallpaperLayer] = {}
        self._rotation: HomeRotation | None = None
        self.setAcceptDrops(import_screen is not None)
        if import_screen is not None and import_screen.prefs is None:
            import_screen.set_prefs(self._prefs)
        if import_screen is not None:
            import_screen.save_fn = save_fn

        if notebooks_screen is not None:
            self._build_library(notebooks_screen)
        else:
            self.setCentralWidget(self._stack)
        if import_screen is not None:
            import_screen.drafted.connect(self._open_review)
            import_screen.batch_finished.connect(self._on_batch_finished)
            if notebooks_screen is not None:
                import_screen.setParent(self)  # its pop-up's overlay takes it from here
                import_screen.hide()
                import_screen.close_requested.connect(self._leave_import)
                import_screen.imported.connect(self._on_imported)
                import_screen.open_requested.connect(self._open_imported)
            else:
                self._import_page = QWidget()
                import_screen.close_button.hide()  # there is nothing behind it
                around = QVBoxLayout(self._import_page)
                around.addWidget(import_screen, 0, Qt.AlignmentFlag.AlignCenter)
                self._stack.addWidget(self._import_page)
        elif notebooks_screen is None:
            self._stack.addWidget(QWidget())
        theme_container(self, self._stack)
        style_window(self)  # the theme's sheet sits on the window, not the app (task 7.6)

    def _build_library(self, notebooks: NotebooksScreen) -> None:
        rail = SideRail()
        rail.selected.connect(self._on_rail)
        self._rail = rail
        self.help_menu = HelpMenu(self)
        self.help_menu.getting_started_action.triggered.connect(self.open_getting_started)
        self.help_menu.editing_guide_action.triggered.connect(self.open_editing_guide)
        self.help_menu.shortcuts_action.triggered.connect(self.show_shortcuts)
        self.help_menu.show_tips_action.triggered.connect(self.show_tips_again)
        self.help_menu.aboutToShow.connect(self._show_tips_state)
        rail.help_requested.connect(self.show_help_menu)
        shortcuts.bind(
            self,
            "help",
            self._on_help_key,
            context=Qt.ShortcutContext.WindowShortcut,
            guard=lambda: not popup_open(self) and self._review is None,
        )
        shortcuts.bind(
            self,
            "settings",
            self.toggle_settings,
            context=Qt.ShortcutContext.WindowShortcut,
            guard=lambda: not popup_open(self) and self._review is None,
        )
        shortcuts.bind(
            self,
            "search_notes",
            self.search_all_notes,
            context=Qt.ShortcutContext.WindowShortcut,
            guard=lambda: not popup_open(self) and self._review is None,
        )
        page = ReaderScreen(
            notebooks.repo, notebooks.library_dir, settings=notebooks.settings, prefs=self._prefs
        )
        page.notebook_renamed.connect(self._on_library_changed)
        page.import_requested.connect(self.show_import)
        page.pdf_import_requested.connect(self.import_pdf)
        page.guide_chapter_requested.connect(self.open_guide_chapter)
        page.guide_close_requested.connect(self.close_guide)
        page.copy_open_requested.connect(self.open_notebook)  # leaves the guide (7.10)
        self._reader = page
        # Task 8.20: over the notebook screen only, so it hides with it.
        mate = Notemate(
            page, self._prefs, NotemateFiles(notebooks.library_dir), editing=page.is_editing
        )
        self._notemate = mate
        page.saved.connect(mate.source.cheer)  # its reactions (task 8.22)
        page.study_round_finished.connect(mate.source.cheer)
        shortcuts.bind(
            page,
            "notemate",
            mate.toggle_shown,
            guard=lambda: not popup_open(self),
        )
        self._gallery = WallpaperGallery(notebooks.library_dir)
        self.backups = BackupManager(
            self._prefs, notebooks.library_dir, self, app_version=app_version()
        )
        self.backups.restore_ready.connect(self._on_restore_ready)
        self._wallpapers = {
            Place.HOME: WallpaperLayer(notebooks),
            Place.NOTEBOOK: WallpaperLayer(page),
        }
        self._rotation = HomeRotation(self._prefs, self._gallery.folder, notebooks)
        self._rotation.changed.connect(self._show_wallpapers)
        self._rotation.opened()  # the app starts on Home
        self._show_wallpapers()
        self._prefs.changed.connect(self._on_setting)
        hints = QGuiApplication.styleHints()
        hints.colorSchemeChanged.connect(self._on_system_scheme)
        # Not a method of the window: the screen must not keep the window alive.
        notebooks.set_card_size(self._prefs.get(store.CARD_SIZE))
        notebooks.set_guide_lookup(partial(guide_id, notebooks.repo, self._prefs))
        notebooks.open_requested.connect(self.open_notebook)
        notebooks.row_requested.connect(self.open_row)
        notebooks.back_requested.connect(self.leave_search)
        notebooks.library_changed.connect(self._on_library_changed)
        notebooks.appearance_requested.connect(self.open_appearance)
        notebooks.bin_settings_requested.connect(self.open_bin_settings)
        notebooks.notes_gone.connect(self.forget_notes)
        workshop = WorkshopScreen(
            notebooks.listed,
            self._prefs,
            notebooks.repo,
            notebooks.library_dir,
            notebooks.settings,
        )
        workshop.editing_note = lambda: page.note_id if page.is_editing() else None
        workshop.row_open_requested.connect(self.open_in_focus_mode)
        workshop.back_requested.connect(self.leave_workshop)
        workshop.graph_insert_requested.connect(self.insert_graph)
        workshop.notebooks_requested.connect(self.show_notebooks)
        page.drill_requested.connect(self.drill)
        page.review_requested.connect(self.open_workshop)
        page.box_requested.connect(self.back_to_box)
        page.notebook_link_followed.connect(self.open_notebook)
        self._workshop = workshop
        for widget in (notebooks, page, workshop):
            self._stack.addWidget(widget)  # Settings is built when first opened
        central = QWidget()
        theme_container(central)
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(rail)
        row.addWidget(self._stack, 1)
        self.setCentralWidget(central)
        self._stack.setCurrentWidget(notebooks)
        self._stack.currentChanged.connect(self._on_page_changed)
        full = FullScreen(self, rail, self._stack, (page, workshop))
        self.full_screen = full
        page.full_screen_requested.connect(full.toggle)
        page.sidebar_needed.connect(full.leave)
        workshop.full_screen_requested.connect(full.toggle)
        workshop.pages.currentChanged.connect(full.page_changed)
        shortcuts.bind(
            self,
            FULL_SCREEN,
            full.toggle,
            context=Qt.ShortcutContext.WindowShortcut,
            guard=lambda: not popup_open(self) and (full.on or full.allowed()),
        )

    # Pages

    @property
    def import_screen(self) -> ImportScreen | None:
        return self._import_screen

    @property
    def notebooks_screen(self) -> NotebooksScreen | None:
        return self._notebooks

    @property
    def reader(self) -> ReaderScreen | None:
        return self._reader

    @property
    def workshop(self) -> WorkshopScreen | None:
        return self._workshop

    @property
    def side_rail(self) -> SideRail | None:
        return self._rail

    @property
    def settings_screen(self) -> SettingsScreen | None:
        """The Settings screen. ``prepare_settings`` builds it while the app is idle; asked
        for before that is done, it is built (or finished) now."""
        page = self._make_settings(build_now=True)
        if page is not None:
            page.finish_building()
            self._stop_preparing()  # nothing is left to prepare
        return page

    def _make_settings(self, *, build_now: bool) -> SettingsScreen | None:
        notebooks = self._notebooks
        if self._settings_page is None and notebooks is not None and self._rail is not None:
            self._settings_page = SettingsScreen(
                self._prefs,
                notebooks.library_dir,
                notebooks.repo,
                wallpapers=self._gallery,
                backups=self.backups,
                build_now=build_now,
            )
            self._settings_page.close_requested.connect(self.leave_settings)
            self._stack.addWidget(self._settings_page)
        return self._settings_page

    def prepare_settings(self, delay_ms: int = SETTINGS_PREPARE_DELAY_MS) -> None:
        """Build Settings in the background once the app has started, a few rows per
        idle moment, so opening it does not wait (it holds over a thousand widgets).
        Each step is short, with a rest after it, and none runs while the student clicks,
        scrolls or types."""
        if self._prepare_timer is not None:
            return
        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.timeout.connect(self._prepare_settings_step)
        self._prepare_timer = timer
        timer.start(delay_ms)
        window = self.windowHandle()
        if window is not None:  # its input pauses the work; looked at only until it is done
            window.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        timer = self._prepare_timer
        if timer is not None and timer.isActive() and event.type() in INPUT_EVENTS:
            timer.start(max(PAUSE_MS, timer.remainingTime()))
        return super().eventFilter(watched, event)

    @Slot()
    def _prepare_settings_step(self) -> None:
        began = time.perf_counter()
        page = self._settings_page
        if page is None:
            page = self._make_settings(build_now=False)
            if page is None:
                self._stop_preparing()
                return
        elif not page.build_next():
            if not self._to_lay_out or self._stack.currentWidget() is page:
                self._stop_preparing()
                return
            with page.only(self._to_lay_out.pop(0)):
                self._show_hidden(page)
        if self._prepare_timer is not None:
            took = time.perf_counter() - began
            self._prepare_timer.start(round(took * 1000 * PREPARE_REST))

    def _show_hidden(self, page: QWidget) -> None:
        """Show ``page`` once where nobody sees it: the first show of a page lays out and
        styles every widget, and is the slow part of opening it. Painting waits meanwhile,
        so the screen in front does not flicker, and the focus stays where it is."""
        focus = QApplication.focusWidget()
        self.setUpdatesEnabled(False)
        try:
            page.resize(self._stack.size())
            page.show()
            QApplication.sendPostedEvents()  # the layout requests that the show posted
            page.hide()
        finally:
            self.setUpdatesEnabled(True)
        if focus is not None and QApplication.focusWidget() is not focus:
            focus.setFocus(Qt.FocusReason.OtherFocusReason)

    def _stop_preparing(self) -> None:
        if self._prepare_timer is not None:
            self._prepare_timer.stop()
        window = self.windowHandle()
        if window is not None:
            window.removeEventFilter(self)

    @property
    def prefs(self) -> AppSettings:
        return self._prefs

    @property
    def notemate(self) -> Notemate | None:
        return self._notemate

    def wallpaper_layer(self, place: Place) -> WallpaperLayer | None:
        return self._wallpapers.get(place)

    @property
    def home_rotation(self) -> HomeRotation | None:
        return self._rotation

    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)  # behind the theme containers, which are see-through
        painter.fillRect(event.rect(), QColor(current_tokens().window_bg))
        painter.end()

    # Full screen (task 9.26)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        full = getattr(self, "full_screen", None)  # an event can come while it is built
        if event.type() == QEvent.Type.WindowStateChange and full is not None:
            full.window_state_changed()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Escape that nothing on the page took leaves full screen. Held down it does not:
        the first press did its usual job."""
        full = self.full_screen
        if (
            event.key() == Qt.Key.Key_Escape
            and not event.modifiers()
            and full is not None
            and full.on
        ):
            if not event.isAutoRepeat():
                full.escape()
            event.accept()
            return
        super().keyPressEvent(event)

    # Settings

    def apply_app_settings(self) -> None:
        """Apply the app-wide settings now: theme, Play animated pictures, Interface motion,
        wallpapers and the shortcuts the student recorded."""
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, self._theme_tokens())
        set_animations_enabled(self._prefs.get(store.ANIMATIONS))
        motion.set_motion(self._prefs.get(store.INTERFACE_MOTION))
        self._show_wallpapers()
        shortcuts.set_custom(self._prefs.custom_shortcuts())

    def _theme_tokens(self) -> ThemeTokens:
        """The tokens the Theme, Style, Accent and True black settings pick now, with the
        student's own colours over them (task 7.9)."""
        return theme_for(self._prefs).tokens

    @Slot()
    def _apply_theme_now(self) -> None:
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, self._theme_tokens())

    @Slot(str)
    def _on_setting(self, key: str) -> None:
        if key in _THEME_KEYS:
            page = self._settings_page
            source = page.kit.look_source if page is not None else None
            if source is not None:
                InkBlot.cover(self, source)  # the new look spreads from there (task 8.33)
            self._apply_theme_now()
        elif key in _CUSTOMISE_KEYS:
            self._theme_timer.start()
        elif key == store.ANIMATIONS.key:
            set_animations_enabled(self._prefs.get(store.ANIMATIONS))
        elif key == store.INTERFACE_MOTION.key:
            motion.set_motion(self._prefs.get(store.INTERFACE_MOTION))
        elif key == store.CARD_SIZE.key:
            if self._notebooks is not None:
                self._notebooks.set_card_size(self._prefs.get(store.CARD_SIZE))
        elif key.startswith("wallpaper/"):
            self._show_wallpapers()
        elif key.startswith(store.SHORTCUT_PREFIX):
            shortcuts.set_custom(self._prefs.custom_shortcuts())

    @Slot()
    def _on_system_scheme(self) -> None:
        if self._prefs.get(store.THEME) is Theme.SYSTEM:
            app = QApplication.instance()
            if isinstance(app, QApplication):
                apply_theme(app, self._theme_tokens())

    @Slot()
    def _show_wallpapers(self) -> None:
        for place, layer in self._wallpapers.items():
            wallpaper = self._prefs.wallpaper(place)
            file = wallpaper.file
            if place is Place.HOME and self._rotation is not None:
                file, wallpaper = self._rotation.wallpaper()  # task 7.5
            path = self._gallery.path(file) if file else None
            layer.set_wallpaper(path, wallpaper)

    @property
    def review_screen(self) -> ReviewScreen | None:
        """The review open now, if any."""
        return self._review

    def current_page(self) -> QWidget | None:
        return self._stack.currentWidget()

    @Slot()
    def show_notebooks(self) -> None:
        if self._notebooks is None:
            return
        self._notebooks.reload()
        self._stack.setCurrentWidget(self._notebooks)
        if self._rail is not None:
            self._rail.set_current(NOTEBOOKS)
        opened = self._reader.notebook_id if self._reader else None
        card = self._notebooks.card(opened) if opened is not None else None
        row = self._notebooks.results.opened_row()
        if row is not None and row.note.notebook_id == opened:
            self._notebooks.results.focus_row(row)  # back from the row it opened (8.23)
            return
        (card or self._notebooks.search).setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot()
    def search_all_notes(self) -> None:
        """Ctrl/Cmd+Shift+F: the Notebooks screen, with "Search in notes" on and the cursor
        in its search bar. Leaves the screen shown as the rail's Notebooks icon does."""
        home = self._notebooks
        if home is None:
            return
        if self.current_page() is not home:
            back = self._here()  # leaves the reader
            if back is None:
                return  # the note being edited could not be saved
            self.show_notebooks()
            if back.page is self._reader:
                self._search_return = back
        if not home.search_notes:
            home.set_search_notes(True)
        home.focus_search()

    @Slot()
    def leave_search(self) -> None:
        """Escape in Home's empty search bar: back to the note Ctrl/Cmd+Shift+F was
        pressed in, as leaving Settings does. Nothing if it was not pressed in one."""
        back, self._search_return = self._search_return, None
        if back is not None:
            self._go_back(back)

    @Slot(int, int, int, str)
    def open_row(self, notebook_id: int, note_id: int, node_id: int, text: str) -> None:
        """Open a note at one of its rows, with ``text`` in its find box (task 8.23), or a
        board at one of its cards (task 8.11)."""
        if self._notebooks is not None and self._notebooks.repo.is_board(note_id):
            if self._leave_reader():
                self._show_workshop(notebook_id, None, board=note_id, card=node_id)
            return
        self.open_notebook(notebook_id, note_id)
        page = self._reader
        if page is not None and self.current_page() is page and page.note_id == note_id:
            page.finder.open_at_row(node_id, text)

    @Slot(int)
    def open_notebook(self, notebook_id: int, note_id: int | None = None) -> None:
        """Show the notebook in the reader, on ``note_id`` or else its first note."""
        page = self._reader
        if page is None or not self._leave_reader():
            return
        page.cards.show_from_box(False)
        if self.full_screen is not None and page.notebook_id != notebook_id:
            self.full_screen.leave(focus=False)  # another notebook, with its own sidebar
        if not page.show_notebook(notebook_id, note_id):
            self.show_notebooks()
            return
        if self._stack.currentWidget() is not page:  # coming in from outside the notebook
            page.apply_sidebar_start()
        self._stack.setCurrentWidget(page)
        if self._rail is not None:
            self._rail.set_current(NOTEBOOKS)
        self._sync_guide_close()  # the reader may have been on screen already
        focus = page.empty_import_button if page.is_empty() else page.note_view
        focus.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot(int)
    def show_import(self, notebook_id: int) -> None:
        """The import pop-up, for the open notebook ``notebook_id``. Never into the Getting
        started sandbox: from there it asks for a real notebook. An open edit is saved first,
        as Done saves it, so the note keeps its place; if it cannot be, it stays open and
        there is no pop-up."""
        screen, page = self._import_screen, self._reader
        if screen is None or page is None:
            return
        if self._stack.currentWidget() is not page or page.notebook_id != notebook_id:
            self.open_notebook(notebook_id)  # an import starts inside its notebook
            if self._stack.currentWidget() is not page:
                return
        if not self._end_edit(page):
            return
        screen.start_over()
        if notebook_id == self._guide_id():
            screen.ask_notebook()
        else:
            screen.import_into(notebook_id)
        self._open_import()

    def _end_edit(self, page: ReaderScreen) -> bool:
        """Leave edit mode with the note still on show. A new note left untouched is deleted,
        as on any way out of it (task 4.6), and the notebook shows another. False if the edit
        could not be saved."""
        if not page.is_editing():
            return True
        if page.leaving_deletes():
            notebook_id, note_id = page.notebook_id, page.note_id
            if not page.leave_edit_mode():
                return False
            return notebook_id is None or page.show_notebook(notebook_id, note_id)
        if page.save_edits():
            return True
        page.focus_note()
        return False

    def _open_import(self) -> None:
        """Show the import form over the notebook, as it is."""
        screen = self._import_screen
        if screen is None or self._import_page is not None:
            return
        if screen.is_open:
            screen.take_focus()
        else:
            show_popup(self, screen, keep=True)

    @Slot(int, object)
    def import_pdf(self, notebook_id: int, paths: Path | list[Path]) -> None:
        """Import the PDFs into the notebook at once (the empty notebook's drop zone):
        the import pop-up shows its progress, then the reviews follow."""
        screen = self._import_screen
        if screen is None:
            return
        into_guide = notebook_id == self._guide_id()
        self.show_import(notebook_id)
        if not screen.is_open:
            return  # the note being edited could not be saved
        taken = screen.set_pdfs([paths] if isinstance(paths, Path) else paths)
        if taken and not into_guide:  # from the sandbox, the student picks a real notebook
            screen.start_import()

    @Slot()
    def _leave_import(self) -> None:
        """The student closed the import pop-up: the note is still there, as it was."""
        screen, page = self._import_screen, self._reader
        if screen is None or page is None or not screen.is_open:
            return
        screen.accept()
        page.focus_in_place()

    @Slot(int, int)
    def _open_imported(self, notebook_id: int, note_id: int) -> None:
        """ "Open first note" on a batch's summary."""
        if self._import_screen is not None:
            self._import_screen.accept()
        self.open_notebook(notebook_id, note_id)

    @Slot(str)
    def _on_rail(self, key: str) -> None:
        if key == SETTINGS:
            self.toggle_settings()
            return
        if key == WORKSHOP:
            self.open_workshop()
            return
        if self._leave_reader():
            self.show_notebooks()

    def _leave_reader(self) -> bool:
        """Leaving the open board, which is stored first (task 8.11), and the reader: an edit
        is saved, also one left open behind the Workshop (task 8.7), and a new note left
        untouched (task 4.6) is deleted before the notebooks count their notes. False if
        either could not be saved: it shows again, still being edited, and says why (task
        8.29)."""
        if self._workshop is not None and not self._workshop.leave_board():
            if self._rail is not None:
                self._rail.set_current(self._rail_key())
            return False
        page = self._reader
        if page is None:
            return True
        if not page.leave_edit_mode():
            self._stack.setCurrentWidget(page)
            if self._rail is not None:
                self._rail.set_current(self._rail_key())  # not the icon just clicked
            page.focus_note()
            return False
        if self._stack.currentWidget() is page:
            page.save_view_state()
        return True

    @Slot()
    def _on_page_changed(self) -> None:
        """Any way out of Settings (Notebooks on the rail, Help, a dropped PDF): the rail
        stops showing Settings, and there is nothing to go back to any more."""
        self._sync_guide_close()
        if self.full_screen is not None:
            self.full_screen.page_changed()
        if self._rotation is not None and self._stack.currentWidget() is self._notebooks:
            self._rotation.opened()
        self._search_return = None  # ``search_all_notes`` sets it once Home shows
        if self.settings_shown():
            return
        self._settings_return = None
        rail = self._rail
        if rail is not None:
            rail.set_settings_tip(SETTINGS_TIP)
            rail.set_current(self._rail_key())

    def _rail_key(self) -> str:
        """The rail icon of the screen shown now."""
        if self.settings_shown():
            return SETTINGS
        if self._workshop is not None and self.current_page() is self._workshop:
            return WORKSHOP
        return NOTEBOOKS

    def _here(self) -> ReturnPlace | None:
        """The screen shown now, as a place to come back to. Leaves the reader first, so a
        new note left untouched is gone before its id is kept; None if it cannot."""
        rail = self._rail
        current = self.current_page()
        if rail is None or current is None:
            return None
        rail_key = self._rail_key()  # a click on the rail has highlighted another already
        if not self._leave_reader():
            return None
        page = self._reader
        if page is not None and current is page:
            focus = QApplication.focusWidget()
            if focus is not None and not page.isAncestorOf(focus):
                focus = None
            return ReturnPlace(page, rail_key, page.notebook_id, page.note_id, focus=focus)
        if self.settings_shown():
            return ReturnPlace(current, SETTINGS, settings=self._settings_return)
        if self._notebooks is not None and current is self._notebooks:
            # Home gets its focus back too, such as the brush button (task 7.7).
            home = self._notebooks
            focus = QApplication.focusWidget()
            if focus is not None and not home.isAncestorOf(focus):
                focus = None
            return ReturnPlace(home, rail_key, focus=focus)
        workshop = self._workshop
        if workshop is not None and current is workshop:
            focus = QApplication.focusWidget()
            if focus is not None and not workshop.isAncestorOf(focus):
                focus = None
            return ReturnPlace(
                workshop,
                rail_key,
                workshop.notebook_id,
                workshop.board_id,
                focus=focus,
                notes=self._workshop_notes,
                box=workshop.box_open,
            )
        return ReturnPlace(current, rail_key)

    def _go_back(self, back: ReturnPlace | None) -> None:
        """Show ``back`` again. A note opens in reading mode, at its saved place and with
        the sidebar as it was. A note deleted meanwhile opens its notebook on the first
        note; a notebook deleted meanwhile, or nowhere known, leads to Notebooks."""
        page, rail = self._reader, self._rail
        if back is not None and page is not None and back.page is page:
            if back.notebook_id is not None and page.resume(back.notebook_id, back.note_id):
                # Nothing to draw again (task 7.18): the reader as it was, focus included.
                self._stack.setCurrentWidget(page)
                if rail is not None:
                    rail.set_current(back.rail_key)
                self._sync_guide_close()
                focus = back.focus
                if focus is None or not isValid(focus) or not focus.isVisible():
                    focus = page.add_button if page.is_empty() else page.note_view
                focus.setFocus(Qt.FocusReason.OtherFocusReason)
                return
            if back.notebook_id is not None and page.show_notebook(back.notebook_id, back.note_id):
                self._stack.setCurrentWidget(page)
                if rail is not None:
                    rail.set_current(back.rail_key)
                self._sync_guide_close()
                focus = page.add_button if page.is_empty() else page.note_view
                focus.setFocus(Qt.FocusReason.OtherFocusReason)
                return
        elif back is not None and back.page is self._settings_page:
            self._show_settings(back.settings)
            return
        elif back is not None and back.page is self._workshop:
            self._show_workshop(
                back.notebook_id, back.notes, back.focus, board=back.note_id, box=back.box
            )
            return
        self.show_notebooks()
        focus = back.focus if back is not None and back.page is self._notebooks else None
        if focus is not None and isValid(focus) and focus.isVisible():
            focus.setFocus(Qt.FocusReason.OtherFocusReason)

    def _back_text(self, back: ReturnPlace) -> str:
        if back.page is self._reader and back.notebook_id is not None:
            return BACK_TO_NOTE
        if back.page is self._settings_page:
            return BACK_TO_SETTINGS
        if back.page is self._workshop:
            return BACK_TO_WORKSHOP
        return BACK_TO_NOTEBOOKS

    # The Workshop (task 8.7)

    @Slot()
    def open_workshop(self) -> None:
        """The rail's Workshop icon. From a notebook: its own Workshop, with "Back to
        notes" to the note as it is now, still in edit mode if it was. From Getting
        started, which the Workshop leaves out, and from anywhere else: every notebook.
        In the Workshop already: back to every notebook."""
        workshop, page = self._workshop, self._reader
        if workshop is None or page is None:
            return
        if self.current_page() is workshop:
            workshop.show_all()
            return
        if self.current_page() is not page or page.notebook_id is None:
            if self._leave_reader():
                self._show_workshop(None, None)
            return
        self._show_workshop(page.notebook_id, self._note_place(page))

    def _note_place(self, page: ReaderScreen) -> ReturnPlace:
        """The note as it is now, for "Back to notes"."""
        focus = QApplication.focusWidget()
        if focus is None or not page.isAncestorOf(focus):
            focus = page.focusWidget()  # the rail has the focus: what had it before
        page.step_aside()
        return ReturnPlace(page, NOTEBOOKS, page.notebook_id, page.note_id, focus=focus)

    @Slot(int, object, object)
    def drill(self, notebook_id: int, note_id: int | None, node_id: int | None) -> None:
        """Drill a notebook, a note or a branch of the note on show (task 8.8), at once, with
        "Back to notes" to it. The reader has saved an open edit. A review that waited is
        over: its grades are stored."""
        workshop, page = self._workshop, self._reader
        if workshop is None or page is None:
            return
        if workshop.start_drill(notebook_id, note_id, node_id):
            self._show_workshop(notebook_id, self._note_place(page))
        else:
            page.reload_note()  # no card after all: the note as it was just saved
            page.focus_note()

    def _show_workshop(
        self,
        notebook_id: int | None,
        notes: ReturnPlace | None,
        focus: QWidget | None = None,
        *,
        board: int | None = None,
        card: int | None = None,
        box: bool = False,
    ) -> None:
        """Show the Workshop for ``notebook_id`` (None: every notebook), "Back to notes"
        going to ``notes``: not shown once that notebook is gone. ``board``: with that board
        open, on ``card``. ``box``: with the Card box as it was left."""
        workshop, home = self._workshop, self._notebooks
        if workshop is None or home is None:
            return
        if notes is not None and (
            notes.notebook_id is None or home.repo.get_notebook(notes.notebook_id) is None
        ):
            notes = None
        self._workshop_notes = notes
        if self._reader is not None:
            self._reader.cards.show_review_waits(None)
            self._reader.cards.show_from_box(False)
        workshop.open(notebook_id, back=notes is not None, board=board, card=card, box=box)
        self._stack.setCurrentWidget(workshop)
        if self._rail is not None:
            self._rail.set_current(WORKSHOP)
        if focus is not None and isValid(focus) and focus.isVisible():
            focus.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            workshop.focus_start()

    @Slot()
    def leave_workshop(self) -> None:
        """ "Back to notes": the note as it was left, in edit mode if it was, with the same
        scroll position, sidebar and focus. An open board is stored first."""
        workshop = self._workshop
        if workshop is not None and self.current_page() is workshop and workshop.leave_board():
            self._go_back(self._workshop_notes)

    @Slot(int, int)
    def open_in_focus_mode(self, note_id: int, node_id: int) -> None:
        """A placed card's row (task 8.11), or a flashcard's (task 8.8), in its note, as the
        whole page. A review that waits meanwhile has its way back above the note."""
        home, page = self._notebooks, self._reader
        note = home.repo.get_note(note_id) if home is not None else None
        if note is None or page is None:
            return
        self.open_notebook(note.notebook_id, note_id)
        if self.current_page() is not page or page.note_id != note_id:
            return
        if page.note_view.hoist == node_id or page.focus_mode.hoist(
            node_id
        ):  # it may be so already
            row = page.note_view.row(node_id)
            if row is not None:
                page.note_view.focus_row(row)
            if self._workshop is not None:
                page.cards.show_review_waits(self._workshop.review_left)
                page.cards.show_from_box(self._workshop.box_open)

    @Slot()
    def back_to_box(self) -> None:
        """From a card's note to the Card box it was opened from, as it was left (task 9.12)."""
        workshop, page = self._workshop, self._reader
        if workshop is not None and page is not None:
            self._show_workshop(workshop.notebook_id, self._note_place(page), box=True)

    @Slot(object)
    def insert_graph(self, graph: object) -> None:
        """ "Insert into note" (task 8.10): back to the note as it was left, with the graph
        after the row the student left."""
        page, notes = self._reader, self._workshop_notes
        if page is None or notes is None or not isinstance(graph, Graph):
            return
        self.leave_workshop()
        if self.current_page() is page and page.note_id == notes.note_id:
            page.drawings.insert_graph(graph)

    # Settings and back (task 5.11)

    def settings_shown(self) -> bool:
        return self._settings_page is not None and self.current_page() is self._settings_page

    @Slot()
    def toggle_settings(self) -> None:
        """The rail's Settings icon and Ctrl/Cmd+, : open Settings, or leave it."""
        if self.settings_shown():
            self.leave_settings()
        else:
            self.open_settings()

    @Slot()
    def open_settings(self) -> None:
        """Show Settings, remembering the screen it was opened from. The reader leaves
        edit mode first (the edit is saved) and keeps its view state."""
        if self.settings_shown():
            return
        back = self._here()
        if back is not None:
            self._show_settings(back)

    @Slot()
    def open_appearance(self) -> None:
        """The brush on Home (task 7.7): Settings at Appearance, scrolled to Theme, with
        the focus on Appearance in the list. Leaving Settings comes back to the brush."""
        if self.settings_shown():
            return
        self.open_settings()
        settings = self._settings_page
        if settings is None or not self.settings_shown():
            return
        settings.show_section(APPEARANCE, 0)  # Theme, its first section
        settings.category_buttons[APPEARANCE].setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot()
    def open_bin_settings(self) -> None:
        """Change in the bin (task 10.2): Settings at the bin, with the focus on how long it
        keeps things. Leaving Settings comes back to the bin's button."""
        self.open_settings()
        settings = self._settings_page
        if settings is None or not self.settings_shown():
            return
        settings.show_section(*BIN_PLACE)
        settings.kit.controls[store.BIN_KEEP.key].setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot(object)
    def forget_notes(self, note_ids: Iterable[int]) -> None:
        """Notes were deleted for good (task 10.2): their reading places go too. A new note
        can get the id of one."""
        for note_id in note_ids:
            if self._reader is not None and self._reader.note_id != note_id:
                self._reader.state.forget_note(note_id)

    def _show_settings(self, back: ReturnPlace | None) -> None:
        """Show Settings, leaving it going to ``back``."""
        settings, rail = self.settings_screen, self._rail
        if settings is None or rail is None:
            return
        self._settings_return = back
        self._stack.setCurrentWidget(settings)
        rail.set_current(SETTINGS)
        tip = self._back_text(back) if back is not None else BACK_TO_NOTEBOOKS
        settings.set_back_tip(tip)
        rail.set_settings_tip(tip)
        settings.category_buttons[settings.category].setFocus(Qt.FocusReason.OtherFocusReason)

    @property
    def settings_return(self) -> ReturnPlace | None:
        """Where leaving Settings goes, while it is shown."""
        return self._settings_return

    @Slot()
    def leave_settings(self) -> None:
        """Go back to the screen Settings was opened from. The reader shows its note as it
        was left, with the same scroll position, sidebar and focus (task 7.18), unless it
        must open it again (``ReaderScreen.resume``): then the note opens in reading mode, at
        its saved place and with the sidebar as it was. A note deleted meanwhile opens its notebook
        on the first note; a notebook deleted meanwhile leads to the Notebooks screen."""
        if not self.settings_shown():
            return
        back, self._settings_return = self._settings_return, None
        self._go_back(back)

    @Slot()
    def _on_library_changed(self) -> None:
        if self._import_screen is not None and not self._import_screen.is_importing():
            self._import_screen.refresh_notebooks()

    @Slot(object)
    def _on_imported(self, outcome: ImportOutcome) -> None:
        """An import was saved: open its note (task 8.24), with what was left out above it
        if there was no review. The notes of a batch wait for its summary."""
        page, screen, note = self._reader, self._import_screen, outcome.note
        if page is None or screen is None:
            return
        in_batch = screen.is_saving_batch() or screen.is_reviewing_batch()
        if self._notebooks is not None and not in_batch:
            self._notebooks.reload()
        # A deleted note's id can be used again: the new note takes over none of its places.
        if page.note_id == note.id:
            page.close_notebook()
        page.state.forget_note(note.id)
        if in_batch:
            return
        if screen.is_open:
            screen.accept()
        self.open_notebook(note.notebook_id, note.id)
        left_out = 0 if screen.reviews_first else outcome.removed
        page.show_import_notice(left_out, outcome.read, outcome.pages)

    @Slot()
    def _on_batch_finished(self) -> None:
        """Several PDFs were imported: show the summary over the notebook, which lists the
        new notes. It says what was left out and which files failed."""
        if self._notebooks is not None:
            self._notebooks.reload()
        if self._reader is not None:
            self._reader.note_list.notes_added()
        self._open_import()

    # Help (task 5.3)

    @Slot()
    def show_help_menu(self) -> None:
        """The Help menu, beside the rail's "?" (its bottom level with the button's)."""
        rail = self._rail
        if rail is None or self._review is not None:
            return
        menu = self.help_menu
        height = menu.sizeHint().height()
        if rail.isHidden():  # full screen: F1, at the bottom left all the same
            menu.popup(self.mapToGlobal(QPoint(24, self.height() - 24 - height)))
            return
        button = rail.help_button
        menu.popup(button.mapToGlobal(QPoint(button.width() + 8, button.height() - height)))

    def _show_tips_state(self) -> None:
        """Show tips again works only with a tip to show again."""
        self.help_menu.show_tips_action.setEnabled(bool(self._prefs.seen_tips()))

    @Slot()
    def show_tips_again(self) -> None:
        """Help > Show tips again: the tips show later, on their own screens, so a short
        message beside the rail's "?" says where."""
        self._prefs.show_tips_again()
        rail = self._rail
        if rail is not None and rail.isHidden():
            QToolTip.showText(self.mapToGlobal(QPoint(24, self.height() - 64)), tips_again_text())
        elif rail is not None:
            button = rail.help_button
            QToolTip.showText(
                button.mapToGlobal(QPoint(button.width() + 8, 0)), tips_again_text(), button
            )

    @Slot()
    def _on_help_key(self) -> None:
        page = self._reader
        if page is not None and self._stack.currentWidget() is page and page.is_editing():
            page.guide.toggle_editing_guide()
        else:
            self.show_help_menu()

    def _guide_id(self) -> int | None:
        notebooks = self._notebooks
        return guide_id(notebooks.repo, self._prefs) if notebooks is not None else None

    def _in_guide(self) -> bool:
        """True while the reader shows the Getting started sandbox."""
        page = self._reader
        return (
            page is not None
            and self._stack.currentWidget() is page
            and page.notebook_id is not None
            and page.notebook_id == self._guide_id()
        )

    def _ensure_guide(self) -> int | None:
        """The Getting started sandbox's id, to open it. Opened from outside, it is made
        again first, clean; from inside, it is left as it is."""
        notebooks, page = self._notebooks, self._reader
        if notebooks is None or page is None:
            return None
        if self._in_guide():
            return page.notebook_id
        back = self._here()  # where its close button goes back to
        if back is None:
            return None  # the note being edited could not be saved
        self._guide_return = back
        old = self._guide_id()
        if old is not None:
            if page.notebook_id == old:
                page.close_notebook()  # it is about to go
            for note in notebooks.repo.list_notes(old):
                page.state.forget_note(note.id)
        return reset_guide(notebooks.repo, self._prefs, notebooks.library_dir).id

    def _sync_guide_close(self) -> None:
        """Getting started shows its close button while there is somewhere to go back
        to. Back on the Notebooks screen, or in another notebook, there is not."""
        page = self._reader
        if page is None:
            return
        guide = self._guide_id()
        page.guide.set_practice_banner(page.notebook_id is not None and page.notebook_id == guide)
        current = self.current_page()
        in_guide = self._in_guide()
        if current is self._notebooks or (current is page and not in_guide):
            self._guide_return = None
        back = self._guide_return
        page.guide.set_guide_close(self._back_text(back) if in_guide and back is not None else None)

    @property
    def guide_return(self) -> ReturnPlace | None:
        """Where closing Getting started goes."""
        return self._guide_return

    @Slot()
    def close_guide(self) -> None:
        """The close button of Getting started: back to the screen Help opened it from,
        as Settings goes back (the note at the same place, in reading mode). Whatever was
        done in the sandbox is thrown away the next time it is opened."""
        if not self._in_guide() or not self._leave_reader():
            return
        back, self._guide_return = self._guide_return, None
        self._go_back(back)

    @Slot()
    def open_getting_started(self) -> None:
        """Help > Getting started: open the sandbox, made again clean unless it is open."""
        notebook_id = self._ensure_guide()
        if notebook_id is not None:
            self.open_notebook(notebook_id)

    @Slot()
    def open_guide_chapter(self) -> None:
        """The editing chapter of the Getting started notebook."""
        notebook_id = self._ensure_guide()
        notebooks = self._notebooks
        if notebook_id is not None and notebooks is not None:
            self.open_notebook(notebook_id, editing_note_id(notebooks.repo, notebook_id))

    @Slot()
    def open_editing_guide(self) -> None:
        """Help > Editing guide: open the panel in the notebook on screen; from anywhere
        else, beside the editing chapter of Getting started."""
        page = self._reader
        if page is None:
            return
        if self._stack.currentWidget() is not page or page.notebook_id is None:
            self.open_guide_chapter()
        page.guide.set_editing_guide_open(True)

    @Slot()
    def show_shortcuts(self) -> ShortcutsPopup | None:
        """Help > Keyboard shortcuts: the whole shortcut table in a pop-up."""
        if popup_open(self):
            return None
        popup = ShortcutsPopup()
        show_popup(self._stack, popup)
        return popup

    # Review

    @Slot(object)
    def _open_review(self, pending: PendingImport) -> None:
        screen = self._import_screen
        assert screen is not None
        review = ReviewScreen(pending, screen.db_path, screen.library_dir, save_fn=self._save_fn)
        review.saved.connect(self._on_saved)
        review.closed.connect(self._on_review_closed)
        self._review = review
        if screen.is_open:
            screen.accept()
        if self._rail is not None:
            self._rail.setEnabled(False)  # finish or leave the review first
        self._stack.addWidget(review)
        self._stack.setCurrentWidget(review)
        review.save_button.setFocus()
        offer_tip(review.tip_banner, self._prefs, REVIEW_TIP)

    @Slot(object)
    def _on_saved(self, outcome: ImportOutcome) -> None:
        screen = self._import_screen
        assert screen is not None
        self._end_review(partial(screen.show_saved, outcome))

    @Slot()
    def _on_review_closed(self) -> None:
        screen = self._import_screen
        assert screen is not None
        self._end_review(screen.show_not_saved)
        if self._review is None:
            self._open_import()  # the file is still chosen, and it says nothing was saved

    def _end_review(self, tell_form: Callable[[], None]) -> None:
        """The open review is over. ``tell_form`` lets the import form go on: with the next
        review of a batch, else with the note or the summary, over the notebook."""
        screen, review = self._import_screen, self._review
        self._review = None
        if self._rail is not None:
            self._rail.setEnabled(True)
        behind = self._reader if self._reader is not None else self._import_page
        if screen is not None and not screen.more_reviews and behind is not None:
            self._stack.setCurrentWidget(behind)
        tell_form()
        if review is not None:
            self._stack.removeWidget(review)
            review.deleteLater()

    # Dropping a PDF

    def _import_shown(self) -> bool:
        """The import form is what the student sees, with no other pop-up over it."""
        if self._import_page is not None:
            return self._stack.currentWidget() is self._import_page
        return self._import_screen is not None and top_popup(self) is self._import_screen

    def _accepts_drop(self) -> bool:
        """The import form takes PDFs, and so does an open notebook. Home, Settings and the
        Workshop do not, as nothing there says which notebook (8.32)."""
        screen, page = self._import_screen, self._reader
        if screen is None or self._review is not None or screen.is_importing():
            return False
        if self._import_shown():
            return True
        return (
            page is not None
            and self._stack.currentWidget() is page
            and page.notebook_id is not None
            and not popup_open(self)
        )

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._accepts_drop() and files_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:
        paths = files_from_mime(event.mimeData())
        screen = self._import_screen
        if screen is None or not self._accepts_drop() or not paths:
            event.ignore()
            return
        page = self._reader
        if not self._import_shown():
            assert page is not None and page.notebook_id is not None  # see _accepts_drop
            self.show_import(page.notebook_id)
            if not self._import_shown():
                event.ignore()  # the note being edited could not be saved
                return
        screen.set_pdfs(paths)
        event.acceptProposedAction()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not self._shown and self._notebooks is not None:
            self._shown = True  # start on the first card, not on the rail
            cards = self._notebooks.cards()
            first = cards[0] if cards else self._notebooks.new_button
            first.setFocus(Qt.FocusReason.OtherFocusReason)

    # Backups

    @Slot(object)
    def _on_restore_ready(self, _manifest: Manifest) -> None:
        """A checked backup waits in the data folder: restart to swap it in."""
        self.restart_requested.emit()
        self.close()

    def show_restore_result(self, result: RestoreResult) -> MessagePopup | None:
        """After a restart for a restore: say whether it worked."""
        if result.restored is not None:
            title, message = RESTORED_TITLE, RESTORED_MESSAGE
        else:
            title, message = NOT_RESTORED_TITLE, result.error
        if popup_open(self):
            return None
        popup = MessagePopup(title, message)
        show_popup(self, popup)
        return popup

    def _ask_to_close(self) -> None:
        """Closing, but the note being edited (task 8.29) or the open board (task 8.11) cannot
        be saved: ask first."""
        page, workshop = self._reader, self._workshop
        if page is None or popup_open(self):
            return
        problem, stay = page.editing.save_problem, page.focus_note
        if workshop is not None and workshop.save_problem:
            problem, stay = workshop.save_problem, workshop.focus_start
        popup = ConfirmPopup(
            CLOSE_UNSAVED_TITLE,
            problem,
            "Close anyway",
            cancel_label="Keep editing",
        )
        popup.setObjectName("closeUnsavedPopup")
        popup.accepted.connect(self._close_anyway)
        popup.rejected.connect(lambda: stay())
        show_popup(self, popup)

    @Slot()
    def _close_anyway(self) -> None:
        self._closing_unsaved = True
        self.close()

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self._closing_unsaved and not self._leave_reader():
            event.ignore()
            self._ask_to_close()
            return
        if self.backups is not None:
            self.backups.shutdown()  # a part-written backup or restore check is removed
        if self._workshop is not None:
            self._workshop.keep_now()
        if self._reader is not None:
            self._reader.shutdown()  # keep the scroll position, let go of the PDF
        if self._import_screen is not None:
            self._import_screen.shutdown()  # cancel a running import, keep nothing of it
        if self._review is not None:
            self._review.shutdown()  # stop a running save; the unsaved draft is thrown away
        super().closeEvent(event)

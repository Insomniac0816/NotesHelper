"""Top-level application window."""

from __future__ import annotations

from PySide6.QtCore import Qt, Slot
from PySide6.QtGui import QCloseEvent, QDragEnterEvent, QDropEvent, QGuiApplication, QShowEvent
from PySide6.QtWidgets import QApplication, QHBoxLayout, QMainWindow, QStackedWidget, QWidget

from notes_helper.importer.pipeline import ImportOutcome, save_draft
from notes_helper.ui import shortcuts
from notes_helper.ui.animation import set_animations_enabled
from notes_helper.ui.library.import_screen import ImportScreen, pdf_from_mime
from notes_helper.ui.library.import_worker import PendingImport, SaveFunction
from notes_helper.ui.library.notebooks_screen import NotebooksScreen
from notes_helper.ui.library.review_screen import ReviewScreen
from notes_helper.ui.overlay import popup_open
from notes_helper.ui.reader.reader_screen import ReaderScreen
from notes_helper.ui.settings import store
from notes_helper.ui.settings.screen import SettingsScreen
from notes_helper.ui.settings.store import AppSettings, Place, Theme
from notes_helper.ui.settings.wallpaper import WallpaperGallery, WallpaperLayer
from notes_helper.ui.side_rail import NOTEBOOKS, SETTINGS, SideRail
from notes_helper.ui.themed import apply_theme, tokens_for

APP_TITLE = "Notes Helper"


class MainWindow(QMainWindow):
    """The window.

    With a ``notebooks_screen`` it shows the side rail and starts on the Notebooks screen.
    Opening a notebook shows it in the reader, whose + goes to the import screen with that
    notebook chosen. Without one it shows only the import screen, when given one.

    Each PDF read goes to a review screen. A PDF dropped anywhere on the window goes to the
    import screen, unless a review or a pop-up is open.

    Settings (task 5.2) live in ``prefs``; the window applies the app-wide ones as they
    change (theme, Play animations, the two wallpapers) and the screens apply their own.
    """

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
        self._return_to: QWidget | None = None  # where Back on the import screen goes
        self._shown = False
        self._stack = QStackedWidget()
        self._stack.setObjectName("central")
        self._rail: SideRail | None = None
        self._reader: ReaderScreen | None = None
        self._settings_page: SettingsScreen | None = None
        settings = notebooks_screen.settings if notebooks_screen is not None else None
        self._prefs = prefs if prefs is not None else AppSettings(settings, self)
        self._wallpapers: dict[Place, WallpaperLayer] = {}
        self.setAcceptDrops(import_screen is not None)
        if import_screen is not None and import_screen.prefs is None:
            import_screen.set_prefs(self._prefs)

        if notebooks_screen is not None:
            self._build_library(notebooks_screen)
        else:
            self.setCentralWidget(self._stack)
        if import_screen is not None:
            self._stack.addWidget(import_screen)
            import_screen.drafted.connect(self._open_review)
            if notebooks_screen is not None:
                import_screen.set_back_visible(True)
                import_screen.back_requested.connect(self._leave_import)
                import_screen.imported.connect(self._on_imported)
        elif notebooks_screen is None:
            self._stack.addWidget(QWidget())

    def _build_library(self, notebooks: NotebooksScreen) -> None:
        rail = SideRail()
        rail.selected.connect(self._on_rail)
        self._rail = rail
        page = ReaderScreen(
            notebooks.repo, notebooks.library_dir, settings=notebooks.settings, prefs=self._prefs
        )
        page.notebook_renamed.connect(self._on_library_changed)
        page.import_requested.connect(self.show_import)
        self._reader = page
        self._gallery = WallpaperGallery(notebooks.library_dir)
        self._wallpapers = {
            Place.HOME: WallpaperLayer(notebooks),
            Place.NOTEBOOK: WallpaperLayer(page),
        }
        self._show_wallpapers()
        self._prefs.changed.connect(self._on_setting)
        hints = QGuiApplication.styleHints()
        hints.colorSchemeChanged.connect(self._on_system_scheme)
        notebooks.open_requested.connect(self.open_notebook)
        notebooks.library_changed.connect(self._on_library_changed)
        for widget in (notebooks, page):
            self._stack.addWidget(widget)  # Settings is built when first opened
        central = QWidget()
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(rail)
        row.addWidget(self._stack, 1)
        self.setCentralWidget(central)
        self._stack.setCurrentWidget(notebooks)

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
    def side_rail(self) -> SideRail | None:
        return self._rail

    @property
    def settings_screen(self) -> SettingsScreen | None:
        """The Settings screen, built the first time it is asked for: most visits to the
        app never open it, and it holds many widgets."""
        notebooks = self._notebooks
        if self._settings_page is None and notebooks is not None and self._rail is not None:
            self._settings_page = SettingsScreen(
                self._prefs, notebooks.library_dir, notebooks.repo, wallpapers=self._gallery
            )
            self._stack.addWidget(self._settings_page)
        return self._settings_page

    @property
    def prefs(self) -> AppSettings:
        return self._prefs

    def wallpaper_layer(self, place: Place) -> WallpaperLayer | None:
        return self._wallpapers.get(place)

    # Settings

    def apply_app_settings(self) -> None:
        """Apply the app-wide settings now: theme, Play animations, wallpapers and the
        shortcuts the student recorded."""
        app = QApplication.instance()
        if isinstance(app, QApplication):
            apply_theme(app, tokens_for(self._prefs.get(store.THEME).value))
        set_animations_enabled(self._prefs.get(store.ANIMATIONS))
        self._show_wallpapers()
        shortcuts.set_custom(self._prefs.custom_shortcuts())

    @Slot(str)
    def _on_setting(self, key: str) -> None:
        if key == store.THEME.key:
            app = QApplication.instance()
            if isinstance(app, QApplication):
                apply_theme(app, tokens_for(self._prefs.get(store.THEME).value))
        elif key == store.ANIMATIONS.key:
            set_animations_enabled(self._prefs.get(store.ANIMATIONS))
        elif key.startswith("wallpaper/"):
            self._show_wallpapers()
        elif key.startswith(store.SHORTCUT_PREFIX):
            shortcuts.set_custom(self._prefs.custom_shortcuts())

    @Slot()
    def _on_system_scheme(self) -> None:
        if self._prefs.get(store.THEME) is Theme.SYSTEM:
            app = QApplication.instance()
            if isinstance(app, QApplication):
                apply_theme(app, tokens_for(Theme.SYSTEM.value))

    def _show_wallpapers(self) -> None:
        for place, layer in self._wallpapers.items():
            wallpaper = self._prefs.wallpaper(place)
            path = self._gallery.path(wallpaper.file) if wallpaper.file else None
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
        (card or self._notebooks.search).setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot(int)
    def open_notebook(self, notebook_id: int, note_id: int | None = None) -> None:
        """Show the notebook in the reader, on ``note_id`` or else its first note."""
        page = self._reader
        if page is None:
            return
        if not page.show_notebook(notebook_id, note_id):
            self.show_notebooks()
            return
        if self._stack.currentWidget() is not page:  # coming in from outside the notebook
            page.apply_sidebar_start()
        self._stack.setCurrentWidget(page)
        if self._rail is not None:
            self._rail.set_current(NOTEBOOKS)
        focus = page.add_button if page.is_empty() else page.note_view
        focus.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot(int)
    def show_import(self, notebook_id: int | None = None) -> None:
        screen = self._import_screen
        if screen is None:
            return
        current = self._stack.currentWidget()
        if current is not screen:
            self._return_to = current
        if notebook_id is not None:
            screen.select_notebook(notebook_id)
        elif current is not screen:
            screen.choose_default_notebook()
        self._stack.setCurrentWidget(screen)
        screen.choose_button.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot()
    def _leave_import(self) -> None:
        back, self._return_to = self._return_to, None
        page = self._reader
        if page is not None and back is page and page.notebook_id is not None:
            self.open_notebook(page.notebook_id, page.note_id)
        else:
            self.show_notebooks()

    @Slot(str)
    def _on_rail(self, key: str) -> None:
        page = self._reader
        if page is not None and self._stack.currentWidget() is page:
            # Leaving the reader, as Back does: a draft is kept, and a new note left
            # untouched (task 4.6) is deleted before the notebooks count their notes.
            page.leave_edit_mode()
            page.save_view_state()
        settings = self.settings_screen if key == SETTINGS else None
        if settings is not None:
            self._stack.setCurrentWidget(settings)
        else:
            self.show_notebooks()

    @Slot()
    def _on_library_changed(self) -> None:
        if self._import_screen is not None and not self._import_screen.is_importing():
            self._import_screen.refresh_notebooks()

    @Slot(object)
    def _on_imported(self, outcome: ImportOutcome) -> None:
        if self._notebooks is not None:
            self._notebooks.reload()
        page = self._reader
        if page is not None:
            page.show_notebook(outcome.note.notebook_id, outcome.note.id)
            self._return_to = page

    # Review

    @Slot(object)
    def _open_review(self, pending: PendingImport) -> None:
        screen = self._import_screen
        assert screen is not None
        review = ReviewScreen(pending, screen.db_path, screen.library_dir, save_fn=self._save_fn)
        review.saved.connect(self._on_saved)
        review.closed.connect(self._on_review_closed)
        self._review = review
        if self._rail is not None:
            self._rail.setEnabled(False)  # finish or leave the review first
        self._stack.addWidget(review)
        self._stack.setCurrentWidget(review)
        review.save_button.setFocus()

    @Slot(object)
    def _on_saved(self, outcome: ImportOutcome) -> None:
        self._close_review()
        if self._import_screen is not None:
            self._import_screen.show_saved(outcome)

    @Slot()
    def _on_review_closed(self) -> None:
        self._close_review()
        if self._import_screen is not None:
            self._import_screen.show_not_saved()

    def _close_review(self) -> None:
        review, self._review = self._review, None
        if self._rail is not None:
            self._rail.setEnabled(True)
        if self._import_screen is not None:
            self._stack.setCurrentWidget(self._import_screen)
        if review is not None:
            self._stack.removeWidget(review)
            review.deleteLater()

    # Dropping a PDF

    def _accepts_drop(self) -> bool:
        screen = self._import_screen
        return (
            screen is not None
            and self._review is None
            and not screen.is_importing()
            and not popup_open(self)
        )

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 (Qt name)
        if self._accepts_drop() and pdf_from_mime(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802 (Qt name)
        path = pdf_from_mime(event.mimeData())
        screen = self._import_screen
        if screen is None or not self._accepts_drop() or path is None:
            event.ignore()
            return
        if self._notebooks is not None and self._stack.currentWidget() is not screen:
            page = self._reader
            on_page = page is not None and self._stack.currentWidget() is page
            self.show_import(page.notebook_id if on_page and page else None)
        screen.set_pdf(path)
        event.acceptProposedAction()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (Qt name)
        super().showEvent(event)
        if not self._shown and self._notebooks is not None:
            self._shown = True  # start on the first card, not on the rail
            cards = self._notebooks.cards()
            first = cards[0] if cards else self._notebooks.new_button
            first.setFocus(Qt.FocusReason.OtherFocusReason)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802 (Qt name)
        if self._reader is not None:
            self._reader.shutdown()  # keep the scroll position, let go of the PDF
        if self._import_screen is not None:
            self._import_screen.shutdown()  # cancel a running import, keep nothing of it
        if self._review is not None:
            self._review.shutdown()  # stop a running save; the unsaved draft is thrown away
        super().closeEvent(event)

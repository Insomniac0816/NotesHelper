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

Each category is built by a page of its own (``page_appearance``, ``page_notemate`` ...), which
the screen owns; all make their rows with one ``PageKit``. ``finder`` is the search.

The header has a close button at the top right (task 5.11, ``docs/design/Settings — Close
button.svg``). It, and Esc, ask the window to go back to where Settings was opened from.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Final

from PySide6.QtCore import QPoint, QSize, Qt, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.db.repository import Repository
from notes_helper.db.themes import ThemeStore
from notes_helper.ui import shortcuts
from notes_helper.ui.notemate.files import NotemateFiles
from notes_helper.ui.overlay import (
    ConfirmPopup,
    popup_open,
    show_popup,
)
from notes_helper.ui.search_field import SearchBar
from notes_helper.ui.settings import store
from notes_helper.ui.settings.backup import BackupManager
from notes_helper.ui.settings.controls import (
    CategoryButton,
    SettingRow,
    SettingsSection,
)
from notes_helper.ui.settings.finder import Finder
from notes_helper.ui.settings.nav import NAV_WIDTH, NavCategory, SettingsNav
from notes_helper.ui.settings.page_about import AboutPage
from notes_helper.ui.settings.page_appearance import AppearancePage
from notes_helper.ui.settings.page_kit import CATEGORIES, Page, PageKit, Steps
from notes_helper.ui.settings.page_notemate import NotematePage
from notes_helper.ui.settings.page_shortcuts import ShortcutsPage
from notes_helper.ui.settings.page_simple import EditorPage, FlashcardsPage, ImportPage, ReaderPage
from notes_helper.ui.settings.page_storage import StoragePage
from notes_helper.ui.settings.page_wallpaper import WallpaperPage
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.settings.wallpaper import (
    WallpaperGallery,
)
from notes_helper.ui.shortcuts import bind
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import (
    search_field_icons,
    set_icon,
    theme_container,
    theme_signal,
)

# Where leaving Settings goes (task 5.11), on the close button and the rail's Settings icon.
BACK_TO_NOTE: Final = "Back to your note"
BACK_TO_NOTEBOOKS: Final = "Back to Notebooks"
RESET_TITLE: Final = "Reset every setting?"
RESET_MESSAGE: Final = (
    "Every setting goes back to how it was when the app was new, and both wallpapers are "
    "cleared. Your notebooks, notes and wallpaper gallery stay."
)

SEARCH_HINT: Final = "Find a setting (Enter / Shift+Enter)"
SHORT_SEARCH_HINT: Final = "Find a setting"
SEARCH_MAX: Final = 460  # as in a note
COLUMN_GAP: Final = 32  # between the section list and the page
SCROLL_MARGIN: Final = 8  # room above a category or section scrolled to the top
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
        self._prefs = prefs
        self.kit = PageKit(self, prefs)
        self.appearance = AppearancePage(self.kit, ThemeStore(library_dir))
        self.wallpaper = WallpaperPage(self.kit, wallpapers or WallpaperGallery(library_dir))
        self.notemate = NotematePage(self.kit, NotemateFiles(library_dir))
        self.reader = ReaderPage(self.kit)
        self.flashcards = FlashcardsPage(self.kit)
        self.editor = EditorPage(self.kit)
        self.shortcuts = ShortcutsPage(self.kit)
        self.imports = ImportPage(self.kit)
        self.storage = StoragePage(self.kit, library_dir, repo, backups)
        self.about = AboutPage(self.kit, library_dir)
        self._repo = repo
        self._blocks: dict[str, QWidget] = {}  # each category's part of the page
        self._in_view: tuple[str, int | None] | None = None
        self._scroll_target: tuple[str, int | None, int] | None = None

        title = QLabel("Settings")
        title.setProperty("role", "screenTitle")
        title_box = QWidget()
        title_box.setObjectName("settingsTitleBox")
        title_row = QHBoxLayout(title_box)
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.addWidget(title)
        title_box.setFixedWidth(NAV_WIDTH + COLUMN_GAP)  # the search lines up with the page
        self.search = SearchBar(SEARCH_HINT, SHORT_SEARCH_HINT)
        self.search.setObjectName("settingsSearch")
        self.search.setAccessibleName("Find a setting")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(200)
        self.search.setMaximumWidth(SEARCH_MAX)
        search_field_icons(self.search, "Find a setting")
        self.finder = Finder(self.kit, self.search, self.about)
        bind(
            self,
            "find",
            self.focus_search,
            context=Qt.ShortcutContext.WindowShortcut,
            guard=lambda: self.isVisible() and not popup_open(self),
        )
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
        header.addStretch(1)
        header.addWidget(self.close_button, 0, Qt.AlignmentFlag.AlignVCenter)

        # Right: every category on one page
        content = QWidget()
        content.setObjectName("settingsPage")
        page = QVBoxLayout(content)
        page.setContentsMargins(0, 0, 16, 24)
        page.setSpacing(40)
        self._pages: dict[str, Page] = {
            "appearance": self.appearance,
            "wallpaper": self.wallpaper,
            "notemate": self.notemate,
            "reader": self.reader,
            "flashcards": self.flashcards,
            "editor": self.editor,
            "shortcuts": self.shortcuts,
            "import": self.imports,
            "storage": self.storage,
            "about": self.about,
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
        self.kit.building = key
        self.kit.sections[key] = []
        page = self._page_layout
        page.insertWidget(page.count() - 1, block)  # before the stretch
        for _ in self._pages[key].build(layout):
            _polish(block)
            yield
        self.kit.building = ""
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
                    tuple(s.title_label.text() for s in self.kit.sections[key]),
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
        # Followed from here on, so what changes while the controls are filled in is not missed.
        # Not all of them again at the end: that froze the app, and each show does it anyway.
        self._prefs.changed.connect(self._on_setting)
        for refresh in self.kit.refreshers:
            refresh()
            yield
        theme_signal().changed.connect(self._restyle)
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
        return list(self.kit.sections[key])

    @Slot(str)
    def show_category(self, key: str) -> None:
        """Scroll the page to category ``key``'s title."""
        if key in self._blocks:
            self._scroll_to(key, None, self._blocks[key])

    @Slot(str, int)
    def show_section(self, key: str, index: int) -> None:
        """Scroll the page to section ``index`` of category ``key``."""
        sections = self.kit.sections.get(key, [])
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

    def show_row(self, row: SettingRow) -> None:
        """Scroll ``row`` into view, if it is not, and mark its section in the list."""
        bar = self.page_scroll.verticalScrollBar()
        top = self._top_of(row)
        height = self.page_scroll.viewport().height()
        if not bar.value() <= top - SCROLL_MARGIN <= bar.value() + height - row.height():
            self._scroll_target = None
            bar.setValue(max(top - height // 3, 0))
        self._show_in_view(*self.kit.place[row])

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
            for index, section in enumerate(self.kit.sections[key]):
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
            return list(self.kit.rows)
        return [r for r in self.kit.rows if self.kit.place.get(r, ("", 0))[0] == key]

    # Search (task 6.15)

    @Slot()
    def focus_search(self) -> None:
        """The cursor in the search bar, its text selected to type over."""
        self.search.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search.selectAll()

    # Following the settings

    def refresh(self) -> None:
        """Show every setting's current value in its control."""
        self.storage.history = None  # notes may have been saved since
        self._refresh()

    def _refresh(self) -> None:
        for refresh in self.kit.refreshers:
            refresh()

    @Slot(str)
    def _on_setting(self, key: str) -> None:
        if key in (store.HISTORY_DAYS.key, store.HISTORY_MOST.key) and self._repo is not None:
            # A lower limit takes effect at once, so Space used goes down (cleanup v2 item 1).
            self._repo.retention = store.retention(self._prefs)
            self._repo.prune_all_versions()
            self.storage.history = None
        self._refresh()

    @Slot()
    def _restyle(self) -> None:
        self.appearance.restyle()
        self.finder.restyle()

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

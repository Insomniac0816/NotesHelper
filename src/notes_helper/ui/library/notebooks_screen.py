"""The Notebooks screen (task 3.1): a grid of notebook cards with search, sort and New Notebook.

Card menus rename, change the cover, duplicate or delete a notebook; each opens its pop-up on
the shared overlay (``ui.overlay``). Ctrl/Cmd+N opens New Notebook while this screen shows
and no pop-up is open.

Task 5.3 (``docs/design/Help — Empty Notebooks.svg``): with no notebooks, a box says in one
line what the app does, points to the Getting started guide (the rail's "?" or F1), and has
a New Notebook button. The guide itself is a hidden sandbox notebook: it is never listed or
counted here. A search that finds nothing says so.

Task 8.15 (``docs/design/Notebooks — Tags and filter.svg``): the funnel's menu sorts and
filters by tag. Selected tags show as removable chips under the header while a filter is on;
several match any of them. The filter is not stored, and a new notebook (made here or
imported) clears it so the new notebook shows. "Edit tags…" in a card's menu opens
``TagsPopup``.

Task 8.23 (``docs/design/Notebooks — Search in notes.svg``): the search bar also finds text
in every note, listed under the cards (``ui.library.note_results``) after a short pause in
typing. "Search in notes" in the funnel's menu turns that off; it is on by default and
remembered. Down or Enter in the bar goes to what was found. Getting started is never
searched, and a tag filter limits the notes as it limits the cards.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Final

from PySide6.QtCore import QEvent, QObject, QPoint, QSettings, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QAction, QActionGroup, QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QScrollArea,
    QScrollBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.bin import notebook_to_bin_text
from notes_helper.core.customise import MIN_OPACITY as MIN_TINT
from notes_helper.core.customise import PANEL_SWATCHES, card_opacity, readable_tint_colour
from notes_helper.core.library import (
    DEFAULT_NOTEBOOK_NAME,
    SORT_LABELS,
    NotebookSort,
    arrange,
    count_label,
    notebook_name,
)
from notes_helper.core.model import NotebookSummary, Tag
from notes_helper.core.note_search import FoundNotes, searchable
from notes_helper.core.settings_defs import CardSize
from notes_helper.db.files import COVERS_DIR, duplicate_notebook
from notes_helper.db.repository import SAVE_ERRORS, Repository
from notes_helper.ui.colour_menu import AskColour, ColourMenu, ask_colour
from notes_helper.ui.flow_layout import FlowLayout
from notes_helper.ui.icon_motion import animate_icons
from notes_helper.ui.library.bin_popup import BinPopup
from notes_helper.ui.library.cover_dialog import ChangeCoverPopup
from notes_helper.ui.library.cover_gallery import CoverGallery
from notes_helper.ui.library.font_popup import NotebookFontPopup
from notes_helper.ui.library.note_results import NoteResults, ResultRow
from notes_helper.ui.library.notebook_card import (
    BOOKMARK,
    CARD_SHAPES,
    CHANGE_COVER,
    COLOUR,
    DELETE,
    DUPLICATE,
    FONT,
    LIFT_PX,
    RENAME,
    SHADOW_PX,
    TAGS,
    LiftShadows,
    NotebookCard,
    tag_pill_style,
)
from notes_helper.ui.library.rename_popup import RenameNotebookPopup
from notes_helper.ui.library.tags_popup import TagsPopup, colour_dot
from notes_helper.ui.overlay import (
    ConfirmPopup,
    NamePopup,
    popup_open,
    show_not_saved,
    show_popup,
)
from notes_helper.ui.search_field import SearchField
from notes_helper.ui.settings.store import BIN_KEEP, AppSettings
from notes_helper.ui.shortcuts import bind, set_tip, tip_keys
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import search_field_icons, set_icon

SORT_SETTING: Final = "library/sort"
SEARCH_NOTES_SETTING: Final = "library/search_notes"
SEARCH_DELAY_MS: Final = 200  # after the last key, before the notes are searched
SEARCH_TEXT: Final = "Search notebooks"
SEARCH_BOTH_TEXT: Final = "Search notebooks and notes"
SEARCH_SHORT_TEXT: Final = "Search"
SEARCH_NOTES_TEXT: Final = "Search in notes"
INTRO_TITLE: Final = "Turn lecture files into clean notes you can edit, search and export."
INTRO_TEXT: Final = (
    "Make a notebook for each subject, then add your lectures to it. "
    "Everything stays on this computer."
)
SEARCH_MIN: Final = 160
SEARCH_MAX: Final = 300
PAGE_RIGHT: Final = 40  # from the cards to the window's edge
BAR_ROOM: Final = 20  # the part of it the scroll bar may use, at its right end
CLEAR_FILTERS_TEXT: Final = "Clear filters"
SORT_FILTER_TEXT: Final = "Sort and filter notebooks"
NO_TAGS_HINT: Final = "Add tags from a card\u2019s \u22ee menu"


def intro_help_text(keys: str) -> str:
    """The intro's pointer to the guide, with the keys of Help ("F1")."""
    return (
        f"New here? Press ? at the bottom left, or {keys}, for the Getting started guide: "
        "a practice notebook where you can try everything."
    )


class PressButton(QToolButton):
    """A round icon button that a click focuses and Enter presses, as Space does: the
    brush (task 7.7), so leaving Settings puts the focus back on it however it was
    pressed."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers():
            event.accept()
            self.click()
            return
        super().keyPressEvent(event)


def no_match_text(query: str, filtering: bool = False, in_notes: bool = False) -> str:
    """What to say when no card shows; ``in_notes``: the notes were searched too."""
    if in_notes and query.strip():
        if filtering:
            return f"Nothing with these tags matches “{query.strip()}”."
        return f"Nothing in your notebooks or notes matches “{query.strip()}”."
    if filtering and query.strip():
        return f"No notebooks with these tags match “{query.strip()}”."
    if filtering:
        return "No notebooks have these tags."
    return f"No notebooks match “{query.strip()}”."


def _card_widths(size: CardSize) -> tuple[int, int]:
    """The least and the most the grid makes a card's width."""
    shape = CARD_SHAPES[size]
    return shape.min_width, shape.size.width()


class NotebooksScreen(QWidget):
    """``open_requested(id)`` asks the window to open a notebook; ``library_changed`` fires
    after a notebook is made, renamed, duplicated, deleted or gets a new cover;
    ``appearance_requested`` asks for Settings at Appearance (the brush, task 7.7);
    ``row_requested(notebook, note, node, text)`` asks for a note at the row found, with
    ``text`` in its find box (task 8.23); ``bin_settings_requested`` asks for Settings at the bin,
    and ``notes_gone(ids)`` says which notes and boards were deleted for good (task 10.2);
    ``back_requested``: Escape in the search bar with
    nothing left to clear."""

    open_requested = Signal(int)
    row_requested = Signal(int, int, int, str)
    back_requested = Signal()
    library_changed = Signal()
    appearance_requested = Signal()
    bin_settings_requested = Signal()
    notes_gone = Signal(object)  # set[int]

    def __init__(
        self,
        repo: Repository,
        library_dir: Path,
        parent: QWidget | None = None,
        *,
        settings: QSettings | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("notebooksScreen")
        self._repo = repo
        self._library_dir = library_dir
        self._settings = settings
        self._gallery = CoverGallery(repo, library_dir)
        self._summaries: list[NotebookSummary] = []
        self._cards: dict[int, NotebookCard] = {}
        self._card_size = CardSize.COMPACT
        self._sort = self._stored_sort()
        self._search_notes = self._stored_search_notes()
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(SEARCH_DELAY_MS)
        self._search_timer.timeout.connect(self.search_now)
        self._tag_filter: set[int] = set()  # task 8.15: not stored, off after a restart
        self._tags: list[Tag] = []
        self._known_ids: set[int] | None = None  # to notice a new notebook (clears filter)
        self.tags_popup: TagsPopup | None = None  # while open
        self._guide_id: Callable[[], int | None] = lambda: None
        self.ask_colour: AskColour = ask_colour  # Custom… of a card's Colour (task 7.9)
        self.colour_menu: ColourMenu | None = None  # while open
        self._bar: QScrollBar | None = None  # beside the cards: set once they are built

        title = QLabel("Notebooks")
        title.setProperty("role", "screenTitle")
        self.count_pill = QLabel()
        self.count_pill.setProperty("role", "count")
        self.count_pill.setFixedHeight(32)  # as the reader's: round, not as tall as the title
        self.search = SearchField()
        self.search.setObjectName("notebookSearch")
        self._name_search()
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(SEARCH_MIN)
        self.search.setMaximumWidth(SEARCH_MAX)
        search_field_icons(self.search, SEARCH_TEXT)
        self.search.textChanged.connect(self._on_search)
        self.search.next_requested.connect(self.focus_found)
        self.sort_button = QToolButton()
        self.sort_button.setProperty("role", "iconRound")
        set_icon(self.sort_button, "filter", "text")
        self.sort_button.setIconSize(QSize(22, 22))
        self.sort_button.setFixedSize(48, 48)
        self.sort_button.setToolTip(SORT_FILTER_TEXT)
        self.sort_button.setAccessibleName(SORT_FILTER_TEXT)
        self.sort_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.sort_menu = QMenu(self.sort_button)
        self.sort_menu.addSection("Search")
        self.search_notes_action = self.sort_menu.addAction(SEARCH_NOTES_TEXT)
        self.search_notes_action.setCheckable(True)
        self.search_notes_action.setChecked(self._search_notes)
        self.search_notes_action.triggered.connect(self._on_search_notes)
        self.sort_menu.addSection("Sort by")
        self._sort_actions: dict[NotebookSort, QAction] = {}
        group = QActionGroup(self.sort_menu)
        for sort, label in SORT_LABELS.items():
            action = self.sort_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(sort is self._sort)
            action.triggered.connect(lambda _=False, s=sort: self.set_sort(s))
            group.addAction(action)
            self._sort_actions[sort] = action
        self.sort_menu.addSection("Filter by tag")
        self._filter_anchor = self.sort_menu.addSeparator()
        self.clear_filters_action = self.sort_menu.addAction(CLEAR_FILTERS_TEXT)
        self.clear_filters_action.triggered.connect(self.clear_filters)
        self.filter_actions: dict[int, QAction] = {}
        self._no_tags_action: QAction | None = None
        self.sort_menu.aboutToShow.connect(self._fill_filter_menu)
        self.sort_button.setMenu(self.sort_menu)
        self.appearance_button = PressButton()
        self.appearance_button.setProperty("role", "iconRound")
        set_icon(self.appearance_button, "brush", "text")
        self.appearance_button.setIconSize(QSize(22, 22))
        self.appearance_button.setFixedSize(48, 48)
        self.appearance_button.setToolTip("Appearance")
        self.appearance_button.setAccessibleName("Appearance")
        self.appearance_button.clicked.connect(self.appearance_requested)
        self.bin_button = PressButton()  # task 10.2
        self.bin_button.setProperty("role", "iconRound")
        set_icon(self.bin_button, "delete", "text")
        self.bin_button.setIconSize(QSize(22, 22))
        self.bin_button.setFixedSize(48, 48)
        self.bin_button.setToolTip("Bin")
        self.bin_button.setAccessibleName("Bin")
        self.bin_button.clicked.connect(self.open_bin)
        animate_icons(self.sort_button, self.appearance_button)  # task 7.8
        self.new_button = QPushButton("+ New notebook")
        self.new_button.setProperty("role", "primaryLarge")
        set_tip(self.new_button, "new_notebook", "New notebook ({keys})")
        self.new_button.clicked.connect(self.new_notebook)
        header = QHBoxLayout()
        header.setSpacing(16)
        header.addWidget(title)
        header.addWidget(self.count_pill)
        header.addStretch()
        header.addWidget(self.search, 1)  # narrower in a narrow window (task 8.28)
        header.addWidget(self.sort_button)
        header.addWidget(self.appearance_button)
        header.addWidget(self.bin_button)
        header.addWidget(self.new_button)

        self.error_label = QLabel()
        self.error_label.setProperty("role", "error")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        self.empty_label = QLabel()
        self.empty_label.setObjectName("libraryNoMatch")  # backed over a wallpaper (8.15)
        self.empty_label.setProperty("role", "muted")
        self.clear_filters_button = QPushButton(CLEAR_FILTERS_TEXT)
        self.clear_filters_button.setObjectName("clearFilters")
        self.clear_filters_button.setProperty("role", "primary")
        self.clear_filters_button.clicked.connect(self.clear_filters)
        self.search_notes_button = QPushButton(SEARCH_NOTES_TEXT)  # while that is off
        self.search_notes_button.setObjectName("searchInNotes")
        self.search_notes_button.setProperty("role", "primary")
        self.search_notes_button.clicked.connect(self._search_notes_too)
        self.no_match_row = QWidget()
        no_match = QHBoxLayout(self.no_match_row)
        no_match.setContentsMargins(0, 0, 0, 16)
        no_match.setSpacing(12)
        no_match.addWidget(self.empty_label)
        no_match.addWidget(self.search_notes_button)
        no_match.addWidget(self.clear_filters_button)
        no_match.addStretch()
        # Task 8.15: the selected tags, each removable, while a filter is on.
        self.chips_row = QWidget()
        self.chips_row.setObjectName("filterChips")
        self._chips_layout = QHBoxLayout(self.chips_row)
        self._chips_layout.setContentsMargins(0, 0, 0, 16)
        self._chips_layout.setSpacing(8)
        self.chips: list[QPushButton] = []
        self.chips_clear_button = QPushButton(CLEAR_FILTERS_TEXT)
        self.chips_clear_button.setObjectName("chipsClearFilters")
        self.chips_clear_button.setFlat(True)
        self.chips_clear_button.clicked.connect(self.clear_filters)
        self._chips_layout.addWidget(self.chips_clear_button)
        self._chips_layout.addStretch()
        self.chips_row.hide()
        self.no_match_row.hide()
        self._grid_host = QWidget()
        self._grid_host.setObjectName("notebookGrid")
        # Cards narrow from full size to fit one more on a row (five at 1536 px, task 9.6).
        self._flow = FlowLayout(
            self._grid_host, spacing=20, item_width=_card_widths(self._card_size)
        )
        # Room for a card to lift on hover and for its shadow (task 7.8).
        self._flow.setContentsMargins(0, LIFT_PX + 2, 0, SHADOW_PX)
        LiftShadows(self._grid_host)
        self.intro_box = self._build_intro()
        self.results = NoteResults()  # task 8.23
        self.results.chosen.connect(self.row_requested)
        self.results.left_at_top.connect(self._leave_results)
        content = QWidget()
        content.setObjectName("notebookGridContent")
        content.installEventFilter(self)  # Down on a card that nothing is under
        self._content = content
        self.search.installEventFilter(self)  # Down goes to what was found
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(28)
        column.addWidget(self._grid_host)
        column.addWidget(self.intro_box)
        column.addWidget(self.results)
        column.addStretch(1)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setWidget(content)
        self.results.row_focused.connect(self._show_row)
        self.scroll_area.verticalScrollBar().valueChanged.connect(self._refresh_playback)

        layout = QVBoxLayout(self)
        # The scroll bar goes in the right margin, clear of the cards (task 9.3).
        layout.setContentsMargins(36, 28, PAGE_RIGHT - BAR_ROOM, 0)
        layout.setSpacing(0)
        for above in (header, self._chips_layout, no_match):
            margins = above.contentsMargins()
            margins.setRight(BAR_ROOM)
            above.setContentsMargins(margins)
        self.error_label.setContentsMargins(0, 0, BAR_ROOM, 0)
        self._column = column
        self._bar = self.scroll_area.verticalScrollBar()
        self._bar.installEventFilter(self)
        self._fit_beside_bar()
        layout.addLayout(header)
        layout.addSpacing(32)
        layout.addWidget(self.error_label)
        layout.addWidget(self.chips_row)
        layout.addWidget(self.no_match_row)
        layout.addWidget(self.scroll_area, 1)

        bind(self, "new_notebook", self._on_new_shortcut, context=Qt.ShortcutContext.WindowShortcut)
        bind(
            self,
            "find",
            self.focus_search,
            context=Qt.ShortcutContext.WindowShortcut,
            guard=lambda: self.isVisible() and not popup_open(self),
        )
        self.reload()

    def _build_intro(self) -> QFrame:
        """What the app does, in one line, and New Notebook: for a student with no
        notebook of their own yet."""
        box = QFrame()
        box.setObjectName("libraryIntro")
        box.setProperty("role", "card")
        box.setMaximumWidth(900)
        title = QLabel(INTRO_TITLE)
        title.setObjectName("introTitle")
        title.setWordWrap(True)
        text = QLabel(INTRO_TEXT)
        text.setProperty("role", "muted")
        text.setWordWrap(True)
        self.intro_help = QLabel()
        self.intro_help.setObjectName("introHelp")
        self.intro_help.setWordWrap(True)
        self.intro_new_button = QPushButton("+ New notebook")
        self.intro_new_button.setProperty("role", "primary")
        set_tip(self.intro_new_button, "new_notebook", "New notebook ({keys})")
        self.intro_new_button.clicked.connect(self.new_notebook)
        layout = QVBoxLayout(box)
        layout.setContentsMargins(32, 26, 32, 26)
        layout.setSpacing(10)
        layout.addWidget(title)
        layout.addWidget(text)
        layout.addWidget(self.intro_help)
        layout.addSpacing(6)
        layout.addWidget(self.intro_new_button, 0, Qt.AlignmentFlag.AlignLeft)
        box.hide()
        return box

    def set_card_size(self, size: CardSize) -> None:
        """Settings > Appearance > Card size (task 9.18): every card, at once."""
        if size is self._card_size:
            return
        self._card_size = size
        for card in self._cards.values():
            card.set_size(size)
        self._flow.set_item_width(_card_widths(size))
        self._refresh_playback()

    def set_guide_lookup(self, guide_id: Callable[[], int | None]) -> None:
        """How to tell the Getting started sandbox (task 5.3), which is never shown here."""
        self._guide_id = guide_id
        self.reload()

    # State

    @property
    def sort(self) -> NotebookSort:
        return self._sort

    @property
    def library_dir(self) -> Path:
        return self._library_dir

    @property
    def settings(self) -> QSettings | None:
        return self._settings

    @property
    def repo(self) -> Repository:
        return self._repo

    @property
    def gallery(self) -> CoverGallery:
        return self._gallery

    def cards(self) -> list[NotebookCard]:
        """The cards shown, in order."""
        cards = []
        for index in range(self._flow.count()):
            item = self._flow.itemAt(index)
            widget = item.widget() if item is not None else None
            if isinstance(widget, NotebookCard):
                cards.append(widget)
        return cards

    def card(self, notebook_id: int) -> NotebookCard | None:
        return self._cards.get(notebook_id)

    @property
    def tag_filter(self) -> frozenset[int]:
        return frozenset(self._tag_filter)

    def set_tag_filter(self, tag_ids: set[int] | frozenset[int]) -> None:
        self._tag_filter = set(tag_ids)
        self._find_notes()
        self._flow.slide_next()
        self._show()

    def toggle_tag_filter(self, tag_id: int, on: bool) -> None:
        self.set_tag_filter(self._tag_filter | {tag_id} if on else self._tag_filter - {tag_id})
        self._focus_nearest()

    @Slot()
    def clear_filters(self) -> None:
        """Turn the tag filter off. The focus goes to the first card, else the funnel."""
        self.set_tag_filter(set())
        cards = self.cards()
        target: QWidget = cards[0] if cards else self.sort_button
        target.setFocus(Qt.FocusReason.OtherFocusReason)

    def remove_filter_tag(self, tag_id: int) -> None:
        """A chip's ✕: the focus moves to the next chip, else the one before, else the
        first card, else the funnel."""
        order = [t.id for t in self._filter_tags()]
        index = order.index(tag_id) if tag_id in order else 0
        self.set_tag_filter(self._tag_filter - {tag_id})
        if self.chips:
            self.chips[min(index, len(self.chips) - 1)].setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self._focus_nearest()

    def _focus_nearest(self) -> None:
        """Leave the focus where it is if that is shown here, else the first card, else the
        funnel."""
        focused = QApplication.focusWidget()
        if focused is not None and focused.isVisible() and self.isAncestorOf(focused):
            return
        cards = self.cards()
        target: QWidget = cards[0] if cards else self.sort_button
        target.setFocus(Qt.FocusReason.OtherFocusReason)

    def _filter_tags(self) -> list[Tag]:
        return [t for t in self._tags if t.id in self._tag_filter]

    @Slot()
    def _fill_filter_menu(self) -> None:
        """One checkbox per tag between "Filter by tag" and Clear filters."""
        for action in self.filter_actions.values():
            self.sort_menu.removeAction(action)
            action.deleteLater()
        self.filter_actions = {}
        if self._no_tags_action is not None:
            self.sort_menu.removeAction(self._no_tags_action)
            self._no_tags_action = None
        for tag in self._tags:
            action = QAction(colour_dot(tag.colour), tag.name, self.sort_menu)
            action.setCheckable(True)
            action.setChecked(tag.id in self._tag_filter)
            action.toggled.connect(lambda on, t=tag.id: self.toggle_tag_filter(t, on))
            self.sort_menu.insertAction(self._filter_anchor, action)
            self.filter_actions[tag.id] = action
        if not self._tags:
            hint = QAction(NO_TAGS_HINT, self.sort_menu)
            hint.setEnabled(False)
            self.sort_menu.insertAction(self._filter_anchor, hint)
            self._no_tags_action = hint
        self.clear_filters_action.setEnabled(bool(self._tag_filter))

    def set_sort(self, sort: NotebookSort) -> None:
        self._sort = sort
        self._sort_actions[sort].setChecked(True)
        if self._settings is not None:
            self._settings.setValue(SORT_SETTING, sort.value)
        self._flow.slide_next()  # the cards slide to their new places (task 7.8)
        self._show()

    @Slot()
    def _on_search(self) -> None:
        self._flow.slide_next()  # the cards left slide together (task 7.8)
        if self._looks_in_notes():
            self._search_timer.start()  # the notes after a pause; the cards at once
        else:
            self._find_notes()
        self._show()
        self.scroll_area.verticalScrollBar().setValue(0)

    # Search in notes (task 8.23)

    @property
    def search_notes(self) -> bool:
        return self._search_notes

    def _name_search(self) -> None:
        """What the search bar says it searches, to the eye and to a screen reader."""
        text = SEARCH_BOTH_TEXT if self._search_notes else SEARCH_TEXT
        self.search.setAccessibleName(text)
        self._fit_hint()

    def _fit_hint(self) -> None:
        """The hint in the search bar, or a shorter one where it would be cut off."""
        text = self.search.accessibleName()
        room = self.search.width() - 64  # the magnifier, the clear button and the padding
        fits = self.search.fontMetrics().horizontalAdvance(text) <= room
        self.search.setPlaceholderText(text if fits else SEARCH_SHORT_TEXT)

    def set_search_notes(self, on: bool) -> None:
        """Turn "Search in notes" on or off, and remember it."""
        self._search_notes = on
        self.search_notes_action.setChecked(on)
        self._name_search()
        if self._settings is not None:
            self._settings.setValue(SEARCH_NOTES_SETTING, on)
        self.search_now()

    @Slot(bool)
    def _on_search_notes(self, on: bool) -> None:
        self.set_search_notes(on)
        self._focus_nearest()

    @Slot()
    def _search_notes_too(self) -> None:
        """The button beside "No notebooks match": the focus goes to what it finds."""
        self.set_search_notes(True)
        if not self.results.focus_first():
            self.search.setFocus(Qt.FocusReason.OtherFocusReason)

    def _looks_in_notes(self) -> bool:
        return self._search_notes and searchable(self.search.text())

    def _find_notes(self) -> None:
        """Search the notes for what is typed now, or empty the list if there is nothing
        to look for."""
        self._search_timer.stop()
        query = self.search.text()
        found = FoundNotes()
        if self._looks_in_notes():
            found = self._repo.search_notes(
                query, skip_notebook=self._guide_id(), tag_ids=self._tag_filter
            )
        self.results.set_found(found, query)

    @Slot()
    def search_now(self) -> None:
        """Search the notes without waiting for the pause in typing."""
        self._find_notes()
        self._show_what_matched()

    @Slot()
    def focus_search(self) -> None:
        """The cursor in the search bar, its text selected to type over."""
        self.search.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search.selectAll()

    @Slot()
    def focus_found(self) -> None:
        """Down or Enter in the search bar: the first card, else the first row found."""
        if self._search_timer.isActive():
            self.search_now()
        cards = self.cards()
        if cards:
            cards[0].setFocus(Qt.FocusReason.OtherFocusReason)
            self.scroll_area.ensureWidgetVisible(cards[0])
        else:
            self.results.focus_first()

    @Slot()
    def _leave_results(self) -> None:
        """Up from the first row: the last card, else the search bar."""
        cards = self.cards()
        target: QWidget = cards[-1] if cards else self.search
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        if cards:
            self.scroll_area.ensureWidgetVisible(target)

    @Slot(object)
    def _show_row(self, row: ResultRow) -> None:
        layout = self._content.layout()
        if layout is not None:
            layout.activate()  # a list just made has no places yet
        self.scroll_area.ensureWidgetVisible(row, 0, row.height())

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape and self.search.hasFocus():
            self.back_requested.emit()  # the bar was empty: else it took the key itself
            event.accept()
            return
        super().keyPressEvent(event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Down in the search bar goes to what was found: caught before the field gets it, as
        on a Mac a text field uses the key itself. Down on a card of the last line goes on to
        the notes found under it."""
        if (
            watched is self.search
            and isinstance(event, QKeyEvent)
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Down
        ):
            self.focus_found()
            return True
        if watched is self._bar and event.type() in (QEvent.Type.Show, QEvent.Type.Hide):
            self._fit_beside_bar()
        if (
            watched is self._content
            and isinstance(event, QKeyEvent)
            and event.type() == QEvent.Type.KeyPress
            and event.key() == Qt.Key.Key_Down
        ):
            card = QApplication.focusWidget()
            if (
                isinstance(card, NotebookCard)
                and all(other.y() <= card.y() for other in self.cards())
                and self.results.focus_first()
            ):
                return True
        return super().eventFilter(watched, event)

    def _fit_beside_bar(self) -> None:
        """The cards end where the header does, with the scroll bar shown or not."""
        taken = (
            self._bar.sizeHint().width() if self._bar is not None and self._bar.isVisible() else 0
        )
        self._column.setContentsMargins(0, 0, max(BAR_ROOM - taken, 0), 0)

    def _stored_search_notes(self) -> bool:
        if self._settings is None:
            return True
        return bool(self._settings.value(SEARCH_NOTES_SETTING, True, type=bool))

    def _stored_sort(self) -> NotebookSort:
        if self._settings is None:
            return NotebookSort.LAST_CHANGED
        value = self._settings.value(SORT_SETTING, NotebookSort.LAST_CHANGED.value)
        try:
            return NotebookSort(str(value))
        except ValueError:
            return NotebookSort.LAST_CHANGED

    # Showing

    def listed(self) -> list[NotebookSummary]:
        """Every notebook the grid holds, read now, in its order: Getting started left
        out, whatever the search and the tag filter hide (the Workshop, task 8.7)."""
        hidden = self._guide_id()
        summaries = [s for s in self._repo.notebook_summaries() if s.notebook.id != hidden]
        return arrange(summaries, "", self._sort)

    def reload(self) -> None:
        """Read the notebooks again from the database and redraw the grid."""
        hidden = self._guide_id()
        self._summaries = [s for s in self._repo.notebook_summaries() if s.notebook.id != hidden]
        self._tags = self._repo.list_tags()
        ids = {s.notebook.id for s in self._summaries}
        tag_ids = {t.id for t in self._tags}
        self._tag_filter &= tag_ids  # a deleted tag no longer filters
        if self._known_ids is not None and ids - self._known_ids:
            self._tag_filter = set()  # a new notebook: show it (task 8.15)
        self._known_ids = ids
        self._find_notes()
        self._show()

    @Slot()
    def _show(self) -> None:
        query = self.search.text()
        shown = arrange(self._summaries, query, self._sort, self._tag_filter)
        self._show_chips()
        self.count_pill.setText(count_label(len(self._summaries), "notebook"))
        while self._flow.count():
            self._flow.takeAt(0)
        wanted = {s.notebook.id for s in shown}
        for notebook_id in list(self._cards):
            if notebook_id not in wanted:
                gone = self._cards.pop(notebook_id)
                gone.hide()  # now, or a closing pop-up gives it the focus back
                gone.deleteLater()
        previous: QWidget = self.search
        for summary in shown:
            card = self._cards.get(summary.notebook.id)
            if card is None:
                covers = self._library_dir / COVERS_DIR
                card = NotebookCard(summary, covers, self._grid_host, size=self._card_size)
                card.open_requested.connect(self.open_requested)
                card.action_chosen.connect(self._on_action)
                self._cards[summary.notebook.id] = card
            elif card.summary != summary:
                card.set_summary(summary)
            self._flow.addWidget(card)
            card.show()
            QWidget.setTabOrder(previous, card)
            QWidget.setTabOrder(card, card.bookmark_button)
            QWidget.setTabOrder(card.bookmark_button, card.menu_button)
            previous = card.menu_button
        self._flow.place_now()
        self._show_what_matched()
        self.intro_help.setText(intro_help_text(tip_keys("help")))  # the keys in use now
        self.intro_box.setVisible(not self._summaries and not query.strip())
        self._refresh_playback()

    def _show_what_matched(self) -> None:
        """The line that says nothing matches, when no card and no note does; not before
        the notes were searched too."""
        found = bool(self._cards) or bool(self.results.cards)
        self._grid_host.setVisible(bool(self._cards) or not self.results.cards)
        if found or not self._summaries or self._search_timer.isActive():
            self.no_match_row.hide()
            return
        query, filtering = self.search.text(), bool(self._tag_filter)
        self.empty_label.setText(no_match_text(query, filtering, self._looks_in_notes()))
        self.search_notes_button.setVisible(not self._search_notes and searchable(query))
        self.clear_filters_button.setVisible(filtering)
        self.no_match_row.show()

    def _show_chips(self) -> None:
        had_focus = any(chip.hasFocus() for chip in self.chips)
        for chip in self.chips:
            self._chips_layout.removeWidget(chip)
            chip.hide()
            chip.deleteLater()
        self.chips = []
        for index, tag in enumerate(self._filter_tags()):
            chip = QPushButton(f"{tag.name}  ✕")
            chip.setProperty("role", "tagChip")
            chip.setStyleSheet(tag_pill_style(tag))
            chip.setAccessibleName(f"Remove filter {tag.name}")
            chip.setToolTip(f"Stop filtering by “{tag.name}”")
            chip.setCursor(Qt.CursorShape.PointingHandCursor)
            chip.clicked.connect(lambda _=False, t=tag.id: self.remove_filter_tag(t))
            self._chips_layout.insertWidget(index, chip)
            chip.show()  # now, so it can take the focus at once
            self.chips.append(chip)
        self.chips_row.setVisible(bool(self.chips))
        if had_focus and not self.chips:
            self.sort_button.setFocus(Qt.FocusReason.OtherFocusReason)
        if self.chips:
            QWidget.setTabOrder(self.sort_button, self.chips[0])

    @Slot()
    def _refresh_playback(self) -> None:
        for card in self._cards.values():
            card.cover.refresh_playback()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._refresh_playback()
        self._fit_hint()

    def _set_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(bool(message))

    def _changed(self, focus_id: int | None = None) -> None:
        """Reload, then focus the card of ``focus_id``; if the filter now hides it, the
        card that took its place, else the one before, else the funnel (task 8.15)."""
        self._set_error("")
        before = [c.notebook_id for c in self.cards()]
        self.reload()
        self.library_changed.emit()
        if focus_id is None:
            return
        card = self._cards.get(focus_id)
        if card is None and focus_id in before:
            shown = self.cards()
            index = before.index(focus_id)
            following = [i for i in before[index + 1 :] if i in self._cards]
            preceding = [i for i in before[:index] if i in self._cards]
            if following:
                card = self._cards[following[0]]
            elif preceding:
                card = self._cards[preceding[-1]]
            elif not shown:
                target = self.clear_filters_button if self._tag_filter else self.sort_button
                if not self._summaries:  # the last notebook was deleted
                    target = self.intro_new_button
                target.setFocus(Qt.FocusReason.OtherFocusReason)
                return
        if card is not None:
            card.setFocus(Qt.FocusReason.OtherFocusReason)
            self.scroll_area.ensureWidgetVisible(card)

    def _summary(self, notebook_id: int) -> NotebookSummary | None:
        return next((s for s in self._summaries if s.notebook.id == notebook_id), None)

    # New notebook

    @Slot()
    def _on_new_shortcut(self) -> None:
        if self.isVisible() and not popup_open(self):
            self.new_notebook()

    @Slot()
    def new_notebook(self) -> NamePopup:
        popup = NamePopup("New notebook", DEFAULT_NOTEBOOK_NAME, "Create")
        popup.accepted.connect(lambda: self._create(popup.name))
        show_popup(self, popup)
        return popup

    def _create(self, typed: str) -> None:
        try:
            notebook = self._repo.create_notebook(notebook_name(typed))
        except SAVE_ERRORS as error:
            show_not_saved(self, error)
            return
        self._changed(notebook.id)
        self.open_requested.emit(notebook.id)

    # Card menu

    @Slot(str, int)
    def _on_action(self, action: str, notebook_id: int) -> None:
        if action == RENAME:
            self.rename(notebook_id)
        elif action == CHANGE_COVER:
            self.change_cover(notebook_id)
        elif action == COLOUR:
            self.choose_colour(notebook_id)
        elif action == FONT:
            self.choose_font(notebook_id)
        elif action == TAGS:
            self.edit_tags(notebook_id)
        elif action == BOOKMARK:
            self.toggle_bookmark(notebook_id)
        elif action == DUPLICATE:
            self.duplicate(notebook_id)
        elif action == DELETE:
            self.delete(notebook_id)

    def rename(self, notebook_id: int) -> RenameNotebookPopup | None:
        summary = self._summary(notebook_id)
        if summary is None:
            return None
        notebook = summary.notebook
        popup = RenameNotebookPopup(notebook)

        def apply() -> None:
            name = popup.name or notebook.name  # a blank name changes nothing
            if name != notebook.name or popup.initials != notebook.initials:
                try:
                    self._repo.update_notebook(notebook_id, name=name, initials=popup.initials)
                except SAVE_ERRORS as error:
                    show_not_saved(self, error)
                    return
                self._changed(notebook_id)

        popup.accepted.connect(apply)
        show_popup(self, popup)
        return popup

    def change_cover(self, notebook_id: int) -> ChangeCoverPopup | None:
        summary = self._summary(notebook_id)
        if summary is None:
            return None
        popup = ChangeCoverPopup(summary.notebook, self._gallery, size=self._card_size)

        def apply() -> None:
            if self._repo.get_notebook(notebook_id) is not None:
                self._repo.update_notebook(
                    notebook_id, cover=popup.cover, cover_focus=popup.cover_focus
                )
            self._changed(notebook_id)

        popup.accepted.connect(apply)
        # Pictures removed from the gallery may have reset other notebooks' covers.
        popup.rejected.connect(lambda: self._changed(notebook_id))
        show_popup(self, popup)
        return popup

    def choose_colour(self, notebook_id: int) -> ColourMenu | None:
        """Colour (task 7.9): the colour pop-up under the card's menu button. A swatch
        too strong for the card's text in this style is greyed out."""
        card = self._cards.get(notebook_id)
        summary = self._summary(notebook_id)
        if card is None or summary is None:
            return None

        def reason(colour: str) -> str | None:
            if card_opacity(current_tokens(), colour) >= MIN_TINT:
                return None
            return "the card's text would be hard to read on it in this style"

        menu = ColourMenu(PANEL_SWATCHES, summary.notebook.card_colour, reason, parent=card)
        menu.picked.connect(lambda colour: self._set_card_colour(notebook_id, colour))
        menu.custom_requested.connect(lambda: self._custom_card_colour(notebook_id))
        menu.cleared.connect(lambda: self._set_card_colour(notebook_id, None))
        menu.closed.connect(lambda: self._colour_menu_closed(notebook_id))
        self.colour_menu = menu
        button = card.menu_button
        menu.popup_at(button.mapToGlobal(button.rect().bottomLeft()) + QPoint(0, 8))
        return menu

    def _colour_menu_closed(self, notebook_id: int) -> None:
        self.colour_menu = None
        card = self._cards.get(notebook_id)
        if card is not None:
            card.setFocus(Qt.FocusReason.PopupFocusReason)

    def _custom_card_colour(self, notebook_id: int) -> None:
        summary = self._summary(notebook_id)
        if summary is None:
            return
        start = summary.notebook.card_colour or current_tokens().surface
        picked = self.ask_colour(start, f"Colour of {summary.notebook.name}")
        if picked is not None:
            self._set_card_colour(notebook_id, readable_tint_colour(current_tokens(), None, picked))
        else:
            self._colour_menu_closed(notebook_id)

    def _set_card_colour(self, notebook_id: int, colour: str | None) -> None:
        if self._repo.get_notebook(notebook_id) is None:
            return
        self._repo.update_notebook(notebook_id, card_colour=colour)
        self._changed(notebook_id)

    def choose_font(self, notebook_id: int) -> NotebookFontPopup | None:
        """Font… (task 9.8): the font of the notebook's notes. The reader reads it when the
        notebook opens."""
        summary = self._summary(notebook_id)
        if summary is None:
            return None
        notebook = summary.notebook
        popup = NotebookFontPopup(notebook, AppSettings(self._settings))

        def apply() -> None:
            if popup.font_name == notebook.font:
                return
            try:
                self._repo.update_notebook(notebook_id, font=popup.font_name)
            except SAVE_ERRORS as error:
                show_not_saved(self, error)
                return
            self._changed(notebook_id)

        popup.accepted.connect(apply)
        self._refocus_card(notebook_id)  # not its menu button: each way out goes back there
        show_popup(self, popup)
        return popup

    def edit_tags(self, notebook_id: int) -> TagsPopup | None:
        """Edit tags… (task 8.15). The grid follows each change once the pop-up closes;
        the focus goes back to the card, or the nearest one shown if the filter hides it."""
        summary = self._summary(notebook_id)
        if summary is None:
            return None
        popup = TagsPopup(self._repo, notebook_id, summary.notebook.name)
        self.tags_popup = popup

        def done() -> None:
            self.tags_popup = None
            self._changed(notebook_id)

        popup.accepted.connect(done)
        popup.rejected.connect(done)
        overlay = show_popup(self, popup)
        overlay.closed.connect(lambda: self._refocus_card(notebook_id))
        return popup

    def _refocus_card(self, notebook_id: int) -> None:
        """After a pop-up's fade-out restored the old focus: the card, if still shown."""
        card = self._cards.get(notebook_id)
        if card is not None and card.isVisible():
            card.setFocus(Qt.FocusReason.PopupFocusReason)
        else:
            self._focus_nearest()

    def toggle_bookmark(self, notebook_id: int) -> None:
        """Bookmark the notebook, or remove its bookmark (task 8.14); the focus follows its
        card to its new place."""
        notebook = self._repo.get_notebook(notebook_id)
        if notebook is None:
            return
        try:
            self._repo.set_pinned(notebook_id, not notebook.pinned)
        except SAVE_ERRORS as error:
            show_not_saved(self, error)
            return
        self._changed(notebook_id)

    def duplicate(self, notebook_id: int) -> None:
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            copy = duplicate_notebook(self._repo, notebook_id, self._library_dir)
        except OSError as error:
            self._set_error(f"The notebook could not be duplicated: {error.strerror or error}.")
            return
        finally:
            QApplication.restoreOverrideCursor()
        self._changed(copy.id)

    def delete(self, notebook_id: int) -> ConfirmPopup | None:
        summary = self._summary(notebook_id)
        if summary is None:
            return None
        boards = len(self._repo.list_boards(notebook_id))
        message = notebook_to_bin_text(
            summary.notebook.name, summary.notes, boards, self._bin_days()
        )
        popup = ConfirmPopup("Delete notebook?", message, "Delete notebook")

        def apply() -> None:
            try:
                self._repo.bin_notebook(notebook_id)
            except SAVE_ERRORS as error:
                show_not_saved(self, error)
                return
            self._changed(notebook_id)

        popup.accepted.connect(apply)
        show_popup(self, popup)
        return popup

    # The bin (task 10.2)

    def _bin_days(self) -> int:
        return AppSettings(self._settings).get(BIN_KEEP)

    @Slot()
    def open_bin(self) -> BinPopup | None:
        """The deleted notes, notebooks and concept maps, over this screen, which follows what
        is restored."""
        if popup_open(self):
            return None
        popup = BinPopup(self._repo, self._library_dir, self._bin_days())
        popup.restored.connect(self._changed)
        popup.gone.connect(self.notes_gone)
        popup.settings_requested.connect(self.bin_settings_requested)
        show_popup(self, popup)
        return popup

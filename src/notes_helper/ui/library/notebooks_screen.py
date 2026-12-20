"""The Notebooks screen (task 3.1): a grid of notebook cards with search, sort and New Notebook.

Card menus rename, change the cover, duplicate or delete a notebook; each opens its pop-up on
the shared overlay (``ui.overlay``). Ctrl/Cmd+N opens New Notebook while this screen shows
and no pop-up is open.

Task 5.3 (``docs/design/Help — Empty Notebooks.svg``): with no notebooks, a box says in one
line what the app does, points to the Getting started guide (the rail's "?" or F1), and has
a New Notebook button. The guide itself is a hidden sandbox notebook: it is never listed or
counted here. A search that finds nothing says so, with a Clear search button.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Final

from PySide6.QtCore import QPoint, QSettings, QSize, Qt, Signal, Slot
from PySide6.QtGui import QAction, QActionGroup, QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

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
from notes_helper.core.model import NotebookSummary
from notes_helper.db.files import COVERS_DIR, delete_notebook, duplicate_notebook
from notes_helper.db.repository import Repository
from notes_helper.ui.colour_menu import AskColour, ColourMenu, ask_colour
from notes_helper.ui.flow_layout import FlowLayout
from notes_helper.ui.icon_motion import animate_icons
from notes_helper.ui.library.cover_dialog import ChangeCoverPopup
from notes_helper.ui.library.cover_gallery import CoverGallery
from notes_helper.ui.library.notebook_card import (
    BOOKMARK,
    CARD_MIN_WIDTH,
    CARD_SIZE,
    CHANGE_COVER,
    COLOUR,
    DELETE,
    DUPLICATE,
    LIFT_PX,
    RENAME,
    SHADOW_PX,
    LiftShadows,
    NotebookCard,
)
from notes_helper.ui.overlay import ConfirmPopup, NamePopup, popup_open, show_popup
from notes_helper.ui.shortcuts import bind, set_tip, tip_keys
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import search_field_icons, set_icon

SORT_SETTING: Final = "library/sort"
INTRO_TITLE: Final = "Turn lecture PDFs into clean notes you can edit, search and export."
INTRO_TEXT: Final = (
    "Make a notebook for each subject, then add your lectures to it. "
    "Everything stays on this computer."
)
CLEAR_SEARCH_TEXT: Final = "Clear search"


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


def no_match_text(query: str) -> str:
    return f"No notebooks match “{query.strip()}”."


def delete_message(summary: NotebookSummary) -> str:
    name = summary.notebook.name
    if summary.notes == 0:
        return f"“{name}” will be deleted. This cannot be undone."
    notes = count_label(summary.notes, "note")
    return f"“{name}” and its {notes} will be deleted. This cannot be undone."


class NotebooksScreen(QWidget):
    """``open_requested(id)`` asks the window to open a notebook; ``library_changed`` fires
    after a notebook is made, renamed, duplicated, deleted or gets a new cover;
    ``appearance_requested`` asks for Settings at Appearance (the brush, task 7.7)."""

    open_requested = Signal(int)
    library_changed = Signal()
    appearance_requested = Signal()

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
        self._sort = self._stored_sort()
        self._guide_id: Callable[[], int | None] = lambda: None
        self.ask_colour: AskColour = ask_colour  # Custom… of a card's Colour (task 7.9)
        self.colour_menu: ColourMenu | None = None  # while open

        title = QLabel("Notebooks")
        title.setProperty("role", "screenTitle")
        self.count_pill = QLabel()
        self.count_pill.setProperty("role", "pill")
        self.search = QLineEdit()
        self.search.setObjectName("notebookSearch")
        self.search.setPlaceholderText("Search notebooks")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(300)
        search_field_icons(self.search, "Search notebooks")
        self.search.textChanged.connect(self._on_search)
        self.sort_button = QToolButton()
        self.sort_button.setProperty("role", "iconRound")
        set_icon(self.sort_button, "filter", "text")
        self.sort_button.setIconSize(QSize(22, 22))
        self.sort_button.setFixedSize(48, 48)
        self.sort_button.setToolTip("Sort notebooks")
        self.sort_button.setAccessibleName("Sort notebooks")
        self.sort_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.sort_menu = QMenu(self.sort_button)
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
        self.sort_button.setMenu(self.sort_menu)
        self.appearance_button = PressButton()
        self.appearance_button.setProperty("role", "iconRound")
        set_icon(self.appearance_button, "brush", "text")
        self.appearance_button.setIconSize(QSize(22, 22))
        self.appearance_button.setFixedSize(48, 48)
        self.appearance_button.setToolTip("Appearance")
        self.appearance_button.setAccessibleName("Appearance")
        self.appearance_button.clicked.connect(self.appearance_requested)
        animate_icons(self.sort_button, self.appearance_button)  # task 7.8
        self.new_button = QPushButton("+ New Notebook")
        self.new_button.setProperty("role", "primaryLarge")
        set_tip(self.new_button, "new_notebook", "New notebook ({keys})")
        self.new_button.clicked.connect(self.new_notebook)
        header = QHBoxLayout()
        header.setSpacing(16)
        header.addWidget(title)
        header.addWidget(self.count_pill)
        header.addStretch()
        header.addWidget(self.search)
        header.addWidget(self.sort_button)
        header.addWidget(self.appearance_button)
        header.addWidget(self.new_button)

        self.error_label = QLabel()
        self.error_label.setProperty("role", "error")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        self.empty_label = QLabel()
        self.empty_label.setProperty("role", "muted")
        self.clear_search_button = QPushButton(CLEAR_SEARCH_TEXT)
        self.clear_search_button.setObjectName("clearSearch")
        self.clear_search_button.clicked.connect(self.clear_search)
        self.no_match_row = QWidget()
        no_match = QHBoxLayout(self.no_match_row)
        no_match.setContentsMargins(0, 0, 0, 16)
        no_match.setSpacing(12)
        no_match.addWidget(self.empty_label)
        no_match.addWidget(self.clear_search_button)
        no_match.addStretch()
        self.no_match_row.hide()
        self._grid_host = QWidget()
        self._grid_host.setObjectName("notebookGrid")
        # Cards narrow from full size to fit one more on a row (four at the mockup's width).
        self._flow = FlowLayout(
            self._grid_host, spacing=20, item_width=(CARD_MIN_WIDTH, CARD_SIZE.width())
        )
        # Room for a card to lift on hover and for its shadow (task 7.8).
        self._flow.setContentsMargins(0, LIFT_PX + 2, 0, SHADOW_PX)
        LiftShadows(self._grid_host)
        self.intro_box = self._build_intro()
        content = QWidget()
        content.setObjectName("notebookGridContent")
        column = QVBoxLayout(content)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(28)
        column.addWidget(self._grid_host)
        column.addWidget(self.intro_box)
        column.addStretch(1)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setWidget(content)
        self.scroll_area.verticalScrollBar().valueChanged.connect(self._refresh_playback)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 28, 40, 0)
        layout.setSpacing(0)
        layout.addLayout(header)
        layout.addSpacing(32)
        layout.addWidget(self.error_label)
        layout.addWidget(self.no_match_row)
        layout.addWidget(self.scroll_area, 1)

        bind(self, "new_notebook", self._on_new_shortcut, context=Qt.ShortcutContext.WindowShortcut)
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
        self.intro_new_button = QPushButton("+ New Notebook")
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

    def set_guide_lookup(self, guide_id: Callable[[], int | None]) -> None:
        """How to tell the Getting started sandbox (task 5.3), which is never shown here."""
        self._guide_id = guide_id
        self.reload()

    @Slot()
    def clear_search(self) -> None:
        self.search.clear()
        self.search.setFocus(Qt.FocusReason.OtherFocusReason)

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
        self._show()

    def _stored_sort(self) -> NotebookSort:
        if self._settings is None:
            return NotebookSort.LAST_CHANGED
        value = self._settings.value(SORT_SETTING, NotebookSort.LAST_CHANGED.value)
        try:
            return NotebookSort(str(value))
        except ValueError:
            return NotebookSort.LAST_CHANGED

    # Showing

    def reload(self) -> None:
        """Read the notebooks again from the database and redraw the grid."""
        hidden = self._guide_id()
        self._summaries = [s for s in self._repo.notebook_summaries() if s.notebook.id != hidden]
        self._show()

    @Slot()
    def _show(self) -> None:
        query = self.search.text()
        shown = arrange(self._summaries, query, self._sort)
        self.count_pill.setText(count_label(len(self._summaries), "notebook"))
        while self._flow.count():
            self._flow.takeAt(0)
        wanted = {s.notebook.id for s in shown}
        for notebook_id in list(self._cards):
            if notebook_id not in wanted:
                self._cards.pop(notebook_id).deleteLater()
        previous: QWidget = self.search
        for summary in shown:
            card = self._cards.get(summary.notebook.id)
            if card is None:
                card = NotebookCard(summary, self._library_dir / COVERS_DIR, self._grid_host)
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
        no_match = bool(self._summaries) and not shown
        self.empty_label.setText(no_match_text(query) if no_match else "")
        self.no_match_row.setVisible(no_match)
        self.intro_help.setText(intro_help_text(tip_keys("help")))  # the keys in use now
        self.intro_box.setVisible(not self._summaries and not query.strip())
        self._refresh_playback()

    @Slot()
    def _refresh_playback(self) -> None:
        for card in self._cards.values():
            card.cover.refresh_playback()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._refresh_playback()

    def _set_error(self, message: str) -> None:
        self.error_label.setText(message)
        self.error_label.setVisible(bool(message))

    def _changed(self, focus_id: int | None = None) -> None:
        self._set_error("")
        self.reload()
        self.library_changed.emit()
        card = self._cards.get(focus_id) if focus_id is not None else None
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
        notebook = self._repo.create_notebook(notebook_name(typed))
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
        elif action == BOOKMARK:
            self.toggle_bookmark(notebook_id)
        elif action == DUPLICATE:
            self.duplicate(notebook_id)
        elif action == DELETE:
            self.delete(notebook_id)

    def rename(self, notebook_id: int) -> NamePopup | None:
        summary = self._summary(notebook_id)
        if summary is None:
            return None
        popup = NamePopup("Rename notebook", summary.notebook.name, "Rename")

        def apply() -> None:
            if popup.name and popup.name != summary.notebook.name:
                self._repo.update_notebook(notebook_id, name=popup.name)
                self._changed(notebook_id)

        popup.accepted.connect(apply)
        show_popup(self, popup)
        return popup

    def change_cover(self, notebook_id: int) -> ChangeCoverPopup | None:
        summary = self._summary(notebook_id)
        if summary is None:
            return None
        popup = ChangeCoverPopup(summary.notebook, self._gallery)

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

    def toggle_bookmark(self, notebook_id: int) -> None:
        """Bookmark the notebook, or remove its bookmark (task 8.14); the focus follows its
        card to its new place."""
        notebook = self._repo.get_notebook(notebook_id)
        if notebook is None:
            return
        self._repo.set_pinned(notebook_id, not notebook.pinned)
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
        popup = ConfirmPopup("Delete notebook?", delete_message(summary), "Delete notebook")

        def apply() -> None:
            delete_notebook(self._repo, notebook_id, self._library_dir)
            self._changed()

        popup.accepted.connect(apply)
        show_popup(self, popup)
        return popup

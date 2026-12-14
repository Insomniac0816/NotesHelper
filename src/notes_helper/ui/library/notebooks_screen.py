"""The Notebooks screen (task 3.1): a grid of notebook cards with search, sort and New Notebook.

Card menus rename, change the cover, duplicate or delete a notebook; each opens its pop-up on
the shared overlay (``ui.overlay``). Ctrl/Cmd+N opens New Notebook while this screen shows
and no pop-up is open.
"""

from __future__ import annotations

from pathlib import Path
from typing import Final

from PySide6.QtCore import QSettings, QSize, Qt, Signal, Slot
from PySide6.QtGui import QAction, QActionGroup, QKeySequence, QResizeEvent, QShortcut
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
from notes_helper.ui.flow_layout import FlowLayout
from notes_helper.ui.icons import icon
from notes_helper.ui.library.cover_dialog import ChangeCoverPopup
from notes_helper.ui.library.cover_gallery import CoverGallery
from notes_helper.ui.library.notebook_card import (
    CHANGE_COVER,
    DELETE,
    DUPLICATE,
    RENAME,
    NotebookCard,
)
from notes_helper.ui.overlay import ConfirmPopup, NamePopup, popup_open, show_popup
from notes_helper.ui.theme import current_tokens

SORT_SETTING: Final = "library/sort"
NO_NOTEBOOKS_TEXT: Final = "No notebooks yet. Use + New Notebook to make one."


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
    after a notebook is made, renamed, duplicated, deleted or gets a new cover."""

    open_requested = Signal(int)
    library_changed = Signal()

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
        tokens = current_tokens()

        title = QLabel("Notebooks")
        title.setProperty("role", "screenTitle")
        self.count_pill = QLabel()
        self.count_pill.setProperty("role", "pill")
        self.search = QLineEdit()
        self.search.setObjectName("notebookSearch")
        self.search.setPlaceholderText("Search notebooks")
        self.search.setClearButtonEnabled(True)
        self.search.setFixedWidth(300)
        self.search.addAction(
            icon("search", tokens.accent), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.textChanged.connect(self._show)
        self.sort_button = QToolButton()
        self.sort_button.setProperty("role", "iconRound")
        self.sort_button.setIcon(icon("filter", tokens.text))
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
        self.new_button = QPushButton("+ New Notebook")
        self.new_button.setProperty("role", "primaryLarge")
        keys = QKeySequence(QKeySequence.StandardKey.New).toString(
            QKeySequence.SequenceFormat.NativeText
        )
        self.new_button.setToolTip(f"New notebook ({keys})")
        self.new_button.clicked.connect(self.new_notebook)
        header = QHBoxLayout()
        header.setSpacing(16)
        header.addWidget(title)
        header.addWidget(self.count_pill)
        header.addStretch()
        header.addWidget(self.search)
        header.addWidget(self.sort_button)
        header.addWidget(self.new_button)

        self.error_label = QLabel()
        self.error_label.setProperty("role", "error")
        self.error_label.setWordWrap(True)
        self.error_label.hide()
        self.empty_label = QLabel()
        self.empty_label.setProperty("role", "muted")
        self.empty_label.hide()
        self._grid_host = QWidget()
        self._grid_host.setObjectName("notebookGrid")
        self._flow = FlowLayout(self._grid_host, spacing=20)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll_area.setWidget(self._grid_host)
        self.scroll_area.verticalScrollBar().valueChanged.connect(self._refresh_playback)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 28, 40, 0)
        layout.setSpacing(0)
        layout.addLayout(header)
        layout.addSpacing(32)
        layout.addWidget(self.error_label)
        layout.addWidget(self.empty_label)
        layout.addWidget(self.scroll_area, 1)

        shortcut = QShortcut(QKeySequence(QKeySequence.StandardKey.New), self)
        shortcut.setContext(Qt.ShortcutContext.WindowShortcut)
        shortcut.activated.connect(self._on_new_shortcut)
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

    def set_sort(self, sort: NotebookSort) -> None:
        self._sort = sort
        self._sort_actions[sort].setChecked(True)
        if self._settings is not None:
            self._settings.setValue(SORT_SETTING, sort.value)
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
        self._summaries = self._repo.notebook_summaries()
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
            QWidget.setTabOrder(card, card.menu_button)
            previous = card.menu_button
        self._flow.invalidate()
        if not self._summaries:
            self.empty_label.setText(NO_NOTEBOOKS_TEXT)
        elif not shown:
            self.empty_label.setText(no_match_text(query))
        self.empty_label.setVisible(not shown)
        self._refresh_playback()

    @Slot()
    def _refresh_playback(self) -> None:
        for card in self._cards.values():
            card.cover.refresh_playback()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt name)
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

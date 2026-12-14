"""The reader (task 3.2): one notebook, with its notes in the chapter sidebar and the open
note on the page (``docs/design/General Notes.png``).

The header holds Back, the open note's title, its reading time, the search bar, Collapse
All and Expand All, and + (import a PDF into this notebook), Delete (the open note, after
asking) and Edit (task 4.1).

Search (task 3.3) finds text in the open note as it is typed: every match is highlighted,
the count shows beside the bar, and the first match from the top of the page in view
becomes the current one. Enter or the down button goes to the next match, Shift+Enter or
the up button to the previous, both wrapping around; going to a match opens the collapsed
nodes above it, and closes again what only the match before needed. Escape or a blank
search clears the highlights and leaves open what shows the last match. The search stays when
another note opens or the note is read again (after Save), and finds in what is shown.

A notebook opens on its first note, at the place that note was left, or at its first
chapter the first time. A notebook with no notes shows one quiet line instead.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Final

from PySide6.QtCore import QPoint, QSettings, QSize, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (
    QFocusEvent,
    QKeyEvent,
    QKeySequence,
    QResizeEvent,
    QShortcut,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.model import Note, TreeNode
from notes_helper.core.outline import chapters, same_title
from notes_helper.core.reading import EMPTY_STATS, ReadingStats, reading_stats
from notes_helper.core.search import (
    Match,
    count_text,
    find_matches,
    match_at_or_after,
    match_before,
    normalise_query,
    reading_order,
    step,
)
from notes_helper.db.files import delete_note
from notes_helper.db.repository import Repository
from notes_helper.importer.pipeline import library_path
from notes_helper.ui.icons import icon
from notes_helper.ui.overlay import ConfirmPopup, popup_open, show_popup
from notes_helper.ui.page_view import PageImages
from notes_helper.ui.reader.note_view import NoteView
from notes_helper.ui.reader.page_preview import PagePreviewPopup
from notes_helper.ui.reader.sidebar import ChapterSidebar, SidebarChapter, SidebarNote
from notes_helper.ui.reader.state import ReaderState
from notes_helper.ui.theme import current_tokens

NO_NOTES_TEXT: Final = "No notes yet. Use + to add one."
SEARCH_PLACEHOLDER: Final = "Find block or keyword (Enter / Shift+Enter to cycle)..."
EDIT_LATER_TEXT: Final = "Edit (arrives in a later version)"
TITLE_MAX_WIDTH: Final = 420
TITLE_MIN_WIDTH: Final = 80
# Ctrl is Cmd on macOS. Shift+[ types "{" on most layouts, so both forms are bound.
COLLAPSE_ALL_KEYS: Final = ("Ctrl+Shift+[", "Ctrl+{", "Ctrl+Shift+{")
EXPAND_ALL_KEYS: Final = ("Ctrl+Shift+]", "Ctrl+}", "Ctrl+Shift+}")


def native_keys(keys: str) -> str:
    return QKeySequence(keys).toString(QKeySequence.SequenceFormat.NativeText)


def delete_note_message(title: str) -> str:
    return f"“{title}” and its copy of the PDF will be deleted. This cannot be undone."


class ReadingPill(QLabel):
    """ "~25 min read". Hovering or focusing it shows the counts behind the estimate."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("readingPill")
        self.setProperty("role", "pill")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFixedHeight(32)  # QSS drops the rounding if the radius passes half the height
        self._stats = EMPTY_STATS
        self.set_stats(EMPTY_STATS)

    @property
    def stats(self) -> ReadingStats:
        return self._stats

    def set_stats(self, stats: ReadingStats) -> None:
        self._stats = stats
        self.setText(stats.label)
        self.setToolTip(stats.detail)
        self.setAccessibleName(f"Reading time {stats.label}")
        self.setAccessibleDescription(stats.detail)

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (Qt name)
        super().focusInEvent(event)
        QToolTip.showText(self.mapToGlobal(QPoint(0, self.height() + 4)), self.toolTip(), self)

    def focusOutEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (Qt name)
        super().focusOutEvent(event)
        QToolTip.hideText()


class SearchField(QLineEdit):
    """The reader's search bar: Enter asks for the next match, Shift+Enter for the
    previous one, and Escape clears the search."""

    next_requested = Signal()
    previous_requested = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt name)
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self.previous_requested.emit()
            else:
                self.next_requested.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Escape and self.text():
            self.clear()
            event.accept()
            return
        super().keyPressEvent(event)


class ElidedTitle(QLabel):
    """A title that shortens with "…" when the header is narrow, instead of widening the
    window. The full title is in its tooltip and accessible name."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)

    @property
    def full_text(self) -> str:
        return self._full

    def set_title(self, title: str) -> None:
        self._full = title
        self.setAccessibleName(title)
        self.updateGeometry()
        self._elide()

    def sizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        hint = super().sizeHint()
        margins = self.contentsMargins()
        width = self.fontMetrics().horizontalAdvance(self._full) + margins.left()
        width += margins.right() + 4
        return QSize(min(width, TITLE_MAX_WIDTH), hint.height())

    def minimumSizeHint(self) -> QSize:  # noqa: N802 (Qt name)
        return QSize(TITLE_MIN_WIDTH, super().minimumSizeHint().height())

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt name)
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        room = max(self.contentsRect().width() - 4, 10)
        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, room)
        if shown != self.text():
            self.setText(shown)
        self.setToolTip(self._full if shown != self._full else "")


def _round_button(name: str, tip: str, *, colour: str | None = None) -> QToolButton:
    tokens = current_tokens()
    button = QToolButton()
    button.setProperty("role", "iconRound")
    button.setIcon(icon(name, colour or tokens.text))
    button.setIconSize(QSize(22, 22))
    button.setFixedSize(48, 48)
    button.setToolTip(tip)
    button.setAccessibleName(tip.split(" (")[0])
    return button


class ReaderScreen(QWidget):
    back_requested = Signal()
    import_requested = Signal(int)  # notebook id
    note_deleted = Signal(int)  # note id

    def __init__(
        self,
        repo: Repository,
        library_dir: Path,
        parent: QWidget | None = None,
        *,
        settings: QSettings | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("readerScreen")
        self._repo = repo
        self._library_dir = library_dir
        self._state = ReaderState(settings)
        self._notebook_id: int | None = None
        self._notebook_name = ""
        self._notes: list[Note] = []
        self._note: Note | None = None
        self._shown_id: int | None = None  # the note on the page, kept while it is read again
        self._forest: list[TreeNode] = []
        self._pages: PageImages | None = None
        self._pending_scroll = False
        tokens = current_tokens()

        # Header
        self.back_button = _round_button("back", "Back to Notebooks")
        self.back_button.clicked.connect(self._on_back)
        self.title_label = ElidedTitle()
        self.title_label.setProperty("role", "readerTitle")
        self.reading_pill = ReadingPill()
        self.search = SearchField()
        self.search.setObjectName("readerSearch")
        self.search.setAccessibleName("Find in this note")
        self.search.setPlaceholderText(SEARCH_PLACEHOLDER)
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(140)
        self.search.setMaximumWidth(460)
        self.search.addAction(
            icon("search", tokens.accent), QLineEdit.ActionPosition.LeadingPosition
        )
        self.search.textChanged.connect(self._on_search_changed)
        self.search.next_requested.connect(self.next_match)
        self.search.previous_requested.connect(self.previous_match)
        self.match_count = QLabel()
        self.match_count.setObjectName("matchCount")
        self.match_count.setProperty("role", "muted")
        self.match_count.setAccessibleName("Matches")
        self.match_count.hide()
        self.previous_button = _round_button("match_previous", "Previous match (Shift+Enter)")
        self.previous_button.clicked.connect(self.previous_match)
        self.next_button = _round_button("match_next", "Next match (Enter)")
        self.next_button.clicked.connect(self.next_match)
        collapse_keys = native_keys(COLLAPSE_ALL_KEYS[0])
        expand_keys = native_keys(EXPAND_ALL_KEYS[0])
        self.collapse_all_button = _round_button("collapse_all", f"Collapse all ({collapse_keys})")
        self.collapse_all_button.clicked.connect(self.collapse_all)
        self.expand_all_button = _round_button("expand_all", f"Expand all ({expand_keys})")
        self.expand_all_button.clicked.connect(self.expand_all)
        self.add_button = _round_button("plus", "Add a note: import a PDF", colour=tokens.on_accent)
        self.add_button.setProperty("role", "iconRoundPrimary")
        self.add_button.clicked.connect(self._on_add)
        self.delete_button = _round_button("delete", "Delete this note", colour=tokens.danger)
        self.delete_button.clicked.connect(self.delete_note)
        self.edit_button = _round_button("edit", EDIT_LATER_TEXT)
        self.edit_button.setEnabled(False)  # edit mode is task 4.1

        header = QHBoxLayout()
        header.setSpacing(8)
        header.addWidget(self.back_button)
        header.addSpacing(6)
        header.addWidget(self.title_label)
        header.addWidget(self.reading_pill, 0, Qt.AlignmentFlag.AlignVCenter)
        header.addSpacing(8)
        header.addWidget(self.search, 1)
        header.addWidget(self.match_count)
        header.addWidget(self.previous_button)
        header.addWidget(self.next_button)
        header.addSpacing(4)
        header.addWidget(self.collapse_all_button)
        header.addWidget(self.expand_all_button)
        header.addStretch()
        header.addWidget(self.add_button)
        header.addWidget(self.delete_button)
        header.addWidget(self.edit_button)

        # Body
        self.sidebar = ChapterSidebar()
        self.sidebar.set_open(self._state.sidebar_open())
        self.sidebar.open_changed.connect(self._state.set_sidebar_open)
        self.sidebar.note_requested.connect(self.open_note)
        self.sidebar.chapter_requested.connect(self.open_chapter)
        self.sidebar.note_moved.connect(self.move_note)
        self.note_view = NoteView()
        self.note_view.scroll_saver = self._save_scroll
        self.note_view.collapsed_changed.connect(self._on_collapsed_changed)
        self.note_view.page_requested.connect(self.open_page)
        self.note_view.top_chapter_changed.connect(self._on_top_chapter)
        self.empty_label = QLabel(NO_NOTES_TEXT)
        self.empty_label.setProperty("role", "muted")
        self.empty_label.setObjectName("readerEmpty")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        self.empty_label.setContentsMargins(36, 32, 36, 32)
        self._pages_stack = QStackedWidget()
        self._pages_stack.addWidget(self.note_view)
        self._pages_stack.addWidget(self.empty_label)
        panel = QFrame()
        panel.setObjectName("readerPanel")
        panel.setProperty("role", "panel")
        inner = QVBoxLayout(panel)
        inner.setContentsMargins(0, 6, 6, 6)
        inner.addWidget(self._pages_stack)
        body = QHBoxLayout()
        body.setSpacing(16)
        body.addWidget(self.sidebar)
        body.addWidget(panel, 1)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 14, 28, 24)
        layout.setSpacing(22)
        layout.addLayout(header)
        layout.addLayout(body, 1)

        self._shortcuts: list[QShortcut] = []
        self._bind(COLLAPSE_ALL_KEYS, self.collapse_all)
        self._bind(EXPAND_ALL_KEYS, self.expand_all)
        self._set_enabled(False)

    def _bind(self, keys: Sequence[str], slot: Callable[[], None]) -> None:
        """One shortcut holding every form of the keys. Windows reports Ctrl+Shift+[ as
        Ctrl+Shift+{, which matches two forms; Qt calls that ambiguous and runs nothing, so
        an ambiguous match runs the slot too: every form here means the same action."""
        shortcut = QShortcut(self)
        shortcut.setKeys([QKeySequence(text) for text in keys])
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(lambda s=slot: self._run_shortcut(s))
        shortcut.activatedAmbiguously.connect(lambda s=slot: self._run_shortcut(s))
        self._shortcuts.append(shortcut)

    def _run_shortcut(self, slot: Callable[[], None]) -> None:
        if not popup_open(self):
            slot()

    # What is open

    @property
    def repo(self) -> Repository:
        return self._repo

    @property
    def state(self) -> ReaderState:
        return self._state

    @property
    def notebook_id(self) -> int | None:
        return self._notebook_id

    @property
    def note(self) -> Note | None:
        return self._note

    @property
    def note_id(self) -> int | None:
        return self._note.id if self._note is not None else None

    @property
    def stats(self) -> ReadingStats:
        return self.reading_pill.stats

    def is_empty(self) -> bool:
        return self._pages_stack.currentWidget() is self.empty_label

    def show_notebook(self, notebook_id: int, note_id: int | None = None) -> bool:
        """Show the notebook, on ``note_id`` if it is one of its notes, else on its first
        note. False if the notebook no longer exists."""
        self.save_view_state()
        notebook = self._repo.get_notebook(notebook_id)
        if notebook is None:
            self._notebook_id = None
            return False
        self._notebook_id = notebook_id
        self._notes = self._repo.list_notes(notebook_id)
        self._notebook_name = notebook.name
        self.sidebar.set_notebook(notebook.name, [self._sidebar_note(n) for n in self._notes])
        target = next((n for n in self._notes if n.id == note_id), None)
        if target is None and self._notes:
            target = self._notes[0]
        self._close_pages()
        self._note = None
        if target is None:
            self._show_empty()
        else:
            self._open(target)
        return True

    def _sidebar_note(self, note: Note) -> SidebarNote:
        listed = [
            SidebarChapter(item.node.id, item.node.content)
            for item in chapters(self._repo.load_tree(note.id))
            if not same_title(item.node.content, note.title)
        ]
        return SidebarNote(note.id, note.title, listed)

    def _show_empty(self) -> None:
        self._forest = []
        self._shown_id = None
        self.note_view.set_note([], set(), text_size=self._state.text_size(), show_pages=False)
        self._pages_stack.setCurrentWidget(self.empty_label)
        self._set_title(self._notebook_name)
        self.reading_pill.set_stats(EMPTY_STATS)
        self.sidebar.set_current(None)
        self._set_enabled(False)

    def _set_enabled(self, has_note: bool) -> None:
        for widget in (
            self.search,
            self.reading_pill,
            self.delete_button,
            self.collapse_all_button,
            self.expand_all_button,
        ):
            widget.setEnabled(has_note)
        self.edit_button.setEnabled(False)  # task 4.1
        self._show_count()

    def _set_title(self, title: str) -> None:
        self.title_label.set_title(title)

    @Slot(int)
    def open_note(self, note_id: int) -> None:
        """Open one of the notebook's notes where it was left."""
        if self._note is not None and self._note.id == note_id:
            self.sidebar.set_current(note_id, self.note_view.top_chapter)
            return
        note = next((n for n in self._notes if n.id == note_id), None)
        if note is None:
            return
        self.save_view_state()
        self._close_pages()
        self._open(note)

    @Slot(int, int)
    def move_note(self, note_id: int, index: int) -> None:
        """Put a note at ``index`` in the notebook's order and show the new order. The
        open note and the page stay as they are."""
        if self._notebook_id is None or note_id not in {n.id for n in self._notes}:
            return
        self._notes = self._repo.move_note(note_id, index)
        self.sidebar.set_notebook(self._notebook_name, [self._sidebar_note(n) for n in self._notes])
        if self._note is not None:
            self.sidebar.set_current(self._note.id, self.note_view.top_chapter or None)

    @Slot(int, int)
    def open_chapter(self, note_id: int, node_id: int) -> None:
        self.open_note(note_id)
        if self._note is not None and self._note.id == note_id:
            self._pending_scroll = False
            if self.note_view.is_hidden(node_id):
                self.note_view.set_collapsed_ids(set())
            self.note_view.scroll_to_chapter(node_id)
            self._save_scroll()

    def _open(self, note: Note) -> None:
        # Reading the same note again (after Save) keeps the current match where it was.
        follow = self._current_match() if self._shown_id == note.id else None
        self._shown_id = note.id
        self._note = note
        self._forest = self._repo.load_tree(note.id)
        self.note_view.set_note(
            self._forest,
            self._state.collapsed(note.id),
            text_size=self._state.text_size(),
            show_pages=note.source_pdf is not None,
            image_path=lambda stored: library_path(self._library_dir, stored),
        )
        self._pages_stack.setCurrentWidget(self.note_view)
        self._set_title(note.title)
        self.reading_pill.set_stats(reading_stats(self._forest))
        self._set_enabled(True)
        self.sidebar.set_current(note.id)
        self._find(follow, jump=False)
        self._restore_scroll()

    def reload_note(self) -> None:
        """Read the open note again, after Save (task 4.1): the page, the sidebar and the
        reading time. Collapsed nodes and the scroll position stay."""
        if self._notebook_id is None:
            return
        note_id = self.note_id
        self.save_view_state()
        self._note = None  # so show_notebook opens it again
        self.show_notebook(self._notebook_id, note_id)

    # Search

    @property
    def query(self) -> str:
        return normalise_query(self.search.text())

    def _current_match(self) -> Match | None:
        index = self.note_view.current_match
        return self.note_view.matches[index] if index is not None else None

    @Slot(str)
    def _on_search_changed(self, _text: str) -> None:
        """Search again as the query changes. The current match moves on from where it
        was, or starts from the top of the page in view, and comes into view."""
        follow = self._current_match()
        if follow is None:
            top = self.note_view.row_at_top()
            follow = Match(top.node_id, 0, 0) if top is not None else None
        self._find(follow, jump=True)

    def _find(self, follow: Match | None, *, jump: bool) -> None:
        """Find the query in the open note. With ``follow``, the current match is the
        first at or after it; with ``jump``, it is also brought into view."""
        matches = find_matches(self._forest, self.query) if self._note is not None else []
        if not self.query:
            self.note_view.keep_peek()  # the search ended: what it opened stays open
        current = None
        if matches and follow is not None:
            order = reading_order(self._forest)
            current = match_at_or_after(matches, order, follow.node_id, follow.start)
        self.note_view.set_matches(matches, current)
        if jump and current is not None:
            self.note_view.show_match(current)
        self._show_count()

    def refresh_search(self) -> None:
        """Find again in the note as shown, keeping the current match where it was: for
        edits made on the page (task 4.1)."""
        self._find(self._current_match(), jump=False)

    @Slot()
    def next_match(self) -> None:
        self._step(forward=True)

    @Slot()
    def previous_match(self) -> None:
        self._step(forward=False)

    def _step(self, *, forward: bool) -> None:
        matches = self.note_view.matches
        if not matches or popup_open(self):
            return
        index = self.note_view.current_match
        if index is None:  # none chosen yet: from the top of the page in view
            top = self.note_view.row_at_top()
            node_id = top.node_id if top is not None else matches[0].node_id
            order = reading_order(self._forest)
            pick = match_at_or_after if forward else match_before
            index = pick(matches, order, node_id, 0)
        else:
            index = step(index, len(matches), forward)
        if index is not None:
            self.note_view.show_match(index)
        self._show_count()

    def _show_count(self) -> None:
        searching = bool(self.query) and self._note is not None
        count = len(self.note_view.matches) if searching else 0
        self.match_count.setVisible(searching)
        self.match_count.setText(
            count_text(count, self.note_view.current_match) if searching else ""
        )
        for button in (self.previous_button, self.next_button):
            button.setEnabled(count > 0)

    # Scroll position

    def _restore_scroll(self) -> None:
        self._pending_scroll = True
        if self.isVisible():
            self._apply_scroll()
        QTimer.singleShot(0, self._apply_scroll)  # again once the layout has settled

    @Slot()
    def _apply_scroll(self) -> None:
        note = self._note
        if note is None or not self._pending_scroll or not self.isVisible():
            return
        saved = self._state.scroll(note.id)
        if saved is None or not self.note_view.scroll_to(*saved):
            self._scroll_to_first_chapter()
        self.note_view.refresh_top_chapter()
        self._pending_scroll = False

    def _scroll_to_first_chapter(self) -> None:
        first = chapters(self._forest)
        if not first or not self.note_view.scroll_to_chapter(first[0].node.id):
            self.note_view.scroll_to_top()

    def _save_scroll(self) -> None:
        if self._note is None or self._pending_scroll:
            return
        position = self.note_view.scroll_position()
        if position is not None:
            self._state.set_scroll(self._note.id, *position)

    def save_view_state(self) -> None:
        """Keep the open note's scroll position now (also done while scrolling)."""
        if self._note is not None and not self._pending_scroll:
            self.note_view.flush_scroll()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (Qt name)
        super().showEvent(event)
        if self._pending_scroll:
            QTimer.singleShot(0, self._apply_scroll)

    # Collapse

    @Slot()
    def collapse_all(self) -> None:
        if self._note is not None:
            self.note_view.collapse_all()

    @Slot()
    def expand_all(self) -> None:
        if self._note is not None:
            self.note_view.expand_all()

    @Slot()
    def _on_collapsed_changed(self) -> None:
        if self._note is not None:
            self._state.set_collapsed(self._note.id, self.note_view.collapsed)

    @Slot(int)
    def _on_top_chapter(self, chapter_id: int) -> None:
        if self._note is not None:
            self.sidebar.set_current(self._note.id, chapter_id or None)

    # Page preview

    @Slot(int)
    def open_page(self, node_id: int) -> PagePreviewPopup | None:
        """Preview the page of the original PDF that ``node_id`` came from."""
        note = self._note
        row = self.note_view.row(node_id)
        if note is None or row is None or row.page is None or popup_open(self):
            return None
        if self._pages is None:
            pdf = library_path(self._library_dir, note.source_pdf) if note.source_pdf else None
            self._pages = PageImages(pdf)
        image = self._pages.image(row.page)
        popup = PagePreviewPopup(row.page, note.title, image, self._pages.scale)
        show_popup(self, popup)
        return popup

    def _close_pages(self) -> None:
        if self._pages is not None:
            self._pages.close()
            self._pages = None

    # Header actions

    @Slot()
    def _on_back(self) -> None:
        self.save_view_state()
        self.back_requested.emit()

    @Slot()
    def _on_add(self) -> None:
        if self._notebook_id is not None:
            self.save_view_state()
            self.import_requested.emit(self._notebook_id)

    @Slot()
    def delete_note(self) -> ConfirmPopup | None:
        """Ask, then delete the open note with its files. The next note opens, or the
        previous one if it was the last; with none left, the empty notebook shows."""
        note = self._note
        if note is None or self._notebook_id is None or popup_open(self):
            return None
        popup = ConfirmPopup("Delete note?", delete_note_message(note.title), "Delete note")

        def apply() -> None:
            ids = [n.id for n in self._notes]
            index = ids.index(note.id) if note.id in ids else 0
            rest = [i for i in ids if i != note.id]
            following = rest[min(index, len(rest) - 1)] if rest else None
            self._close_pages()
            self._note = None
            delete_note(self._repo, note.id, self._library_dir)
            self._state.forget_note(note.id)
            assert self._notebook_id is not None
            self.show_notebook(self._notebook_id, following)
            self.note_deleted.emit(note.id)

        popup.accepted.connect(apply)
        show_popup(self, popup)
        return popup

    def shutdown(self) -> None:
        """Keep the view state and let go of the PDF before the window closes."""
        self.save_view_state()
        self._close_pages()

"""The reader's sidebar: the notebook (a subject) at the top, then the title of each
note in it (a chapter or lecture), and nothing else: the chapter nodes inside a note are
not listed (jumping to them is for the branch viewer, see "Later" in TASKS.md). The open
note is highlighted. It collapses to a narrow strip holding only its toggle button.

Notes can be put in any order (an earlier chapter is often uploaded after a later one):
drag a note's title to where a line shows it will go, or press Alt+Up / Alt+Down on it.
``note_moved(note id, index)`` asks for the move; the reader stores it and shows the
notebook again.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import QMimeData, QPoint, QSize, Qt, Signal
from PySide6.QtGui import (
    QDrag,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QKeyEvent,
    QMouseEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens

SIDEBAR_WIDTH: Final = 264
COLLAPSED_WIDTH: Final = 64
HIDE_TEXT: Final = "Hide notes"
SHOW_TEXT: Final = "Show notes"
NOTE_MIME: Final = "application/x-notes-helper-note"
REORDER_HINT: Final = "Drag, or press Alt+Up / Alt+Down, to change the order"
AUTOSCROLL_MARGIN: Final = 28  # dragging this near the list's edge scrolls it


@dataclass(frozen=True)
class SidebarNote:
    note_id: int
    title: str


class _Entry(QLabel):
    """A clickable title, left-aligned, wrapping onto more lines when long: never cut off
    on either side. Enter or Space clicks it from the keyboard."""

    clicked = Signal()

    def __init__(self, text: str, role: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setProperty("role", role)
        self.setProperty("current", False)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        # Take the list's width and wrap inside it, whatever the title's length.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)  # for the :hover style
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(text)
        self._pressed = False

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt name)
        self._pressed = event.button() == Qt.MouseButton.LeftButton
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt name)
        inside = self.rect().contains(event.position().toPoint())
        if self._pressed and event.button() == Qt.MouseButton.LeftButton and inside:
            self._pressed = False
            self.clicked.emit()
        self._pressed = False
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt name)
        plain = not (event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier)
        if plain and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def set_current(self, current: bool) -> None:
        if self.property("current") == current:
            return
        self.setProperty("current", current)
        self.style().unpolish(self)
        self.style().polish(self)


class _NoteEntry(_Entry):
    """A note's title: click to open, drag or Alt+Up / Alt+Down to reorder."""

    def __init__(self, sidebar: ChapterSidebar, note_id: int, text: str) -> None:
        super().__init__(text, "sidebarNote")
        self.note_id = note_id
        self._sidebar = sidebar
        self._press: QPoint | None = None

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt name)
        if event.button() == Qt.MouseButton.LeftButton:
            self._press = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt name)
        press = self._press
        if press is not None and self._sidebar.can_reorder():
            moved = (event.position().toPoint() - press).manhattanLength()
            if moved >= QApplication.startDragDistance():
                self._press = None
                self._pressed = False  # a drag is not a click
                self._sidebar.start_drag(self)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802 (Qt name)
        self._press = None
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt name)
        alt = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if alt == Qt.KeyboardModifier.AltModifier and event.key() in (
            Qt.Key.Key_Up,
            Qt.Key.Key_Down,
        ):
            self._sidebar.move_by(self.note_id, -1 if event.key() == Qt.Key.Key_Up else 1)
            event.accept()
            return
        super().keyPressEvent(event)


class _NoteList(QWidget):
    """The list of entries; takes a dragged note and shows where it would land."""

    def __init__(self, sidebar: ChapterSidebar) -> None:
        super().__init__()
        self.setObjectName("sidebarList")
        self.setAcceptDrops(True)
        self._sidebar = sidebar
        self.indicator = QFrame(self)
        self.indicator.setObjectName("dropIndicator")
        self.indicator.setFixedHeight(3)
        self.indicator.hide()

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:  # noqa: N802 (Qt name)
        if self._sidebar.dragged_note(event.mimeData()) is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self._sidebar.show_drop_line(event.position().toPoint().y())

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:  # noqa: N802 (Qt name)
        if self._sidebar.dragged_note(event.mimeData()) is None:
            event.ignore()
            return
        event.acceptProposedAction()
        y = event.position().toPoint().y()
        self._sidebar.autoscroll(self.mapTo(self._sidebar.list_scroll.viewport(), QPoint(0, y)))
        self._sidebar.show_drop_line(y)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:  # noqa: N802 (Qt name)
        self.indicator.hide()

    def dropEvent(self, event: QDropEvent) -> None:  # noqa: N802 (Qt name)
        self.indicator.hide()
        note_id = self._sidebar.dragged_note(event.mimeData())
        if note_id is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self._sidebar.drop(note_id, event.position().toPoint().y())


class ChapterSidebar(QFrame):
    note_requested = Signal(int)  # note id
    open_changed = Signal(bool)
    note_moved = Signal(int, int)  # note id, its new index among the notes (from 0)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("chapterSidebar")
        self.setProperty("role", "panel")
        self._open = True
        self._notes: dict[int, _NoteEntry] = {}
        self._order: list[int] = []  # note ids, top to bottom
        self._refocus: int | None = None  # a note moved from the keyboard keeps the focus
        tokens = current_tokens()

        self.title_label = QLabel()
        self.title_label.setProperty("role", "sidebarTitle")
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.title_label.setWordWrap(True)  # a long subject name wraps, never widens
        self.toggle_button = QToolButton()
        self.toggle_button.setProperty("role", "sidebarToggle")
        self.toggle_button.setIconSize(QSize(20, 20))
        self.toggle_button.setFixedSize(36, 36)
        self.toggle_button.clicked.connect(lambda: self.set_open(not self._open, notify=True))
        self._icons = {
            True: icon("sidebar_close", tokens.text_muted),
            False: icon("sidebar_open", tokens.text_muted),
        }
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.title_label, 1)
        top.addWidget(self.toggle_button, 0, Qt.AlignmentFlag.AlignTop)

        self._list_host = _NoteList(self)
        self._list = QVBoxLayout(self._list_host)
        self._list.setContentsMargins(0, 0, 0, 0)
        self._list.setSpacing(6)  # room for the drop line between entries
        self._list.addStretch(1)
        self.list_scroll = QScrollArea()
        self.list_scroll.setWidgetResizable(True)
        self.list_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_scroll.setWidget(self._list_host)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 20, 14, 20)
        layout.setSpacing(16)
        layout.addLayout(top)
        layout.addWidget(self.list_scroll, 1)
        self._apply_open()

    @property
    def is_open(self) -> bool:
        return self._open

    def set_open(self, open_: bool, *, notify: bool = False) -> None:
        if open_ == self._open:
            return
        self._open = open_
        self._apply_open()
        if notify:
            self.open_changed.emit(open_)

    def _apply_open(self) -> None:
        self.title_label.setVisible(self._open)
        self.list_scroll.setVisible(self._open)
        self.setFixedWidth(SIDEBAR_WIDTH if self._open else COLLAPSED_WIDTH)
        text = HIDE_TEXT if self._open else SHOW_TEXT
        self.toggle_button.setIcon(self._icons[self._open])
        self.toggle_button.setToolTip(text)
        self.toggle_button.setAccessibleName(text)

    def set_notebook(self, name: str, notes: list[SidebarNote]) -> None:
        self.title_label.setText(name.upper())
        self.title_label.setToolTip(name)
        while self._list.count() > 1:
            item = self._list.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        self._notes = {}
        self._order = [note.note_id for note in notes]
        for index, note in enumerate(notes):
            entry = _NoteEntry(self, note.note_id, note.title)
            entry.setAccessibleName(f"Open {note.title}")
            if len(notes) > 1:
                entry.setToolTip(f"{note.title}\n{REORDER_HINT}")
                entry.setAccessibleDescription(REORDER_HINT)
            entry.clicked.connect(lambda _=False, n=note.note_id: self.note_requested.emit(n))
            self._list.insertWidget(index, entry)
            self._notes[note.note_id] = entry
        # Entries added to a shown list stay hidden until the event loop runs: show them and
        # lay them out now, so drop positions and the focus are right at once.
        if self._list_host.isVisible():
            for widget in self._notes.values():
                widget.show()
            self._list.activate()
        refocus, self._refocus = self._refocus, None
        if refocus in self._notes:
            self._notes[refocus].setFocus(Qt.FocusReason.OtherFocusReason)

    # Reordering

    def note_order(self) -> list[int]:
        return list(self._order)

    def can_reorder(self) -> bool:
        return len(self._order) > 1

    def move_by(self, note_id: int, step: int) -> None:
        """Move a note up (``step`` -1) or down (+1) one place, from the keyboard."""
        if note_id not in self._order:
            return
        index = self._order.index(note_id)
        target = min(max(index + step, 0), len(self._order) - 1)
        if target != index:
            self._refocus = note_id
            self.note_moved.emit(note_id, target)

    def start_drag(self, entry: _NoteEntry) -> None:
        mime = QMimeData()
        mime.setData(NOTE_MIME, str(entry.note_id).encode())
        drag = QDrag(entry)
        drag.setMimeData(mime)
        drag.setPixmap(entry.grab())
        drag.setHotSpot(QPoint(24, entry.height() // 2))
        drag.exec(Qt.DropAction.MoveAction)
        self._list_host.indicator.hide()

    def dragged_note(self, mime: QMimeData) -> int | None:
        """The note being dragged, if it is one of this notebook's."""
        if not mime.hasFormat(NOTE_MIME):
            return None
        try:
            note_id = int(bytes(mime.data(NOTE_MIME).data()).decode())
        except ValueError:
            return None
        return note_id if note_id in self._notes else None

    def _group_top(self, slot: int) -> int:
        """Where note ``slot`` begins in the list (its title's top); just below the last
        note for ``slot`` == the number of notes."""
        if slot < len(self._order):
            return self._notes[self._order[slot]].y()
        bottom = self._notes[self._order[-1]].geometry().bottom()
        return bottom + self._list.spacing() + 1

    def drop_slot(self, y: int) -> int:
        """Before which note (0 to the number of notes) a drop at ``y`` would go: above
        the middle of a note means before it."""
        for slot in range(len(self._order)):
            middle = (self._group_top(slot) + self._group_top(slot + 1)) / 2
            if y < middle:
                return slot
        return len(self._order)

    def drop_index(self, note_id: int, y: int) -> int:
        """The index the note would get, dropped at ``y``."""
        slot = self.drop_slot(y)
        current = self._order.index(note_id)
        return slot - 1 if slot > current else slot

    def show_drop_line(self, y: int) -> None:
        slot = self.drop_slot(y)
        gap = self._list.spacing()
        top = self._group_top(slot) - (gap + 3) // 2
        line = self._list_host.indicator
        line.setGeometry(4, max(top, 0), self._list_host.width() - 8, 3)
        line.show()
        line.raise_()

    def drop(self, note_id: int, y: int) -> None:
        index = self.drop_index(note_id, y)
        if index != self._order.index(note_id):
            self.note_moved.emit(note_id, index)

    def autoscroll(self, point: QPoint) -> None:
        """Scroll the list while a drag hovers near its top or bottom edge."""
        bar = self.list_scroll.verticalScrollBar()
        height = self.list_scroll.viewport().height()
        if point.y() < AUTOSCROLL_MARGIN:
            bar.setValue(bar.value() - 12)
        elif point.y() > height - AUTOSCROLL_MARGIN:
            bar.setValue(bar.value() + 12)

    def note_entries(self) -> dict[int, _NoteEntry]:
        return dict(self._notes)

    def entry_texts(self) -> list[str]:
        texts = []
        for index in range(self._list.count()):
            item = self._list.itemAt(index)
            widget = item.widget() if item is not None else None
            if isinstance(widget, _Entry):
                texts.append(widget.text())
        return texts

    def set_current(self, note_id: int | None) -> None:
        """Highlight the open note (none for None)."""
        for nid, note_entry in self._notes.items():
            note_entry.set_current(nid == note_id)
        current = self._notes.get(note_id) if note_id is not None else None
        if current is not None:
            self.list_scroll.ensureWidgetVisible(current, 0, 24)

    def current_entry(self) -> _Entry | None:
        for entry in self._notes.values():
            if entry.property("current"):
                return entry
        return None

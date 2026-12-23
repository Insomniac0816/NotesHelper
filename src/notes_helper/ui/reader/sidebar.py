"""The reader's sidebar: the notebook (a subject) at the top, then the title of each
note in it (a chapter or lecture). Under the open note's title, its chapters and headings
fold out as a tree while its outline is on (task 6.3, ``set_outline``). The open note is
highlighted. At the top right, "+" adds a note (task 8.27; the reader gives it its menu). The
sidebar collapses to a narrow strip holding only its toggle button and, under it, "+".

Notes can be put in any order (an earlier chapter is often uploaded after a later one):
drag a note's title to where a line shows it will go, or press Alt+Up / Alt+Down on it.
``note_moved(note id, index)`` asks for the move; the reader stores it and shows the
notebook again.

Each note has a ⋮ menu (a right-click opens it too): Rename (``rename_requested``),
Export... (``export_requested``: Markdown or PDF), Outline (``outline_requested``: a toggle, ticked
on the open note while its outline is on, see ``set_outline_open``) and Delete note
(``delete_requested``). While a note is edited, its title is a field
(``set_renaming``); what is typed there is sent as ``note_renamed(note id, title)`` on
Enter or on leaving the field, and Enter or Escape send ``rename_done``.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Final

from PySide6.QtCore import QEvent, QMimeData, QObject, QPoint, QSize, Qt, Signal
from PySide6.QtGui import (
    QContextMenuEvent,
    QDrag,
    QDragEnterEvent,
    QDragLeaveEvent,
    QDragMoveEvent,
    QDropEvent,
    QEnterEvent,
    QFocusEvent,
    QKeyEvent,
    QMouseEvent,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.ui.more_menu import MenuAction, MoreMenu
from notes_helper.ui.reader.sidebar_outline import SidebarOutline
from notes_helper.ui.themed import set_icon

SIDEBAR_WIDTH: Final = 264
COLLAPSED_WIDTH: Final = 64
HIDE_TEXT: Final = "Hide notes"
SHOW_TEXT: Final = "Show notes"
ADD_TIP: Final = "Add a note: write one or import a PDF"
NOTE_MIME: Final = "application/x-notes-helper-note"
REORDER_HINT: Final = "Drag, or press Alt+Up / Alt+Down, to change the order"
AUTOSCROLL_MARGIN: Final = 28  # dragging this near the list's edge scrolls it
MENU_BUTTON_SIZE: Final = 28
RENAME_NOTE: Final = "rename"
DELETE_NOTE: Final = "delete"
EXPORT_NOTE: Final = "export"
OUTLINE_NOTE: Final = "outline"
OUTLINE_TEXT: Final = "Outline"
NOTE_ACTIONS: Final = (
    MenuAction(RENAME_NOTE, "rename", "Rename"),
    MenuAction(EXPORT_NOTE, "export", "Export..."),
    MenuAction(OUTLINE_NOTE, "outline", OUTLINE_TEXT, checked=False),
    MenuAction(DELETE_NOTE, "delete", "Delete note", danger=True),
)


def note_actions(outline_shown: bool) -> tuple[MenuAction, ...]:
    """A note's ⋮ menu, Outline ticked if ``outline_shown`` (the open note, its outline
    on show)."""
    return tuple(
        replace(a, checked=outline_shown) if a.key == OUTLINE_NOTE else a for a in NOTE_ACTIONS
    )


@dataclass(frozen=True)
class SidebarNote:
    note_id: int
    title: str


class RenameField(QTextEdit):
    """The open note's title while editing, in its sidebar entry: plain text that wraps
    like the entry, never a new line. Enter or leaving the field commits it
    (``committed``); Escape puts back the title it had. Enter and Escape also say the
    student is done (``done``)."""

    committed = Signal(str)
    done = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("sidebarRename")
        self.setAccessibleName("Note title")
        self.setAcceptRichText(False)
        self.setTabChangesFocus(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setLineWrapMode(QTextEdit.LineWrapMode.WidgetWidth)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.document().setDocumentMargin(0)
        self.document().contentsChanged.connect(self._fit)
        self._title = ""

    @property
    def title(self) -> str:
        return self._title

    def text(self) -> str:
        return self.toPlainText()

    def set_title(self, title: str) -> None:
        self._title = title
        if self.toPlainText() != title:
            self.setPlainText(title)
        self._fit()

    def revert(self) -> None:
        self.setPlainText(self._title)

    def commit(self) -> None:
        if self.toPlainText() != self._title:
            self.committed.emit(self.toPlainText())

    def _fit(self) -> None:
        """As tall as the wrapped title, so the entry grows instead of scrolling."""
        self.document().setTextWidth(max(self.viewport().width(), 1))
        height = self.document().size().height()
        margins = self.contentsMargins()
        self.setFixedHeight(max(int(height) + margins.top() + margins.bottom() + 2, 24))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    def insertFromMimeData(self, source: QMimeData) -> None:
        """Pasted lines join into one title."""
        text = " ".join(part.strip() for part in source.text().splitlines() if part.strip())
        self.textCursor().insertText(text)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.commit()
            self.done.emit()
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.revert()
            self.done.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.commit()


class _NoteEntry(QFrame):
    """A note's title, left-aligned and wrapping onto more lines when long (never cut
    off), with a ⋮ menu (Rename, Delete note) at its right. Click, Enter or Space opens the
    note; drag it, or press Alt+Up / Alt+Down, to reorder. The menu button shows on the
    open note, and on any entry under the mouse or with the focus; the Menu key or
    Shift+F10 opens the menu and F2 asks to rename. While the note is edited, a
    ``RenameField`` takes the title's place."""

    clicked = Signal()

    def __init__(self, sidebar: ChapterSidebar, note_id: int, text: str) -> None:
        super().__init__()
        self.note_id = note_id
        self._sidebar = sidebar
        self._press: QPoint | None = None
        self._pressed = False
        self._hovered = False
        self._menu: MoreMenu | None = None
        self.field: RenameField | None = None
        self.setProperty("role", "sidebarNote")
        self.setProperty("current", False)
        # Take the list's width and wrap inside it, whatever the title's length.
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)  # for the :hover style
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self.label = QLabel(text)
        self.label.setProperty("role", "sidebarNoteText")
        self.label.setProperty("current", False)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        self.label.setWordWrap(True)
        self.label.setIndent(0)  # in line with the title field that takes its place
        self.label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.menu_button = QToolButton()
        self.menu_button.setProperty("role", "sidebarMenu")
        self.menu_button.setProperty("open", False)
        set_icon(self.menu_button, "more", "text_muted")
        self.menu_button.setIconSize(QSize(18, 18))
        self.menu_button.setFixedSize(MENU_BUTTON_SIZE, MENU_BUTTON_SIZE)
        self.menu_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.menu_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.menu_button.clicked.connect(lambda: self.open_menu())
        self.menu_button.installEventFilter(self)
        policy = self.menu_button.sizePolicy()
        policy.setRetainSizeWhenHidden(True)  # the title wraps the same, shown or not
        self.menu_button.setSizePolicy(policy)

        self._row = QHBoxLayout(self)
        self._row.setContentsMargins(14, 7, 4, 7)
        self._row.setSpacing(4)
        self._row.addWidget(self.label, 1, Qt.AlignmentFlag.AlignVCenter)
        self._row.addWidget(self.menu_button, 0, Qt.AlignmentFlag.AlignTop)
        self.set_title(text)
        self._show_menu_button()

    # The title

    def text(self) -> str:
        return self.label.text()

    def set_title(self, title: str) -> None:
        self.label.setText(title)
        self.setToolTip(title)
        self.setAccessibleName(f"Open {title}")
        self.menu_button.setToolTip(f"More for {title}")
        self.menu_button.setAccessibleName(f"More for {title}")
        field = self.field
        # A title changed elsewhere (the page, Undo) shows in the field, unless it is the
        # one being typed there.
        if field is not None and (not field.hasFocus() or field.text() == field.title):
            field.set_title(title)

    def set_renaming(self, renaming: bool) -> None:
        """Show the title as a field (the note is being edited) or as text."""
        if renaming == (self.field is not None):
            return
        if renaming:
            field = RenameField()
            field.set_title(self.label.text())
            field.committed.connect(
                lambda title: self._sidebar.note_renamed.emit(self.note_id, title)
            )
            field.done.connect(self._sidebar.rename_done)
            self._row.replaceWidget(self.label, field)
            self.label.hide()
            field.show()
            self.field = field
        else:
            old, self.field = self.field, None
            if old is not None:
                self._row.replaceWidget(old, self.label)
                old.hide()
                old.deleteLater()
            self.label.show()
        self.setCursor(
            Qt.CursorShape.ArrowCursor if renaming else Qt.CursorShape.PointingHandCursor
        )

    def set_current(self, current: bool) -> None:
        if self.property("current") == current:
            return
        for widget in (self, self.label):
            widget.setProperty("current", current)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
        self._show_menu_button()

    # The menu

    @property
    def menu(self) -> MoreMenu | None:
        """The menu, while it is open."""
        return self._menu

    def open_menu(self, at: QPoint | None = None) -> MoreMenu | None:
        """Open the menu at global point ``at`` (a right-click), else under the button."""
        if self._menu is not None:
            return self._menu
        shown = self._sidebar.outline_open and bool(self.property("current"))
        menu = MoreMenu(note_actions(shown), self)
        menu.chosen.connect(self._on_chosen)
        menu.closed.connect(self._on_menu_closed)
        self._menu = menu
        self._set_menu_open(True)
        if at is None:
            at = self.menu_button.mapToGlobal(QPoint(0, self.menu_button.height() + 6))
        menu.popup_at(at)
        return menu

    def _on_chosen(self, action: str) -> None:
        if action == RENAME_NOTE:
            self._sidebar.rename_requested.emit(self.note_id)
        elif action == EXPORT_NOTE:
            self._sidebar.export_requested.emit(self.note_id)
        elif action == OUTLINE_NOTE:
            self._sidebar.outline_requested.emit(self.note_id)
        elif action == DELETE_NOTE:
            self._sidebar.delete_requested.emit(self.note_id)

    def _on_menu_closed(self) -> None:
        self._menu = None
        self._set_menu_open(False)

    def _set_menu_open(self, is_open: bool) -> None:
        self.menu_button.setProperty("open", is_open)
        self.menu_button.style().unpolish(self.menu_button)
        self.menu_button.style().polish(self.menu_button)
        self._show_menu_button()

    def _show_menu_button(self) -> None:
        shown = (
            self._hovered
            or self.hasFocus()
            or self.menu_button.hasFocus()
            or bool(self.property("current"))
            or self._menu is not None
        )
        self.menu_button.setVisible(shown)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.menu_button and event.type() in (
            QEvent.Type.FocusIn,
            QEvent.Type.FocusOut,
        ):
            self._show_menu_button()
        return super().eventFilter(watched, event)

    def enterEvent(self, event: QEnterEvent) -> None:
        self._hovered = True
        self._show_menu_button()
        super().enterEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hovered = False
        self._show_menu_button()
        super().leaveEvent(event)

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self._show_menu_button()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self._show_menu_button()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        mouse = event.reason() == QContextMenuEvent.Reason.Mouse
        self.open_menu(event.globalPos() if mouse else None)  # a right-click: at the pointer
        event.accept()

    # Click, drag and keys

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._pressed = event.button() == Qt.MouseButton.LeftButton
        self._press = event.position().toPoint() if self._pressed else None
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        press = self._press
        if press is not None and self._sidebar.can_reorder():
            moved = (event.position().toPoint() - press).manhattanLength()
            if moved >= QApplication.startDragDistance():
                self._press = None
                self._pressed = False  # a drag is not a click
                self._sidebar.start_drag(self)
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        self._press = None
        inside = self.rect().contains(event.position().toPoint())
        if self._pressed and event.button() == Qt.MouseButton.LeftButton and inside:
            self._pressed = False
            self.clicked.emit()
        self._pressed = False
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        modifiers = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        key = event.key()
        if modifiers == Qt.KeyboardModifier.AltModifier and key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self._sidebar.move_by(self.note_id, -1 if key == Qt.Key.Key_Up else 1)
        elif key == Qt.Key.Key_Menu or (
            key == Qt.Key.Key_F10 and modifiers == Qt.KeyboardModifier.ShiftModifier
        ):
            self.open_menu()
        elif modifiers:
            super().keyPressEvent(event)
            return
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
        elif key == Qt.Key.Key_F2:
            self._sidebar.rename_requested.emit(self.note_id)
        else:
            super().keyPressEvent(event)
            return
        event.accept()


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

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._sidebar.dragged_note(event.mimeData()) is None:
            event.ignore()
            return
        event.acceptProposedAction()
        self._sidebar.show_drop_line(event.position().toPoint().y())

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if self._sidebar.dragged_note(event.mimeData()) is None:
            event.ignore()
            return
        event.acceptProposedAction()
        y = event.position().toPoint().y()
        self._sidebar.autoscroll(self.mapTo(self._sidebar.list_scroll.viewport(), QPoint(0, y)))
        self._sidebar.show_drop_line(y)

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        self.indicator.hide()

    def dropEvent(self, event: QDropEvent) -> None:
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
    rename_requested = Signal(int)  # note id: its menu's Rename, or F2 on it
    delete_requested = Signal(int)  # note id: its menu's Delete note
    export_requested = Signal(int)  # note id: its menu's Export...
    outline_requested = Signal(int)  # note id: its menu's Outline toggle
    note_renamed = Signal(int, str)  # note id, the title typed in its field
    rename_done = Signal()  # Enter or Escape in the title field

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("chapterSidebar")
        self.setProperty("role", "panel")
        self._open = True
        self._notes: dict[int, _NoteEntry] = {}
        self._order: list[int] = []  # note ids, top to bottom
        self._refocus: int | None = None  # a note moved from the keyboard keeps the focus
        self._renaming: int | None = None  # the note whose title is a field
        self.outline_open = False  # the open note's outline folds out under its title
        self._outline: SidebarOutline | None = None

        self.title_label = QLabel()
        self.title_label.setProperty("role", "sidebarTitle")
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.title_label.setWordWrap(True)  # a long subject name wraps, never widens
        self.toggle_button = QToolButton()
        self.toggle_button.setProperty("role", "sidebarToggle")
        self.toggle_button.setIconSize(QSize(20, 20))
        self.toggle_button.setFixedSize(36, 36)
        self.toggle_button.clicked.connect(lambda: self.set_open(not self._open, notify=True))
        self.add_button = QToolButton()
        self.add_button.setProperty("role", "sidebarAdd")
        set_icon(self.add_button, "plus", "on_accent")
        self.add_button.setIconSize(QSize(20, 20))
        self.add_button.setFixedSize(36, 36)
        self.add_button.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.add_button.setToolTip(ADD_TIP)
        self.add_button.setAccessibleName(ADD_TIP)
        self._top = QGridLayout()
        self._top.setContentsMargins(0, 0, 0, 0)
        self._top.setSpacing(8)
        self._top.setColumnStretch(0, 1)
        self._top.addWidget(self.title_label, 0, 0)
        self._top.addWidget(self.add_button, 0, 1, Qt.AlignmentFlag.AlignTop)
        self._top.addWidget(self.toggle_button, 0, 2, Qt.AlignmentFlag.AlignTop)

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
        layout.addLayout(self._top)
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
        # "+" beside the toggle, or under it on the narrow strip.
        self._top.removeWidget(self.add_button)
        at = (0, 1) if self._open else (1, 2)
        self._top.addWidget(self.add_button, *at, Qt.AlignmentFlag.AlignTop)
        text = HIDE_TEXT if self._open else SHOW_TEXT
        set_icon(
            self.toggle_button, "sidebar_close" if self._open else "sidebar_open", "text_muted"
        )
        self.toggle_button.setToolTip(text)
        self.toggle_button.setAccessibleName(text)

    def set_notebook_name(self, name: str) -> None:
        self.title_label.setText(name.upper())
        self.title_label.setToolTip(name)

    def set_notebook(self, name: str, notes: list[SidebarNote]) -> None:
        self.set_notebook_name(name)
        if [note.note_id for note in notes] == self._order and self._notes:
            # The same notes in the same order: change the titles in place, so a title
            # field being typed in, and the focus, stay where they are.
            for note in notes:
                self._notes[note.note_id].set_title(note.title)
            self._set_reorder_hints()
            return
        if self._outline is not None:
            self._list.removeWidget(self._outline)  # kept: only the entries go
        while self._list.count() > 1:
            item = self._list.takeAt(0)
            widget = item.widget() if item is not None else None
            if widget is not None:
                widget.deleteLater()
        self._notes = {}
        self._order = [note.note_id for note in notes]
        for index, note in enumerate(notes):
            entry = _NoteEntry(self, note.note_id, note.title)
            entry.set_renaming(note.note_id == self._renaming)
            entry.clicked.connect(lambda _=False, n=note.note_id: self.note_requested.emit(n))
            self._list.insertWidget(index, entry)
            self._notes[note.note_id] = entry
        self._set_reorder_hints()
        # Entries added to a shown list stay hidden until the event loop runs: show them and
        # lay them out now, so drop positions and the focus are right at once.
        if self._list_host.isVisible():
            for widget in self._notes.values():
                widget.show()
            self._list.activate()
        self._place_outline()
        refocus, self._refocus = self._refocus, None
        if refocus in self._notes:
            self._notes[refocus].setFocus(Qt.FocusReason.OtherFocusReason)

    def _set_reorder_hints(self) -> None:
        hint = REORDER_HINT if len(self._notes) > 1 else ""
        for entry in self._notes.values():
            entry.setToolTip(f"{entry.text()}\n{hint}" if hint else entry.text())
            entry.setAccessibleDescription(hint)

    # Renaming (in edit mode)

    def set_renaming(self, note_id: int | None) -> None:
        """Show ``note_id``'s title as a field (None: no field)."""
        self._renaming = note_id
        for nid, entry in self._notes.items():
            entry.set_renaming(nid == note_id)

    def rename_field(self) -> RenameField | None:
        entry = self._notes.get(self._renaming) if self._renaming is not None else None
        return entry.field if entry is not None else None

    def focus_rename(self) -> bool:
        """Put the cursor in the title field, all of it selected, opening the sidebar if
        it is collapsed. False if no title is a field."""
        field = self.rename_field()
        if field is None:
            return False
        self.set_open(True, notify=True)
        field.setFocus(Qt.FocusReason.OtherFocusReason)
        field.selectAll()
        self.list_scroll.ensureWidgetVisible(field, 0, 24)
        return True

    def commit_rename(self) -> None:
        """Send what is typed in the title field, if it has the focus (before Save)."""
        field = self.rename_field()
        if field is not None and field.hasFocus():
            field.commit()

    # Reordering

    def note_order(self) -> list[int]:
        return list(self._order)

    def can_reorder(self) -> bool:
        return len(self._order) > 1

    def move_by(self, note_id: int, step: int) -> None:
        """Move a note up (``step`` -1) or down (+1) one place, from the keyboard."""
        if note_id not in self._order:
            return
        self.commit_rename()  # what is typed in the title is kept, not lost in the move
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
            self.commit_rename()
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
            if isinstance(widget, _NoteEntry):
                texts.append(widget.text())
        return texts

    def set_current(self, note_id: int | None) -> None:
        """Highlight the open note (none for None)."""
        for nid, note_entry in self._notes.items():
            note_entry.set_current(nid == note_id)
        self._place_outline()
        current = self._notes.get(note_id) if note_id is not None else None
        if current is not None:
            self.list_scroll.ensureWidgetVisible(current, 0, 24)

    # The outline (task 6.3)

    def set_outline(self, outline: SidebarOutline) -> None:
        """The widget that folds out under the open note's title while its outline is on."""
        self._outline = outline
        outline.setParent(self._list_host)
        outline.hide()
        self._place_outline()

    def set_outline_open(self, open_: bool) -> None:
        self.outline_open = open_
        self._place_outline()

    def outline_shown(self) -> bool:
        """The outline is on show: on, a note open and the sidebar expanded."""
        return self._outline is not None and self._outline.isVisibleTo(self)

    def _place_outline(self) -> None:
        outline = self._outline
        if outline is None:
            return
        self._list.removeWidget(outline)
        current = self.current_entry()
        shown = self.outline_open and current is not None
        if current is not None and shown:
            self._list.insertWidget(self._list.indexOf(current) + 1, outline)
            # Tab goes from the note's title into its outline, then on to the next note.
            QWidget.setTabOrder(current.menu_button, outline.tree)
            index = self._order.index(current.note_id)
            if index + 1 < len(self._order):
                QWidget.setTabOrder(outline.tree, self._notes[self._order[index + 1]])
        outline.setVisible(shown)
        if self._list_host.isVisible():
            self._list.activate()  # laid out now, so positions are right at once

    def current_entry(self) -> _NoteEntry | None:
        for entry in self._notes.values():
            if entry.property("current"):
                return entry
        return None

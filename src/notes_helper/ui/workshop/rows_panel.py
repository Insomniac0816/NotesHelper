"""Add from notes (task 8.11): the panel beside a board that lists the rows of the notebook's
notes, to place on it.

A list picks the note, or the search field looks through every note of the notebook. Rows are
ticked (a click on the box, or Space) and placed together with the button; Enter or a
double-click places the row it is on, or the ticked ones. A row can also be dragged onto the
board. A row that is on the board already says so and cannot be placed twice. The panel only
asks (``place_requested``): it stays open until it is closed.
"""

from __future__ import annotations

from collections.abc import Collection, Iterator, Sequence
from typing import Final, override

from PySide6.QtCore import QMimeData, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QBrush, QColor, QFont, QKeyEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.board import card_name
from notes_helper.core.model import Node, NodeType, Note, TreeNode
from notes_helper.db.repository import Repository
from notes_helper.ui.dropdown import Dropdown
from notes_helper.ui.reader.note_nav import NavButton
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import search_field_icons, set_icon, theme_signal
from notes_helper.ui.workshop.canvas import rows_mime

TITLE: Final = "Add from notes"
PANEL_WIDTH: Final = 364
SEARCH_TEXT: Final = "Search this notebook's rows"
ON_BOARD: Final = "On board"
EDITING_TEXT: Final = "This note is still being edited. Rows you just typed show here after \u2713."
NO_NOTES: Final = "This notebook has no notes yet."
NOTHING_FOUND: Final = "No row has these words."
NO_ROWS: Final = "This note is empty."
SEARCH_MS: Final = 150
MOST_FOUND: Final = 200
ID: Final = Qt.ItemDataRole.UserRole
_HEADINGS: Final = (NodeType.CHAPTER, NodeType.HEADING, NodeType.BLOCK)


class RowsTree(QTreeWidget):
    """The rows. Its drags hold the ticked rows if the one dragged is ticked, else that one."""

    place_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("boardRows")
        self.setAccessibleName("Rows to place")
        self.setColumnCount(2)
        self.setHeaderHidden(True)
        self.header().setStretchLastSection(False)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.header().setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setIndentation(18)
        self.setExpandsOnDoubleClick(False)
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)

    def walk(self) -> Iterator[QTreeWidgetItem]:
        """Every item, in reading order."""
        stack = [self.topLevelItem(i) for i in reversed(range(self.topLevelItemCount()))]
        while stack:
            item = stack.pop()
            if item is not None:
                yield item
                stack.extend(item.child(i) for i in reversed(range(item.childCount())))

    @override
    def mimeData(self, items: Sequence[QTreeWidgetItem]) -> QMimeData:
        dragged = [item.data(0, ID) for item in items if can_place(item)]
        ticked = [i.data(0, ID) for i in self.walk() if is_ticked(i)]
        return rows_mime(ticked if dragged and dragged[0] in ticked else dragged)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not event.modifiers():
            event.accept()
            self.place_requested.emit()
            return
        super().keyPressEvent(event)


def can_place(item: QTreeWidgetItem) -> bool:
    return bool(item.flags() & Qt.ItemFlag.ItemIsUserCheckable)


def is_ticked(item: QTreeWidgetItem) -> bool:
    return can_place(item) and item.checkState(0) is Qt.CheckState.Checked


class RowsPanel(QFrame):
    closed = Signal()
    place_requested = Signal(object)  # row ids, in the order to place them

    def __init__(self, repo: Repository, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("boardPanel")
        self.setProperty("role", "panel")
        self.setFixedWidth(PANEL_WIDTH)
        self._repo = repo
        self._notebook_id: int | None = None
        self._notes: list[Note] = []
        self._note_id: int | None = None
        self._on_board: set[int] = set()
        self._editing_note: int | None = None
        self._ticked: list[int] = []  # in the order they were ticked, over every note

        title = QLabel(TITLE)
        title.setObjectName("helpPanelTitle")
        self.close_button = QToolButton()
        self.close_button.setProperty("role", "iconSmall")
        self.close_button.setFixedSize(32, 32)
        self.close_button.setToolTip("Close the panel")
        self.close_button.setAccessibleName("Close the panel")
        set_icon(self.close_button, "close", "text", 18)
        self.close_button.clicked.connect(self.closed)
        top = QHBoxLayout()
        top.addWidget(title, 1)
        top.addWidget(self.close_button)

        self.note_box = Dropdown()
        self.note_box.setObjectName("settingCombo")
        self.note_box.setAccessibleName("Note")
        self.note_box.setMinimumContentsLength(10)
        self.note_box.setSizeAdjustPolicy(
            Dropdown.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.note_box.currentIndexChanged.connect(self._on_note)
        self.search = QLineEdit()
        self.search.setObjectName("graphSearch")
        self.search.setPlaceholderText(SEARCH_TEXT)
        self.search.setAccessibleName(SEARCH_TEXT)
        self.search.setClearButtonEnabled(True)
        self.search.setFixedHeight(44)
        search_field_icons(self.search, SEARCH_TEXT)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(SEARCH_MS)
        self._search_timer.timeout.connect(self._fill)
        self.search.textChanged.connect(lambda: self._search_timer.start())
        self.search.returnPressed.connect(self._to_rows)

        self.tree = RowsTree()
        self.tree.itemChanged.connect(self._on_item)
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        self.tree.place_requested.connect(self.place)
        self.none_label = QLabel()
        self.none_label.setProperty("role", "muted")
        self.none_label.setWordWrap(True)
        self.none_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.editing_label = QLabel(EDITING_TEXT)
        self.editing_label.setObjectName("boardEditingNote")
        self.editing_label.setWordWrap(True)
        self.count_label = QLabel()
        self.count_label.setProperty("role", "muted")
        self.place_button = NavButton()
        self.place_button.setProperty("role", "primary")
        self.place_button.clicked.connect(self.place)
        bottom = QHBoxLayout()
        bottom.addWidget(self.count_label, 1)
        bottom.addWidget(self.place_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 14, 16)
        layout.setSpacing(10)
        layout.addLayout(top)
        layout.addWidget(self.note_box)
        layout.addWidget(self.search)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.none_label, 1)
        layout.addWidget(self.editing_label)
        layout.addLayout(bottom)
        theme_signal().changed.connect(self._fill)
        self._show_count()

    # What is shown

    def open(
        self, notebook_id: int, note_id: int | None, on_board: Collection[int], editing: int | None
    ) -> None:
        """List the notebook's notes, on ``note_id`` or the one shown last or else the first.
        ``on_board``: the rows placed already; ``editing``: a note with an edit still open."""
        self._notes = self._repo.list_notes(notebook_id)
        ids = [note.id for note in self._notes]
        if notebook_id != self._notebook_id:
            self._notebook_id, self._note_id = notebook_id, None
        wanted = next((i for i in (self._note_id, note_id) if i in ids), None)
        self._note_id = wanted if wanted is not None else (ids[0] if ids else None)
        self._on_board, self._editing_note, self._ticked = set(on_board), editing, []
        self.note_box.blockSignals(True)
        self.note_box.clear()
        for note in self._notes:
            self.note_box.addItem(note.title, note.id)
        if self._note_id is not None:
            self.note_box.setCurrentIndex(ids.index(self._note_id))
        self.note_box.blockSignals(False)
        self.note_box.setVisible(bool(ids))
        self.search.setVisible(bool(ids))
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._fill()

    def set_on_board(self, on_board: Collection[int]) -> None:
        """The board changed: other rows are on it now."""
        if set(on_board) != self._on_board:
            self._on_board = set(on_board)
            self._ticked = [i for i in self._ticked if i not in self._on_board]
            self._fill()

    @property
    def ticked(self) -> list[int]:
        return list(self._ticked)

    @Slot(int)
    def _on_note(self, _index: int) -> None:
        self._note_id = self.note_box.currentData()
        if self.search.text():
            self.search.clear()  # fills the list
        else:
            self._fill()

    @Slot()
    def _fill(self) -> None:
        self._search_timer.stop()
        query = self.search.text().strip()
        current = self.tree.currentItem()
        kept = current.data(0, ID) if current is not None else None
        scrolled = self.tree.verticalScrollBar().value()
        self.tree.blockSignals(True)
        self.tree.clear()
        if query:
            titles = {note.id: note.title for note in self._notes}
            found = [n for n in self._repo.search(query) if n.note_id in titles][:MOST_FOUND]
            for node in found:
                item = self._item(node)
                self.tree.addTopLevelItem(item)
                if not item.text(1):
                    item.setText(1, _short(titles[node.note_id]))
                item.setToolTip(0, f"{item.text(0)}\n{titles[node.note_id]}")
        elif self._note_id is not None:
            forest = self._repo.load_tree(self._note_id)
            self.tree.addTopLevelItems([self._branch(top) for top in forest])
            self.tree.expandAll()
        self.tree.blockSignals(False)
        empty = self.tree.topLevelItemCount() == 0
        self.tree.setVisible(not empty)
        self.none_label.setVisible(empty)
        nothing = NOTHING_FOUND if query else NO_ROWS
        self.none_label.setText(nothing if self._notes else NO_NOTES)
        same = next((i for i in self.tree.walk() if i.data(0, ID) == kept), None)
        if same is not None:
            self.tree.setCurrentItem(same)
            self.tree.verticalScrollBar().setValue(scrolled)
        elif (first := self.tree.topLevelItem(0)) is not None:
            self.tree.setCurrentItem(first)
        editing = self._editing_note is not None and (
            bool(query) or self._editing_note == self._note_id
        )
        self.editing_label.setVisible(editing)
        self._show_count()

    def _branch(self, top: TreeNode) -> QTreeWidgetItem:
        item = self._item(top.node)
        item.addChildren([self._branch(child) for child in top.children])
        return item

    def _item(self, node: Node) -> QTreeWidgetItem:
        name = card_name(node.type, node.content, 200) if node.content else "Empty row"
        if not node.content and node.type is NodeType.IMAGE:
            name = "Picture"
        item = QTreeWidgetItem([name, ""])
        item.setData(0, ID, node.id)
        item.setToolTip(0, name)
        muted = QBrush(QColor(current_tokens().text_muted))
        item.setForeground(1, muted)
        if node.type in _HEADINGS:
            font = QFont(self.tree.font())
            font.setWeight(QFont.Weight.DemiBold)
            item.setFont(0, font)
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if node.id in self._on_board:
            item.setText(1, ON_BOARD)
            item.setForeground(0, muted)
        elif node.content or node.type is NodeType.IMAGE:
            flags |= Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsDragEnabled
        item.setFlags(flags)
        if can_place(item):
            ticked = node.id in self._ticked
            item.setCheckState(0, Qt.CheckState.Checked if ticked else Qt.CheckState.Unchecked)
        return item

    def _show_count(self) -> None:
        count = len(self._ticked)
        self.count_label.setText(f"{count} ticked" if count else "Tick rows, or drag one")
        self.place_button.setText("Place 1 row" if count == 1 else f"Place {count} rows")
        if not count:
            self.place_button.setText("Place rows")
        self.place_button.setEnabled(bool(count))

    # What the student does

    def focus_start(self) -> None:
        """The keyboard to the rows, or to the first thing there is."""
        target: QWidget = self.tree if self.tree.isVisibleTo(self) else self.close_button
        target.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot()
    def _to_rows(self) -> None:
        self._fill()
        if self.tree.isVisibleTo(self):
            self.tree.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot(QTreeWidgetItem, int)
    def _on_item(self, item: QTreeWidgetItem, _column: int) -> None:
        node_id = item.data(0, ID)
        if is_ticked(item) and node_id not in self._ticked:
            self._ticked.append(node_id)
        elif not is_ticked(item) and node_id in self._ticked:
            self._ticked.remove(node_id)
        self._show_count()

    @Slot(QTreeWidgetItem, int)
    def _on_double_click(self, item: QTreeWidgetItem, _column: int) -> None:
        if can_place(item):
            self.place_requested.emit([item.data(0, ID)])

    @Slot()
    def place(self) -> None:
        """The ticked rows, in reading order as far as they are listed; else the row the
        keyboard is on."""
        listed = [i.data(0, ID) for i in self.tree.walk()]
        order = {node_id: at for at, node_id in enumerate(listed)}
        wanted = sorted(self._ticked, key=lambda i: order.get(i, -1))
        current = self.tree.currentItem()
        if not wanted and current is not None and can_place(current):
            wanted = [current.data(0, ID)]
        if wanted:
            self._ticked = []
            self.place_requested.emit(wanted)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            event.accept()
            self.closed.emit()
            return
        super().keyPressEvent(event)


def _short(title: str) -> str:
    return title if len(title) <= 18 else title[:17].rstrip() + "…"

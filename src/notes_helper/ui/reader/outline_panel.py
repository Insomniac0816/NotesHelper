"""The outline panel (task 6.3, ``docs/design/Reader — Outline.svg``): the open note's
chapters and headings, nested as in the note, beside the sidebar.

Each entry can be expanded or collapsed (the chevron, or Right / Left). Thin connector
lines in the theme's border colour show the nesting, as in a file tree. Clicking an entry,
or Enter on it, asks the reader to jump there (``jump_requested``). "Focus on section"
(the button under the list, or the entry's context menu, which a right-click, the Menu key
or Shift+F10 opens) asks to hoist it (``focus_requested``). Escape hands the keyboard back
to the note (``escape_pressed``). The section the note is read at is drawn in the accent
colour (``set_in_view``).

What is expanded is view state for this run only: a rebuilt list keeps it by node id.
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QPoint, QPointF, QRect, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QContextMenuEvent, QFont, QKeyEvent, QPainter, QPen
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.model import NodeType
from notes_helper.core.sections import Section
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon, theme_signal

TITLE: Final = "Outline"
EMPTY_TEXT: Final = "No chapters or headings in this note yet."
GO_TEXT: Final = "Go to section"
FOCUS_TEXT: Final = "Focus on section"
FOCUS_TIP: Final = "Focus on section: show only the chosen section and what is under it"
FOCUS_BLOCKED_TIP: Final = "Go back to the current note to focus on a section"
CLOSE_TIP: Final = "Close the outline"
PANEL_WIDTH: Final = 264
INDENT: Final = 18  # one level of the tree; the connector lines sit in its middle
CHEVRON: Final = 4  # half the chevron's size; the lines stop this far from its centre
ID_ROLE: Final = int(Qt.ItemDataRole.UserRole)


def _shape(entries: tuple[Section, ...]) -> tuple[object, ...]:
    """The nesting of ``entries`` by id, ignoring text: the same shape is updated in place."""
    return tuple((s.node_id, s.type, _shape(s.children)) for s in entries)


def _is_last(item: QTreeWidgetItem) -> bool:
    parent = item.parent()
    if parent is not None:
        return parent.indexOfChild(item) == parent.childCount() - 1
    tree = item.treeWidget()
    return tree is None or tree.indexOfTopLevelItem(item) == tree.topLevelItemCount() - 1


def node_id_of(item: QTreeWidgetItem) -> int:
    return int(item.data(0, ID_ROLE))


class OutlineTree(QTreeWidget):
    """The list of sections, drawing its own connector lines and chevrons."""

    jump_requested = Signal(int)  # node id: a click, or Enter
    escape_pressed = Signal()
    menu_requested = Signal(int, QPoint)  # node id, where (global)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("outlineTree")
        self.setAccessibleName("Outline: chapters and headings")
        self.setHeaderHidden(True)
        self.setColumnCount(1)
        self.setIndentation(INDENT)
        self.setRootIsDecorated(True)
        self.setUniformRowHeights(True)
        self.setExpandsOnDoubleClick(False)
        self.setAnimated(False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setSelectionMode(QTreeWidget.SelectionMode.SingleSelection)
        self.itemClicked.connect(lambda item, _column: self.jump_requested.emit(node_id_of(item)))

    def keyPressEvent(self, event: QKeyEvent) -> None:  # noqa: N802 (Qt name)
        """Enter jumps to the current entry and Escape goes back to the note; the arrow
        keys move, Right expands and Left collapses or goes to the parent (Qt's own)."""
        key = event.key()
        item = self.currentItem()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and item is not None:
            self.jump_requested.emit(node_id_of(item))
            event.accept()
            return
        if key == Qt.Key.Key_Escape:
            self.escape_pressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:  # noqa: N802 (Qt name)
        """A right-click opens the menu of the entry under the pointer; the Menu key (or
        Shift+F10) the current entry's, below it."""
        if event.reason() is QContextMenuEvent.Reason.Keyboard:
            item = self.currentItem()
            if item is None:
                return
            point = self.viewport().mapToGlobal(self.visualItemRect(item).bottomLeft())
        else:
            item = self.itemAt(event.pos())
            if item is None:
                return
            self.setCurrentItem(item)
            point = event.globalPos()
        self.menu_requested.emit(node_id_of(item), point)
        event.accept()

    def drawBranches(  # noqa: N802 (Qt name)
        self, painter: QPainter, rect: QRect, index: QModelIndex | QPersistentModelIndex
    ) -> None:
        """Connector lines, crisp and one pixel wide in the border colour: a vertical line
        for each level whose list goes on below, a stub to each entry, and a chevron on an
        entry with sections under it."""
        if isinstance(index, QPersistentModelIndex):
            index = self.model().index(index.row(), index.column(), index.parent())
        item = self.itemFromIndex(index)
        if item is None:
            return
        chain: list[QTreeWidgetItem] = []
        here: QTreeWidgetItem | None = item
        while here is not None:
            chain.append(here)
            here = here.parent()
        chain.reverse()  # the top-level entry first, ``item`` last
        indent = self.indentation()
        left = rect.right() + 1 - len(chain) * indent
        top, bottom, mid = rect.top(), rect.bottom(), rect.center().y()
        tokens = current_tokens()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        pen = QPen(QColor(tokens.border))
        pen.setWidth(1)
        pen.setCosmetic(True)
        painter.setPen(pen)
        for column, entry in enumerate(chain):
            x = left + column * indent + indent // 2
            last = _is_last(entry)
            if entry is not item:  # an ancestor: its line runs on if it has more below
                if not last:
                    painter.drawLine(x, top, x, bottom)
                continue
            gap = CHEVRON + 1 if item.childCount() else 0
            first = item.parent() is None and self.indexOfTopLevelItem(item) == 0
            if not first:
                painter.drawLine(x, top, x, mid - gap)
            if not last:
                painter.drawLine(x, mid + gap, x, bottom)
            painter.drawLine(x + max(gap, 1), mid, left + (column + 1) * indent - 3, mid)
            if item.childCount():
                self._draw_chevron(painter, QPointF(x + 0.5, mid + 0.5), item.isExpanded())
        painter.restore()

    @staticmethod
    def _draw_chevron(painter: QPainter, centre: QPointF, expanded: bool) -> None:
        pen = QPen(QColor(current_tokens().text_muted))
        pen.setWidthF(1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(pen)
        c, s = centre, CHEVRON - 1
        if expanded:
            points = [QPointF(c.x() - s, c.y() - s / 2), c + QPointF(0, s / 2)]
            points.append(QPointF(c.x() + s, c.y() - s / 2))
        else:
            points = [QPointF(c.x() - s / 2, c.y() - s), c + QPointF(s / 2, 0)]
            points.append(QPointF(c.x() - s / 2, c.y() + s))
        painter.drawPolyline(points)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, False)


class OutlinePanel(QFrame):
    closed = Signal()
    jump_requested = Signal(int)  # node id: scroll the note there
    focus_requested = Signal(int)  # node id: hoist it (task 6.2)
    escape_pressed = Signal()  # the keyboard goes back to the note

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("outlinePanel")
        self.setProperty("role", "panel")
        self.setFixedWidth(PANEL_WIDTH)
        self._entries: tuple[Section, ...] = ()
        self._items: dict[int, QTreeWidgetItem] = {}
        self._collapsed: set[int] = set()
        self._in_view: int | None = None
        self._focus_allowed = True
        self._building = False
        self.menu: QMenu | None = None  # the context menu, while it is open

        title = QLabel(TITLE)
        title.setObjectName("helpPanelTitle")
        self.close_button = QToolButton()
        self.close_button.setProperty("role", "iconSmall")
        set_icon(self.close_button, "close", "text", 18)
        self.close_button.setFixedSize(32, 32)
        self.close_button.setToolTip(CLOSE_TIP)
        self.close_button.setAccessibleName(CLOSE_TIP)
        self.close_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        self.close_button.clicked.connect(self.closed)
        top = QHBoxLayout()
        top.addWidget(title, 1)
        top.addWidget(self.close_button)

        self.tree = OutlineTree()
        self.tree.jump_requested.connect(self.jump_requested)
        self.tree.escape_pressed.connect(self.escape_pressed)
        self.tree.menu_requested.connect(self.open_menu)
        self.tree.itemExpanded.connect(lambda item: self._on_expanded(item, True))
        self.tree.itemCollapsed.connect(lambda item: self._on_expanded(item, False))
        self.tree.currentItemChanged.connect(lambda *_: self._show_button())
        self.empty_label = QLabel(EMPTY_TEXT)
        self.empty_label.setProperty("role", "muted")
        self.empty_label.setWordWrap(True)
        self.empty_label.hide()
        self.focus_button = QPushButton(FOCUS_TEXT)
        self.focus_button.setObjectName("focusSection")
        self.focus_button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        set_icon(self.focus_button, "hoist", "text", 18)
        self.focus_button.clicked.connect(self._on_focus_button)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 12, 14)
        layout.setSpacing(10)
        layout.addLayout(top)
        layout.addWidget(self.tree, 1)
        layout.addWidget(self.empty_label)
        layout.addStretch(0)
        layout.addWidget(self.focus_button)
        self._show_button()
        theme_signal().changed.connect(self._paint_in_view)

    # The entries

    @property
    def entries(self) -> tuple[Section, ...]:
        return self._entries

    def set_sections(self, entries: tuple[Section, ...]) -> None:
        """Show ``entries``. The same nesting is updated in place (a heading's text being
        typed); anything else rebuilds the list, keeping the current entry and what is
        expanded."""
        self.tree.setVisible(bool(entries))
        self.empty_label.setVisible(not entries)
        if entries == self._entries:
            return
        if self._items and _shape(entries) == _shape(self._entries):
            for top in entries:
                for section in top.walk():
                    self._fill(self._items[section.node_id], section)
        else:
            self._rebuild(entries)
        self._entries = entries
        self._paint_in_view()
        self._show_button()

    def _rebuild(self, entries: tuple[Section, ...]) -> None:
        current = self.current_id()
        self._building = True
        try:
            self.tree.clear()
            self._items = {}

            def add(section: Section, parent: QTreeWidgetItem | None) -> None:
                item = QTreeWidgetItem()
                item.setData(0, ID_ROLE, section.node_id)
                self._fill(item, section)
                if parent is None:
                    self.tree.addTopLevelItem(item)
                else:
                    parent.addChild(item)
                self._items[section.node_id] = item
                for child in section.children:
                    add(child, item)
                item.setExpanded(section.node_id not in self._collapsed)

            for top in entries:
                add(top, None)
            self._collapsed &= set(self._items)
            if current is not None and current in self._items:
                self.tree.setCurrentItem(self._items[current])
        finally:
            self._building = False

    @staticmethod
    def _fill(item: QTreeWidgetItem, section: Section) -> None:
        item.setText(0, section.text)
        item.setToolTip(0, section.text)
        font = QFont(item.font(0))
        font.setWeight(
            QFont.Weight.DemiBold if section.type is NodeType.CHAPTER else QFont.Weight.Normal
        )
        item.setFont(0, font)

    def _on_expanded(self, item: QTreeWidgetItem, expanded: bool) -> None:
        if self._building:
            return
        if expanded:
            self._collapsed.discard(node_id_of(item))
        else:
            self._collapsed.add(node_id_of(item))

    def item(self, node_id: int) -> QTreeWidgetItem | None:
        return self._items.get(node_id)

    def texts(self) -> list[str]:
        """Every entry's text in reading order, expanded or not."""
        return [s.text for top in self._entries for s in top.walk()]

    def is_expanded(self, node_id: int) -> bool:
        item = self._items.get(node_id)
        return item is not None and item.isExpanded()

    # The current entry and the section in view

    def current_id(self) -> int | None:
        item = self.tree.currentItem()
        return node_id_of(item) if item is not None else None

    def set_current(self, node_id: int | None) -> None:
        item = self._items.get(node_id) if node_id is not None else None
        if item is not None:
            self.tree.setCurrentItem(item)
            self.tree.scrollToItem(item)

    @property
    def in_view(self) -> int | None:
        return self._in_view

    def set_in_view(self, node_id: int | None) -> None:
        """Draw the section the note is read at in the accent colour."""
        if node_id == self._in_view:
            return
        self._in_view = node_id
        self._paint_in_view()

    def _paint_in_view(self) -> None:
        accent = QBrush(QColor(current_tokens().accent))
        for node_id, item in self._items.items():
            if node_id == self._in_view:
                item.setForeground(0, accent)
                item.setData(0, Qt.ItemDataRole.AccessibleDescriptionRole, "In view")
            else:
                item.setData(0, Qt.ItemDataRole.ForegroundRole, None)
                item.setData(0, Qt.ItemDataRole.AccessibleDescriptionRole, None)
        shown = self._items.get(self._in_view) if self._in_view is not None else None
        if shown is not None and not self.tree.hasFocus():
            self.tree.scrollToItem(shown)

    def focus_list(self) -> None:
        """Give the list the keyboard, on the current entry, else the one in view, else
        the first."""
        if self.tree.currentItem() is None:
            item = self._items.get(self._in_view) if self._in_view is not None else None
            if item is None:
                item = self.tree.topLevelItem(0)
            if item is not None:
                self.tree.setCurrentItem(item)
        self.tree.setFocus(Qt.FocusReason.OtherFocusReason)

    # Focus on section

    def set_focus_allowed(self, allowed: bool) -> None:
        """Focus on section works (False while a version is on show)."""
        self._focus_allowed = allowed
        self._show_button()

    def _show_button(self) -> None:
        self.focus_button.setEnabled(self._focus_allowed and self.current_id() is not None)
        self.focus_button.setToolTip(FOCUS_TIP if self._focus_allowed else FOCUS_BLOCKED_TIP)

    def _on_focus_button(self) -> None:
        node_id = self.current_id()
        if node_id is not None:
            self.focus_requested.emit(node_id)

    def open_menu(self, node_id: int, point: QPoint) -> QMenu:
        """The entry's menu: Go to section, Focus on section."""
        menu = QMenu(self)
        menu.setObjectName("outlineMenu")
        go = menu.addAction(GO_TEXT)
        go.setObjectName("goToSection")
        go.triggered.connect(lambda: self.jump_requested.emit(node_id))
        focus = menu.addAction(FOCUS_TEXT)
        focus.setObjectName("focusOnSection")
        focus.setEnabled(self._focus_allowed)
        focus.triggered.connect(lambda: self.focus_requested.emit(node_id))
        self.menu = menu
        menu.aboutToHide.connect(self._forget_menu)
        menu.popup(point)
        return menu

    def _forget_menu(self) -> None:
        self.menu = None

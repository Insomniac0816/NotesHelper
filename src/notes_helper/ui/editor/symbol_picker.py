"""The symbol picker (task 7.22): Greek letters, maths operators, arrows and other symbols
to put at the cursor of the row being typed in.

A small pop-up beside the cursor (``show_at``), opened by "Symbol..." in the edit
toolbar's Format dropdown or its key (Ctrl/Cmd+Shift+G). From the top: a search field
that filters by name ("sigma", "integral", "arrow") across every group, the Recent row
(the last symbols used, kept in the settings file), a row of group buttons, and the grid
of the chosen group's symbols. The arrow keys move through the grid while the search
field keeps the focus; Enter or a click picks the highlighted symbol (``chosen``). The
pop-up stays open so several symbols can be picked in a row; Escape, the close button or a
click outside closes it (``closed``), and the host gives the focus back to the row.

Every symbol is drawn in the note's font, or in a maths font that has it when that font
lacks the glyph (``symbol_font``). Colours come from the theme's QSS only.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QFont, QFontMetrics, QGuiApplication, QHideEvent, QKeyEvent
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.symbols import BY_CHAR, Group, Symbol, in_group, search
from notes_helper.ui.themed import set_icon

TITLE: Final = "Symbols"
SEARCH_PLACEHOLDER: Final = "Search: sigma, integral, arrow..."
RECENT_LABEL: Final = "Recent"
NO_RECENT_TEXT: Final = "Symbols you pick show here."
NO_MATCH_TEXT: Final = "No symbol matches the search."
# Fonts with the maths glyphs a text font may lack: Windows, then macOS, then others.
FALLBACK_FAMILIES: Final = (
    "Cambria Math",
    "Segoe UI Symbol",
    "STIX Two Math",
    "Apple Symbols",
    "Arial Unicode MS",
    "DejaVu Sans",
)
CELL: Final = 40  # pixels per grid cell
COLUMNS: Final = 10
ROWS: Final = 5
GLYPH_SIZE: Final = 20  # pixels
_GRID_KEYS: Final = (
    Qt.Key.Key_Up,
    Qt.Key.Key_Down,
    Qt.Key.Key_Left,
    Qt.Key.Key_Right,
    Qt.Key.Key_PageUp,
    Qt.Key.Key_PageDown,
)


def has_glyph(font: QFont, char: str) -> bool:
    return QFontMetrics(font).inFontUcs4(ord(char))


def symbol_font(base: QFont, char: str) -> QFont:
    """``base`` if it draws ``char``, else the first maths font that does (Cambria Math on
    Windows); ``base`` if none does."""
    if has_glyph(base, char):
        return base
    for family in FALLBACK_FAMILIES:
        font = QFont(base)
        font.setFamilies([family])
        if has_glyph(font, char):
            return font
    return base


def _grid(name: str, *, rows: int) -> QListWidget:
    grid = QListWidget()
    grid.setObjectName(name)
    grid.setViewMode(QListView.ViewMode.IconMode)
    grid.setMovement(QListView.Movement.Static)
    grid.setResizeMode(QListView.ResizeMode.Adjust)
    grid.setFlow(QListView.Flow.LeftToRight)
    grid.setWrapping(rows > 1)
    grid.setGridSize(QSize(CELL, CELL))
    grid.setUniformItemSizes(True)
    grid.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
    grid.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    grid.setFixedSize(CELL * COLUMNS + 12, CELL * rows + 10)
    return grid


class SymbolPickerPopup(QFrame):
    chosen = Signal(str)  # the symbol's character
    closed = Signal()

    def __init__(
        self,
        recent: Sequence[str],
        font: QFont,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent, Qt.WindowType.Popup)
        self.setObjectName("popover")
        self.setProperty("picker", "symbols")
        self.setAccessibleName(TITLE)
        self._font = QFont(font)
        self._font.setPixelSize(GLYPH_SIZE)
        self._recent = [c for c in recent if c in BY_CHAR]
        self._group = Group.GREEK

        title = QLabel(TITLE)
        title.setObjectName("popoverTitle")
        self.close_button = QToolButton()
        self.close_button.setProperty("role", "iconSmall")
        set_icon(self.close_button, "close", "text")
        self.close_button.setIconSize(QSize(18, 18))
        self.close_button.setFixedSize(36, 36)
        self.close_button.setToolTip("Close (Esc)")
        self.close_button.setAccessibleName("Close")
        self.close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_button.clicked.connect(self.close)
        top = QHBoxLayout()
        top.addWidget(title, 1)
        top.addWidget(self.close_button)

        self.search = QLineEdit()
        self.search.setObjectName("symbolSearch")
        self.search.setPlaceholderText(SEARCH_PLACEHOLDER)
        self.search.setAccessibleName("Search symbols")
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._fill)
        self.search.installEventFilter(self)

        recent_label = QLabel(RECENT_LABEL)
        recent_label.setObjectName("symbolSection")
        self.recent_grid = _grid("symbolRecent", rows=1)
        self.recent_grid.setAccessibleName("Recent symbols")
        self.recent_grid.itemClicked.connect(self._pick_item)
        self.recent_grid.installEventFilter(self)
        self.no_recent = QLabel(NO_RECENT_TEXT)
        self.no_recent.setProperty("role", "muted")

        self.group_buttons: dict[Group, QPushButton] = {}
        groups = QHBoxLayout()
        groups.setSpacing(6)
        self._group_box = QButtonGroup(self)
        self._group_box.setExclusive(True)
        for group in Group:
            button = QPushButton(group.value)
            button.setObjectName("symbolGroup")
            button.setCheckable(True)
            button.setChecked(group is self._group)
            button.clicked.connect(lambda _=False, g=group: self.show_group(g))
            self._group_box.addButton(button)
            self.group_buttons[group] = button
            groups.addWidget(button)
        groups.addStretch()

        self.grid = _grid("symbolGrid", rows=ROWS)
        self.grid.setAccessibleName("Symbols")
        self.grid.itemClicked.connect(self._pick_item)
        self.grid.installEventFilter(self)
        self.grid.currentItemChanged.connect(lambda *_: self._show_name())
        self.empty_label = QLabel(NO_MATCH_TEXT)
        self.empty_label.setProperty("role", "muted")
        self.empty_label.hide()
        self.name_label = QLabel()
        self.name_label.setObjectName("symbolName")
        self.name_label.setProperty("role", "muted")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 12)
        layout.setSpacing(6)
        layout.addLayout(top)
        layout.addWidget(self.search)
        layout.addWidget(recent_label)
        layout.addWidget(self.recent_grid)
        layout.addWidget(self.no_recent)
        layout.addLayout(groups)
        layout.addWidget(self.grid)
        layout.addWidget(self.empty_label)
        layout.addWidget(self.name_label)
        self._fill_recent()
        self._fill("")

    # What is shown

    def _item(self, symbol: Symbol) -> QListWidgetItem:
        item = QListWidgetItem(symbol.char)
        item.setData(Qt.ItemDataRole.UserRole, symbol.char)
        item.setFont(symbol_font(self._font, symbol.char))
        item.setToolTip(symbol.tip)
        item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        item.setSizeHint(QSize(CELL - 4, CELL - 4))
        return item

    def _fill_recent(self) -> None:
        self.recent_grid.clear()
        for char in self._recent:
            self.recent_grid.addItem(self._item(BY_CHAR[char]))
        self.recent_grid.setVisible(bool(self._recent))
        self.no_recent.setVisible(not self._recent)

    def _fill(self, query: str = "") -> None:
        query = query or self.search.text()
        searching = bool(query.strip())
        symbols = search(query) if searching else in_group(self._group)
        for group, button in self.group_buttons.items():
            # While searching, the results come from every group: no group is chosen.
            button.setChecked(not searching and group is self._group)
        self._group_box.setExclusive(not searching)
        self.grid.clear()
        for symbol in symbols:
            self.grid.addItem(self._item(symbol))
        if self.grid.count():
            self.grid.setCurrentRow(0)
        self.grid.setVisible(bool(self.grid.count()))
        self.empty_label.setVisible(not self.grid.count())
        self._show_name()

    def _show_name(self) -> None:
        item = self.grid.currentItem()
        symbol = None if item is None else BY_CHAR.get(self._char(item))
        self.name_label.setText(symbol.tip if symbol is not None else "")

    def show_group(self, group: Group) -> None:
        """Show ``group``'s symbols (a group button): the search is cleared."""
        self._group = group
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self._fill("")
        self.search.setFocus()

    def shown(self) -> list[str]:
        """The characters in the grid, in order."""
        return [self._char(self.grid.item(i)) for i in range(self.grid.count())]

    def recent(self) -> list[str]:
        return list(self._recent)

    def current(self) -> str | None:
        item = self.grid.currentItem()
        return None if item is None else self._char(item)

    @staticmethod
    def _char(item: QListWidgetItem) -> str:
        char = item.data(Qt.ItemDataRole.UserRole)
        assert isinstance(char, str)
        return char

    # Picking

    def _pick_item(self, item: QListWidgetItem) -> None:
        self.pick(self._char(item))

    def pick(self, char: str) -> None:
        """Insert ``char`` (``chosen``) and move it to the front of the Recent row. The
        pop-up stays open."""
        self.chosen.emit(char)
        self._recent = [char, *(c for c in self._recent if c != char)]
        self._fill_recent()

    def set_recent(self, recent: Sequence[str]) -> None:
        self._recent = [c for c in recent if c in BY_CHAR]
        self._fill_recent()

    def enter_pressed(self, source: QListWidget | None = None) -> None:
        grid = source or self.grid
        item = grid.currentItem()
        if item is not None:
            self.pick(self._char(item))

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() != QEvent.Type.KeyPress or not isinstance(event, QKeyEvent):
            return super().eventFilter(watched, event)
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.enter_pressed(self.recent_grid if watched is self.recent_grid else None)
            return True
        if watched is self.search and key in _GRID_KEYS and self.grid.count():
            # The arrow keys move through the grid while the search field keeps the focus.
            QApplication.sendEvent(self.grid, event)
            return True
        return super().eventFilter(watched, event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            event.accept()
            return
        super().keyPressEvent(event)

    # Showing

    def show_at(self, point: QPoint, line_height: int) -> None:
        """Open just under ``point`` (global, the cursor's bottom left), or above the line
        if there is no room below, kept on the screen."""
        self.adjustSize()
        size = self.sizeHint()
        screen = QGuiApplication.screenAt(point) or QGuiApplication.primaryScreen()
        area = screen.availableGeometry() if screen is not None else QRect(point, size)
        x = min(max(point.x(), area.left()), area.right() - size.width())
        y = point.y() + 4
        if y + size.height() > area.bottom():
            y = point.y() - line_height - size.height() - 4
        self.move(x, max(y, area.top()))
        self.show()
        self.raise_()
        self.activateWindow()
        self.search.setFocus()

    def hideEvent(self, event: QHideEvent) -> None:
        super().hideEvent(event)
        self.closed.emit()

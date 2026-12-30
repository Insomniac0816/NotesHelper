"""The section list of the Settings screen (task 6.15, ``docs/design/Settings — Grouped
list and search.svg``): the left pane, styled as the reader's sidebar with the outline.

It keeps the model Settings always had: small group headers (App, Reading, ...), and under
them the categories with their icons. Each category's sections fold out under it like the
outline's entries (the same ``OutlineTree``, with its connector lines). Clicking a category
or a section, or Enter on it, asks the screen to scroll there (``category_chosen``,
``section_chosen``). The category in view keeps the open-note pill (its button is checked)
and the section in view is drawn in the accent colour (``set_in_view``).

A category folds with its chevron, or Left / Right on its button. Every category is open
again each time Settings opens (``open_all``): folding is not kept. The list itself can
never be hidden. While searching, each entry with matches shows how many (``set_counts``).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from PySide6.QtCore import QEvent, QItemSelectionModel, QObject, QPoint, QSize, Qt, Signal
from PySide6.QtGui import QBrush, QColor, QFocusEvent, QKeyEvent
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QScrollArea,
    QToolButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from notes_helper.ui import motion
from notes_helper.ui.icon_motion import turn_chevron
from notes_helper.ui.reader.sidebar_outline import ID_ROLE, OutlineTree, node_id_of
from notes_helper.ui.settings.controls import CategoryButton
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon, theme_signal

IN_VIEW_TEXT: Final = "In view"
NAV_WIDTH: Final = 280
FOLD_SIZE: Final = 24  # a category's chevron: easy to hit (task 8.28)


@dataclass(frozen=True)
class NavCategory:
    key: str
    group: str
    icon: str
    name: str
    sections: tuple[str, ...]


class SectionList(OutlineTree):
    """One category's sections, drawn like the outline: connector lines, one level."""

    def __init__(self, category: NavCategory, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("settingsSections")
        self.setAccessibleName(f"{category.name}: sections")
        self.key = category.key
        self.setColumnCount(2)  # the title, then how many matches while searching
        # The highlight is the section in view, in one list at a time (task 6.15): the
        # arrow keys move it in the list that has the focus, and leaving the list puts it
        # back on the section in view. Only the title cell, so it is one piece.
        self.setSelectionBehavior(QTreeWidget.SelectionBehavior.SelectItems)
        self.in_view: int | None = None
        header = self.header()
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.ResizeToContents)
        self.setColumnHidden(1, True)  # the counts, shown while searching
        for index, title in enumerate(category.sections):
            item = QTreeWidgetItem([title, ""])
            item.setData(0, ID_ROLE, index)
            item.setToolTip(0, title)
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.addTopLevelItem(item)
        self.fit_height()

    def show_in_view(self) -> None:
        """Highlight the section in view, if it is in this list, and nothing else."""
        self.clearSelection()
        if self.in_view is not None:
            item = self.items()[self.in_view]
            self.selectionModel().select(
                self.indexFromItem(item, 0), QItemSelectionModel.SelectionFlag.Select
            )

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.show_in_view()

    def items(self) -> list[QTreeWidgetItem]:
        found = (self.topLevelItem(i) for i in range(self.topLevelItemCount()))
        return [item for item in found if item is not None]

    def titles(self) -> list[str]:
        return [item.text(0) for item in self.items()]


class CategoryEntry(QWidget):
    """A category in the list: its fold chevron, its button (icon and name) and, while
    searching, how many matches it holds."""

    def __init__(self, category: NavCategory, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("settingsCategoryEntry")
        self.fold_button = QToolButton()
        self.fold_button.setObjectName("settingsFold")
        self.fold_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # Left / Right on the button
        self.fold_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fold_button.setIconSize(QSize(14, 14))
        self.fold_button.setFixedSize(FOLD_SIZE, FOLD_SIZE)
        self.button = CategoryButton(category.key, category.icon, category.name)
        self.count_label = QLabel()
        self.count_label.setObjectName("navCount")
        self.count_label.hide()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(2)
        row.addWidget(self.fold_button)
        row.addWidget(self.button, 1)
        row.addWidget(self.count_label)


class SettingsNav(QFrame):
    category_chosen = Signal(str)  # a category clicked, or Enter / Space on it
    section_chosen = Signal(str, int)  # category key, section index
    escape_pressed = Signal()  # Escape in a section list

    def __init__(
        self, categories: Sequence[NavCategory] = (), parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("settingsSidebar")
        self.setAccessibleName("Settings sections")
        self._categories: dict[str, NavCategory] = {}
        self._last_group = ""
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        self.entries: dict[str, CategoryEntry] = {}
        self.lists: dict[str, SectionList] = {}
        self._holders: dict[str, QWidget] = {}  # each list, indented under its category
        self._in_view: tuple[str, int | None] | None = None

        content = QWidget()
        content.setObjectName("settingsNavContent")
        whole = QVBoxLayout(content)
        whole.setContentsMargins(10, 14, 10, 10)
        self._column = QVBoxLayout()
        self._column.setSpacing(2)
        whole.addLayout(self._column)
        whole.addStretch(1)
        self.list_scroll = QScrollArea()
        self.list_scroll.setObjectName("settingsNavScroll")
        self.list_scroll.setWidgetResizable(True)
        self.list_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.list_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_scroll.setWidget(content)
        self._footer = QVBoxLayout()
        self._footer.setContentsMargins(10, 6, 10, 10)
        layout = QVBoxLayout(self)
        # The list's scroll bar stays inside the panel, clear of its round corners, so
        # the list looks as wide as Reset to defaults below it.
        layout.setContentsMargins(0, 10, 6, 0)
        layout.setSpacing(0)
        layout.addWidget(self.list_scroll, 1)
        layout.addLayout(self._footer)
        self.setFixedWidth(NAV_WIDTH)
        for category in categories:
            self.add_category(category)
        theme_signal().changed.connect(self._restyle)

    def add_category(self, category: NavCategory) -> None:
        """At the end of the list, open."""
        column, self._categories[category.key] = self._column, category
        if category.group != self._last_group:
            self._last_group = category.group
            label = QLabel(category.group.upper())
            label.setObjectName("navGroupLabel")
            if column.count():
                column.addSpacing(10)
            column.addWidget(label)
        entry = CategoryEntry(category)
        entry.button.clicked.connect(lambda _=False, k=category.key: self._chose(k))
        entry.button.installEventFilter(self)  # Left / Right fold it
        entry.fold_button.clicked.connect(lambda _=False, k=category.key: self.toggle(k))
        self._group.addButton(entry.button)
        sections = SectionList(category)
        sections.jump_requested.connect(
            lambda index, k=category.key: self.section_chosen.emit(k, index)
        )
        sections.escape_pressed.connect(self.escape_pressed)
        holder = QWidget()  # indents the list under the category's icon
        holder.setObjectName("settingsSectionHolder")
        indent = QHBoxLayout(holder)
        indent.setContentsMargins(FOLD_SIZE, 0, 0, 4)
        indent.addWidget(sections)
        self.entries[category.key] = entry
        self.lists[category.key] = sections
        self._holders[category.key] = holder
        column.addWidget(entry)
        column.addWidget(holder)
        self.set_open(category.key, True)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        """Left folds a category and Right opens it, on its button: a button takes the
        arrow keys for itself, so they are caught before it."""
        if isinstance(watched, CategoryButton) and event.type() == QEvent.Type.KeyPress:
            assert isinstance(event, QKeyEvent)
            key = event.key()
            if key in (Qt.Key.Key_Left, Qt.Key.Key_Right) and not event.modifiers():
                self.set_open(watched.key, key == Qt.Key.Key_Right, animate=True)
                return True
        return super().eventFilter(watched, event)

    def add_footer(self, widget: QWidget) -> None:
        """Below the list, never scrolled away (Reset to defaults)."""
        self._footer.addWidget(widget)

    # Choosing

    def _chose(self, key: str) -> None:
        self.entries[key].button.setChecked(True)
        self.category_chosen.emit(key)

    def button(self, key: str) -> CategoryButton:
        return self.entries[key].button

    def category_keys(self) -> list[str]:
        return list(self.entries)

    # Folding

    def is_open(self, key: str) -> bool:
        return not self._holders[key].isHidden()

    def set_open(self, key: str, open_: bool, *, animate: bool = False) -> None:
        """Open or fold a category's list. ``animate``: the student did it, so the list
        slides open or closed and the chevron turns (task 7.8, Full only)."""
        holder = self._holders[key]
        entry = self.entries[key]
        changes = open_ == holder.isHidden()
        host = self.list_scroll.viewport()
        slide = motion.Slide(host, name="settings fold") if animate and changes else None
        before = holder.height() if not holder.isHidden() else 0
        holder.setVisible(open_)
        set_icon(entry.fold_button, "chevron_down" if open_ else "chevron_right", "text_muted", 14)
        if slide is not None and slide.armed:
            QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)  # lay it out now
            spacing = max(self._column.spacing(), 0)
            delta = holder.height() + spacing if open_ else -(before + spacing)
            bottom = entry.mapTo(host, QPoint(0, entry.height())).y()
            slide.play(bottom, delta)
            turn_chevron(entry.fold_button, opening=open_)
        name = self._categories[key].name
        tip = f"Fold {name}" if open_ else f"Show the sections of {name}"
        entry.fold_button.setToolTip(tip)
        entry.fold_button.setAccessibleName(tip)
        entry.button.setAccessibleDescription("" if open_ else "Folded")

    def toggle(self, key: str) -> None:
        self.set_open(key, not self.is_open(key), animate=True)

    def open_all(self) -> None:
        """Every category open: how the list looks each time Settings opens."""
        for key in self.entries:
            self.set_open(key, True)

    # The section in view

    @property
    def in_view(self) -> tuple[str, int | None] | None:
        return self._in_view

    def set_in_view(self, key: str, index: int | None) -> None:
        """Pill the category ``key`` and draw its section ``index`` in the accent colour."""
        if self._in_view == (key, index):
            return
        self._in_view = (key, index)
        self.entries[key].button.setChecked(True)
        self._paint_in_view()
        self.list_scroll.ensureWidgetVisible(self.entries[key], 0, 24)

    def _paint_in_view(self) -> None:
        accent = QBrush(QColor(current_tokens().accent))
        for key, sections in self.lists.items():
            here_index = self._in_view[1] if self._in_view and self._in_view[0] == key else None
            sections.in_view = here_index
            sections.show_in_view()
            for item in sections.items():
                here = self._in_view == (key, node_id_of(item))
                if here:
                    item.setForeground(0, accent)
                else:
                    item.setData(0, Qt.ItemDataRole.ForegroundRole, None)
                description = IN_VIEW_TEXT if here else None
                item.setData(0, Qt.ItemDataRole.AccessibleDescriptionRole, description)

    def section_colour(self, key: str, index: int) -> QColor | None:
        """The colour a section is drawn in, if not the default (for tests)."""
        brush = self.lists[key].items()[index].data(0, Qt.ItemDataRole.ForegroundRole)
        return brush.color() if isinstance(brush, QBrush) else None

    # Search counts

    def set_counts(self, counts: dict[str, int], sections: dict[tuple[str, int], int]) -> None:
        """How many matches each category and section holds; none shown for 0."""
        for key, entry in self.entries.items():
            count = counts.get(key, 0)
            entry.count_label.setText(str(count) if count else "")
            entry.count_label.setVisible(bool(count))
            entry.count_label.setAccessibleName(f"{count} matches" if count else "")
        for key, section_list in self.lists.items():
            shown = False
            for i, item in enumerate(section_list.items()):
                count = sections.get((key, i), 0)
                item.setText(1, str(count) if count else "")
                shown = shown or bool(count)
            # Only while there is a count to show: an empty column would be a second,
            # separate square in the hover and the highlight.
            section_list.setColumnHidden(1, not shown)

    def count(self, key: str) -> int:
        text = self.entries[key].count_label.text()
        return int(text) if text else 0

    def _restyle(self) -> None:
        self._paint_in_view()
        for key in self.entries:
            self.set_open(key, self.is_open(key))
        for section_list in self.lists.values():
            section_list.fit_height()

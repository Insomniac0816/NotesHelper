"""The list of the Card box (task 9.12): a line for each card, with its note, when it comes
back, how well it is known and how often it was missed.

Only the lines in view are drawn (a ``QListView`` with a delegate), so a library of thousands
of cards opens at once. ``ListHeader`` holds the columns' names above it; three of them are
buttons that sort. Shift and Ctrl/Cmd select more, Ctrl/Cmd+A all.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from datetime import date
from typing import Any, Final

from PySide6.QtCore import (
    QAbstractListModel,
    QItemSelection,
    QItemSelectionModel,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QFont,
    QFontMetrics,
    QIcon,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QLabel,
    QListView,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.card_box import BoxCard, Sort, due_text, stability_text
from notes_helper.core.flashcards import local_day
from notes_helper.ui import shortcuts
from notes_helper.ui.reader.note_nav import NavButton
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import ICON_PROPERTY, set_icon, theme_signal
from notes_helper.ui.workshop.days_graph import swatch

LINE: Final = 40  # px, a card
HEADER: Final = 38
SIDE: Final = 22
TEXT_LEFT: Final = 44  # after the notebook's square
COLUMN: Final = 116  # Due, Stability and Missed
NOTE_WIDE: Final = 300
NOTE_NARROW: Final = 180
NARROW: Final = 960  # px of the list: below this the note's column is narrow
SORTS: Final = {
    Sort.DUE: ("Due", "When the card comes back"),
    Sort.STABILITY: ("Stability", "For how long you are likely to remember the card"),
    Sort.MISSED: ("Missed", "How often you missed the card after you had learnt it"),
}
_Index = QModelIndex | QPersistentModelIndex


def columns(width: int) -> dict[str, tuple[int, int]]:
    """Where each column starts and how wide it is, for a list ``width`` px wide."""
    missed = width - COLUMN + 16
    stability = missed - COLUMN
    due = stability - COLUMN
    note = due - (NOTE_NARROW if width < NARROW else NOTE_WIDE)
    return {
        "card": (TEXT_LEFT, note - TEXT_LEFT - 16),
        "note": (note, due - note - 16),
        "due": (due, COLUMN - 8),
        "stability": (stability, COLUMN - 8),
        "missed": (missed, COLUMN - 24),
    }


class _Cards(QAbstractListModel):
    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.cards: list[BoxCard] = []
        self.today = date.min

    def show(self, cards: list[BoxCard], today: date) -> None:
        self.beginResetModel()
        self.cards, self.today = cards, today
        self.endResetModel()

    def rowCount(self, parent: _Index | None = None) -> int:
        return 0 if parent is not None and parent.isValid() else len(self.cards)

    def data(self, index: _Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid() or index.row() >= len(self.cards):
            return None
        card = self.cards[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return card.text
        if role == Qt.ItemDataRole.AccessibleTextRole:
            missed = f", missed {card.memory.lapses} times" if card.memory is not None else ""
            due = due_text(card.card, self.today)
            return f"{card.text}, {card.note}, {due}{missed}"
        return None


class _Line(QStyledItemDelegate):
    """Draws a card. ``colours``: each notebook's, by its id."""

    def __init__(self, view: CardList) -> None:
        super().__init__(view)
        self._view = view
        self.colours: dict[int, QColor] = {}

    def sizeHint(self, option: QStyleOptionViewItem, index: _Index) -> QSize:
        return QSize(100, LINE)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: _Index) -> None:
        card = self._view.model_.cards[index.row()]
        tokens = current_tokens()
        area: QRect = option.rect
        state: QStyle.StateFlag = option.state
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        chosen = bool(state & QStyle.StateFlag.State_Selected)
        here = self._view.hasFocus() and index.row() == self._view.currentIndex().row()
        hovered = bool(state & QStyle.StateFlag.State_MouseOver)
        if chosen or here or hovered:
            painter.setPen(QPen(QColor(tokens.accent), 2) if here else Qt.PenStyle.NoPen)
            fill = tokens.accent_soft if chosen else tokens.surface_raised if hovered else None
            painter.setBrush(QColor(fill) if fill else Qt.BrushStyle.NoBrush)
            corner = design_scale.MEDIUM
            painter.drawRoundedRect(QRectF(area).adjusted(7, 2, -7, -2), corner, corner)
        faded = 0.5 if card.card.paused else 1.0
        painter.setOpacity(faded)
        middle = area.center().y() + 0.5
        colour = self.colours.get(card.card.notebook_id, QColor(tokens.text_muted))
        swatch(painter, area.left() + SIDE, middle, colour)
        places = columns(self._view.width())

        def write(name: str, text: str, token: str, size: int, *, bold: bool = False) -> None:
            left, wide = places[name]
            font = QFont(self._view.font())
            font.setPixelSize(size)
            font.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
            painter.setFont(font)
            painter.setPen(QColor(token))
            short = QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideRight, wide)
            box = QRect(area.left() + left, area.top(), wide, area.height())
            painter.drawText(box, Qt.AlignmentFlag.AlignVCenter, short)

        write("card", card.text, tokens.text, design_scale.BODY)
        write("note", card.note, tokens.text_muted, design_scale.BODY)
        memory = card.memory
        write("stability", stability_text(memory), tokens.text, design_scale.BODY)
        missed = memory.lapses if memory is not None else 0
        write("missed", f"{missed}×" if missed else "-", tokens.text, design_scale.BODY)  # noqa: RUF001
        painter.setOpacity(1.0)
        due = due_text(card.card, self._view.model_.today)
        if card.card.paused:
            write("due", due, tokens.text_muted, design_scale.BODY, bold=True)
        else:
            come = memory is not None and local_day(memory.due) <= self._view.model_.today
            token = tokens.accent if come else tokens.text
            write("due", due, token, design_scale.BODY, bold=come)
        painter.restore()


class CardList(QListView):
    """``opened`` fires for Enter or a double-click, ``menu_requested`` with a global point
    for a right-click, Shift+F10 or the menu key, and ``picked`` when the selection changes."""

    opened = Signal()
    menu_requested = Signal(QPoint)
    picked = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("boxList")
        self.setAccessibleName("Cards")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.model_ = _Cards(self)
        self.setModel(self.model_)
        self.line = _Line(self)
        self.setItemDelegate(self.line)
        self.verticalScrollBar().setSingleStep(LINE)
        self.selectionModel().selectionChanged.connect(lambda *_: self.picked.emit())
        theme_signal().changed.connect(self.viewport().update)

    @property
    def cards(self) -> list[BoxCard]:
        """The cards listed, from top to bottom."""
        return self.model_.cards

    def chosen(self) -> list[BoxCard]:
        """The cards selected, from top to bottom."""
        rows = sorted(index.row() for index in self.selectedIndexes())
        return [self.model_.cards[row] for row in rows]

    def show_cards(
        self, cards: list[BoxCard], today: date, keep: Collection[int], at: int | None, row: int
    ) -> None:
        """List ``cards``, with the ones in ``keep`` (node ids) selected and the keys on
        ``at``. If none of them is listed, the card at ``row``, or the last one."""
        self.selectionModel().blockSignals(True)
        self.model_.show(cards, today)
        rows = [n for n, card in enumerate(cards) if card.node_id in keep]
        if not rows and cards:
            rows = [min(max(row, 0), len(cards) - 1)]
        current = next((n for n in rows if cards[n].node_id == at), rows[0] if rows else None)
        chosen = QItemSelection()
        start = 0
        for n in range(1, len(rows) + 1):  # one range for each run of cards, not one a card
            if n == len(rows) or rows[n] != rows[n - 1] + 1:
                chosen.select(self.model_.index(rows[start], 0), self.model_.index(rows[n - 1], 0))
                start = n
        flags = QItemSelectionModel.SelectionFlag
        if current is not None:
            index = self.model_.index(current, 0)
            self.selectionModel().setCurrentIndex(index, flags.NoUpdate)
            self.selectionModel().select(chosen, flags.ClearAndSelect)
            self.scrollTo(index)
        self.selectionModel().blockSignals(False)
        self.viewport().update()
        self.picked.emit()

    def current_id(self) -> int | None:
        row = self.currentIndex().row()
        return self.model_.cards[row].node_id if 0 <= row < len(self.model_.cards) else None

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key, mods = event.key(), event.modifiers()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and not mods:
            self.opened.emit()
            event.accept()
        elif key == Qt.Key.Key_Escape or shortcuts.matches("undo", event):
            event.ignore()  # the page's
        else:
            super().keyPressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        on_a_card = self.indexAt(event.position().toPoint()).isValid()
        if event.button() is Qt.MouseButton.LeftButton and on_a_card:
            self.opened.emit()
            event.accept()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        if event.reason() is QContextMenuEvent.Reason.Mouse:
            # The press before it has selected the card, unless it was selected already.
            if self.indexAt(event.pos()).isValid():
                self.menu_requested.emit(event.globalPos())
        elif self.currentIndex().isValid():
            box = self.visualRect(self.currentIndex())
            spot = QPoint(TEXT_LEFT, min(box.bottom(), self.viewport().height()))
            self.menu_requested.emit(self.viewport().mapToGlobal(spot))
        event.accept()

    def set_colours(self, colours: dict[int, QColor]) -> None:
        self.line.colours = colours
        self.viewport().update()


class ListHeader(QWidget):
    """``sort_requested(sort)``: a column's name was pressed."""

    sort_requested = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("boxHeader")
        self.setFixedHeight(HEADER)
        self.names = {name: QLabel(name.capitalize(), self) for name in ("card", "note")}
        for label in self.names.values():
            label.setObjectName("boxColumn")
        self.buttons: dict[Sort, NavButton] = {}
        for sort, (name, tip) in SORTS.items():
            button = NavButton(name, self)
            button.setObjectName("boxSort")
            button.setToolTip(tip)
            button.setIconSize(QSize(14, 14))
            button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # the arrow after it
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.clicked.connect(lambda _=False, s=sort: self.sort_requested.emit(s))
            self.buttons[sort] = button

    def show_sort(self, sort: Sort, *, down: bool) -> None:
        for each, button in self.buttons.items():
            name = SORTS[each][0]
            on = each is sort
            button.setProperty("lit", on)
            # The column sorted by is told by its arrow, not by the colour alone.
            arrow = "chevron_down" if down else "chevron_up"
            if on:
                set_icon(button, arrow, "accent", 14)
            else:
                button.setProperty(ICON_PROPERTY, None)
                button.setIcon(QIcon())
            order = "highest first" if down else "lowest first"
            button.setAccessibleName(f"Sort by {name}, now {order}" if on else f"Sort by {name}")
            button.style().unpolish(button)
            button.style().polish(button)
        self._place()

    def _place(self) -> None:
        places = columns(self.width())
        for name, label in self.names.items():
            left, wide = places[name]
            label.setGeometry(left, 0, wide, self.height())
        for sort, button in self.buttons.items():
            left, _ = places[sort.value]
            size = button.sizeHint()
            top = (self.height() - size.height()) // 2
            button.setGeometry(left - 10, top, size.width(), size.height())  # its padding

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place()


def ids_of(cards: Iterable[BoxCard]) -> set[int]:
    return {card.node_id for card in cards}

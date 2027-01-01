"""The list of what is in a diagram (task 9.25): its points and shapes, a polygon with its sides
under it, each with its label at the right. A way to every thing with no aiming, so also with
the keyboard and a screen reader. Shift+click (or Shift+Up/Down) selects a range, Ctrl/Cmd+click
(or Ctrl+Up/Down, then Ctrl+Space) adds one or takes it away."""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import (
    QModelIndex,
    QPersistentModelIndex,
    QRect,
    QRectF,
    QSize,
    Qt,
    Signal,
    Slot,
)
from PySide6.QtGui import QColor, QKeyEvent, QKeySequence, QPainter, QPen, QResizeEvent
from PySide6.QtWidgets import (
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core import geometry as geo
from notes_helper.core.geometry import Diagram, Ref
from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import theme_signal

ROW_HEIGHT: Final = 30
NOTE: Final = Qt.ItemDataRole.UserRole + 1
ICON: Final = Qt.ItemDataRole.UserRole + 2
CHOSEN: Final = Qt.ItemDataRole.UserRole + 3
NAME: Final = Qt.ItemDataRole.UserRole + 4
SEVERAL: Final = Qt.ItemDataRole.UserRole + 5
HIDDEN: Final = Qt.ItemDataRole.UserRole + 6
FAINT: Final = 0.5  # how a shape that is not drawn now is listed
ICONS: Final[dict[type, str]] = {
    geo.Line: "tool_line",
    geo.Polygon: "tool_polygon",
    geo.Circle: "tool_circle",
    geo.Arc: "tool_arc",
    geo.Angle: "tool_angle",
}


def thing_icon(diagram: Diagram, ref: Ref) -> str:
    """The icon of ``ref``, "" for a side."""
    found = geo.item(diagram, ref)
    if isinstance(found, geo.Point):
        if found.made is not None:
            return "point_made"
        return "tool_text" if found.is_text else "tool_point"
    return ICONS.get(type(found), "")


class _Row(QStyledItemDelegate):
    def sizeHint(
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        return QSize(100, ROW_HEIGHT)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        super().paint(painter, option, index)  # its ground; the words are drawn here
        tokens = current_tokens()
        rect: QRect = option.rect
        chosen = bool(index.data(CHOSEN))
        note, sign = index.data(NOTE), index.data(ICON)
        painter.save()
        painter.setOpacity(FAINT if index.data(HIDDEN) else 1.0)
        if sign:
            place = QRect(rect.left() + 8, rect.center().y() - 7, 16, 16)
            icon(sign, tokens.accent if chosen else tokens.text_muted, 16).paint(painter, place)
        font = painter.font()
        font.setPixelSize(design_scale.BODY)
        painter.setFont(font)
        metrics = painter.fontMetrics()
        left = rect.left() + (32 if sign else 54)
        room = rect.right() - 10 - left
        right = metrics.elidedText(note or "", Qt.TextElideMode.ElideRight, room // 2)
        middle = Qt.AlignmentFlag.AlignVCenter
        area = QRect(left, rect.top(), room, rect.height())
        painter.setPen(QColor(tokens.text_muted))
        painter.setOpacity(1.0)
        painter.drawText(area, middle | Qt.AlignmentFlag.AlignRight, right)
        painter.setOpacity(FAINT if index.data(HIDDEN) else 1.0)
        font.setBold(chosen)
        painter.setFont(font)
        room -= metrics.horizontalAdvance(right) + 12
        words = painter.fontMetrics().elidedText(
            index.data(NAME) or "", Qt.TextElideMode.ElideRight, room
        )
        painter.setPen(QColor(tokens.accent if chosen else tokens.text))
        painter.drawText(area, middle | Qt.AlignmentFlag.AlignLeft, words)
        painter.setOpacity(1.0)
        here = option.state & QStyle.StateFlag.State_HasFocus
        if here and (index.data(SEVERAL) or not chosen):  # one selected shows it itself
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(tokens.accent), 1.5))
            corner = design_scale.SMALL
            painter.drawRoundedRect(QRectF(rect).adjusted(1, 1, -1, -1), corner, corner)
        painter.restore()


class ThingsList(QListWidget):
    picked = Signal(object)  # a tuple of Refs, in the order of the list
    opened = Signal()  # Enter: to its settings
    delete_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("diagramList")
        self.setAccessibleName("In the drawing")
        self.setItemDelegate(_Row(self))
        self.setUniformItemSizes(True)
        self.setSelectionMode(QListWidget.SelectionMode.ExtendedSelection)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setMinimumHeight(96)
        self._refs: tuple[Ref, ...] = ()
        self._quiet = False
        self._picking = False  # the change comes from here: the keyboard stays on its row
        self.itemSelectionChanged.connect(self._on_selection)
        theme_signal().changed.connect(self.viewport().update)

    @property
    def refs(self) -> tuple[Ref, ...]:
        return self._refs

    def show_diagram(self, diagram: Diagram, chosen: tuple[Ref, ...]) -> None:
        self._quiet = True
        refs = geo.listed(diagram)
        while self.count() > len(refs):
            self.takeItem(self.count() - 1)
        while self.count() < len(refs):
            self.addItem(QListWidgetItem())
        for i, one in enumerate(refs):
            item = self.item(i)
            name, note = geo.ref_name(diagram, one), geo.ref_note(diagram, one)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, f"{name}, {note}" if note else name)
            item.setData(NAME, name)
            item.setData(NOTE, note)
            item.setData(ICON, thing_icon(diagram, one))
            item.setData(CHOSEN, one in chosen)
            item.setData(HIDDEN, not one.point and geo.is_hidden(diagram, one))
            item.setData(SEVERAL, len(chosen) > 1)
        self._refs = refs
        rows = [i for i, one in enumerate(refs) if one in chosen]
        elsewhere = not self._picking and len(rows) == 1 and self.currentRow() != rows[0]
        if rows != self._rows() or elsewhere:
            self._select(rows)
        if len(rows) == 1 and not self._picking:
            self.scrollToItem(self.item(rows[0]))
        self._quiet = False

    def _rows(self) -> list[int]:
        return sorted(index.row() for index in self.selectedIndexes())

    def _select(self, rows: list[int]) -> None:
        """Selected elsewhere, so a range starts at the first of ``rows`` from now on. With
        none, the keyboard stays where it was."""
        self.clearSelection()
        if rows:
            self.setCurrentIndex(self.model().index(rows[0], 0))
        for row in rows[1:]:
            self.item(row).setSelected(True)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if self.currentItem() is not None:  # the settings below took some of the room
            self.scrollToItem(self.currentItem())

    @Slot()
    def _on_selection(self) -> None:
        if self._quiet:
            return
        self._picking = True
        self.picked.emit(tuple(self._refs[row] for row in self._rows()))
        self._picking = False

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.delete_requested.emit()
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.opened.emit()
        elif event.matches(QKeySequence.StandardKey.SelectAll):
            event.ignore()  # the pop-up's: not each side again beside its polygon
        else:
            super().keyPressEvent(event)

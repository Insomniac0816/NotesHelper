"""What links to a heading (task 9.9): a small chip under it, such as "3 links", which opens the
list of the rows with those links. Closed at first.

A ``NodeRow`` shows it as its panel. In the list, Up and Down move, Enter or a click goes to the
row (``chosen``) and Escape closes it. ``left`` asks for the keyboard to go back to the heading.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from PySide6.QtCore import QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QEnterEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
)
from PySide6.QtWidgets import QAbstractButton, QWidget

from notes_helper.core.design_scale import BODY, HINT, MEDIUM, SMALL, pill
from notes_helper.core.links import Backlink, count_text, place_name
from notes_helper.ui.icons import icon
from notes_helper.ui.theme import current_tokens

CHIP: Final = 24
GAP: Final = 6
BELOW: Final = 4  # room under the chip or the list
ROOM: Final = CHIP + BELOW  # the panel's height while it is closed
PAD: Final = 6  # inside the list's border
ENTRY: Final = 46
SHOWN: Final = 8  # more than this many: the rest behind "Show all"


def _font(widget: QWidget, size: int) -> QFont:
    font = QFont(widget.font())
    font.setPixelSize(size)
    return font


class _Button(QAbstractButton):
    """Painted by hand, pressed by Enter as by Space, its keys the panel's."""

    def __init__(self, panel: BacklinksPanel) -> None:
        super().__init__(panel)
        self.panel = panel
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier:
            super().keyPressEvent(event)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.panel.step(self, -1 if key == Qt.Key.Key_Up else 1)
        elif key == Qt.Key.Key_Escape:
            self.panel.escape()
        else:
            super().keyPressEvent(event)

    def _painter(self) -> QPainter:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        return painter


class _Chip(_Button):
    def width_needed(self) -> int:
        return 52 + QFontMetrics(_font(self, HINT)).horizontalAdvance(self.text())

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = self._painter()
        try:
            focused = self.hasFocus()
            painter.setPen(QPen(QColor(tokens.accent if focused else tokens.border), 1.0))
            open_ = self.panel.is_open
            painter.setBrush(QColor(tokens.accent_soft if open_ else tokens.surface_raised))
            shape = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            painter.drawRoundedRect(shape, pill(shape.height()), pill(shape.height()))
            top = (self.height() - 14) // 2
            painter.drawPixmap(10, top, icon("link", tokens.text_muted, 14).pixmap(14, 14))
            chevron = "chevron_down" if open_ else "chevron_right"
            right = self.width() - 24
            painter.drawPixmap(right, top, icon(chevron, tokens.text_muted, 14).pixmap(14, 14))
            painter.setFont(_font(self, HINT))
            painter.setPen(QColor(tokens.text))
            place = QRect(28, 0, right - 28, self.height())
            painter.drawText(place, Qt.AlignmentFlag.AlignVCenter, self.text())
        finally:
            painter.end()


class _Entry(_Button):
    def __init__(self, panel: BacklinksPanel, link: Backlink | None, text: str) -> None:
        super().__init__(panel)
        self.link = link  # None: "Show all"
        self.setText(text)
        self.setAccessibleName(text)

    def enterEvent(self, event: QEnterEvent) -> None:
        self.update()

    def leaveEvent(self, event: object) -> None:
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = self._painter()
        try:
            if self.hasFocus() or self.underMouse():
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(tokens.accent_soft))
                painter.drawRoundedRect(self.rect(), SMALL, SMALL)
            inner = self.rect().adjusted(10, 4, -10, -4)
            middle = Qt.AlignmentFlag.AlignVCenter
            link = self.link
            if link is None:
                painter.setFont(_font(self, HINT))
                painter.setPen(QColor(tokens.accent))
                painter.drawText(inner, middle, self.text())
                return
            half = inner.height() // 2
            hint = _font(self, HINT)
            painter.setFont(hint)
            painter.setPen(QColor(tokens.text_muted))
            place = QFontMetrics(hint).elidedText(
                self.panel.place(link), Qt.TextElideMode.ElideRight, inner.width()
            )
            painter.drawText(QRect(inner.left(), inner.top(), inner.width(), half), middle, place)
            body = _font(self, BODY)
            painter.setFont(body)
            metrics = QFontMetrics(body)
            x, right = inner.left(), inner.right() + 1
            for part, colour in (
                (link.before, tokens.text),
                (link.title, tokens.accent),
                (link.after, tokens.text),
            ):
                if not part or x >= right:
                    continue
                shown = metrics.elidedText(part, Qt.TextElideMode.ElideRight, right - x)
                painter.setPen(QColor(colour))
                painter.drawText(QRect(x, inner.top() + half, right - x, half), middle, shown)
                if shown != part:
                    break
                x += metrics.horizontalAdvance(part)
        finally:
            painter.end()


class BacklinksPanel(QWidget):
    chosen = Signal(object)  # Backlink: go to its row
    opened = Signal(bool)
    resized = Signal()
    left = Signal()

    def __init__(
        self, links: Sequence[Backlink], notebook_id: int, *, open_: bool, inset: int = 0
    ) -> None:
        super().__init__()
        self._inset = inset  # room at each side, inside the outline of edit mode
        self.setObjectName("backlinks")
        self._links: tuple[Backlink, ...] = ()
        self._notebook_id = notebook_id
        self._open = open_
        self._all = False
        self.entries: list[_Entry] = []
        self.chip = _Chip(self)
        self.chip.clicked.connect(self.toggle)
        self.set_links(links)

    @property
    def is_open(self) -> bool:
        return self._open

    def place(self, link: Backlink) -> str:
        if link.notebook_id == self._notebook_id:
            return link.note
        return place_name(link.notebook, link.note)

    def set_links(self, links: Sequence[Backlink]) -> None:
        if tuple(links) == self._links:
            return
        self._links = tuple(links)
        text = count_text(len(self._links))
        self.chip.setText(text)
        self.chip.setAccessibleName(f"{text} to this")
        self._fill()

    def _fill(self) -> None:
        focused = next((i for i, entry in enumerate(self.entries) if entry.hasFocus()), None)
        for entry in self.entries:
            entry.hide()
            entry.deleteLater()
        self.entries = []
        if self._open:
            few = len(self._links) if self._all or len(self._links) <= SHOWN + 1 else SHOWN
            for link in self._links[:few]:
                text = f"{self.place(link)}: {link.before}{link.title}{link.after}"
                entry = _Entry(self, link, text)
                entry.clicked.connect(lambda _=False, to=link: self.chosen.emit(to))
                self.entries.append(entry)
            if few < len(self._links):
                more = _Entry(self, None, f"Show all {len(self._links):,}")
                more.clicked.connect(self._show_all)
                self.entries.append(more)
            for entry in self.entries:
                entry.show()
        self.chip.setAccessibleDescription("expanded" if self._open else "collapsed")
        self._arrange()
        if focused is not None:
            place = min(focused, len(self.entries) - 1)
            (self.entries[place] if self.entries else self.chip).setFocus()
        self.updateGeometry()
        self.update()
        self.resized.emit()

    def _show_all(self) -> None:
        at = len(self.entries) - 1
        self._all = True
        self._fill()
        self.entries[at].setFocus()

    def toggle(self) -> None:
        self.set_open(not self._open)

    def set_open(self, open_: bool) -> None:
        """Open the list, with the keyboard on its first row, or close it."""
        if open_ != self._open:
            self._open, self._all = open_, False
            self._fill()
            self.opened.emit(open_)
        if open_:
            self.entries[0].setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self.left.emit()

    def escape(self) -> None:
        if self._open:
            self.set_open(False)
        else:
            self.left.emit()

    def step(self, button: _Button, by: int) -> None:
        """Up or Down: the entry above or below; over the first one, the heading."""
        order: list[_Button] = [self.chip, *self.entries]
        at = order.index(button) + by
        if at <= 0:
            self.left.emit()
        elif at < len(order):
            order[at].setFocus(Qt.FocusReason.OtherFocusReason)

    # Layout

    def _entry_height(self, entry: _Entry) -> int:
        return ENTRY if entry.link is not None else ENTRY - 14

    def _list_height(self) -> int:
        return sum(self._entry_height(entry) for entry in self.entries) + 2 * PAD

    def sizeHint(self) -> QSize:
        height = ROOM + (GAP + self._list_height() if self._open else 0)
        return QSize(max(self.width(), 200), height)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._arrange()

    def _arrange(self) -> None:
        left, width = self._inset, self.width() - 2 * self._inset
        self.chip.setGeometry(left, 0, min(self.chip.width_needed(), max(width, 80)), CHIP)
        y = CHIP + GAP + PAD
        for entry in self.entries:
            height = self._entry_height(entry)
            entry.setGeometry(left + PAD, y, max(width - 2 * PAD, 10), height)
            y += height

    def paintEvent(self, event: QPaintEvent) -> None:
        if not self._open:
            return
        tokens = current_tokens()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(QColor(tokens.border), 1.0))
            painter.setBrush(QColor(tokens.surface))
            width = self.width() - 2 * self._inset
            box = QRectF(self._inset, CHIP + GAP, width, self._list_height())
            painter.drawRoundedRect(box.adjusted(0.5, 0.5, -0.5, -0.5), MEDIUM, MEDIUM)
        finally:
            painter.end()

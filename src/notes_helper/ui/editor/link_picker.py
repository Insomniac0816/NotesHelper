"""The list that opens as ``[[`` is typed (task 9.9): the headings, chapters and blocks to link
to, those of this note first, then of its notebook. Those of other notebooks come last, and only
once something is typed. A group with more than it shows says how many more.

The keyboard stays in the row: what is typed there after the brackets narrows the list down, and
the text box passes on Up, Down and Enter (``InlineEditor``). A click on an entry picks it too.
The list is a child of the window, over the page: a window of its own would take the keyboard.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from PySide6.QtCore import QEvent, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QMouseEvent, QPainter, QPaintEvent
from PySide6.QtWidgets import QFrame, QScrollArea, QVBoxLayout, QWidget

from notes_helper.core.design_scale import BODY, HINT, SMALL
from notes_helper.core.links import Choices, LinkTarget, place_name
from notes_helper.ui.theme import current_tokens

Group = tuple[str, Choices]
THIS_NOTE, THIS_NOTEBOOK, OTHERS = "This note", "This notebook", "Other notebooks"
NO_MATCH_TEXT: Final = "No heading or block has this title."
NONE_HERE_TEXT: Final = "No headings in this notebook yet. Type to search the others."
WIDTH: Final = 420
MAX_HEIGHT: Final = 320
HEAD: Final = 26
ENTRY: Final = 32
PAD: Final = 8


def more_text(count: int) -> str:
    return f"{count} more, keep typing"


def _height(groups: Sequence[Group]) -> int:
    shown = [found for _, found in groups if found.targets]
    lines = len(shown) + sum(1 for found in shown if found.more)
    return lines * HEAD + sum(len(found.targets) for found in shown) * ENTRY


def place_text(target: LinkTarget, notebook_id: int) -> str:
    """Where the row is, for a note of notebook ``notebook_id``."""
    if target.notebook_id == notebook_id:
        return target.note
    return place_name(target.notebook, target.note)


class _Entries(QWidget):
    """The titles of the groups and their entries, painted."""

    chosen = Signal(object)  # LinkTarget
    current_changed = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._notebook_id = 0
        self._heads: list[tuple[QRect, str]] = []  # the lines that cannot be picked
        self.nothing_text = NO_MATCH_TEXT
        self.targets: list[LinkTarget] = []
        self.rects: list[QRect] = []
        self.current = 0

    def show_groups(self, groups: Sequence[Group], notebook_id: int, width: int) -> None:
        self._notebook_id = notebook_id
        self._heads, self.targets, self.rects, self.current = [], [], [], 0
        y = 0
        for title, found in groups:
            if not found.targets:
                continue
            self._heads.append((QRect(0, y, width, HEAD), title))
            y += HEAD
            for target in found.targets:
                self.targets.append(target)
                self.rects.append(QRect(0, y, width, ENTRY))
                y += ENTRY
            if found.more:
                self._heads.append((QRect(0, y, width, HEAD), more_text(found.more)))
                y += HEAD
        if not self.targets:
            self._heads.append((QRect(0, 0, width, ENTRY), self.nothing_text))
            y = ENTRY
        self.setFixedSize(width, y)
        self.current_changed.emit()
        self.update()

    @property
    def lines(self) -> list[str]:
        """The titles of the groups and the lines that say how many more there are."""
        return [text for _, text in self._heads]

    def set_current(self, index: int) -> None:
        if index != self.current and 0 <= index < len(self.targets):
            self.current = index
            self.current_changed.emit()
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        body, hint = QFont(self.font()), QFont(self.font())
        body.setPixelSize(BODY)
        hint.setPixelSize(HINT)
        middle = Qt.AlignmentFlag.AlignVCenter
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setFont(hint)
            painter.setPen(QColor(tokens.text_muted))
            for rect, title in self._heads:
                painter.drawText(rect.adjusted(PAD, 0, -PAD, 0), middle, title)
            for index, (rect, target) in enumerate(zip(self.rects, self.targets, strict=True)):
                if index == self.current:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(tokens.accent_soft))
                    painter.drawRoundedRect(rect, SMALL, SMALL)
                inner = rect.adjusted(PAD, 0, -PAD, 0)
                painter.setFont(hint)
                painter.setPen(QColor(tokens.text_muted))
                metrics = QFontMetrics(hint)
                place = metrics.elidedText(
                    place_text(target, self._notebook_id),
                    Qt.TextElideMode.ElideRight,
                    inner.width() // 2,
                )
                painter.drawText(inner, middle | Qt.AlignmentFlag.AlignRight, place)
                room = inner.width() - metrics.horizontalAdvance(place) - 2 * PAD
                painter.setFont(body)
                painter.setPen(QColor(tokens.text))
                title = QFontMetrics(body).elidedText(
                    target.title, Qt.TextElideMode.ElideRight, room
                )
                painter.drawText(inner, middle, title)
        finally:
            painter.end()

    def _at(self, point: QPoint) -> int | None:
        return next((i for i, rect in enumerate(self.rects) if rect.contains(point)), None)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        index = self._at(event.position().toPoint())
        if index is not None:
            self.set_current(index)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()  # not to the page under the list

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        index = self._at(event.position().toPoint())
        if event.button() == Qt.MouseButton.LeftButton and index is not None:
            self.chosen.emit(self.targets[index])
        event.accept()


class LinkPicker(QFrame):
    chosen = Signal(object)  # LinkTarget

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("linkPicker")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setAccessibleName("Link to")
        self.entries = _Entries()
        self.entries.chosen.connect(self.chosen)
        self.entries.current_changed.connect(self._current_changed)
        self._area = QScrollArea()
        self._area.setObjectName("linkPickerArea")
        self._area.setFrameShape(QFrame.Shape.NoFrame)
        self._area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._area.setWidget(self.entries)
        self._area.viewport().setAutoFillBackground(False)
        self.entries.setAutoFillBackground(False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.addWidget(self._area)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.hide()

    @property
    def targets(self) -> list[LinkTarget]:
        return self.entries.targets

    @property
    def current(self) -> LinkTarget | None:
        entries = self.entries
        return entries.targets[entries.current] if entries.targets else None

    def show_groups(self, groups: Sequence[Group], notebook_id: int, *, typed: bool) -> None:
        """``typed``: whether the groups are what fits something typed after the brackets."""
        tall = _height(groups) > MAX_HEIGHT - 14
        self.entries.nothing_text = NO_MATCH_TEXT if typed else NONE_HERE_TEXT
        bar = self._area.verticalScrollBar().sizeHint().width() if tall else 0
        self.entries.show_groups(groups, notebook_id, WIDTH - 14 - bar)
        self._area.verticalScrollBar().setValue(0)

    def step(self, by: int) -> None:
        """Up or Down: the entry above or below, round from the last to the first."""
        count = len(self.entries.targets)
        if count:
            self.entries.set_current((self.entries.current + by) % count)

    def _current_changed(self) -> None:
        entries = self.entries
        if entries.targets:
            rect = entries.rects[entries.current]
            above = HEAD if entries.current == 0 else 0
            self._area.ensureVisible(0, rect.top() - above, 0, 0)
            last = entries.current == len(entries.targets) - 1
            bottom = entries.height() - 1 if last else rect.bottom()  # with the line under it
            self._area.ensureVisible(0, bottom, 0, 0)
            self.setAccessibleDescription(entries.targets[entries.current].title)
        else:
            self.setAccessibleDescription(entries.nothing_text)

    def sizeHint(self) -> QSize:
        return QSize(WIDTH, min(self.entries.height() + 14, MAX_HEIGHT))

    def show_at(self, cursor: QRect) -> None:
        """Under ``cursor`` (global), or above it if the window has more room there."""
        window = self.parentWidget()
        if window is None:
            return
        spot = QRect(window.mapFromGlobal(cursor.topLeft()), cursor.size())
        size = self.sizeHint()
        below = window.height() - spot.bottom() - 12
        height = size.height()
        if height <= below or below >= spot.top():
            height = min(height, max(below, ENTRY + 14))
            y = spot.bottom() + 6
        else:
            height = min(height, spot.top() - 12)
            y = spot.top() - 6 - height
        x = max(min(spot.left(), window.width() - size.width() - 8), 8)
        self.setGeometry(x, y, size.width(), height)
        self.show()
        self.raise_()

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Wheel:  # at its end: not to the page under the list
            event.accept()
            return True
        return super().event(event)

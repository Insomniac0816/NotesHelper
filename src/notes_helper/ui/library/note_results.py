"""The Notebooks screen's "In your notes" list (task 8.23, ``docs/design/Notebooks — Search
in notes.svg``): the rows of every note that hold what is typed in the search bar.

One card for each note, with its title, its notebook and its matching rows, the words
marked. A row is one line, cut so that a marked word always shows; a very short one is followed
by the heading it is under, muted (task 9.3). "n more in this note"
stands for the rows not listed and opens the note at the next of them.

Up and Down go from row to row; Enter, Space or a click opens one (``chosen``). Down on the
last row does nothing; Up on the first asks to leave the list (``left_at_top``).
"""

from __future__ import annotations

from typing import Final

from PySide6.QtCore import QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QEnterEvent,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.model import NodeType
from notes_helper.core.note_search import FoundNote, FoundNotes, FoundRow, found_label, mark
from notes_helper.ui.icons import icon
from notes_helper.ui.library.notebook_card import ElidedLabel
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import theme_signal

HEADING_TEXT: Final = "In your notes"
BOARD_TEXT: Final = "concept map"  # after the notebook's name, for a board (task 8.11)
ROW_HEIGHT: Final = 36
PADDING: Final = 12  # inside a row, left and right
ICON_SIZE: Final = 18
BEFORE_HEADING: Final = "  ·  "  # between a very short row and the heading above it
TYPE_ICONS: Final = {
    NodeType.IMAGE: "image",
    NodeType.TABLE: "view_notes",
    NodeType.EQUATION: "equation",
}


def end_text(found: FoundNotes) -> str:
    """The line under the list when whole notes are left out of it, else empty."""
    if len(found.notes) == found.note_total:
        return ""
    return f"Showing {found.shown:,} of {found.total:,}. Add another word to narrow it down."


def cut_line(
    text: str, spans: tuple[tuple[int, int], ...], metrics: QFontMetrics, width: int
) -> tuple[str, list[tuple[int, int]]]:
    """``text`` on one line, cut with "…" to fit ``width`` with its first marked word in
    view, and where ``spans`` are in the result."""
    line = text.replace("\n", " ")
    dropped = 0
    if spans and metrics.horizontalAdvance(line) > width:
        start, length = spans[0]
        if metrics.horizontalAdvance(line[: start + length] + "…") > width:
            before = metrics.elidedText(line[:start], Qt.TextElideMode.ElideLeft, width // 3)
            if before != line[:start]:
                dropped = start - len(before)  # the "…" takes the place of a character
                line = before + line[start:]
    shown = metrics.elidedText(line, Qt.TextElideMode.ElideRight, width)
    kept = len(shown) if shown == line else len(shown) - 1
    places = []
    for start, length in spans:
        first, last = max(start - dropped, 0), min(start - dropped + length, kept)
        if last > first:
            places.append((first, last - first))
    return shown, places


class ResultRow(QWidget):
    """One matching row, or "n more in this note" (``more`` above 0). ``row`` is the row it
    opens and ``find_text`` what the note's find box then gets."""

    chosen = Signal(object)  # itself
    stepped = Signal(object, int)  # itself, -1 (Up) or 1 (Down)

    def __init__(
        self,
        note: FoundNote,
        row: FoundRow,
        query: str,
        more: int = 0,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("noteResult")
        self.note = note
        self.row = row
        self.more = more
        marked = mark(row.text, query)
        self.find_text = marked.find or query.strip()
        self._spans = marked.spans
        self._pressed = False
        self.setFixedHeight(ROW_HEIGHT)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        page = f", page {row.source_page}" if row.source_page is not None else ""
        under = f", under {row.heading}" if row.heading else ""
        self.setAccessibleName(
            f"{self.text()}, in {note.title}" if more else f"{row.text}{under}, {note.title}{page}"
        )

    @property
    def key(self) -> tuple[int, int, bool]:
        """What it is, to find it again in a new list."""
        return self.note.note_id, self.row.node_id, self.more > 0

    def text(self) -> str:
        return f"{self.more:,} more in this note" if self.more else self.row.text

    def shown_text(self) -> tuple[str, list[tuple[int, int]]]:
        """The line as drawn, and where its marks are."""
        if self.more:
            return self.text(), []
        left, right = self._sides()
        return cut_line(self.row.text, self._spans, self.fontMetrics(), right - left)

    def shown_heading(self) -> str:
        """What is drawn after the line: the heading above a very short row, cut to fit."""
        if self.more or not self.row.heading:
            return ""
        left, right = self._sides()
        metrics = self.fontMetrics()
        room = right - left - metrics.horizontalAdvance(self.shown_text()[0])
        text = f"{BEFORE_HEADING}{self.row.heading}"
        shown = metrics.elidedText(text, Qt.TextElideMode.ElideRight, room)
        return shown if len(shown) > len(BEFORE_HEADING) + 1 else ""  # not just "·…"

    def _whole(self) -> str:
        """The row as it would show with room for all of it."""
        return self.row.text + (f"{BEFORE_HEADING}{self.row.heading}" if self.row.heading else "")

    def _page(self) -> str:
        page = self.row.source_page
        return "" if self.more or page is None else f"p. {page}"

    def _sides(self) -> tuple[int, int]:
        """Where the text starts and has to end."""
        left, right = PADDING, self.width() - PADDING
        if not self.more and self.row.type in TYPE_ICONS:
            left += ICON_SIZE + 8
        if page := self._page():
            right -= self.fontMetrics().horizontalAdvance(page) + 24
        return left, max(right, left)

    def sizeHint(self) -> QSize:
        return QSize(200, ROW_HEIGHT)

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        if self.hasFocus():
            painter.setPen(QPen(QColor(tokens.accent), 2))
            painter.setBrush(QColor(tokens.accent_soft))
            painter.drawRoundedRect(box, design_scale.MEDIUM, design_scale.MEDIUM)
        elif self.underMouse():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.surface_raised))
            painter.drawRoundedRect(box, design_scale.MEDIUM, design_scale.MEDIUM)
        metrics = self.fontMetrics()
        left, _ = self._sides()
        name = None if self.more else TYPE_ICONS.get(self.row.type)
        if name is not None:
            place = QRectF(PADDING, (ROW_HEIGHT - ICON_SIZE) / 2, ICON_SIZE, ICON_SIZE)
            icon(name, tokens.text_muted, ICON_SIZE).paint(painter, place.toRect())
        shown, places = self.shown_text()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.match_bg))
        for start, length in places:
            x = left + metrics.horizontalAdvance(shown[:start])
            wide = metrics.horizontalAdvance(shown[: start + length]) + left - x
            high = metrics.height() + 2
            mark = QRectF(x - 1, (ROW_HEIGHT - high) / 2, wide + 2, high)
            painter.drawRoundedRect(mark, design_scale.TINY, design_scale.TINY)
        baseline = (ROW_HEIGHT + metrics.ascent() - metrics.descent()) // 2
        painter.setPen(QColor(tokens.accent if self.more else tokens.text))
        painter.drawText(left, baseline, shown)
        if heading := self.shown_heading():
            painter.setPen(QColor(tokens.text_muted))
            painter.drawText(left + metrics.horizontalAdvance(shown), baseline, heading)
        if page := self._page():
            painter.setPen(QColor(tokens.text_muted))
            painter.drawText(
                self.width() - PADDING - metrics.horizontalAdvance(page), baseline, page
            )
        painter.end()

    def enterEvent(self, event: QEnterEvent) -> None:
        shown = self.shown_text()[0] + self.shown_heading()
        self.setToolTip("" if self.more or shown == self._whole() else self._whole())
        self.update()
        super().enterEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        self._pressed = event.button() is Qt.MouseButton.LeftButton
        event.accept()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        pressed, self._pressed = self._pressed, False
        event.accept()
        if pressed and self.rect().contains(event.position().toPoint()):
            self.chosen.emit(self)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.chosen.emit(self)
        elif key in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            self.stepped.emit(self, 1 if key == Qt.Key.Key_Down else -1)
        else:
            super().keyPressEvent(event)
            return
        event.accept()


class _TitleLabel(ElidedLabel):
    """A note's title, as wide as it is, or cut to what the notebook's name leaves."""

    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Preferred)

    def sizeHint(self) -> QSize:
        wide = self.fontMetrics().horizontalAdvance(self.full_text()) + 4
        return QSize(wide, super().sizeHint().height())

    def minimumSizeHint(self) -> QSize:
        return QSize(80, super().minimumSizeHint().height())


class NoteCard(QFrame):
    """One note: its title, its notebook, and its rows."""

    def __init__(self, note: FoundNote, query: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("noteResultCard")
        self.note = note
        self.title_label = _TitleLabel(note.title)
        self.title_label.setObjectName("noteResultTitle")
        self.title_label.setTextFormat(Qt.TextFormat.PlainText)
        self.notebook_label = QLabel()
        self.notebook_label.setObjectName("noteResultNotebook")
        self.notebook_label.setFixedHeight(26)  # QSS drops the rounding past half the height
        self.notebook_label.setTextFormat(Qt.TextFormat.PlainText)
        name = self.notebook_label.fontMetrics().elidedText(
            note.notebook, Qt.TextElideMode.ElideRight, 260
        )
        self.notebook_label.setText(f"{name} · {BOARD_TEXT}" if note.board else name)
        self.notebook_label.setToolTip(note.notebook if name != note.notebook else "")
        head = QHBoxLayout()
        head.setContentsMargins(PADDING, 0, PADDING, 0)
        head.setSpacing(14)
        head.addWidget(self.title_label)
        head.addWidget(self.notebook_label)
        head.addStretch(1)
        self.rows = [ResultRow(note, row, query) for row in note.rows]
        if note.next_row is not None:
            self.rows.append(ResultRow(note, note.next_row, query, note.more))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 14, 12, 10)
        layout.setSpacing(0)
        layout.addLayout(head)
        layout.addSpacing(8)
        for row in self.rows:
            layout.addWidget(row)


class NoteResults(QWidget):
    """The whole list. Hidden while there is nothing to list."""

    chosen = Signal(int, int, int, str)  # notebook, note, node, text for the find box
    left_at_top = Signal()
    row_focused = Signal(object)  # a ``ResultRow`` the keyboard reached: scroll to it

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("noteResults")
        self.found = FoundNotes()
        self.cards: list[NoteCard] = []
        self._opened: tuple[int, int, bool] | None = None  # the row last opened
        self.heading = QLabel(HEADING_TEXT)
        self.heading.setObjectName("noteResultsHeading")
        self.count_pill = QLabel()
        self.count_pill.setObjectName("noteResultsCount")
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(12)
        head.addWidget(self.heading)
        head.addWidget(self.count_pill)
        head.addStretch(1)
        self.end_label = QLabel()
        self.end_label.setObjectName("noteResultsEnd")
        self.end_label.setProperty("role", "muted")
        self._cards_layout = QVBoxLayout()
        self._cards_layout.setContentsMargins(0, 0, 0, 0)
        self._cards_layout.setSpacing(14)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 24)
        layout.setSpacing(14)
        layout.addLayout(head)
        layout.addLayout(self._cards_layout)
        layout.addWidget(self.end_label, 0, Qt.AlignmentFlag.AlignHCenter)
        self.hide()
        theme_signal().changed.connect(self._repaint)

    def rows(self) -> list[ResultRow]:
        """Every row of the list, from the top."""
        return [row for card in self.cards for row in card.rows]

    def set_found(self, found: FoundNotes, query: str) -> None:
        """List ``found``. A row that had the focus keeps it, or passes it to the row in
        its place."""
        focused = QApplication.focusWidget()
        before = self.rows()
        index = (
            before.index(focused) if isinstance(focused, ResultRow) and focused in before else None
        )
        key = before[index].key if index is not None else None
        for card in self.cards:
            self._cards_layout.removeWidget(card)
            card.hide()
            card.deleteLater()
        self.found = found
        self.cards = [NoteCard(note, query, self) for note in found.notes]
        for card in self.cards:
            self._cards_layout.addWidget(card)
            card.show()
            for row in card.rows:
                row.chosen.connect(self._on_chosen)
                row.stepped.connect(self._on_stepped)
        self.count_pill.setText(found_label(found))
        end = end_text(found)
        self.end_label.setText(end)
        self.end_label.setVisible(bool(end))
        self.setVisible(bool(self.cards))
        if index is not None:
            rows = self.rows()
            same = next((row for row in rows if row.key == key), None)
            if same is not None or rows:
                self.focus_row(same or rows[min(index, len(rows) - 1)])
            else:
                self.left_at_top.emit()

    def focus_row(self, row: ResultRow) -> None:
        row.setFocus(Qt.FocusReason.OtherFocusReason)
        self.row_focused.emit(row)

    def focus_first(self) -> bool:
        """The keyboard to the first row. False if the list is empty."""
        rows = self.rows()
        if not rows:
            return False
        self.focus_row(rows[0])
        return True

    def opened_row(self) -> ResultRow | None:
        """The row last opened, if it is still listed."""
        return next((row for row in self.rows() if row.key == self._opened), None)

    @Slot(object)
    def _on_chosen(self, row: ResultRow) -> None:
        self._opened = row.key
        note = row.note
        self.chosen.emit(note.notebook_id, note.note_id, row.row.node_id, row.find_text)

    @Slot(object, int)
    def _on_stepped(self, row: ResultRow, step: int) -> None:
        rows = self.rows()
        index = rows.index(row) + step
        if index < 0:
            self.left_at_top.emit()
        elif index < len(rows):
            self.focus_row(rows[index])

    @Slot()
    def _repaint(self) -> None:
        for row in self.rows():
            row.update()

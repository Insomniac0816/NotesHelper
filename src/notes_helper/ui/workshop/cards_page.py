"""One notebook's flashcards in the Workshop (task 8.8, ``docs/design/Workshop —
Flashcards.svg``): how many cards it has and how many are due, and a row for each note with
its own numbers and Drill. A notebook with no cards says how to make one.

The page only shows and asks (``drill_requested``): the Workshop screen starts the drill.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date, datetime
from typing import Final

from PySide6.QtCore import QEvent, Qt, Signal
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.flashcards import (
    DEFAULT_RULES,
    CardRow,
    DueCount,
    Rules,
    count_by_note,
    count_due,
    day_text,
    local_day,
)
from notes_helper.core.model import Note
from notes_helper.ui.library.notebook_card import ElidedLabel
from notes_helper.ui.reader.note_nav import NavButton
from notes_helper.ui.shortcuts import tip_keys
from notes_helper.ui.workshop.picture import PictureLabel

NO_CARDS_TEXT: Final = "No cards yet"
HOW_TEXT: Final = "In a note, go to a row that has its answer under it, then press"
HOW_MENU_TEXT: Final = "or right-click it."
WHAT_TEXT: Final = "The row is the question, and the rows under it are the answer."
DRILL_TEXT: Final = "Drill"
NOTE_ROW_HEIGHT: Final = 64
DUE_WIDTH: Final = 170  # the column with "12 due" or "Next: 3 tomorrow"


def cards_text(count: int) -> str:
    return "1 card" if count == 1 else f"{count} cards"


def summary_text(count: DueCount, today: date, paused: int = 0) -> str:
    """ "48 cards · 12 due, 3 of them new · 5 more tomorrow · 2 paused"."""
    due = f"{count.due} due" if count.due else "none due"
    if count.new:
        due += f", {count.new} of them new" if count.new < count.due else ", all new"
    parts = [cards_text(count.cards), due]
    if count.next_day is not None:
        more = " more" if count.due else ""
        parts.append(f"{count.next_count}{more} {on_day(count.next_day, today)}")
    if paused:
        parts.append(f"{paused} paused")
    return "  ·  ".join(parts)


def on_day(day: date, today: date) -> str:
    text = day_text(day, today)
    return text if text == "tomorrow" else f"on {text}"


def next_text(count: DueCount, today: date, *, number: bool = True) -> str:
    """ "Next: 3 tomorrow", or with no ``number`` "Next: tomorrow"; "" if none is to come."""
    if count.next_day is None:
        return ""
    if number:
        return f"Next: {count.next_count} {on_day(count.next_day, today)}"
    return f"Next: {day_text(count.next_day, today)}"


class DueLabel(QWidget):
    """ "12 due" in a pill, or when the next cards come; at the right of its column."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("dueColumn")
        self.setFixedWidth(DUE_WIDTH)
        self.label = QLabel()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        row.addWidget(self.label, 0, Qt.AlignmentFlag.AlignVCenter)

    def show_count(self, count: DueCount, today: date, *, number: bool = True) -> None:
        text = f"{count.due} due" if count.due else next_text(count, today, number=number)
        self.label.setText(text)
        self.label.setProperty("role", "duePill" if count.due else "muted")
        style = self.label.style()
        style.unpolish(self.label)
        style.polish(self.label)
        # Without this a label that turns into a pill keeps the size of plain text.
        QApplication.sendEvent(self.label, QEvent(QEvent.Type.StyleChange))
        self.label.updateGeometry()
        self.label.setVisible(bool(text))


class NoteRow(QFrame):
    """A note of the notebook: its cards, how many are due, and Drill. ``paused``: its cards
    that are paused, which are not among those of ``count``."""

    def __init__(self, note: Note, count: DueCount, today: date, paused: int = 0) -> None:
        super().__init__()
        self.setObjectName("cardNoteRow")
        self.note_id = note.id
        self.setFixedHeight(NOTE_ROW_HEIGHT)
        self.name_label = ElidedLabel(note.title)
        self.name_label.setProperty("role", "cardTitle" if count.cards else "muted")
        text = cards_text(count.cards) if count.cards else NO_CARDS_TEXT
        if not count.cards and paused:
            text = f"{cards_text(paused)} paused"
        self.cards_label = QLabel(text)
        self.cards_label.setProperty("role", "muted")
        self.due = DueLabel()
        self.due.show_count(count, today, number=False)
        self.drill_button = NavButton(DRILL_TEXT)
        self.drill_button.setObjectName("drillButton")
        self.drill_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.drill_button.setToolTip(f"Go through every card of {note.title}")
        self.drill_button.setAccessibleName(f"Drill {note.title}, {cards_text(count.cards)}")
        row = QHBoxLayout(self)
        row.setContentsMargins(20, 0, 14, 0)
        row.setSpacing(14)
        row.addWidget(PictureLabel("view_notes", 22))
        row.addWidget(self.name_label, 1)
        row.addWidget(self.cards_label)
        row.addWidget(self.due)
        row.addWidget(self.drill_button)
        for widget in (self.due, self.drill_button):
            policy = widget.sizePolicy()
            policy.setRetainSizeWhenHidden(True)  # the numbers of every row stay in line
            widget.setSizePolicy(policy)
            widget.setVisible(bool(count.cards))


class _NoCards(QFrame):
    """How to make the first card."""

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("workshopEmpty")
        self.setProperty("role", "card")
        self.setFixedHeight(380)
        picture = PictureLabel("cards", 32, "accent")
        picture.setObjectName("workshopEmptyIcon")
        picture.setFixedSize(72, 72)
        self.title_label = QLabel(NO_CARDS_TEXT)
        self.title_label.setObjectName("workshopEmptyTitle")
        self.keys_label = QLabel()
        self.keys_label.setObjectName("keyCap")
        keys = QHBoxLayout()
        keys.setSpacing(10)
        keys.addStretch(1)
        keys.addWidget(self.keys_label)
        keys.addWidget(self._muted(HOW_MENU_TEXT))
        keys.addStretch(1)
        column = QVBoxLayout(self)
        column.setSpacing(12)
        column.addStretch()
        column.addWidget(picture, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addSpacing(8)
        column.addWidget(self.title_label, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addWidget(self._muted(HOW_TEXT))
        column.addLayout(keys)
        column.addWidget(self._muted(WHAT_TEXT))
        column.addStretch()
        self.show_keys()

    @staticmethod
    def _muted(text: str) -> QLabel:
        label = QLabel(text)
        label.setProperty("role", "muted")
        label.setWordWrap(True)
        label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        if text == HOW_MENU_TEXT:
            label.setWordWrap(False)
        return label

    def show_keys(self) -> None:
        self.keys_label.setText(tip_keys("flashcard"))  # the student may have changed them


class CardsPage(QStackedWidget):
    """``drill_requested(note_id)``: Drill on a note's row."""

    drill_requested = Signal(int)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.rows: list[NoteRow] = []
        self.due_count = DueCount()
        self.summary_label = QLabel()
        self.summary_label.setProperty("role", "muted")
        self.summary_label.setObjectName("cardsSummary")
        host = QWidget()
        self._rows_layout = QVBoxLayout(host)
        self._rows_layout.setContentsMargins(0, 0, 0, 24)
        self._rows_layout.setSpacing(12)
        self._rows_layout.addStretch()
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.area.setWidget(host)
        listed = QWidget()
        column = QVBoxLayout(listed)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        column.addWidget(self.summary_label)
        column.addWidget(self.area, 1)
        self.empty = _NoCards()
        nothing = QWidget()
        around = QVBoxLayout(nothing)
        around.setContentsMargins(0, 0, 0, 0)
        around.addWidget(self.empty)
        around.addStretch(1)
        self._listed, self._nothing = listed, nothing
        self.addWidget(listed)
        self.addWidget(nothing)

    def show_cards(
        self,
        notes: Sequence[Note],
        cards: Sequence[CardRow],
        now: datetime,
        rules: Rules = DEFAULT_RULES,
        paused: Mapping[int, int] | None = None,
    ) -> None:
        """``cards``: every card of the notebook but the paused ones. ``paused``: how many of
        those each note has, by its id."""
        paused = paused or {}
        today = local_day(now)
        self.due_count = count_due(cards, now, rules)
        for old in self.rows:
            self._rows_layout.removeWidget(old)
            old.hide()
            old.deleteLater()
        self.rows = []
        if not cards and not paused:
            self.empty.show_keys()
            self.setCurrentWidget(self._nothing)
            return
        self.summary_label.setText(summary_text(self.due_count, today, sum(paused.values())))
        counts = count_by_note(cards, now, rules)
        for index, note in enumerate(notes):
            row = NoteRow(note, counts.get(note.id, DueCount()), today, paused.get(note.id, 0))
            row.drill_button.clicked.connect(
                lambda _checked=False, note_id=note.id: self.drill_requested.emit(note_id)
            )
            self._rows_layout.insertWidget(index, row)
            self.rows.append(row)
        self.setCurrentWidget(self._listed)

    def first_button(self) -> NavButton | None:
        """The first note's Drill, if the notebook has cards."""
        return next((r.drill_button for r in self.rows if not r.drill_button.isHidden()), None)

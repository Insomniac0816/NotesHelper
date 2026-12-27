"""The Card box (task 9.12, ``docs/design/Workshop — Card box.svg``): the coming days on top
(``days_graph``) and every flashcard under them (``box_list``), of every notebook or of one.

The notebook and note filters change both. The search, All cards (due, new, paused) and a
picked bar only change the list; a picked bar has all its cards selected, so a whole day is
moved as easily as one card. The buttons under the list, and the menu of a card, work on the
cards selected.

The page shows and asks: the Workshop screen stores what was asked, keeps it for Undo and
calls ``show_cards`` again. The cards acted on stay selected, or else the nearest card is.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from datetime import date, datetime, timedelta
from typing import Final

from PySide6.QtCore import QPoint, QSize, Qt, Signal, Slot
from PySide6.QtGui import QIcon, QKeyEvent, QPainter, QPixmap, QResizeEvent
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.card_box import (
    SPREAD_DAYS,
    WEEK,
    WEEKS,
    Bar,
    BoxCard,
    Show,
    Sort,
    arranged,
    bars,
    due_now,
    filtered,
    movable,
    short_day,
    spread_start,
    starts_down,
    summary_text,
)
from notes_helper.core.flashcards import (
    DEFAULT_RULES,
    CardRow,
    Rules,
    days_ahead,
    local_day,
    span_text,
)
from notes_helper.ui.dropdown import Dropdown
from notes_helper.ui.library.notebook_card import ElidedLabel
from notes_helper.ui.reader.note_nav import NavButton
from notes_helper.ui.search_field import SearchField
from notes_helper.ui.settings.controls import SegmentedControl
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import search_field_icons, set_icon, theme_signal
from notes_helper.ui.workshop.box_list import CardList, ListHeader, ids_of
from notes_helper.ui.workshop.day_picker import DayPicker
from notes_helper.ui.workshop.days_graph import DaysGraph, Series, series_of, swatch

GRAPH_TITLES: Final = {
    False: "Coming back in the next 30 days",
    True: "Coming back in the next 12 weeks",
}
SEARCH_TEXT: Final = "Search cards"
EVERY_BOOK: Final = "All notebooks"
EVERY_NOTE: Final = "All notes"
SHOWS: Final = {
    Show.ALL: "All cards",
    Show.DUE: "Due now",
    Show.NEW: "New",
    Show.PAUSED: "Paused",
}
OPEN_TEXT: Final = "Open in note"
MOVE_TEXT: Final = "Move to day"
PAUSE_TEXT: Final = "Pause"
RESUME_TEXT: Final = "Resume"
NEW_TEXT: Final = "Start again as new"
MOVE_TIP: Final = "Give the cards you selected another day"
NO_DATE_TIP: Final = "A new, just missed or paused card has no day to move from"
PAUSE_TIP: Final = "Leave the cards out of reviews and drills until you resume them"
RESUME_TIP: Final = "Let the cards come back, with the dates they had"
NEW_TIP: Final = "Forget the cards' dates and grades, as if you had just made them"
ALREADY_NEW_TIP: Final = "These cards are new already"
NO_MATCH_TITLE: Final = "No card fits"
NO_MATCH_TEXT: Final = "Nothing matches the search and filters."
CLEAR_TEXT: Final = "Clear filters"
GRAPH_HEIGHT: Final = 206
GRAPH_LOW: Final = 160  # in a low window
LOW: Final = 560  # px of the page
SMALL: Final = 960  # px of the page: below this the filters are narrower


class BoxPage(QWidget):
    """``open_requested(note_id, node_id)``: a card in its note. ``move_requested(cards,
    day)``, ``spread_requested(cards)``, ``pause_requested(cards, pause)`` and
    ``new_requested(cards)`` have the ``CardRow``s selected. ``scope_changed`` fires when
    another notebook is picked, and ``left`` for Escape."""

    open_requested = Signal(int, int)
    move_requested = Signal(object, object)
    spread_requested = Signal(object)
    pause_requested = Signal(object, bool)
    new_requested = Signal(object)
    scope_changed = Signal()
    left = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("boxPage")
        self._cards: list[BoxCard] = []  # of every notebook
        self._books: list[tuple[int, str]] = []  # the ones with cards, as on Home
        self._now = datetime.now().astimezone()
        self._rules = DEFAULT_RULES
        self._ahead: list[list[CardRow]] = []
        self._due: set[int] = set()
        self._bars: list[Bar] = []
        self._series: list[Series] = []
        self._picked: int | None = None
        self._sort, self._down = Sort.DUE, False
        self._filling = False
        self.picker: DayPicker | None = None
        self.menu = QMenu(self)
        column = QVBoxLayout(self)
        column.setContentsMargins(0, 0, 0, 16)
        column.setSpacing(12)
        column.addWidget(self._build_graph())
        column.addLayout(self._build_filters())
        column.addWidget(self._build_list(), 1)
        for before, after in (
            (self.graph_switch.button("weeks"), self.graph),
            (self.graph, self.search),
        ):
            QWidget.setTabOrder(before, after)
        theme_signal().changed.connect(self._colour)

    def _build_graph(self) -> QFrame:
        self.graph_card = QFrame()
        self.graph_card.setObjectName("boxCard")
        self.graph_title = QLabel()
        self.graph_title.setObjectName("boxTitle")
        self.graph_summary = ElidedLabel()
        self.graph_summary.setProperty("role", "muted")
        self.graph_switch = SegmentedControl(
            [("days", "Days"), ("weeks", "Weeks")], "Show the coming"
        )
        self.graph_switch.set_value("days")
        self.graph_switch.changed.connect(self._on_switch)
        self.graph = DaysGraph(self)
        self.graph.picked.connect(self._on_bar)
        head = QHBoxLayout()
        head.setSpacing(14)
        head.addWidget(self.graph_title)
        head.addWidget(self.graph_summary, 1)
        head.addWidget(self.graph_switch)
        column = QVBoxLayout(self.graph_card)
        column.setContentsMargins(20, 9, 18, 6)
        column.setSpacing(2)
        column.addLayout(head)
        column.addWidget(self.graph, 1)
        return self.graph_card

    def _build_filters(self) -> QHBoxLayout:
        self.search = SearchField()
        self.search.setObjectName("boxSearch")
        self.search.setPlaceholderText(SEARCH_TEXT)
        self.search.setAccessibleName(SEARCH_TEXT)
        self.search.setClearButtonEnabled(True)
        search_field_icons(self.search, SEARCH_TEXT)
        self.search.textChanged.connect(self._list)
        self.search.next_requested.connect(self._focus_list)
        self.book_filter = self._filter("Notebook")
        self.book_filter.currentIndexChanged.connect(self._on_book)
        self.note_filter = self._filter("Note")
        self.note_filter.currentIndexChanged.connect(self._on_note)
        self.show_filter = self._filter("Which cards")
        for show, name in SHOWS.items():
            self.show_filter.addItem(name, show)
        self.show_filter.currentIndexChanged.connect(self._list)
        self.day_button = NavButton()
        self.day_button.setObjectName("boxDay")
        self.day_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # the cross after it
        self.day_button.setIconSize(QSize(16, 16))
        self.day_button.setCursor(Qt.CursorShape.PointingHandCursor)
        set_icon(self.day_button, "close", "accent", 16)
        self.day_button.clicked.connect(self._let_bar_go)
        self.day_button.hide()
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(self.search)
        row.addWidget(self.book_filter)
        row.addWidget(self.note_filter)
        row.addWidget(self.show_filter)
        row.addWidget(self.day_button)
        row.addStretch(1)
        return row

    @staticmethod
    def _filter(name: str) -> Dropdown:
        box = Dropdown()
        box.setObjectName("boxFilter")
        box.setAccessibleName(name)
        box.setSizeAdjustPolicy(Dropdown.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        box.view().setMinimumWidth(320)
        box.view().setTextElideMode(Qt.TextElideMode.ElideRight)
        return box

    def _build_list(self) -> QFrame:
        self.list_card = QFrame()
        self.list_card.setObjectName("boxCard")
        self.header = ListHeader()
        self.header.sort_requested.connect(self.sort_by)
        self.header.show_sort(self._sort, down=self._down)
        self.list = CardList()
        self.list.opened.connect(self.open_card)
        self.list.menu_requested.connect(self._open_menu)
        self.list.picked.connect(self._show_foot)
        nothing = QWidget()
        nothing.setObjectName("boxNothing")
        title = QLabel(NO_MATCH_TITLE)
        title.setObjectName("workshopEmptyTitle")
        text = QLabel(NO_MATCH_TEXT)
        text.setProperty("role", "muted")
        self.clear_button = NavButton(CLEAR_TEXT)
        self.clear_button.setObjectName("boxAction")
        self.clear_button.clicked.connect(self.clear_filters)
        middle = QVBoxLayout(nothing)
        middle.setContentsMargins(0, 0, 0, 0)
        middle.setSpacing(4)  # it fits in the lowest window
        middle.addStretch(1)
        for widget in (title, text, self.clear_button):
            middle.addWidget(widget, 0, Qt.AlignmentFlag.AlignHCenter)
        middle.addStretch(1)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.list)
        self.stack.addWidget(nothing)
        self.count_label = ElidedLabel()
        self.count_label.setObjectName("boxCount")
        self.count_label.setProperty("role", "muted")
        self.open_button = self._action(OPEN_TEXT, "Show the card in its note (Enter)")
        self.open_button.clicked.connect(self.open_card)
        self.move_button = self._action(f"{MOVE_TEXT} ", MOVE_TIP)
        self.move_button.setAccessibleName(MOVE_TEXT)
        self.move_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        self.move_button.setIconSize(QSize(16, 16))
        set_icon(self.move_button, "chevron_down", "text", 16)
        self.move_button.clicked.connect(self.open_picker)
        self.pause_button = self._action(PAUSE_TEXT, PAUSE_TIP)
        self.pause_button.clicked.connect(self._ask_pause)
        self.new_button = self._action(NEW_TEXT, NEW_TIP)
        self.new_button.clicked.connect(self._ask_new)
        foot = QHBoxLayout()
        foot.setContentsMargins(22, 7, 10, 7)
        foot.setSpacing(8)
        foot.addWidget(self.count_label, 1)
        for button in (self.open_button, self.move_button, self.pause_button, self.new_button):
            foot.addWidget(button)
        column = QVBoxLayout(self.list_card)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(0)
        column.addWidget(self.header)
        column.addWidget(_line())
        column.addWidget(self.stack, 1)
        column.addWidget(_line())
        column.addLayout(foot)
        return self.list_card

    @staticmethod
    def _action(text: str, tip: str) -> NavButton:
        button = NavButton(text)
        button.setObjectName("boxAction")
        button.setToolTip(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        return button

    # What is shown

    @property
    def notebook_id(self) -> int | None:
        """The notebook picked, or None for all of them."""
        found = self.book_filter.currentData()
        return found if isinstance(found, int) else None

    @property
    def note_id(self) -> int | None:
        found = self.note_filter.currentData()
        return found if isinstance(found, int) else None

    def show_only(self, notebook_id: int | None) -> None:
        """Start again, with the cards of one notebook or of all: no search, no other
        filter, the cards due first on top. For the next ``show_cards``."""
        self._filling = True
        self.search.clear()
        self.show_filter.setCurrentIndex(0)
        self.book_filter.clear()
        self.book_filter.addItem("", notebook_id)
        self.note_filter.clear()
        self._filling = False
        self._picked = None
        self._sort, self._down = Sort.DUE, False
        self.header.show_sort(self._sort, down=self._down)
        self.list.show_cards([], self.list.model_.today, (), None, 0)
        self.graph.at = None

    def show_cards(
        self,
        cards: Sequence[BoxCard],
        books: Sequence[tuple[int, str]],
        now: datetime,
        rules: Rules = DEFAULT_RULES,
    ) -> None:
        """``cards``: every card of ``books``, the paused ones too. The filters stay, a
        picked bar is let go: its cards may have moved."""
        self._cards = list(cards)
        self._now, self._rules = now, rules
        with_cards = {c.card.notebook_id for c in cards}
        self._books = [book for book in books if book[0] in with_cards]
        rows = [c.card for c in cards]
        active = [c for c in rows if not c.paused]
        self._ahead = days_ahead(active, now, WEEKS * WEEK, rules)
        self._due = due_now(rows, now, rules)
        self._picked = None
        self._fill_books()
        self._fill_notes()
        self._draw()
        self._list()

    def _fill_books(self) -> None:
        chosen, self._filling = self.notebook_id, True
        self.book_filter.clear()
        self.book_filter.addItem(EVERY_BOOK, None)
        for book_id, name in self._books:
            self.book_filter.addItem(name, book_id)
        self.book_filter.setCurrentIndex(max(self.book_filter.findData(chosen), 0))
        self._filling = False
        self._colour()

    def _fill_notes(self) -> None:
        """The notes with cards, of the notebook picked or of all."""
        chosen, book, self._filling = self.note_id, self.notebook_id, True
        names = dict(self._books)
        self.note_filter.clear()
        self.note_filter.addItem(EVERY_NOTE, None)
        seen: set[int] = set()
        for c in self._cards:
            if c.card.note_id in seen or book not in (None, c.card.notebook_id):
                continue
            seen.add(c.card.note_id)
            where = "" if book is not None else f"  ·  {names.get(c.card.notebook_id, '')}"
            self.note_filter.addItem(f"{c.note}{where}", c.card.note_id)
        self.note_filter.setCurrentIndex(max(self.note_filter.findData(chosen), 0))
        self._filling = False

    @Slot()
    def _colour(self) -> None:
        """Each notebook's colour, in the filter and in the list, after the theme."""
        self._series = series_of(self._books, len(current_tokens().chart_colours))
        colours = {book: s.qcolour() for s in self._series for book in s.books}
        self.list.set_colours(colours)
        for n in range(1, self.book_filter.count()):
            square = QPixmap(32, 32)
            square.setDevicePixelRatio(2.0)
            square.fill(Qt.GlobalColor.transparent)
            painter = QPainter(square)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            swatch(painter, 2, 8, colours[self.book_filter.itemData(n)])
            painter.end()
            self.book_filter.setItemIcon(n, QIcon(square))

    @property
    def today(self) -> date:
        return local_day(self._now)

    def _draw(self) -> None:
        """The graph, for the notebook and the note picked."""
        weeks = self.graph_switch.value == "weeks"
        book, note = self.notebook_id, self.note_id
        ahead = [[c for c in day if book in (None, c.notebook_id)] for day in self._ahead]
        self._bars = bars(ahead, self.today, weeks=weeks, note_id=note)
        there = {b for bar in self._bars for b in bar.books}
        shown = [s for s in self._series if there.intersection(s.books)]
        self.graph.show_bars(self._bars, shown, self.today, self._picked)
        new = sum(
            c.memory is None and not c.card.paused
            for c in self._cards
            if book in (None, c.card.notebook_id) and note in (None, c.card.note_id)
        )
        self.graph_title.setText(GRAPH_TITLES[weeks])
        self.graph_summary.set_full_text(summary_text(self._bars, new, self.today))
        self._show_day()

    def _show_day(self) -> None:
        bar = self._bars[self._picked] if self._picked is not None else None
        self.day_button.setVisible(bar is not None)
        if bar is not None:
            last = bar.first + timedelta(days=bar.days - 1)
            name = (
                "Today"
                if bar.first == self.today and bar.days == 1
                else short_day(bar.first, self.today)
                if bar.days == 1
                else span_text(bar.first, last, self.today)
            )
            self.day_button.setText(f"{name} ")
            self.day_button.setAccessibleName(f"Show every day again, not only {name}")
            self.day_button.setToolTip("Show every day again")

    @Slot()
    def _list(self) -> None:
        """The cards that fit, with the same ones selected as before."""
        if self._filling:
            return
        self._fill_list(ids_of(self.list.chosen()))

    def _fill_list(self, keep: set[int]) -> None:
        book, note = self.notebook_id, self.note_id
        fits = filtered(
            [
                c
                for c in self._cards
                if book in (None, c.card.notebook_id) and note in (None, c.card.note_id)
            ],
            query=self.search.text(),
            show=Show(self.show_filter.currentData()),
            due=self._due,
            only=None if self._picked is None else set(self._bars[self._picked].cards),
        )
        listed = arranged(fits, self._sort, down=self._down)
        at, row = self.list.current_id(), self.list.currentIndex().row()
        self.stack.setCurrentIndex(0 if listed else 1)
        self.list.show_cards(listed, self.today, keep, at, row)

    @Slot()
    def _show_foot(self) -> None:
        """How many cards are selected, and what can be done with them."""
        chosen, listed = self.list.chosen(), self.list.cards
        cards = "1 card" if len(listed) == 1 else f"{len(listed):,} cards"
        self.count_label.set_full_text(f"{len(chosen):,} of {cards} selected" if chosen else cards)
        self.open_button.setVisible(len(chosen) <= 1)
        for button in (self.open_button, self.pause_button):
            button.setEnabled(bool(chosen))
        can = bool(movable(c.card for c in chosen))
        self.move_button.setEnabled(can)
        self.move_button.setToolTip(MOVE_TIP if can or not chosen else NO_DATE_TIP)
        set_icon(self.move_button, "chevron_down", "text" if can else "text_muted", 16)
        resume = self._resumes(chosen)
        self.pause_button.setText(RESUME_TEXT if resume else PAUSE_TEXT)
        self.pause_button.setToolTip(RESUME_TIP if resume else PAUSE_TIP)
        learnt = any(c.memory is not None for c in chosen)
        self.new_button.setEnabled(learnt)
        self.new_button.setToolTip(NEW_TIP if learnt or not chosen else ALREADY_NEW_TIP)

    @staticmethod
    def _resumes(chosen: Sequence[BoxCard]) -> bool:
        return bool(chosen) and all(c.card.paused for c in chosen)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        low, small = self.height() < LOW, self.width() < SMALL
        self.graph_card.setFixedHeight(GRAPH_LOW if low else GRAPH_HEIGHT)
        self.search.setFixedWidth(220 if small else 330)
        self.book_filter.setFixedWidth(158 if small else 200)
        self.note_filter.setFixedWidth(138 if small else 200)
        self.show_filter.setFixedWidth(118 if small else 130)
        self.graph.readout.hide()

    # Filters

    @Slot()
    def _on_book(self) -> None:
        if self._filling:
            return
        self._picked = None
        self._filling = True
        self.note_filter.setCurrentIndex(0)
        self._filling = False
        self._fill_notes()
        self._draw()
        self._list()
        self.scope_changed.emit()

    @Slot()
    def _on_note(self) -> None:
        if not self._filling:
            self._picked = None
            self._draw()
            self._list()

    @Slot(str)
    def _on_switch(self, _: str) -> None:
        self._picked = None
        self.graph.at = None
        self._draw()
        self._list()

    @Slot(int)
    def _on_bar(self, n: int) -> None:
        """A bar was picked: its cards, all selected. Let go: every day again."""
        self._picked = None if n < 0 else n
        self._show_day()
        if self._picked is None:
            self._list()
        else:
            self._fill_list(set(self._bars[self._picked].cards))

    @Slot()
    def _let_bar_go(self) -> None:
        self.graph.pick(None)
        self._focus_list()

    @Slot()
    def clear_filters(self) -> None:
        """Every card again, of the notebook picked."""
        self._filling = True
        self.search.clear()
        self.show_filter.setCurrentIndex(0)
        self.note_filter.setCurrentIndex(0)
        self._filling = False
        self._picked = None
        self._draw()
        self._list()
        if not self.list.cards:  # the notebook has none left
            self.book_filter.setCurrentIndex(0)
        self._focus_list()

    @Slot(object)
    def sort_by(self, sort: Sort) -> None:
        """Sort by a column; by the same one again: the other way round."""
        self._down = not self._down if sort is self._sort else starts_down(sort)
        self._sort = sort
        self.header.show_sort(sort, down=self._down)
        self._list()

    # What the student asks

    def _focus_list(self) -> None:
        self.focus_start()

    def focus_start(self) -> None:
        """The focus: the list, on the card it was on, or Clear filters if it is empty."""
        target: QWidget = self.list if self.list.cards else self.clear_button
        target.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot()
    def open_card(self) -> None:
        chosen = self.list.chosen()
        if len(chosen) == 1:
            self.open_requested.emit(chosen[0].card.note_id, chosen[0].node_id)

    def _rows(self) -> list[CardRow]:
        return [c.card for c in self.list.chosen()]

    @Slot()
    def open_picker(self) -> None:
        """The pop-up with the days, above its button."""
        cards = self._rows()
        can = movable(cards)
        first = spread_start(can, self._now)
        if first is None:
            return
        stay = len(cards) - len(can)
        counts = Counter(
            max(local_day(c.memory.due), self.today)
            for c in self._cards
            if c.memory is not None and not c.card.paused
        )
        number = "1 card" if len(can) == 1 else f"{len(can):,} cards"
        spread = None
        if len(can) > 1:
            name = "today" if first == self.today else short_day(first, self.today)
            spread = f"Spread over {SPREAD_DAYS} days from {name}"
        picker = DayPicker(
            f"Move {number} to",
            self.today,
            self.today + timedelta(days=self._rules.longest_days),
            first,
            counts,
            spread=spread,
            stay=_stay_text(stay),
            parent=self,
        )
        picker.chosen.connect(lambda day: self.move_requested.emit(cards, day))
        picker.spread_chosen.connect(lambda: self.spread_requested.emit(cards))
        # From the menu of a card the focus is on the list, else on the button.
        before = self.list if self.list.hasFocus() else self.move_button
        picker.dismissed.connect(lambda: before.setFocus(Qt.FocusReason.PopupFocusReason))
        picker.destroyed.connect(self._picker_gone)
        self.picker = picker
        picker.popup_over(self.move_button)

    @Slot()
    def _picker_gone(self) -> None:
        self.picker = None

    @Slot()
    def _ask_pause(self) -> None:
        chosen = self.list.chosen()
        if not chosen:
            return
        resume = self._resumes(chosen)
        self.pause_requested.emit([c.card for c in chosen if c.card.paused is resume], not resume)

    @Slot()
    def _ask_new(self) -> None:
        cards = [c for c in self._rows() if c.memory is not None]
        if cards:
            self.new_requested.emit(cards)

    @Slot(QPoint)
    def _open_menu(self, spot: QPoint) -> None:
        """The buttons under the list, for the cards selected."""
        self.menu.clear()
        for button, text, slot in (
            (self.open_button, OPEN_TEXT, self.open_card),
            (self.move_button, f"{MOVE_TEXT}…", self.open_picker),
            (self.pause_button, self.pause_button.text(), self._ask_pause),
            (self.new_button, NEW_TEXT, self._ask_new),
        ):
            if button.isHidden():
                continue
            action = self.menu.addAction(text)
            action.setEnabled(button.isEnabled())
            action.triggered.connect(slot)
        self.menu.popup(spot)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.left.emit()
            event.accept()
            return
        super().keyPressEvent(event)


def _stay_text(stay: int) -> str:
    """The cards selected that Move to day leaves alone."""
    if not stay:
        return ""
    return (
        "1 new, just missed or paused card stays as it is"
        if stay == 1
        else f"{stay:,} new, just missed or paused cards stay as they are"
    )


def _line() -> QFrame:
    line = QFrame()
    line.setObjectName("boxLine")
    line.setFixedHeight(1)
    return line

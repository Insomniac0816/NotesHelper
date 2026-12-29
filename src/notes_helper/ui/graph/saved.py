"""The Saved graphs pop-up (task 8.10): every graph kept under a name, for the whole app,
the last one changed first.

From the Workshop a graph can be opened there or put into the note the student came from,
renamed and deleted (at once, with Undo). In a note's sketcher it offers one thing: "Use
this graph". The arrows move between the graphs, Enter or a double-click opens the chosen
one, F2 renames it and Delete deletes it.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Final

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
)
from PySide6.QtWidgets import (
    QAbstractButton,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.dates import day_text
from notes_helper.core.graph import Graph
from notes_helper.core.graph_shade import description
from notes_helper.core.model import SavedGraph
from notes_helper.core.versions import parse_time
from notes_helper.db.repository import SAVE_ERRORS, Repository
from notes_helper.ui.graph.painter import GraphLook, paint_graph
from notes_helper.ui.overlay import NamePopup, Popup, show_not_saved, show_popup
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import search_field_icons, set_icon, theme_signal

TITLE: Final = "Saved graphs"
SEARCH_TEXT: Final = "Find a graph by name"
EMPTY_TEXT: Final = "No saved graphs yet. Save one and it shows here."
NOT_FOUND_TEXT: Final = "No saved graph has that name."
UNNAMED: Final = "Untitled graph"
CARD: Final = QSize(264, 228)
CARD_GAP: Final = 12
PREVIEW: Final = QRectF(10, 10, 244, 144)
MAX_NAME: Final = 120
NO_NOTE_TIP: Final = "Open the Workshop from a note to insert a graph"


def changed_text(stamp: str, *, open_now: bool = False, now: datetime | None = None) -> str:
    """When a graph was last changed: "Today, 14:10", "Yesterday" or "18 Dec 2026"."""
    moment = parse_time(stamp).astimezone()
    today = (now or datetime.now(UTC)).astimezone().date()
    days = (today - moment.date()).days
    if days <= 0:
        text = f"Today, {moment:%H:%M}"
    elif days == 1:
        text = "Yesterday"
    else:
        text = day_text(moment)
    if open_now:
        first = text[0].lower() + text[1:]
        return f"Open now  ·  {first}"
    return text


def suggested_name(graph: Graph) -> str:
    """A name to start from: the first line drawn."""
    first = next((line.text.strip() for line in graph.lines if line.text.strip()), "")
    return first[:60]


class SaveGraphPopup(NamePopup):
    """ "Save graph": the name to keep it under."""

    def __init__(self, name: str, title: str = "Save graph", confirm: str = "Save") -> None:
        super().__init__(title, name, confirm)
        self.name_edit.setMaxLength(MAX_NAME)

    @property
    def graph_name(self) -> str:
        return self.name or UNNAMED


class GraphCard(QAbstractButton):
    """A saved graph: its drawing, its name and when it was last changed."""

    opened = Signal()
    step_requested = Signal(int)  # an arrow, Home or End: which card is next is not its own

    def __init__(self, saved: SavedGraph, *, open_now: bool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.saved = saved
        self.graph = Graph.from_json(saved.graph)
        self._when = changed_text(saved.updated_at, open_now=open_now)
        self._picture: QPixmap | None = None
        self.setCheckable(True)
        self.setFixedSize(CARD)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # Tab goes to the chosen card only
        self.setAccessibleName(saved.name)
        self.setAccessibleDescription(f"{description(self.graph)}. {self._when}")
        self.setToolTip(saved.name)

    def nextCheckState(self) -> None:  # noqa: N802 (Qt's name)
        self.setChecked(True)  # a click on the chosen card leaves it chosen

    def restyle(self) -> None:
        self._picture = None
        self.update()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in _STEPS:  # Qt would go to the next button, or scroll
            self.step_requested.emit(event.key())
            return
        super().keyPressEvent(event)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.MouseButtonDblClick:
            self.opened.emit()
            return True
        return super().event(event)

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        chosen = self.isChecked()
        painter.setPen(QPen(QColor(tokens.accent), 2) if chosen else Qt.PenStyle.NoPen)
        hovered = self.underMouse() and not chosen
        fill = tokens.accent_soft if chosen or hovered else tokens.surface_raised
        painter.setBrush(QColor(fill))
        corner = design_scale.LARGE
        painter.drawRoundedRect(QRectF(self.rect()).adjusted(1, 1, -1, -1), corner, corner)
        painter.drawPixmap(PREVIEW.topLeft(), self._preview())
        name = QFont(self.font())
        name.setPixelSize(design_scale.HEADING)
        name.setWeight(QFont.Weight.DemiBold)
        when = QFont(self.font())
        when.setPixelSize(design_scale.HINT)
        width = self.width() - 32
        for font, text, top, colour in (
            (name, self.saved.name, 162, tokens.text),
            (when, self._when, 190, tokens.text if chosen else tokens.text_muted),
        ):
            painter.setFont(font)
            painter.setPen(QColor(colour))
            shown = QFontMetrics(font).elidedText(text, Qt.TextElideMode.ElideRight, width)
            place = QRectF(16, top, width, 26)
            painter.drawText(
                place, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, shown
            )

    def _preview(self) -> QPixmap:
        """Drawn once, when the card is first seen."""
        if self._picture is None:
            ratio = self.devicePixelRatioF()
            picture = QPixmap((PREVIEW.size() * ratio).toSize())
            picture.setDevicePixelRatio(ratio)
            picture.fill(Qt.GlobalColor.transparent)
            painter = QPainter(picture)
            paint_graph(
                painter,
                QRectF(0, 0, PREVIEW.width(), PREVIEW.height()),
                self.graph,
                GraphLook.of(current_tokens()),
                line_width=2.5,
                detail=False,
            )
            painter.end()
            self._picture = picture
        return self._picture


class _Grid(QWidget):
    """The cards in rows, as many across as there is room for."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("graphClear")
        self.cards: list[GraphCard] = []

    def across(self) -> int:
        return max((self.width() + CARD_GAP) // (CARD.width() + CARD_GAP), 1)

    def place(self) -> None:
        across = self.across()
        for index, card in enumerate(self.cards):
            row, column = divmod(index, across)
            card.move(column * (CARD.width() + CARD_GAP), row * (CARD.height() + CARD_GAP))
        rows = (len(self.cards) + across - 1) // across
        self.setFixedHeight(max(rows * (CARD.height() + CARD_GAP), 1))

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.place()


class SavedGraphsPopup(Popup):
    """``open_requested(saved)`` for Open, or Use this graph; ``insert_requested(saved)``
    for Insert into note. ``changed`` fires after a rename, a delete and its undo.

    ``open_id``: the graph open in the Workshop. ``in_note``: opened from a note's
    sketcher. ``can_insert``: the Workshop was opened from a note."""

    open_requested = Signal(object)
    insert_requested = Signal(object)
    changed = Signal()

    def __init__(
        self,
        repo: Repository,
        *,
        open_id: int | None = None,
        in_note: bool = False,
        can_insert: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("savedGraphs")
        self._repo = repo
        self._open_id = open_id
        self._in_note = in_note
        self._can_insert = can_insert
        self._deleted: list[SavedGraph] = []
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 20, 20, 20)
        layout.setSpacing(16)
        layout.addLayout(self._build_header())
        self._grid = _Grid()
        self.area = QScrollArea()
        self.area.setObjectName("graphLines")
        self.area.setFrameShape(QFrame.Shape.NoFrame)
        self.area.setWidgetResizable(True)
        self.area.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.area.setWidget(self._grid)
        self.empty_label = QLabel()
        self.empty_label.setProperty("role", "muted")
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.area, 1)
        layout.addWidget(self.empty_label, 1)
        layout.addLayout(self._build_footer())
        theme_signal().changed.connect(self._restyle)
        self._fill(open_id)

    def _build_header(self) -> QHBoxLayout:
        title = QLabel(TITLE)
        title.setProperty("role", "popupTitle")
        self.search = QLineEdit()
        self.search.setObjectName("graphSearch")
        self.search.setPlaceholderText(SEARCH_TEXT)
        self.search.setAccessibleName(SEARCH_TEXT)
        self.search.setClearButtonEnabled(True)
        search_field_icons(self.search, SEARCH_TEXT)
        self.search.setFixedSize(360, 44)
        self.search.textChanged.connect(lambda _text: self._fill(self._chosen_id()))
        self.search.installEventFilter(self)
        self.close_button = QToolButton()
        self.close_button.setObjectName("graphRound")
        self.close_button.setProperty("role", "iconRound")
        self.close_button.setFixedSize(40, 40)
        self.close_button.setIconSize(QSize(20, 20))
        self.close_button.setToolTip("Close (Esc)")
        self.close_button.setAccessibleName("Close")
        self.close_button.clicked.connect(self.reject)
        set_icon(self.close_button, "close", "text")
        header = QHBoxLayout()
        header.setSpacing(16)
        header.addWidget(title)
        header.addStretch()
        header.addWidget(self.search)
        header.addWidget(self.close_button)
        return header

    def _build_footer(self) -> QHBoxLayout:
        def button(text: str, role: str | None = None) -> QPushButton:
            made = QPushButton(text)
            made.setObjectName("graphButton")
            made.setFixedHeight(40)
            made.setAutoDefault(False)
            if role:
                made.setProperty("role", role)
            return made

        self.rename_button = button("Rename")
        self.rename_button.setToolTip("Rename this graph (F2)")
        self.delete_button = button("Delete", "danger")
        self.delete_button.setToolTip("Delete this graph (Del)")
        self.insert_button = button("Insert into note")
        self.open_button = button("Use this graph" if self._in_note else "Open", "primary")
        self.rename_button.clicked.connect(self.rename)
        self.delete_button.clicked.connect(self.delete)
        self.insert_button.clicked.connect(self._insert)
        self.open_button.clicked.connect(self._open)
        self.undo_strip = QFrame()
        self.undo_strip.setObjectName("graphUndo")
        self.undo_label = QLabel()
        self.undo_button = button("Undo")
        self.undo_button.setObjectName("graphAdd")
        self.undo_button.setFixedHeight(36)
        self.undo_button.clicked.connect(self.undo_delete)
        strip = QHBoxLayout(self.undo_strip)
        strip.setContentsMargins(18, 0, 4, 0)
        strip.setSpacing(8)
        strip.addWidget(self.undo_label)
        strip.addWidget(self.undo_button)
        self.undo_strip.hide()
        if self._in_note:  # only ever hidden here: shown with no parent, each is a window
            for one in (self.rename_button, self.delete_button, self.insert_button):
                one.hide()
        footer = QHBoxLayout()
        footer.setContentsMargins(0, 0, 12, 0)
        footer.setSpacing(12)
        footer.addWidget(self.rename_button)
        footer.addWidget(self.delete_button)
        footer.addWidget(self.undo_strip)
        footer.addStretch()
        footer.addWidget(self.insert_button)
        footer.addWidget(self.open_button)
        return footer

    # The graphs

    @property
    def cards(self) -> list[GraphCard]:
        return self._grid.cards

    def chosen(self) -> GraphCard | None:
        return next((card for card in self.cards if card.isChecked()), None)

    def _chosen_id(self) -> int | None:
        card = self.chosen()
        return card.saved.id if card is not None else None

    def _fill(self, choose: int | None) -> None:
        """Show the graphs the search finds, ``choose`` (or the first) chosen."""
        for old in self.cards:
            old.hide()
            old.deleteLater()
        every = self._repo.list_saved_graphs()
        words = self.search.text().casefold().split()
        found = [s for s in every if all(word in s.name.casefold() for word in words)]
        self._grid.cards = []
        for saved in found:
            card = GraphCard(saved, open_now=saved.id == self._open_id, parent=self._grid)
            card.toggled.connect(lambda on, c=card: self._on_chosen(c) if on else None)
            card.opened.connect(self._open)
            card.step_requested.connect(self._step)
            card.show()
            self._grid.cards.append(card)
        self._grid.place()
        self.area.setVisible(bool(found))
        self.empty_label.setVisible(not found)
        self.empty_label.setText(NOT_FOUND_TEXT if every else EMPTY_TEXT)
        self.search.setEnabled(bool(every) or bool(words))
        first = next((c for c in self.cards if c.saved.id == choose), None)
        first = first or next(iter(self.cards), None)
        if first is not None:
            first.setChecked(True)
        self._show_actions()

    def _on_chosen(self, chosen: GraphCard) -> None:
        for card in self.cards:
            if card is not chosen:
                card.setChecked(False)
            card.setFocusPolicy(
                Qt.FocusPolicy.StrongFocus if card is chosen else Qt.FocusPolicy.ClickFocus
            )
        self._show_actions()

    def _show_actions(self) -> None:
        some = self.chosen() is not None
        for button in (self.rename_button, self.delete_button, self.open_button):
            button.setEnabled(some)
        self.insert_button.setEnabled(some and self._can_insert)
        self.insert_button.setToolTip("" if self._can_insert else NO_NOTE_TIP)

    def _focus_card(self, card: GraphCard | None) -> None:
        if card is None:
            self.initial_focus().setFocus(Qt.FocusReason.OtherFocusReason)
            return
        card.setChecked(True)
        card.setFocus(Qt.FocusReason.OtherFocusReason)
        self.area.ensureWidgetVisible(card, 0, CARD_GAP)

    @Slot()
    def _restyle(self) -> None:
        for card in self.cards:
            card.restyle()

    # What the student does

    @Slot()
    def _open(self) -> None:
        card = self.chosen()
        if card is not None and not self.finished:
            self.accept()
            self.open_requested.emit(card.saved)

    @Slot()
    def _insert(self) -> None:
        card = self.chosen()
        if card is not None and self._can_insert and not self.finished:
            self.accept()
            self.insert_requested.emit(card.saved)

    @Slot()
    def rename(self) -> None:
        card = self.chosen()
        if card is None or self._in_note:
            return
        popup = SaveGraphPopup(card.saved.name, "Rename graph", "Rename")

        def take() -> None:
            try:
                self._repo.rename_saved_graph(card.saved.id, popup.graph_name)
            except SAVE_ERRORS as error:
                show_not_saved(self, error)
                return
            self._fill(card.saved.id)
            self.changed.emit()

        popup.accepted.connect(take)
        show_popup(self, popup)

    @Slot()
    def delete(self) -> None:
        """Delete the chosen graph at once; "Undo" brings it back."""
        card = self.chosen()
        if card is None or self._in_note:
            return
        place = self.cards.index(card)
        try:
            self._repo.delete_saved_graph(card.saved.id)
        except SAVE_ERRORS as error:
            show_not_saved(self, error)
            return
        self._deleted.append(card.saved)
        near = self.cards[place + 1 :] or self.cards[:place][-1:]
        self._fill(near[0].saved.id if near else None)
        self._show_deleted()
        self._focus_card(self.chosen())
        self.changed.emit()

    @Slot()
    def undo_delete(self) -> None:
        if not self._deleted:
            return
        try:
            saved = self._repo.restore_saved_graph(self._deleted[-1])
        except SAVE_ERRORS as error:
            show_not_saved(self, error)
            return
        self._deleted.pop()
        if not all(w in saved.name.casefold() for w in self.search.text().casefold().split()):
            self.search.clear()
        self._fill(saved.id)
        self._show_deleted()
        self._focus_card(self.chosen())
        self.changed.emit()

    def _show_deleted(self) -> None:
        self.undo_strip.setVisible(bool(self._deleted))
        if self._deleted:
            name = QFontMetrics(self.undo_label.font()).elidedText(
                self._deleted[-1].name, Qt.TextElideMode.ElideRight, 150
            )
            self.undo_label.setText(f"“{name}” deleted")

    # Keys and focus

    def preferred_size(self, window: QSize) -> QSize:
        return QSize(880, 652).boundedTo(window - QSize(32, 32))

    def initial_focus(self) -> QWidget:
        return self.chosen() or (self.undo_button if self._deleted else self.close_button)

    def enter_pressed(self) -> None:
        self._open()

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        """Down goes from the search to the graphs, Enter opens the chosen one."""
        if (
            watched is self.search
            and event.type() == QEvent.Type.KeyPress
            and isinstance(event, QKeyEvent)
            and event.key() == Qt.Key.Key_Down
            and self.chosen() is not None
        ):
            self._focus_card(self.chosen())
            return True
        return False

    def keyPressEvent(self, event: QKeyEvent) -> None:
        card = self.chosen()
        on_card = card is not None and card.hasFocus()
        key = event.key()
        if event.matches(QKeySequence.StandardKey.Undo) and self._deleted:
            self.undo_delete()
        elif not on_card or card is None:
            super().keyPressEvent(event)
        elif key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self._open()
        elif key == Qt.Key.Key_F2:
            self.rename()
        elif key == Qt.Key.Key_Delete:
            self.delete()
        else:
            super().keyPressEvent(event)

    @Slot(int)
    def _step(self, key: int) -> None:
        """An arrow, Home or End on the chosen card."""
        card = self.chosen()
        if card is None:
            return
        across, last = self._grid.across(), len(self.cards) - 1
        index = self.cards.index(card)
        target = {
            Qt.Key.Key_Left: index - 1,
            Qt.Key.Key_Right: index + 1,
            Qt.Key.Key_Up: index - across,
            Qt.Key.Key_Down: index + across,
            Qt.Key.Key_Home: 0,
            Qt.Key.Key_End: last,
        }[Qt.Key(key)]
        if key == Qt.Key.Key_Down and target > last and index // across < last // across:
            target = last  # into a last row that is shorter
        if 0 <= target <= last:
            self._focus_card(self.cards[target])


_STEPS: Final = frozenset(
    {
        Qt.Key.Key_Left,
        Qt.Key.Key_Right,
        Qt.Key.Key_Up,
        Qt.Key.Key_Down,
        Qt.Key.Key_Home,
        Qt.Key.Key_End,
    }
)

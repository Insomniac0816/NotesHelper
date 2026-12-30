"""The board itself (task 8.11): cards on a plane, moved, joined and written on.

By mouse: a click chooses a card or a line, a drag moves the chosen cards, a drag from a dot
on the focused card's edge joins it to another, a drag on the empty board moves the view and
the wheel zooms. A double-click writes on an own card, previews a placed one, or makes a card
on the empty board. By keyboard: see frame 14 of ``docs/design/Workshop — Concept maps.svg``.

The widget keeps the keyboard focus the whole time; one card, or one line, has the focus
within it (``focused``, ``line``), and the card acted on keeps it. While a card or a label is
written, a field over it has the focus and gives it back.

Edits go through a ``BoardHistory``, so each is one undo step; ``changed`` fires after each.
A version is shown with ``show_version``: it can be looked at, and nothing changes it.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QRectF, QSize, Qt, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QDragEnterEvent,
    QDragMoveEvent,
    QDropEvent,
    QFocusEvent,
    QHelpEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
    QTextBlock,
    QTextCursor,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QToolButton,
    QToolTip,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.board import (
    Arrow,
    Board,
    BoardHistory,
    Box,
    Card,
    Line,
    LineKey,
    PlacedRow,
    Way,
    free_place,
    name_of,
    nearest_card,
    next_card,
    tidied,
)
from notes_helper.core.model import NodeType
from notes_helper.ui import shortcuts
from notes_helper.ui.library.notebooks_screen import PressButton
from notes_helper.ui.overlay import popup_open
from notes_helper.ui.text_formats import math_font_file
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon, theme_signal
from notes_helper.ui.workshop.card_art import (
    LABEL_SIZE,
    PAD_X,
    PAD_Y,
    TEXT_WIDTH,
    CardArts,
    CardLook,
    Curve,
    curve_between,
    curve_to,
    label_box,
    paint_label,
    paint_line,
    side_points,
    text_font,
)

ROWS_MIME: Final = "application/x-notes-helper-rows"
RADIUS: Final = float(design_scale.PANEL)
DOTS: Final = 28.0  # between the dots of the ground, in board units
STEP: Final = 24.0  # Ctrl+Shift+arrow moves a card by this
NEW_GAP: Final = 90.0  # from a card to a new one joined to it
ZOOM: Final = 1.25
WHEEL_ZOOM: Final = 1.15
MIN_ZOOM: Final = 0.2
MAX_ZOOM: Final = 2.5
DOT_SIZE: Final = 5.0
DOT_REACH: Final = 9.0  # px around a dot that grab it
BUTTON: Final = 40
BUTTON_STEP: Final = 48
MARGIN: Final = 16
FIT_MARGIN: Final = 56.0
HINT_HEIGHT: Final = 34  # round ends: the style's corners are half of it
HINT_NAME: Final = 32  # letters of a card's name in the hint
ADD, WRITE, MOVE, REMOVE = "Add card", "Edit card", "Move card", "Remove from board"
PLACE, JOIN, LABEL, ARROW = "Place rows", "Connect", "Line label", "Line arrow"
REMOVE_LINE, KEEP_OWN, TIDY = "Remove line", "Keep as my own card", "Tidy as mind map"
ARROW_TIPS: Final = {
    Arrow.NONE: "No arrow",
    Arrow.TO: "Arrow at the end",
    Arrow.FROM: "Arrow at the start",
    Arrow.BOTH: "Arrows at both ends",
}
ARROW_ICONS: Final = {
    Arrow.NONE: "line_plain",
    Arrow.TO: "line_to",
    Arrow.FROM: "line_from",
    Arrow.BOTH: "line_both",
}
DELETED_HINT: Final = (
    "Undo the deletion, or restore an older version of the note, and this card links to its "
    "row again."
)
START_HINT: Final = "Choose the card to start from: Arrows, then Enter, or click it  ·  Esc stop"
WAYS: Final = {
    Qt.Key.Key_Left: Way.LEFT,
    Qt.Key.Key_Right: Way.RIGHT,
    Qt.Key.Key_Up: Way.UP,
    Qt.Key.Key_Down: Way.DOWN,
}
_ENTER: Final = (Qt.Key.Key_Return, Qt.Key.Key_Enter)
CTRL: Final = Qt.KeyboardModifier.ControlModifier
SHIFT: Final = Qt.KeyboardModifier.ShiftModifier
NONE: Final = Qt.KeyboardModifier.NoModifier


def rows_mime(node_ids: Iterable[int]) -> QMimeData:
    """Rows dragged from the panel."""
    data = QMimeData()
    data.setData(ROWS_MIME, json.dumps(list(node_ids)).encode())
    return data


def rows_from_mime(data: QMimeData) -> list[int]:
    if not data.hasFormat(ROWS_MIME):
        return []
    return [int(i) for i in json.loads(data.data(ROWS_MIME).toStdString())]


class CardEditor(QPlainTextEdit):
    """What a card's text is written in, over the card. Enter or Escape finishes, Shift+Enter
    starts a new line, and so does leaving it: the text is always kept."""

    done = Signal(bool)  # True: the board takes the focus back

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("boardCardEditor")
        self.setAccessibleName("Card text")
        self.setTabChangesFocus(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.document().setDocumentMargin(0)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        new_line = event.key() in _ENTER and event.modifiers() & SHIFT
        if event.key() == Qt.Key.Key_Escape or (event.key() in _ENTER and not new_line):
            event.accept()
            self.done.emit(True)
            return
        if new_line:
            self.insertPlainText("\n")  # Shift+Enter would type a line separator
            event.accept()
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        if event.reason() not in (
            Qt.FocusReason.PopupFocusReason,  # its own right-click menu
            Qt.FocusReason.ActiveWindowFocusReason,
        ):
            self.done.emit(False)


class LineBar(QFrame):
    """The bar under a chosen line: its label, its arrow, and delete."""

    label_changed = Signal(str)
    arrow_chosen = Signal(object)  # an Arrow
    remove_requested = Signal()
    left = Signal()  # Enter or Escape: back to the board

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("boardLineBar")
        self.label_field = QLineEdit()
        self.label_field.setObjectName("boardLineLabel")
        self.label_field.setPlaceholderText("Label")
        self.label_field.setAccessibleName("Line label")
        self.label_field.setMaxLength(200)
        self.label_field.setFixedWidth(200)
        self.label_field.editingFinished.connect(self._on_label)
        self.label_field.installEventFilter(self)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 6, 8, 6)
        row.setSpacing(2)
        row.addWidget(self.label_field)
        row.addSpacing(6)
        self.arrow_buttons: dict[Arrow, QToolButton] = {}
        for arrow in Arrow:
            button = self._button(ARROW_ICONS[arrow], ARROW_TIPS[arrow])
            button.setCheckable(True)
            button.clicked.connect(lambda _=False, a=arrow: self.arrow_chosen.emit(a))
            self.arrow_buttons[arrow] = button
            row.addWidget(button)
        row.addSpacing(6)
        self.remove_button = self._button("delete", "Delete this line (Del)")
        self.remove_button.clicked.connect(self.remove_requested)
        row.addWidget(self.remove_button)
        self.hide()

    def _button(self, name: str, tip: str) -> QToolButton:
        button = PressButton()
        button.setProperty("role", "iconSmall")
        button.setObjectName("boardLineButton")
        button.setFixedSize(34, 34)
        button.setIconSize(QSize(20, 20))
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        set_icon(button, name, "text")
        return button

    def show_line(self, line: Line) -> None:
        if not self.label_field.hasFocus():
            self.label_field.setText(line.label)
        for arrow, button in self.arrow_buttons.items():
            button.setChecked(arrow is line.arrow)

    @Slot()
    def _on_label(self) -> None:
        self.label_changed.emit(self.label_field.text())

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        if (
            watched is self.label_field
            and isinstance(event, QKeyEvent)
            and event.type() == QEvent.Type.KeyPress
            and (event.key() in _ENTER or event.key() == Qt.Key.Key_Escape)
        ):
            self._on_label()
            self.left.emit()
            return True
        return False


@dataclass
class _Writing:
    """The card being written: an own one, or a new one at a place, joined to a card."""

    card_id: int | None
    at: tuple[float, float]
    joined_to: int | None = None


@dataclass
class _Press:
    """A press of the left button, until it is let go."""

    at: QPointF  # on the widget
    kind: str  # "card", "view", "join" or "" for one that starts no drag
    origin: QPointF  # the view when it started
    card_id: int | None = None
    dragging: bool = False
    toggles: bool = False  # Ctrl or Shift was held: the card joins or leaves the choice


class BoardCanvas(QWidget):
    changed = Signal()  # the board changed, by an edit, undo or redo
    state_changed = Signal()  # what is chosen, or whether a line is being drawn, changed
    preview_requested = Signal(int)  # a placed card
    menu_requested = Signal(QPoint)  # at this global point, for the card with the focus
    rows_dropped = Signal(object, QPointF)  # row ids, the place on the board

    def __init__(
        self,
        read_rows: Callable[[Collection[int]], dict[int, PlacedRow]],
        image_path: Callable[[str], Path],
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("boardCanvas")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setMinimumSize(260, 200)
        self._read_rows = read_rows
        self.rows: dict[int, PlacedRow] = {}  # what the placed cards show, by ``source``
        self.arts = CardArts(self.font(), image_path, math_font_file())
        # Copies a picture into the board's own folder, and gives its path there; None if it
        # could not (the board page says so).
        self.keep_picture: Callable[[str], str | None] = lambda stored: stored
        self.history = BoardHistory(Board())
        self._version: Board | None = None  # a version on show, read-only
        self.focused: int | None = None
        self.chosen: set[int] = set()  # the cards an edit acts on; the focused one is in it
        self.line: LineKey | None = None
        self.connecting = False
        self.join_from: int | None = None
        self._join_to: int | None = None
        self._join_point: QPointF | None = None  # the pointer, while a line is dragged
        self.zoom = 1.0
        self.centre = QPointF(0, 0)  # the board's place in the middle of the widget
        self._press: _Press | None = None
        self._drag_by = QPointF(0, 0)  # how far the chosen cards are dragged, not dropped yet
        self._drop_at: QPointF | None = None
        self._writing: _Writing | None = None
        self._whole = True  # the view shows the whole board, and goes on doing so
        self.editor = CardEditor(self)
        self.editor.hide()
        self.editor.done.connect(self.finish_writing)
        self.editor.textChanged.connect(self._place_editor)
        self.line_bar = LineBar(self)
        self.line_bar.label_changed.connect(self._set_label)
        self.line_bar.arrow_chosen.connect(self._set_arrow)
        self.line_bar.remove_requested.connect(self.remove_chosen)
        self.line_bar.left.connect(self._take_focus)
        self.zoom_in_button = self._button("plus", "Zoom in (+)")
        self.zoom_out_button = self._button("minus", "Zoom out (\u2212)")
        self.fit_button = self._button("locate", "Show the whole board (0)")
        self.zoom_in_button.clicked.connect(self.zoom_in)
        self.zoom_out_button.clicked.connect(self.zoom_out)
        self.fit_button.clicked.connect(self.fit)
        self.hint = QLabel(self)
        self.hint.setObjectName("graphKeysHint")
        self.hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hint.hide()
        theme_signal().changed.connect(self._restyle)

    def _button(self, name: str, tip: str) -> QToolButton:
        button = QToolButton(self)
        button.setObjectName("graphRound")
        button.setProperty("role", "iconRound")
        button.setProperty("floating", True)  # over the drawing: it keeps its fill
        button.setFixedSize(BUTTON, BUTTON)
        button.setIconSize(QSize(20, 20))
        button.setToolTip(tip)
        button.setAccessibleName(tip)
        button.setCursor(Qt.CursorShape.PointingHandCursor)
        button.setFocusPolicy(Qt.FocusPolicy.TabFocus)
        set_icon(button, name, "text")
        return button

    @property
    def buttons(self) -> tuple[QToolButton, ...]:
        return (self.zoom_in_button, self.zoom_out_button, self.fit_button)

    # What is shown

    @property
    def board(self) -> Board:
        """The board on show: as it is now, or a version of it."""
        return self.history.board if self._version is None else self._version

    @property
    def read_only(self) -> bool:
        return self._version is not None

    def open(self, history: BoardHistory) -> None:
        """Show another board, whole, with nothing chosen."""
        self.finish_writing(False)
        self.history = history
        self._version = None
        self._let_go()
        self.read_again()
        self.fit()

    def show_version(self, board: Board | None) -> None:
        """Show a version, or the board as it is now (None)."""
        self.finish_writing(False)
        self._version = board
        self._let_go()
        self.read_again()
        self.fit()

    def _let_go(self) -> None:
        self.focused, self.line, self.chosen = None, None, set()
        self._stop_joining()
        self._press = None
        self._drag_by = QPointF(0, 0)

    def read_again(self) -> None:
        """Read the placed rows again: their notes may have changed."""
        self.rows = self._read_rows(self.board.sources())
        self._show_state()

    def _need_rows(self) -> None:
        missing = self.board.sources() - self.rows.keys()
        if missing:
            self.rows.update(self._read_rows(missing))

    def follow(self, ids: Mapping[int, int]) -> None:
        """Cards got other ids (old: new), as the board was stored."""
        if not ids:
            return
        self.focused = ids.get(self.focused, self.focused) if self.focused is not None else None
        self.chosen = {ids.get(i, i) for i in self.chosen}
        if self.line is not None:
            self.line = (ids.get(self.line[0], self.line[0]), ids.get(self.line[1], self.line[1]))
        if self.join_from is not None:
            self.join_from = ids.get(self.join_from, self.join_from)
        if self._join_to is not None:
            self._join_to = ids.get(self._join_to, self._join_to)
        if self._writing is not None:
            for name in ("card_id", "joined_to"):
                old = getattr(self._writing, name)
                setattr(self._writing, name, ids.get(old, old))
        self._show_state()

    def _show_state(self) -> None:
        """After anything changed: what is chosen must still be there, and the hint, the bar
        of a line, the field and what a screen reader says follow."""
        board = self.board
        self._need_rows()
        self.chosen &= set(board.ids())
        if self.focused is not None and self.focused not in board:
            self.focused = None
        if self.line is not None and board.line(self.line) is None:
            self.line = None
        if self.join_from is not None and self.join_from not in board:
            self.join_from = None
        if self._join_to is not None and self._join_to not in board:
            self._join_to = None
        self._place_line_bar()
        self._place_editor()
        self._show_hint()
        self._describe()
        self.update()
        self.state_changed.emit()

    def _describe(self) -> None:
        board = self.board
        self.setAccessibleName(f"Board {board.title}")
        said = f"{len(board.cards)} cards, {len(board.lines)} lines"
        if self.line is not None:
            ends = " and ".join(self.name(i) for i in self.line)
            said = f"Line between {ends}"
        elif self.focused is not None:
            lines = len(board.lines_of(self.focused))
            said = f"{self.name(self.focused)}, {lines} {'line' if lines == 1 else 'lines'}"
        self.setAccessibleDescription(said)

    def name(self, card_id: int, limit: int = 80) -> str:
        return name_of(self.board[card_id], self.rows, limit)

    @Slot()
    def _restyle(self) -> None:
        self.arts.clear()
        self.update()

    def deleted(self, card_id: int) -> bool:
        """A placed card whose row was deleted from its note."""
        card = self.board[card_id]
        row = None if card.source is None else self.rows.get(card.source)
        return not card.own and (row is None or row.deleted)

    def rows_on_board(self) -> list[PlacedRow]:
        """The rows of the placed cards."""
        return [self.rows[i] for i in self.board.sources() if i in self.rows]

    # Places: board units to pixels and back

    def to_view(self, place: QPointF) -> QPointF:
        middle = QPointF(self.width() / 2, self.height() / 2)
        return (place - self.centre) * self.zoom + middle

    def to_board(self, point: QPointF) -> QPointF:
        middle = QPointF(self.width() / 2, self.height() / 2)
        return (point - middle) / self.zoom + self.centre

    def _view_box(self, box: QRectF) -> QRectF:
        return QRectF(self.to_view(box.topLeft()), box.size() * self.zoom)

    def card_box(self, card_id: int) -> QRectF:
        """A card's box, in board units, moved with the drag it is in."""
        box = self.arts.box(self.board[card_id], self.rows)
        if self._dragging_cards() and card_id in self.chosen:
            box.translate(self._drag_by)
        return box

    def card_rect(self, card_id: int) -> QRectF:
        """Where a card is on the widget."""
        return self._view_box(self.card_box(card_id))

    def curve(self, line: Line) -> Curve:
        return curve_between(self.card_box(line.start), self.card_box(line.end))

    def _dragging_cards(self) -> bool:
        return self._press is not None and self._press.dragging and self._press.kind == "card"

    def _size(self, card_id: int) -> tuple[float, float]:
        return self.arts.size(self.board[card_id], self.rows)

    def _taken(self) -> list[Box]:
        boxes = (self.arts.box(card, self.rows) for card in self.board.cards)
        return [(b.left(), b.top(), b.right(), b.bottom()) for b in boxes]

    def card_at(self, point: QPointF) -> int | None:
        place = self.to_board(point)
        return next(
            (c.id for c in reversed(self.board.cards) if self.card_box(c.id).contains(place)), None
        )

    def line_at(self, point: QPointF) -> LineKey | None:
        place = self.to_board(point)
        font = text_font(self.font(), size=LABEL_SIZE)
        for line in reversed(self.board.lines):
            curve = self.curve(line)
            if curve.near(place, self.zoom) or (
                line.label and label_box(line.label, curve.middle, font).contains(place)
            ):
                return line.key
        return None

    def _dots(self) -> list[QPointF]:
        """The dots on the focused card's edge a line is dragged from, on the widget."""
        if self.focused is None or self.read_only or self.connecting or self._writing:
            return []
        return [point for point, _ in side_points(self.card_rect(self.focused))]

    def _on_dot(self, point: QPointF) -> bool:
        return any((point - dot).manhattanLength() <= DOT_REACH for dot in self._dots())

    # The view

    def zoom_by(self, factor: float, at: QPointF | None = None) -> None:
        """Zoom, the place under ``at`` (else the middle) staying where it is."""
        point = at if at is not None else QPointF(self.width() / 2, self.height() / 2)
        place = self.to_board(point)
        self.zoom = min(max(self.zoom * factor, MIN_ZOOM), MAX_ZOOM)
        self.centre += place - self.to_board(point)
        self._view_moved()

    @Slot()
    def zoom_in(self) -> None:
        self.zoom_by(ZOOM)

    @Slot()
    def zoom_out(self) -> None:
        self.zoom_by(1 / ZOOM)

    @Slot()
    def fit(self) -> None:
        """Show the whole board, never larger than it is."""
        whole = QRectF()
        for card in self.board.cards:
            whole = whole.united(self.arts.box(card, self.rows))
        if whole.isEmpty():
            self.zoom, self.centre = 1.0, QPointF(0, 0)
        else:
            room = QSize(max(self.width(), 200), max(self.height(), 160))
            self.zoom = min(
                max(
                    min(
                        (room.width() - 2 * FIT_MARGIN) / whole.width(),
                        (room.height() - 2 * FIT_MARGIN) / whole.height(),
                        1.0,
                    ),
                    MIN_ZOOM,
                ),
                MAX_ZOOM,
            )
            self.centre = whole.center()
        self._view_moved()
        self._whole = True

    def show_card(self, card_id: int) -> None:
        """Move the view, if it must, so the card shows."""
        rect = self.card_rect(card_id).adjusted(-28, -28, 28, 28)
        across = min(rect.left(), 0.0) or max(rect.right() - self.width(), 0.0)
        down = min(rect.top(), 0.0) or max(rect.bottom() - self.height(), 0.0)
        if across or down:
            self.centre += QPointF(across, down) / self.zoom
            self._view_moved()

    def _view_moved(self) -> None:
        self._whole = False
        self._place_line_bar()
        self._place_editor()
        self.update()

    # Choosing

    def focus_card(self, card_id: int | None, *, keep_chosen: bool = False) -> None:
        """Give a card the focus within the board, chosen alone (or with the others)."""
        self.line = None
        self.focused = card_id
        if card_id is None:
            self.chosen = set()
        elif keep_chosen:
            self.chosen.add(card_id)
        else:
            self.chosen = {card_id}
        self._show_state()
        if card_id is not None:
            self.show_card(card_id)

    def focus_line(self, key: LineKey) -> None:
        self.line, self.focused, self.chosen = key, None, set()
        self._show_state()

    def choose_all(self) -> None:
        cards = self.board.ids()
        if cards:
            self.line = None
            self.chosen = set(cards)
            self.focused = self.focused or cards[0]
            self._show_state()

    def clear_choice(self) -> None:
        self.focus_card(None)

    def _start_card(self) -> int | None:
        """Where the keyboard starts when no card has the focus: the one in the middle."""
        if self.line is not None:
            return self.line[0]
        return nearest_card(self.board, (self.centre.x(), self.centre.y()))

    def go(self, way: Way, *, extend: bool = False) -> None:
        """To the nearest card that way. While joining: to the card to join to."""
        if self.connecting and self.join_from is not None:
            found = next_card(self.board, self._join_to or self.join_from, way)
            if found is not None and found != self.join_from:
                self._join_to = found
                self.show_card(found)
                self._show_state()
            elif found is not None:  # past the card it starts from
                beyond = next_card(self.board, found, way)
                if beyond is not None:
                    self._join_to = beyond
                    self.show_card(beyond)
                    self._show_state()
            return
        if self.focused is None:
            self.focus_card(self._start_card())
            return
        found = next_card(self.board, self.focused, way)
        if found is not None:
            self.focus_card(found, keep_chosen=extend)

    def next_line(self) -> None:
        """L: this card's lines, one after the other."""
        card = self.focused if self.focused is not None else (self.line or (None,))[0]
        if card is None:
            return
        lines = [line.key for line in self.board.lines_of(card)]
        if not lines:
            return
        at = lines.index(self.line) + 1 if self.line in lines else 0
        if at == len(lines):  # all round: back to the card
            self.focus_card(card)
            return
        key = lines[at]
        self.focus_line(key)

    # Edits

    def _edit(self, label: str, board: Board, *, merge: object = None) -> bool:
        if self.read_only or not self.history.push(label, board, merge=merge):
            return False
        self._show_state()
        self.changed.emit()
        return True

    def undo(self) -> None:
        self._step(self.history.can_undo, self.history.undo)

    def redo(self) -> None:
        self._step(self.history.can_redo, self.history.redo)

    def _step(self, can: bool, step: Callable[[], Board]) -> None:
        """Undo or redo; the focus goes to a card it changed, or near one it took away."""
        self.finish_writing(self.editor.hasFocus())
        if self.read_only or not can:
            return
        before = self.history.board
        after = step()
        old, new = {c.id: c for c in before.cards}, {c.id: c for c in after.cards}
        touched = [i for i, card in new.items() if old.get(i) != card]
        lines = [line for line in after.lines if before.line(line.key) != line]
        gone = [old[i] for i in old if i not in new]
        target = self.focused
        if touched:
            target = self.focused if self.focused in touched else touched[-1]
        elif lines:
            target = lines[-1].end
        elif gone:
            target = nearest_card(after, (gone[-1].x, gone[-1].y))
        if target is not None and target not in new:
            target = None
        self._need_rows()
        self.focus_card(target)
        self.changed.emit()

    def place_rows(self, node_ids: Iterable[int], at: QPointF | None = None) -> bool:
        """Put rows of notes on the board, unjoined, beside one another and clear of the
        cards there. The last one gets the focus."""
        placed = {row.node_id for row in self.rows_on_board() if not row.deleted}
        wanted = [i for i in dict.fromkeys(node_ids) if i not in placed]
        if self.read_only or not wanted:
            return False
        rows = self._read_rows(wanted)
        place = at if at is not None else self._good_place()
        taken, cards = self._taken(), []
        for node_id in wanted:
            if node_id not in rows:
                continue
            card = Card(self.history.new_id(), 0, 0, source=node_id)
            size = self.arts.size(card, rows)
            x, y = free_place((place.x(), place.y()), size, taken)
            cards.append(replace(card, x=x, y=y))
            taken.append((x - size[0] / 2, y - size[1] / 2, x + size[0] / 2, y + size[1] / 2))
        if not cards:
            return False
        self.rows.update(rows)
        label = "Place row" if len(cards) == 1 else PLACE
        self._edit(label, self.board.with_cards(cards))
        view = QRectF(self.rect())
        if not all(view.contains(self.card_rect(card.id)) for card in cards):
            self.fit()
        self.focus_card(cards[-1].id)
        return True

    def _good_place(self) -> QPointF:
        """The middle of what is on screen."""
        return QPointF(self.centre)

    def new_card(self, at: QPointF | None = None) -> None:
        """Write a new card: at ``at``, unjoined; else beside the card with the focus and
        joined to it, or in the middle."""
        if self.read_only:
            return
        self.finish_writing(False)
        joined_to = None
        size = (120.0, 42.0)
        if at is None and self.focused is not None and not self.connecting:
            joined_to = self.focused
            box = self.card_box(joined_to)
            near = (box.right() + NEW_GAP + size[0] / 2, box.center().y())
            place = free_place(near, size, self._taken())
        elif at is None:
            middle = self._good_place()
            place = free_place((middle.x(), middle.y()), size, self._taken())
        else:
            place = (at.x(), at.y())
        self._stop_joining()
        self._write(_Writing(None, place, joined_to), "")

    def can_write(self, card_id: int) -> bool:
        """One of the board's own cards, unless it is a picture, table or equation."""
        card = self.board[card_id]
        return not self.read_only and card.own and card.type is NodeType.LINE

    def write_card(self, card_id: int) -> bool:
        """Write in one of the board's own cards. False for any other card."""
        if not self.can_write(card_id):
            return False
        card = self.board[card_id]
        self.finish_writing(False)
        self._write(_Writing(card_id, (card.x, card.y)), card.text)
        return True

    def _write(self, writing: _Writing, text: str) -> None:
        self._writing = writing
        self.editor.blockSignals(True)
        self.editor.setPlainText(text)
        self.editor.blockSignals(False)
        self.editor.moveCursor(QTextCursor.MoveOperation.End)
        self._place_editor()
        self.editor.show()
        self.editor.raise_()
        self.editor.setFocus(Qt.FocusReason.OtherFocusReason)
        rect = QRectF(self.editor.geometry())
        if not QRectF(self.rect()).contains(rect):
            self.centre += (rect.center() - QRectF(self.rect()).center()) / self.zoom
            self._view_moved()
        self._show_state()

    @property
    def writing(self) -> bool:
        return self._writing is not None

    def with_writing(self) -> Board:
        """The board with the card being written as it is typed so far, for a draft."""
        writing, board = self._writing, self.history.board
        if writing is None or self.read_only:
            return board
        text = self.editor.toPlainText().strip()
        if writing.card_id is not None:
            return board.with_text(writing.card_id, text) if text else board
        if not text:
            return board
        card = Card(min([0, *board.ids()]) - 1, *writing.at, text)
        return board.with_cards([card])

    @Slot(bool)
    def finish_writing(self, take_focus: bool = True) -> None:
        """Keep what was written, as one undo step. A new card left empty is not made; an own
        card emptied keeps the text it had."""
        writing, self._writing = self._writing, None
        if writing is None:
            return
        text = self.editor.toPlainText().strip()
        if take_focus:
            self._take_focus()  # before the field goes: the focus never lands elsewhere
        self.editor.hide()
        board, target = self.history.board, writing.card_id
        if writing.card_id is not None and writing.card_id in board:
            if text:
                self._edit(WRITE, board.with_text(writing.card_id, text))
        elif text:
            target = self.history.new_id()
            board = board.with_cards([Card(target, *writing.at, text)])
            if writing.joined_to is not None and writing.joined_to in board:
                board = board.joined(writing.joined_to, target)
            self._edit(ADD, board)
        else:
            target = writing.joined_to
        self.focus_card(target)

    def move_chosen(self, across: float, down: float) -> None:
        """Ctrl+Shift+arrow: a step, a run of them being one undo step."""
        cards = self.chosen or ({self.focused} if self.focused is not None else set())
        if cards:
            key = (MOVE, tuple(sorted(cards)))
            self._edit(MOVE, self.board.moved_by(cards, across, down), merge=key)
            if self.focused is not None:
                self.show_card(self.focused)

    @Slot()
    def remove_chosen(self) -> None:
        """Take the chosen line or cards off the board. The notes keep every row."""
        board = self.board
        if self.line is not None:
            card = self.line[0]
            had_focus = self.line_bar.isAncestorOf(QApplication.focusWidget() or self)
            if had_focus:
                self._take_focus()
            if self._edit(REMOVE_LINE, board.without([], [self.line])):
                self.focus_card(card)
            return
        if not self.chosen:
            return
        gone = board[self.focused] if self.focused is not None else None
        if self._edit(REMOVE, board.without(self.chosen)) and gone is not None:
            self.focus_card(nearest_card(self.board, (gone.x, gone.y)))

    def keep_own(self, card_id: int) -> None:
        """A card whose row was deleted becomes the board's own, with its last text."""
        source = self.board[card_id].source
        row = None if source is None else self.rows.get(source)
        if row is not None and row.image_path is not None:
            kept = self.keep_picture(row.image_path)  # its note may be deleted later
            if kept is None:
                return
            row = replace(row, image_path=kept)
        if row is not None and self._edit(KEEP_OWN, self.board.kept_own(card_id, row)):
            self.focus_card(card_id)

    def can_tidy(self) -> bool:
        return not self.read_only and self.focused is not None and bool(self.board.lines)

    @Slot()
    def tidy(self) -> None:
        """Lay the board out around the card with the focus, as one undo step."""
        self.finish_writing(False)
        centre = self.focused
        if centre is None or not self.can_tidy():
            return
        self._edit(TIDY, tidied(self.board, centre, self._size))
        self.fit()
        self.focus_card(centre)

    # Joining

    @Slot()
    def start_joining(self) -> None:
        """Draw a line from the card with the focus, or from the one chosen next."""
        self.finish_writing(False)
        if self.read_only or len(self.board.cards) < 2:
            return
        self.connecting = True
        self.join_from = self.focused
        self._join_to = None
        self.line = None
        self._show_state()

    def stop_joining(self) -> None:
        self._stop_joining()
        self._show_state()

    def _stop_joining(self) -> None:
        self.connecting = False
        self.join_from = self._join_to = self._join_point = None

    def join(self, card_id: int) -> None:
        """End the line at this card, which gets the focus."""
        start = self.join_from
        self._stop_joining()
        if start is not None and start != card_id:
            self._edit(JOIN, self.board.joined(start, card_id))
        self.focus_card(card_id)

    @Slot(str)
    def _set_label(self, text: str) -> None:
        line = self.board.line(self.line) if self.line is not None else None
        if line is not None:
            self._edit(LABEL, self.board.with_line(replace(line, label=text)))

    @Slot(object)
    def _set_arrow(self, arrow: Arrow) -> None:
        line = self.board.line(self.line) if self.line is not None else None
        if line is not None and not self._edit(
            ARROW, self.board.with_line(replace(line, arrow=arrow))
        ):
            self._place_line_bar()  # the button pressed again stays lit

    def finish_label(self) -> None:
        """Keep a label that is still being typed."""
        if self.line is not None and self.line_bar.label_field.hasFocus():
            self._set_label(self.line_bar.label_field.text())

    def rename(self, title: str) -> bool:
        """The board's name, one undo step."""
        return self._edit("Rename board", self.board.renamed(title))

    def write_label(self) -> None:
        if self.line_bar.isVisible():
            self.line_bar.label_field.selectAll()
            self.line_bar.label_field.setFocus(Qt.FocusReason.OtherFocusReason)

    # Keys

    @Slot()
    def _take_focus(self) -> None:
        self.setFocus(Qt.FocusReason.OtherFocusReason)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self._key(event):
            event.accept()
        else:
            super().keyPressEvent(event)

    def _key(self, event: QKeyEvent) -> bool:
        key = Qt.Key(event.key())
        held = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        if key in WAYS:
            return self._arrow_key(WAYS[key], held)
        if key == Qt.Key.Key_A and held == CTRL:
            self.choose_all()
            return True
        if key == Qt.Key.Key_Menu or (key == Qt.Key.Key_F10 and held == SHIFT):
            self.open_menu()
            return True
        if key in (Qt.Key.Key_Plus, Qt.Key.Key_Equal) and held in (NONE, SHIFT):
            self.zoom_in()
            return True
        if key in (Qt.Key.Key_Minus, Qt.Key.Key_Underscore) and held in (NONE, SHIFT):
            self.zoom_out()
            return True
        if held:
            return False
        if key == Qt.Key.Key_0:
            self.fit()
        elif key == Qt.Key.Key_Escape:
            return self._escape()
        elif key in _ENTER:
            self._enter()
        elif key == Qt.Key.Key_L:
            self.next_line()
        elif self.read_only:
            return False
        elif key == Qt.Key.Key_N:
            self.new_card()
        elif key == Qt.Key.Key_C:
            self.start_joining()
        elif key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.remove_chosen()
        elif key == Qt.Key.Key_Space and self.line is not None:
            line = self.board.line(self.line)
            if line is not None:
                self._set_arrow(line.arrow.next)
        else:
            return False
        return True

    def _arrow_key(self, way: Way, held: Qt.KeyboardModifier) -> bool:
        if held in (NONE, SHIFT):
            self.go(way, extend=held == SHIFT)
            return True
        if held == CTRL | SHIFT:
            across = {Way.LEFT: -STEP, Way.RIGHT: STEP}.get(way, 0.0)
            down = {Way.UP: -STEP, Way.DOWN: STEP}.get(way, 0.0)
            self.move_chosen(across, down)
            return True
        return False

    def _escape(self) -> bool:
        if self.connecting:
            self.stop_joining()
        elif self.line is not None:
            self.focus_card(self.line[0])
        elif len(self.chosen) > 1:
            self.focus_card(self.focused)
        elif self.focused is not None:
            self.clear_choice()
        else:
            return False
        return True

    def _enter(self) -> None:
        if self.connecting:
            if self.join_from is None:
                self.join_from = self.focused
                self._show_state()
            elif self._join_to is not None:
                self.join(self._join_to)
        elif self.line is not None:
            if not self.read_only:
                self.write_label()
        elif self.focused is not None:
            self.open_card(self.focused)
        else:
            self.focus_card(self._start_card())

    def open_card(self, card_id: int) -> None:
        """Enter or a double-click: write in an own card, preview a placed one."""
        if not self.write_card(card_id) and not self.board[card_id].own:
            self.preview_requested.emit(card_id)

    def event(self, event: QEvent) -> bool:
        if isinstance(event, QHelpEvent) and event.type() == QEvent.Type.ToolTip:
            card_id = self.card_at(QPointF(event.pos()))
            deleted = card_id is not None and self.deleted(card_id)
            QToolTip.showText(event.globalPos(), DELETED_HINT if deleted else "", self)
            return True
        return super().event(event)

    # Mouse

    def mousePressEvent(self, event: QMouseEvent) -> None:
        event.accept()
        point = event.position()
        if self._writing is not None:
            self.finish_writing(True)
        if event.button() != Qt.MouseButton.LeftButton:
            return
        held = event.modifiers()
        card_id = self.card_at(point)
        if self.connecting:
            if card_id is None:
                self.stop_joining()
            elif self.join_from is None:
                self.join_from = card_id
                self.focus_card(card_id)
            else:
                self.join(card_id)
            self._press = _Press(point, "", QPointF(self.centre))
            return
        toggles = bool(held & (CTRL | SHIFT))
        if self._on_dot(point) and not toggles:
            self.join_from = self.focused
            self._press = _Press(point, "join", QPointF(self.centre))
            return
        if card_id is not None:
            self._press = _Press(point, "card", QPointF(self.centre), card_id, toggles=toggles)
            if toggles:
                if card_id in self.chosen and len(self.chosen) > 1:
                    self.chosen.discard(card_id)
                    self.focused = next(iter(sorted(self.chosen)))
                    self._show_state()
                else:
                    self.focus_card(card_id, keep_chosen=True)
            elif card_id in self.chosen:
                self.focus_card(card_id, keep_chosen=True)  # the others may be dragged too
            else:
                self.focus_card(card_id)
            return
        key = self.line_at(point)
        if key is not None:
            self.focus_line(key)
            self._press = _Press(point, "", QPointF(self.centre))
            return
        self.clear_choice()
        self._press = _Press(point, "view", QPointF(self.centre))

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        point, press = event.position(), self._press
        if press is None:
            self._show_cursor(point)
            return
        by = point - press.at
        if not press.dragging:
            if not press.kind or by.manhattanLength() < QApplication.startDragDistance():
                return
            if press.kind == "card" and self.read_only:
                return
            press.dragging = True
            self.line_bar.hide()
        if press.kind == "view":
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.centre = press.origin - by / self.zoom
            self._view_moved()
        elif press.kind == "card":
            self._drag_by = by / self.zoom
            self.update()
        elif press.kind == "join":
            self._join_point = point
            over = self.card_at(point)
            self._join_to = over if over != self.join_from else None
            self.update()

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        event.accept()
        press, by = self._press, self._drag_by
        if press is None or event.button() != Qt.MouseButton.LeftButton:
            return
        self._press, self._drag_by = None, QPointF(0, 0)
        if press.kind == "join":
            target = self._join_to
            if press.dragging and target is not None:
                self.join(target)
            else:
                self.stop_joining()
        elif press.kind == "card":
            if press.dragging:
                self._edit(MOVE, self.board.moved_by(self.chosen, by.x(), by.y()))
                self.update()
            elif not press.toggles and len(self.chosen) > 1:
                self.focus_card(press.card_id)  # a plain click on one of several
        self._show_cursor(event.position())

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        event.accept()
        if event.button() != Qt.MouseButton.LeftButton or self.connecting:
            return
        self._press = None
        card_id = self.card_at(event.position())
        if card_id is not None:
            self.focus_card(card_id)
            self.open_card(card_id)
            return
        key = self.line_at(event.position())
        if key is not None:
            self.focus_line(key)
            if not self.read_only:
                self.write_label()
        else:
            self.new_card(self.to_board(event.position()))

    def _show_cursor(self, point: QPointF) -> None:
        if self._on_dot(point):
            self.setCursor(Qt.CursorShape.CrossCursor)
        elif self.card_at(point) is not None or self.line_at(point) is not None:
            self.setCursor(Qt.CursorShape.PointingHandCursor)
        else:
            self.setCursor(Qt.CursorShape.ArrowCursor)

    def wheelEvent(self, event: QWheelEvent) -> None:
        pixels = event.pixelDelta()
        if not pixels.isNull() and not event.modifiers() & CTRL:  # two fingers on a trackpad
            self.centre -= QPointF(pixels) / self.zoom
            self._view_moved()
        elif event.angleDelta().y():
            self.zoom_by(WHEEL_ZOOM ** (event.angleDelta().y() / 120), event.position())
        event.accept()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        event.accept()
        if event.reason() == QContextMenuEvent.Reason.Keyboard:
            return  # its key press opened the menu
        card_id = self.card_at(QPointF(event.pos()))
        if card_id is not None and not self.connecting:
            self.focus_card(card_id, keep_chosen=card_id in self.chosen)
            self.menu_requested.emit(event.globalPos())

    def open_menu(self) -> None:
        """Shift+F10 or the Menu key: the menu of the card with the focus."""
        if self.focused is not None:
            rect = self.card_rect(self.focused).toRect()
            self.menu_requested.emit(self.mapToGlobal(rect.bottomLeft() + QPoint(12, 6)))

    # Rows dragged from the panel

    def _takes(self, data: QMimeData) -> bool:
        return not self.read_only and data.hasFormat(ROWS_MIME)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._takes(event.mimeData()):
            event.acceptProposedAction()
        else:
            event.ignore()  # a PDF goes on to the window

    def dragMoveEvent(self, event: QDragMoveEvent) -> None:
        if self._takes(event.mimeData()):
            self._drop_at = event.position()
            self.update()
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event: QEvent) -> None:
        self._drop_at = None
        self.update()

    def dropEvent(self, event: QDropEvent) -> None:
        self._drop_at = None
        if not self._takes(event.mimeData()):
            event.ignore()
            return
        event.acceptProposedAction()
        self.rows_dropped.emit(
            rows_from_mime(event.mimeData()), self.to_board(QPointF(event.position()))
        )

    # Focus

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.update()

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.update()

    # Drawing and layout

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        for index, button in enumerate(self.buttons):
            button.move(self.width() - MARGIN - BUTTON, MARGIN + index * BUTTON_STEP)
        if self._whole:  # as a panel opens, or the page gets its size
            self.fit()
        else:
            self._view_moved()
        self._show_hint()

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.FontChange and hasattr(self, "arts"):
            self.arts = CardArts(self.font(), self.arts.image_path, math_font_file())

    def _show_hint(self) -> None:
        text = ""
        if self.connecting and self.join_from is None:
            text = START_HINT
        elif self.connecting and self.join_from is not None:
            start = self.name(self.join_from, HINT_NAME)
            if self._join_to is None:
                text = f"From {start}  ·  Arrows or a click pick a card  ·  Esc stop"
            else:
                end = self.name(self._join_to, HINT_NAME)
                text = f"From {start} to {end}  ·  Arrows another card  ·  Enter join  ·  Esc stop"
        elif self.focused is not None and self.deleted(self.focused) and not self.read_only:
            text = DELETED_HINT
        if text != self.hint.text():
            self.hint.setText(text)
        self.hint.setVisible(bool(text))
        self.hint.setWordWrap(False)
        room = self.width() - 2 * MARGIN
        if self.hint.sizeHint().width() > room:
            self.hint.setWordWrap(True)
            self.hint.resize(room, self.hint.heightForWidth(room))
        else:
            self.hint.adjustSize()
            self.hint.resize(self.hint.width(), max(self.hint.height(), HINT_HEIGHT))
        self.hint.move(
            (self.width() - self.hint.width()) // 2, self.height() - MARGIN - self.hint.height()
        )

    def _place_line_bar(self) -> None:
        line = self.board.line(self.line) if self.line is not None else None
        if line is None or self.read_only:
            if self.line_bar.isAncestorOf(QApplication.focusWidget() or self):
                self._take_focus()
            self.line_bar.hide()
            return
        bar = self.line_bar
        bar.show_line(line)
        bar.adjustSize()
        middle = self.to_view(self.curve(line).middle)
        left = min(max(middle.x() - bar.width() / 2, 8), self.width() - bar.width() - 8)
        ends = [self.card_rect(line.start), self.card_rect(line.end)]
        under = max(rect.bottom() for rect in ends) + 12
        over = min(rect.top() for rect in ends) - 12 - bar.height()
        lowest = self.height() - bar.height() - 8
        # Right by the line, unless it hides a card the line joins: then beside the two.
        tops = [middle.y() + 20, middle.y() - 20 - bar.height(), under, over]
        fits = [top for top in tops if 8 <= top <= lowest]
        clear = (
            top
            for top in fits
            if not any(QRectF(left, top, bar.width(), bar.height()).intersects(r) for r in ends)
        )
        top = next(clear, fits[0] if fits else 8)
        bar.move(round(left), round(top))
        bar.show()
        bar.raise_()

    @Slot()
    def _place_editor(self) -> None:
        """The field over the card being written, as wide and high as its text needs."""
        writing = self._writing
        if writing is None:
            return
        font = text_font(self.font())
        font.setPixelSize(max(round(font.pixelSize() * self.zoom), 9))
        self.editor.setFont(font)
        width = (TEXT_WIDTH + 2 * PAD_X) * self.zoom
        document = self.editor.document()
        document.setTextWidth(width - 2 * PAD_X * self.zoom)
        pad_x, pad_y = round(PAD_X * self.zoom), round(PAD_Y * self.zoom)
        lines = sum(max(block.layout().lineCount(), 1) for block in _blocks(self.editor))
        height = lines * self.editor.fontMetrics().lineSpacing() + 2 * pad_y + 6
        middle = self.to_view(QPointF(*writing.at))
        self.editor.setViewportMargins(pad_x, pad_y, pad_x, pad_y)
        self.editor.setGeometry(
            round(middle.x() - width / 2), round(middle.y() - height / 2), round(width), height
        )

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        frame = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        active = self.hasFocus()
        painter.setPen(QPen(QColor(tokens.accent if active else tokens.border), 1))
        painter.setBrush(QColor(tokens.surface_sunken))
        painter.drawRoundedRect(frame, RADIUS, RADIUS)
        painter.setClipRect(frame.adjusted(1, 1, -1, -1))
        self._paint_dots(painter, QColor(tokens.border))
        painter.save()
        painter.translate(self.width() / 2, self.height() / 2)
        painter.scale(self.zoom, self.zoom)
        painter.translate(-self.centre)
        self._paint_board(painter)
        painter.restore()
        painter.setPen(QPen(QColor(tokens.surface_sunken), 1.5))
        painter.setBrush(QColor(tokens.accent))
        for dot in self._dots():
            painter.drawEllipse(dot, DOT_SIZE, DOT_SIZE)
        if self._drop_at is not None:
            painter.setPen(QPen(QColor(tokens.accent), 2, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            box = QRectF(0, 0, 160 * self.zoom, 56 * self.zoom)
            box.moveCenter(self._drop_at)
            painter.drawRoundedRect(box, design_scale.MEDIUM, design_scale.MEDIUM)
        painter.end()

    def _paint_dots(self, painter: QPainter, colour: QColor) -> None:
        step = DOTS * self.zoom
        while step < 16:
            step *= 2
        start = self.to_view(QPointF(0, 0))
        painter.setPen(QPen(colour, 1.6))
        left, top = start.x() % step, start.y() % step
        points = [
            QPointF(left + i * step, top + j * step)
            for i in range(int(self.width() / step) + 1)
            for j in range(int(self.height() / step) + 1)
        ]
        painter.drawPoints(points)

    def _paint_board(self, painter: QPainter) -> None:
        board, tokens = self.board, current_tokens()
        font = text_font(self.font(), size=LABEL_SIZE)
        shown = QRectF(
            self.to_board(QPointF(0, 0)), self.to_board(QPointF(self.width(), self.height()))
        )
        labels = []
        for line in board.lines:
            curve = self.curve(line)
            if not curve.path.boundingRect().adjusted(-120, -40, 120, 40).intersects(shown):
                continue
            chosen = line.key == self.line
            paint_line(painter, curve, line.arrow, chosen=chosen)
            if line.label:
                labels.append((line, curve, chosen))
        self._paint_new_line(painter)
        writing = self._writing.card_id if self._writing is not None else None
        for card in board.cards:
            box = self.card_box(card.id)
            if card.id == writing or not box.adjusted(-12, -12, 12, 12).intersects(shown):
                continue
            look = CardLook(
                focused=card.id == self.focused,
                chosen=card.id in self.chosen,
                target=card.id == self._join_to,
            )
            self.arts.of(card, self.rows).paint(painter, box, look)
        for line, curve, chosen in labels:  # over the cards, so a short line's still reads
            box = label_box(line.label, curve.middle, font)
            colour = tokens.accent if chosen else tokens.text
            paint_label(painter, line.label, box, font, tokens.surface_sunken, colour)

    def _paint_new_line(self, painter: QPainter) -> None:
        """The line being drawn, or the one to the card being written."""
        writing = self._writing
        if writing is not None and writing.joined_to is not None:
            place = QRectF(0, 0, 40, 30)
            place.moveCenter(QPointF(*writing.at))
            curve = curve_between(self.card_box(writing.joined_to), place)
            paint_line(painter, curve, dashed=True)
            return
        if self.join_from is None:
            return
        start = self.card_box(self.join_from)
        if self._join_to is not None:
            curve = curve_between(start, self.card_box(self._join_to))
        elif self._join_point is not None:
            end = self.to_board(self._join_point)
            aim = QRectF(end.x() - 1, end.y() - 1, 2, 2)
            facing = curve_between(start, aim)
            curve = curve_to(facing.start, facing.start_way, end, facing.end_way)
        else:
            return
        paint_line(painter, curve, dashed=True)


def _blocks(editor: QPlainTextEdit) -> Iterator[QTextBlock]:
    block = editor.document().begin()
    while block.isValid():
        yield block
        block = block.next()


def bind_undo(owner: QWidget, canvas: BoardCanvas) -> None:
    """The keys for undo and redo on ``owner``. Fields have an undo of their own."""

    def free() -> bool:
        return not popup_open(owner) and not isinstance(
            QApplication.focusWidget(), QLineEdit | QPlainTextEdit
        )

    shortcuts.bind(owner, "undo", canvas.undo, guard=free)
    shortcuts.bind(owner, "redo", canvas.redo, guard=free)

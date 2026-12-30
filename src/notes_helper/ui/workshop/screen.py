"""The Workshop screen (task 8.7, ``docs/design/Workshop — Overview and notebook.svg``):
the study tools, apart from the reader.

A switch at the top, like the reader's Notes / Split / PDF only one, picks the tool:
Flashcards, Concept maps or Graph sketcher. The tool last used is kept.

- For every notebook (``notebook_id`` None, from Home) Flashcards and Concept maps list the
  notebooks, Getting started left out, in the Notebooks screen's order. A row opens that
  notebook on the same tool.
- For one notebook (from inside it, or from its row) they show that notebook only, and
  "Workshop" before its name leads back to every notebook.
- Concept maps (task 8.11, ``docs/design/Workshop — Concept maps.svg``): a notebook's row has
  its boards to open and a + for a new one; one notebook shows its boards as tiles
  (``boards_page``), and an open board takes the page (``board_page``).
- Graph sketcher (task 8.10, ``graph_page``) is one page for the whole app, not split by
  notebook. It is built when first shown.

- Flashcards (task 8.8, ``docs/design/Workshop — Flashcards.svg``): a notebook's row says how
  many cards are due; one notebook lists its notes, each with Drill (``cards_page``). A review
  or drill takes the page (``review_page``), its progress in place of the switch. It starts at
  once: whether a drill counts is a setting. Left with "Open in note", or by going anywhere
  else, it waits, and shows again the next time the Workshop does.
- Reschedule (task 8.9) moves the dates of cards of the notebooks on screen, from a menu:
  Postpone puts off the due ones best remembered, Bring forward makes coming ones due today.
  Undo waits in a strip beside the switch, until a review or drill starts or the Workshop is
  left.
- The Card box (task 9.12, ``box_page``) opens from Flashcards: the coming days and every
  card. What it does with cards (another day, pause, start again as new) is stored here, and
  is a step for the same Undo. A card opened in its note has its way back there.

"Back to notes" shows when the Workshop was opened from a notebook, and then a graph can go
into that note. The window knows where that was: the screen only asks (``back_requested``,
``graph_insert_requested``, ``row_open_requested``). An open board is stored when it is left:
the window calls ``leave_board`` before any other screen shows.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Collection, Sequence
from datetime import UTC, date, datetime
from itertools import pairwise
from pathlib import Path
from random import Random
from typing import Final, NamedTuple

from PySide6.QtCore import QEvent, QPoint, QSettings, QSize, Qt, Signal, Slot
from PySide6.QtGui import QIcon, QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core import design_scale
from notes_helper.core.board import DEFAULT_TITLE, BoardInfo
from notes_helper.core.card_box import (
    box_cards,
    movable,
    move_to,
    moved_text,
    new_again_text,
    paused_text,
    spread,
    spread_start,
    spread_text,
)
from notes_helper.core.flashcards import (
    CardRow,
    Moved,
    Rules,
    Session,
    all_due,
    bring_forward,
    count_due,
    drill_cards,
    due_cards,
    forward_choices,
    forward_text,
    local_day,
    mixed,
    postponable,
    postpone,
    postpone_choices,
    postponed_text,
)
from notes_helper.core.graph import Graph
from notes_helper.core.hoist import find
from notes_helper.core.library import shown_initials
from notes_helper.core.model import NotebookSummary
from notes_helper.core.settings_defs import WorkshopTool
from notes_helper.db.repository import SAVE_ERRORS, Repository
from notes_helper.ui import motion, shortcuts
from notes_helper.ui.icon_motion import animate_icons
from notes_helper.ui.icons import icon
from notes_helper.ui.library.notebook_card import ElidedLabel
from notes_helper.ui.library.notebooks_screen import PressButton
from notes_helper.ui.overlay import NamePopup, popup_open, show_popup
from notes_helper.ui.reader.breadcrumb import SEPARATOR
from notes_helper.ui.reader.note_nav import NavButton
from notes_helper.ui.reader.state import ReaderState
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import ICON_PROPERTY, set_icon, theme_signal
from notes_helper.ui.workshop import boards_page
from notes_helper.ui.workshop.board_page import BoardPage
from notes_helper.ui.workshop.boards_page import BoardsList
from notes_helper.ui.workshop.box_page import BoxPage
from notes_helper.ui.workshop.cards_page import CardsPage, DueLabel, cards_text
from notes_helper.ui.workshop.graph_page import GraphPage
from notes_helper.ui.workshop.picture import PictureLabel
from notes_helper.ui.workshop.review_page import UNDO_TEXT, ReviewPage, Scope

TITLE: Final = "Workshop"
BACK_TEXT: Final = "Back to notes"
REVIEW_TEXT: Final = "Review all due"
OVERDUE_TIP: Final = "The most overdue cards come first"
MIXED_TIP: Final = "Learnt and new cards, mixed"
NOTHING_DUE_TEXT: Final = "Nothing due"
DRILL_ALL_TEXT: Final = "Drill all"
RESCHEDULE_TEXT: Final = "Reschedule"
BOX_TEXT: Final = "Card box"
BOX_TIP: Final = "Every card, and the days they come back"
RESCHEDULE_TIP: Final = "Put due cards off, or bring coming ones forward"
NOTHING_TO_MOVE_TIP: Final = "No learnt card is due, and none comes back in the next 7 days"
POSTPONE_HEAD: Final = "Postpone, best remembered first"
NOTHING_LEARNT_TEXT: Final = "No learnt card is due"
FORWARD_HEAD: Final = "Bring forward to today"
NOTHING_COMING_TEXT: Final = "No card comes back in the next 7 days"
NOT_MOVED_TEXT: Final = "The dates could not be saved. Try again."
NOT_STORED_TEXT: Final = "This could not be saved. Try again."
EVERY_NOTEBOOK: Final = "All notebooks"
INSERT_TEXT: Final = "Insert into note"
INSERT_TIP: Final = "Insert this graph into the note you came from"
NO_NOTE_TIP: Final = "Open the Workshop from a note to insert this graph"
ALL_NOTEBOOKS_TIP: Final = "Show every notebook"
NO_NOTEBOOKS_TITLE: Final = "No notebooks yet"
NO_NOTEBOOKS_TEXT: Final = "Make a notebook first. Its cards and boards then show here."
GO_TO_NOTEBOOKS: Final = "Go to Notebooks"
NEW_BOARD_TEXT: Final = "New board"
ADD_ROWS_TEXT: Final = "Add from notes"
CHIPS: Final = 3  # boards on a notebook's row
CHIP_WIDTH: Final = 170  # a longer name ends in "…"
NAME_SHARE: Final = 0.26  # of a row's width, so the boards of every row start in line
NARROW: Final = 1000  # px: "Back to notes" is only its arrow below this, beside other buttons
ROW_HEIGHT: Final = 78
HEADER_HEIGHT: Final = 52  # its tallest button
PILL_RADIUS: Final = design_scale.pill(40)
MARGINS: Final = (36, 28, 40, 0)  # the graph sketcher keeps 24 px under itself
FULL_MARGINS: Final = (24, 24, 24, 0)  # in full screen (task 9.26)


class _Move(NamedTuple):
    """One use of Reschedule, or one step in the Card box, for Undo: what takes it back, and
    what the strip says."""

    undo: Callable[[], None]
    text: str
    short: str  # where the whole text has no room


class ToolText(NamedTuple):
    label: str
    icon: str
    empty: str = ""  # nothing there yet: on a notebook's row, and as the empty page's title
    empty_text: str = ""  # the line under that title


TOOLS: Final[dict[WorkshopTool, ToolText]] = {
    WorkshopTool.FLASHCARDS: ToolText(
        "Flashcards",
        "cards",
        "No cards yet",
    ),
    WorkshopTool.CONCEPT_MAPS: ToolText(
        "Concept maps",
        "concept_map",
        "No boards yet",
        "Lay out rows of your notes and ideas of your own, and draw the lines yourself.",
    ),
    WorkshopTool.GRAPH_SKETCHER: ToolText("Graph sketcher", "graph"),
}


class _ToolButton(PressButton):
    """A tool in the switch: its icon and its name, in the accent colour while chosen."""

    def __init__(self, tool: WorkshopTool, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.tool = tool
        text = TOOLS[tool]
        self._icon_name = text.icon
        self.setProperty("role", "workshopTool")
        self.setCheckable(True)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.setText(f" {text.label}")  # a little room after the icon
        self.setAccessibleName(text.label)
        self.setIconSize(QSize(20, 20))
        self.setFixedHeight(40)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.toggled.connect(self._restyle)
        theme_signal().changed.connect(self._restyle)
        self._restyle()

    @Slot()
    def _restyle(self) -> None:
        tokens = current_tokens()
        self.setIcon(icon(self._icon_name, tokens.accent if self.isChecked() else tokens.text))


class _ChipsHost(QWidget):
    """Where the boards of a row go. It says when its own room changed: the row's
    ``resizeEvent`` comes before its layout has done its work."""

    resized = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("workshopChips")
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.hide()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.resized.emit()


class NotebookRow(NavButton):
    """One notebook: its initials, its name and what the tool has for it. The whole row is
    a button, pressed with a click, Enter or Space. For concept maps it holds buttons of its
    own: the boards changed last, "+3" for the others, and + for a new one."""

    board_requested = Signal(int)  # one of its boards
    new_board_requested = Signal(int)

    def __init__(self, summary: NotebookSummary, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("workshopRow")
        self.notebook_id = summary.notebook.id
        self._name = summary.notebook.name
        self.setFixedHeight(ROW_HEIGHT)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(f"Open {self._name} in the Workshop")
        letters = shown_initials(summary.notebook)
        tile = QLabel(letters)
        tile.setObjectName("workshopTile")
        tile.setProperty("long", len(letters) > 2)  # the student's own can be three (9.6)
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setFixedSize(48, 48)
        self.name_label = ElidedLabel(self._name)
        self.name_label.setProperty("role", "cardTitle")
        self.status_label = QLabel()
        self.status_label.setProperty("role", "muted")
        self.due = DueLabel()  # flashcards: how many are due, or when the next ones are
        self.due.hide()
        self._boards: list[BoardInfo] | None = None  # None: not the tool shown
        self.chips: list[NavButton] = []
        self._chips_host = _ChipsHost()
        self._chips_host.resized.connect(self._fit_chips)
        self.new_button = PressButton()
        self.new_button.setObjectName("graphRound")
        self.new_button.setProperty("role", "iconRound")
        self.new_button.setFixedSize(40, 40)
        self.new_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_button.setToolTip(f"New board in {self._name}")
        self.new_button.setAccessibleName(f"New board in {self._name}")
        set_icon(self.new_button, "plus", "text")
        self.new_button.clicked.connect(lambda: self.new_board_requested.emit(self.notebook_id))
        self.new_button.hide()
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 0, 18, 0)
        row.setSpacing(14)
        row.addWidget(tile)
        row.addWidget(self.name_label, 1)
        row.addWidget(self.status_label)
        row.addWidget(self.due)
        row.addWidget(self._chips_host)
        row.addWidget(self.new_button)
        row.addWidget(PictureLabel("chevron_right", 24))
        self._row = row
        for label in self.findChildren(QLabel):  # the click is the row's
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)
        self.setAccessibleName(f"{self._name}: {text}")

    def set_cards(
        self, cards: list[CardRow] | None, now: datetime, rules: Rules, paused: int = 0
    ) -> None:
        """The notebook's flashcards; None for another tool. ``paused``: how many more it has
        that are paused."""
        self.due.setVisible(bool(cards))
        if cards is not None and not cards and paused:
            self.set_status(f"{cards_text(paused)} paused")
        if cards:
            count, today = count_due(cards, now, rules), local_day(now)
            self.due.show_count(count, today)
            self.set_status(cards_text(count.cards))
            due = self.due.label.text()
            self.setAccessibleName(f"{self._name}: {cards_text(count.cards)}, {due}")

    def set_boards(self, boards: list[BoardInfo] | None) -> None:
        """The notebook's boards, the last changed first; None for another tool."""
        self._boards = boards
        maps = boards is not None
        self.new_button.setVisible(maps)
        self._chips_host.setVisible(maps)
        self.status_label.setVisible(not boards)
        # With boards on show, the names take the same room, so what follows is in line.
        policy = QSizePolicy.Policy.Fixed if maps else QSizePolicy.Policy.Ignored
        self.name_label.setSizePolicy(policy, QSizePolicy.Policy.Preferred)
        self._row.setStretchFactor(self.name_label, 0 if maps else 1)
        self._row.setStretchFactor(self._chips_host, 1 if maps else 0)
        for chip in self.chips:
            chip.hide()
            chip.deleteLater()
        self.chips = []
        if boards:
            count = len(boards)
            self.setAccessibleName(f"{self._name}: {count} board{'' if count == 1 else 's'}")
            for info in boards[:CHIPS]:
                self.chips.append(self._chip(info))
            more = NavButton("", self._chips_host)
            more.setObjectName("workshopChip")
            more.setToolTip(f"Every board of {self._name}")
            more.clicked.connect(self.click)
            self.chips.append(more)
        self._fit_name()
        self._row.activate()
        self._fit_chips()

    def _chip(self, info: BoardInfo) -> NavButton:
        chip = NavButton("", self._chips_host)
        chip.setObjectName("workshopChip")
        metrics = chip.fontMetrics()
        chip.setText(metrics.elidedText(info.title, Qt.TextElideMode.ElideRight, CHIP_WIDTH))
        chip.setToolTip(f"Open {info.title}")
        chip.setAccessibleName(f"Open {info.title}")
        chip.setCursor(Qt.CursorShape.PointingHandCursor)
        chip.clicked.connect(lambda: self.board_requested.emit(info.note_id))
        return chip

    def _fit_name(self) -> None:
        if self._boards is None:
            self.name_label.setMinimumWidth(0)
            self.name_label.setMaximumWidth(16777215)
            return
        self.name_label.setFixedWidth(max(round(self.width() * NAME_SHARE), 120))

    @Slot()
    def _fit_chips(self) -> None:
        """As many boards as fit, and how many more there are."""
        if not self._boards or not self.chips:
            return
        *chips, more = self.chips
        room, left, shown = self._chips_host.width(), 0, 0
        height = self._chips_host.height()
        more.setText(f"+{len(self._boards)}")
        spare = more.sizeHint().width()
        for index, chip in enumerate(chips):
            wide = chip.sizeHint().width()
            last = index == len(self._boards) - 1
            fits = left + wide + (0 if last else spare + 8) <= room and shown == index
            chip.setVisible(fits)
            if fits:
                chip.setGeometry(left, (height - 38) // 2, wide, 38)
                left += wide + 8
                shown += 1
        rest = len(self._boards) - shown
        more.setVisible(rest > 0)
        more.setText(f"+{rest}")
        more.setGeometry(left, (height - 38) // 2, more.sizeHint().width(), 38)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit_name()


class _EmptyPage(QFrame):
    """A tool with nothing in it yet: its icon, a title and a line of text."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("workshopEmpty")
        self.setProperty("role", "card")
        self.setFixedHeight(380)
        self._icon = PictureLabel("cards", 32)
        self._icon.setObjectName("workshopEmptyIcon")
        self._icon.setFixedSize(72, 72)
        self.title_label = QLabel()
        self.title_label.setObjectName("workshopEmptyTitle")
        self.text_label = QLabel()
        self.text_label.setProperty("role", "muted")
        self.text_label.setWordWrap(True)
        column = QVBoxLayout(self)
        column.setSpacing(12)
        column.addStretch()
        column.addWidget(self._icon, 0, Qt.AlignmentFlag.AlignHCenter)
        column.addSpacing(8)
        for label in (self.title_label, self.text_label):
            label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            column.addWidget(label)
        column.addStretch()

    def show_tool(self, tool: WorkshopTool) -> None:
        text = TOOLS[tool]
        self._icon.set_name(text.icon)
        self.title_label.setText(text.empty)
        self.text_label.setText(text.empty_text)


class WorkshopScreen(QWidget):
    """``notebooks`` gives the notebooks to list, in order. ``back_requested`` fires for
    "Back to notes", ``notebooks_requested`` for "Go to Notebooks", and
    ``graph_insert_requested(graph)`` for "Insert into note"."""

    back_requested = Signal()
    graph_insert_requested = Signal(object)  # a core.graph.Graph
    notebooks_requested = Signal()
    row_open_requested = Signal(int, int)  # a note, and its row to show in focus mode
    full_screen_requested = Signal()  # the graph's button (task 9.26)

    def __init__(
        self,
        notebooks: Callable[[], list[NotebookSummary]],
        prefs: AppSettings,
        repo: Repository,
        library_dir: Path,
        settings: QSettings | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("workshopScreen")
        self._repo = repo
        self._library_dir = library_dir
        self._state = ReaderState(settings)
        self.board_page: BoardPage | None = None  # built when first shown
        self._board_open = False
        self.box_page: BoxPage | None = None  # built when first shown
        self._box_open = False
        self.editing_note: Callable[[], int | None] = lambda: None  # the reader's open edit
        self._back = False  # there is a note to go back to
        self._opened = False
        self.graph_page: GraphPage | None = None  # built when first shown
        self._read_notebooks = notebooks
        self._prefs = prefs
        self.rng = Random()
        self._summaries: list[NotebookSummary] = []
        self._every_card: list[CardRow] = []  # every notebook's flashcards, in the rows' order
        self._cards: list[CardRow] = []  # the ones not paused
        self._paused: list[CardRow] = []  # the paused ones, which only the Card box shows
        self._moves: list[_Move] = []  # what Undo can take back, the latest last
        self.clock: Callable[[], datetime] = lambda: datetime.now(UTC)
        self.review = ReviewPage(repo, library_dir, prefs)
        self.review.clock = lambda: self.clock()
        self.review.finished.connect(self.end_review)
        self.review.ended.connect(self._on_review_ended)
        self.review.open_requested.connect(self.row_open_requested)
        self._notebook_id: int | None = None
        self._tool = prefs.get(store.WORKSHOP_TOOL)
        self.rows: list[NotebookRow] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(*MARGINS)
        layout.setSpacing(24)
        self._top_bar = QWidget()  # the header and the tools: hidden in full screen (9.26)
        top = QVBoxLayout(self._top_bar)
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(24)
        top.addLayout(self._build_header())
        self._tool_row = QHBoxLayout()
        self._tool_row.setSpacing(28)
        self._tool_row.addWidget(self._build_switch())
        self._no_bar = QWidget()  # beside the switch when the tool has no bar of its own
        self._no_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        beside = QHBoxLayout(self._no_bar)
        beside.setContentsMargins(0, 0, 0, 0)
        beside.addStretch(1)
        beside.addWidget(self._build_reschedule_strip())
        self._tool_row.addWidget(self._no_bar, 1)
        self._tool_row.addWidget(self.review.bar, 1)
        top.addLayout(self._tool_row)
        layout.addWidget(self._top_bar)
        layout.addWidget(self._build_pages(), 1)
        self._show()

    def _build_header(self) -> QHBoxLayout:
        self.title_label = QLabel(TITLE)
        self.title_label.setProperty("role", "screenTitle")
        self.crumb_button = NavButton(TITLE)
        self.crumb_button.setObjectName("workshopCrumb")
        self.crumb_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.crumb_button.setToolTip(ALL_NOTEBOOKS_TIP)
        self.crumb_button.clicked.connect(self.show_all)
        self._separator = QLabel(SEPARATOR)
        self._separator.setObjectName("workshopSeparator")
        self.book_button = NavButton()  # the notebook, with a board of it open
        self.book_button.setObjectName("workshopCrumb")
        self.book_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.book_button.clicked.connect(self.close_board)
        self._board_separator = QLabel(SEPARATOR)
        self._board_separator.setObjectName("workshopSeparator")
        self.name_label = ElidedLabel()
        self.name_label.setProperty("role", "screenTitle")
        self.name_field = QLineEdit()
        self.name_field.setObjectName("boardName")
        self.name_field.setAccessibleName("Board name")
        self.name_field.setMaxLength(200)
        self.name_field.setMinimumWidth(120)
        self.name_field.setMaximumWidth(420)
        self.name_field.editingFinished.connect(self._name_done)
        self.name_field.installEventFilter(self)
        self.name_field.hide()
        self.back_button = NavButton(f" {BACK_TEXT}")
        self.back_button.setAccessibleName(BACK_TEXT)
        self.back_button.setProperty("role", "plainLarge")
        self.back_button.setIconSize(QSize(22, 22))
        set_icon(self.back_button, "back", "text", 22)
        self.back_button.setToolTip("Go back to your note, where you left it")
        self.back_button.clicked.connect(self.back_requested)
        self.review_button = NavButton(REVIEW_TEXT)
        self.review_button.setProperty("role", "primaryLarge")
        self.review_button.clicked.connect(self.review_due)
        self.drill_button = NavButton(DRILL_ALL_TEXT)
        self.drill_button.setProperty("role", "plainLarge")
        self.drill_button.setToolTip("Go through every card of this notebook")
        self.drill_button.clicked.connect(self._on_drill_all)
        self.box_button = NavButton(BOX_TEXT)
        self.box_button.setAccessibleName(BOX_TEXT)
        self.box_button.setProperty("role", "plainLarge")
        self.box_button.setIconSize(QSize(20, 20))
        self.box_button.setToolTip(BOX_TIP)
        self.box_button.clicked.connect(self.show_box)
        self.reschedule_button = NavButton(f"{RESCHEDULE_TEXT} ")  # a little room before the arrow
        self.reschedule_button.setAccessibleName(RESCHEDULE_TEXT)
        self.reschedule_button.setProperty("role", "plainLarge")
        self.reschedule_button.setLayoutDirection(Qt.LayoutDirection.RightToLeft)  # icon after
        self.reschedule_button.setIconSize(QSize(18, 18))
        set_icon(self.reschedule_button, "chevron_down", "text", 18)
        self.reschedule_button.clicked.connect(self._open_reschedule_menu)
        self.reschedule_menu = QMenu(self)  # not the button's: that is laid out right to left
        self.reschedule_menu.aboutToShow.connect(lambda: self._light_reschedule(True))
        self.reschedule_menu.aboutToHide.connect(lambda: self._light_reschedule(False))
        self.insert_button = NavButton(INSERT_TEXT)
        self.insert_button.setProperty("role", "primaryLarge")
        self.insert_button.clicked.connect(self._insert_graph)
        self.new_board_button = NavButton(f" {NEW_BOARD_TEXT}")
        self.new_board_button.setAccessibleName(NEW_BOARD_TEXT)
        self.new_board_button.clicked.connect(self._on_new_board)
        self.add_rows_button = NavButton(f" {ADD_ROWS_TEXT}")
        self.add_rows_button.setAccessibleName(ADD_ROWS_TEXT)
        self.add_rows_button.setToolTip("Place rows from this notebook's notes on the board")
        self.add_rows_button.clicked.connect(self._on_add_rows)
        for button in (self.new_board_button, self.add_rows_button):
            button.setProperty("role", "primaryLarge")
            button.setIconSize(QSize(20, 20))
            set_icon(button, "plus", "on_accent")
        header = QHBoxLayout()
        header.setSpacing(12)
        header.addStrut(HEADER_HEIGHT)  # the page below stays put when a button hides
        header.addWidget(self.title_label)
        header.addWidget(self.crumb_button)
        header.addWidget(self._separator)
        header.addWidget(self.book_button)
        header.addWidget(self._board_separator)
        header.addWidget(self.name_label, 1)
        header.addWidget(self.name_field, 1)
        header.addStretch()
        header.addWidget(self.back_button)
        header.addWidget(self.box_button)
        header.addWidget(self.drill_button)
        header.addWidget(self.reschedule_button)
        header.addWidget(self.review_button)
        header.addWidget(self.review.undo_button)
        header.addWidget(self.review.end_button)
        header.addWidget(self.insert_button)
        header.addWidget(self.new_board_button)
        header.addWidget(self.add_rows_button)
        return header

    def _build_reschedule_strip(self) -> QFrame:
        self.reschedule_strip = QFrame()
        self.reschedule_strip.setObjectName("rescheduleStrip")
        self.reschedule_strip.setFixedHeight(44)
        self.reschedule_label = QLabel()
        self.reschedule_undo = NavButton("Undo")
        self.reschedule_undo.setObjectName("rescheduleUndo")
        self.reschedule_undo.setAccessibleName("Undo reschedule")
        self.reschedule_undo.setFixedHeight(36)
        shortcuts.set_tip(self.reschedule_undo, "undo", "Put the cards back as they were ({keys})")
        self.reschedule_undo.clicked.connect(self.undo_reschedule)
        row = QHBoxLayout(self.reschedule_strip)
        row.setContentsMargins(18, 0, 4, 0)
        row.setSpacing(12)
        row.addWidget(self.reschedule_label)
        row.addWidget(self.reschedule_undo)
        self.reschedule_strip.hide()
        return self.reschedule_strip

    def _build_switch(self) -> QFrame:
        self.tool_switch = QFrame()
        self.tool_switch.setObjectName("workshopTools")
        self.tool_switch.setAccessibleName("Workshop tools")
        row = QHBoxLayout(self.tool_switch)
        row.setContentsMargins(4, 4, 4, 4)
        row.setSpacing(2)
        # No exclusive button group: Tab would then reach only the chosen tool.
        self.tool_buttons: dict[WorkshopTool, _ToolButton] = {}
        for tool in WorkshopTool:
            button = _ToolButton(tool)
            button.clicked.connect(self._on_tool)
            self.tool_buttons[tool] = button
            row.addWidget(button)
        self.tool_buttons[self._tool].setChecked(True)
        self.tool_pill = motion.SlidingPill(
            self.tool_switch, list(self.tool_buttons.values()), PILL_RADIUS
        )
        animate_icons(*self.tool_buttons.values())
        return self.tool_switch

    def _build_pages(self) -> QStackedWidget:
        rows_host = QWidget()
        self._rows_layout = QVBoxLayout(rows_host)
        self._rows_layout.setContentsMargins(0, 0, 0, 24)
        self._rows_layout.setSpacing(14)
        self._rows_layout.addStretch()
        self.rows_area = QScrollArea()
        self.rows_area.setWidgetResizable(True)
        self.rows_area.setFrameShape(QFrame.Shape.NoFrame)
        self.rows_area.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # the rows take the focus
        self.rows_area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.rows_area.setWidget(rows_host)

        self.empty_page = _EmptyPage()
        self._empty_host = _top_aligned(self.empty_page)

        box = QFrame()
        box.setObjectName("workshopNone")
        box.setProperty("role", "card")
        box.setMaximumWidth(900)
        title = QLabel(NO_NOTEBOOKS_TITLE)
        title.setObjectName("introTitle")
        text = QLabel(NO_NOTEBOOKS_TEXT)
        text.setProperty("role", "muted")
        text.setWordWrap(True)
        self.notebooks_button: QPushButton = NavButton(GO_TO_NOTEBOOKS)
        self.notebooks_button.setProperty("role", "primary")
        self.notebooks_button.clicked.connect(self.notebooks_requested)
        column = QVBoxLayout(box)
        column.setContentsMargins(32, 26, 32, 26)
        column.setSpacing(10)
        column.addWidget(title)
        column.addWidget(text)
        column.addSpacing(6)
        column.addWidget(self.notebooks_button, 0, Qt.AlignmentFlag.AlignLeft)
        self._none_host = _top_aligned(box)

        self.boards_list = BoardsList(self._repo, self._library_dir)
        self.boards_list.opened.connect(self.open_board)
        self.boards_list.asked.connect(self._on_board_asked)
        self.pages = QStackedWidget()
        self.cards_page = CardsPage()
        self.cards_page.drill_requested.connect(self._on_drill_note)
        for page in (
            self.rows_area,
            self._empty_host,
            self._none_host,
            self.boards_list,
            self.cards_page,
            self.review,
        ):
            self.pages.addWidget(page)
        return self.pages

    # What is shown

    @property
    def notebook_id(self) -> int | None:
        """The notebook shown, or None for every notebook."""
        return self._notebook_id

    @property
    def tool(self) -> WorkshopTool:
        return self._tool

    @property
    def box_open(self) -> bool:
        """The Card box is open, or a card of it in its note."""
        return self._box_open

    @property
    def board_id(self) -> int | None:
        """The board open now, or None."""
        page = self.board_page
        return page.note_id if page is not None and self._board_open else None

    def open(
        self,
        notebook_id: int | None,
        *,
        back: bool,
        board: int | None = None,
        card: int | None = None,
        box: bool = False,
    ) -> None:
        """Read the notebooks again and show ``notebook_id``, or every notebook (None, or
        one that is not listed). ``back``: there are notes to go back to. ``board``: open
        that board of the notebook, with the focus on ``card``. ``box``: the Card box again, as
        it was left. A review that waits shows again, whichever notebook is asked for."""
        self._summaries = self._read_notebooks()
        self._moves = []
        if board is not None:
            self.review.stop()
        if self.reviewing:
            notebook_id = self.review.scope.notebook_id
            self.review.resume()  # it ends here if every card is gone
        self._board_open = False
        self._box_open = (
            box and self.box_page is not None and self._tool is WorkshopTool.FLASHCARDS
        ) and not self.reviewing
        self._notebook_id = notebook_id if self._summary(notebook_id) is not None else None
        self._back, self._opened = back, True
        self.back_button.setVisible(back)
        self._fill_rows()
        if board is not None and self._notebook_id is not None:
            if self._tool is not WorkshopTool.CONCEPT_MAPS:
                self.set_tool(WorkshopTool.CONCEPT_MAPS)
            self._board_open = self._board_page().open(board, card=card)
        self._show()

    def _summary(self, notebook_id: int | None) -> NotebookSummary | None:
        return next((s for s in self._summaries if s.notebook.id == notebook_id), None)

    def _fill_rows(self) -> None:
        for old in self.rows:
            self._rows_layout.removeWidget(old)
            old.hide()
            old.deleteLater()
        self.rows = []
        self._read_cards()
        for index, summary in enumerate(self._summaries):
            row = NotebookRow(summary)
            row.clicked.connect(self._on_row)
            row.board_requested.connect(self.open_board)
            row.new_board_requested.connect(self.new_board)
            self._rows_layout.insertWidget(index, row)
            self.rows.append(row)

    def _show(self) -> None:
        summary = self._summary(self._notebook_id)
        name = summary.notebook.name if summary is not None else ""
        # What came of a review shows with the switch and the header of its notebook.
        ended = self.review.left == 0
        reviewing = self.reviewing and not ended
        flashcards = self._tool is WorkshopTool.FLASHCARDS and not reviewing
        maps = self._tool is WorkshopTool.CONCEPT_MAPS and not reviewing
        graphs = self._tool is WorkshopTool.GRAPH_SKETCHER and not reviewing
        board = self.board_page if maps and self._board_open and summary is not None else None
        box = flashcards and self._box_open
        named = summary is not None or self.reviewing or box
        self.title_label.setVisible(not named)
        for widget in (self.crumb_button, self._separator):
            widget.setVisible(named)
        self._show_review(reviewing)
        for widget in (self.book_button, self._board_separator):
            widget.setVisible(board is not None)
        if board is None:
            self.name_field.hide()
        self.name_label.setVisible(named and self.name_field.isHidden())
        if self.reviewing:
            name = self.review.scope.title
        elif box:
            name = BOX_TEXT
        self.name_label.set_full_text(name if board is None else board.canvas.board.title)
        metrics = self.book_button.fontMetrics()
        self.book_button.setText(metrics.elidedText(name, Qt.TextElideMode.ElideRight, 260))
        self.book_button.setToolTip(f"Every board of {name}")
        self._show_due(flashcards and not box, summary)
        self._show_box_button(flashcards and not box, summary)
        self._show_reschedule(flashcards)
        self.insert_button.setVisible(graphs)
        self.new_board_button.setVisible(maps and summary is not None and board is None)
        self.add_rows_button.setVisible(board is not None)
        self._no_bar.setVisible(not graphs and board is None and not reviewing)
        if self.board_page is not None:
            self.board_page.bar.setVisible(board is not None)
        self._show_back()
        if graphs and self._opened:
            page = self._graph_page()
            page.set_can_insert(self._back)
            self._show_insert()
            self.pages.setCurrentWidget(page)
        if self.graph_page is not None:
            self.graph_page.bar.setVisible(graphs)
            self._fit_graph_bar()
        if self.reviewing:
            self.pages.setCurrentWidget(self.review)
        if box and not self.reviewing:
            self._fill_box()
        if graphs or self.reviewing or box:
            return
        self.empty_page.show_tool(self._tool)
        boards: dict[int, list[BoardInfo]] = {}
        if maps:
            for info in self._repo.list_boards():
                boards.setdefault(info.notebook_id, []).append(info)
        now, rules = self.clock(), self._rules()
        for row in self.rows:
            row.set_status(TOOLS[self._tool].empty)
            row.set_boards(boards.get(row.notebook_id, []) if maps else None)
            mine = self._cards_of(row.notebook_id) if flashcards else None
            row.set_cards(mine, now, rules, sum(self._paused_of(row.notebook_id).values()))
        self._used_first({c.notebook_id for c in self._every_card} if flashcards else set(boards))
        if board is not None:
            self.pages.setCurrentWidget(board)
        elif summary is not None and flashcards:
            notes = self._repo.list_notes(summary.notebook.id)
            self.cards_page.show_cards(
                notes,
                self._cards_of(summary.notebook.id),
                now,
                rules,
                self._paused_of(summary.notebook.id),
            )
            self.pages.setCurrentWidget(self.cards_page)
        elif summary is not None:
            its_boards = boards.get(summary.notebook.id, [])
            if its_boards:
                self.boards_list.show_boards(its_boards)
            self.pages.setCurrentWidget(self.boards_list if its_boards else self._empty_host)
        elif self._summaries:
            self.pages.setCurrentWidget(self.rows_area)
        else:
            self.pages.setCurrentWidget(self._none_host)

    def _used_first(self, used: Collection[int]) -> None:
        """The notebooks with cards (or boards) above those with none, each part in the order
        of Home (task 9.17)."""
        home = {s.notebook.id: n for n, s in enumerate(self._summaries)}
        last = len(home)  # a notebook that was just deleted
        rows = sorted(
            self.rows, key=lambda r: (r.notebook_id not in used, home.get(r.notebook_id, last))
        )
        if rows == self.rows:
            return
        self.rows = rows
        for index, row in enumerate(rows):
            self._rows_layout.insertWidget(index, row)
        stops = [w for row in rows for w in (row, *row.findChildren(NavButton))]
        for before, after in pairwise(stops):
            QWidget.setTabOrder(before, after)

    def _show_back(self) -> None:
        """With other buttons beside it in a narrow window, the name gets the room. Not
        during a review, which ends first."""
        self.back_button.setVisible(self._back and self.review.left in (None, 0))
        crowded = self._board_open or not self.drill_button.isHidden()
        narrow = crowded and self.width() < NARROW
        self.back_button.setText("" if narrow else f" {BACK_TEXT}")
        if narrow:  # so many buttons leave no room for its name
            set_icon(self.box_button, "archive", "text", 20)
        else:
            self.box_button.setProperty(ICON_PROPERTY, None)
            self.box_button.setIcon(QIcon())
        self.box_button.setText("" if narrow else BOX_TEXT)
        self.box_button.setProperty("iconOnly", narrow)
        self.box_button.style().unpolish(self.box_button)
        self.box_button.style().polish(self.box_button)
        self.box_button.setToolTip(f"{BOX_TEXT}: {BOX_TIP.lower()}" if narrow else BOX_TIP)
        self.review.undo_button.setText("" if self.width() < NARROW else f" {UNDO_TEXT}")

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._show_back()
        self._fit_reschedule_strip()
        self._fit_graph_bar()

    # Flashcards (task 8.8)

    @property
    def reviewing(self) -> bool:
        """A review or drill is on, or waits to go on."""
        return self.review.active

    @property
    def review_left(self) -> int | None:
        """How many cards the review has left (0: it shows what came of it), None with none."""
        return self.review.left

    def _read_cards(self) -> None:
        """Every card of the notebooks listed, in their order."""
        place = {s.notebook.id: n for n, s in enumerate(self._summaries)}
        cards = [c for c in self._repo.list_cards(paused=True) if c.notebook_id in place]
        cards.sort(key=lambda c: place[c.notebook_id])
        self._every_card = cards
        self._cards = [c for c in cards if not c.paused]
        self._paused = [c for c in cards if c.paused]

    def _cards_of(self, notebook_id: int | None) -> list[CardRow]:
        return [c for c in self._cards if notebook_id in (None, c.notebook_id)]

    def _paused_of(self, notebook_id: int) -> Counter[int]:
        """How many paused cards each note of the notebook has."""
        return Counter(c.note_id for c in self._paused if c.notebook_id == notebook_id)

    def _scope_id(self) -> int | None:
        """The notebook whose cards Reschedule moves: in the Card box, the one picked there."""
        if self._box_open and self.box_page is not None:
            return self.box_page.notebook_id
        return self._notebook_id

    def _rules(self) -> Rules:
        """How cards are scheduled, from Settings > Flashcards."""
        return store.flashcard_rules(self._prefs)

    def _in_order(self, cards: list[CardRow]) -> list[CardRow]:
        """The cards of a session in the order picked in Settings: as they are, or mixed."""
        if self._prefs.get(store.CARD_ORDER) is store.CardOrder.MIXED:
            return mixed(cards, self.rng)
        return cards

    def _show_due(self, flashcards: bool, summary: NotebookSummary | None) -> None:
        """ "Review all due", or for one notebook "Review 12 due" and Drill all."""
        self.review_button.setVisible(flashcards)
        cards = self._cards_of(summary.notebook.id if summary is not None else None)
        drills = flashcards and summary is not None and bool(cards)
        self.drill_button.setVisible(drills and not self.reviewing)
        due = count_due(cards, self.clock(), self._rules()).due if flashcards else 0
        text = f"Review {due} due" if due else NOTHING_DUE_TEXT
        every = f"Review all {due} due" if due else REVIEW_TEXT
        self.review_button.setText(every if summary is None else text)
        self.review_button.setEnabled(bool(due))
        shuffled = self._prefs.get(store.CARD_ORDER) is store.CardOrder.MIXED
        tip = (MIXED_TIP if shuffled else OVERDUE_TIP) if due else NOTHING_DUE_TEXT
        self.review_button.setToolTip(tip if cards else TOOLS[WorkshopTool.FLASHCARDS].empty)

    def _show_review(self, reviewing: bool) -> None:
        """A review's own buttons and progress take the place of the switch."""
        self.tool_switch.setVisible(not reviewing)
        for widget in (self.review.bar, self.review.undo_button, self.review.end_button):
            widget.setVisible(reviewing)

    @Slot()
    def _on_review_ended(self) -> None:
        self._read_cards()
        self._show()

    def _start(self, session: Session, scope: Scope) -> None:
        """A review or drill, ready to show. Flashcards is the tool in use from now on, also
        when a drill was asked for in a note."""
        self._tool = WorkshopTool.FLASHCARDS
        self._prefs.set(store.WORKSHOP_TOOL, self._tool)
        self._check_tool()
        self._moves = []
        self._box_open = False
        self.review.start(session, scope)

    def _check_tool(self) -> None:
        for button in self.tool_buttons.values():
            button.setChecked(button.tool is self._tool)

    @Slot()
    def review_due(self) -> None:
        """Review all due, of every notebook or of the one shown."""
        summary = self._summary(self._notebook_id)
        self._read_cards()
        cards = due_cards(self._cards_of(self._notebook_id), self.clock(), self._rules())
        if not cards:
            self._show()
            self.focus_start()
            return
        name = summary.notebook.name if summary is not None else EVERY_NOTEBOOK
        self._start(Session(self._in_order(cards)), Scope(self._notebook_id, name))
        self._show()
        self.review.focus_start()

    # Reschedule (task 8.9)

    def _show_reschedule(self, flashcards: bool) -> None:
        """The button, greyed out when no date can be moved, and the strip with Undo."""
        cards = self._cards_of(self._scope_id()) if flashcards else []
        now = self.clock()
        can = bool(postponable(cards, now, self._rules()) or forward_choices(cards, now))
        self.reschedule_button.setVisible(bool(cards))
        self.reschedule_button.setEnabled(can)
        self.reschedule_button.setToolTip(RESCHEDULE_TIP if can else NOTHING_TO_MOVE_TIP)
        set_icon(self.reschedule_button, "chevron_down", "text" if can else "text_muted", 18)
        self.reschedule_strip.setVisible(flashcards and bool(self._moves))
        self.reschedule_undo.setVisible(bool(self._moves))
        self._fit_reschedule_strip()

    def _fit_reschedule_strip(self) -> None:
        """What was moved, in short when there is no room for all of it: the tooltip has it."""
        if not self._moves:
            return
        _, full, short = self._moves[-1]
        room = self._room_beside_switch()
        self.reschedule_label.setText(full)
        fits = self.reschedule_strip.sizeHint().width() <= room
        if not fits:
            self.reschedule_label.setText(short)
        self.reschedule_label.setToolTip("" if fits else full)

    def _room_beside_switch(self) -> int:
        """How wide what is beside the tools can be with every tool's name in full."""
        used = self.tool_switch.sizeHint().width() + self._tool_row.spacing()
        outer = self.layout()
        if outer is not None:
            used += outer.contentsMargins().left() + outer.contentsMargins().right()
        return self.width() - used

    def _fit_graph_bar(self) -> None:
        if self.graph_page is not None:
            self.graph_page.fit_bar(self._room_beside_switch())

    def _light_reschedule(self, lit: bool) -> None:
        """The button is lit while its menu is open."""
        self.reschedule_button.setProperty("lit", lit)
        can = self.reschedule_button.isEnabled()
        token = "accent" if lit else "text" if can else "text_muted"
        set_icon(self.reschedule_button, "chevron_down", token, 18)
        self.reschedule_button.style().unpolish(self.reschedule_button)
        self.reschedule_button.style().polish(self.reschedule_button)

    @Slot()
    def _open_reschedule_menu(self) -> None:
        """What can be put off or brought forward, each with its number of cards."""
        self._read_cards()
        cards, now = self._cards_of(self._scope_id()), self.clock()
        can, coming = len(postponable(cards, now, self._rules())), forward_choices(cards, now)
        if not can and not coming:  # a day began or ended meanwhile
            self._show()
            self.focus_start()
            return
        menu = self.reschedule_menu
        menu.clear()
        self._menu_line(POSTPONE_HEAD, bold=True)
        for name, number in postpone_choices(can):
            action = menu.addAction(f"{name} ({number})")
            action.triggered.connect(lambda _=False, n=number: self.postpone(n))
        if not can:
            self._menu_line(NOTHING_LEARNT_TEXT)
        elif stay := _stay_text(all_due(cards, now, self._rules()), can):
            self._menu_line(stay)
        menu.addSeparator()
        self._menu_line(FORWARD_HEAD, bold=True)
        for name, days, number in coming:
            action = menu.addAction(f"{name} ({number})")
            action.triggered.connect(lambda _=False, n=days: self.bring_forward(n))
        if not coming:
            self._menu_line(NOTHING_COMING_TEXT)
        button = self.reschedule_button
        corner = button.mapToGlobal(button.rect().bottomRight())
        menu.popup(corner + QPoint(1 - menu.sizeHint().width(), 6))

    def _menu_line(self, text: str, *, bold: bool = False) -> None:
        """A line of the menu only to read. Not a section: its title would not be drawn."""
        line = self.reschedule_menu.addAction(text)
        line.setEnabled(False)
        if bold:
            font = self.reschedule_menu.font()
            font.setBold(True)
            line.setFont(font)

    def postpone(self, number: int) -> None:
        """Put off ``number`` due cards of the notebooks on screen, the best remembered."""
        self._read_cards()
        now = self.clock()
        cards = self._cards_of(self._scope_id())
        moved = postpone(cards, number, now, self._rules(), among=self._cards)
        if moved:
            text = postponed_text(moved, local_day(now))
            self._move(moved, text, text.split(",")[0])

    def bring_forward(self, days: int) -> None:
        """Make the cards of the next ``days`` days due today, in the notebooks on screen."""
        self._read_cards()
        moved = bring_forward(self._cards_of(self._scope_id()), days, self.clock())
        if moved:
            cards = cards_text(len(moved))
            self._move(moved, forward_text(moved), f"{cards} now due")

    def _move(self, moved: list[Moved], text: str, short: str) -> None:
        """Store the new dates, as a step for Undo."""
        after = {m.node_id: m.after for m in moved}
        before = {m.node_id: m.before for m in moved}
        if self._stored(lambda: self._repo.move_due(after)):
            self._moves.append(_Move(lambda: self._repo.move_due(before), text, short))
            self._dates_moved()

    @Slot()
    def undo_reschedule(self) -> None:
        """The last step is taken back: the cards have their old dates, go on, or know again
        what they had learnt."""
        if self._moves and self._stored(self._moves[-1].undo):
            self._moves.pop()
            self._dates_moved()

    def _stored(self, store_it: Callable[[], None], problem: str = NOT_MOVED_TEXT) -> bool:
        try:
            store_it()
        except SAVE_ERRORS as error:
            self.reschedule_label.setText(problem)
            self.reschedule_label.setToolTip(str(error))
            self.reschedule_strip.show()
            return False
        return True

    def _dates_moved(self) -> None:
        """Show the new counts. The focus stays on Reschedule, or goes to Undo if no other
        date can be moved. In the Card box it is on the list, unless Reschedule was used."""
        in_box = self._box_open and not self.reschedule_button.hasFocus()
        self.review.stop()  # what came of the last review, if it still shows, is out of date
        self._read_cards()
        self._show()
        if in_box and self.box_page is not None:
            self.box_page.focus_start()
            return
        can = self.reschedule_button.isEnabled()
        target = self.reschedule_button if can else self.reschedule_undo
        target.setFocus(Qt.FocusReason.OtherFocusReason)

    # The Card box (task 9.12)

    def _box_page(self) -> BoxPage:
        if self.box_page is None:
            page = BoxPage()
            page.open_requested.connect(self.row_open_requested)
            page.left.connect(self.close_box)
            page.scope_changed.connect(lambda: self._show_reschedule(True))
            page.move_requested.connect(self.move_cards)
            page.spread_requested.connect(self.spread_cards)
            page.pause_requested.connect(self.pause_cards)
            page.new_requested.connect(self.forget_cards)
            self.pages.addWidget(page)
            self.box_page = page
        return self.box_page

    def _show_box_button(self, shown: bool, summary: NotebookSummary | None) -> None:
        """The button is there once there is a card, also a paused one."""
        book = summary.notebook.id if summary is not None else None
        some = any(book in (None, c.notebook_id) for c in self._every_card)
        self.box_button.setVisible(shown and some)

    def _fill_box(self) -> None:
        page = self._box_page()
        books = [(s.notebook.id, s.notebook.name) for s in self._summaries]
        shown = box_cards(self._every_card, self._repo.card_texts())
        page.show_cards(shown, books, self.clock(), self._rules())
        self.pages.setCurrentWidget(page)

    @Slot()
    def show_box(self) -> None:
        """The Card box, with the cards of the notebook shown or of every notebook."""
        self.review.stop()
        self._read_cards()
        self._box_page().show_only(self._notebook_id)
        self._box_open = True
        self._show()
        self.focus_start()

    @Slot()
    def close_box(self) -> None:
        """Back to the page the Card box was opened from, on its button."""
        self._box_open = False
        self._show()
        if self.box_button.isVisibleTo(self):
            self.box_button.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self.focus_start()

    def move_cards(self, cards: Sequence[CardRow], day: date) -> None:
        """Give the cards another day."""
        now = self.clock()
        if moved := move_to(cards, day, now):
            text = moved_text(moved, day, local_day(now))
            self._move(moved, text, text)
        else:
            self._dates_moved()  # they come that day already

    def spread_cards(self, cards: Sequence[CardRow]) -> None:
        """Share the cards out over a week, the lightest days first."""
        now = self.clock()
        first = spread_start(cards, now)
        moved = spread(cards, now, self._rules(), among=self._cards)
        if first is not None and moved:
            text = spread_text(len(movable(cards)), first, local_day(now))
            self._move(moved, text, text.split(",")[0])
        else:
            self._dates_moved()

    def pause_cards(self, cards: Sequence[CardRow], paused: bool) -> None:
        ids = [c.node_id for c in cards]
        if self._stored(lambda: self._repo.pause_cards(ids, paused), NOT_STORED_TEXT):
            text = paused_text(len(ids), paused)
            undo = _Move(lambda: self._repo.pause_cards(ids, not paused), text, text)
            self._moves.append(undo)
            self._dates_moved()

    def forget_cards(self, cards: Sequence[CardRow]) -> None:
        """Start the cards again as new."""
        links: list[tuple[int, int]] = []
        ids = [c.node_id for c in cards]
        if self._stored(lambda: links.extend(self._repo.forget_cards(ids)), NOT_STORED_TEXT):
            text = new_again_text(len(ids))
            self._moves.append(_Move(lambda: self._repo.remember_cards(links), text, text))
            self._dates_moved()

    @Slot()
    def _on_drill_all(self) -> None:
        if self._notebook_id is not None:
            self._drill(self._notebook_id)

    @Slot(int)
    def _on_drill_note(self, note_id: int) -> None:
        if self._notebook_id is not None:
            self._drill(self._notebook_id, note_id)

    def _drill(self, notebook_id: int, note_id: int | None = None) -> None:
        if self.start_drill(notebook_id, note_id):
            self._show()
            self.review.focus_start()

    def start_drill(
        self, notebook_id: int, note_id: int | None = None, node_id: int | None = None
    ) -> bool:
        """Get a drill ready: every card of a notebook, of one note or of the branch of row
        ``node_id`` in that note, the due ones first unless Settings mixes them. The due
        ones count, also those over the number of reviews a day; the others only if the
        student says so in Settings, and none in Getting started. False if there is no card."""
        book = self._repo.get_notebook(notebook_id)
        everything = self._repo.list_cards(notebook_id)
        scope = [c for c in everything if note_id in (None, c.note_id)]
        if note_id is not None and node_id is not None:
            branch = find(self._repo.load_tree(note_id), node_id)
            inside = {i.node.id for i in branch.walk()} if branch is not None else set()
            scope = [c for c in scope if c.node_id in inside]
        if book is None or not scope:
            return False
        guide = self._summary_of_all(notebook_id) is None
        due = [] if guide else all_due(everything, self.clock(), self._rules())
        counting = None if self._prefs.get(store.DRILLS_COUNT) else {c.node_id for c in due}
        session = Session(
            self._in_order(drill_cards(scope, due)), counting=set() if guide else counting
        )
        self._start(session, Scope(notebook_id, book.name, guide=guide))
        return True

    def _summary_of_all(self, notebook_id: int) -> NotebookSummary | None:
        """The notebook as listed now: None for Getting started, which is never listed."""
        return next((s for s in self._read_notebooks() if s.notebook.id == notebook_id), None)

    @Slot()
    def end_review(self) -> None:
        """Back to the notebook the review was of, or to every notebook; from Getting started,
        to its note."""
        scope = self.review.scope
        self.review.stop()
        self._read_cards()
        self._notebook_id = scope.notebook_id if self._summary(scope.notebook_id) else None
        self._show()
        if not self.isVisible():
            return
        self.focus_start()
        if scope.guide and self._back:
            self.back_requested.emit()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self.reviewing and self.review.handle_key(event):
            event.accept()
            return
        if self.reschedule_undo.isVisible() and shortcuts.matches("undo", event):
            self.undo_reschedule()
            event.accept()
            return
        super().keyPressEvent(event)

    # Concept maps (task 8.11)

    def _board_page(self) -> BoardPage:
        if self.board_page is None:
            page = BoardPage(self._repo, self._library_dir, self._prefs, self._state)
            page.editing_note = lambda: self.editing_note()
            page.title_changed.connect(self._show_title)
            page.rename_requested.connect(self.rename_open_board)
            page.deleted.connect(self._on_board_deleted)
            page.row_open_requested.connect(self.row_open_requested)
            page.panels_changed.connect(self._show_board_tools)
            self._tool_row.addWidget(page.bar, 1)
            self.pages.addWidget(page)
            animate_icons(page.undo_button, page.redo_button, page.more_button)
            page.canvas.installEventFilter(self)
            self.board_page = page
        return self.board_page

    @Slot()
    def _show_title(self) -> None:
        if self.board_page is not None and self._board_open:
            self.name_label.set_full_text(self.board_page.canvas.board.title)

    @Slot()
    def _show_board_tools(self) -> None:
        """Add from notes is lit while its panel is open."""
        page = self.board_page
        if page is not None:
            lit = page.rows_panel.isVisibleTo(page)
            self.add_rows_button.setProperty("lit", lit)
            set_icon(self.add_rows_button, "plus", "accent" if lit else "on_accent")
            self.add_rows_button.style().unpolish(self.add_rows_button)
            self.add_rows_button.style().polish(self.add_rows_button)

    @Slot()
    def _on_add_rows(self) -> None:
        page = self.board_page
        if page is None:
            return
        if page.rows_panel.isVisibleTo(page):
            page.close_rows()
            page.focus_board()
        else:
            page.open_rows()

    @Slot()
    def _on_new_board(self) -> None:
        if self._notebook_id is not None:
            self.new_board(self._notebook_id)

    @Slot(int)
    def new_board(self, notebook_id: int) -> None:
        """Make a board and open it, its name ready to be typed over."""
        if not self.leave_board():
            return
        info = self._repo.create_board(notebook_id, DEFAULT_TITLE)
        self._notebook_id = notebook_id
        self._board_open = self._board_page().open(info.note_id, new=True)
        self._show()
        self.rename_open_board()

    @Slot(int)
    def open_board(self, note_id: int) -> None:
        info = self._repo.get_board(note_id)
        if info is None or not self.leave_board():
            return
        self._notebook_id = info.notebook_id
        self._board_open = self._board_page().open(note_id)
        self._show()
        self.focus_start()

    @Slot()
    def close_board(self) -> None:
        """Back to the notebook's boards; the focus goes to the one left."""
        left = self.board_id
        if self.leave_board():
            self._board_open = False
            self._show()
            self.focus_start(board=left)

    def leave_board(self) -> bool:
        """Before anything else shows: the open board is stored, with a version if it
        changed, or deleted if it is new and nothing was done to it. False if it could not
        be stored: it stays on screen, says why, and has the focus."""
        page = self.board_page
        if page is None or not self._board_open:
            return True
        self._name_done()
        if page.leave():
            if page.note_id is None:
                self._board_open = False
            return True
        page.focus_board()
        return False

    @property
    def save_problem(self) -> str:
        """Why the open board could not be stored, "" if it was."""
        return self.board_page.save_problem if self.board_page is not None else ""

    @Slot()
    def rename_open_board(self) -> None:
        """The name becomes a field, all of it selected."""
        page = self.board_page
        if page is None or not self._board_open or page.canvas.read_only:
            return
        self.name_field.setText(page.title)
        self.name_label.hide()
        self.name_field.show()
        self.name_field.selectAll()
        self.name_field.setFocus(Qt.FocusReason.OtherFocusReason)

    @Slot()
    def _name_done(self) -> None:
        """Keep the name typed; an empty one changes nothing."""
        page = self.board_page
        if page is None or self.name_field.isHidden():
            return
        if self.name_field.hasFocus():
            page.focus_board()  # first: hiding the field would hand the focus on
            if self.name_field.isHidden():
                return  # that ended the typing already
        self.name_field.hide()
        self.name_label.show()
        page.rename(self.name_field.text())
        self._show_title()

    def eventFilter(self, watched: object, event: QEvent) -> bool:
        if not isinstance(event, QKeyEvent) or event.type() != QEvent.Type.KeyPress:
            return False
        page, key = self.board_page, event.key()
        if watched is self.name_field and key == Qt.Key.Key_Escape and page is not None:
            self.name_field.setText(page.title)  # the name it had
            self._name_done()
            return True
        if page is not None and watched is page.canvas and key == Qt.Key.Key_F2:
            self.rename_open_board()
            return True
        return False

    @Slot(int, str)
    def _on_board_asked(self, note_id: int, what: str) -> None:
        """A tile's menu, F2 or Del."""
        page, info = self._board_page(), self._repo.get_board(note_id)
        if info is None or popup_open(self):
            return
        if what == boards_page.EXPORT:
            page.export_board(note_id)
        elif what == boards_page.DELETE:
            page.delete_board(note_id)
        elif what == boards_page.RENAME:
            popup = NamePopup("Rename board", info.title, "Rename")

            def rename() -> None:
                page.rename_board(note_id, popup.name)
                self._show()
                self.focus_start(board=note_id)

            show_popup(self, popup)
            popup.accepted.connect(rename)  # last: it moves the focus

    @Slot()
    def _on_board_deleted(self) -> None:
        """The focus goes to the board that took its place in the list."""
        focus = QApplication.focusWidget()
        tiles = self.boards_list.tiles
        index = next((i for i, t in enumerate(tiles) if t is focus), 0)
        self._board_open = False
        self._show()
        tiles = self.boards_list.tiles
        if self.pages.currentWidget() is self.boards_list and tiles:
            self.boards_list.focus_tile(tiles[min(index, len(tiles) - 1)])
        else:
            self.focus_start()

    # The graph sketcher (task 8.10)

    def _graph_page(self) -> GraphPage:
        if self.graph_page is None:
            page = GraphPage(self._repo)
            page.changed.connect(self._show_insert)
            page.insert_requested.connect(self.graph_insert_requested)
            page.full_screen_requested.connect(self.full_screen_requested)
            self._tool_row.addWidget(page.bar, 1)
            self.pages.addWidget(page)
            animate_icons(page.more_button, *page.sketcher.icon_buttons)
            self.graph_page = page
        return self.graph_page

    # Full screen (task 9.26, ``ui.full_screen``): only the graph sketcher has it.

    def can_fill_screen(self) -> bool:
        page = self.graph_page
        return page is not None and self.pages.currentWidget() is page

    def set_full_screen(self, on: bool) -> None:
        self._top_bar.setVisible(not on)
        layout = self.layout()
        if layout is not None:
            layout.setContentsMargins(*(FULL_MARGINS if on else MARGINS))
        if self.graph_page is not None:
            self.graph_page.set_full_screen(on)
        self._fit_graph_bar()

    def stays_shown(self, widget: QWidget) -> bool:
        return self.graph_page is not None and self.graph_page.isAncestorOf(widget)

    def take_focus(self) -> None:
        self.focus_start()

    def close_one(self) -> bool:
        return False  # menus and pop-ups of the graph take Escape themselves

    @Slot()
    def _show_insert(self) -> None:
        page = self.graph_page
        if page is None:
            return
        tip = page.insert_tip() if self._back else NO_NOTE_TIP
        self.insert_button.setEnabled(not tip)
        self.insert_button.setToolTip(tip or INSERT_TIP)

    @Slot()
    def _insert_graph(self) -> None:
        graph = self.graph_page.graph_to_insert() if self.graph_page is not None else None
        if isinstance(graph, Graph) and self._back:
            self.graph_insert_requested.emit(graph)

    def keep_now(self) -> None:
        """The app closes: the graph is written down as it is. The window has left the board."""
        if self.graph_page is not None:
            self.graph_page.keep_now()

    def focus_start(self, notebook_id: int | None = None, *, board: int | None = None) -> None:
        """Put the focus where the student starts: the card of a review; the row of
        ``notebook_id`` or else the first; the button of the page without notebooks; "Review
        due" of one notebook's cards or else its first Drill; the open board; the tile of
        ``board`` or else the first; New board for a notebook without one; the line to type in
        the graph sketcher; or the tool's own button when its page has nothing to press."""
        if self.reviewing:
            self.review.focus_start()
            return
        if self._tool is WorkshopTool.GRAPH_SKETCHER and self.graph_page is not None:
            self.graph_page.sketcher.focus_start()
            return
        target: QWidget = self.tool_buttons[self._tool]
        shown = self.pages.currentWidget()
        if self.box_page is not None and shown is self.box_page:
            self.box_page.focus_start()
            return
        if shown is self.rows_area:
            target = next((r for r in self.rows if r.notebook_id == notebook_id), self.rows[0])
        elif shown is self._none_host:
            target = self.notebooks_button
        elif shown is self.boards_list and self.boards_list.tiles:
            self.boards_list.focus_tile(self.boards_list.tile(board) or self.boards_list.tiles[0])
            return
        elif self.board_page is not None and shown is self.board_page:
            self.board_page.focus_board()
            return
        elif shown is self.cards_page:
            due = self.review_button if self.review_button.isEnabled() else None
            target = due or self.cards_page.first_button() or target
        elif self.new_board_button.isVisibleTo(self):
            target = self.new_board_button
        target.setFocus(Qt.FocusReason.OtherFocusReason)
        if shown is self.rows_area:
            self.rows_area.ensureWidgetVisible(target, 0, 14)

    # What the student does

    @Slot()
    def _on_row(self) -> None:
        row = self.sender()
        if isinstance(row, NotebookRow):
            self.show_notebook(row.notebook_id)

    def show_notebook(self, notebook_id: int) -> None:
        """One notebook, on the tool in use."""
        self._notebook_id = notebook_id if self._summary(notebook_id) is not None else None
        self._show()
        self.focus_start()

    @Slot()
    def show_all(self) -> None:
        """Every notebook, on the tool in use; the focus goes to the notebook left."""
        if not self.leave_board():
            return
        self._board_open = self._box_open = False
        self.review.stop()
        self._read_cards()
        left, self._notebook_id = self._notebook_id, None
        self._show()
        self.focus_start(left)

    @Slot()
    def _on_tool(self) -> None:
        button = self.sender()
        if isinstance(button, _ToolButton):
            self.set_tool(button.tool)

    def set_tool(self, tool: WorkshopTool) -> None:
        """Show ``tool``, for the same notebook, and keep it for the next time."""
        for button in self.tool_buttons.values():  # a click on the chosen one unchecked it
            button.setChecked(button.tool is tool)
        if self.reviewing:  # it shows what came of a review: that is over now
            self.review.stop()
            self._read_cards()
            self._show()
        if self._box_open:  # Flashcards itself leads out of the Card box too
            self._box_open = False
            self._show()
        if tool is self._tool:
            return
        if not self.leave_board():
            self._check_tool()
            return
        self._board_open = self.board_id is not None
        self._tool = tool
        self._prefs.set(store.WORKSHOP_TOOL, tool)
        self._show()


def _stay_text(due: list[CardRow], can: int) -> str:
    """The due cards that cannot be put off: "3 new cards stay due", "" if ``can`` is all."""
    stay, new = len(due) - can, sum(card.memory is None for card in due)
    if not stay:
        return ""
    kind = "new " if stay == new else ""
    more = "" if stay == new else " not learnt yet"
    return f"1 {kind}card{more} stays due" if stay == 1 else f"{stay} {kind}cards{more} stay due"


def _top_aligned(widget: QWidget) -> QWidget:
    """A page holding ``widget`` at its top."""
    host = QWidget()
    column = QVBoxLayout(host)
    column.setContentsMargins(0, 0, 0, 0)
    column.addWidget(widget)
    column.addStretch()
    return host

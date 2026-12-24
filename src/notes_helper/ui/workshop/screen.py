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

Flashcards is empty for now: task 8.8 fills the cards due and "Review all due".

"Back to notes" shows when the Workshop was opened from a notebook, and then a graph can go
into that note. The window knows where that was: the screen only asks (``back_requested``,
``graph_insert_requested``, ``row_open_requested``). An open board is stored when it is left:
the window calls ``leave_board`` before any other screen shows.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Final, NamedTuple

from PySide6.QtCore import QEvent, QSettings, QSize, Qt, Signal, Slot
from PySide6.QtGui import QKeyEvent, QResizeEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from notes_helper.core.board import DEFAULT_TITLE, BoardInfo
from notes_helper.core.graph import Graph
from notes_helper.core.library import initials
from notes_helper.core.model import NotebookSummary
from notes_helper.core.settings_defs import WorkshopTool
from notes_helper.db.repository import Repository
from notes_helper.ui import motion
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
from notes_helper.ui.themed import set_icon, theme_signal
from notes_helper.ui.workshop import boards_page
from notes_helper.ui.workshop.board_page import BoardPage
from notes_helper.ui.workshop.boards_page import BoardsList
from notes_helper.ui.workshop.graph_page import GraphPage

TITLE: Final = "Workshop"
BACK_TEXT: Final = "Back to notes"
REVIEW_TEXT: Final = "Review all due"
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
NARROW: Final = 1000  # px: "Back to notes" is only its arrow below this, with a board open
ROW_HEIGHT: Final = 78
HEADER_HEIGHT: Final = 52  # its tallest button
PILL_RADIUS: Final = 20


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
        "Cards made from this notebook are reviewed here.",
    ),
    WorkshopTool.CONCEPT_MAPS: ToolText(
        "Concept maps",
        "concept_map",
        "No boards yet",
        "Lay out rows of your notes and ideas of your own, and draw the lines yourself.",
    ),
    WorkshopTool.GRAPH_SKETCHER: ToolText("Graph sketcher", "graph"),
}


class _IconLabel(QLabel):
    """An icon that is only a picture, in a theme colour."""

    def __init__(self, name: str, size: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._name = name
        self._size = size
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        theme_signal().changed.connect(self._draw)  # a method: gone with the label
        self._draw()

    def set_name(self, name: str) -> None:
        self._name = name
        self._draw()

    @Slot()
    def _draw(self) -> None:
        shown = icon(self._name, current_tokens().text_muted, self._size)
        self.setPixmap(shown.pixmap(QSize(self._size, self._size), self.devicePixelRatio()))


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
        tile = QLabel(initials(self._name))
        tile.setObjectName("workshopTile")
        tile.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tile.setFixedSize(48, 48)
        self.name_label = ElidedLabel(self._name)
        self.name_label.setProperty("role", "cardTitle")
        self.status_label = QLabel()
        self.status_label.setProperty("role", "muted")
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
        row.addWidget(self._chips_host)
        row.addWidget(self.new_button)
        row.addWidget(_IconLabel("chevron_right", 24))
        self._row = row
        for label in self.findChildren(QLabel):  # the click is the row's
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)
        self.setAccessibleName(f"{self._name}: {text}")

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
        self._icon = _IconLabel("cards", 32)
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
        self.editing_note: Callable[[], int | None] = lambda: None  # the reader's open edit
        self._back = False  # there is a note to go back to
        self._opened = False
        self.graph_page: GraphPage | None = None  # built when first shown
        self._read_notebooks = notebooks
        self._prefs = prefs
        self._summaries: list[NotebookSummary] = []
        self._notebook_id: int | None = None
        self._tool = prefs.get(store.WORKSHOP_TOOL)
        self.rows: list[NotebookRow] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(36, 28, 40, 0)
        layout.setSpacing(24)
        layout.addLayout(self._build_header())
        self._tool_row = QHBoxLayout()
        self._tool_row.setSpacing(28)
        self._tool_row.addWidget(self._build_switch())
        self._no_bar = QWidget()  # beside the switch when the tool has no bar of its own
        self._no_bar.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        self._tool_row.addWidget(self._no_bar, 1)
        layout.addLayout(self._tool_row)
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
        self.review_button.setToolTip(TOOLS[WorkshopTool.FLASHCARDS].empty)
        self.review_button.setEnabled(False)  # until there are cards (task 8.8)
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
        header.addWidget(self.review_button)
        header.addWidget(self.insert_button)
        header.addWidget(self.new_board_button)
        header.addWidget(self.add_rows_button)
        return header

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
        for page in (self.rows_area, self._empty_host, self._none_host, self.boards_list):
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
    ) -> None:
        """Read the notebooks again and show ``notebook_id``, or every notebook (None, or
        one that is not listed). ``back``: there are notes to go back to. ``board``: open
        that board of the notebook, with the focus on ``card``."""
        self._summaries = self._read_notebooks()
        self._board_open = False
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
        flashcards = self._tool is WorkshopTool.FLASHCARDS
        maps = self._tool is WorkshopTool.CONCEPT_MAPS
        graphs = self._tool is WorkshopTool.GRAPH_SKETCHER
        board = self.board_page if maps and self._board_open and summary is not None else None
        self.title_label.setVisible(summary is None)
        for widget in (self.crumb_button, self._separator):
            widget.setVisible(summary is not None)
        for widget in (self.book_button, self._board_separator):
            widget.setVisible(board is not None)
        if board is None:
            self.name_field.hide()
        self.name_label.setVisible(summary is not None and self.name_field.isHidden())
        self.name_label.set_full_text(name if board is None else board.canvas.board.title)
        metrics = self.book_button.fontMetrics()
        self.book_button.setText(metrics.elidedText(name, Qt.TextElideMode.ElideRight, 260))
        self.book_button.setToolTip(f"Every board of {name}")
        self.review_button.setVisible(summary is None and flashcards)
        self.insert_button.setVisible(graphs)
        self.new_board_button.setVisible(maps and summary is not None and board is None)
        self.add_rows_button.setVisible(board is not None)
        self._no_bar.setVisible(not graphs and board is None)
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
        if graphs:
            return
        self.empty_page.show_tool(self._tool)
        boards: dict[int, list[BoardInfo]] = {}
        if maps:
            for info in self._repo.list_boards():
                boards.setdefault(info.notebook_id, []).append(info)
        for row in self.rows:
            row.set_status(TOOLS[self._tool].empty)
            row.set_boards(boards.get(row.notebook_id, []) if maps else None)
        if board is not None:
            self.pages.setCurrentWidget(board)
        elif summary is not None:
            mine = boards.get(summary.notebook.id, [])
            if mine:
                self.boards_list.show_boards(mine)
            self.pages.setCurrentWidget(self.boards_list if mine else self._empty_host)
        elif self._summaries:
            self.pages.setCurrentWidget(self.rows_area)
        else:
            self.pages.setCurrentWidget(self._none_host)

    def _show_back(self) -> None:
        """With a board open in a narrow window, its name gets the room."""
        narrow = self._board_open and self.width() < NARROW
        self.back_button.setText("" if narrow else f" {BACK_TEXT}")

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._show_back()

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
            self._tool_row.addWidget(page.bar, 1)
            self.pages.addWidget(page)
            animate_icons(page.more_button, *page.sketcher.icon_buttons)
            self.graph_page = page
        return self.graph_page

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
        """Put the focus where the student starts: the row of ``notebook_id`` or else the
        first, the button of the page without notebooks, the open board, the tile of
        ``board`` or else the first, New board for a notebook without one, the line to type in
        the graph sketcher, or the tool's own button when its page has nothing to press."""
        if self._tool is WorkshopTool.GRAPH_SKETCHER and self.graph_page is not None:
            self.graph_page.sketcher.focus_start()
            return
        target: QWidget = self.tool_buttons[self._tool]
        shown = self.pages.currentWidget()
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
        self._board_open = False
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
        if tool is self._tool:
            return
        if not self.leave_board():
            for button in self.tool_buttons.values():
                button.setChecked(button.tool is self._tool)
            return
        self._board_open = self.board_id is not None
        self._tool = tool
        self._prefs.set(store.WORKSHOP_TOOL, tool)
        self._show()


def _top_aligned(widget: QWidget) -> QWidget:
    """A page holding ``widget`` at its top."""
    host = QWidget()
    column = QVBoxLayout(host)
    column.setContentsMargins(0, 0, 0, 0)
    column.addWidget(widget)
    column.addStretch()
    return host

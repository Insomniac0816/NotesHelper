"""The Workshop screen (task 8.7, ``docs/design/Workshop — Overview and notebook.svg``):
the study tools, apart from the reader.

A switch at the top, like the reader's Notes / Split / PDF only one, picks the tool:
Flashcards, Concept maps or Graph sketcher. The tool last used is kept.

- For every notebook (``notebook_id`` None, from Home) Flashcards and Concept maps list the
  notebooks, Getting started left out, in the Notebooks screen's order. A row opens that
  notebook on the same tool.
- For one notebook (from inside it, or from its row) they show that notebook only, and
  "Workshop" before its name leads back to every notebook.
- Graph sketcher (task 8.10, ``graph_page``) is one page for the whole app, not split by
  notebook. It is built when first shown.

The other two are empty for now: task 8.8 fills the cards due and "Review all due", and
8.11 the boards.

"Back to notes" shows when the Workshop was opened from a notebook, and then a graph can go
into that note. The window knows where that was: the screen only asks (``back_requested``,
``graph_insert_requested``).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Final, NamedTuple

from PySide6.QtCore import QSize, Qt, Signal, Slot
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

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
from notes_helper.ui.reader.breadcrumb import SEPARATOR
from notes_helper.ui.reader.note_nav import NavButton
from notes_helper.ui.settings import store
from notes_helper.ui.settings.store import AppSettings
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon, theme_signal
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
        "The boards of this notebook are listed here.",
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


class NotebookRow(NavButton):
    """One notebook: its initials, its name and what the tool has for it. The whole row is
    a button, pressed with a click, Enter or Space."""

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
        row = QHBoxLayout(self)
        row.setContentsMargins(16, 0, 18, 0)
        row.setSpacing(14)
        row.addWidget(tile)
        row.addWidget(self.name_label, 1)
        row.addWidget(self.status_label)
        row.addWidget(_IconLabel("chevron_right", 24))
        for label in self.findChildren(QLabel):  # the click is the row's
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)
        self.setAccessibleName(f"{self._name}: {text}")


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

    def __init__(
        self,
        notebooks: Callable[[], list[NotebookSummary]],
        prefs: AppSettings,
        repo: Repository,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("workshopScreen")
        self._repo = repo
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
        self._tool_row.addStretch()  # the graph's bar takes its place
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
        self.name_label = ElidedLabel()
        self.name_label.setProperty("role", "screenTitle")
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
        header = QHBoxLayout()
        header.setSpacing(12)
        header.addStrut(HEADER_HEIGHT)  # the page below stays put when a button hides
        header.addWidget(self.title_label)
        header.addWidget(self.crumb_button)
        header.addWidget(self._separator)
        header.addWidget(self.name_label, 1)
        header.addStretch()
        header.addWidget(self.back_button)
        header.addWidget(self.review_button)
        header.addWidget(self.insert_button)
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

        self.pages = QStackedWidget()
        for page in (self.rows_area, self._empty_host, self._none_host):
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

    def open(self, notebook_id: int | None, *, back: bool) -> None:
        """Read the notebooks again and show ``notebook_id``, or every notebook (None, or
        one that is not listed). ``back``: there are notes to go back to."""
        self._summaries = self._read_notebooks()
        self._notebook_id = notebook_id if self._summary(notebook_id) is not None else None
        self._back, self._opened = back, True
        self.back_button.setVisible(back)
        self._fill_rows()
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
            self._rows_layout.insertWidget(index, row)
            self.rows.append(row)

    def _show(self) -> None:
        summary = self._summary(self._notebook_id)
        self.title_label.setVisible(summary is None)
        for widget in (self.crumb_button, self._separator, self.name_label):
            widget.setVisible(summary is not None)
        self.name_label.set_full_text(summary.notebook.name if summary is not None else "")
        flashcards = self._tool is WorkshopTool.FLASHCARDS
        graphs = self._tool is WorkshopTool.GRAPH_SKETCHER
        self.review_button.setVisible(summary is None and flashcards)
        self.insert_button.setVisible(graphs)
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
        for row in self.rows:
            row.set_status(TOOLS[self._tool].empty)
        if summary is not None:
            self.pages.setCurrentWidget(self._empty_host)
        elif self._summaries:
            self.pages.setCurrentWidget(self.rows_area)
        else:
            self.pages.setCurrentWidget(self._none_host)

    # The graph sketcher (task 8.10)

    def _graph_page(self) -> GraphPage:
        if self.graph_page is None:
            page = GraphPage(self._repo)
            page.changed.connect(self._show_insert)
            page.insert_requested.connect(self.graph_insert_requested)
            stretch = self._tool_row.takeAt(self._tool_row.count() - 1)
            del stretch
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
        """The app closes: the graph is written down as it is."""
        if self.graph_page is not None:
            self.graph_page.keep_now()

    def focus_start(self, notebook_id: int | None = None) -> None:
        """Put the focus where the student starts: the row of ``notebook_id`` or else the
        first, the button of the page without notebooks, the line to type in the graph
        sketcher, or the tool's own button when its page has nothing to press."""
        if self._tool is WorkshopTool.GRAPH_SKETCHER and self.graph_page is not None:
            self.graph_page.sketcher.focus_start()
            return
        target: QWidget = self.tool_buttons[self._tool]
        shown = self.pages.currentWidget()
        if shown is self.rows_area:
            target = next((r for r in self.rows if r.notebook_id == notebook_id), self.rows[0])
        elif shown is self._none_host:
            target = self.notebooks_button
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

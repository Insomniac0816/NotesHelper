"""The open note as a scrolling page of rows and cards.

How nodes are drawn (``docs/design/General Notes.png``):

- a chapter is the page's big title; a short line right under it is a chip (a course code);
- a heading is a section title on the page;
- a block has its title in the accent colour and everything under it below, nested levels
  indented. Its rows are in a ``Card``, which draws no box (task 9.30): a box means a picture
  or a callout;
- a picture is a card of its own, or sits inside the card of the block holding it;
- a callout (task 8.13) is a tinted box with its preset's bar and icon around the row and
  everything under it: a card of its own on the page (a line too), and inside another card
  painted by its rows. In a callout, no other callout shows.

Collapse state and the scroll position are view state, kept per note in ``ReaderState``.
Search matches (task 3.3) are painted by the rows; going to one opens the collapsed nodes
above it and scrolls it into view. What search opens is a peek: going on to another match
closes again what only the last one needed, so typing a query or stepping through matches
leaves no trail of opened sections. The peek is kept, as ordinary expanded nodes, once the
search ends or the student collapses or expands anything.

In edit mode (task 4.1) every row is outlined and its text is edited in place by one
``InlineEditor``, moved to whichever row is being edited. A table (task 6.9) is a
``TableRow``; its cells are edited by one ``CellEditor``, and a position in it is a place
in its cell text, so focus, undo and search find the cell as they find a place in text.
Its row menu adds and removes rows and columns and turns the header row on or off,
around the right-clicked cell (or the one typed in); right-clicking the cell being
typed in gives one menu, the text box's actions and then the table's.
An edit that changes the tree's shape shows the new tree with ``refresh`` (task 7.18): the
rows of nodes still there are kept, placed again and moved between cards as needed, and
only new nodes get new rows, so an edit on a long note stays quick. ``rebuild`` draws the
whole page from scratch (entering or leaving edit mode, and Cancel). Either keeps what is
collapsed, the scroll position, the selection, the focus and the search matches (the reader
finds again right after). Nodes that differ from the saved note are marked
(``set_changed_ids``); a collapsed row is marked when it hides one.

The selection (task 4.3) is kept here: a plain click or an arrow key selects the row it
lands on; Ctrl/Cmd+click adds or removes a row and Shift+click (or Shift+Up/Down) selects
the range of rows shown between the anchor and the clicked row. Escape on a row clears
it; with nothing selected and ``escape_leaves_rows`` on (a setting, off by default), Escape
takes the focus off the rows onto the page, so no row shows a ring. Up or Down on the page
then goes back to the row it left. A rebuild keeps the selected nodes that are still
there. With ``select_blocks`` on (the default; the "Select whole blocks" setting turns it
off), a selected node's rows shown below it are tinted with it as one block; what is
selected, and what each toolbar action acts on, stays the same. When reading, the same
setting draws the focus ring of a clicked row around its whole block, so a heading frames
its subtopics.

Reading layout (task 5.2 settings): ``set_reader_width(narrow=True)`` caps the page width
(``NARROW_WIDTH``) and centres it, so lines stay easy to read on a wide window;
``set_line_spacing`` and ``set_tag_mode`` pass the Line spacing and Page tags settings to
every row. All take effect at once.

Dragging (tasks 4.5 and 6.7): a row's drag handle drags the row, or the whole selection if
the row is selected. The top half of a row is the gap above it, the bottom half the gap
below, so there is no dead zone; the dragged rows are skipped. In a gap the nodes can land
at any level ``core.toolbar.drop_levels`` lists, from the next row's to a child of the row
above: each indent step the pointer moves sideways from where the drag started is one
level, starting at the dragged node's own. A full-width accent line with a dot at its start
(``DropIndicator``) shows the place, starting where the nodes will, and a soft tint marks the
row they would go under (``ParentMark``; none at the top level). A gap opens there (rows
slide apart, task 7.8), positions are read as if it were closed so it never moves the place
under the pointer, and a faint ghost of the row follows the pointer (``DragGhost``); the
dropped row settles into its place. Where
``drop_host`` refuses the drop (where the nodes already are, say), no line shows and the
cursor says no. Near the top or bottom edge the page scrolls. Letting go asks ``drop_host``
to move the nodes (one undo step); Escape, or anything that redraws the page, cancels with
no change.

Links between notes (task 9.9): a click on a link while reading, Ctrl/Cmd+click while editing,
or ``follow_from_row`` (a key) asks the reader to go there (``note_link_followed``). A row that
others link to has a chip under it with the list of them (``BacklinksPanel``). What each link
leads to, and what links here, the reader says with ``set_links``.

Rows not made yet (task 9.10): a long note has thousands of rows, so only those near the
view are widgets, and the rest are made as the student scrolls to them. ``_slots`` holds every
row of the page, made or not; a ``Filler`` keeps the room of those that are not, at a guessed
height. So nothing here may take a row's absence from ``_by_id`` for its absence from the
page: ``row`` makes the one asked for, and order, hidden rows, selection, matches and marks
are kept by id. A row once made stays until the page is drawn again, so the focus is safe on a
row scrolled away. A guess that was off moves the scroll bar, never what is in view
(``_still``). While a screen reader runs, the rest is made too, a few rows at a time.

Hoisting (task 6.2): with a hoisted node (``set_hoist``) the page shows only it and its
subtree, as if it were the whole note; ``forest`` stays the whole note, so the reader and
the editor never need to know. If a redraw no longer has the hoisted node (deleted, undone,
cancelled), the page falls back to its nearest ancestor still there, and says so with
``hoist_changed``. Escape steps out one level once nothing else uses it: after typing
stops and the selection is cleared. A row's context menu hoists it (``hoist_requested``).

Motion (task 7.8, ``ui/motion.py``): a jump (``jump_to``) scrolls smoothly and the row it
lands on glows; folding a row slides what it hides open or closed and turns its chevron; an
inserted row grows in and a deleted one shrinks away (undo grows it back). Each change is
made at once, focus included: the animation only shows it, and a key finishes it.

Typed equations (task 7.24): an equation is an ``EquationRow``. In edit mode a click
selects it, and a double-click, Enter or F2 opens the ``EquationEditor`` under it (its
row menu too, as "Edit equation..."); "Equation..." in any row's menu opens it under that
row for a new one, and "Type this equation..." on an imported equation picture opens it on
the picture's caption. Enter in the editor hands the source to the editor host
(``equation_confirmed``: one undo step) and Esc closes it; either way the focus goes back
to the row. Anything that redraws the page, or the focus moving to another row, closes it
with no change. Putting the cursor in an equation's text (``edit``) focuses its row.

Links to the PDF (task 8.16): in edit mode, while ``can_link_pages`` says the note has a PDF
to link to, a row's menu (and the text menu while typing in it) offers "Link to PDF
page...", or "Change page..." and "Unlink", for the row or the selection it is in
(``link_requested``, ``unlink_requested``).

Study mode (task 6.17, ``set_study``): each hidden highlight is a blank, drawn covered,
right, wrong or revealed as the ``StudySession`` says (``core.study.display``). One
``BlankEditor`` sits over the covered blank being answered, and the block grows as it is
typed in; a click on a covered blank, or Tab from a row, puts it there. The eye at a
block's end shows the answer under the pointer, and a click on it reveals the blank.
After a check the next covered blank shown takes the keyboard; past the last one the
focus stays on the row. Tab and Shift+Tab go from blank to blank; blanks in collapsed
sections are skipped.

Reading, a drag selects text (task 9.28, ``text_select``), and the reader
stores a highlight with ``update_nodes``, which draws only the rows it changed.
"""

from __future__ import annotations

import bisect
import math
import sys
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Final, Protocol

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (
    QColor,
    QContextMenuEvent,
    QCursor,
    QFocusEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QPixmap,
    QRegion,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QToolTip,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import delete, isValid

from notes_helper.core import design_scale, marks
from notes_helper.core.callout import CALLOUT_TYPES, Callout, callout_of
from notes_helper.core.drawing import DrawingKind
from notes_helper.core.hoist import branch_forest, fallback, find, path_to
from notes_helper.core.links import (
    BROKEN_TEXT,
    Backlink,
    LinkTarget,
    count_text,
    place_name,
    targets_of,
)
from notes_helper.core.model import Node, NodeType, TreeNode
from notes_helper.core.outline import (
    collapsible_ids,
    hidden_counts,
    hidden_ids,
    prune_collapsed,
)
from notes_helper.core.page_link import UNLINK_LABEL, link_choices
from notes_helper.core.pill import item_shows_as_pill
from notes_helper.core.search import Match
from notes_helper.core.selection import Selection
from notes_helper.core.study import (
    Blank,
    BlankKey,
    StudySession,
    blanks,
    display,
    equation_blanks,
    note_blanks,
)
from notes_helper.core.table import MAX_WIDTH, MIN_WIDTH, Widths
from notes_helper.core.toolbar import (
    CARD_LABEL,
    CHART_LABEL,
    DIAGRAM_LABEL,
    EDIT_CAPTION_LABEL,
    EDIT_CHART_LABEL,
    EDIT_DIAGRAM_LABEL,
    EDIT_EQUATION_LABEL,
    EDIT_GRAPH_LABEL,
    EQUATION_LABEL,
    GRAPH_LABEL,
    HIDE_LABEL,
    MOVE_UNDER_LABEL,
    NO_CARD_LABEL,
    SAVE_GRAPH_LABEL,
    SHOW_LABEL,
    TABLE_CHART_LABEL,
    TYPE_EQUATION_LABEL,
    CalloutState,
    DropLevel,
    DropPlace,
)
from notes_helper.ui import motion
from notes_helper.ui.callouts import CalloutMenu, paint_box
from notes_helper.ui.editor.cell_editor import CellEditor, CellHost
from notes_helper.ui.editor.equation_editor import EquationEditor
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.editor.link_picker import Group
from notes_helper.ui.note_font import NoteFonts
from notes_helper.ui.reader.backlinks import ROOM, BacklinksPanel
from notes_helper.ui.reader.blank_editor import BlankEditor
from notes_helper.ui.reader.equation_row import EquationRow
from notes_helper.ui.reader.filler import Filler, RowLook, expected_height
from notes_helper.ui.reader.graph_row import GraphRow
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.note_nav import NoteNav
from notes_helper.ui.reader.picture_row import ImageRow
from notes_helper.ui.reader.row_look import (
    CALLOUT_INSET,
    CALLOUT_SPACE,
    EDIT_PAD_X,
    GUTTER,
    INDENT_STEP,
    LEADING,
    PANEL_GAP,
    CalloutBox,
    RowKind,
    SelectMode,
    TagMode,
)
from notes_helper.ui.reader.table_row import TableRow
from notes_helper.ui.reader.text_select import TextSelect
from notes_helper.ui.screen_reader import listening
from notes_helper.ui.shortcuts import tip_keys
from notes_helper.ui.text_formats import math_font_file
from notes_helper.ui.theme import current_tokens
from notes_helper.ui.themed import set_icon

EDIT_DRAWING_LABELS: Final = {
    DrawingKind.GRAPH: EDIT_GRAPH_LABEL,
    DrawingKind.CHART: EDIT_CHART_LABEL,
    DrawingKind.DIAGRAM: EDIT_DIAGRAM_LABEL,
}
FOCUS_ON_TEXT: Final = "Focus on section"  # focus mode (task 6.2: hoisting in the code)
STEP_OUT_TEXT: Final = "Step out one level"
LEAVE_FOCUS_TEXT: Final = "Leave focus mode"
DRILL_BRANCH_TEXT: Final = "Drill this branch"  # task 8.8
PAGE_MARGIN_X: Final = 18  # plus the row gutter: text starts 36 px in, as in the mockup
PAGE_MARGIN_Y: Final = 28
CARD_GAP: Final = 12
CARD_RADIUS: Final = design_scale.LARGE
CARD_PAD_Y: Final = 12
CARD_PAD_RIGHT: Final = 14
SAVE_SCROLL_MS: Final = 400
DRAG_EDGE: Final = 48  # px from the top or bottom of the page where a drag scrolls it
DRAG_SCROLL_MAX: Final = 24  # px per tick with the pointer at (or past) the edge
DRAG_SCROLL_MS: Final = 16
DROP_LINE_WIDTH: Final = 2.0
DROP_DOT: Final = 3.0  # radius of the dot at the start of the drop line
GAP_MAX: Final = 96  # px: the gap opened for the dragged rows is their height, up to this
GHOST_MAX: Final = 160  # px: the ghost of a taller row is cut off here
GHOST_OPACITY: Final = 0.55
PARENT_MARK_ALPHA: Final = 40  # of 255: the tint on the row the drop goes under
NARROW_WIDTH: Final = 760  # the page's widest with Reader width set to Narrow
# Rows are made when they are nearer the view than ``FILL_FROM`` view heights, and then up to
# ``FILL_TO`` heights away, so that a few rows of scrolling need none (task 9.10).
FILL_FROM: Final = 0.5
FILL_TO: Final = 1.25
MIN_FILL: Final = 400  # px: the view's height counts as at least this
FILL_PASSES: Final = 12  # a limit only: two or three are usual
JUMP_VIEWS: Final = 2  # a jump over rows not made scrolls smoothly over this many heights
REST_MS: Final = 40  # for a screen reader, the other rows are made this often,
REST_AT_ONCE: Final = 60  # and this many at a time
WIDTH_STEP: Final = 1.5  # Column width > Narrower or Wider, times the text size


def card_count(forest: Sequence[TreeNode]) -> int:
    """How many rows of ``forest`` are flashcards: made one, and with an answer under them."""
    return sum(
        item.node.style.card is True and bool(item.children)
        for root in forest
        for item in root.walk()
    )


def cards_text(count: int) -> str:
    return f"{count} card{'' if count == 1 else 's'}"


def drag_scroll_step(y: int, height: int) -> int:
    """How far to scroll the page per tick while dragging at ``y`` (page coordinates in
    view, 0 at the top): up (negative) near the top, down near the bottom, faster closer
    to the edge or past it; 0 elsewhere."""
    edge = min(DRAG_EDGE, height // 4)
    if edge <= 0:
        return 0
    if y < edge:
        return -math.ceil(DRAG_SCROLL_MAX * min((edge - y) / edge, 1.0))
    if y > height - edge:
        return math.ceil(DRAG_SCROLL_MAX * min((y - (height - edge)) / edge, 1.0))
    return 0


class NoteHost(CellHost, Protocol):
    """What the page asks of the note being edited: an editor's and a cell's keys, and
    typed equations (task 7.24)."""

    def is_equation_picture(self, node_id: int) -> bool:
        """An imported equation picture, which "Type this equation..." can turn into one."""

    def equation_confirmed(
        self, node_id: int | None, host_id: int, source: str, *, picture: bool
    ) -> bool:
        """Enter in the equation editor: insert ``source`` after row ``host_id`` (no
        ``node_id``), change equation ``node_id``, or (``picture``) turn picture
        ``node_id`` into it. One undo step, then the focus on the equation row. False if
        nothing changed."""


class DropHost(Protocol):
    """What the view asks of the note being edited while a row is dragged."""

    def can_drop(self, ids: Collection[int], target_id: int, place: DropPlace) -> bool: ...

    def drop(self, ids: Collection[int], target_id: int, place: DropPlace) -> bool: ...

    def drop_levels(
        self, above: int | None, below: int | None, hoist: int | None
    ) -> list[DropLevel]: ...

    def depth_of(self, node_id: int) -> int: ...


@dataclass(frozen=True)
class DropTarget:
    """Where the dragged nodes would land, and whether the drop host allows it."""

    node_id: int
    place: DropPlace
    allowed: bool
    depth: int = 0  # the nesting depth the nodes would get (0: top level)


@dataclass(frozen=True)
class _Slot:
    """Where one node goes on the page: its row's kind and indent, its parent, and the
    card it sits in (None: on the page itself)."""

    item: TreeNode
    kind: RowKind
    indent: int
    parent_id: int | None
    card: int | None
    callout: CalloutBox | None = None


@dataclass(frozen=True)
class _Kept:
    """What a redraw keeps: the focus (``NoteView._focus_spot``) and whether its row was in
    view, the row at the top and how far past it, the rows shown before, the current row and
    the selection."""

    focus: tuple[int | None, int | None] | None
    in_view: bool
    anchor: tuple[int, int] | None
    shown: list[int]
    current: int | None
    selected: Collection[int]
    selection_anchor: int | None


class DropIndicator(QWidget):
    """Over the page while dragging: an accent line, with a dot at its start, where the
    nodes would go. Its left end is the indent they would land at."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.hide()

    @staticmethod
    def pad() -> int:
        return math.ceil(DROP_DOT + DROP_LINE_WIDTH)

    def line_left(self) -> int:
        """Where the line starts (the dot's centre), in the parent's coordinates."""
        return self.x() + self.pad()

    def line_y(self) -> int:
        return self.y() + self.height() // 2

    def show_line(self, left: int, right: int, y: int) -> None:
        pad = self.pad()
        self.setGeometry(QRect(left - pad, y - pad, max(right - left, 0) + 2 * pad, 2 * pad))
        self.raise_()
        self.show()
        self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        accent = QColor(current_tokens().accent)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pad = self.pad()
            y = self.height() / 2
            pen = QPen(accent, DROP_LINE_WIDTH)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawLine(QPointF(pad + DROP_DOT, y), QPointF(self.width() - pad, y))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(pad, y), DROP_DOT, DROP_DOT)
        finally:
            painter.end()


class DragGhost(QWidget):
    """Over the page while dragging: a faint picture of the grabbed row that follows the
    pointer, with the number of nodes when a selection is dragged."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._picture = QPixmap()
        self._count = 0
        self.hide()

    @property
    def count(self) -> int:
        return self._count

    def start(self, row: QWidget, count: int) -> None:
        height = min(row.height(), GHOST_MAX)
        self._picture = row.grab(QRect(0, 0, row.width(), height))
        self._count = count
        self.resize(row.width(), height)

    def follow(self, top_left: QPoint) -> None:
        self.move(top_left)
        if self.isHidden():
            self.show()
        self.raise_()

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setOpacity(GHOST_OPACITY)
            painter.drawPixmap(0, 0, self._picture)
            if self._count > 1:
                painter.setOpacity(1.0)
                text = str(self._count)
                metrics = painter.fontMetrics()
                width = max(metrics.horizontalAdvance(text) + 12, 20)
                badge = QRectF(self.width() - width - 6, 4, width, 20)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(tokens.accent))
                painter.drawRoundedRect(badge, design_scale.pill(20), design_scale.pill(20))
                painter.setPen(QColor(tokens.on_accent))
                painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, text)
        finally:
            painter.end()


class ParentMark(QWidget):
    """Over the page while dragging: a soft accent tint round the row the dragged nodes
    would go under, so a drop as its child and a drop beside it look different. Hidden
    for a drop at the top level."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.node_id: int | None = None
        self.hide()

    def mark(self, node_id: int, rect: QRect) -> None:
        self.node_id = node_id
        self.setGeometry(rect.adjusted(-2, -2, 2, 2))
        self.show()
        self.update()

    def clear(self) -> None:
        self.node_id = None
        self.hide()

    def paintEvent(self, event: QPaintEvent) -> None:
        accent = QColor(current_tokens().accent)
        fill = QColor(accent)
        fill.setAlpha(PARENT_MARK_ALPHA)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(accent, 1.0))
            painter.setBrush(fill)
            corner = design_scale.SMALL
            painter.drawRoundedRect(
                QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), corner, corner
            )
        finally:
            painter.end()


class Card(QWidget):
    """The rows of a block, a picture or a callout. A picture and a callout get a rounded
    panel (``boxed``), painted from ``GUTTER`` in, so the chevrons of the rows inside sit in
    its left padding. A plain block's rows are placed as the page's own (task 9.30)."""

    def __init__(self, node_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.node_id = node_id
        self.widgets: list[QWidget] = []  # what ``rows`` holds, in order (task 7.18)
        self.callout: Callout | None = None  # the card is this callout's box (task 8.13)
        self.boxed = False
        self.rows = QVBoxLayout(self)
        self.rows.setContentsMargins(0, 0, 0, 0)
        self.rows.setSpacing(0)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def set_box(self, boxed: bool, preset: Callout | None) -> None:
        """Draw a box, as the callout ``preset`` or, with None, plain."""
        if boxed is not self.boxed:
            self.boxed = boxed
            if boxed:
                self.rows.setContentsMargins(GUTTER, CARD_PAD_Y, CARD_PAD_RIGHT, CARD_PAD_Y)
            else:
                self.rows.setContentsMargins(0, 0, 0, 0)
            self.update()
        if preset is not self.callout:
            self.callout = preset
            self.update()

    def paintEvent(self, event: QPaintEvent) -> None:
        if not self.boxed:
            return
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            area = QRectF(self.rect()).adjusted(GUTTER, 0, 0, 0)
            if self.callout is not None:
                paint_box(painter, area, self.callout, current_tokens(), CARD_RADIUS)
                return
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(current_tokens().surface_sunken))
            painter.drawRoundedRect(area, CARD_RADIUS, CARD_RADIUS)
        finally:
            painter.end()


class NoteView(QScrollArea):
    """``collapsed_changed`` fires after any collapse or expand; ``page_requested(node
    id)`` asks to preview the node's page."""

    collapsed_changed = Signal()
    page_requested = Signal(int)
    edit_wanted_here = Signal()  # double-clicked while reading (task 9.17)
    current_changed = Signal()  # the row in use (focused or edited) changed
    selection_changed = Signal()  # the selected nodes changed
    hoist_changed = Signal()  # the hoisted node changed (see ``hoist``)
    hoist_requested = Signal(object)  # node id, or None for the whole note: asked by a menu
    tree_shown = Signal()  # ``set_note`` showed a forest: opened, redrawn, edited (6.3)
    # Line ids and True (pill), False (plain text) or None (automatic): asked by a menu.
    pill_requested = Signal(object, object)
    # The rows, and the ``core.callout.Callout`` to box them as or None (task 8.13).
    callout_requested = Signal(object, object)
    # Flashcards (task 8.8), asked by a menu: the rows to make cards, or cards no longer,
    # and the row whose branch to drill.
    card_requested = Signal(object)
    drill_requested = Signal(int)
    study_changed = Signal()  # study mode: a blank was answered or revealed (task 6.17)
    # The eye toggle in a row menu (task 6.17): line ids, or None for the text being typed.
    hide_requested = Signal(object)
    # Graphs in edit mode (task 8.10), asked by a row or its menu: change graph ``id``, put
    # a new one after row ``id``, or keep a copy of graph ``id`` in Saved graphs.
    graph_requested = Signal(int)
    new_graph_requested = Signal(int)
    graph_save_requested = Signal(int)
    # The same for charts (task 9.21), and a chart of the numbers of table ``id``.
    chart_requested = Signal(int)
    new_chart_requested = Signal(int)
    table_chart_requested = Signal(int)
    # The same for geometry diagrams (task 9.25).
    diagram_requested = Signal(int)
    new_diagram_requested = Signal(int)
    # Links to the PDF in edit mode (task 8.16), asked by a menu: the ids of the rows to
    # link or unlink, and the row the menu was opened on.
    link_requested = Signal(object, int)
    move_under_requested = Signal(object)  # row ids: Move under… in a menu (task 8.30)
    unlink_requested = Signal(object, int)
    note_link_followed = Signal(int, int)  # the row left, and the one to go to (task 9.9)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("noteView")
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Always on, as in the mockup: a scroll bar coming and going would change the width
        # and lay every row out again.
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self._forest: list[TreeNode] = []
        self._hoist: int | None = None  # the node shown as the whole note (task 6.2)
        self._hoist_path: list[int] = []  # its ancestors from the top, then itself
        self._hoist_position = 0  # its place among its siblings, for the focus if it goes
        self._focus_hint: int | None = None  # where the focus goes if its row went (6.2)
        # Every row of the page, made or not, in reading order (task 9.10): only the ones
        # that were near the view, or asked for, are widgets.
        self._slots: dict[int, _Slot] = {}
        self._page_ids: list[int] = []  # what the page holds: rows, and blocks by their id
        self._members: dict[int, list[int]] = {}  # each block's rows, its title first
        self._shown: list[int] = []  # the rows no collapsed node hides
        self._shown_at: dict[int, int] = {}  # each one's place in ``_shown``
        self._by_id: dict[int, NodeRow] = {}  # the rows made
        self._cards: dict[int, Card] = {}  # the blocks with a row made
        self._fillers: set[Filler] = set()  # the room of the others
        self._filler_of: dict[int, Filler] = {}
        self._heights: dict[int, int] = {}  # expected, of rows not made
        self._look: RowLook | None = None  # what ``_heights`` were worked out with
        self._arranging = False  # inside ``_one_layout``: positions are not to be read
        self._filling = False
        self._no_build = False  # ``set_note`` leaves the page to its caller
        self._rest_timer = QTimer(self)  # the other rows, for a screen reader
        self._rest_timer.setInterval(REST_MS)
        self._rest_timer.timeout.connect(self._make_some)
        self._counts: dict[int, int] = {}
        self._collapsed: set[int] = set()
        self._hidden: set[int] = set()
        self._current: NodeRow | None = None
        self._left_row: NodeRow | None = None  # the row Escape took the focus off
        self._selection = Selection()
        self._selecting = False  # the current row moves without resetting the selection
        self._select_blocks = True  # tint or frame a node's whole block, not its row alone
        self._framed: int | None = None  # reading: the focused row, framed with its block
        # The row that last had the focus, kept when the focus leaves the note (task 8.2:
        # a crop from the PDF pane goes after it).
        self._last_focused: int | None = None
        self._matches: list[Match] = []
        self._current_match: int | None = None
        # The matches by row, and which of a row's is the current one.
        self._match_spans: dict[int, list[tuple[int, int]]] = {}
        self._match_at: dict[int, int] = {}
        self._peek: set[int] = set()  # nodes opened only to show the current match
        self._content: QWidget | None = None
        self._page_layout: QVBoxLayout | None = None
        self._page_widgets: list[QWidget] = []  # the page's rows and cards, in order
        self._card_width = 600
        self._built = False
        self._new_ids: set[int] = set()  # the nodes the last refresh added
        self._image_path: Callable[[str], Path] = Path
        self._text_size, self._show_pages = 16, False
        self._pages_open = True
        self._fonts = NoteFonts()  # the default font (task 6.11), no others (task 9.7)
        self._tags = TagMode.HOVER
        self._leading = LEADING
        self._narrow = False
        self.escape_leaves_rows = False  # the third Escape takes the focus off the rows
        self._symbol_names = True  # typed LaTeX names become symbols (task 7.22)
        self._editing = False
        self._handles = True
        self._editor: InlineEditor | None = None  # the one in use, or last used
        self._text_editor: InlineEditor | None = None  # for a row's text
        self._cell_editor: CellEditor | None = None  # for a table cell (task 6.9)
        self._editor_row: NodeRow | None = None
        self.editor_host: NoteHost | None = None
        self.can_link_pages: Callable[[], bool] = lambda: False  # task 8.16
        self.can_make_cards: Callable[[], bool] = lambda: False  # task 8.8
        # Task 9.28: Tab to the icon of the selected text, and Escape out of Keep highlighting.
        self.tab_to_selection: Callable[[], bool] = lambda: False
        self.stop_marking: Callable[[], bool] = lambda: False
        # What the row menu's Callout entry shows for some rows: the reader's answer (8.13).
        self.callout_state: Callable[[Collection[int]], CalloutState] = lambda ids: CalloutState(
            None, False, False
        )
        # Links between notes (task 9.9): the rows that links lead to, by id (one that is not
        # here is gone; None: links do nothing on this page), and the links to this note's rows.
        self._link_targets: Mapping[int, LinkTarget] | None = None
        self._backlinks: Mapping[int, tuple[Backlink, ...]] = {}
        self._link_place = (0, 0)  # the open note and its notebook
        self._open_backlinks: set[int] = set()  # the rows whose list is open
        self.link_choices: Callable[[int, str], tuple[Sequence[Group], int]] | None = None
        self._equation_editor: EquationEditor | None = None  # task 7.24, once opened
        self._equation_row: NodeRow | None = None  # the row it is open under
        self._changed: frozenset[int] = frozenset()
        self._marked: set[int] = set()  # rows showing the changed mark
        self.drop_host: DropHost | None = None
        self._drag_source: NodeRow | None = None  # the row whose handle is being dragged
        self._drag_ids: tuple[int, ...] = ()
        self._drag_pos = QPoint()  # the pointer, global
        self._drop: DropTarget | None = None
        self._moving: set[int] = set()  # the dragged nodes and their descendants
        self._grab_offset = QPoint()  # the pointer from the grabbed row's top left
        self._grab_x = 0  # the pointer's x (viewport) when the drag started
        self._grab_depth = 0  # the grabbed node's depth
        self._gap: tuple[int | None, int | None] | None = None  # (row above, row below)
        self._spacer: QWidget | None = None  # opens the gap at the drop place
        self.text_select = TextSelect(self)  # text selected while reading (task 9.28)
        self._indicator = DropIndicator(self.viewport())
        self._parent_mark = ParentMark(self.viewport())
        self._ghost = DragGhost(self.viewport())
        self._drag_timer = QTimer(self)
        self._drag_timer.setInterval(DRAG_SCROLL_MS)
        self._drag_timer.timeout.connect(self._drag_scroll)
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(SAVE_SCROLL_MS)
        self.scroll_saver: Callable[[], None] | None = None
        self._save_timer.timeout.connect(self._save_scroll)
        self.verticalScrollBar().valueChanged.connect(self._on_scrolled)
        # Previous / Next note at the end of the page (task 6.8): kept across redraws.
        self.note_nav = NoteNav(self)
        self.note_nav.hide()
        self._nav_allowed = True  # False while the reader shows a version
        self._study: StudySession | None = None  # study mode (task 6.17)
        self._blank_keys: list[BlankKey] | None = None  # ``study_keys``, once per tree
        self._blank_editor = BlankEditor(self, self)
        self.set_note([], set(), text_size=16, show_pages=False)

    # Building

    def set_note(
        self,
        forest: list[TreeNode],
        collapsed: set[int],
        *,
        text_size: int,
        show_pages: bool,
        pages_open: bool = True,
        image_path: Callable[[str], Path] | None = None,
        fonts: NoteFonts | None = None,
    ) -> None:
        """Show ``forest``. ``collapsed`` ids that no longer have children are dropped.
        ``show_pages``: rows have page tags; ``pages_open``: a tag opens its page.
        ``image_path`` turns a stored image path into a file. ``fonts``: as ``set_fonts``,
        without drawing the page before again in them."""
        if image_path is not None:
            self._image_path = image_path
        self.text_select.cancel()
        self._forest = forest
        self._blank_keys = None
        hoist_changed = self._follow_hoist()
        self._end_drag()
        self._release_editor()
        self._drop_equation_editor()
        self._release_blank()
        self._slots, self._page_ids, self._members = {}, [], {}
        self._shown, self._shown_at = [], {}
        self._by_id, self._cards = {}, {}
        self._fillers, self._filler_of = set(), {}
        self._rest_timer.stop()
        self._set_current(None)
        self._framed = None
        self._set_selection(Selection())
        self._matches, self._current_match, self._peek = [], None, set()
        self._match_spans, self._match_at = {}, {}
        self._counts = hidden_counts(forest)
        self._collapsed = prune_collapsed(collapsed, forest) - {self._hoist}  # root stays open
        self._hidden = hidden_ids(self.shown_forest, self._collapsed)
        self._text_size, self._show_pages = text_size, show_pages
        self._forget_heights()
        self._pages_open = pages_open
        self.note_nav.setParent(self)  # out of the page about to be deleted
        old = self.takeWidget()
        if old is not None:
            old.deleteLater()
        self._content = None
        self._built = False
        if fonts is not None:
            self.set_fonts(fonts)
        if self.isVisible() and not self._no_build:
            self.ensure_built()
        if hoist_changed:
            self.hoist_changed.emit()
        self.tree_shown.emit()

    def set_neighbours(
        self, previous: str | None, next_: str | None, *, allowed: bool = True
    ) -> None:
        """The titles of the notes before and after this one (None: none that way), for
        the bar at the end of the page. ``allowed`` False hides it (a version on show)."""
        self.note_nav.set_titles(previous, next_)
        self._nav_allowed = allowed
        self._show_nav()

    def _show_nav(self) -> None:
        """The bar shows at the end of a whole note being read: not in edit mode, in focus
        mode (the branch's end is not the note's) or a version."""
        shown = (
            self._built
            and self.note_nav.has_notes
            and self._nav_allowed
            and not self._editing
            and self._hoist is None
        )
        changed = shown == self.note_nav.isHidden()
        self.note_nav.setVisible(shown)
        if changed and self._built and self.widget() is self._content:
            self._settle()  # else its height is taken from the rows above, which move up

    def ensure_built(self, *, fill: bool = True) -> None:
        """Lay out the page now, with the rows near the view (not with ``fill`` off: the
        caller scrolls first). Otherwise it is done when the view is first shown, at its real
        width, so every row is laid out once instead of at each passing size."""
        if self._built:
            return
        self._built = True
        content = QWidget()
        content.setObjectName("noteContent")
        page = QVBoxLayout(content)
        side = self._side_margin(self.viewport().width())
        page.setContentsMargins(
            PAGE_MARGIN_X + side, PAGE_MARGIN_Y, PAGE_MARGIN_X + 8 + side, PAGE_MARGIN_Y
        )
        page.setSpacing(CARD_GAP)
        self._page_layout = page
        content.resize(self.viewport().width(), self.viewport().height())
        self._content = content
        self._take_plan(self._plan(self.shown_forest))
        self._page_widgets = []
        if self._page_ids:
            filler = self._new_filler(list(self._page_ids), content)
            page.addWidget(filler)
            self._page_widgets.append(filler)
        page.addStretch(1)
        page.addWidget(self.note_nav)
        self._show_nav()
        self._read_matches()
        self._marked = self._ids_to_mark()
        self.setWidget(content)
        with self._one_layout():
            self._measure_fillers()
        if fill:
            self._fill_view()
        self._watch_screen_reader()

    # Rows made as they come near the view (task 9.10)

    def _take_plan(self, slots: list[_Slot]) -> None:
        """Where every row goes, made or not, and which are shown."""
        self._slots = {slot.item.node.id: slot for slot in slots}
        self._page_ids, self._members = [], {}
        for node_id, slot in self._slots.items():
            if slot.card is None:
                self._page_ids.append(node_id)
                continue
            if slot.card not in self._members:
                self._members[slot.card] = []
                self._page_ids.append(slot.card)
            self._members[slot.card].append(node_id)
        self._find_shown()

    def _find_shown(self) -> None:
        self._hidden = hidden_ids(self.shown_forest, self._collapsed)
        self._shown = [i for i in self._slots if i not in self._hidden]
        self._shown_at = {node_id: at for at, node_id in enumerate(self._shown)}

    def _new_filler(self, ids: list[int], parent: QWidget) -> Filler:
        filler = Filler(ids, self._fill_soon, parent)
        self._fillers.add(filler)
        for node_id in ids:
            self._filler_of[node_id] = filler
        return filler

    def _fill_soon(self) -> None:
        """Empty room is on screen (what is in view shrank): rows go there next."""
        QTimer.singleShot(0, self, self._fill_view)

    def _expected(self, node_id: int) -> int:
        """About how tall row ``node_id`` will be."""
        height = self._heights.get(node_id)
        if height is None:
            slot = self._slots[node_id]
            look = self._look
            if look is None:
                look = self._look = RowLook(
                    self._text_size,
                    self._leading,
                    self._fonts.families(self.font().families()),
                    self._editing,
                    self._show_pages and self._tags is not TagMode.NEVER,
                )
            height = self._heights[node_id] = expected_height(
                slot.item.node, slot.kind, slot.indent, self._row_width(slot), look
            )
            if node_id in self._backlinks and self._study is None:
                height = self._heights[node_id] = height + ROOM + PANEL_GAP
        return height

    def _expected_entry(self, node_id: int, filler: Filler) -> int | None:
        """The height of a row or, on the page, of a block not made yet; None: not shown."""
        if node_id in self._hidden:
            return None
        if filler.parentWidget() is self._content and node_id in self._members:
            rows = [i for i in self._members[node_id] if i not in self._hidden]
            return 2 * self._card_pad(node_id) + sum(self._expected(i) for i in rows)
        return self._expected(node_id)

    def _measure_fillers(self) -> None:
        """Make each filler as tall as the rows it stands in for (inside ``_one_layout``)."""
        for filler in self._fillers:
            self._measure(filler)

    def _measure(self, filler: Filler) -> None:
        on_page = filler.parentWidget() is self._content
        heights = [self._expected_entry(i, filler) for i in filler.ids]
        filler.measure(heights, CARD_GAP if on_page else 0)

    def _forget_heights(self) -> None:
        """Something every row's height depends on changed (width, text size, font)."""
        self._heights, self._look = {}, None

    @contextmanager
    def _one_layout(self) -> Iterator[None]:
        """Change rows with the page's layouts off, then lay the page out once: showing a
        widget lays out every layout above it at once. Inside another one, it is laid out
        when that one ends."""
        content, page = self._content, self._page_layout
        if self._arranging or content is None or page is None:
            yield
            return
        self._arranging = True
        # Not updatesEnabled(): also False while the reader itself is being shown, for a moment.
        updates = not content.testAttribute(Qt.WidgetAttribute.WA_ForceUpdatesDisabled)
        content.setUpdatesEnabled(False)
        for layout in [page, *(card.rows for card in self._cards.values())]:
            layout.setEnabled(False)
        try:
            yield
        finally:
            self._arranging = False
            for layout in [page, *(card.rows for card in self._cards.values())]:
                layout.setEnabled(True)
            self._settle()
            content.setUpdatesEnabled(updates)

    def _make(self, ids: Iterable[int]) -> None:
        """Make the rows ``ids`` that are not made yet, in place of their empty room. What is
        in view may move: see ``_still``."""
        wanted = [i for i in ids if i in self._slots and i not in self._by_id]
        wanted += {
            root
            for i in wanted
            if (root := self._band_root(i)) is not None and root not in self._by_id
        } - set(wanted)  # a row draws the band of its block from the block's first row
        if not wanted:
            return
        with self._one_layout():
            cards = dict.fromkeys(
                card
                for i in wanted
                if (card := self._slots[i].card) is not None and card not in self._cards
            )
            self._replace_room({i: self._open_card(i) for i in cards})
            for i in cards:
                self._cards[i].setVisible(i not in self._hidden)
            made: dict[int, QWidget] = {}
            for node_id in wanted:
                slot = self._slots[node_id]
                row = self._row(slot.item, slot.kind, slot.indent)
                row.resize(self._row_width(slot), 10)  # so it is laid out once
                self._by_id[node_id] = row
                made[node_id] = row
            self._replace_room(made)
            for node_id in wanted:
                row = self._by_id[node_id]
                self._dress(row)
                row.setVisible(node_id not in self._hidden)

    def _open_card(self, node_id: int) -> Card:
        """The card of a block, with room for its rows."""
        card = self._cards[node_id] = self._new_card(node_id)
        self._set_box(card)
        card.rows.setEnabled(False)  # until ``_one_layout`` ends
        return card

    def _replace_room(self, made: Mapping[int, QWidget]) -> None:
        """Put the widgets ``made`` where the fillers keep their room, each filler split
        around them."""
        by_filler: dict[Filler, set[int]] = {}
        for node_id in made:
            by_filler.setdefault(self._filler_of[node_id], set()).add(node_id)
        for filler, here in by_filler.items():
            parent = filler.parentWidget()
            card = parent if isinstance(parent, Card) else None
            layout = card.rows if card is not None else self._page_layout
            assert layout is not None and parent is not None
            widgets: list[QWidget] = []
            run: list[int] = []
            for node_id in filler.ids:
                if node_id not in here:
                    run.append(node_id)
                    continue
                if run:
                    widgets.append(self._new_filler(run, parent))
                    run = []
                del self._filler_of[node_id]
                widgets.append(made[node_id])
            if run:
                widgets.append(self._new_filler(run, parent))
            held = card.widgets if card is not None else self._page_widgets
            at = next(i for i, widget in enumerate(held) if widget is filler)
            held[at : at + 1] = widgets
            at = layout.indexOf(filler)  # a drag's open gap is in the layout alone
            self._drop_filler(filler, layout)
            for i, widget in enumerate(widgets):
                layout.insertWidget(at + i, widget)
                if isinstance(widget, Filler):
                    self._measure(widget)
        for node_id, widget in made.items():
            if isinstance(widget, Card) and not widget.widgets:  # just opened
                room = self._new_filler(list(self._members[node_id]), widget)
                widget.rows.addWidget(room)
                widget.widgets.append(room)
                self._measure(room)

    def _drop_filler(self, filler: Filler, layout: QVBoxLayout | None = None) -> None:
        self._fillers.discard(filler)
        if layout is not None:
            layout.removeWidget(filler)
        filler.hide()
        filler.deleteLater()

    def _dress(self, row: NodeRow) -> None:
        """Everything the page shows on a row besides its node: a row just made gets what it
        would have if it had been there all along."""
        node_id = row.node_id
        if node_id in self._collapsed:
            row.set_collapsed(True, self._counts.get(node_id, 0))
        self._paint_row_study(row)
        self._show_backlinks(row)
        self._paint_callout(row)
        self._paint_row_matches(row)
        self.text_select.paint_row(row)
        row.set_changed(node_id in self._marked)
        self._paint_row_selection(row)

    @contextmanager
    def _still(self) -> Iterator[None]:
        """Whatever rows are made or change height in here, what is in view stays where it is
        on the screen."""
        spot = None if self._arranging else self._spot()
        bar = self.verticalScrollBar()
        at_end = spot is not None and spot[2] and bar.maximum() > 0 and bar.value() == bar.maximum()
        yield
        if spot is None:
            return
        self._settle()
        node_id, offset, _ = spot
        y = self._y_of(node_id)
        if at_end:
            bar.setValue(bar.maximum())  # the End key: the end is where it was asked for
        elif y is not None:
            bar.setValue(y + offset)

    def _made_shown(self) -> list[NodeRow]:
        """The rows made and shown, in reading order."""
        return [row for i in self._shown if (row := self._by_id.get(i)) is not None]

    def _spot(self) -> tuple[int, int, bool] | None:
        """What holds the view in place: the first row in it, how far the top of the view is
        past it, and whether it is only expected there (True: not made yet)."""
        bar = self.verticalScrollBar()
        top = bar.value()
        made = self._made_shown()
        at = bisect.bisect_right(made, top, key=lambda row: self.row_y(row) + row.height())
        if at < len(made) and self.row_y(made[at]) < top + self.viewport().height():
            return made[at].node_id, top - self.row_y(made[at]), False
        for filler, y in self._filler_places():
            node_id = filler.at(top - y)
            if node_id is not None:
                return node_id, top - y - filler.top_of(node_id), True
        return None

    def _filler_places(self) -> list[tuple[Filler, int]]:
        """The fillers that take up room, each with its top in page coordinates."""
        content = self._content
        if content is None:
            return []
        places = []
        for filler in self._fillers:
            parent = filler.parentWidget()
            if filler.isHidden() or (isinstance(parent, Card) and parent.isHidden()):
                continue
            places.append((filler, filler.mapTo(content, QPoint(0, 0)).y()))
        return places

    def _y_of(self, node_id: int) -> int | None:
        """The top of a row in page coordinates, or where it is expected."""
        row = self._by_id.get(node_id)
        if row is not None:
            return self.row_y(row)
        filler = self._filler_of.get(node_id)
        if filler is None or self._content is None:  # in a card that is not made
            slot = self._slots.get(node_id)
            filler = self._filler_of.get(slot.card) if slot and slot.card is not None else None
            if slot is None or filler is None or self._content is None:
                return None
            node_id = slot.card if slot.card is not None else node_id
        return filler.mapTo(self._content, QPoint(0, 0)).y() + filler.top_of(node_id)

    def _missing(self, margin: int) -> list[int]:
        """The rows not made yet that are expected in the view, or ``margin`` px around it."""
        top = self.verticalScrollBar().value() - margin
        bottom = self.verticalScrollBar().value() + self.viewport().height() + margin
        missing: list[int] = []
        for filler, y in self._filler_places():
            on_page = filler.parentWidget() is self._content
            for node_id in filler.between(top - y, bottom - y):
                if not on_page or node_id not in self._members:
                    missing.append(node_id)
                    continue
                at = (
                    y + filler.top_of(node_id) + self._card_pad(node_id)
                )  # a block: its rows in view
                found = [node_id]  # at least its title, so the block is made
                for i in self._members[node_id]:
                    if i in self._hidden:
                        continue
                    height = self._expected(i)
                    if at + height > top and at < bottom and i != node_id:
                        found.append(i)
                    at += height
                missing += found
        return missing

    @Slot()
    def _fill_view(self) -> None:
        """Make the rows in view, and some above and below it so that the next scroll finds
        them there. What is in view stays where it is."""
        if not self._built or self._filling or self._arranging or not self._fillers:
            return
        height = max(self.viewport().height(), MIN_FILL)
        self._filling = True
        try:
            for _ in range(FILL_PASSES):  # rows shorter than expected leave room for more
                if not self._missing(round(height * FILL_FROM)):
                    break
                with self._still():
                    self._make(self._missing(round(height * FILL_TO)))
        finally:
            self._filling = False

    def _make_rest(self) -> None:
        """Every row not made yet (whoever asks for all of them)."""
        self.ensure_built()
        if self._fillers:
            with self._still():
                self._make(list(self._slots))

    # Screen readers find a row only if it is a widget (task 9.10): while one is running, the
    # rows out of view are made too, some at a time, so the note still opens at once.

    def _watch_screen_reader(self) -> None:
        if self._built and self._fillers and not self._rest_timer.isActive() and listening():
            self._rest_timer.start()

    @Slot()
    def _make_some(self) -> None:
        if not self._built or not self._fillers or not listening():
            self._rest_timer.stop()
            return
        if self.dragging or motion.is_running(self.verticalScrollBar(), "scroll"):
            return  # the next tick
        rest = (i for i in self._slots if i not in self._by_id)
        with self._still():
            self._make(list(islice(rest, REST_AT_ONCE)))

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.ensure_built()

    def _row(self, item: TreeNode, kind: RowKind, indent: int) -> NodeRow:
        if item.node.type is NodeType.EQUATION:
            return EquationRow(
                item,
                self,
                font_file=math_font_file(),
                indent=indent,
                text_size=self._text_size,
                show_page=self._show_pages,
                editing=self._editing,
                handles=self._handles,
                tags=self._tags,
                leading=self._leading,
            )
        if item.node.type is NodeType.TABLE:
            return TableRow(
                item,
                self,
                indent=indent,
                text_size=self._text_size,
                fonts=self._fonts,
                show_page=self._show_pages,
                editing=self._editing,
                handles=self._handles,
                tags=self._tags,
                leading=self._leading,
            )
        if item.node.graph is not None:
            return GraphRow(
                item,
                self,
                indent=indent,
                text_size=self._text_size,
                fonts=self._fonts,
                show_page=self._show_pages,
                editing=self._editing,
                handles=self._handles,
                tags=self._tags,
                leading=self._leading,
            )
        if item.node.type is NodeType.IMAGE:
            stored = item.node.image_path
            return ImageRow(
                item,
                self,
                self._image_path(stored) if stored else None,
                indent=indent,
                text_size=self._text_size,
                fonts=self._fonts,
                show_page=self._show_pages,
                editing=self._editing,
                handles=self._handles,
                tags=self._tags,
                leading=self._leading,
            )
        return NodeRow(
            item,
            kind,
            self,
            indent=indent,
            text_size=self._text_size,
            fonts=self._fonts,
            show_page=self._show_pages,
            editing=self._editing,
            handles=self._handles,
            tags=self._tags,
            leading=self._leading,
        )

    def _plan(self, forest: list[TreeNode]) -> list[_Slot]:
        """Where each node of ``forest`` goes, in reading order. Inside a card everything
        is a row of that card; on the page, blocks, pictures and callouts open a card of
        their own."""
        slots: list[_Slot] = []
        for top in forest:
            self._plan_node(top, None, None, 0, slots)
        return slots

    def _plan_node(
        self,
        item: TreeNode,
        parent: TreeNode | None,
        card: int | None,
        indent: int,
        slots: list[_Slot],
        callout: CalloutBox | None = None,
    ) -> None:
        kind = item.node.type
        parent_id = parent.node.id if parent else None
        preset = callout_of(item.node) if callout is None else None
        if card is None and (kind in (NodeType.BLOCK, NodeType.IMAGE) or preset is not None):
            card = item.node.id
            line = kind is NodeType.LINE  # a callout: a line keeps its look
            left = 0
            if preset is not None:
                callout, left = CalloutBox(card, preset, None), CALLOUT_SPACE
            row_kind = RowKind.LINE if line else RowKind.BLOCK_TITLE
            slots.append(_Slot(item, row_kind, left, parent_id, card, callout))
            for child in item.children:
                self._plan_node(child, item, card, left + INDENT_STEP * int(line), slots, callout)
            return
        if card is not None:
            if preset is not None:
                callout = CalloutBox(item.node.id, preset, indent + CALLOUT_INSET)
                indent += CALLOUT_INSET + CALLOUT_SPACE
            if kind is NodeType.LINE:
                row_kind = RowKind.CHIP if item_shows_as_pill(item, parent) else RowKind.LINE
            else:
                row_kind = RowKind.BLOCK_TITLE
            slots.append(_Slot(item, row_kind, indent, parent_id, card, callout))
            for child in item.children:
                self._plan_node(child, item, card, indent + INDENT_STEP, slots, callout)
            return
        if kind is NodeType.CHAPTER:
            row_kind = RowKind.CHAPTER
        elif kind is NodeType.HEADING:
            row_kind = RowKind.HEADING
        elif item_shows_as_pill(item, parent):
            row_kind = RowKind.CHIP
        else:
            row_kind = RowKind.LINE
        slots.append(_Slot(item, row_kind, indent, parent_id, None))
        step = INDENT_STEP if kind is NodeType.LINE else 0
        for child in item.children:
            self._plan_node(child, item, None, indent + step, slots)

    def _paint_callout(self, row: NodeRow) -> None:
        """Tell a row shown the callout it is in, and whether it is the first or last row
        shown there (folding changes that)."""
        at = self._shown_at.get(row.node_id)
        if at is None:
            return
        box = self._slots[row.node_id].callout
        after = self._shown[at + 1] if at + 1 < len(self._shown) else None
        last = box is not None and (after is None or self._slots[after].callout != box)
        first = box is not None and box.root_id == row.node_id
        row.set_callout(box, top=first, bottom=last)

    def _place_callouts(self) -> None:
        """``_paint_callout`` for every row (inside ``_one_layout``)."""
        for row in self._by_id.values():
            self._paint_callout(row)

    def _row_width(self, slot: _Slot) -> int:
        """The width a new row starts at (Qt's default is 640), so it is laid out once."""
        boxed = slot.card is not None and self._boxed(slot.card)
        return self._card_width - (GUTTER + CARD_PAD_RIGHT if boxed else 0)

    def _boxed(self, card: int) -> bool:
        """Whether the card of node ``card`` is a box: a picture's or a callout's, not a plain
        block's (task 9.30)."""
        slot = self._slots[card]
        return slot.callout is not None or slot.item.node.type is not NodeType.BLOCK

    def _card_pad(self, card: int) -> int:
        """The room above and below the rows of a card."""
        return CARD_PAD_Y if self._boxed(card) else 0

    def _set_box(self, card: Card) -> None:
        callout = self._slots[card.node_id].callout
        preset = callout.preset if callout is not None else None
        card.set_box(self._boxed(card.node_id), preset)

    def _new_card(self, node_id: int) -> Card:
        card = Card(node_id)
        # Start at the width it will have, so its rows are not laid out at Qt's default.
        card.resize(self._card_width, 10)
        return card

    def set_text_size(self, size: int) -> None:
        if size == self._text_size:
            return  # unchanged: a note opening applies every setting (task 7.21)
        with self._new_look():
            self._text_size = size
            for row in self._by_id.values():
                row.set_text_size(size)

    @property
    def text_size(self) -> int:
        return self._text_size

    def set_fonts(self, fonts: NoteFonts) -> None:
        """Draw every row, and the open editor, in ``fonts`` (installed ones: see
        ``note_font.resolve_fonts``)."""
        if fonts == self._fonts:
            return
        with self._new_look():
            self._fonts = fonts
            for row in self._by_id.values():
                row.set_fonts(fonts)
            for each in (self._text_editor, self._cell_editor):
                if each is not None:
                    each.fonts = fonts
            editor, open_row = self._editor, self._editor_row
            if isinstance(open_row, TableRow) and editor is not None:
                editor.set_font(open_row.cell_font(open_row.cell[0]))
            elif editor is not None and open_row is not None:
                editor.set_font(open_row.text_font)

    @property
    def font_family(self) -> str | None:
        return self._fonts.family

    @property
    def tag_mode(self) -> TagMode:
        return self._tags

    def set_tag_mode(self, mode: TagMode) -> None:
        if mode == self._tags:
            return
        with self._new_look():
            self._tags = mode
            for row in self._by_id.values():
                row.set_tag_mode(mode)

    @property
    def line_spacing(self) -> float:
        return self._leading

    def set_line_spacing(self, leading: float) -> None:
        if leading == self._leading:
            return
        with self._new_look():
            self._leading = leading
            for row in self._by_id.values():
                row.set_line_spacing(leading)

    @property
    def narrow(self) -> bool:
        return self._narrow

    def set_reader_width(self, *, narrow: bool) -> None:
        if narrow != self._narrow:
            with self._new_look():
                self._narrow = narrow

    def page_width(self) -> int:
        """How wide the page's rows and cards are laid out, gutters included."""
        layout = self._page_layout
        if layout is None or self._content is None:
            return 0
        margins = layout.contentsMargins()
        return self._content.width() - margins.left() - margins.right()

    def restyle(self) -> None:
        """The theme changed: draw every row again in its colours."""
        for row in self._by_id.values():
            row.restyle()
        self._restyle_equation_editor()
        self.viewport().update()

    def _side_margin(self, width: int) -> int:
        """Extra room each side of the page, so a Narrow page is centred."""
        if not self._narrow:
            return 0
        return max((width - NARROW_WIDTH) // 2, 0)

    @contextmanager
    def _new_look(self) -> Iterator[None]:
        """Change what every row's height depends on: the row at the top stays there."""
        self.text_select.cancel()
        anchor = self._anchor() if self._built and self.isVisible() else None
        yield
        self._forget_heights()
        with self._one_layout():
            self._measure_fillers()
        self.sync_editor()
        if anchor is not None:
            self.scroll_to(*anchor)
        self._fill_view()

    # Edit mode

    @property
    def editing(self) -> bool:
        return self._editing

    @property
    def forest(self) -> list[TreeNode]:
        """The whole note, hoisted or not."""
        return self._forest

    # Hoisting (task 6.2)

    @property
    def shown_forest(self) -> list[TreeNode]:
        """What the page shows: the hoisted branch, or the whole note."""
        return branch_forest(self._forest, self._hoist)

    def focused_node(self) -> int | None:
        """The row the student is on: the focused row (reading frames it), the current
        row, else the first selected; None if none."""
        focused = QApplication.focusWidget()
        while focused is not None and focused is not self:
            if isinstance(focused, NodeRow) and self.holds(focused):
                return focused.node_id
            focused = focused.parentWidget()
        if self._framed is not None and self._framed in self._slots:
            return self._framed
        if self._current is not None and self.holds(self._current):
            return self._current.node_id
        selected = self.selected_ids
        return selected[0] if selected else None

    @property
    def hoist(self) -> int | None:
        """The node shown as the whole note, or None."""
        return self._hoist

    def set_hoist(self, node_id: int | None) -> bool:
        """Show only ``node_id`` and its subtree (None: the whole note). The node opens if
        it was collapsed. False if it is not in the note or already hoisted."""
        path = [n.id for n in path_to(self._forest, node_id)] if node_id is not None else []
        if node_id is not None and not path:
            return False
        if node_id == self._hoist:
            return False
        self._hoist, self._hoist_path = node_id, path
        opened = node_id is not None and node_id in self._collapsed
        if node_id is not None:
            self._collapsed.discard(node_id)
        self._redraw_whole()
        if opened:
            self.collapsed_changed.emit()
        self.hoist_changed.emit()
        return True

    def preset_hoist(self, node_id: int | None) -> None:
        """Hoist ``node_id`` in the next ``set_note`` (a note being opened), with no
        redraw now. A node that note does not have means the whole note, unless it is
        the node hoisted now: then its nearest ancestor (Cancel took a new node away)."""
        if node_id != self._hoist:
            self._hoist_path = []
        self._hoist = node_id

    def step_out(self) -> bool:
        """Hoist the parent of the hoisted node (the whole note at the top). False if
        nothing is hoisted."""
        if self._hoist is None:
            return False
        parent = self._hoist_path[-2] if len(self._hoist_path) > 1 else None
        node_id = self._hoist
        self.set_hoist(parent)
        row = self.row(node_id)
        if row is not None:
            self.focus_row(row)  # where the student was, now among its siblings
        return True

    def _follow_hoist(self) -> bool:
        """After the forest changed: keep the hoisted node's path up to date, or fall back
        to its nearest ancestor still there. True if the hoisted node changed."""
        if self._hoist is None:
            return False
        path = path_to(self._forest, self._hoist)
        if path:
            self._hoist_path = [n.id for n in path]
            self._hoist_position = path[-1].position
            return False
        present = {item.node.id for root in self._forest for item in root.walk()}
        node_id = fallback(self._hoist_path, present)
        self._hoist = node_id
        self._hoist_path = [n.id for n in path_to(self._forest, node_id)] if node_id else []
        # The focus goes to the row that took the old node's place, else the new root.
        item = find(self._forest, node_id) if node_id is not None else None
        siblings = item.children if item is not None else self._forest
        if siblings:
            self._focus_hint = siblings[min(self._hoist_position, len(siblings) - 1)].node.id
        else:
            self._focus_hint = node_id
        return True

    def _redraw_whole(self) -> None:
        """Draw the page again for another branch: from the top, selection cleared."""
        self.set_note(
            self._forest,
            self._collapsed,
            text_size=self._text_size,
            show_pages=self._show_pages,
            pages_open=self._pages_open,
        )
        self.ensure_built()
        self.scroll_to_top()

    def row_menu(self, row: NodeRow) -> QMenu:
        """The context menu of a row: focus mode on it, or step back out."""
        menu = QMenu(self)
        menu.setObjectName("rowMenu")
        hoist = menu.addAction(FOCUS_ON_TEXT)
        leaf = isinstance(row, (TableRow, EquationRow))
        hoist.setEnabled(row.node_id != self._hoist and not leaf)
        hoist.triggered.connect(lambda: self.hoist_requested.emit(row.node_id))
        if self._hoist is not None:
            parent = self._hoist_path[-2] if len(self._hoist_path) > 1 else None
            out = menu.addAction(STEP_OUT_TEXT)
            out.triggered.connect(lambda: self.hoist_requested.emit(parent))
            whole = menu.addAction(LEAVE_FOCUS_TEXT)
            whole.triggered.connect(lambda: self.hoist_requested.emit(None))
        self._note_link_actions(menu, row)
        self._card_actions(menu, row)
        if self._editing and row.item.node.type is NodeType.LINE:
            chosen = self.selected_ids if row.node_id in self._selection else ()
            ids, pill = self.pill_toggle(chosen or (row.node_id,))
            menu.addSeparator()
            toggle = menu.addAction("Show as plain text" if not pill else "Show as pill")
            toggle.setObjectName("togglePill")
            toggle.triggered.connect(lambda: self.pill_requested.emit(ids, pill))
            if any(self._by_id[i].item.node.style.pill is not None for i in ids):
                auto = menu.addAction("Pill: automatic")
                auto.setObjectName("autoPill")
                auto.triggered.connect(lambda: self.pill_requested.emit(ids, None))
        if self._editing and row.item.node.type in CALLOUT_TYPES:
            self._callout_actions(menu, row)
        if self._editing and isinstance(row, TableRow):
            self._table_actions(menu, row)
        if self._editing and isinstance(row, GraphRow):
            self._graph_actions(menu, row)
        if self._editing:
            self._equation_actions(menu, row)
            self._move_action(menu, row)
            self._link_actions(menu, row)
        if self._editing and not isinstance(row, (TableRow, ImageRow)):
            self._hide_action(menu, row)
        return menu

    def _card_actions(self, menu: QMenu, row: NodeRow) -> None:
        """Reading and edit mode (task 8.8): the row as a flashcard, or no longer, in edit
        mode with the selected rows if it is one of them; and a drill of the cards in its
        branch. Not on a table or an equation, which have no rows under them."""
        if not self.can_make_cards() or isinstance(row, (TableRow, EquationRow)):
            return
        chosen = self._editing and row.node_id in self._selection
        ids = self.selected_ids if chosen else (row.node_id,)
        able = [r for i in ids if (r := self._by_id.get(i)) is not None and r.has_children]
        text = NO_CARD_LABEL if able and all(r.is_card for r in able) else CARD_LABEL
        menu.addSeparator()
        make = menu.addAction(f"{text}\t{tip_keys('flashcard')}")
        make.setObjectName("makeCard")
        set_icon(make, "cards", "text")
        make.triggered.connect(lambda: self.card_requested.emit(ids))
        count = card_count([row.item])
        if count:
            drill = menu.addAction(f"{DRILL_BRANCH_TEXT}\t{cards_text(count)}")
            drill.setObjectName("drillBranch")
            set_icon(drill, "cards", "text")
            drill.triggered.connect(lambda: self.drill_requested.emit(row.node_id))

    def _callout_actions(self, menu: QMenu, row: NodeRow) -> None:
        """Edit mode (task 8.13): box the row, or the selected rows if it is one of them."""
        ids = self.selected_ids if row.node_id in self._selection else (row.node_id,)
        menu.addSeparator()
        callouts = CalloutMenu(lambda preset: self.callout_requested.emit(ids, preset), menu)
        callouts.show_state(self.callout_state(ids))
        menu.addMenu(callouts)

    def _equation_actions(self, menu: QMenu, row: NodeRow) -> None:
        """Edit mode (task 7.24): a new equation after the row, the row's own equation, or
        an imported equation picture typed as one."""
        host = self.editor_host
        if host is None:
            return
        menu.addSeparator()
        if isinstance(row, EquationRow):
            change = menu.addAction(EDIT_EQUATION_LABEL)
            change.setObjectName("editEquation")
            set_icon(change, "equation", "text")
            change.triggered.connect(lambda: self.open_equation(row))
        elif host.is_equation_picture(row.node_id):
            typed = menu.addAction(TYPE_EQUATION_LABEL)
            typed.setObjectName("typeEquation")
            set_icon(typed, "equation", "text")
            typed.triggered.connect(lambda: self.type_picture_equation(row.node_id))
        add = menu.addAction(EQUATION_LABEL)
        add.setObjectName("insertEquation")
        if not isinstance(row, EquationRow) and not host.is_equation_picture(row.node_id):
            set_icon(add, "equation", "text")
        add.triggered.connect(lambda: self.new_equation(row.node_id))
        # What the row is already has its icon beside its own Edit entry.
        drawn = row.drawing_kind if isinstance(row, GraphRow) else None
        graph = menu.addAction(GRAPH_LABEL)
        graph.setObjectName("insertGraph")
        if drawn is not DrawingKind.GRAPH:
            set_icon(graph, "graph", "text")
        graph.triggered.connect(lambda: self.new_graph_requested.emit(row.node_id))
        chart = menu.addAction(CHART_LABEL)
        chart.setObjectName("insertChart")
        if not isinstance(row, TableRow) and drawn is not DrawingKind.CHART:
            set_icon(chart, "chart", "text")
        chart.triggered.connect(lambda: self.new_chart_requested.emit(row.node_id))
        diagram = menu.addAction(DIAGRAM_LABEL)
        diagram.setObjectName("insertDiagram")
        if drawn is not DrawingKind.DIAGRAM:
            set_icon(diagram, "diagram", "text")
        diagram.triggered.connect(lambda: self.new_diagram_requested.emit(row.node_id))

    def _graph_actions(self, menu: QMenu, row: GraphRow) -> None:
        """Edit mode, on a graph (task 8.10), a chart (task 9.21) or a diagram (task 9.25):
        change it, its caption, or keep a copy of a graph."""
        node_id, kind = row.node_id, row.drawing_kind
        menu.addSeparator()
        change = menu.addAction(f"{EDIT_DRAWING_LABELS[kind]}\tEnter")
        change.setObjectName(f"edit{kind.capitalize()}")
        set_icon(change, kind.value, "text")
        change.triggered.connect(lambda: self._ask_for_drawing(row))
        caption = menu.addAction(f"{EDIT_CAPTION_LABEL}\tF2")
        caption.setObjectName("editCaption")
        set_icon(caption, "rename", "text")
        caption.triggered.connect(lambda: self.edit_row(row, None))
        if kind is not DrawingKind.GRAPH:
            return
        keep = menu.addAction(SAVE_GRAPH_LABEL)
        keep.setObjectName("saveGraph")
        set_icon(keep, "save", "text")
        keep.triggered.connect(lambda: self.graph_save_requested.emit(node_id))

    def open_graph(self, row: NodeRow) -> None:
        """RowHost: Enter or a double-click on a graph, a chart or a diagram: it alone is
        selected, and the reader opens the graph sketcher or the pop-up of the others on it."""
        if isinstance(row, GraphRow) and self._editing:
            self._select_only(row)
            self._release_editor()
            self.focus_row(row)
            self._ask_for_drawing(row)

    def _ask_for_drawing(self, row: GraphRow) -> None:
        if row.is_chart:
            self.chart_requested.emit(row.node_id)
        elif row.diagram is not None:
            self.diagram_requested.emit(row.node_id)
        else:
            self.graph_requested.emit(row.node_id)

    def _exec_row_menu(self, row: NodeRow, at: QPoint) -> None:
        """Show the row's menu at ``at`` until it closes, then delete it: one is made for
        every opening, and they piled up during a long session (task 7.1)."""
        menu = self.row_menu(row)
        menu.exec(at)
        menu.deleteLater()

    # Links between notes (task 9.9)

    def preset_links(
        self,
        note_id: int,
        notebook_id: int,
        targets: Mapping[int, LinkTarget],
        backlinks: Mapping[int, tuple[Backlink, ...]],
    ) -> None:
        """``set_links`` for the note that ``set_note`` is about to show."""
        if self._link_place[0] != note_id:
            self._open_backlinks.clear()
        self._link_place = (note_id, notebook_id)
        self._link_targets, self._backlinks = targets, backlinks

    def set_links(
        self,
        targets: Mapping[int, LinkTarget],
        backlinks: Mapping[int, tuple[Backlink, ...]],
    ) -> None:
        """What the note's links lead to, and what links to its rows, changed: draw again only
        the rows that show it."""
        was, before = self._link_targets, self._backlinks
        if targets == was and backlinks == before:
            return
        self._link_targets, self._backlinks = targets, backlinks
        turned = (was.keys() ^ targets.keys()) if was is not None else targets.keys()
        rooms = before.keys() ^ backlinks.keys()
        for node_id in rooms:
            self._heights.pop(node_id, None)
        with self._still(), self._one_layout() if rooms else nullcontext():
            for row in self._by_id.values():
                if turned and not turned.isdisjoint(targets_of(row.marks)):
                    row.restyle()
                self._show_backlinks(row)
            if rooms:
                self._measure_fillers()
        if turned and self._editor is not None and self._editor_row is not None:
            self._editor.restyle_links()
        self.sync_editor()

    def _show_backlinks(self, row: NodeRow) -> None:
        """The chip of links to ``row`` under it, if there are any. Not in study mode: the list
        could show what a blank hides."""
        links = self._backlinks.get(row.node_id, ()) if self._study is None else ()
        panel = row.panel
        if panel is not None and not isinstance(panel, BacklinksPanel):
            return  # the equation editor: it gives the room back
        if not links:
            if panel is not None:
                if panel.isAncestorOf(QApplication.focusWidget() or self):
                    row.setFocus(Qt.FocusReason.OtherFocusReason)
                row.set_panel(None)
                panel.hide()
                panel.deleteLater()
            return
        if panel is not None:
            panel.set_links(links)
            return
        node_id = row.node_id
        made = BacklinksPanel(
            links,
            self._link_place[1],
            open_=node_id in self._open_backlinks,
            inset=EDIT_PAD_X if self._editing else 0,
        )
        made.chosen.connect(lambda link: self.note_link_followed.emit(node_id, link.node_id))
        made.opened.connect(lambda open_: self._backlinks_opened(node_id, open_))
        made.resized.connect(lambda: self._backlinks_resized(node_id))
        made.left.connect(lambda: self._leave_backlinks(node_id))
        row.set_panel(made)

    def _backlinks_opened(self, node_id: int, open_: bool) -> None:
        (self._open_backlinks.add if open_ else self._open_backlinks.discard)(node_id)
        row = self._by_id.get(node_id)
        if open_ and row is not None and row.panel is not None:
            self.ensureWidgetVisible(row.panel, 0, 24)

    def _backlinks_resized(self, node_id: int) -> None:
        row = self._by_id.get(node_id)
        if row is not None and not self._arranging:
            row.updateGeometry()
            self._settle()
            row.place_panel()

    def _leave_backlinks(self, node_id: int) -> None:
        row = self._by_id.get(node_id)
        if row is not None:
            self.focus_row(row)

    def link_broken(self, target: int) -> bool:
        """RowHost: whether the row a link leads to is gone."""
        return self._link_targets is not None and target not in self._link_targets

    def link_tip(self, target: int) -> str:
        """RowHost: where a link goes; "" while links do nothing (highlighting goes on)."""
        targets = self._link_targets
        if targets is None or self.text_select.pen is not None:
            return ""
        found = targets.get(target)
        if found is None:
            return BROKEN_TEXT
        here = found.note_id == self._link_place[0]
        place = place_name(found.notebook, found.note)
        if not self._editing:
            return "In this note" if here else place
        key = "Cmd" if sys.platform == "darwin" else "Ctrl"
        return f"{f'{found.title}, in this note' if here else place}. {key}+click to open"

    def follow_link(self, row: NodeRow, target: int) -> bool:
        """RowHost: a link of ``row`` was clicked."""
        targets = self._link_targets
        if targets is None or target not in targets or self.text_select.pen is not None:
            return False
        self.note_link_followed.emit(row.node_id, target)
        return True

    def links_of(self, row: NodeRow) -> list[LinkTarget]:
        """The rows that the links of ``row`` lead to, in the order of the text."""
        targets = self._link_targets or {}
        found = dict.fromkeys(target for _, _, target in marks.link_marks(row.marks))
        return [targets[target] for target in found if target in targets]

    def follow_from_row(self) -> bool:
        """The key: follow the link at the cursor, or the only one of the row in use. With
        several a short menu asks which. A row with no link opens the list of links to it."""
        node_id = self.focused_node()
        row = self.row(node_id) if node_id is not None and self.has(node_id) else None
        if row is None or self._link_targets is None:
            return False
        editor = self._editor
        if self._editor_row is row and editor is not None and editor.hasFocus():
            at = editor.link_at_cursor()
            if at is not None and self.follow_link(row, at):
                return True
        found = self.links_of(row)
        if len(found) == 1:
            return self.follow_link(row, found[0].node_id)
        if found:
            menu = QMenu(self)
            menu.setObjectName("noteLinks")
            self._note_link_entries(menu, row, found)
            menu.setActiveAction(menu.actions()[0])
            menu.exec(row.mapToGlobal(row.editor_rect().bottomLeft().toPoint()))
            menu.deleteLater()
            return True
        if isinstance(row.panel, BacklinksPanel):
            row.panel.toggle()
            return True
        if any(self.link_broken(target) for target in targets_of(row.marks)):
            place = row.mapToGlobal(row.editor_rect().bottomLeft().toPoint())
            QToolTip.showText(place, BROKEN_TEXT, row)
        return False

    def _note_link_entries(self, menu: QMenu, row: NodeRow, found: list[LinkTarget]) -> None:
        for target in found:
            title = target.title.replace("&", "&&")
            action = menu.addAction(f"Go to “{title}”")
            action.setObjectName("followLink")
            set_icon(action, "link", "text")
            action.triggered.connect(lambda _=False, to=target.node_id: self.follow_link(row, to))

    def _note_link_actions(self, menu: QMenu, row: NodeRow) -> None:
        """A row's menu: follow each of its links, and open or close the list of links to it."""
        found = self.links_of(row)
        panel = row.panel
        if not found and not isinstance(panel, BacklinksPanel):
            return
        menu.addSeparator()
        self._note_link_entries(menu, row, found)
        if isinstance(panel, BacklinksPanel):
            count = count_text(len(self._backlinks.get(row.node_id, ())))
            label = f"{'Hide' if panel.is_open else 'Show'} {count} to this"
            action = menu.addAction(label)
            action.setObjectName("showBacklinks")
            action.triggered.connect(lambda: QTimer.singleShot(0, panel, panel.toggle))

    def _hide_action(self, menu: QMenu, row: NodeRow) -> None:
        """Edit mode, on a highlight (task 6.17): hide it in study mode, or show it. While
        typing in the row it acts on the highlight at the cursor, else on the highlights
        of the selected rows (or of this row)."""
        editor = self._editor
        typing = editor is not None and self._editor_row is row and row.editor_active
        ids: tuple[int, ...] | None = None
        if typing and editor is not None:
            state = editor.hidden_state()
        else:
            chosen = self.selected_ids if row.node_id in self._selection else ()
            ids = chosen or (row.node_id,)
            known = [
                marks.hidden_state(r.marks, len(r.text), 0, len(r.text))
                for r in (self._by_id[i] for i in ids if i in self._by_id)
                if r.item.node.type is not NodeType.IMAGE
            ]
            states = [k for k in known if k is not None]
            state = all(states) if states else None
        if state is None:
            return
        menu.addSeparator()
        action = menu.addAction(SHOW_LABEL if state else HIDE_LABEL)
        action.setObjectName("toggleHidden")
        set_icon(action, "eye" if state else "eye_off", "text")
        action.triggered.connect(lambda: self.hide_requested.emit(ids))

    def _move_action(self, menu: QMenu, row: NodeRow) -> None:
        """Edit mode (task 8.30): Move under… for the row, or the selected rows if it is
        one of them. Its button leaves the edit bar first when there is little room."""
        ids = self.selected_ids if row.node_id in self._selection else (row.node_id,)
        menu.addSeparator()
        move = menu.addAction(f"{MOVE_UNDER_LABEL}\t{tip_keys('move_under')}")
        move.setObjectName("moveUnder")
        set_icon(move, "move_under", "text")
        move.triggered.connect(lambda: self.move_under_requested.emit(ids))

    def _link_actions(self, menu: QMenu, row: NodeRow) -> None:
        """Edit mode, in a note with its PDF (task 8.16): link the row, or the selected rows
        if it is one of them, to a page of the PDF, change the page, or unlink."""
        if not self.can_link_pages():
            return
        node_id = row.node_id
        ids = self.selected_ids if node_id in self._selection else (node_id,)
        choices = link_choices([self._by_id[i].item.node.source_page for i in ids])
        menu.addSeparator()
        link = menu.addAction(choices.label)
        link.setObjectName("linkPage")
        set_icon(link, "view_pdf", "text")
        link.triggered.connect(lambda: self.link_requested.emit(ids, node_id))
        if choices.unlink:
            unlink = menu.addAction(UNLINK_LABEL)
            unlink.setObjectName("unlinkPage")
            unlink.triggered.connect(lambda: self.unlink_requested.emit(ids, node_id))

    def _text_menu(self, menu: QMenu) -> None:
        """The text editor's own menu (cut, copy, paste) gets the flashcard entries, Move
        under… and the links to the PDF, as a row just typed opens this menu, and the eye
        toggle."""
        row = self._editor_row
        if row is None or not self._editing:
            return
        self._note_link_actions(menu, row)
        self._card_actions(menu, row)
        self._move_action(menu, row)
        self._link_actions(menu, row)
        if not isinstance(row, (TableRow, ImageRow)):
            self._hide_action(menu, row)

    def _table_actions(self, menu: QMenu, row: TableRow) -> None:
        """Edit mode: a table's rows, columns and header row, around the cell being (or
        last) edited. Each is one undo step; the cursor goes back to a cell after it."""
        host = self.editor_host
        if host is None:
            return
        node_id, (r, c), table = row.node_id, row.cell, row.table
        menu.addSeparator()
        items: list[tuple[str, str, bool, Callable[[], object]]] = [
            (
                "rowAbove",
                "Insert row above",
                True,
                lambda: host.insert_table_row(node_id, r, (r, c)),
            ),
            (
                "rowBelow",
                "Insert row below",
                True,
                lambda: host.insert_table_row(node_id, r + 1, (r + 1, c)),
            ),
            (
                "deleteRow",
                "Delete row",
                table.row_count > 1,
                lambda: host.remove_table_row(node_id, r),
            ),
            (
                "columnLeft",
                "Insert column left",
                True,
                lambda: host.insert_table_column(node_id, c, (r, c)),
            ),
            (
                "columnRight",
                "Insert column right",
                True,
                lambda: host.insert_table_column(node_id, c + 1, (r, c + 1)),
            ),
            (
                "deleteColumn",
                "Delete column",
                table.column_count > 1,
                lambda: host.remove_table_column(node_id, c, r),
            ),
        ]
        for name, text, enabled, act in items:
            action = menu.addAction(text)
            action.setObjectName(name)
            action.setEnabled(enabled)
            action.triggered.connect(act)
            if name == "deleteRow":
                menu.addSeparator()
        menu.addSeparator()
        header = menu.addAction("Header row")
        header.setObjectName("headerRow")
        header.setCheckable(True)
        header.setChecked(table.header)
        header.triggered.connect(lambda on: host.set_table_header(node_id, on, (r, c)))
        self._width_actions(menu, row, host)
        menu.addSeparator()
        chart = menu.addAction(TABLE_CHART_LABEL)
        chart.setObjectName("makeChart")
        set_icon(chart, "chart", "text")
        chart.triggered.connect(lambda: self.table_chart_requested.emit(node_id))

    def _width_actions(self, menu: QMenu, row: TableRow, host: NoteHost) -> None:
        """Column width (task 8.12): what dragging a border does, from the keyboard, for the
        column of the cell being (or last) edited."""
        node_id, cell, table = row.node_id, row.cell, row.table
        column = cell[1]
        shown = row.shown_width(column)

        def set_width(width: float) -> None:
            widths = list(table.widths)
            widths[column] = width
            host.set_table_widths(node_id, tuple(widths), cell)

        sizes = menu.addMenu("Column width")
        sizes.setObjectName("columnWidth")
        items: list[tuple[str, str, bool, Callable[[], object]]] = [
            (
                "narrowerColumn",
                "Narrower",
                shown > MIN_WIDTH,
                lambda: set_width(shown - WIDTH_STEP),
            ),
            ("widerColumn", "Wider", shown < MAX_WIDTH, lambda: set_width(shown + WIDTH_STEP)),
            (
                "fitColumn",
                "Fit to text",
                table.widths[column] != row.fitted_width(column),
                lambda: set_width(row.fitted_width(column)),
            ),
            (
                "resetColumns",
                "Reset all columns",
                table.sized,
                lambda: host.set_table_widths(node_id, (None,) * table.column_count, cell),
            ),
        ]
        for name, text, enabled, act in items:
            action = sizes.addAction(text)
            action.setObjectName(name)
            action.setEnabled(enabled)
            action.triggered.connect(act)

    def open_row_menu(self) -> bool:
        """Ctrl/Cmd+Shift+F10 (task 6.5): the menu of the row being typed in, else of the
        current row, below the start of its text, as the Menu key opens it on a row.
        While typing, the Menu key opens the text menu instead. When the menu closes the
        focus goes back where it was. False if there is no row to open it on."""
        row = self._editor_row if self._editor is not None else None
        if row is None:
            row = self.current_row
        if row is None or not self.holds(row) or self.is_hidden(row.node_id):
            return False
        below = row.editor_rect().bottomLeft().toPoint()
        self._exec_row_menu(row, row.mapToGlobal(below))
        return True

    def pill_toggle(self, ids: Collection[int]) -> tuple[tuple[int, ...], bool]:
        """The lines among ``ids`` (shown rows) and the look that toggles them: plain
        text if the first of them is a pill now, else a pill."""
        lines = tuple(
            i for i in ids if i in self._slots and self._slots[i].item.node.type is NodeType.LINE
        )
        first = self._slots[lines[0]] if lines else None
        return lines, not (first is not None and first.kind is RowKind.CHIP)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        """A right-click opens the menu of the row under the pointer; the Menu key (or
        Shift+F10) opens the current row's, below the start of its text."""
        if event.reason() is QContextMenuEvent.Reason.Keyboard:
            row = self.current_row
            if row is None or not self.holds(row) or self.is_hidden(row.node_id):
                super().contextMenuEvent(event)
                return
            below = row.editor_rect().bottomLeft().toPoint()
            self._exec_row_menu(row, row.mapToGlobal(below))
            event.accept()
            return
        viewport = self.viewport()
        widget = viewport.childAt(viewport.mapFromGlobal(event.globalPos()))
        while widget is not None and not isinstance(widget, NodeRow):
            widget = widget.parentWidget()
        if widget is None or not self.holds(widget):
            super().contextMenuEvent(event)
            return
        if isinstance(widget, TableRow) and self._editing:
            self._pick_cell(widget, widget.mapFromGlobal(QPointF(event.globalPos())))
        self._exec_row_menu(widget, event.globalPos())
        event.accept()

    def _pick_cell(self, row: TableRow, point: QPointF) -> None:
        """A right-click on a table cell makes it the cell its row menu acts on. While
        typing in that table the cursor goes there too, at the clicked place."""
        cell = row.cell_at(point)
        if self._editor_row is not row or not row.editor_active:
            row.set_cell(*cell)
            return
        if cell == row.cell:
            return
        scrolled = row.scroll_x
        self.edit_cell(row.node_id, *cell)
        editor = self._editor
        if editor is not None:
            point = point - QPointF(row.scroll_x - scrolled, 0)  # the cell came into view
            editor.set_cursor_at((point - QPointF(editor.pos())).toPoint())

    def _cell_menu(self, menu: QMenu) -> None:
        """The cell editor's own menu (cut, copy, paste) gets the table's actions, and Move
        under... and the links to the PDF for the table as a whole."""
        row = self._editor_row
        if isinstance(row, TableRow) and self._editing:
            self._table_actions(menu, row)
            self._move_action(menu, row)
            self._link_actions(menu, row)

    def set_editing(
        self, editing: bool, *, handles: bool = True, forest: list[TreeNode] | None = None
    ) -> None:
        """Draw the page for edit mode (outlines, drag handles if ``handles``) or for
        reading, showing ``forest`` if given. The rows are made again; nothing is edited
        until a row is clicked."""
        if (editing, handles) == (self._editing, self._handles) and forest is None:
            return
        self._editing, self._handles = editing, handles
        self.rebuild(self._forest if forest is None else forest)

    def rebuild(self, forest: list[TreeNode]) -> None:
        """Show ``forest`` in place of the note shown, keeping collapsed nodes, the
        scroll position and the matches (stale until the reader finds again). The focus
        stays too (task 5.9): redrawing deletes the rows, which would otherwise send it to
        the first focusable widget in the window (the rail). Nothing was edited, so the page
        stays where it is: from a row scrolled away, the focus goes to one in view (task
        9.27)."""
        before = self._before_redraw()
        matches, current_match = self._matches, self._current_match
        peek = self._peek
        built, self._no_build = self._no_build, True  # not at the top: at the place kept
        try:
            self.set_note(
                forest,
                self._collapsed,
                text_size=self._text_size,
                show_pages=self._show_pages,
                pages_open=self._pages_open,
            )
        finally:
            self._no_build = built
        self._matches, self._current_match = matches, current_match
        self._peek = peek & self._collapsed
        self.ensure_built(fill=before.anchor is None)
        self._after_redraw(before, stay=True)

    def refresh(self, forest: list[TreeNode]) -> None:
        """``rebuild`` after an edit (task 7.18), changing only what differs: rows whose
        node is still there are kept and moved, placed again and told their new node, and
        only the layouts whose order changed are filled again. New nodes (and ones that need
        another kind of row) get a row if they are near the view (task 9.10). The page then
        matches a rebuild: collapsed nodes, badges, changed marks, matches, selection, scroll
        and focus. Falls back to ``rebuild`` before the page is built, or when the hoisted
        node went."""
        content, page = self._content, self._page_layout
        hoist = self._hoist
        if (
            not self._built
            or content is None
            or page is None
            or (hoist is not None and not path_to(forest, hoist))
        ):
            self.rebuild(forest)
            return
        self.text_select.cancel()
        slots = self._plan(branch_forest(forest, hoist))
        rows_slide = self._start_rows_slide(slots)
        before = self._before_redraw()
        self._forest = forest
        self._blank_keys = None
        self._follow_hoist()  # the hoisted node is still there: only its path may change
        self._end_drag()
        self._release_editor()
        self._drop_equation_editor()
        self._release_blank()
        with self._one_layout():
            old_rows, old_cards = self._by_id, self._cards
            homes = {row: row.parentWidget() for row in old_rows.values()}
            self._counts = hidden_counts(forest)
            self._collapsed = prune_collapsed(self._collapsed, forest) - {self._hoist}
            self._arrange(slots, content, page)
            self._peek &= self._collapsed
            for node_id, row in self._by_id.items():
                folded = node_id in self._collapsed
                row.set_collapsed(folded, self._counts.get(node_id, 0) if folded else 0)
                shown = node_id not in self._hidden
                # A moved widget waits for its layout to show it: say now.
                if homes[row] is not row.parentWidget() or row.isHidden() == shown:
                    row.setVisible(shown)
            self._place_callouts()
            for node_id, card in self._cards.items():
                shown = node_id not in self._hidden
                if old_cards.get(node_id) is not card or card.isHidden() == shown:
                    card.setVisible(shown)
            for node_id, row in old_rows.items():
                if self._by_id.get(node_id) is not row:
                    row.hide()
                    row.deleteLater()
            for node_id, card in old_cards.items():
                if self._cards.get(node_id) is not card:
                    card.hide()
                    card.deleteLater()
            if self._framed not in self._slots:
                self._framed = None
            if self._study is not None:
                for row in self._by_id.values():
                    self._paint_row_study(row)
            self._paint_matches()
            self._paint_changes()
            self._show_nav()
        self._after_redraw(before)
        if rows_slide is not None:
            self._play_rows_slide(*rows_slide)
        self._watch_screen_reader()
        self.tree_shown.emit()

    def _top_in_view(self, node_id: int) -> int | None:
        """The top of the node's row (or of its card, for a block) in the viewport, or
        None if it is not shown."""
        row = self._by_id.get(node_id)
        if row is None or node_id in self._hidden or not row.isVisible():
            return None
        widget: QWidget = self._cards.get(node_id) or row
        return widget.mapTo(self.viewport(), QPoint(0, 0)).y()

    def _start_rows_slide(
        self, slots: list[_Slot]
    ) -> tuple[motion.Slide, bool, int | None, int, int] | None:
        """Before ``refresh``: when rows only come or only go (an insert, a delete, an undo
        of either), what their animation needs (task 7.8): the picture before, whether rows
        come, where the first going row starts, the page height and the scroll position."""
        if not motion.slides() or not self.isVisible():
            return None
        new_ids = {slot.item.node.id for slot in slots}
        old_ids = set(self._slots)
        inserted, deleted = new_ids - old_ids, old_ids - new_ids
        if bool(inserted) == bool(deleted):
            return None
        top: int | None = None
        if deleted:
            tops = [y for i in deleted if (y := self._top_in_view(i)) is not None]
            if not tops or not 0 <= min(tops) < self.viewport().height():
                return None
            top = min(tops)
        slide = motion.Slide(self.viewport(), name="row inserted" if inserted else "row deleted")
        if not slide.armed:
            return None
        height, value = self._page_height(), self.verticalScrollBar().value()
        return slide, bool(inserted), top, height, value

    def _play_rows_slide(
        self, slide: motion.Slide, inserted: bool, top: int | None, height: int, value: int
    ) -> None:
        """After ``refresh``: new rows grow in, deleted ones shrink away. Not if the page
        scrolled meanwhile (the pictures would not line up)."""
        if self.verticalScrollBar().value() != value:
            return
        if inserted:
            new = self._new_ids
            tops = [y for i in new if (y := self._top_in_view(i)) is not None]
            if not tops:
                return
            top = min(tops)
        if top is not None:
            slide.play(top, self._page_height() - height)

    def _arrange(self, slots: list[_Slot], content: QWidget, page: QVBoxLayout) -> None:
        """Take a new plan (inside ``_one_layout``): the rows made that still fit are placed
        again, and the others leave room for a new one. Only a layout whose widgets or order
        changed is filled again."""
        was, had = self._slots, self._by_id
        self._take_plan(slots)
        self._new_ids = {i for i in self._slots if i not in was}  # inserted nodes (7.8)
        self._heights = {
            i: height
            for i, height in self._heights.items()
            if (slot := self._slots.get(i)) is not None and _as_tall(slot, was[i])
        }
        rows: dict[int, NodeRow] = {}
        cards: dict[int, Card] = {}
        for node_id, slot in self._slots.items():
            row = had.get(node_id)
            if row is None or not _fits(row, slot):
                continue
            rows[node_id] = row  # a picture or a table has a kind of its own
            kind = slot.kind if type(row) is NodeRow else row.kind
            row.set_place(slot.item, kind, slot.indent)
            if slot.card is not None and slot.card not in cards:
                cards[slot.card] = self._cards.get(slot.card) or self._new_card(slot.card)
        for node_id in self._members:
            if node_id not in cards and (old := self._cards.get(node_id)) is not None:
                cards[node_id] = old
        self._by_id, self._cards = rows, cards
        old_fillers, self._fillers = self._fillers, set()
        old_of, self._filler_of = self._filler_of, {}
        for node_id, card in cards.items():
            card.rows.setEnabled(False)
            self._set_box(card)
            held = self._with_room(self._members[node_id], rows, card, old_of)
            _fill(card.rows, card.widgets, held)
            card.widgets = held
        on_page: dict[int, QWidget] = {i: rows[i] for i in self._page_ids if i in rows}
        on_page.update(cards)
        held = self._with_room(self._page_ids, on_page, content, old_of)
        _fill(page, self._page_widgets, held, tail=self.note_nav)
        self._page_widgets = held
        for filler in old_fillers - self._fillers:
            self._drop_filler(filler)
        self._measure_fillers()

    def _with_room(
        self,
        ids: list[int],
        made: Mapping[int, QWidget],
        parent: QWidget,
        old: Mapping[int, Filler],
    ) -> list[QWidget]:
        """What a layout holds for ``ids``: the widgets ``made``, and a filler for each run of
        the others. The filler that had a run's place stays, so nothing moves."""
        widgets: list[QWidget] = []
        run: list[int] = []

        def end_run() -> None:
            nonlocal run
            if not run:
                return
            filler = next(
                (
                    f
                    for i in (run[0], run[-1])
                    if (f := old.get(i)) is not None
                    and f not in self._fillers
                    and f.parentWidget() is parent
                ),
                None,
            )
            if filler is None:
                widgets.append(self._new_filler(run, parent))
            else:
                filler.ids = run
                self._fillers.add(filler)
                self._filler_of.update(dict.fromkeys(run, filler))
                widgets.append(filler)
            run = []

        for node_id in ids:
            widget = made.get(node_id)
            if widget is None:
                run.append(node_id)
            else:
                end_run()
                widgets.append(widget)
        end_run()
        return widgets

    def _before_redraw(self) -> _Kept:
        """What a redraw keeps, taken before it: see ``_after_redraw``."""
        focus = self._focus_spot()
        anchor = self._anchor() if self._built else None
        current = self._current.node_id if self._current is not None else None
        ids = self._selection.ids
        seen = focus is not None and self.node_in_view(focus[0])
        return _Kept(focus, seen, anchor, self._shown, current, ids, self._selection.anchor)

    def _after_redraw(self, kept: _Kept, *, stay: bool = False) -> None:
        """After a redraw: the selected nodes still there, the current row, the scroll
        position and the focus, as they were before it. ``stay``: see ``_restore_focus``."""
        selection = Selection()
        selection.restore(kept.selected, kept.selection_anchor)
        selection.retain(self._slots)
        if kept.anchor is not None:
            self._scroll_back(kept.anchor, kept.shown)
        self._fill_view()
        self._selecting = True
        try:
            if kept.current is not None:
                self._set_current(self.row(kept.current))
        finally:
            self._selecting = False
        self._set_selection(selection)
        if kept.focus is not None:
            self._restore_focus(kept.focus, kept.shown, stay=stay and not kept.in_view)

    def _scroll_back(self, anchor: tuple[int, int], shown: list[int]) -> None:
        """After a redraw, scroll back to ``anchor`` (the row that was at the top). If that
        row is gone (deleted with a dropped block), the nearest row still shown below it
        takes its place at the top, else the one above: never back to the note's start."""
        node_id, offset = anchor
        if self.scroll_to(node_id, offset) or node_id not in shown:
            return
        index = shown.index(node_id)
        for other in shown[index + 1 :]:
            if self.scroll_to(other):
                return
        for other in reversed(shown[:index]):
            if self.scroll_to(other):
                return

    def _focus_spot(self) -> tuple[int | None, int | None] | None:
        """Where the window's focus is on the page: (node id, cursor position) while its
        text is being edited, (node id, None) on a row, (None, None) on the page itself.
        None when the focus is elsewhere (search box, PDF pane, a pop-up's owner)."""
        window = self.window()
        focused = window.focusWidget() if window is not None else None
        if focused is None or not (focused is self or self.isAncestorOf(focused)):
            return None
        editor, row = self._editor, self._editor_row
        if editor is not None and row is not None and focused is editor:
            return row.node_id, editor.position
        widget: QWidget | None = focused
        while widget is not None and widget is not self:
            if isinstance(widget, NodeRow):
                return widget.node_id, None
            widget = widget.parentWidget()
        return None, None

    def _restore_focus(
        self, spot: tuple[int | None, int | None], shown: list[int], *, stay: bool
    ) -> None:
        """Put the focus back after a redraw: the same editor place or row. With ``stay`` (its
        row was out of view) the page does not scroll to it: a row in view takes the focus. A
        row that is gone (deleted) hands it to the nearest row that was shown below it, else
        above it. The selection the redraw kept stays as it is: a neighbour taking the focus is not
        selected, so a second Delete never hits a row the student did not pick."""
        node_id, position = spot
        self._selecting = True
        try:
            if node_id is not None and (row := self.row(node_id)) is not None:
                if stay or position is None or not self.edit(node_id, position):
                    self.focus_in_view(None if stay else node_id)
                return
            if node_id is not None and node_id in shown:
                index = shown.index(node_id)
                for other in [*shown[index + 1 :], *reversed(shown[:index])]:
                    if other in self._shown_at and (row := self.row(other)) is not None:
                        self.focus_row(row)
                        return
            # Nothing near survived (a hoisted branch went with its rows): the row that
            # took its place, else one in view, so the page stays where it is (task 9.27).
            # Never nowhere: the keyboard carries on without a click.
            hint, self._focus_hint = self._focus_hint, None
            row = self.row(hint) if hint is not None else None
            if row is None or hint in self._hidden:
                self.focus_in_view()
            else:
                self.focus_row(row)
        finally:
            self._selecting = False

    @property
    def editor(self) -> InlineEditor | None:
        """The inline editor, once something has been edited."""
        return self._editor

    @property
    def editing_row(self) -> NodeRow | None:
        """The row whose text is being edited, if any."""
        return self._editor_row

    def edit_row(self, row: NodeRow, point: QPointF | None) -> None:
        """RowHost: edit the row's text, the cursor at ``point`` or the end. A plain
        click or Enter selects that row alone. A click on an equation only focuses it:
        its source opens on a double-click (``open_equation``). So does a click on a
        graph's or chart's drawing (``open_graph``); its caption is edited like any text."""
        self._select_only(row)
        on_graph = isinstance(row, GraphRow) and point is not None and row.on_drawing(point)
        if isinstance(row, EquationRow) or on_graph:
            self._release_editor()
            self.focus_row(row)
            return
        if isinstance(row, TableRow):
            r, c = row.cell_at(point) if point is not None else row.cell
            scrolled = row.scroll_x
            editor = self._open_editor(row, (r, c))
            if editor is not None and point is not None:
                point = point - QPointF(row.scroll_x - scrolled, 0)  # the cell came into view
                editor.set_cursor_at((point - QPointF(editor.pos())).toPoint())
            return
        if point is None:
            self.edit(row.node_id)
            return
        editor = self._open_editor(row)
        if editor is not None:
            local = point - QPointF(editor.pos())
            editor.set_cursor_at(local.toPoint())

    def edit(
        self,
        node_id: int,
        position: int | None = None,
        *,
        x: int | None = None,
        last_line: bool = False,
    ) -> bool:
        """Edit the node's text with the cursor at ``position`` (None: the end), or on
        its first (or ``last_line``) line nearest ``x``. Collapsed nodes above it open.
        False if the note has no such node or the view is not in edit mode."""
        row = self.row(node_id) if self._editing else None
        if row is None:
            return False
        if node_id in self._hidden:
            self.set_collapsed_ids(self._collapsed - self._ancestors(node_id))
        if isinstance(row, EquationRow):  # no text to type in: the row takes the focus
            self._release_editor()
            self.focus_row(row)
            return True
        if isinstance(row, TableRow):
            return self._edit_table(row, position, x=x, last_line=last_line)
        editor = self._open_editor(row)
        if editor is None:
            return False
        if x is not None:
            editor.set_cursor_on_line(x, last=last_line)
        else:
            editor.set_cursor(len(row.text) if position is None else position)
        return True

    def _edit_table(
        self, row: TableRow, position: int | None, *, x: int | None, last_line: bool
    ) -> bool:
        """``edit`` for a table: ``position`` is a place in its cell text (None: the end
        of the last cell); coming from above or below (``x``), the first or last row's
        cell under ``x``."""
        table = row.table
        if x is not None:  # ``x`` is from the left of ``editor_rect``: the cell edited last
            r = table.row_count - 1 if last_line else 0
            left = row.editor_rect().left() + x
            c = row.cell_at(QPointF(left, row.cell_rect(r, 0).center().y()))[1]
            scrolled = row.scroll_x
            editor = self._open_editor(row, (r, c))
            if editor is None:
                return False
            left -= row.scroll_x - scrolled
            editor.set_cursor_on_line(round(left - row.editor_rect().left()), last=last_line)
            return True
        if position is None:
            r, c, at = table.row_count - 1, table.column_count - 1, len(table.rows[-1][-1])
        else:
            r, c, at = table.cell_at(position)
        editor = self._open_editor(row, (r, c))
        if editor is None:
            return False
        editor.set_cursor(at)
        return True

    def edit_table(self, node_id: int) -> bool:
        """Edit the cell of a table edited last. Nothing moves if it is edited now."""
        row = self.row(node_id)
        if isinstance(row, TableRow) and self._editor_row is row and self._editor is not None:
            self._editor.setFocus(Qt.FocusReason.OtherFocusReason)
            return True
        return isinstance(row, TableRow) and self.edit_cell(node_id, *row.cell)

    def edit_cell(self, node_id: int, row: int, column: int, at: int | None = None) -> bool:
        """Edit a table's cell, the cursor at ``at`` in its text (None: the end)."""
        table_row = self.row(node_id)
        if not isinstance(table_row, TableRow):
            return False
        table = table_row.table
        row = min(max(row, 0), table.row_count - 1)
        column = min(max(column, 0), table.column_count - 1)
        text = table.cell(row, column)
        return self._edit_table(
            table_row,
            table.offset_of(row, column) + (len(text) if at is None else at),
            x=None,
            last_line=False,
        )

    def _editor_for(self, row: NodeRow, host: CellHost) -> InlineEditor:
        """The editor that fits the row: the cell editor for a table, else the text one.
        The other one stops editing."""
        if isinstance(row, TableRow):
            if self._cell_editor is None:
                self._cell_editor = CellEditor(host)
                self._cell_editor.extend_menu = self._cell_menu
                self._cell_editor.cursorPositionChanged.connect(self._show_cell)
            editor: InlineEditor = self._cell_editor
        else:
            if self._text_editor is None:
                self._text_editor = InlineEditor(host)
                self._text_editor.extend_menu = self._text_menu
                self._text_editor.link_broken = self.link_broken
                self._text_editor.link_tip = self.link_tip
                self._text_editor.follow_link = self._follow_from_text
            self._text_editor.link_choices = self.link_choices
            editor = self._text_editor
        editor.symbol_names = self._symbol_names
        editor.fonts = self._fonts
        if self._editor is not None and self._editor is not editor:
            self._editor.finish()
            self._editor.setParent(self)
        self._editor = editor
        return editor

    def _follow_from_text(self, target: int) -> None:
        if self._editor_row is not None:
            self.follow_link(self._editor_row, target)

    def _open_editor(
        self, row: NodeRow, cell: tuple[int, int] | None = None
    ) -> InlineEditor | None:
        host = self.editor_host
        if host is None or not self._editing:
            return None
        editor = self._editor_for(row, host)
        editor.set_host(host)
        old = self._editor_row
        if old is not None and old is not row:
            old.set_editor_active(False)
        self._editor_row = row
        self._set_current(row)
        if editor.parent() is not row:
            editor.setParent(row)
        if isinstance(row, TableRow) and isinstance(editor, CellEditor):
            if cell is not None and cell != row.cell:
                host.typing_paused()  # typing in another cell is a new undo step
            r, c = cell if cell is not None else row.cell
            row.set_cell(r, c)
            r, c = row.cell
            table = row.table
            editor.start_cell(
                row.node_id,
                r,
                c,
                table.offset_of(r, c),
                table.cell(r, c),
                row.cell_font(r),
                row.text_colour(),
                row.leading,
            )
        else:
            editor.start(
                row.node_id,
                row.text,
                row.text_font,
                row.text_colour(),
                row.leading,
                row.marks,
                formatting=row.item.node.type is not NodeType.IMAGE,
            )
        row.set_editor_active(True)
        if isinstance(row, TableRow):
            row.show_cell()
        self.sync_editor()
        self._paint_editor_matches()
        editor.show()
        editor.setFocus(Qt.FocusReason.OtherFocusReason)
        if isinstance(row, TableRow):
            self._ensure_cell_visible(row)
        else:
            self._bring_row(row)
        return editor

    def _ensure_cell_visible(self, row: TableRow) -> None:
        """Scroll just enough to show the cell being edited. Showing the whole table would
        jump to its top whenever it is taller than what is in view."""
        box = row.cell_rect(*row.cell).toAlignedRect()
        margin = min(box.height() // 2 + 48, self.viewport().height() // 2)
        self.ensureVisible(0, self.row_y(row) + box.center().y(), 0, margin)

    def sync_editor(self) -> None:
        """Fit the editor to its row again: the row's text changed or it was resized."""
        editor, row = self._editor, self._editor_row
        if editor is None or row is None:
            return
        self._settle()
        rect = row.editor_rect()
        # The editor's top margin holds the half leading above the first line, as the row.
        height = max(round(rect.height()) + row.leading // 2, editor.content_height())
        editor.place(QRect(round(rect.x()), round(rect.y()), round(rect.width()), height))
        if isinstance(row, TableRow):
            self._clip_editor(editor, row)

    def _clip_editor(self, editor: InlineEditor, row: TableRow) -> None:
        """Show only the part of the cell editor inside the table, which may be scrolled
        sideways. It is never hidden, or typing would lose the focus."""
        place = editor.geometry()
        seen = place.intersected(row.view_rect().toAlignedRect())
        if seen == place:
            editor.clearMask()
        elif seen.isEmpty():
            editor.setMask(QRegion(-1, -1, 1, 1))  # an empty mask would show all of it
        else:
            editor.setMask(QRegion(seen.translated(-place.topLeft())))

    def _show_cell(self) -> None:
        """The cursor moved in a cell (typing, or a key): scroll the table sideways to it."""
        editor, row = self._cell_editor, self._editor_row
        if editor is None or self._editor is not editor or editor.node_id is None:
            return
        if isinstance(row, TableRow) and row.editor_active and editor.cell == row.cell:
            row.show_cell(editor.cursorRect().center().x())

    def table_moved(self, row: NodeRow) -> None:
        """RowHost: the table scrolled sideways, or its columns changed width."""
        if self._editor_row is row:
            self.sync_editor()

    def table_released(self, row: NodeRow, widths: Widths | None) -> None:
        """RowHost: the mouse let go of a table's scroll bar or of a column's border. The
        focus goes back to the text being typed in; else it is on the table."""
        host = self.editor_host
        resizing = widths is not None and host is not None and self._editing
        if resizing and self._editor_row is not row:
            self._release_editor()
        editor = self._editor if self._editor_row is not None else None
        if editor is not None:
            editor.setFocus(Qt.FocusReason.OtherFocusReason)
        else:
            self._select_only(row)
            self.focus_row(row)
        if resizing and host is not None and widths is not None:
            top = self.verticalScrollBar().value()
            host.set_table_widths(row.node_id, widths, None)
            self.verticalScrollBar().setValue(top)  # not to the cell being edited

    def close_editor(self) -> None:
        """Stop editing text; the row that was edited keeps the focus."""
        row = self._editor_row
        self._release_editor()
        if row is not None:
            self.focus_row(row)

    def _release_editor(self) -> None:
        editor, row = self._editor, self._editor_row
        self._editor_row = None
        if row is not None:
            row.set_editor_active(False)
        if editor is not None:
            editor.finish()
            editor.setParent(self)  # out of a row that may be deleted

    # The equation editor (task 7.24)

    @property
    def equation_editor(self) -> EquationEditor | None:
        """The equation editor while it is open."""
        editor = self._equation_editor
        return editor if editor is not None and self._equation_row is not None else None

    def open_equation(self, row: NodeRow) -> None:
        """RowHost: double-click, Enter or F2 on an equation row: its source in the
        editor, under it."""
        if isinstance(row, EquationRow):
            self.open_equation_editor(row.node_id, row.text, node_id=row.node_id)

    def new_equation(self, after_id: int) -> bool:
        """Equation... on a row (menu, toolbar or key): the editor under it, empty; Enter
        inserts the equation after it. On an equation row, its own source instead."""
        row = self.row(after_id)
        if isinstance(row, EquationRow):
            return self.open_equation_editor(after_id, row.text, node_id=after_id)
        return self.open_equation_editor(after_id, "", node_id=None)

    def type_picture_equation(self, node_id: int) -> bool:
        """Type this equation... on an imported equation picture: the editor on its
        caption (close to LaTeX, rarely quite it). Enter makes the picture an equation."""
        row = self.row(node_id)
        if row is None:
            return False
        return self.open_equation_editor(node_id, row.text, node_id=node_id, picture=True)

    def open_equation_editor(
        self, host_id: int, source: str, *, node_id: int | None, picture: bool = False
    ) -> bool:
        """Open the equation editor under row ``host_id`` on ``source``: changing equation
        ``node_id``, or a new one (None) to go after the row. The keyboard goes into its
        source box. False if not in edit mode or the row is not shown."""
        row = self.row(host_id)
        if row is None or not self._editing or self.editor_host is None:
            return False
        if host_id in self._hidden:
            self.set_collapsed_ids(self._collapsed - self._ancestors(host_id))
        self._release_editor()
        self._drop_equation_editor()
        editor = self._equation_editor
        if editor is None:
            editor = self._equation_editor = EquationEditor(self)
            editor.accepted.connect(self._equation_accepted)
            editor.cancelled.connect(self.cancel_equation_editor)
            editor.resized.connect(self._equation_resized)
            app = QApplication.instance()
            if isinstance(app, QApplication):
                app.focusChanged.connect(self._equation_focus_moved)
        self._select_only(row)
        self._set_current(row)
        size, colour = self._equation_look(row)
        editor.start(
            source,
            node_id=node_id,
            host_id=host_id,
            size=size,
            colour=colour,
            font_file=math_font_file(),
            picture=picture,
        )
        self._equation_row = row
        chip = row.panel
        if chip is not None:
            row.set_panel(None)
            chip.hide()
            chip.deleteLater()
        row.set_panel(editor)
        self._settle()
        row.place_panel()
        editor.focus_source()
        self._show_equation_editor()
        self._show_equation_editor_later()
        return True

    def _show_equation_editor_later(self) -> None:
        """Scroll to the editor again once the page has grown to hold it. A row inside a
        block sits in the block's own frame, which lays itself out only when the event loop
        comes round: before that there may be nothing to scroll to, and an editor under the
        last rows would open out of sight. Twice: the frame, then the page around it."""
        QTimer.singleShot(0, self._show_equation_editor)
        QTimer.singleShot(30, self._show_equation_editor)

    def _show_equation_editor(self) -> None:
        """Scroll so the equation editor shows whole, its row above it where there is
        room."""
        editor, row = self._equation_editor, self._equation_row
        if editor is None or row is None or not isValid(editor) or not editor.isVisible():
            return
        self._settle()
        row.place_panel()
        self.ensureWidgetVisible(row, 0, 48)
        self.ensureWidgetVisible(editor, 0, 24)

    def _equation_look(self, row: NodeRow) -> tuple[int, str]:
        """The preview's size and colour: the equation row's own, else the text's."""
        if isinstance(row, EquationRow):
            return row.text_font.pixelSize(), row.text_colour().name()
        return max(self._text_size, 8), QColor(current_tokens().text).name()

    def _restyle_equation_editor(self) -> None:
        editor, row = self._equation_editor, self._equation_row
        if editor is not None and row is not None:
            editor.set_look(*self._equation_look(row))

    def _equation_resized(self) -> None:
        row = self._equation_row
        if row is not None:
            row.updateGeometry()
            self._settle()
            row.place_panel()
            self._show_equation_editor_later()  # a new line stays in sight

    def _equation_accepted(self, source: str) -> None:
        editor, row, host = self._equation_editor, self._equation_row, self.editor_host
        if editor is None or row is None or host is None:
            return
        node_id, host_id, picture = editor.node_id, row.node_id, editor.picture
        self._drop_equation_editor()
        if source.strip() and host.equation_confirmed(node_id, host_id, source, picture=picture):
            return  # the host focused the equation
        self._focus_after_equation(host_id)

    def cancel_equation_editor(self) -> None:
        """Esc in the equation editor: close it with no change; the row keeps the focus."""
        row = self._equation_row
        self._drop_equation_editor()
        if row is not None:
            self._focus_after_equation(row.node_id)

    def _focus_after_equation(self, node_id: int) -> None:
        row = self.row(node_id)
        if row is not None and node_id not in self._hidden:
            self.focus_row(row)
        else:
            self.setFocus(Qt.FocusReason.OtherFocusReason)

    def _drop_equation_editor(self) -> None:
        """Take the equation editor out of its row (which a redraw may delete), closed."""
        editor, row = self._equation_editor, self._equation_row
        self._equation_row = None
        if editor is None:
            return
        if row is not None and isValid(row):
            row.set_panel(None)
            self._show_backlinks(row)
        editor.hide()
        editor.setParent(self)

    def _equation_focus_moved(self, old: QWidget | None, new: QWidget | None) -> None:
        """The focus went to another part of the note: the editor closes, no change. A
        pop-up (the symbol picker) or another window leaves it open."""
        editor = self._equation_editor
        if editor is None or self._equation_row is None or new is None:
            return
        if not isValid(editor) or not isValid(new):
            return
        if new is editor or editor.isAncestorOf(new):
            return
        if new is self or self.isAncestorOf(new):
            self._drop_equation_editor()

    # Changes since the last save

    @property
    def changed_ids(self) -> frozenset[int]:
        return self._changed

    def set_changed_ids(self, ids: frozenset[int]) -> None:
        """Mark the nodes that differ from the saved note (edit mode)."""
        if ids != self._changed:
            self._changed = ids
            if self._built:
                self._paint_changes()

    def marked_ids(self) -> set[int]:
        """The rows showing the changed mark: changed nodes in view, and collapsed nodes
        hiding one."""
        return set(self._marked)

    def _ids_to_mark(self) -> set[int]:
        marked: set[int] = set()
        for node_id in self._changed:
            shown: int | None = node_id
            while shown is not None and shown in self._hidden:
                shown = self._parent_id(shown)
            if shown is not None and shown in self._slots:
                marked.add(shown)
        return marked

    def _paint_changes(self) -> None:
        self._marked = self._ids_to_mark()
        for node_id, row in self._by_id.items():
            row.set_changed(node_id in self._marked)

    def first_changed(self) -> int | None:
        """The first changed node in reading order, if any."""
        self.ensure_built()
        return next((i for i in self._slots if i in self._changed), None)

    def reveal(self, node_id: int) -> bool:
        """Open the collapsed nodes above ``node_id`` and scroll its row into view, about
        a third of the way down. False if the note has no such node."""
        self.ensure_built()
        if node_id not in self._slots:
            return False
        if node_id in self._hidden:
            self.set_collapsed_ids(self._collapsed - self._ancestors(node_id))
        row = self.row(node_id)
        if row is None:
            return False
        self._bring(row, 0, max(self.viewport().height() // 3, 24))
        return True

    def _bring(self, row: NodeRow, down: int, margin: int) -> None:
        """Scroll so the place ``down`` px into ``row`` is in view, ``margin`` px from the
        edges. Again if rows were made around it: they may be taller than expected."""
        for _ in range(FILL_PASSES):
            made = len(self._by_id)
            self._settle()
            self.ensureVisible(0, self.row_y(row) + down, 0, margin)
            self._fill_view()
            if len(self._by_id) == made:
                return

    def _bring_row(self, row: NodeRow) -> None:
        """``ensureWidgetVisible`` for a row, however many rows are made around it."""
        for _ in range(FILL_PASSES):
            made = len(self._by_id)
            self.ensureWidgetVisible(row, 0, 48)
            self._fill_view()
            if len(self._by_id) == made:
                return

    def neighbour(self, node_id: int, step: int) -> NodeRow | None:
        """The row shown ``step`` places above (negative) or below the node's row."""
        at = self._shown_at.get(node_id)
        if at is None or not 0 <= at + step < len(self._shown):
            return None
        return self.row(self._shown[at + step])

    def _settle(self) -> None:
        """Lay the page out now, so positions are right before anything scrolls."""
        content, page = self._content, self._page_layout
        if content is None or page is None or self._arranging:
            return
        width = self.viewport().width()
        side = self._side_margin(width)
        margins = page.contentsMargins()
        if margins.left() != PAGE_MARGIN_X + side:
            page.setContentsMargins(
                PAGE_MARGIN_X + side, PAGE_MARGIN_Y, PAGE_MARGIN_X + 8 + side, PAGE_MARGIN_Y
            )
        card_width = max(width - 2 * PAGE_MARGIN_X - 8 - 2 * side, 100)
        if card_width != self._card_width:
            self._card_width = card_width
            self._forget_heights()
            with self._one_layout():  # which settles again
                self._measure_fillers()
            return
        for card in self._cards.values():  # those whose rows changed: at once, not later
            card.rows.activate()
        page.activate()
        content.resize(width, max(content.heightForWidth(width), self.viewport().height()))

    # Reading

    def rows(self) -> list[NodeRow]:
        """Every row, in reading order. It makes the ones not made yet, which takes seconds
        on a long note: the app asks for ``row`` or for ids instead."""
        self._make_rest()
        return [self._by_id[i] for i in self._slots]

    def row(self, node_id: int) -> NodeRow | None:
        """The row of a node, made now if it was not (task 9.10). None if it is not on the
        page. To ask only that, ``has`` and ``is_hidden`` make nothing."""
        self.ensure_built()
        if node_id not in self._by_id and node_id in self._slots:
            with self._still():
                self._make([node_id])
        return self._by_id.get(node_id)

    def has(self, node_id: int) -> bool:
        """Whether the node is on the page, made or not, shown or hidden."""
        self.ensure_built()
        return node_id in self._slots

    def holds(self, row: NodeRow | None) -> bool:
        """Whether ``row`` is a row of the page now."""
        return row is not None and self._by_id.get(row.node_id) is row

    def shown_ids(self) -> list[int]:
        """The rows shown (no collapsed node hides them), in reading order."""
        self.ensure_built()
        return list(self._shown)

    def made_ids(self) -> set[int]:
        """The rows that are widgets by now."""
        return set(self._by_id)

    def card(self, node_id: int) -> Card | None:
        if self.has(node_id) and node_id in self._members and node_id not in self._cards:
            self.row(node_id)
        return self._cards.get(node_id)

    def visible_rows(self) -> list[NodeRow]:
        """The rows no collapsed node hides, all made: see ``rows``, and ``shown_ids``."""
        self.ensure_built()
        if any(i not in self._by_id for i in self._shown):
            with self._still():
                self._make(self._shown)
        return [self._by_id[i] for i in self._shown]

    def is_hidden(self, node_id: int) -> bool:
        return node_id in self._hidden

    @property
    def collapsed(self) -> set[int]:
        return set(self._collapsed)

    @property
    def current_row(self) -> NodeRow | None:
        return self._current

    # Collapse

    def toggle(self, node_id: int) -> None:
        self.set_collapsed_ids(self._collapsed ^ {node_id}, animate=True)

    def collapse(self, node_id: int) -> None:
        self.set_collapsed_ids(self._collapsed | {node_id}, animate=True)

    def expand(self, node_id: int) -> None:
        self.set_collapsed_ids(self._collapsed - {node_id}, animate=True)

    def collapse_all(self) -> None:
        self.set_collapsed_ids(collapsible_ids(self.shown_forest))

    def expand_all(self) -> None:
        self.set_collapsed_ids(set())

    def set_collapsed_ids(self, ids: set[int], *, animate: bool = False) -> None:
        """Collapse exactly ``ids``. What search had opened to peek at a match stays open.
        ``animate``: one row folded or unfolded by the student slides (task 7.8)."""
        self._peek = set()
        self._apply_collapsed(ids, animate=animate)

    def _apply_collapsed(self, ids: set[int], *, animate: bool = False) -> None:
        self.ensure_built()
        ids = prune_collapsed(ids, self._forest) - {self._hoist}  # the hoisted node stays open
        if ids == self._collapsed:
            return
        self.text_select.cancel()
        anchor = self._anchor()
        changed = ids ^ self._collapsed
        fold = self._start_fold(changed) if animate else None
        with self._one_layout():
            was_hidden = self._hidden
            self._collapsed = ids
            self._find_shown()
            hidden = self._hidden
            for node_id in changed:
                row = self._by_id.get(node_id)
                if row is not None:
                    row.set_collapsed(node_id in ids, self._counts.get(node_id, 0))
            for node_id in hidden ^ was_hidden:
                row = self._by_id.get(node_id)
                if row is not None:
                    row.setVisible(node_id not in hidden)
                card = self._cards.get(node_id)
                if card is not None:
                    card.setVisible(node_id not in hidden)
            self._place_callouts()
            self._measure_fillers()
            self._paint_changes()
            self._paint_selection()  # a block's band follows the rows shown
        if anchor is not None and anchor[0] not in hidden:
            self.scroll_to(*anchor)  # what was at the top stays there
        self._fill_view()
        if fold is not None:
            self._play_fold(*fold)
        self.collapsed_changed.emit()

    def _page_height(self) -> int:
        """The page's laid-out height (not stretched to fill the view)."""
        content = self._content
        return content.heightForWidth(self.viewport().width()) if content is not None else 0

    def _bottom_in_view(self, row: NodeRow) -> int:
        return row.mapTo(self.viewport(), QPoint(0, row.height())).y()

    def _start_fold(self, changed: set[int]) -> tuple[NodeRow, motion.Slide, int, int] | None:
        """Before one row folds or unfolds: what its animation needs (task 7.8)."""
        if len(changed) != 1 or not motion.slides():
            return None
        row = self._by_id.get(next(iter(changed)))
        if row is None or not row.isVisible():
            return None
        row.turn_chevron_from(row.collapsed)
        slide = motion.Slide(self.viewport(), name="fold")
        return row, slide, self._bottom_in_view(row), self._page_height()

    def _play_fold(self, row: NodeRow, slide: motion.Slide, bottom: int, height: int) -> None:
        """After the fold: what it hid or showed slides closed or open below the row."""
        row.turn_chevron()
        if isValid(row) and row.isVisible() and self._bottom_in_view(row) == bottom:
            slide.play(bottom, self._page_height() - height)

    # Search matches

    @property
    def matches(self) -> list[Match]:
        return list(self._matches)

    @property
    def current_match(self) -> int | None:
        return self._current_match

    def set_matches(self, matches: Sequence[Match], current: int | None = None) -> None:
        """Highlight ``matches``, with ``matches[current]`` as the current one. They are
        cleared by an empty list, and by ``set_note``."""
        self._matches = list(matches)
        self._current_match = (
            current if current is not None and 0 <= current < len(matches) else None
        )
        if self._built:
            self._paint_matches()

    def _read_matches(self) -> None:
        """Sort the matches out by row."""
        self._match_spans, self._match_at = {}, {}
        for index, match in enumerate(self._matches):
            here = self._match_spans.setdefault(match.node_id, [])
            if index == self._current_match:
                self._match_at[match.node_id] = len(here)
            here.append((match.start, match.length))

    def _paint_row_matches(self, row: NodeRow) -> None:
        node_id = row.node_id
        row.set_highlights(self._match_spans.get(node_id, ()), self._match_at.get(node_id))

    def _paint_matches(self) -> None:
        self._read_matches()
        for row in self._by_id.values():
            self._paint_row_matches(row)
        self._paint_editor_matches()

    def _paint_editor_matches(self) -> None:
        editor, row = self._editor, self._editor_row
        if editor is not None and row is not None:
            editor.set_highlights(row.highlights, row.current_highlight)

    @property
    def peek(self) -> set[int]:
        """Nodes search opened to show the current match, to close when it moves on."""
        return set(self._peek)

    def keep_peek(self) -> None:
        """Leave what search opened open, as if the student had: the search ended."""
        self._peek = set()

    def _parent_id(self, node_id: int) -> int | None:
        """The node above ``node_id`` on the page, or None (it is at the top, or not here)."""
        slot = self._slots.get(node_id)
        return slot.parent_id if slot is not None else None

    def _ancestors(self, node_id: int) -> set[int]:
        above: set[int] = set()
        parent = self._parent_id(node_id)
        while parent is not None:
            above.add(parent)
            parent = self._parent_id(parent)
        return above

    def _peek_at(self, node_id: int) -> None:
        """Open every collapsed node above ``node_id``, so its row shows (its own text
        shows either way), and close what the last peek opened that this one does not
        need."""
        above = self._ancestors(node_id)
        target = (self._collapsed | (self._peek - above)) - above
        self._peek = (self._peek & above) | (above & self._collapsed)
        if prune_collapsed(target, self._forest) != self._collapsed:
            self._apply_collapsed(target)

    def show_match(self, index: int) -> bool:
        """Make ``matches[index]`` the current one, open what hides it and scroll it into
        view, about a third of the way down if it was out of sight. False if there is no
        such match."""
        self.ensure_built()
        if not 0 <= index < len(self._matches):
            return False
        match = self._matches[index]
        if match.node_id not in self._slots:
            return False
        self._current_match = index
        self._paint_matches()
        self._peek_at(match.node_id)
        row = self.row(match.node_id)
        if row is None:
            return False
        self._settle()
        rect = row.span_rect(row.text_place(match.start), match.length)
        down = round(rect.center().y()) if not rect.isNull() else 0
        self._bring(row, down, max(self.viewport().height() // 3, 24))
        return True

    # Study mode (task 6.17)

    @property
    def study(self) -> StudySession | None:
        return self._study

    @property
    def blank_editor(self) -> BlankEditor:
        return self._blank_editor

    def set_study(self, session: StudySession | None) -> None:
        """Study mode on with ``session`` (what happened to each blank), or off (None)."""
        self._release_blank()
        self.text_select.cancel()
        turned = (self._study is None) != (session is None)
        self._study = session
        if self._built:
            self._paint_study()
            if turned and self._backlinks:
                self._forget_heights()
                for row in self._by_id.values():
                    self._show_backlinks(row)
        self.study_changed.emit()

    def repaint_study(self) -> None:
        """Draw every blank again, after the session changed (Reset, Reveal all)."""
        self._release_blank()
        if self._built:
            self._paint_study()
        self.study_changed.emit()

    def study_keys(self) -> list[BlankKey]:
        """Every blank of the whole note, in reading order. Found once per tree shown
        (task 7.18: the reader asks several times as a note opens), except in edit mode,
        where typing changes the nodes in place."""
        if self._editing:
            return note_blanks(self._forest)
        if self._blank_keys is None:
            self._blank_keys = note_blanks(self._forest)
        return list(self._blank_keys)

    def _row_blanks(self, node_id: int) -> list[Blank]:
        """The blanks to type in of a row, made or not."""
        node = self._slots[node_id].item.node
        if node.type in (NodeType.TABLE, NodeType.IMAGE, NodeType.EQUATION) or not node.marks:
            return []
        return blanks(node.content, node.marks)

    def equation_study_keys(self) -> list[BlankKey]:
        """Study mode: every hidden equation (task 7.24), for Reveal all. Not typed into,
        so not in ``study_keys`` (or the count)."""
        return equation_blanks(self._forest)

    def _paint_row_study(self, row: NodeRow) -> None:
        session = self._study
        if isinstance(row, EquationRow):
            covered = session is not None and session.state((row.node_id, 0)).covered
            row.set_covered(covered and bool(blanks(row.text, row.marks)))
            return
        spans = self._row_blanks(row.node_id) if session is not None else []
        if session is None or not spans:
            row.set_study(None)
            return
        states = [session.state((row.node_id, b.start)) for b in spans]
        row.set_study(display(row.text, spans, states, answer_length=session.answer_length))

    def _paint_study(self) -> None:
        with self._still():
            for row in self._by_id.values():
                self._paint_row_study(row)
        self._fill_view()

    def _release_blank(self) -> None:
        self._blank_editor.finish(self)

    def _shown_blanks(self) -> list[tuple[int, BlankKey]]:
        """The blanks in rows shown, in reading order: (index in the row, key)."""
        return [
            (index, (node_id, blank.start))
            for node_id in self._shown
            for index, blank in enumerate(self._row_blanks(node_id))
        ]

    def _covered(self, key: BlankKey) -> bool:
        return self._study is not None and self._study.state(key).covered

    def focus_blank(self, key: BlankKey) -> bool:
        """Put the blank editor over covered blank ``key`` and the keyboard in it. False if
        it is not a covered blank shown."""
        session = self._study
        if session is None or not self._covered(key) or key[0] not in self._shown_at:
            return False
        starts = [blank.start for blank in self._row_blanks(key[0])]
        row = self.row(key[0]) if key[1] in starts else None
        if row is None:
            return False
        self._set_current(row)
        self._bring_row(row)
        self._blank_editor.start(row, starts.index(key[1]), key, session.state(key).typed)
        return True

    def _covered_after(self, key: BlankKey, *, forward: bool) -> BlankKey | None:
        keys = [k for _, k in self._shown_blanks()]
        if key not in keys:
            return None
        at = keys.index(key)
        later = keys[at + 1 :] if forward else list(reversed(keys[:at]))
        return next((k for k in later if self._covered(k)), None)

    def _covered_from_row(self, row: NodeRow, *, forward: bool) -> BlankKey | None:
        """Tab from a row: the first covered blank in it or after it (Shift+Tab: the last
        before it)."""
        at = self._shown_at.get(row.node_id)
        if at is None:
            return None
        for node_id in self._shown[at:] if forward else reversed(self._shown[:at]):
            keys = [(node_id, b.start) for b in self._row_blanks(node_id)]
            for key in keys if forward else reversed(keys):
                if self._covered(key):
                    return key
        return None

    def first_covered_blank(self) -> BlankKey | None:
        """The first covered blank from the row in use (or the top of the page in view)."""
        row = self._current
        if row is None or not self.holds(row) or row.node_id in self._hidden:
            row = self.row_at_top()
        return self._covered_from_row(row, forward=True) if row is not None else None

    def _answered(self, key: BlankKey, *, move: bool) -> None:
        """A blank was checked (``move``: on to the next covered one) or revealed."""
        row = self._by_id.get(key[0])
        self._release_blank()
        if row is not None:
            self._paint_row_study(row)
            self._settle()
        self.study_changed.emit()
        following = self._covered_after(key, forward=True) if move else None
        if following is not None and self.focus_blank(following):
            return
        if row is not None:
            self.focus_row(row)

    # BlankHost

    def blank_typed(self, key: BlankKey, text: str) -> None:
        """The block grows (or shrinks) with what is typed, so all of it shows."""
        row = self._by_id.get(key[0])
        if self._study is None or row is None:
            return
        self._study.type(key, text)
        self._paint_row_study(row)  # the editor follows the block (``NodeRow.place_blank``)

    def blank_checked(self, key: BlankKey, text: str) -> None:
        """Enter in a blank: right or wrong, then on to the next covered blank. Enter with
        nothing typed only reveals the answer."""
        session, row = self._study, self._by_id.get(key[0])
        if session is None or row is None:
            return
        answer = row.text[
            key[1] : next(b.end for b in self._row_blanks(key[0]) if b.start == key[1])
        ]
        if text.strip():
            session.check(key, text, answer)
        else:
            session.reveal(key)
        self._answered(key, move=True)

    def blank_revealed(self, key: BlankKey) -> None:
        if self._study is not None:
            self._study.reveal(key)
            self._answered(key, move=False)

    def blank_tab(self, key: BlankKey, *, forward: bool) -> bool:
        """Tab or Shift+Tab in a blank: to the next or previous covered blank shown. At
        either end the editor stays where it is."""
        target = self._covered_after(key, forward=forward)
        return target is not None and self.focus_blank(target)

    def blank_peeked(self, row: NodeRow, focus_before: QWidget | None) -> None:
        """Peeking moves no focus: back into the blank being typed, or to the row or
        widget that had it (else it stays on the row pressed)."""
        key = self._blank_editor.key
        if focus_before is self._blank_editor and key is not None:
            self.focus_blank(key)
        elif focus_before is not None and focus_before.isVisible():
            focus_before.setFocus(Qt.FocusReason.OtherFocusReason)

    def blank_clicked(self, row: NodeRow, blank: int) -> None:
        spans = self._row_blanks(row.node_id)
        if 0 <= blank < len(spans):
            self.focus_blank((row.node_id, spans[blank].start))

    def focusNextPrevChild(self, next: bool) -> bool:
        """Study mode: Tab from a row goes to the next covered blank (Shift+Tab, the one
        before), if there is one. With text selected, Tab goes to the icon at its end (task
        9.28). Otherwise as usual."""
        if next and self.text_select.active and self.tab_to_selection():
            return True
        if self._study is not None:
            focus = QApplication.focusWidget()
            if isinstance(focus, NodeRow) and self.holds(focus):
                target = self._covered_from_row(focus, forward=next)
                if target is not None and self.focus_blank(target):
                    return True
        return super().focusNextPrevChild(next)

    # RowHost

    def open_page(self, node_id: int) -> None:
        self.page_requested.emit(node_id)

    def pages_open(self) -> bool:
        return self._pages_open

    def _step_from(self, row: NodeRow, step: int) -> NodeRow | None:
        """The row ``step`` places from ``row`` among those shown, or the first or last."""
        at = self._shown_at.get(row.node_id)
        if at is None:
            return None
        return self.row(self._shown[min(max(at + step, 0), len(self._shown) - 1)])

    def move_focus(self, row: NodeRow, step: int) -> None:
        target = self._step_from(row, step)
        if target is not None:
            self._select_only(target)
            self.focus_row(target)

    def focus_parent(self, row: NodeRow) -> None:
        parent_id = self._parent_id(row.node_id)
        parent = self.row(parent_id) if parent_id is not None else None
        if parent is not None:
            self._select_only(parent)
            self.focus_row(parent)

    def focus_first_child(self, row: NodeRow) -> None:
        if row.item.children:
            child = self.row(row.item.children[0].node.id)
            if child is not None:
                self._select_only(child)
                self.focus_row(child)

    def last_focused_row(self) -> NodeRow | None:
        """The row that last had the keyboard focus, if it is still on the page and not
        hidden, else None. Unlike ``current_row`` (edit mode), it is kept while reading
        too, and after the focus went elsewhere (the PDF pane)."""
        node_id = self._last_focused
        if node_id is None or node_id in self._hidden:
            return None
        return self.row(node_id)

    def _set_current(self, row: NodeRow | None) -> None:
        if row is not self._current:
            self._current = row
            self.current_changed.emit()
        if row is not None and not self._selecting and row.node_id not in self._selection:
            self._select_only(row)

    def _select_only(self, row: NodeRow) -> None:
        only = Selection()
        only.click(row.node_id)
        self._set_selection(only)

    # Selection

    @property
    def selected_ids(self) -> tuple[int, ...]:
        """The selected nodes, in reading order."""
        if not self._selection.ids:
            return ()
        return tuple(i for i in self._slots if i in self._selection)

    @property
    def selection(self) -> Selection:
        return self._selection

    def _set_selection(self, selection: Selection) -> None:
        changed = selection.ids != self._selection.ids
        self._selection = selection
        self._paint_selection()
        if changed:
            self.selection_changed.emit()

    @property
    def select_blocks(self) -> bool:
        return self._select_blocks

    def set_symbol_names(self, on: bool) -> None:
        """Typed LaTeX names (\\sigma) become symbols (on), or stay as typed (task 7.22)."""
        self._symbol_names = on
        for editor in (self._text_editor, self._cell_editor):
            if editor is not None:
                editor.symbol_names = on

    def set_select_blocks(self, on: bool) -> None:
        """Tint a selected node's (edit mode) or frame a focused node's (reading) whole
        block (on), or its own row alone (off)."""
        if on != self._select_blocks:
            self._select_blocks = on
            self._paint_selection()

    def _band_roots(self) -> Collection[int]:
        """Block mode: the rows whose block shares their tint (selected, in edit mode) or
        their frame (focused, reading)."""
        if not self._select_blocks:
            return ()
        if self._editing:
            return self._selection.ids
        slot = self._slots.get(self._framed) if self._framed is not None else None
        # A chapter or heading has its text in many boxes: each got a frame of its own, over the
        # whole page (task 9.17). Its own row says where the keyboard is.
        if slot is None or slot.item.node.type in (NodeType.CHAPTER, NodeType.HEADING):
            return ()
        return (slot.item.node.id,)

    def _band_root(self, node_id: int) -> int | None:
        """The outermost row whose band ``node_id`` is in, or None."""
        roots = self._band_roots()
        if not roots:
            return None
        root: int | None = None
        walk: int | None = node_id
        while walk is not None:
            if walk in roots and walk in self._slots:
                root = walk
            walk = self._parent_id(walk)
        return root

    def _paint_row_selection(self, row: NodeRow) -> None:
        """Whether the row is selected, and its part of its block's band: it joins the row
        shown above or below if that one is in the same block and the same card (a gap
        between cards breaks it)."""
        node_id = row.node_id
        row.set_selected(node_id in self._selection)
        at = self._shown_at.get(node_id)
        root = self._band_root(node_id) if at is not None else None
        if at is None or root is None:
            row.set_band(None)
            return
        card = self._slots[node_id].card

        def joins(other: int) -> bool:
            return self._slots[other].card == card and self._band_root(other) == root

        above = at > 0 and joins(self._shown[at - 1])
        below = at + 1 < len(self._shown) and joins(self._shown[at + 1])
        row.set_band(self._by_id[root], top=not above, bottom=not below)

    def _paint_selection(self) -> None:
        if self._built and self._band_roots():
            missing = {
                root
                for i in self._by_id
                if (root := self._band_root(i)) is not None and root not in self._by_id
            }
            if missing:
                with self._still():
                    self._make(missing)
        for row in self._by_id.values():
            self._paint_row_selection(row)

    def focus_changed(self, row: NodeRow) -> None:
        """RowHost: when reading, the focused row is framed with its block."""
        if row.hasFocus():
            self._framed = row.node_id
            self._last_focused = row.node_id
            self._watch_screen_reader()  # it may have been started since
        elif self._framed == row.node_id:
            self._framed = None
        if not self._editing and self._select_blocks:
            self._paint_selection()

    def _change_selection(self, change: Callable[[Selection], None]) -> None:
        new = Selection()
        new.restore(self._selection.ids, self._selection.anchor)
        change(new)
        self._set_selection(new)

    def select_row(self, row: NodeRow, mode: SelectMode) -> None:
        """RowHost: Ctrl/Cmd+click adds or removes the row, Shift+click selects the rows
        shown from the anchor to it. The row takes the focus; nothing is edited."""
        if not self._editing:
            return
        self._release_editor()
        if mode is SelectMode.TOGGLE:
            self._change_selection(lambda s: s.toggle(row.node_id))
        else:
            self._change_selection(lambda s: s.extend(self._shown, row.node_id))
        self._focus_keeping_selection(row)

    def extend_focus(self, row: NodeRow, step: int) -> None:
        """RowHost: Shift+Up/Down moves to the next row shown and selects the range."""
        target = self._step_from(row, step)
        if target is None:
            return
        if self._selection.anchor is None:
            self._change_selection(lambda s: s.click(row.node_id))
        self.select_row(target, SelectMode.RANGE)

    def clear_selection(self) -> None:
        self._set_selection(Selection())

    def select_nodes(self, ids: Collection[int]) -> bool:
        """Edit mode: select the rows ``ids`` and focus the first (pasted rows, task 6.5),
        opening a collapsed parent so it shows. False if none of them is on the page."""
        wanted = set(ids)
        found = [i for i in self._slots if i in wanted]
        if not self._editing or not found:
            return False
        self.reveal(found[0])
        chosen = Selection()
        chosen.restore(found, found[0])
        self._set_selection(chosen)
        first = self.row(found[0])
        if first is not None:
            self._focus_keeping_selection(first)
        return True

    def escape_row(self, row: NodeRow) -> bool:
        """RowHost: Escape on a row. The first clears the selection and keeps the focus
        (and its ring) on the row. With nothing selected and ``escape_leaves_rows`` on,
        the next takes the focus off the rows, onto the page. False if none of these."""
        if self._selection.ids:
            self.clear_selection()
            return True
        if self.step_out():
            return True
        if not self.escape_leaves_rows:
            return False
        self._left_row = row
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """In edit mode, Up or Down on the page (after Escape left the rows) goes back to
        the row left, or the first one in view."""
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        escape = not mods and event.key() == Qt.Key.Key_Escape
        if escape and (self.text_select.cancel() or self.stop_marking() or self.step_out()):
            event.accept()  # reading, or the page itself in edit mode: out one level
            return
        if self._editing and not mods and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            row = self._left_row if self.holds(self._left_row) else self._current
            if row is None or row.node_id in self._hidden or not self.holds(row):
                row = self.row_at_top()
            if row is not None:
                self._left_row = None
                self.focus_row(row)
                event.accept()
                return
        super().keyPressEvent(event)

    def _focus_keeping_selection(self, row: NodeRow) -> None:
        self._selecting = True
        try:
            self.focus_row(row)
        finally:
            self._selecting = False

    def focus_row(self, row: NodeRow) -> None:
        """Focus the row; unless it is selected already, it is now the selection."""
        self._set_current(row)
        row.setFocus(Qt.FocusReason.OtherFocusReason)
        self._bring_row(row)

    def focus_in_view(self, node_id: int | None = None) -> None:
        """Focus the row of ``node_id``, which was in view before the page was drawn again: it
        is brought back if that pushed it out. Without one, the first row in view, else the
        page itself, and the page does not scroll. The row is not selected: the student did not
        pick it, so Delete must not hit it (task 9.27)."""
        shown = node_id is not None and node_id in self._slots and node_id not in self._hidden
        row = self.row(node_id) if shown and node_id is not None else None
        if row is None:
            row = self._first_in_view()
        elif not self._in_view(row):
            self._bring_row(row)
        if row is None:
            self.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        was, self._selecting = self._selecting, True
        try:
            self._set_current(row)
            row.setFocus(Qt.FocusReason.OtherFocusReason)
        finally:
            self._selecting = was

    def focusInEvent(self, event: QFocusEvent) -> None:
        """Tab into the page focuses the row last used, or the first one in view. Focus
        given by the app (opening a note) stays on the page: arrow keys scroll it."""
        super().focusInEvent(event)
        if event.reason() not in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            return
        row = self._current
        if row is None or row.node_id in self._hidden:
            row = self.row_at_top()
        if row is not None:
            self.focus_row(row)

    # Text selected while reading (task 9.28)

    def edit_wanted(self) -> None:
        self.edit_wanted_here.emit()

    def press_text(self, pos: QPointF) -> None:
        self.text_select.press(pos)

    def move_text(self, pos: QPointF, buttons: Qt.MouseButton) -> bool:
        return self.text_select.move(pos, buttons)

    def release_text(self) -> bool:
        return self.text_select.release()

    def text_cursor(self, on_text: bool) -> QCursor | None:
        return self.text_select.cursor(on_text)

    def text_selected(self) -> bool:
        return self.text_select.active

    def mousePressEvent(self, event: QMouseEvent) -> None:
        """Beside the rows: a drag from here selects text too."""
        if event.button() == Qt.MouseButton.LeftButton and self.text_select.possible():
            self.text_select.press(event.globalPosition())
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not self.text_select.move(event.globalPosition(), event.buttons()):
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton or not self.text_select.release():
            super().mouseReleaseEvent(event)

    @property
    def shown_places(self) -> Mapping[int, int]:
        """Each row shown, by node id: its place down the page."""
        return self._shown_at

    def shown_between(self, first: int, last: int) -> list[int]:
        """The rows shown from ``first`` to ``last``, both included."""
        return self._shown[self._shown_at[first] : self._shown_at[last] + 1]

    def shown_node(self, node_id: int) -> Node | None:
        """The node of a row of the page, made or not."""
        slot = self._slots.get(node_id)
        return slot.item.node if slot is not None else None

    def made_row(self, node_id: int) -> NodeRow | None:
        """The row if it is a widget by now. ``row`` makes it."""
        return self._by_id.get(node_id)

    def row_nearest(self, y: int) -> NodeRow | None:
        """The row shown at ``y`` in the view, else the nearest one above or below it."""
        self._fill_view()  # so that the rows in view are made
        rows = self._made_shown()
        if not rows:
            return None
        y += self.verticalScrollBar().value()
        at = bisect.bisect_right(rows, y, key=lambda row: self.row_y(row) + row.height())
        if at == len(rows):
            return rows[-1]
        if at and y - (self.row_y(rows[at - 1]) + rows[at - 1].height()) < self.row_y(rows[at]) - y:
            return rows[at - 1]
        return rows[at]

    def focus_last_row(self) -> None:
        """The keyboard back to the row that had it, or to the page. Nothing scrolls."""
        at = self._last_focused
        row = self._by_id.get(at) if at is not None and at not in self._hidden else None
        (row if row is not None else self).setFocus(Qt.FocusReason.OtherFocusReason)

    def repaint_frame(self) -> None:
        """The focus frame comes or goes with a text selection."""
        for row in self._by_id.values():
            if row.band is not None or row.hasFocus():
                row.update()

    def update_nodes(self, nodes: Iterable[Node]) -> None:
        """Reading: show the new formatting of ``nodes``, whose text and places in the tree are
        as they were. Only their rows are drawn again, and nothing in view moves."""
        changed = {node.id: node for node in nodes}
        self._blank_keys = None
        with self._still():
            for root in self._forest if changed.keys() - self._slots.keys() else ():
                for item in root.walk():  # outside the hoisted branch
                    item.node = changed.get(item.node.id, item.node)
            for node_id, node in changed.items():
                row, slot = self._by_id.get(node_id), self._slots.get(node_id)
                self._heights.pop(node_id, None)
                if row is not None:
                    row.set_node(node)
                elif slot is not None:
                    slot.item.node = node

    # Dragging (tasks 4.5 and 6.7)

    @property
    def dragging(self) -> bool:
        return self._drag_source is not None

    @property
    def drag_ids(self) -> tuple[int, ...]:
        """The nodes being dragged, in reading order."""
        return self._drag_ids

    @property
    def drop_target(self) -> DropTarget | None:
        """Where letting go now would drop, or None (no place under the pointer)."""
        return self._drop

    @property
    def drop_indicator(self) -> DropIndicator:
        return self._indicator

    @property
    def drag_ghost(self) -> DragGhost:
        return self._ghost

    @property
    def parent_mark(self) -> ParentMark:
        """The tint on the row a drop would go under."""
        return self._parent_mark

    @property
    def drop_gap(self) -> QWidget | None:
        """The space opened where the dragged rows would land (None: no gap open)."""
        return self._spacer

    def grab_row(self, row: NodeRow) -> None:
        """RowHost: the handle was pressed. Text editing stops; a row not in the selection
        becomes the selection, and a selected row keeps the whole selection to drag."""
        if not self._editing:
            return
        self._release_editor()
        self.focus_row(row)

    def drag_row(self, row: NodeRow, pos: QPointF) -> None:
        """RowHost: the first call starts the drag, carrying the selection if the row is
        in it, else the row alone."""
        if self._drag_source is None:
            if not self._editing or self.drop_host is None or not self.holds(row):
                row.end_drag()
                return
            self._drag_source = row
            selected = row.node_id in self._selection
            self._drag_ids = self.selected_ids if selected else (row.node_id,)
            dragged = set(self._drag_ids)
            self._moving = {i for i in self._slots if i in dragged or self._ancestors(i) & dragged}
            viewport = self.viewport()
            point = viewport.mapFromGlobal(pos.toPoint())
            origin = row.mapTo(viewport, QPoint(0, 0))
            self._grab_offset = point - origin
            self._grab_x = point.x()
            self._grab_depth = self.drop_host.depth_of(row.node_id)
            self._ghost.start(row, len(self._drag_ids))
            self._drag_timer.start()
        elif row is not self._drag_source:
            return
        self._drag_pos = pos.toPoint()
        self._update_drop()

    def drop_row(self, row: NodeRow, pos: QPointF) -> None:
        """RowHost: let go. An allowed drop moves the nodes, as one undo step; anything
        else changes nothing."""
        if row is not self._drag_source:
            return
        self._drag_pos = pos.toPoint()
        self._update_drop()
        drop, ids, host = self._drop, self._drag_ids, self.drop_host
        ghost = self._ghost.geometry() if self._ghost.isVisible() else None
        self._end_drag()
        if drop is None or not drop.allowed or host is None:
            return
        moved = host.drop(ids, drop.node_id, drop.place)
        if moved and ghost is not None and ids:
            self._settle_drop(ids[0], ghost.topLeft())

    def _settle_drop(self, node_id: int, start: QPoint) -> None:
        """The dropped row glides from where the ghost was let go into its place (Full
        only, task 7.8). The row is there from the start; only a picture of it moves."""
        row = self._by_id.get(node_id)
        if row is None or node_id in self._hidden or not row.isVisible():
            return
        end = row.mapTo(self.viewport(), QPoint(0, 0))
        if not self.viewport().rect().intersects(QRect(end, row.size())):
            return
        motion.settle(self.viewport(), row, start, end)

    def cancel_drag(self) -> bool:
        """RowHost: Escape stops the drag with no change."""
        if self._drag_source is None:
            return False
        self._end_drag()
        return True

    def _end_drag(self) -> None:
        source = self._drag_source
        self._drag_source, self._drag_ids, self._drop = None, (), None
        self._moving = set()
        self._drag_timer.stop()
        self._indicator.hide()
        self._parent_mark.clear()
        self._ghost.hide()
        self._open_gap(None)
        if source is not None:
            source.end_drag()

    def _update_drop(self) -> None:
        source, host = self._drag_source, self.drop_host
        if source is None:
            return
        viewport = self.viewport()
        point = viewport.mapFromGlobal(self._drag_pos)
        self._ghost.follow(point - self._grab_offset)
        gap = self._gap_at(point) if 0 <= point.x() < viewport.width() else None
        if gap != self._gap:
            self._open_gap(gap)
        self._drop, left = None, 0
        if gap is not None and host is not None:
            levels = host.drop_levels(*gap, self._hoist)
            lefts = self._level_lefts(levels)
            if lefts:
                # Each indent step sideways from where the drag started is one level,
                # from the grabbed node's own.
                aim = self._grab_depth + (point.x() - self._grab_x) / INDENT_STEP
                level, left = min(lefts, key=lambda pair: abs(pair[0].depth - aim))
                allowed = host.can_drop(self._drag_ids, level.target_id, level.place)
                self._drop = DropTarget(level.target_id, level.place, allowed, level.depth)
        self._show_drop(left)
        source.set_drag_cursor(self._drop is not None and self._drop.allowed)

    def _spacer_span(self) -> tuple[int, int] | None:
        """The open gap's top and bottom in viewport coordinates."""
        spacer = self._spacer
        if spacer is None or not spacer.isVisible():
            return None
        top = spacer.mapTo(self.viewport(), QPoint(0, 0)).y()
        return top, top + spacer.height()

    def _gap_at(self, point: QPoint) -> tuple[int | None, int | None] | None:
        """The rows above and below the gap a drop at ``point`` (viewport coordinates)
        goes into: the top half of a row is the gap above it, the bottom half the gap
        below, so there is no dead zone. Dragged rows are skipped. Positions are taken
        as if no gap were open, so opening it never moves the place under the pointer;
        over the open gap the place stays."""
        viewport = self.viewport()
        span = self._spacer_span()
        y = min(max(point.y(), 0), viewport.height() - 1)
        shift = 0
        if span is not None:
            if span[0] <= y < span[1]:
                return self._gap
            shift = span[1] - span[0]
            if y >= span[1]:
                y -= shift
        self._fill_view()  # the rows in view are all made: the pointer is over one of them
        rows = self._made_shown()
        if not rows:
            return None
        index = self._shown_at[rows[-1].node_id] + 1
        for row in rows:
            top = row.mapTo(viewport, QPoint(0, 0)).y()
            if span is not None and top >= span[0]:
                top -= shift
            if y < top + row.height() / 2:
                index = self._shown_at[row.node_id]
                break
        moving, shown = self._moving, self._shown
        above = next((i for i in reversed(shown[:index]) if i not in moving), None)
        below = next((i for i in shown[index:] if i not in moving), None)
        if above is None and below is None:
            return None
        return above, below

    def _between(self, gap: tuple[int | None, int | None]) -> list[int]:
        """The rows shown strictly between the gap's two rows (dragged rows only)."""
        above, below = gap
        start = self._shown_at[above] + 1 if above in self._shown_at else 0
        end = self._shown_at[below] if below in self._shown_at else len(self._shown)
        return self._shown[start:end]

    def _open_gap(self, gap: tuple[int | None, int | None] | None) -> None:
        """Move the open space to ``gap`` (None: close it). No space opens where the
        dragged rows already are: they show the place themselves. On Full the rows slide
        apart to open it, and together where it was (task 7.8); closing it at the end of
        a drag is instant."""
        motion.finish(self, "gap")
        self._gap = gap
        old, self._spacer = self._spacer, None
        if old is not None and not isValid(old):
            old = None
        slide = gap is not None and old is not None and motion.slides()
        if old is not None and not slide:
            _remove_spacer(old)
            old = None
        source = self._drag_source
        if gap is not None and source is not None and not self._between(gap):
            above, below = gap
            anchor: QWidget
            if below is not None:
                row, after = self.row(below), False
                assert row is not None
                card = row.parentWidget()
                anchor = card if isinstance(card, Card) and self._is_card_title(row) else row
            else:
                assert above is not None
                row, after = self.row(above), True
                assert row is not None
                card = row.parentWidget()
                anchor = card if isinstance(card, Card) else row
            parent = anchor.parentWidget()
            layout = parent.layout() if parent is not None else None
            if isinstance(layout, QVBoxLayout) and parent is not None:
                spacer = QWidget(parent)
                spacer.setObjectName("dropGap")
                spacer.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                spacer.setFixedHeight(min(source.height(), GAP_MAX))
                layout.insertWidget(layout.indexOf(anchor) + int(after), spacer)
                spacer.show()  # a layout shows a new child only later
                self._spacer = spacer
        new = self._spacer
        if new is not None and motion.slides():
            self._slide_gap(old, new)
        elif old is not None:
            self._slide_gap(old, None)
        if old is not None or new is not None:
            self._settle()

    def _slide_gap(self, old: QWidget | None, new: QWidget | None) -> None:
        """The old gap closes as the new one opens (Full only)."""
        old_height = old.height() if old is not None else 0
        new_height = new.height() if new is not None else 0
        if new is not None:
            new.setFixedHeight(0)

        def step(t: float) -> None:
            if old is not None and isValid(old):
                old.setFixedHeight(round(old_height * (1 - t)))
            if new is not None and isValid(new):
                new.setFixedHeight(round(new_height * t))
            self._settle()

        def done() -> None:
            if old is not None and isValid(old):
                _remove_spacer(old)
                self._settle()

        motion.tween(self, motion.SHORT_MS, step, done, key="gap", name="drag gap")

    def _level_lefts(self, levels: list[DropLevel]) -> list[tuple[DropLevel, int]]:
        """Each level with the x (viewport) its line starts at: where the outline of a row
        at that level starts, so the line shows where the row will land. In a card a
        block's own lines line up with its title, so a new block beside it would start at
        the same x as a line inside it: then the shallower level starts half an indent
        step further left, out of the card, and every level's line is told apart."""
        viewport = self.viewport()
        pairs: list[tuple[DropLevel, int]] = []
        for level in reversed(levels):  # deepest first
            row = self.row(level.target_id)
            if row is None:
                continue
            left = row.mapTo(viewport, QPoint(0, 0)).x() + round(row.outline_rect().left())
            box = row.callout
            if level.place is DropPlace.INSIDE:
                # A line's children are a step further in, also when it opens a card.
                if not self._is_card_title(row) or row.kind is RowKind.LINE:
                    left += INDENT_STEP
            elif box is not None and box.root_id == row.node_id:
                # Beside the callout: out of its box.
                left -= CALLOUT_SPACE + (CALLOUT_INSET if box.left is not None else 0)
            if pairs:
                left = min(left, pairs[-1][1] - INDENT_STEP // 2)
            pairs.append((level, left))
        return pairs[::-1]

    def _mark_parent(self, drop: DropTarget) -> None:
        """Tint the row the drop goes under: the target itself for a child, else the
        target's parent; nothing at the top level."""
        if drop.place is DropPlace.INSIDE:
            parent_id: int | None = drop.node_id
        else:
            parent_id = self._parent_id(drop.node_id)
        row = self.row(parent_id) if parent_id is not None else None
        if parent_id is None or row is None or not row.isVisible():
            self._parent_mark.clear()
            return
        origin = row.mapTo(self.viewport(), QPoint(0, 0))
        self._parent_mark.mark(parent_id, row.outline_rect().translated(QPointF(origin)).toRect())
        self._indicator.raise_()

    def _is_card_title(self, row: NodeRow) -> bool:
        return self._slots[row.node_id].card == row.node_id

    def _show_drop(self, left: int) -> None:
        drop, indicator, gap = self._drop, self._indicator, self._gap
        if drop is None or not drop.allowed or gap is None:
            indicator.hide()
            self._parent_mark.clear()
            return
        self._mark_parent(drop)
        viewport = self.viewport()
        span = self._spacer_span()
        if span is not None:
            y = (span[0] + span[1]) // 2
        else:
            between = self._between(gap)
            above, below = gap
            first = between[0] if between else below
            place = first if first is not None else above
            row = self.row(place) if place is not None else None
            assert row is not None
            down = 0 if first is not None else row.height()
            y = row.mapTo(viewport, QPoint(0, down)).y()
        row = self.row(drop.node_id)
        assert row is not None
        origin = row.mapTo(viewport, QPoint(0, 0))
        right = origin.x() + round(row.outline_rect().right())
        indicator.show_line(left, max(right, left + 40), y)

    @Slot()
    def _drag_scroll(self) -> None:
        if self._drag_source is None:
            return
        self.scroll_for_drag(self._drag_pos)  # the drop target follows in _on_scrolled

    def scroll_for_drag(self, pos: QPoint) -> None:
        """One step of scrolling if ``pos`` (global) is near the top or bottom edge."""
        y = self.viewport().mapFromGlobal(pos).y()
        step = drag_scroll_step(y, self.viewport().height())
        if step:
            bar = self.verticalScrollBar()
            bar.setValue(bar.value() + step)

    # Scrolling

    def row_y(self, row: NodeRow) -> int:
        """The row's top in page coordinates."""
        content = self._content
        if content is None:
            return 0
        return row.mapTo(content, QPoint(0, 0)).y()

    def row_at_top(self) -> NodeRow | None:
        """The first row whose bottom is below the top of the page in view."""
        self.ensure_built()
        self._fill_view()  # so it is made
        top = self.verticalScrollBar().value()
        shown = self._made_shown()
        if not shown:
            return None
        # Rows shown go down the page in reading order: only the ones looked at are mapped.
        index = bisect.bisect_right(shown, top, key=lambda row: self.row_y(row) + row.height())
        return shown[min(index, len(shown) - 1)]

    def node_in_view(self, node_id: int | None) -> bool:
        """Whether some of the row of ``node_id`` is in view."""
        row = self._by_id.get(node_id) if node_id is not None and self._built else None
        return row is not None and row.node_id not in self._hidden and self._in_view(row)

    def _in_view(self, row: NodeRow, *, whole: bool = False) -> bool:
        """Whether some of the row is in view, or all of it."""
        top = self.row_y(row) - self.verticalScrollBar().value()
        bottom, height = top + row.height(), self.viewport().height()
        return (top >= 0 and bottom <= height) if whole else (top < height and bottom > 0)

    def _first_in_view(self) -> NodeRow | None:
        """The first row wholly in view, else the one at the top (taller than the view)."""
        first = self.row_at_top()
        if first is None or self._in_view(first, whole=True):
            return first
        after = self.neighbour(first.node_id, 1)
        return after if after is not None and self._in_view(after, whole=True) else first

    def _anchor(self) -> tuple[int, int] | None:
        row = self.row_at_top()
        if row is None:
            return None
        return row.node_id, self.verticalScrollBar().value() - self.row_y(row)

    def scroll_position(self) -> tuple[int, int] | None:
        """(node id, offset): the row at the top of the page and how far past its top.
        None if the page was not made yet (task 7.21): it has no place to keep, and making
        it before the view has its real width lays every row out twice."""
        return self._anchor() if self._built else None

    def jump_to(self, node_id: int, move: Callable[[], bool]) -> bool:
        """A jump to ``node_id``'s row (task 7.8): ``move`` scrolls there at once and puts
        the focus on it, and returns False if it could not. Then, on Full, the page scrolls
        smoothly from where it was to where ``move`` left it, and on Full and Reduced the
        row glows. The focus is in place from the start, and a key finishes the scroll."""
        bar = self.verticalScrollBar()
        motion.finish(bar, "scroll")
        start, spot = bar.value(), self._spot()
        if not move():
            return False
        end = self._spot()
        if spot is not None and end is not None and motion.slides() and self.isVisible():
            self._scroll_smoothly(start, spot, end)
        row = self._by_id.get(node_id)
        if row is not None and node_id not in self._hidden:
            motion.glow(row)
        return True

    def _scroll_smoothly(
        self, start: int, spot: tuple[int, int, bool], end: tuple[int, int, bool]
    ) -> None:
        """Scroll from ``spot`` (it was at ``start``) to ``end``, where the page is now. Both
        are places in rows, not on the scroll bar: rows made on the way move those. Over
        rows not made yet only the last stretch is shown: the rest would go by unseen, and
        every row of it would have to be made."""
        bar = self.verticalScrollBar()
        target = bar.value()
        y = self._y_of(spot[0])
        start = y + spot[1] if y is not None else start
        if start == target:
            return
        near = JUMP_VIEWS * max(self.viewport().height(), MIN_FILL)
        low, high = min(start, target), max(start, target)
        if high - low > near and any(
            top < high and top + filler.height() > low for filler, top in self._filler_places()
        ):
            start = target - near if start < target else target + near
        way = start - target

        def step(t: float) -> None:
            y = self._y_of(end[0])
            if y is not None:
                bar.setValue(round(y + end[1] + way * (1 - t)))

        step(0.0)
        motion.tween(bar, motion.LONG_MS, step, key="scroll", name="jump")

    def scroll_to(self, node_id: int, offset: int = 0) -> bool:
        """Scroll so the row of ``node_id`` is at the top, ``offset`` px past it. False if
        the node is not shown."""
        row = self.row(node_id) if node_id not in self._hidden else None
        if row is None:
            return False
        bar = self.verticalScrollBar()
        for _ in range(FILL_PASSES):  # rows made around it may be taller than expected
            made = len(self._by_id)
            self._settle()
            bar.setValue(self.row_y(row) + offset)
            self._fill_view()
            if len(self._by_id) == made:
                break
        return True

    def scroll_to_chapter(self, node_id: int) -> bool:
        """Bring a chapter to the top, a little below the edge."""
        return self.scroll_to(node_id, -PAGE_MARGIN_Y)

    def scroll_to_top(self) -> None:
        self.verticalScrollBar().setValue(0)

    @Slot(int)
    def _on_scrolled(self, value: int) -> None:
        self._save_timer.start()
        self._fill_view()
        self._watch_screen_reader()
        if self._drag_source is not None and not self._filling:
            self._update_drop()
        if not self._filling:
            self.text_select.page_moved()
            if self._editor is not None:
                self._editor.place_links()

    @Slot()
    def _save_scroll(self) -> None:
        if self.scroll_saver is not None:
            self.scroll_saver()

    def flush_scroll(self) -> None:
        """Save the scroll position now, not after the pause."""
        self._save_timer.stop()
        self._save_scroll()

    def resizeEvent(self, event: QResizeEvent) -> None:
        filling, self._filling = self._filling, True  # not at the width before
        try:
            anchor = self._anchor() if self._built else None
            super().resizeEvent(event)
            self._settle()  # the page's height depends on its width
            self.sync_editor()
        finally:
            self._filling = filling
        if anchor is not None and self.isVisible():
            self.scroll_to(*anchor)
        self._fill_view()
        self.text_select.page_moved()


def _remove_spacer(spacer: QWidget) -> None:
    """Take a drag gap's spacer out of its layout and delete it."""
    parent = spacer.parentWidget()
    layout = parent.layout() if parent is not None else None
    if layout is not None:
        layout.removeWidget(spacer)
    spacer.hide()
    spacer.deleteLater()


def _fits(row: NodeRow, slot: _Slot) -> bool:
    """Whether ``row`` can show ``slot`` once placed again: the same class of row, and for
    a picture the same file (it was read when the row was made)."""
    node = slot.item.node
    if node.type is NodeType.TABLE:
        return isinstance(row, TableRow)
    if node.type is NodeType.EQUATION:
        return isinstance(row, EquationRow)
    if node.type is NodeType.IMAGE:
        if node.graph is not None or isinstance(row, GraphRow):  # drawn from its source
            return node.graph is not None and isinstance(row, GraphRow)
        return isinstance(row, ImageRow) and row.item.node.image_path == node.image_path
    return type(row) is NodeRow


def _fill(
    layout: QVBoxLayout,
    old: list[QWidget],
    new: list[QWidget],
    *,
    tail: QWidget | None = None,
) -> bool:
    """Make ``new`` the layout's widgets in this order (then a stretch and ``tail``, for
    the page), unless they already are: ``old`` is what it holds now. A widget from
    another layout moves here. False if nothing changed."""
    if len(old) == len(new) and all(a is b for a, b in zip(old, new, strict=True)):
        return False
    while layout.count():
        # Delete the item, not just take it: a taken item that lives on stays the widget's
        # registered item, so ``updateGeometry`` clears its cache and not the live item's.
        # The row then kept its old height while typing, and the next row drew over it.
        item = layout.takeAt(0)
        if item is not None:
            delete(item)
    for widget in new:
        layout.addWidget(widget)
    if tail is not None:
        layout.addStretch(1)
        layout.addWidget(tail)
    return True


def _as_tall(slot: _Slot, old: _Slot) -> bool:
    """Whether a row is expected to be as tall as before an edit."""
    node, was = slot.item.node, old.item.node
    return (
        slot.kind is old.kind
        and slot.indent == old.indent
        and node.type is was.type
        and node.content == was.content
        and node.style.size == was.style.size
    )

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

Reading, a drag selects text (task 9.28, ``text_select``), and the reader
stores a highlight with ``update_nodes``, which draws only the rows it changed.

The view says what is shown, and owns the parts with a job of their own: ``page`` (``PageRows``:
the rows made and the room of the others), ``typing``, ``menus``, ``links``, ``equations``,
``blanks`` (study mode), ``drag`` and ``redraw``. Each is in a file of its own, with what it does.
"""

from __future__ import annotations

import bisect
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Final

from PySide6.QtCore import QPoint, QPointF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import (
    QContextMenuEvent,
    QCursor,
    QFocusEvent,
    QKeyEvent,
    QMouseEvent,
    QResizeEvent,
    QShowEvent,
)
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import isValid

from notes_helper.core.hoist import branch_forest, fallback, find, path_to
from notes_helper.core.model import Node, NodeType, TreeNode
from notes_helper.core.outline import (
    collapsible_ids,
    hidden_counts,
    hidden_ids,
    prune_collapsed,
)
from notes_helper.core.search import Match
from notes_helper.core.selection import Selection
from notes_helper.core.table import Widths
from notes_helper.core.toolbar import (
    CalloutState,
)
from notes_helper.ui import motion
from notes_helper.ui.editor.inline_editor import InlineEditor
from notes_helper.ui.editor.link_picker import Group
from notes_helper.ui.note_font import NoteFonts
from notes_helper.ui.reader.equation_typing import EquationTyping
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.note_nav import NoteNav
from notes_helper.ui.reader.page_plan import plan_page
from notes_helper.ui.reader.page_rows import (
    CARD_GAP,
    FILL_PASSES,
    MIN_FILL,
    PAGE_MARGIN_X,
    PAGE_MARGIN_Y,
    Card,
    PageRows,
)
from notes_helper.ui.reader.redraw import Redraw
from notes_helper.ui.reader.row_drag import DropHost, RowDrag
from notes_helper.ui.reader.row_links import RowLinks
from notes_helper.ui.reader.row_look import (
    LEADING,
    SelectMode,
    TagMode,
)
from notes_helper.ui.reader.row_menus import RowMenus
from notes_helper.ui.reader.row_typing import NoteHost, RowTyping
from notes_helper.ui.reader.study_blanks import StudyBlanks
from notes_helper.ui.reader.table_row import TableRow
from notes_helper.ui.reader.text_select import TextSelect

SAVE_SCROLL_MS: Final = 400
JUMP_VIEWS: Final = 2  # a jump over rows not made scrolls smoothly over this many heights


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
        self.hoist_path: list[int] = []  # its ancestors from the top, then itself
        self._hoist_position = 0  # its place among its siblings, for the focus if it goes
        self._no_build = False  # ``set_note`` leaves the page to its caller
        self._current: NodeRow | None = None
        self._left_row: NodeRow | None = None  # the row Escape took the focus off
        self._selection = Selection()
        self.selecting = False  # the current row moves without resetting the selection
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
        self.page = PageRows(self)
        self.redraw = Redraw(self)
        self.menus = RowMenus(self)
        self.image_path: Callable[[str], Path] = Path
        self._text_size, self.show_pages = 16, False
        self._pages_open = True
        self.fonts = NoteFonts()  # the default font (task 6.11), no others (task 9.7)
        self._tags = TagMode.HOVER
        self._leading = LEADING
        self._narrow = False
        self.escape_leaves_rows = False  # the third Escape takes the focus off the rows
        self._editing = False
        self.handles = True
        self.typing = RowTyping(self)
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
        self.links = RowLinks(self)
        self.link_choices: Callable[[int, str], tuple[Sequence[Group], int]] | None = None
        self.equations = EquationTyping(self)
        self._changed: frozenset[int] = frozenset()
        self.marked: set[int] = set()  # rows showing the changed mark
        self.drop_host: DropHost | None = None
        self.text_select = TextSelect(self)  # text selected while reading (task 9.28)
        self.drag = RowDrag(self)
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
        self.blanks = StudyBlanks(self)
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
            self.image_path = image_path
        self.text_select.cancel()
        self._forest = forest
        self.blanks.blank_keys = None
        hoist_changed = self._follow_hoist()
        self.drag.end_drag()
        self.typing.release_editor()
        self.equations.drop_equation_editor()
        self.blanks.release_blank()
        self.page.slots, self.page.page_ids, self.page.members = {}, [], {}
        self.page.shown, self.page.shown_at = [], {}
        self.page.by_id, self.page.cards = {}, {}
        self.page.fillers, self.page.filler_of = set(), {}
        self.page.rest_timer.stop()
        self.set_current(None)
        self._framed = None
        self.set_selection(Selection())
        self._matches, self._current_match, self._peek = [], None, set()
        self._match_spans, self._match_at = {}, {}
        self.page.counts = hidden_counts(forest)
        self.page.collapsed = prune_collapsed(collapsed, forest) - {self._hoist}  # root stays open
        self.page.hidden = hidden_ids(self.shown_forest, self.page.collapsed)
        self._text_size, self.show_pages = text_size, show_pages
        self.page.forget_heights()
        self._pages_open = pages_open
        self.note_nav.setParent(self)  # out of the page about to be deleted
        old = self.takeWidget()
        if old is not None:
            old.deleteLater()
        self.page.content = None
        self.page.built = False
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
            self.page.built
            and self.note_nav.has_notes
            and self._nav_allowed
            and not self._editing
            and self._hoist is None
        )
        changed = shown == self.note_nav.isHidden()
        self.note_nav.setVisible(shown)
        if changed and self.page.built and self.widget() is self.page.content:
            self.page.settle()  # else its height is taken from the rows above, which move up

    def ensure_built(self, *, fill: bool = True) -> None:
        """Lay out the page now, with the rows near the view (not with ``fill`` off: the
        caller scrolls first). Otherwise it is done when the view is first shown, at its real
        width, so every row is laid out once instead of at each passing size."""
        if self.page.built:
            return
        self.page.built = True
        content = QWidget()
        content.setObjectName("noteContent")
        page = QVBoxLayout(content)
        side = self.page.side_margin(self.viewport().width())
        page.setContentsMargins(
            PAGE_MARGIN_X + side, PAGE_MARGIN_Y, PAGE_MARGIN_X + 8 + side, PAGE_MARGIN_Y
        )
        page.setSpacing(CARD_GAP)
        self.page.page_layout = page
        content.resize(self.viewport().width(), self.viewport().height())
        self.page.content = content
        self.page.take_plan(plan_page(self.shown_forest))
        self.page.page_widgets = []
        if self.page.page_ids:
            filler = self.page.new_filler(list(self.page.page_ids), content)
            page.addWidget(filler)
            self.page.page_widgets.append(filler)
        page.addStretch(1)
        page.addWidget(self.note_nav)
        self._show_nav()
        self._read_matches()
        self.marked = self._ids_to_mark()
        self.setWidget(content)
        with self.page.one_layout():
            self.page.measure_fillers()
        if fill:
            self.page.fill_view()
        self.page.watch_screen_reader()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        self.ensure_built()

    def set_text_size(self, size: int) -> None:
        if size == self._text_size:
            return  # unchanged: a note opening applies every setting (task 7.21)
        with self._new_look():
            self._text_size = size
            for row in self.page.by_id.values():
                row.set_text_size(size)

    @property
    def text_size(self) -> int:
        return self._text_size

    def set_fonts(self, fonts: NoteFonts) -> None:
        """Draw every row, and the open editor, in ``fonts`` (installed ones: see
        ``note_font.resolve_fonts``)."""
        if fonts == self.fonts:
            return
        with self._new_look():
            self.fonts = fonts
            for row in self.page.by_id.values():
                row.set_fonts(fonts)
            for each in (self.typing.text_editor, self.typing.cell_editor):
                if each is not None:
                    each.fonts = fonts
            editor, open_row = self.typing.editor, self.typing.editing_row
            if isinstance(open_row, TableRow) and editor is not None:
                editor.set_font(open_row.cell_font(open_row.cell[0]))
            elif editor is not None and open_row is not None:
                editor.set_font(open_row.text_font)

    @property
    def font_family(self) -> str | None:
        return self.fonts.family

    @property
    def tag_mode(self) -> TagMode:
        return self._tags

    def set_tag_mode(self, mode: TagMode) -> None:
        if mode == self._tags:
            return
        with self._new_look():
            self._tags = mode
            for row in self.page.by_id.values():
                row.set_tag_mode(mode)

    @property
    def line_spacing(self) -> float:
        return self._leading

    def set_line_spacing(self, leading: float) -> None:
        if leading == self._leading:
            return
        with self._new_look():
            self._leading = leading
            for row in self.page.by_id.values():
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
        layout = self.page.page_layout
        if layout is None or self.page.content is None:
            return 0
        margins = layout.contentsMargins()
        return self.page.content.width() - margins.left() - margins.right()

    def restyle(self) -> None:
        """The theme changed: draw every row again in its colours."""
        for row in self.page.by_id.values():
            row.restyle()
        self.equations.restyle_equation_editor()
        self.viewport().update()

    @contextmanager
    def _new_look(self) -> Iterator[None]:
        """Change what every row's height depends on: the row at the top stays there."""
        self.text_select.cancel()
        anchor = self.anchor() if self.page.built and self.isVisible() else None
        yield
        self.page.forget_heights()
        with self.page.one_layout():
            self.page.measure_fillers()
        self.typing.sync_editor()
        if anchor is not None:
            self.scroll_to(*anchor)
        self.page.fill_view()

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
        if self._framed is not None and self._framed in self.page.slots:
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
        self._hoist, self.hoist_path = node_id, path
        opened = node_id is not None and node_id in self.page.collapsed
        if node_id is not None:
            self.page.collapsed.discard(node_id)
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
            self.hoist_path = []
        self._hoist = node_id

    def step_out(self) -> bool:
        """Hoist the parent of the hoisted node (the whole note at the top). False if
        nothing is hoisted."""
        if self._hoist is None:
            return False
        parent = self.hoist_path[-2] if len(self.hoist_path) > 1 else None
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
            self.hoist_path = [n.id for n in path]
            self._hoist_position = path[-1].position
            return False
        present = {item.node.id for root in self._forest for item in root.walk()}
        node_id = fallback(self.hoist_path, present)
        self._hoist = node_id
        self.hoist_path = [n.id for n in path_to(self._forest, node_id)] if node_id else []
        # The focus goes to the row that took the old node's place, else the new root.
        item = find(self._forest, node_id) if node_id is not None else None
        siblings = item.children if item is not None else self._forest
        if siblings:
            self.redraw.focus_hint = siblings[min(self._hoist_position, len(siblings) - 1)].node.id
        else:
            self.redraw.focus_hint = node_id
        return True

    def _redraw_whole(self) -> None:
        """Draw the page again for another branch: from the top, selection cleared."""
        self.set_note(
            self._forest,
            self.page.collapsed,
            text_size=self._text_size,
            show_pages=self.show_pages,
            pages_open=self._pages_open,
        )
        self.ensure_built()
        self.scroll_to_top()

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        """A right-click opens the menu of the row under the pointer; the Menu key (or
        Shift+F10) opens the current row's, below the start of its text."""
        if event.reason() is QContextMenuEvent.Reason.Keyboard:
            row = self.current_row
            if row is None or not self.holds(row) or self.is_hidden(row.node_id):
                super().contextMenuEvent(event)
                return
            below = row.editor_rect().bottomLeft().toPoint()
            self.menus.exec_row_menu(row, row.mapToGlobal(below))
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
            self.menus.pick_cell(widget, widget.mapFromGlobal(QPointF(event.globalPos())))
        self.menus.exec_row_menu(widget, event.globalPos())
        event.accept()

    def set_editing(
        self, editing: bool, *, handles: bool = True, forest: list[TreeNode] | None = None
    ) -> None:
        """Draw the page for edit mode (outlines, drag handles if ``handles``) or for
        reading, showing ``forest`` if given. The rows are made again; nothing is edited
        until a row is clicked."""
        if (editing, handles) == (self._editing, self.handles) and forest is None:
            return
        self._editing, self.handles = editing, handles
        self.rebuild(self._forest if forest is None else forest)

    def rebuild(self, forest: list[TreeNode]) -> None:
        """Show ``forest`` in place of the note shown, keeping collapsed nodes, the
        scroll position and the matches (stale until the reader finds again). The focus
        stays too (task 5.9): redrawing deletes the rows, which would otherwise send it to
        the first focusable widget in the window (the rail). Nothing was edited, so the page
        stays where it is: from a row scrolled away, the focus goes to one in view (task
        9.27)."""
        before = self.redraw.before_redraw()
        matches, current_match = self._matches, self._current_match
        peek = self._peek
        built, self._no_build = self._no_build, True  # not at the top: at the place kept
        try:
            self.set_note(
                forest,
                self.page.collapsed,
                text_size=self._text_size,
                show_pages=self.show_pages,
                pages_open=self._pages_open,
            )
        finally:
            self._no_build = built
        self._matches, self._current_match = matches, current_match
        self._peek = peek & self.page.collapsed
        self.ensure_built(fill=before.anchor is None)
        self.redraw.after_redraw(before, stay=True)

    def refresh(self, forest: list[TreeNode]) -> None:
        """``rebuild`` after an edit (task 7.18), changing only what differs: rows whose
        node is still there are kept and moved, placed again and told their new node, and
        only the layouts whose order changed are filled again. New nodes (and ones that need
        another kind of row) get a row if they are near the view (task 9.10). The page then
        matches a rebuild: collapsed nodes, badges, changed marks, matches, selection, scroll
        and focus. Falls back to ``rebuild`` before the page is built, or when the hoisted
        node went."""
        content, page = self.page.content, self.page.page_layout
        hoist = self._hoist
        if (
            not self.page.built
            or content is None
            or page is None
            or (hoist is not None and not path_to(forest, hoist))
        ):
            self.rebuild(forest)
            return
        self.text_select.cancel()
        slots = plan_page(branch_forest(forest, hoist))
        rows_slide = self.redraw.start_rows_slide(slots)
        before = self.redraw.before_redraw()
        self._forest = forest
        self.blanks.blank_keys = None
        self._follow_hoist()  # the hoisted node is still there: only its path may change
        self.drag.end_drag()
        self.typing.release_editor()
        self.equations.drop_equation_editor()
        self.blanks.release_blank()
        with self.page.one_layout():
            old_rows, old_cards = self.page.by_id, self.page.cards
            homes = {row: row.parentWidget() for row in old_rows.values()}
            self.page.counts = hidden_counts(forest)
            self.page.collapsed = prune_collapsed(self.page.collapsed, forest) - {self._hoist}
            self.page.arrange(slots, content, page)
            self._peek &= self.page.collapsed
            for node_id, row in self.page.by_id.items():
                folded = node_id in self.page.collapsed
                row.set_collapsed(folded, self.page.counts.get(node_id, 0) if folded else 0)
                shown = node_id not in self.page.hidden
                # A moved widget waits for its layout to show it: say now.
                if homes[row] is not row.parentWidget() or row.isHidden() == shown:
                    row.setVisible(shown)
            self.page.place_callouts()
            for node_id, card in self.page.cards.items():
                shown = node_id not in self.page.hidden
                if old_cards.get(node_id) is not card or card.isHidden() == shown:
                    card.setVisible(shown)
            for node_id, row in old_rows.items():
                if self.page.by_id.get(node_id) is not row:
                    row.hide()
                    row.deleteLater()
            for node_id, card in old_cards.items():
                if self.page.cards.get(node_id) is not card:
                    card.hide()
                    card.deleteLater()
            if self._framed not in self.page.slots:
                self._framed = None
            if self.blanks.study is not None:
                for row in self.page.by_id.values():
                    self.blanks.paint_row_study(row)
            self._paint_matches()
            self._paint_changes()
            self._show_nav()
        self.redraw.after_redraw(before)
        if rows_slide is not None:
            self.redraw.play_rows_slide(*rows_slide)
        self.page.watch_screen_reader()
        self.tree_shown.emit()

    # Changes since the last save

    @property
    def changed_ids(self) -> frozenset[int]:
        return self._changed

    def set_changed_ids(self, ids: frozenset[int]) -> None:
        """Mark the nodes that differ from the saved note (edit mode)."""
        if ids != self._changed:
            self._changed = ids
            if self.page.built:
                self._paint_changes()

    def marked_ids(self) -> set[int]:
        """The rows showing the changed mark: changed nodes in view, and collapsed nodes
        hiding one."""
        return set(self.marked)

    def _ids_to_mark(self) -> set[int]:
        marked: set[int] = set()
        for node_id in self._changed:
            shown: int | None = node_id
            while shown is not None and shown in self.page.hidden:
                shown = self.page.parent_id(shown)
            if shown is not None and shown in self.page.slots:
                marked.add(shown)
        return marked

    def _paint_changes(self) -> None:
        self.marked = self._ids_to_mark()
        for node_id, row in self.page.by_id.items():
            row.set_changed(node_id in self.marked)

    def first_changed(self) -> int | None:
        """The first changed node in reading order, if any."""
        self.ensure_built()
        return next((i for i in self.page.slots if i in self._changed), None)

    def reveal(self, node_id: int) -> bool:
        """Open the collapsed nodes above ``node_id`` and scroll its row into view, about
        a third of the way down. False if the note has no such node."""
        self.ensure_built()
        if node_id not in self.page.slots:
            return False
        if node_id in self.page.hidden:
            self.set_collapsed_ids(self.page.collapsed - self.page.ancestors(node_id))
        row = self.row(node_id)
        if row is None:
            return False
        self._bring(row, 0, max(self.viewport().height() // 3, 24))
        return True

    def _bring(self, row: NodeRow, down: int, margin: int) -> None:
        """Scroll so the place ``down`` px into ``row`` is in view, ``margin`` px from the
        edges. Again if rows were made around it: they may be taller than expected."""
        for _ in range(FILL_PASSES):
            made = len(self.page.by_id)
            self.page.settle()
            self.ensureVisible(0, self.row_y(row) + down, 0, margin)
            self.page.fill_view()
            if len(self.page.by_id) == made:
                return

    def bring_row(self, row: NodeRow) -> None:
        """``ensureWidgetVisible`` for a row, however many rows are made around it."""
        for _ in range(FILL_PASSES):
            made = len(self.page.by_id)
            self.ensureWidgetVisible(row, 0, 48)
            self.page.fill_view()
            if len(self.page.by_id) == made:
                return

    def neighbour(self, node_id: int, step: int) -> NodeRow | None:
        """The row shown ``step`` places above (negative) or below the node's row."""
        at = self.page.shown_at.get(node_id)
        if at is None or not 0 <= at + step < len(self.page.shown):
            return None
        return self.row(self.page.shown[at + step])

    # Reading

    def rows(self) -> list[NodeRow]:
        """Every row, in reading order. It makes the ones not made yet, which takes seconds
        on a long note: the app asks for ``row`` or for ids instead."""
        self.page.make_rest()
        return [self.page.by_id[i] for i in self.page.slots]

    def row(self, node_id: int) -> NodeRow | None:
        """The row of a node, made now if it was not (task 9.10). None if it is not on the
        page. To ask only that, ``has`` and ``is_hidden`` make nothing."""
        self.ensure_built()
        if node_id not in self.page.by_id and node_id in self.page.slots:
            with self.page.still():
                self.page.make([node_id])
        return self.page.by_id.get(node_id)

    def has(self, node_id: int) -> bool:
        """Whether the node is on the page, made or not, shown or hidden."""
        self.ensure_built()
        return node_id in self.page.slots

    def holds(self, row: NodeRow | None) -> bool:
        """Whether ``row`` is a row of the page now."""
        return row is not None and self.page.by_id.get(row.node_id) is row

    def shown_ids(self) -> list[int]:
        """The rows shown (no collapsed node hides them), in reading order."""
        self.ensure_built()
        return list(self.page.shown)

    def made_ids(self) -> set[int]:
        """The rows that are widgets by now."""
        return set(self.page.by_id)

    def card(self, node_id: int) -> Card | None:
        if self.has(node_id) and node_id in self.page.members and node_id not in self.page.cards:
            self.row(node_id)
        return self.page.cards.get(node_id)

    def visible_rows(self) -> list[NodeRow]:
        """The rows no collapsed node hides, all made: see ``rows``, and ``shown_ids``."""
        self.ensure_built()
        if any(i not in self.page.by_id for i in self.page.shown):
            with self.page.still():
                self.page.make(self.page.shown)
        return [self.page.by_id[i] for i in self.page.shown]

    def is_hidden(self, node_id: int) -> bool:
        return node_id in self.page.hidden

    @property
    def collapsed(self) -> set[int]:
        return set(self.page.collapsed)

    @property
    def current_row(self) -> NodeRow | None:
        return self._current

    # Collapse

    def toggle(self, node_id: int) -> None:
        self.set_collapsed_ids(self.page.collapsed ^ {node_id}, animate=True)

    def collapse(self, node_id: int) -> None:
        self.set_collapsed_ids(self.page.collapsed | {node_id}, animate=True)

    def expand(self, node_id: int) -> None:
        self.set_collapsed_ids(self.page.collapsed - {node_id}, animate=True)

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
        if ids == self.page.collapsed:
            return
        self.text_select.cancel()
        anchor = self.anchor()
        changed = ids ^ self.page.collapsed
        fold = self._start_fold(changed) if animate else None
        with self.page.one_layout():
            was_hidden = self.page.hidden
            self.page.collapsed = ids
            self.page.find_shown()
            hidden = self.page.hidden
            for node_id in changed:
                row = self.page.by_id.get(node_id)
                if row is not None:
                    row.set_collapsed(node_id in ids, self.page.counts.get(node_id, 0))
            for node_id in hidden ^ was_hidden:
                row = self.page.by_id.get(node_id)
                if row is not None:
                    row.setVisible(node_id not in hidden)
                card = self.page.cards.get(node_id)
                if card is not None:
                    card.setVisible(node_id not in hidden)
            self.page.place_callouts()
            self.page.measure_fillers()
            self._paint_changes()
            self._paint_selection()  # a block's band follows the rows shown
        if anchor is not None and anchor[0] not in hidden:
            self.scroll_to(*anchor)  # what was at the top stays there
        self.page.fill_view()
        if fold is not None:
            self._play_fold(*fold)
        self.collapsed_changed.emit()

    def _bottom_in_view(self, row: NodeRow) -> int:
        return row.mapTo(self.viewport(), QPoint(0, row.height())).y()

    def _start_fold(self, changed: set[int]) -> tuple[NodeRow, motion.Slide, int, int] | None:
        """Before one row folds or unfolds: what its animation needs (task 7.8)."""
        if len(changed) != 1 or not motion.slides():
            return None
        row = self.page.by_id.get(next(iter(changed)))
        if row is None or not row.isVisible():
            return None
        row.turn_chevron_from(row.collapsed)
        slide = motion.Slide(self.viewport(), name="fold")
        return row, slide, self._bottom_in_view(row), self.page.page_height()

    def _play_fold(self, row: NodeRow, slide: motion.Slide, bottom: int, height: int) -> None:
        """After the fold: what it hid or showed slides closed or open below the row."""
        row.turn_chevron()
        if isValid(row) and row.isVisible() and self._bottom_in_view(row) == bottom:
            slide.play(bottom, self.page.page_height() - height)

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
        if self.page.built:
            self._paint_matches()

    def _read_matches(self) -> None:
        """Sort the matches out by row."""
        self._match_spans, self._match_at = {}, {}
        for index, match in enumerate(self._matches):
            here = self._match_spans.setdefault(match.node_id, [])
            if index == self._current_match:
                self._match_at[match.node_id] = len(here)
            here.append((match.start, match.length))

    def paint_row_matches(self, row: NodeRow) -> None:
        node_id = row.node_id
        row.set_highlights(self._match_spans.get(node_id, ()), self._match_at.get(node_id))

    def _paint_matches(self) -> None:
        self._read_matches()
        for row in self.page.by_id.values():
            self.paint_row_matches(row)
        self.paint_editor_matches()

    def paint_editor_matches(self) -> None:
        editor, row = self.typing.editor, self.typing.editing_row
        if editor is not None and row is not None:
            editor.set_highlights(row.highlights, row.current_highlight)

    @property
    def peek(self) -> set[int]:
        """Nodes search opened to show the current match, to close when it moves on."""
        return set(self._peek)

    def keep_peek(self) -> None:
        """Leave what search opened open, as if the student had: the search ended."""
        self._peek = set()

    def _peek_at(self, node_id: int) -> None:
        """Open every collapsed node above ``node_id``, so its row shows (its own text
        shows either way), and close what the last peek opened that this one does not
        need."""
        above = self.page.ancestors(node_id)
        target = (self.page.collapsed | (self._peek - above)) - above
        self._peek = (self._peek & above) | (above & self.page.collapsed)
        if prune_collapsed(target, self._forest) != self.page.collapsed:
            self._apply_collapsed(target)

    def show_match(self, index: int) -> bool:
        """Make ``matches[index]`` the current one, open what hides it and scroll it into
        view, about a third of the way down if it was out of sight. False if there is no
        such match."""
        self.ensure_built()
        if not 0 <= index < len(self._matches):
            return False
        match = self._matches[index]
        if match.node_id not in self.page.slots:
            return False
        self._current_match = index
        self._paint_matches()
        self._peek_at(match.node_id)
        row = self.row(match.node_id)
        if row is None:
            return False
        self.page.settle()
        rect = row.span_rect(row.text_place(match.start), match.length)
        down = round(rect.center().y()) if not rect.isNull() else 0
        self._bring(row, down, max(self.viewport().height() // 3, 24))
        return True

    def focusNextPrevChild(self, next: bool) -> bool:
        """Study mode: Tab from a row goes to the next covered blank (Shift+Tab, the one
        before), if there is one. With text selected, Tab goes to the icon at its end (task
        9.28). Otherwise as usual."""
        if next and self.text_select.active and self.tab_to_selection():
            return True
        if self.blanks.study is not None:
            focus = QApplication.focusWidget()
            if isinstance(focus, NodeRow) and self.holds(focus):
                target = self.blanks.covered_from_row(focus, forward=next)
                if target is not None and self.blanks.focus_blank(target):
                    return True
        return super().focusNextPrevChild(next)

    # Typing, and what else the rows ask for (RowHost): the part whose job it is answers

    @property
    def editor(self) -> InlineEditor | None:
        """The inline editor, once something has been edited."""
        return self.typing.editor

    @property
    def editing_row(self) -> NodeRow | None:
        """The row whose text is being edited, if any."""
        return self.typing.editing_row

    def edit_row(self, row: NodeRow, point: QPointF | None) -> None:
        """RowHost: edit the row's text, the cursor at ``point`` or the end. A plain
        click or Enter selects that row alone. A click on an equation only focuses it:
        its source opens on a double-click (``open_equation``). So does a click on a
        graph's or chart's drawing (``open_graph``); its caption is edited like any text."""
        self.typing.edit_row(row, point)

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
        return self.typing.edit(node_id, position, x=x, last_line=last_line)

    def edit_table(self, node_id: int) -> bool:
        """Edit the cell of a table edited last. Nothing moves if it is edited now."""
        return self.typing.edit_table(node_id)

    def edit_cell(self, node_id: int, row: int, column: int, at: int | None = None) -> bool:
        """Edit a table's cell, the cursor at ``at`` in its text (None: the end)."""
        return self.typing.edit_cell(node_id, row, column, at)

    def sync_editor(self) -> None:
        """Fit the editor to its row again: the row's text changed or it was resized."""
        self.typing.sync_editor()

    def close_editor(self) -> None:
        """Stop editing text; the row that was edited keeps the focus."""
        self.typing.close_editor()

    def table_moved(self, row: NodeRow) -> None:
        self.typing.table_moved(row)

    def table_released(self, row: NodeRow, widths: Widths | None) -> None:
        self.typing.table_released(row, widths)

    def open_equation(self, row: NodeRow) -> None:
        self.equations.open_equation(row)

    def open_graph(self, row: NodeRow) -> None:
        self.menus.open_graph(row)

    def link_broken(self, target: int) -> bool:
        return self.links.link_broken(target)

    def link_tip(self, target: int) -> str:
        return self.links.link_tip(target)

    def follow_link(self, row: NodeRow, target: int) -> bool:
        return self.links.follow_link(row, target)

    def grab_row(self, row: NodeRow) -> None:
        self.drag.grab_row(row)

    def drag_row(self, row: NodeRow, pos: QPointF) -> None:
        self.drag.drag_row(row, pos)

    def drop_row(self, row: NodeRow, pos: QPointF) -> None:
        self.drag.drop_row(row, pos)

    def cancel_drag(self) -> bool:
        return self.drag.cancel_drag()

    def blank_clicked(self, row: NodeRow, blank: int) -> None:
        self.blanks.blank_clicked(row, blank)

    def blank_peeked(self, row: NodeRow, focus_before: QWidget | None) -> None:
        self.blanks.blank_peeked(row, focus_before)

    # RowHost

    def open_page(self, node_id: int) -> None:
        self.page_requested.emit(node_id)

    def pages_open(self) -> bool:
        return self._pages_open

    def _step_from(self, row: NodeRow, step: int) -> NodeRow | None:
        """The row ``step`` places from ``row`` among those shown, or the first or last."""
        at = self.page.shown_at.get(row.node_id)
        if at is None:
            return None
        return self.row(self.page.shown[min(max(at + step, 0), len(self.page.shown) - 1)])

    def move_focus(self, row: NodeRow, step: int) -> None:
        target = self._step_from(row, step)
        if target is not None:
            self.select_only(target)
            self.focus_row(target)

    def focus_parent(self, row: NodeRow) -> None:
        parent_id = self.page.parent_id(row.node_id)
        parent = self.row(parent_id) if parent_id is not None else None
        if parent is not None:
            self.select_only(parent)
            self.focus_row(parent)

    def focus_first_child(self, row: NodeRow) -> None:
        if row.item.children:
            child = self.row(row.item.children[0].node.id)
            if child is not None:
                self.select_only(child)
                self.focus_row(child)

    def last_focused_row(self) -> NodeRow | None:
        """The row that last had the keyboard focus, if it is still on the page and not
        hidden, else None. Unlike ``current_row`` (edit mode), it is kept while reading
        too, and after the focus went elsewhere (the PDF pane)."""
        node_id = self._last_focused
        if node_id is None or node_id in self.page.hidden:
            return None
        return self.row(node_id)

    def set_current(self, row: NodeRow | None) -> None:
        if row is not self._current:
            self._current = row
            self.current_changed.emit()
        if row is not None and not self.selecting and row.node_id not in self._selection:
            self.select_only(row)

    def select_only(self, row: NodeRow) -> None:
        only = Selection()
        only.click(row.node_id)
        self.set_selection(only)

    # Selection

    @property
    def selected_ids(self) -> tuple[int, ...]:
        """The selected nodes, in reading order."""
        if not self._selection.ids:
            return ()
        return tuple(i for i in self.page.slots if i in self._selection)

    @property
    def selection(self) -> Selection:
        return self._selection

    def set_selection(self, selection: Selection) -> None:
        changed = selection.ids != self._selection.ids
        self._selection = selection
        self._paint_selection()
        if changed:
            self.selection_changed.emit()

    @property
    def select_blocks(self) -> bool:
        return self._select_blocks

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
        slot = self.page.slots.get(self._framed) if self._framed is not None else None
        # A chapter or heading has its text in many boxes: each got a frame of its own, over the
        # whole page (task 9.17). Its own row says where the keyboard is.
        if slot is None or slot.item.node.type in (NodeType.CHAPTER, NodeType.HEADING):
            return ()
        return (slot.item.node.id,)

    def band_root(self, node_id: int) -> int | None:
        """The outermost row whose band ``node_id`` is in, or None."""
        roots = self._band_roots()
        if not roots:
            return None
        root: int | None = None
        walk: int | None = node_id
        while walk is not None:
            if walk in roots and walk in self.page.slots:
                root = walk
            walk = self.page.parent_id(walk)
        return root

    def paint_row_selection(self, row: NodeRow) -> None:
        """Whether the row is selected, and its part of its block's band: it joins the row
        shown above or below if that one is in the same block and the same card (a gap
        between cards breaks it)."""
        node_id = row.node_id
        row.set_selected(node_id in self._selection)
        at = self.page.shown_at.get(node_id)
        root = self.band_root(node_id) if at is not None else None
        if at is None or root is None:
            row.set_band(None)
            return
        card = self.page.slots[node_id].card

        def joins(other: int) -> bool:
            return self.page.slots[other].card == card and self.band_root(other) == root

        above = at > 0 and joins(self.page.shown[at - 1])
        below = at + 1 < len(self.page.shown) and joins(self.page.shown[at + 1])
        row.set_band(self.page.by_id[root], top=not above, bottom=not below)

    def _paint_selection(self) -> None:
        if self.page.built and self._band_roots():
            missing = {
                root
                for i in self.page.by_id
                if (root := self.band_root(i)) is not None and root not in self.page.by_id
            }
            if missing:
                with self.page.still():
                    self.page.make(missing)
        for row in self.page.by_id.values():
            self.paint_row_selection(row)

    def focus_changed(self, row: NodeRow) -> None:
        """RowHost: when reading, the focused row is framed with its block."""
        if row.hasFocus():
            self._framed = row.node_id
            self._last_focused = row.node_id
            self.page.watch_screen_reader()  # it may have been started since
        elif self._framed == row.node_id:
            self._framed = None
        if not self._editing and self._select_blocks:
            self._paint_selection()

    def _change_selection(self, change: Callable[[Selection], None]) -> None:
        new = Selection()
        new.restore(self._selection.ids, self._selection.anchor)
        change(new)
        self.set_selection(new)

    def select_row(self, row: NodeRow, mode: SelectMode) -> None:
        """RowHost: Ctrl/Cmd+click adds or removes the row, Shift+click selects the rows
        shown from the anchor to it. The row takes the focus; nothing is edited."""
        if not self._editing:
            return
        self.typing.release_editor()
        if mode is SelectMode.TOGGLE:
            self._change_selection(lambda s: s.toggle(row.node_id))
        else:
            self._change_selection(lambda s: s.extend(self.page.shown, row.node_id))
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
        self.set_selection(Selection())

    def select_nodes(self, ids: Collection[int]) -> bool:
        """Edit mode: select the rows ``ids`` and focus the first (pasted rows, task 6.5),
        opening a collapsed parent so it shows. False if none of them is on the page."""
        wanted = set(ids)
        found = [i for i in self.page.slots if i in wanted]
        if not self._editing or not found:
            return False
        self.reveal(found[0])
        chosen = Selection()
        chosen.restore(found, found[0])
        self.set_selection(chosen)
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
            if row is None or row.node_id in self.page.hidden or not self.holds(row):
                row = self.row_at_top()
            if row is not None:
                self._left_row = None
                self.focus_row(row)
                event.accept()
                return
        super().keyPressEvent(event)

    def _focus_keeping_selection(self, row: NodeRow) -> None:
        self.selecting = True
        try:
            self.focus_row(row)
        finally:
            self.selecting = False

    def focus_row(self, row: NodeRow) -> None:
        """Focus the row; unless it is selected already, it is now the selection."""
        self.set_current(row)
        row.setFocus(Qt.FocusReason.OtherFocusReason)
        self.bring_row(row)

    def focus_in_view(self, node_id: int | None = None) -> None:
        """Focus the row of ``node_id``, which was in view before the page was drawn again: it
        is brought back if that pushed it out. Without one, the first row in view, else the
        page itself, and the page does not scroll. The row is not selected: the student did not
        pick it, so Delete must not hit it (task 9.27)."""
        shown = (
            node_id is not None and node_id in self.page.slots and node_id not in self.page.hidden
        )
        row = self.row(node_id) if shown and node_id is not None else None
        if row is None:
            row = self._first_in_view()
        elif not self._in_view(row):
            self.bring_row(row)
        if row is None:
            self.setFocus(Qt.FocusReason.OtherFocusReason)
            return
        was, self.selecting = self.selecting, True
        try:
            self.set_current(row)
            row.setFocus(Qt.FocusReason.OtherFocusReason)
        finally:
            self.selecting = was

    def focusInEvent(self, event: QFocusEvent) -> None:
        """Tab into the page focuses the row last used, or the first one in view. Focus
        given by the app (opening a note) stays on the page: arrow keys scroll it."""
        super().focusInEvent(event)
        if event.reason() not in (Qt.FocusReason.TabFocusReason, Qt.FocusReason.BacktabFocusReason):
            return
        row = self._current
        if row is None or row.node_id in self.page.hidden:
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
        return self.page.shown_at

    def shown_between(self, first: int, last: int) -> list[int]:
        """The rows shown from ``first`` to ``last``, both included."""
        return self.page.shown[self.page.shown_at[first] : self.page.shown_at[last] + 1]

    def shown_node(self, node_id: int) -> Node | None:
        """The node of a row of the page, made or not."""
        slot = self.page.slots.get(node_id)
        return slot.item.node if slot is not None else None

    def made_row(self, node_id: int) -> NodeRow | None:
        """The row if it is a widget by now. ``row`` makes it."""
        return self.page.by_id.get(node_id)

    def row_nearest(self, y: int) -> NodeRow | None:
        """The row shown at ``y`` in the view, else the nearest one above or below it."""
        self.page.fill_view()  # so that the rows in view are made
        rows = self.page.made_shown()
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
        row = self.page.by_id.get(at) if at is not None and at not in self.page.hidden else None
        (row if row is not None else self).setFocus(Qt.FocusReason.OtherFocusReason)

    def repaint_frame(self) -> None:
        """The focus frame comes or goes with a text selection."""
        for row in self.page.by_id.values():
            if row.band is not None or row.hasFocus():
                row.update()

    def update_nodes(self, nodes: Iterable[Node]) -> None:
        """Reading: show the new formatting of ``nodes``, whose text and places in the tree are
        as they were. Only their rows are drawn again, and nothing in view moves."""
        changed = {node.id: node for node in nodes}
        self.blanks.blank_keys = None
        with self.page.still():
            for root in self._forest if changed.keys() - self.page.slots.keys() else ():
                for item in root.walk():  # outside the hoisted branch
                    item.node = changed.get(item.node.id, item.node)
            for node_id, node in changed.items():
                row, slot = self.page.by_id.get(node_id), self.page.slots.get(node_id)
                self.page.heights.pop(node_id, None)
                if row is not None:
                    row.set_node(node)
                elif slot is not None:
                    slot.item.node = node

    # Scrolling

    def row_y(self, row: NodeRow) -> int:
        """The row's top in page coordinates."""
        content = self.page.content
        if content is None:
            return 0
        return row.mapTo(content, QPoint(0, 0)).y()

    def row_at_top(self) -> NodeRow | None:
        """The first row whose bottom is below the top of the page in view."""
        self.ensure_built()
        self.page.fill_view()  # so it is made
        top = self.verticalScrollBar().value()
        shown = self.page.made_shown()
        if not shown:
            return None
        # Rows shown go down the page in reading order: only the ones looked at are mapped.
        index = bisect.bisect_right(shown, top, key=lambda row: self.row_y(row) + row.height())
        return shown[min(index, len(shown) - 1)]

    def node_in_view(self, node_id: int | None) -> bool:
        """Whether some of the row of ``node_id`` is in view."""
        row = self.page.by_id.get(node_id) if node_id is not None and self.page.built else None
        return row is not None and row.node_id not in self.page.hidden and self._in_view(row)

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

    def anchor(self) -> tuple[int, int] | None:
        row = self.row_at_top()
        if row is None:
            return None
        return row.node_id, self.verticalScrollBar().value() - self.row_y(row)

    def scroll_position(self) -> tuple[int, int] | None:
        """(node id, offset): the row at the top of the page and how far past its top.
        None if the page was not made yet (task 7.21): it has no place to keep, and making
        it before the view has its real width lays every row out twice."""
        return self.anchor() if self.page.built else None

    def jump_to(self, node_id: int, move: Callable[[], bool]) -> bool:
        """A jump to ``node_id``'s row (task 7.8): ``move`` scrolls there at once and puts
        the focus on it, and returns False if it could not. Then, on Full, the page scrolls
        smoothly from where it was to where ``move`` left it, and on Full and Reduced the
        row glows. The focus is in place from the start, and a key finishes the scroll."""
        bar = self.verticalScrollBar()
        motion.finish(bar, "scroll")
        start, spot = bar.value(), self.page.spot()
        if not move():
            return False
        end = self.page.spot()
        if spot is not None and end is not None and motion.slides() and self.isVisible():
            self._scroll_smoothly(start, spot, end)
        row = self.page.by_id.get(node_id)
        if row is not None and node_id not in self.page.hidden:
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
        y = self.page.y_of(spot[0])
        start = y + spot[1] if y is not None else start
        if start == target:
            return
        near = JUMP_VIEWS * max(self.viewport().height(), MIN_FILL)
        low, high = min(start, target), max(start, target)
        if high - low > near and any(
            top < high and top + filler.height() > low for filler, top in self.page.filler_places()
        ):
            start = target - near if start < target else target + near
        way = start - target

        def step(t: float) -> None:
            y = self.page.y_of(end[0])
            if y is not None:
                bar.setValue(round(y + end[1] + way * (1 - t)))

        step(0.0)
        motion.tween(bar, motion.LONG_MS, step, key="scroll", name="jump")

    def scroll_to(self, node_id: int, offset: int = 0) -> bool:
        """Scroll so the row of ``node_id`` is at the top, ``offset`` px past it. False if
        the node is not shown."""
        row = self.row(node_id) if node_id not in self.page.hidden else None
        if row is None:
            return False
        bar = self.verticalScrollBar()
        for _ in range(FILL_PASSES):  # rows made around it may be taller than expected
            made = len(self.page.by_id)
            self.page.settle()
            bar.setValue(self.row_y(row) + offset)
            self.page.fill_view()
            if len(self.page.by_id) == made:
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
        self.page.fill_view()
        self.page.watch_screen_reader()
        if self.drag.drag_source is not None and not self.page.filling:
            self.drag.update_drop()
        if not self.page.filling:
            self.text_select.page_moved()
            if self.typing.editor is not None:
                self.typing.editor.place_links()

    @Slot()
    def _save_scroll(self) -> None:
        if self.scroll_saver is not None:
            self.scroll_saver()

    def flush_scroll(self) -> None:
        """Save the scroll position now, not after the pause."""
        self._save_timer.stop()
        self._save_scroll()

    def resizeEvent(self, event: QResizeEvent) -> None:
        filling, self.page.filling = self.page.filling, True  # not at the width before
        try:
            anchor = self.anchor() if self.page.built else None
            super().resizeEvent(event)
            self.page.settle()  # the page's height depends on its width
            self.typing.sync_editor()
        finally:
            self.page.filling = filling
        if anchor is not None and self.isVisible():
            self.scroll_to(*anchor)
        self.page.fill_view()
        self.text_select.page_moved()

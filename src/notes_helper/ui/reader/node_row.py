"""One node of the open note, drawn as one light widget.

A row paints its own text, so a long note stays fast to build and to scroll: no labels or
buttons inside it. Around the text, also painted:

- a chevron left of the text, for a node with children: shown on hover or focus, and
  always while the node is collapsed;
- the ``[+N]`` badge after the text of a collapsed node: how many nodes it hides;
- the ``p. 14`` page tag at the right, for a node with a source page: on hover or focus,
  always, or never, as the Page tags setting says (``TagMode``);
- search matches (task 3.3): a soft background behind each, a strong one behind the current,
  and a tint with an accent bar at the left across the whole row holding the current one.

Clicking the chevron or the badge collapses or expands; clicking the tag opens the page.
From the keyboard: Space toggles, Left and Right collapse and expand (or go to the parent
and the first child), Enter opens the page, Up and Down move between rows.

In edit mode (task 4.1) the text sits in a dashed outline, with a drag handle at the left
when that setting is on, and clicking the text (or Enter or F2) asks the view to edit it in
place: an inline editor then covers the text, which the row stops painting. A bar inside
the outline's left edge marks a node that differs from the saved note (or, collapsed,
hides one that does).

Pressing the drag handle and moving past the system's drag distance drags the node, or
the whole selection if the row is selected (task 4.5): the row keeps the mouse while the
view shows where it would land, and Escape cancels.

A selected row is tinted. With the "select whole blocks" setting (on by default), the
rows under a selected node share its tint as one band (``set_band``), from the selected
row's left edge down to its last row shown, so the student sees the subtree a move will
carry. The same setting frames a whole block when reading: the focus ring of a clicked
heading runs around its subtopics too.

Reading, text can be selected with a drag (task 9.28): the row hands the mouse to the view
(``RowHost.press_text``), says which character is where (``index_at``, ``caret_rect``), and
paints the part of its text that is selected (``set_text_part``) in the accent colour. The
focus frame waits while there is a selection.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final, Protocol

from PySide6.QtCore import QByteArray, QEvent, QPointF, QRect, QRectF, QSize, QSizeF, Qt
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFocusEvent,
    QFont,
    QFontMetricsF,
    QHelpEvent,
    QImageReader,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPen,
    QPixmap,
    QResizeEvent,
    QTextCharFormat,
    QTextLayout,
    QTextLine,
    QTextOption,
)
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QApplication, QSizePolicy, QToolTip, QWidget

from notes_helper.core import design_scale
from notes_helper.core.callout import Callout, callout_label, tone
from notes_helper.core.equation import Drawn, render
from notes_helper.core.marks import Format, Marks, highlight_of, link_marks
from notes_helper.core.model import Node, TreeNode
from notes_helper.core.study import Display, Piece, blanks
from notes_helper.core.table import Widths
from notes_helper.core.toolbar import size_scale
from notes_helper.ui import motion
from notes_helper.ui.callouts import CALLOUT_ICONS, ICON_SIZE, paint_box
from notes_helper.ui.icons import icon
from notes_helper.ui.note_font import NoteFonts, language_ranges
from notes_helper.ui.shortcuts import tip_keys
from notes_helper.ui.text_formats import (
    code_family,
    format_ranges,
    from_qt,
    study_ranges,
    to_qt,
)
from notes_helper.ui.theme import ThemeTokens, current_tokens

GUTTER: Final = 18  # room left of the text for the chevron
INDENT_STEP: Final = 22  # per level of nesting inside a card
TAG_SPACE: Final = 56  # room kept right of the text for the page tag
TAG_FONT_PX: Final = design_scale.HINT
IMAGE_MAX_HEIGHT: Final = 360
IMAGE_GAP: Final = 8  # between a picture and its caption
LEADING: Final = 0.3  # extra space between lines of text, times the font size: Comfortable
COMPACT_LEADING: Final = 0.12  # the Compact line spacing
MATCH_BAR_WIDTH: Final = 3.0  # the accent bar left of the row holding the current match
HANDLE_SPACE: Final = 16  # edit mode: room left of the chevron for the drag handle
EDIT_PAD_X: Final = 10  # edit mode: between the dashed outline and the text
PICTURE_MISSING_TEXT: Final = "Picture missing"
EDIT_PAD_Y: Final = 5  # edit mode: extra room above and below the text
CHANGED_BAR_WIDTH: Final = 3.0  # edit mode: the bar marking a node changed since Save
BAND_OVERRUN: Final = 12.0  # edit mode: how far a block band runs past a row edge it joins at
PANEL_GAP: Final = 6  # between a row's content and a panel under it (the equation editor)
EQUATION_PAD: Final = 6.0  # how far a highlight or study cover reaches around an equation
CALLOUT_SPACE: Final = 30  # room at the left of a callout's rows for its bar and icon (8.13)
CALLOUT_ICON_LEFT: Final = 10  # from the box's left edge to the icon
CALLOUT_INSET: Final = 14  # inside a card: from the row's level to the box, near its text
CALLOUT_GAP: Final = 4  # inside a card: above and below a callout's box
CALLOUT_PAD: Final = 8  # inside a card: between the box's edge and its first and last rows
ROW_RADIUS: Final = float(design_scale.SMALL)  # the ring, tint and marks of a row
CALLOUT_RADIUS: Final = float(design_scale.MEDIUM)
CODE_PAD: Final = 4.0  # around LaTeX the app cannot draw, shown as code
CARD_MARK: Final = 18  # the mark after a flashcard's text (task 8.8)
CARD_MARK_GAP: Final = 9  # between the text and the mark


class RowKind(StrEnum):
    CHAPTER = "chapter"  # the note's big title
    HEADING = "heading"  # a section title on the page
    BLOCK_TITLE = "block_title"  # the coloured title at the top of a card
    LINE = "line"  # body text
    CHIP = "chip"  # a short line right under the chapter, such as a course code
    IMAGE = "image"  # a picture with its caption
    EQUATION = "equation"  # a typed equation, drawn from its LaTeX (task 7.24)


# Font size (times the reader's text size), weight, padding above and below the text.
ROW_LOOK: Final[dict[RowKind, tuple[float, QFont.Weight, int, int]]] = {
    RowKind.CHAPTER: (2.0, QFont.Weight.DemiBold, 4, 12),
    RowKind.HEADING: (1.35, QFont.Weight.DemiBold, 18, 8),
    RowKind.BLOCK_TITLE: (1.05, QFont.Weight.DemiBold, 4, 2),
    RowKind.LINE: (1.0, QFont.Weight.Normal, 2, 2),
    RowKind.CHIP: (0.95, QFont.Weight.DemiBold, 2, 10),
    RowKind.IMAGE: (0.9, QFont.Weight.Normal, 6, 6),
    RowKind.EQUATION: (1.0, QFont.Weight.Normal, 8, 8),
}
CHIP_PAD_X: Final = 12
CHIP_PAD_Y: Final = 6


def note_colour(tokens: ThemeTokens, colour: str | None) -> str | None:
    """The theme's value for a node colour chosen in the toolbar (None: the default)."""
    value = getattr(tokens, f"note_{colour}", None) if colour else None
    return value if isinstance(value, str) else None


def badge_text(count: int) -> str:
    return f"[+{count:,}]"


def page_tag_text(page: int) -> str:
    return f"p. {page}"


class TagMode(StrEnum):
    """When a row shows its page tag (the Page tags setting)."""

    HOVER = "hover"  # on hover or focus
    ALWAYS = "always"
    NEVER = "never"  # Enter still opens the page


class Outline(StrEnum):
    """How an edit-mode row is outlined. Selection is shown by a fill, not an outline."""

    IDLE = "idle"  # dashed, in the border colour
    FOCUS = "focus"  # keyboard focus, not typing: dashed, muted and a little heavier
    TYPING = "typing"  # an inline editor covers the text: solid accent


@dataclass(frozen=True)
class CalloutBox:
    """The callout a row is in (task 8.13). The box is a card of its own on the page; inside
    a card the rows paint it, each its part, from ``left`` (row coordinates)."""

    root_id: int  # the callout's own node: its row shows the icon
    preset: Callout
    left: int | None  # None: the card paints the box


class SelectMode(StrEnum):
    TOGGLE = "toggle"  # Ctrl/Cmd+click
    RANGE = "range"  # Shift+click


def select_mode(modifiers: Qt.KeyboardModifier) -> SelectMode | None:
    """What a click with ``modifiers`` does to the selection; None for a plain click.
    Qt reports Cmd on macOS as the Control modifier."""
    if modifiers & Qt.KeyboardModifier.ShiftModifier:
        return SelectMode.RANGE
    if modifiers & Qt.KeyboardModifier.ControlModifier:
        return SelectMode.TOGGLE
    return None


class RowHost(Protocol):
    """What a row asks of the view holding it."""

    def toggle(self, node_id: int) -> None: ...

    def open_page(self, node_id: int) -> None: ...

    def pages_open(self) -> bool:
        """The note's original has pages to show. Not for slides (task 8.5): their page tags
        only say the slide's number."""

    def move_focus(self, row: NodeRow, step: int) -> None: ...

    def focus_parent(self, row: NodeRow) -> None: ...

    def focus_first_child(self, row: NodeRow) -> None: ...

    def edit_row(self, row: NodeRow, point: QPointF | None) -> None:
        """Edit the row's text in place, with the cursor at ``point`` (row coordinates),
        or at the end of the text for None. Only asked in edit mode."""

    def select_row(self, row: NodeRow, mode: SelectMode) -> None:
        """Edit mode: Ctrl/Cmd+click (``toggle``) or Shift+click (``range``) on a row."""

    def escape_row(self, row: NodeRow) -> bool:
        """Edit mode: Escape on a row (not typing in it). It clears the selection; with
        nothing selected it may take the focus off the rows (see ``NoteView``). False if it
        had nothing to do: the window may have (task 9.26)."""

    def extend_focus(self, row: NodeRow, step: int) -> None:
        """Edit mode: Shift+Up/Down, the keyboard's Shift+click on the next row."""

    def focus_changed(self, row: NodeRow) -> None:
        """The row gained or lost the keyboard focus."""

    def grab_row(self, row: NodeRow) -> None:
        """Edit mode: the drag handle was pressed. Nothing moves yet."""

    def drag_row(self, row: NodeRow, pos: QPointF) -> None:
        """The handle was dragged to ``pos`` (global): show where the drop would go."""

    def drop_row(self, row: NodeRow, pos: QPointF) -> None:
        """The handle was let go at ``pos`` (global): drop there, if the drop is allowed."""

    def cancel_drag(self) -> bool:
        """Escape: stop the drag with no change. False if there was no drag."""

    def blank_clicked(self, row: NodeRow, blank: int) -> None:
        """Study mode: a click on covered blank ``blank`` (an index into the row's)."""

    def blank_peeked(self, row: NodeRow, focus_before: QWidget | None) -> None:
        """Study mode: an eye of ``row`` was pressed to peek at its answer. Give the focus
        back to ``focus_before``, where it was as the pointer got there."""

    def open_equation(self, row: NodeRow) -> None:
        """Edit mode: double-click, Enter or F2 on an equation row (task 7.24): open the
        equation editor on its source."""

    def table_moved(self, row: NodeRow) -> None:
        """A table scrolled sideways, or its columns changed width under the pointer: what
        sits on it (the cell editor) goes along."""
        ...

    def table_released(self, row: NodeRow, widths: Widths | None) -> None:
        """The mouse let go of a table's scroll bar or column border. ``widths``: what its
        columns are now to be, or None for no change. The focus goes back to the text
        being typed in."""
        ...

    def open_graph(self, row: NodeRow) -> None:
        """Edit mode: double-click or Enter on a graph (task 8.10) or a chart (task 9.21):
        open the graph sketcher or the chart pop-up on it."""

    def link_broken(self, target: int) -> bool:
        """Whether the row a link leads to is gone (task 9.9)."""
        ...

    def link_tip(self, target: int) -> str:
        """What the pointer over a link says; "" if links do not work here."""
        ...

    def follow_link(self, row: NodeRow, target: int) -> bool:
        """A link was clicked. False if it leads nowhere."""
        ...

    def edit_wanted(self) -> None:
        """A row was double-clicked while reading, where nothing answers that."""

    def press_text(self, pos: QPointF) -> None:
        """The left button went down at ``pos`` (global), on nothing with a use of its own:
        while reading, a drag from here selects text (task 9.28)."""

    def move_text(self, pos: QPointF, buttons: Qt.MouseButton) -> bool:
        """The pointer moved. True while a press on text is held: it is the selection's."""
        ...

    def release_text(self) -> bool:
        """The left button was let go. True if a press on text was held."""
        ...

    def text_cursor(self, on_text: bool) -> QCursor | None:
        """The pointer over a row where text can be selected: a text cursor on the text, the
        pen everywhere while highlighting goes on. None: the usual one."""

    def text_selected(self) -> bool:
        """Text is selected, or being selected."""
        ...


PEEK_TIP = "Hold to see the answer"


def handle_tip() -> str:
    """The drag handle's tooltip, naming the keys that move a node without the mouse."""
    return f"Drag to move. {tip_keys('move_up')} / {tip_keys('move_down')} moves up or down."


def layout_text(text: str) -> str:
    """The text as a ``QTextLayout`` draws it: a newline (Shift+Enter) breaks the line.
    Every character keeps its place, so search spans still line up."""
    return text.replace("\n", "\u2028")


def _drawn_same(node: Node, old: Node) -> bool:
    """Whether a row draws ``node`` as it drew ``old``: its parent and position among
    siblings do not show in the row itself."""
    return (
        node.content == old.content
        and node.type is old.type
        and node.style == old.style
        and node.marks == old.marks
        and node.source_page == old.source_page
        and node.image_path == old.image_path
        and node.graph == old.graph
    )


class NodeRow(QWidget):
    def __init__(
        self,
        item: TreeNode,
        kind: RowKind,
        host: RowHost,
        *,
        indent: int = 0,
        text_size: int = 16,
        fonts: NoteFonts | None = None,
        show_page: bool = True,
        editing: bool = False,
        handles: bool = True,
        tags: TagMode = TagMode.HOVER,
        leading: float = LEADING,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._tags = tags
        self._leading = leading
        self._editing = editing
        self._handles = handles
        self._editor_active = False  # an inline editor covers the text
        self._changed = False  # differs from the saved note (edit mode)
        self._selected = False  # in the edit-mode selection
        self._band: NodeRow | None = None  # the row whose block tint or frame this row shares
        self._band_ends = (True, True)  # the band's rounded top and bottom are in this row
        self._item = item
        self._kind = kind
        self._host = host
        self._indent = indent
        self._callout: CalloutBox | None = None
        self._callout_ends = (False, False)  # the box's top and bottom edge are in this row
        self._show_page = show_page  # if it has one: a link can come and go (task 8.16)
        self._collapsed = False
        self._hidden_count = 0
        self._turn: float | None = None  # the chevron's angle while it turns (task 7.8)
        self._turn_from: float | None = None
        self._hover = False
        self._press_at: QPointF | None = None  # where the drag handle was pressed
        self._dragging = False  # moved past the drag distance since
        self._link_pressed: int | None = None  # the link the button went down on (9.9)
        self._peeking: int | None = None  # study mode: the blank whose eye is held down
        self._wants_edit = False  # double-clicked while reading: the button is still down
        self._focus_before: QWidget | None = None  # the focus as the pointer got to an eye
        self._highlights: list[tuple[int, int]] = []  # (start, length) in the text
        self._current_highlight: int | None = None  # index into _highlights
        self._text_part: tuple[int, int] | None = None  # selected while reading (task 9.28)
        self._study: Display | None = None  # study mode's text (task 6.17)
        self.blank_widget: QWidget | None = None  # the blank editor, while it sits here
        self._font = QFont(self.font())
        self._default_families = self._font.families() or [self._font.family()]
        self._fonts = fonts if fonts is not None else NoteFonts()
        self._font.setFamilies(self._fonts.families(self._default_families))
        self._tag_font = QFont(self.font())
        self._layout_cache: tuple[int, QTextLayout, float] | None = None
        self._heights: dict[int, float] = {}  # text height by text width
        self._panel: QWidget | None = None  # a widget shown under the content (task 7.24)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setMouseTracking(True)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.set_text_size(text_size)
        self._update_accessible()

    # State

    @property
    def item(self) -> TreeNode:
        return self._item

    @property
    def node_id(self) -> int:
        return self._item.node.id

    @property
    def kind(self) -> RowKind:
        return self._kind

    @property
    def indent(self) -> int:
        """How far the row is indented, in px (its level inside a card or under a line)."""
        return self._indent

    @property
    def text(self) -> str:
        return self._item.node.content

    @property
    def marks(self) -> Marks:
        """The text's bold, italic, code and formula spans (task 6.4)."""
        return self._item.node.marks

    @property
    def study(self) -> Display | None:
        """Study mode (task 6.17): what the row draws in place of its text."""
        return self._study

    def set_study(self, shown: Display | None) -> None:
        """Draw ``shown`` (study mode) in place of the text; None: the text again."""
        if shown == self._study:
            return
        self._study = shown
        self._forget_layout()
        self._update_accessible()
        self.updateGeometry()
        self.update()
        self.place_blank()

    @property
    def shown_text(self) -> str:
        """The text as drawn: study mode's, with its blanks, or the node's."""
        return self._study.text if self._study is not None else self.text

    def text_place(self, index: int) -> int:
        """A place in the text as a place in what is drawn (they differ in study mode)."""
        return self._study.place(index) if self._study is not None else index

    def _piece_rect(self, blank: int, piece: Piece) -> QRectF:
        shown = self._study
        span = shown.piece(blank, piece) if shown is not None else None
        if shown is None or span is None:
            return QRectF()
        start = to_qt(shown.text, span.start)
        return self.span_rect(start, to_qt(shown.text, span.end) - start)

    def cover_rect(self, blank: int) -> QRectF:
        """Study mode: where covered blank ``blank``'s typing area is drawn (null if it
        is not covered)."""
        return self._piece_rect(blank, Piece.COVER)

    def peek_rect(self, blank: int) -> QRectF:
        """Study mode: where covered blank ``blank``'s eye is drawn (null if none)."""
        return self._piece_rect(blank, Piece.PEEK)

    def _blank_under(self, point: QPointF, piece: Piece) -> int | None:
        shown = self._study
        if shown is None:
            return None
        for span in shown.spans:
            if span.piece is piece and self._piece_rect(span.blank, piece).contains(point):
                return span.blank
        return None

    def blank_at(self, point: QPointF) -> int | None:
        """Study mode: the covered blank whose typing area is under ``point``, if any."""
        return self._blank_under(point, Piece.COVER)

    def peek_at(self, point: QPointF) -> int | None:
        """Study mode: the covered blank whose eye is under ``point``, if any."""
        return self._blank_under(point, Piece.PEEK)

    def answer(self, blank: int) -> str:
        """The hidden text of blank ``blank``."""
        found = blanks(self.text, self.marks)
        return self.text[found[blank].start : found[blank].end] if blank < len(found) else ""

    def place_blank(self) -> None:
        """Keep the blank editor over its covered blank as the row is laid out again."""
        widget = self.blank_widget
        place = getattr(widget, "place", None)
        if widget is not None and widget.parentWidget() is self and callable(place):
            place()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self.place_blank()
        self.place_panel()

    # A panel under the content: the equation editor (task 7.24)

    @property
    def panel(self) -> QWidget | None:
        return self._panel

    def set_panel(self, panel: QWidget | None) -> None:
        """Show ``panel`` under the row's content, inside the row (None: no panel). The
        row grows to hold it; the caller keeps the panel and takes it back out."""
        if panel is self._panel:
            return
        self._panel = panel
        if panel is not None:
            if panel.parentWidget() is not self:
                panel.setParent(self)
            panel.show()
        self.updateGeometry()
        self.place_panel()
        self.update()

    def _panel_room(self, width: int) -> int:
        """The height the panel takes under the content, with the gap above it."""
        panel = self._panel
        if panel is None:
            return 0
        inner = self.panel_rect(width).width()
        height = panel.heightForWidth(inner) if panel.hasHeightForWidth() else -1
        return (height if height > 0 else panel.sizeHint().height()) + PANEL_GAP

    def panel_rect(self, width: int | None = None) -> QRect:
        """Where the panel goes: under the content, from the text's left edge (less the
        edit padding) to the row's right edge, at the bottom of the row."""
        width = self.width() if width is None else width
        left = self._indent + self._handle_space() + GUTTER
        inner = max(width - left - 8, 80)
        panel = self._panel
        if panel is None:
            return QRect(left, self.height(), inner, 0)
        height = panel.heightForWidth(inner) if panel.hasHeightForWidth() else -1
        height = height if height > 0 else panel.sizeHint().height()
        _, bottom = self._padding()
        return QRect(left, self.height() - bottom - height, inner, height)

    def place_panel(self) -> None:
        """Keep the panel at the bottom of the row as it is laid out again."""
        panel = self._panel
        if panel is not None and panel.parentWidget() is self:
            panel.setGeometry(self.panel_rect())

    @property
    def has_children(self) -> bool:
        return bool(self._item.children)

    @property
    def collapsed(self) -> bool:
        return self._collapsed

    @property
    def page(self) -> int | None:
        return self._item.node.source_page if self._show_page else None

    @property
    def editing(self) -> bool:
        """True in edit mode: the text is outlined and can be edited in place."""
        return self._editing

    @property
    def handles(self) -> bool:
        """True if the drag handle shows in edit mode."""
        return self._editing and self._handles

    @property
    def editor_active(self) -> bool:
        return self._editor_active

    def set_editor_active(self, active: bool) -> None:
        """An inline editor covers the text (or stopped covering it)."""
        if active != self._editor_active:
            self._editor_active = active
            self.update()

    @property
    def selected(self) -> bool:
        """Edit mode: the node is in the selection."""
        return self._selected and self._editing

    def set_selected(self, selected: bool) -> None:
        if selected != self._selected:
            self._selected = selected
            self._update_accessible()
            self.update()

    @property
    def band(self) -> NodeRow | None:
        """ "Select whole blocks": the row (maybe this one) whose block this row belongs
        to, or None. In edit mode the selected row, tinted with its block; when reading
        the focused row, framed with its block."""
        return self._band

    @property
    def in_block(self) -> bool:
        """Tinted or framed as part of another row's block, not as that row itself."""
        return self._band is not None and self._band is not self and not self.selected

    def set_band(self, root: NodeRow | None, *, top: bool = True, bottom: bool = True) -> None:
        """Tint (edit mode) or frame (reading) the row as part of ``root``'s block (None:
        no band). ``top`` and ``bottom`` say whether the band starts or ends here."""
        ends = (top, bottom)
        if root is not self._band or ends != self._band_ends:
            was = self.in_block
            self._band, self._band_ends = root, ends
            if self.in_block != was:
                self._update_accessible()
            self.update()

    @property
    def changed(self) -> bool:
        """Edit mode: the node (or one it hides) differs from the saved note."""
        return self._changed and self._editing

    def set_changed(self, changed: bool) -> None:
        if changed != self._changed:
            self._changed = changed
            self._update_accessible()
            self.update()

    def changed_rect(self) -> QRectF:
        outline = self.outline_rect()
        return QRectF(
            outline.left() + 3, outline.top() + 6, CHANGED_BAR_WIDTH, max(outline.height() - 12, 4)
        )

    def set_node(self, node: Node) -> None:
        """Show the node's new text (typed in edit mode). Its place, type and children
        stay as they are."""
        if node == self._item.node:
            return
        old = self._item.node
        self._item.node = node
        self._node_changed(old)
        if node.style.size != old.style.size:
            self.set_text_size(self._base_size)
        self._forget_layout()
        self._update_accessible()
        self.updateGeometry()
        self.update()

    def set_place(self, item: TreeNode, kind: RowKind, indent: int) -> bool:
        """Show ``item``, the same node in a tree drawn again in place (task 7.18), as
        ``kind`` at ``indent``: its text, style, children and place may all have changed.
        What the page keeps on the row (selection, marks, matches) is the page's to set.
        False if the row looks as it did."""
        old, had_children = self._item.node, bool(self._item.children)
        node = item.node
        relook = kind is not self._kind or node.style.size != old.style.size
        drawn = _drawn_same(node, old)  # a sibling's move changes only its position
        same = (
            not relook and drawn and indent == self._indent and had_children == bool(item.children)
        )
        self._item, self._kind, self._indent = item, kind, indent
        if same:
            return False
        if not drawn:
            self._node_changed(old)
        if relook:
            self.set_text_size(self._base_size)
        self._forget_layout()
        self._update_accessible()
        self.updateGeometry()
        self.update()
        return True

    @property
    def callout(self) -> CalloutBox | None:
        return self._callout

    def set_callout(self, box: CalloutBox | None, *, top: bool, bottom: bool) -> bool:
        """The callout the row is in, and whether it is the first (``top``) and the last row
        shown in it: a box the rows paint needs room there. False if nothing changed."""
        ends = (top, bottom)
        if box == self._callout and ends == self._callout_ends:
            return False
        self._callout, self._callout_ends = box, ends
        self._update_accessible()
        self.updateGeometry()
        self.update()
        return True

    def _node_changed(self, old: Node) -> None:
        """The node shown changed from ``old`` (already in ``item``): for subclasses that
        keep something read from it."""

    def badge(self) -> str:
        """The ``[+N]`` badge, or "" while expanded."""
        return badge_text(self._hidden_count) if self._collapsed else ""

    def page_tag(self) -> str:
        """The page tag's text, or "" if the node has no page to show."""
        page = self.page
        return "" if page is None else page_tag_text(page)

    def tag_visible(self) -> bool:
        if self._tags is TagMode.NEVER or not self.page_tag():
            return False
        return self._tags is TagMode.ALWAYS or self._hover or self.hasFocus()

    @property
    def tag_mode(self) -> TagMode:
        return self._tags

    def set_tag_mode(self, mode: TagMode) -> None:
        if mode is not self._tags:
            self._tags = mode
            self._forget_layout()
            self.updateGeometry()
            self.update()

    @property
    def line_spacing(self) -> float:
        """Extra space between lines, times the font size."""
        return self._leading

    def set_line_spacing(self, leading: float) -> None:
        if leading != self._leading:
            self._leading = leading
            self._forget_layout()
            self.updateGeometry()
            self.update()

    def restyle(self) -> None:
        """The theme changed: lay the text out again in the new colours."""
        self._forget_layout()
        self.update()

    def chevron_visible(self) -> bool:
        return self.has_children and (self._collapsed or self._hover or self.hasFocus())

    def turn_chevron_from(self, collapsed: bool) -> None:
        """Before folding or unfolding: the chevron turns from where it points now
        (``collapsed``: right), once ``turn_chevron`` is called (task 7.8)."""
        self._turn_from = 0.0 if collapsed else 90.0

    def turn_chevron(self) -> None:
        """After folding or unfolding: the chevron turns to point the new way."""
        start, self._turn_from = self._turn_from, None
        end = 0.0 if self._collapsed else 90.0
        if start is None or start == end or not motion.slides():
            return

        def step(t: float) -> None:
            self._turn = motion.lerp(start, end, t)
            self.update()

        def done() -> None:
            self._turn = None
            self.update()

        motion.tween(self, motion.MEDIUM_MS, step, done, key="chevron", name="chevron")

    def set_collapsed(self, collapsed: bool, hidden_count: int) -> bool:
        """False if it was so already."""
        if (collapsed, hidden_count) == (self._collapsed, self._hidden_count):
            return False
        self._collapsed, self._hidden_count = collapsed, hidden_count
        self._forget_layout()
        self._update_accessible()
        self.updateGeometry()
        self.update()
        return True

    @property
    def highlights(self) -> list[tuple[int, int]]:
        """The search matches shown, as ``(start, length)`` in the text."""
        return list(self._highlights)

    @property
    def current_highlight(self) -> int | None:
        """Which of ``highlights`` is the current match, if one here is."""
        return self._current_highlight

    @property
    def holds_current_match(self) -> bool:
        """True while the current search match is in this row: the row is tinted."""
        return self._current_highlight is not None

    def set_highlights(self, spans: Sequence[tuple[int, int]], current: int | None = None) -> None:
        """Show search matches; ``current`` indexes the one Enter went to, and tints the
        row. No spans clears them. The text is not laid out again: only painted."""
        spans = list(spans)
        if current is not None and not 0 <= current < len(spans):
            current = None
        if (spans, current) == (self._highlights, self._current_highlight):
            return
        self._highlights, self._current_highlight = spans, current
        self._update_accessible()
        self.update()

    # Text selected while reading (task 9.28)

    @property
    def text_part(self) -> tuple[int, int] | None:
        """The part of the text that is selected: (start, end)."""
        return self._text_part

    def set_text_part(self, part: tuple[int, int] | None) -> None:
        if part != self._text_part:
            self._text_part = part
            self.update()

    def index_at(self, point: QPointF) -> int:
        """The place in the text nearest to ``point`` (row coordinates)."""
        layout, _ = self._text_layout(self._text_width(self.width()))
        return _index_in(layout, point - self._text_origin(), self.text)

    def caret_rect(self, index: int) -> QRectF:
        """Just after the character before ``index``: no width, as tall as its line."""
        layout, _ = self._text_layout(self._text_width(self.width()))
        return _caret_in(layout, self.text, index).translated(self._text_origin())

    def on_text(self, point: QPointF) -> bool:
        """Whether ``point`` is on a line of text, not beside or past it."""
        layout, _ = self._text_layout(self._text_width(self.width()))
        return bool(self.text) and _on_line(layout, point - self._text_origin())

    def link_at(self, point: QPointF) -> int | None:
        """The link under ``point``: the id of the row it leads to. None in a covered blank."""
        links = link_marks(self.marks)
        if not links:
            return None
        layout, _ = self._text_layout(self._text_width(self.width()))
        text, inner = self.shown_text, point - self._text_origin()
        covered = blanks(self.text, self.marks) if self._study is not None else []
        for start, end, target in links:
            if any(blank.start < end and start < blank.end for blank in covered):
                continue
            first, last = to_qt(text, self.text_place(start)), to_qt(text, self.text_place(end))
            for index in range(layout.lineCount()):
                line = layout.lineAt(index)
                a = max(first, line.textStart())
                b = min(last, line.textStart() + line.textLength())
                if a < b and line.y() <= inner.y() < line.y() + line.height():
                    x1, x2 = sorted((_cursor_x(line, a), _cursor_x(line, b)))
                    if x1 <= inner.x() < x2:
                        return target
        return None

    def set_text_size(self, size: int) -> None:
        self._base_size = size
        scale, weight, _, _ = ROW_LOOK[self._kind]
        scale *= size_scale(self._item.node.style.size)
        self._font.setPixelSize(max(round(size * scale), 8))
        self._font.setWeight(weight)
        self._tag_font.setPixelSize(TAG_FONT_PX)
        self._forget_layout()
        self.updateGeometry()
        self.update()

    @property
    def fonts(self) -> NoteFonts:
        return self._fonts

    def set_fonts(self, fonts: NoteFonts) -> None:
        """Draw the text in ``fonts``. Size and weight stay."""
        if fonts == self._fonts:
            return
        self._fonts = fonts
        self._font.setFamilies(fonts.families(self._default_families))
        self._forget_layout()
        self.updateGeometry()
        self.update()

    def _forget_layout(self) -> None:
        self._layout_cache = None
        self._heights = {}

    def _update_accessible(self) -> None:
        # In study mode a covered blank is read as "blank", never as its answer.
        name = self._study.spoken() if self._study is not None else self.text
        self.setAccessibleName(name or self._kind.value)
        parts = []
        if self._collapsed:
            parts.append(f"collapsed, {self._hidden_count} hidden")
        elif self.has_children:
            parts.append("expanded")
        if self.is_card:
            parts.append("flashcard")
        if self._shows_callout_icon and self._callout is not None:
            parts.append(f"{callout_label(self._callout.preset)} callout")
        if self.page is not None:
            parts.append(f"page {self.page}")
        if self.holds_current_match:
            parts.append("current search match")
        if self.selected:
            parts.append("selected")
        elif self.in_block:
            parts.append("in a selected block" if self._editing else "in the focused block")
        if self.changed:
            parts.append("changed since the last save")
        self.setAccessibleDescription(", ".join(parts))

    # Geometry

    def _handle_space(self) -> int:
        return HANDLE_SPACE if self._editing else 0

    def _text_left(self) -> int:
        return self._indent + self._handle_space() + GUTTER + (EDIT_PAD_X if self._editing else 0)

    def _text_width(self, width: int) -> float:
        right = TAG_SPACE if self.page is not None and self._tags is not TagMode.NEVER else 8
        if self._editing:
            right += EDIT_PAD_X
        if self.is_card:
            right += CARD_MARK_GAP + CARD_MARK
        return max(float(width - self._text_left() - right), 40.0)

    @property
    def _shows_callout_icon(self) -> bool:
        return self._callout is not None and self._callout.root_id == self.node_id

    def _callout_room(self) -> tuple[int, int]:
        """The room above and below the row for the edges of a callout's box."""
        if self._callout is None or self._callout.left is None:
            return 0, 0
        top, bottom = self._callout_ends
        room = CALLOUT_GAP + CALLOUT_PAD
        return room * int(top), room * int(bottom)

    def callout_rect(self) -> QRectF:
        """This row's part of the callout's box, if the rows paint it. Where the box goes on
        in the next or previous row it runs past this row's edge, clipped there."""
        box = self._callout
        if box is None or box.left is None:
            return QRectF()
        first, last = self._callout_ends
        top = float(CALLOUT_GAP) if first else -2 * CALLOUT_RADIUS
        bottom = self.height() - CALLOUT_GAP if last else self.height() + 2 * CALLOUT_RADIUS
        return QRectF(box.left, top, self.width() - box.left, bottom - top)

    def callout_icon_rect(self) -> QRectF:
        """The preset's icon, on the callout's first row; empty on the others."""
        box = self._callout
        if box is None or not self._shows_callout_icon:
            return QRectF()
        left = float((box.left or 0) + CALLOUT_ICON_LEFT)
        middle = self._first_line_box().center().y()
        return QRectF(left, middle - ICON_SIZE / 2, ICON_SIZE, ICON_SIZE)

    def _padding(self) -> tuple[int, int]:
        _, _, top, bottom = ROW_LOOK[self._kind]
        above, below = self._callout_room()
        top, bottom = top + above, bottom + below
        if self._editing:
            return top + EDIT_PAD_Y, bottom + EDIT_PAD_Y
        return top, bottom

    def outline_rect(self) -> QRectF:
        """Edit mode: the dashed outline around the text."""
        left = self._text_left() - EDIT_PAD_X
        above, below = self._callout_room()
        height = self.height() - 4.0 - above - below
        return QRectF(left, 2.0 + above, max(self.width() - left - 4.0, 10.0), height)

    def handle_rect(self) -> QRectF:
        """Edit mode: the drag handle, left of the chevron."""
        line = self._first_line_box()
        return QRectF(self._indent, line.center().y() - 8, HANDLE_SPACE, 16)

    def on_handle(self, point: QPointF) -> bool:
        """True if ``point`` is on the drag handle (shown in edit mode)."""
        return self.handles and self.handle_rect().adjusted(-2, -4, 2, 4).contains(point)

    @property
    def dragging(self) -> bool:
        return self._dragging

    def end_drag(self) -> None:
        """Forget the press on the handle: the drag is over or was cancelled."""
        self._press_at, self._dragging = None, False
        self.unsetCursor()

    def editor_rect(self) -> QRectF:
        """Where an inline editor goes: over the text, as wide as the text may run."""
        origin = self._text_origin()
        width = self._text_width(self.width())
        if self._kind is RowKind.CHIP:
            width -= 2 * CHIP_PAD_X
        _, height = self._text_layout(self._text_width(self.width()))
        if self._kind is RowKind.CHIP:
            height -= 2 * CHIP_PAD_Y
        return QRectF(origin.x(), origin.y(), max(width, 10.0), height)

    @property
    def text_font(self) -> QFont:
        return QFont(self._font)

    @property
    def leading(self) -> int:
        """Extra space between lines of text, in pixels."""
        return round(self._font.pixelSize() * self._leading)

    def text_colour(self) -> QColor:
        return self._text_colour()

    def _text_layout(self, width: float) -> tuple[QTextLayout, float]:
        """The laid-out text (with the badge) and its height, for a text area ``width``."""
        key = round(width)
        if self._layout_cache is not None and self._layout_cache[0] == key:
            return self._layout_cache[1], self._layout_cache[2]
        text = layout_text(self.shown_text)
        badge = self.badge()
        full = f"{text}  {badge}" if badge and text else (badge or text)
        layout = QTextLayout(full, self._font)
        option = QTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        layout.setTextOption(option)
        # layout_text keeps every place
        shown = self._study
        formats = (
            study_ranges(
                self.text,
                self.marks,
                shown,
                tint=self._editing,
                broken=self._host.link_broken,
            )
            if shown is not None
            else format_ranges(
                self.text, self.marks, tint=self._editing, broken=self._host.link_broken
            )
        )
        formats = [*language_ranges(text, self._fonts, self.text), *formats]
        if badge:
            muted = QTextCharFormat()
            muted.setForeground(QColor(current_tokens().text_muted))
            muted.setFontWeight(QFont.Weight.Normal)
            span = QTextLayout.FormatRange()
            span.start, span.length, span.format = len(full) - len(badge), len(badge), muted
            formats.append(span)
        if formats:
            layout.setFormats(formats)
        if self._kind is RowKind.CHIP:
            width -= 2 * CHIP_PAD_X
        leading = round(self._font.pixelSize() * self._leading)
        y = 0.0
        layout.beginLayout()
        while True:
            line = layout.createLine()
            if not line.isValid():
                break
            # As QTextDocument (the inline editor) does: the font's own line gap counts,
            # else lines mixing scripts (CJK with Latin punctuation) grow taller on editing.
            line.setLeadingIncluded(True)
            line.setLineWidth(max(width, 10.0))
            # Half the leading above the line, in whole pixels: the inline editor can only
            # match whole pixels (QTextDocument rounds its margins).
            line.setPosition(QPointF(0, y + leading // 2))
            y += line.height() + leading
        layout.endLayout()
        if y == 0:  # empty text: still one line high
            y = QFontMetricsF(self._font).height() + leading
        if self._kind is RowKind.CHIP:
            y += 2 * CHIP_PAD_Y
        self._layout_cache = (key, layout, y)
        if len(self._heights) > 8:
            self._heights.clear()
        self._heights[key] = y
        return layout, y

    def _text_height(self, width: float) -> float:
        """The height of the text laid out ``width`` wide, without keeping the layout."""
        known = self._heights.get(round(width))
        return known if known is not None else self._text_layout(width)[1]

    def _content_height(self, width: int) -> float:
        return self._text_height(self._text_width(width))

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        top, bottom = self._padding()
        return round(top + self._content_height(width) + bottom + 0.5) + self._panel_room(width)

    def sizeHint(self) -> QSize:
        # Box layouts ask heightForWidth(sizeHint().width()): use the width the row has (the
        # view sizes rows before they are laid out), so no extra width gets laid out.
        width = max(self.width(), 100)
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:
        return QSize(GUTTER + 80, 16)

    def _first_line_box(self) -> QRectF:
        """Where the first line of text sits: chevron and tag centre on it."""
        top, _ = self._padding()
        layout, _ = self._text_layout(self._text_width(self.width()))
        height = layout.lineAt(0).height() if layout.lineCount() else 20.0
        if self._kind is RowKind.CHIP:
            top += CHIP_PAD_Y
        leading = round(self._font.pixelSize() * self._leading)
        return QRectF(0, top + leading // 2, self.width(), height)

    def chevron_rect(self) -> QRectF:
        line = self._first_line_box()
        size = 16.0
        left = self._indent + self._handle_space() + (GUTTER - size) / 2
        return QRectF(left, line.center().y() - size / 2, size, size)

    def _text_origin(self) -> QPointF:
        """Where the text layout is drawn, in row coordinates."""
        top, _ = self._padding()
        left = float(self._text_left())
        if self._kind is RowKind.CHIP:
            return QPointF(left + CHIP_PAD_X, top + CHIP_PAD_Y)
        return QPointF(left, top)

    def span_rect(self, start: int, length: int) -> QRectF:
        """Where ``length`` characters from ``start`` are drawn, in row coordinates. A span
        that wraps gives its part on the first line."""
        layout, _ = self._text_layout(self._text_width(self.width()))
        end = min(start + length, len(layout.text()))
        line = layout.lineForTextPosition(start)
        if not line.isValid() or end <= start:
            return QRectF()
        end = min(end, line.textStart() + line.textLength())
        x1, x2 = _cursor_x(line, start), _cursor_x(line, end)
        origin = self._text_origin()
        return QRectF(origin.x() + x1, origin.y() + line.y(), x2 - x1, line.height())

    def badge_rect(self) -> QRectF:
        badge = self.badge()
        if not badge:
            return QRectF()
        layout, _ = self._text_layout(self._text_width(self.width()))
        return self.span_rect(len(layout.text()) - len(badge), len(badge))

    @property
    def is_card(self) -> bool:
        """The row is a flashcard (task 8.8), with an answer under it."""
        return self._item.node.style.card is True and self.has_children

    def card_rect(self) -> QRectF:
        """The mark of a flashcard: after the end of its text, or while it is typed in,
        right of the text's room, so it does not move with every letter."""
        if not self.is_card:
            return QRectF()
        layout, _ = self._text_layout(self._text_width(self.width()))
        origin = self._text_origin()
        line = layout.lineAt(max(layout.lineCount() - 1, 0))
        if line.isValid():
            right, middle = line.naturalTextWidth(), line.y() + line.height() / 2
        else:
            right, middle = 0.0, QFontMetricsF(self._font).height() / 2
        x = self.editor_rect().right() if self._editor_active else origin.x() + right
        if self._kind is RowKind.CHIP:
            x += CHIP_PAD_X
        top = origin.y() + middle - CARD_MARK / 2
        return QRectF(x + CARD_MARK_GAP, top, CARD_MARK, CARD_MARK)

    def _paint_card_mark(self, painter: QPainter) -> None:
        look = icon("cards", current_tokens().accent, CARD_MARK)
        painter.drawPixmap(self.card_rect().topLeft(), look.pixmap(CARD_MARK, CARD_MARK))

    def tag_rect(self) -> QRectF:
        if self.page is None:
            return QRectF()
        metrics = QFontMetricsF(self._tag_font)
        width = metrics.horizontalAdvance(self.page_tag()) + 14
        height = metrics.height() + 6
        line = self._first_line_box()
        return QRectF(self.width() - width - 6, line.center().y() - height / 2, width, height)

    # Painting

    def paintEvent(self, event: QPaintEvent) -> None:
        tokens = current_tokens()
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self._callout is not None:
                self._paint_callout(painter, self._callout)
            if self.holds_current_match:
                self._paint_match_tint(painter)
            if self._editing:
                if self.band is not None:
                    self._paint_band(painter)
                elif self.selected:
                    self._paint_selected(painter)
                self._paint_outline(painter)
                if self.changed:
                    self._paint_changed(painter)
            elif (self.band is not None or self.hasFocus()) and not self._host.text_selected():
                ring = QPen(QColor(tokens.accent), 1.5)
                painter.setPen(ring)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(self.band_rect(), ROW_RADIUS, ROW_RADIUS)
            self._paint_content(painter)
            if self.is_card:
                self._paint_card_mark(painter)
            if self.chevron_visible():
                self._paint_chevron(painter)
            if self.handles:
                self._paint_handle(painter)
            if self.tag_visible():
                self._paint_tag(painter)
        finally:
            painter.end()

    def _paint_callout(self, painter: QPainter, box: CalloutBox) -> None:
        tokens = current_tokens()
        if box.left is not None:
            paint_box(painter, self.callout_rect(), box.preset, tokens, CALLOUT_RADIUS)
        if self._shows_callout_icon:
            look = icon(CALLOUT_ICONS[box.preset], tone(tokens, box.preset), ICON_SIZE)
            painter.drawPixmap(
                self.callout_icon_rect().topLeft(), look.pixmap(ICON_SIZE, ICON_SIZE)
            )

    def event(self, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.ToolTip
            and isinstance(event, QHelpEvent)
            and self._callout is not None
            and self.callout_icon_rect().contains(QPointF(event.pos()))
        ):
            QToolTip.showText(event.globalPos(), callout_label(self._callout.preset), self)
            return True
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            target = self.link_at(QPointF(event.pos()))
            tip = self._host.link_tip(target) if target is not None else ""
            if tip:
                QToolTip.showText(event.globalPos(), tip, self)
                return True
        return super().event(event)

    @property
    def outline(self) -> Outline:
        """Edit mode: solid accent while typing in the row, a muted dashed ring while it
        only has keyboard focus (still there after Escape clears the selection), else the
        plain dashed outline."""
        if self._editor_active:
            return Outline.TYPING
        if self.hasFocus():
            return Outline.FOCUS
        return Outline.IDLE

    def _paint_outline(self, painter: QPainter) -> None:
        tokens = current_tokens()
        outline = self.outline
        if outline is Outline.TYPING:
            pen = QPen(QColor(tokens.accent), 1.5)
        elif outline is Outline.FOCUS:
            pen = QPen(QColor(tokens.text_muted), 1.25, Qt.PenStyle.DashLine)
            pen.setDashPattern([3.0, 3.0])
        else:
            pen = QPen(QColor(tokens.border), 1.0, Qt.PenStyle.DashLine)
            pen.setDashPattern([3.0, 3.0])
            # One device pixel: at a scaled display (125%) a dashed 1 px pen loses Qt's
            # fast path and costs about 1.6 ms a row, a whole page 20 ms (task 7.18).
            pen.setCosmetic(True)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(
            self.outline_rect().adjusted(0.5, 0.5, -0.5, -0.5), ROW_RADIUS, ROW_RADIUS
        )

    def _paint_selected(self, painter: QPainter) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(current_tokens().accent_soft))
        painter.drawRoundedRect(self.outline_rect(), ROW_RADIUS, ROW_RADIUS)

    def _band_base(self) -> QRectF:
        """The shape a band follows in this row: the edit outline, or the focus ring."""
        if self._editing:
            return self.outline_rect()
        above, below = self._callout_room()
        return QRectF(self.rect()).adjusted(1, 1 + above, -1, -1 - below)

    def band_rect(self) -> QRectF:
        """This row's part of its block's tint (edit mode) or frame (reading); without a
        band, the row's own outline or focus ring. It starts at the block's first row's
        left edge; where the band runs on into the next or previous row, it runs past
        this row's edge (and is clipped there), so the rows join into one shape."""
        root = self.band
        outline = self._band_base()
        if root is None:
            return outline
        root_left = root._band_base().left()
        left = self.mapFromGlobal(root.mapToGlobal(QPointF(root_left, 0.0))).x()
        left = min(max(left, 0.0), outline.left())
        top_end, bottom_end = self._band_ends
        top = outline.top() if top_end else -BAND_OVERRUN
        bottom = outline.bottom() if bottom_end else self.height() + BAND_OVERRUN
        return QRectF(left, top, outline.right() - left, bottom - top)

    def _paint_band(self, painter: QPainter) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(current_tokens().accent_soft))
        painter.drawRoundedRect(self.band_rect(), ROW_RADIUS, ROW_RADIUS)

    def _paint_changed(self, painter: QPainter) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(current_tokens().changed_mark))
        radius = CHANGED_BAR_WIDTH / 2
        painter.drawRoundedRect(self.changed_rect(), radius, radius)

    def _paint_handle(self, painter: QPainter) -> None:
        """Six dots: a grip to drag the node by."""
        rect = self.handle_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(current_tokens().text_muted))
        c = rect.center()
        for dx in (-2.5, 2.5):
            for dy in (-5.0, 0.0, 5.0):
                painter.drawEllipse(QPointF(c.x() + dx, c.y() + dy), 1.2, 1.2)

    def match_tint_rect(self) -> QRectF:
        """The tinted area of the row holding the current match: from its indent on."""
        above, below = self._callout_room()
        return QRectF(self.rect()).adjusted(self._indent, above, 0, -below)

    def _paint_match_tint(self, painter: QPainter) -> None:
        tokens = current_tokens()
        area = self.match_tint_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.accent_soft))
        painter.drawRoundedRect(area, ROW_RADIUS, ROW_RADIUS)
        bar = QRectF(area.left(), area.top() + 4, MATCH_BAR_WIDTH, max(area.height() - 8, 4))
        painter.setBrush(QColor(tokens.accent))
        painter.drawRoundedRect(bar, MATCH_BAR_WIDTH / 2, MATCH_BAR_WIDTH / 2)

    def _text_colour(self) -> QColor:
        tokens = current_tokens()
        chosen = note_colour(tokens, self._item.node.style.colour)
        if chosen is not None:
            return QColor(chosen)
        if self._kind is RowKind.BLOCK_TITLE and self._callout is None:
            return QColor(tokens.accent)
        if self._kind in (RowKind.CHIP, RowKind.IMAGE):
            return QColor(tokens.text_muted)
        return QColor(tokens.text)

    def _paint_content(self, painter: QPainter) -> None:
        self._paint_text(painter, self._padding()[0])

    def _paint_text(self, painter: QPainter, top: float) -> None:
        tokens = current_tokens()
        width = self._text_width(self.width())
        layout, height = self._text_layout(width)
        left = float(self._text_left())
        if self._kind is RowKind.CHIP:
            lines = (layout.lineAt(i) for i in range(layout.lineCount()))
            natural = max((line.naturalTextWidth() for line in lines), default=0.0)
            chip = QRectF(left, top, min(natural + 2 * CHIP_PAD_X, width), height)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.surface_raised))
            painter.drawRoundedRect(chip, height / 2, height / 2)
            left += CHIP_PAD_X
            top += CHIP_PAD_Y
        if self._editor_active:
            return  # the inline editor shows the text
        painter.setPen(self._text_colour())
        layout.draw(painter, QPointF(left, top), self._highlight_ranges())
        if self._study is not None:
            self._paint_peeks(painter)

    def _paint_peeks(self, painter: QPainter) -> None:
        """Study mode: an eye at the end of each covered block."""
        shown = self._study
        if shown is None:
            return
        colour = current_tokens().text
        for span in shown.spans:
            if span.piece is not Piece.PEEK:
                continue
            rect = self.peek_rect(span.blank)
            size = max(min(round(rect.height()) - 4, 18), 10)
            pixmap = icon("eye", colour, size).pixmap(size, size)
            x = rect.center().x() - size / 2
            y = rect.center().y() - size / 2
            painter.drawPixmap(QPointF(x, y), pixmap)

    def _highlight_ranges(self) -> list[QTextLayout.FormatRange]:
        """The search matches as selections drawn over the laid-out text."""
        tokens = current_tokens()
        size = len(self.text)
        ranges = []
        for index, (start, length) in enumerate(self._highlights):
            length = min(length, size - start)
            start = self.text_place(start)  # study mode moves text after a blank
            if start < 0 or length <= 0:
                continue
            look = QTextCharFormat()
            if index == self._current_highlight:
                look.setBackground(QColor(tokens.match_current_bg))
                look.setForeground(QColor(tokens.on_match_current))
            else:
                look.setBackground(QColor(tokens.match_bg))
            span = QTextLayout.FormatRange()
            span.start, span.length, span.format = start, length, look
            ranges.append(span)
        if self._text_part is not None and self._study is None:
            ranges.append(selected_range(self.text, *self._text_part))
        return ranges

    def _paint_chevron(self, painter: QPainter) -> None:
        rect = self.chevron_rect()
        colour = QColor(current_tokens().text_muted)
        pen = QPen(colour, 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        c = rect.center()
        # Pointing right when collapsed, turned a quarter to point down when open; part
        # way while it turns (task 7.8).
        angle = self._turn if self._turn is not None else (0.0 if self._collapsed else 90.0)
        path = QPainterPath()
        path.moveTo(-2.5, -5)
        path.lineTo(2.5, 0)
        path.lineTo(-2.5, 5)
        painter.save()
        painter.translate(c)
        painter.rotate(angle)
        painter.drawPath(path)
        painter.restore()

    def _paint_tag(self, painter: QPainter) -> None:
        tokens = current_tokens()
        rect = self.tag_rect()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.surface_raised))
        painter.drawRoundedRect(rect, rect.height() / 2, rect.height() / 2)
        painter.setPen(QColor(tokens.text_muted))
        painter.setFont(self._tag_font)
        painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, self.page_tag())

    # Input

    def _hit(self, point: QPointF) -> str:
        if self.has_children and self.chevron_rect().adjusted(-4, -4, 4, 4).contains(point):
            return "toggle"
        if self._collapsed and self.badge_rect().adjusted(-2, -2, 2, 2).contains(point):
            return "toggle"
        tagged = self.page is not None and self.tag_visible() and self._host.pages_open()
        if tagged and self.tag_rect().contains(point):
            return "page"
        return ""

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        if self.on_handle(event.position()) and not select_mode(event.modifiers()):
            self._press_at = event.position()
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            self._host.grab_row(self)
            event.accept()
            return
        hit = self._hit(event.position())
        mode = select_mode(event.modifiers()) if self._editing else None
        peek = self.peek_at(event.position()) if not hit else None
        if peek is not None:
            # Study mode: the answer shows only while the eye is held down. Revealing
            # for good is Escape in the blank, or Reveal all.
            self._peeking = peek
            self._host.blank_peeked(self, self._focus_before)
            self._show_answer(peek)
            event.accept()
            return
        blank = self.blank_at(event.position()) if not hit else None
        if blank is not None:
            self._host.blank_clicked(self, blank)
            event.accept()
            return
        link = self.link_at(event.position()) if not hit else None
        if self._editing:  # a click there is for typing: Ctrl/Cmd+click follows a link
            link = link if mode is SelectMode.TOGGLE else None
        self._link_pressed = link
        if self._editing and link is not None:
            event.accept()
            return
        if mode is not None and hit != "toggle":
            self._host.select_row(self, mode)
            event.accept()
            return
        self.setFocus(Qt.FocusReason.MouseFocusReason)
        if hit == "toggle":
            self._host.toggle(self.node_id)
        elif hit == "page":
            self._host.open_page(self.node_id)
        elif self._editing:
            self._host.edit_row(self, event.position())
        else:
            self._host.press_text(event.globalPosition())
        event.accept()

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        at = event.position()
        plain = event.button() == Qt.MouseButton.LeftButton and not self._hit(at)
        free = plain and not self._editing and self.blank_at(at) is None
        super().mouseDoubleClickEvent(event)  # as a press
        self._wants_edit = free and self.link_at(at) is None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._host.move_text(event.globalPosition(), event.buttons()):
            event.accept()
            return
        press = self._press_at
        if press is not None:
            far = (event.position() - press).manhattanLength()
            if self._dragging or far >= QApplication.startDragDistance():
                self._dragging = True
                self._host.drag_row(self, event.globalPosition())
            event.accept()
            return
        if self._peeking is not None:
            event.accept()  # the eye is held: the answer stays up until it is let go
            return
        peek = self.peek_at(event.position())
        if peek is not None:
            # Qt moves the focus before a press arrives: note where it is now, so
            # pressing the eye can give it back (to the blank being typed, say).
            self._focus_before = QApplication.focusWidget()
            self.setCursor(Qt.CursorShape.PointingHandCursor)
            self.setToolTip(PEEK_TIP)
        elif self.on_handle(event.position()):
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.setToolTip(handle_tip())
        else:
            over = self.link_at(event.position())
            if self._editing and select_mode(event.modifiers()) is not SelectMode.TOGGLE:
                over = None
            hand = bool(self._hit(event.position())) or (
                over is not None and bool(self._host.link_tip(over))
            )
            shape = Qt.CursorShape.PointingHandCursor if hand else Qt.CursorShape.ArrowCursor
            if not hand and self.blank_at(event.position()) is not None:
                shape = Qt.CursorShape.IBeamCursor  # study mode: type in the blank
            text = None if hand else self._host.text_cursor(self.on_text(event.position()))
            self.setCursor(text if text is not None else QCursor(shape))
            self.setToolTip("")
        super().mouseMoveEvent(event)

    def _show_answer(self, blank: int) -> None:
        """Show covered blank ``blank``'s answer just below its eye."""
        rect = self.peek_rect(blank)
        below = self.mapToGlobal(rect.bottomLeft().toPoint())
        QToolTip.showText(below, self.answer(blank), self)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._peeking is not None and event.button() == Qt.MouseButton.LeftButton:
            self._peeking = None
            QToolTip.hideText()
            event.accept()
            return
        if self._wants_edit:  # now, as letting go would hide the hint
            self._wants_edit = False
            self._host.edit_wanted()
        if event.button() == Qt.MouseButton.LeftButton:
            pressed, self._link_pressed = self._link_pressed, None
            held = self._host.release_text()
            # A click on a link follows it; a drag that started on one selected its text.
            if pressed is not None and not self._host.text_selected():
                if self.link_at(event.position()) == pressed:
                    self._host.follow_link(self, pressed)
                event.accept()
                return
            if held:
                event.accept()
                return
        if self._press_at is None or event.button() != Qt.MouseButton.LeftButton:
            super().mouseReleaseEvent(event)
            return
        dragging = self._dragging
        self.end_drag()
        if dragging:
            self._host.drop_row(self, event.globalPosition())
        event.accept()

    def set_drag_cursor(self, allowed: bool) -> None:
        """While dragging: a closed hand over a place the drop may go, else "no"."""
        shape = Qt.CursorShape.ClosedHandCursor if allowed else Qt.CursorShape.ForbiddenCursor
        self.setCursor(QCursor(shape))

    def enterEvent(self, event: object) -> None:
        self._hover = True
        self.update()

    def leaveEvent(self, event: object) -> None:
        self._hover = False
        self.unsetCursor()
        self.update()

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        self.update()
        self._host.focus_changed(self)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        super().focusOutEvent(event)
        self.update()
        self._host.focus_changed(self)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        if key == Qt.Key.Key_Escape and self._press_at is not None:
            self.end_drag()
            self._host.cancel_drag()
            event.accept()
            return
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        plain = not mods
        if (
            self._editing
            and mods == Qt.KeyboardModifier.ShiftModifier
            and key in (Qt.Key.Key_Up, Qt.Key.Key_Down)
        ):
            self._host.extend_focus(self, -1 if key == Qt.Key.Key_Up else 1)
            event.accept()
            return
        if not plain:
            super().keyPressEvent(event)
            return
        if self._editing and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2):
            self._host.edit_row(self, None)
        elif self._editing and key == Qt.Key.Key_Escape:
            if not self._host.escape_row(self):
                event.ignore()
                return
        elif key == Qt.Key.Key_Space and self.has_children:
            self._host.toggle(self.node_id)
        elif key == Qt.Key.Key_Left:
            if self.has_children and not self._collapsed:
                self._host.toggle(self.node_id)
            else:
                self._host.focus_parent(self)
        elif key == Qt.Key.Key_Right:
            if self._collapsed:
                self._host.toggle(self.node_id)
            elif self.has_children:
                self._host.focus_first_child(self)
        elif (
            key in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
            and self.page is not None
            and self._host.pages_open()
        ):
            self._host.open_page(self.node_id)
        elif key == Qt.Key.Key_Up:
            self._host.move_focus(self, -1)
        elif key == Qt.Key.Key_Down:
            self._host.move_focus(self, 1)
        else:
            super().keyPressEvent(event)
            return
        event.accept()


def _cursor_x(line: object, position: int) -> float:
    """``QTextLine.cursorToX``: PySide6 returns the x alone or with the position."""
    result = line.cursorToX(position)  # type: ignore[attr-defined]
    return float(result[0] if isinstance(result, tuple) else result)


def _index_in(layout: QTextLayout, point: QPointF, text: str) -> int:
    """The place in ``text``, laid out in ``layout`` (perhaps with a badge after it), nearest
    to ``point``: in the first or last line if it is above or below them all."""
    count = layout.lineCount()
    if not count:
        return 0
    at = next((i for i in range(count - 1) if point.y() < layout.lineAt(i + 1).y()), count - 1)
    line = layout.lineAt(at)
    found = line.xToCursor(point.x(), QTextLine.CursorPosition.CursorBetweenCharacters)
    return min(from_qt(text, int(found)), len(text))


def _caret_in(layout: QTextLayout, text: str, index: int) -> QRectF:
    at = to_qt(text, index)
    line = layout.lineForTextPosition(max(at - 1, 0))  # not the start of the next line
    if not line.isValid():
        return QRectF()
    return QRectF(min(_cursor_x(line, at), line.width()), line.y(), 0.0, line.height())


def _on_line(layout: QTextLayout, point: QPointF) -> bool:
    lines = (layout.lineAt(i) for i in range(layout.lineCount()))
    return any(line.naturalTextRect().contains(point) for line in lines)


def selected_range(text: str, start: int, end: int) -> QTextLayout.FormatRange:
    """``[start, end)`` of ``text`` in the look of selected text."""
    tokens = current_tokens()
    span = QTextLayout.FormatRange()
    span.start = to_qt(text, start)
    span.length = to_qt(text, end) - span.start
    look = QTextCharFormat()
    look.setBackground(QColor(tokens.accent))
    look.setForeground(QColor(tokens.on_accent))
    span.format = look
    return span


class ImageRow(NodeRow):
    """A picture fitted to the width (never past its own size or ``IMAGE_MAX_HEIGHT``),
    with its caption below. The file is read only when the row is first painted, so
    opening a note with many pictures stays fast."""

    def __init__(
        self,
        item: TreeNode,
        host: RowHost,
        image_file: Path | None,
        *,
        indent: int = 0,
        text_size: int = 16,
        fonts: NoteFonts | None = None,
        show_page: bool = True,
        editing: bool = False,
        handles: bool = True,
        tags: TagMode = TagMode.HOVER,
        leading: float = LEADING,
        parent: QWidget | None = None,
    ) -> None:
        self._file = image_file
        size = QImageReader(str(image_file)).size() if image_file is not None else QSize()
        self._natural = size if size.isValid() and not size.isEmpty() else QSize()
        self._pixmap: QPixmap | None = None
        self._pixmap_size = QSize()
        super().__init__(
            item,
            RowKind.IMAGE,
            host,
            indent=indent,
            text_size=text_size,
            fonts=fonts,
            show_page=show_page,
            editing=editing,
            handles=handles,
            tags=tags,
            leading=leading,
            parent=parent,
        )

    def index_at(self, point: QPointF) -> int:
        return 0  # a picture and its caption are passed over by a selection

    def on_text(self, point: QPointF) -> bool:
        return False

    @property
    def image_found(self) -> bool:
        return self._natural.isValid()

    @property
    def loaded(self) -> bool:
        return self._pixmap is not None

    def picture_size(self, width: int) -> QSize:
        """The picture's size in a row ``width`` wide."""
        room = self._text_width(width)
        if not self._natural.isValid():
            return QSize(round(min(room, 240)), 80)  # a placeholder box
        w, h = self._natural.width(), self._natural.height()
        scale = min(1.0, room / w, IMAGE_MAX_HEIGHT / h)
        return QSize(max(round(w * scale), 1), max(round(h * scale), 1))

    def _shows_caption(self) -> bool:
        """In edit mode the caption always has a line, so one can be typed."""
        return bool(self.text or self.badge() or self._editing)

    def _content_height(self, width: int) -> float:
        caption = self._text_height(self._text_width(width)) if self._shows_caption() else 0.0
        gap = IMAGE_GAP if caption else 0.0
        return self.picture_size(width).height() + gap + caption

    def _first_line_box(self) -> QRectF:
        top, _ = self._padding()
        return QRectF(0, top, self.width(), 24.0)

    def _text_origin(self) -> QPointF:
        """The caption sits under the picture."""
        below = self.picture_size(self.width()).height() + IMAGE_GAP
        return super()._text_origin() + QPointF(0, below)

    def _paint_content(self, painter: QPainter) -> None:
        tokens = current_tokens()
        top, _ = self._padding()
        size = self.picture_size(self.width())
        target = QRectF(float(self._text_left()), float(top), size.width(), size.height())
        pixmap = self._scaled(size)
        if pixmap is not None:
            painter.drawPixmap(target.toRect(), pixmap)
        else:
            painter.setPen(QPen(QColor(tokens.border), 1, Qt.PenStyle.DashLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(target, ROW_RADIUS, ROW_RADIUS)
            painter.setPen(QColor(tokens.text_muted))
            painter.drawText(target, Qt.AlignmentFlag.AlignCenter, PICTURE_MISSING_TEXT)
        if self._shows_caption():
            self._paint_text(painter, top + size.height() + IMAGE_GAP)

    def _scaled(self, size: QSize) -> QPixmap | None:
        if self._file is None or not self._natural.isValid():
            return None
        ratio = self.devicePixelRatioF()
        if self._pixmap is not None and self._pixmap_size == size:
            return self._pixmap
        reader = QImageReader(str(self._file))
        reader.setAutoTransform(True)
        reader.setScaledSize(size * ratio)
        image = reader.read()
        if image.isNull():
            self._natural = QSize()
            self.updateGeometry()
            return None
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(ratio)
        self._pixmap, self._pixmap_size = pixmap, size
        return pixmap


class EquationRow(NodeRow):
    """A typed equation (task 7.24), drawn from its LaTeX source like a LaTeX display
    equation: centred, at the row's text size, in the row's text colour, scaled down only
    to fit the width. The drawing is made when the row is painted and kept in memory
    (``core.equation.render``); a highlight is painted behind it.

    LaTeX the app cannot draw shows as its source, in the code look, with a warning mark
    where a chevron would be (an equation has no children); the tooltip says what is
    wrong. Search matches tint the equation, as they would its text.

    In study mode (task 6.17) a hidden highlight covers the whole equation in its colour,
    with the eye at its right end: holding the eye shows the equation, and Reveal all
    shows it for good. It is never typed into, so Tab and the count skip it.

    In edit mode a click selects it; a double-click, Enter or F2 opens the equation editor
    (``RowHost.open_equation``)."""

    def __init__(
        self,
        item: TreeNode,
        host: RowHost,
        *,
        font_file: str | None = None,
        indent: int = 0,
        text_size: int = 16,
        fonts: NoteFonts | None = None,
        show_page: bool = True,
        editing: bool = False,
        handles: bool = True,
        tags: TagMode = TagMode.HOVER,
        leading: float = LEADING,
        parent: QWidget | None = None,
    ) -> None:
        self._font_file = font_file
        self._drawn_key: tuple[str, int, str] | None = None
        self._drawn = Drawn()
        self._renderer: QSvgRenderer | None = None
        self._covered = False  # study mode: hidden under its highlight colour
        super().__init__(
            item,
            RowKind.EQUATION,
            host,
            indent=indent,
            text_size=text_size,
            fonts=NoteFonts(code_family()),  # the source, shown when it cannot be drawn
            show_page=show_page,
            editing=editing,
            handles=handles,
            tags=tags,
            leading=leading,
            parent=parent,
        )
        del fonts  # the note fonts are for text: an equation has its own

    # Drawing

    def set_fonts(self, fonts: NoteFonts) -> None:
        """The note fonts do not apply: the source stays in the code font."""

    def drawn(self) -> Drawn:
        """The equation drawn at the row's size and colour (drawn again only when one of
        them or the source changes)."""
        key = (self.text, self._font.pixelSize(), self._text_colour().name())
        if key != self._drawn_key:
            self._drawn_key = key
            self._drawn = render(key[0], float(key[1]), key[2], self._font_file)
            self._renderer = None
            if self._drawn.ok:
                renderer = QSvgRenderer(QByteArray(self._drawn.svg.encode("utf-8")))
                self._renderer = renderer if renderer.isValid() else None
        return self._drawn

    @property
    def readable(self) -> bool:
        """True if the source draws (else it shows as code with a warning mark)."""
        self.drawn()
        return self._renderer is not None

    @property
    def problem(self) -> str:
        """What is wrong with the source, or ""."""
        drawn = self.drawn()
        if drawn.problem:
            return drawn.problem
        return "" if self._renderer is not None else "This LaTeX cannot be drawn."

    def equation_size(self, width: int) -> QSizeF:
        """The drawn equation's size in a row ``width`` wide: its own size, scaled down to
        fit the text width if it is wider."""
        self.drawn()
        renderer = self._renderer
        if renderer is None:
            return QSizeF()
        natural = renderer.viewBoxF().size()
        if natural.width() <= 0 or natural.height() <= 0:
            return QSizeF()
        room = self._text_width(width) - 2 * EQUATION_PAD
        scale = min(1.0, max(room, 10.0) / natural.width())
        return QSizeF(natural.width() * scale, natural.height() * scale)

    def equation_rect(self) -> QRectF:
        """Where the equation is drawn, centred in the text area (row coordinates); for
        source shown as code, the code box."""
        top, _ = self._padding()
        left = float(self._text_left())
        width = self._text_width(self.width())
        if not self.readable:
            _, height = self._text_layout(width - 2 * CODE_PAD)
            return QRectF(left, top, width, height + 2 * CODE_PAD)
        size = self.equation_size(self.width())
        x = left + (width - size.width()) / 2
        return QRectF(x, top + EQUATION_PAD, size.width(), size.height())

    def _content_height(self, width: int) -> float:
        if not self.readable:
            return self._text_height(self._text_width(width) - 2 * CODE_PAD) + 2 * CODE_PAD
        return self.equation_size(width).height() + 2 * EQUATION_PAD

    def _first_line_box(self) -> QRectF:
        top, _ = self._padding()
        rect = self.equation_rect()
        height = min(rect.height(), 24.0) if rect.height() > 0 else 20.0
        return QRectF(0, rect.center().y() - height / 2 if rect.height() > 0 else top, 0, height)

    def _text_origin(self) -> QPointF:
        top, _ = self._padding()
        return QPointF(self._text_left() + CODE_PAD, top + CODE_PAD)

    def editor_rect(self) -> QRectF:
        return self.equation_rect()

    def span_rect(self, start: int, length: int) -> QRectF:
        """A search match: the whole equation (its parts are not text on screen)."""
        return self.equation_rect() if self.readable else super().span_rect(start, length)

    def index_at(self, point: QPointF) -> int:
        """An equation is selected whole: its start or its end, whichever is nearer."""
        return 0 if point.x() < self.equation_rect().center().x() else len(self.text)

    def caret_rect(self, index: int) -> QRectF:
        rect = self.equation_rect()
        return QRectF(rect.right() + EQUATION_PAD, rect.top(), 0.0, rect.height())

    def on_text(self, point: QPointF) -> bool:
        return self.equation_rect().contains(point)

    def _cover_rect(self) -> QRectF:
        return self.equation_rect().adjusted(-EQUATION_PAD, -EQUATION_PAD / 2, 0, EQUATION_PAD / 2)

    def _eye_rect(self) -> QRectF:
        cover = self._cover_rect()
        size = min(max(cover.height() - 8, 14.0), 22.0)
        return QRectF(cover.right() + 4, cover.center().y() - size / 2, size + 4, size)

    def _highlight_colour(self) -> Format | None:
        marks = self.marks
        return highlight_of(frozenset(m.format for m in marks)) if marks else None

    # Study mode

    @property
    def covered(self) -> bool:
        return self._covered

    def set_covered(self, covered: bool) -> None:
        """Study mode: hide the equation under its highlight colour (or show it)."""
        if covered != self._covered:
            self._covered = covered
            self._update_accessible()
            self.update()

    def peek_at(self, point: QPointF) -> int | None:
        on_eye = self._eye_rect().adjusted(-2, -2, 2, 2).contains(point)
        return 0 if self._covered and on_eye else None

    def blank_at(self, point: QPointF) -> int | None:
        return None  # never typed into

    def _show_answer(self, blank: int) -> None:
        self.update()  # drawn uncovered while the eye is held

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        peeking = self._peeking is not None
        super().mouseReleaseEvent(event)
        if peeking:
            self.update()

    # Painting

    def _paint_content(self, painter: QPainter) -> None:
        tokens = current_tokens()
        colour = self._highlight_colour()
        if self._covered and self._peeking is None:
            fill = getattr(tokens, colour.value) if colour is not None else tokens.surface_raised
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(fill))
            cover = self._cover_rect()
            painter.drawRoundedRect(
                cover.united(self._eye_rect()).adjusted(0, 0, 4, 0), ROW_RADIUS, ROW_RADIUS
            )
            eye = self._eye_rect()
            size = round(eye.height())
            pixmap = icon("eye", tokens.text, size).pixmap(size, size)
            painter.drawPixmap(QPointF(eye.left() + 2, eye.top()), pixmap)
            return
        rect = self.equation_rect()
        back = None
        if self._text_part is not None:  # as a selected row: its colours stay readable on it
            back = tokens.accent_soft
        elif self._highlights:
            current = self._current_highlight is not None
            back = tokens.match_current_bg if current else tokens.match_bg
        elif colour is not None:
            back = getattr(tokens, colour.value)
        renderer = self._renderer if self.readable else None
        if renderer is None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(back or tokens.surface_raised))
            painter.drawRoundedRect(rect, ROW_RADIUS, ROW_RADIUS)
            self._paint_selected_ring(painter, rect)
            self._paint_warning(painter)
            self._paint_text(painter, rect.top() + CODE_PAD)
            return
        if back is not None:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(back))
            pad = EQUATION_PAD
            box = rect.adjusted(-pad, -pad / 2, pad, pad / 2)
            painter.drawRoundedRect(box, ROW_RADIUS, ROW_RADIUS)
            self._paint_selected_ring(painter, box)
        renderer.render(painter, rect)

    def _paint_selected_ring(self, painter: QPainter, box: QRectF) -> None:
        if self._text_part is not None:
            painter.setPen(QPen(QColor(current_tokens().accent), 1.5))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(box, ROW_RADIUS, ROW_RADIUS)

    def _paint_text(self, painter: QPainter, top: float) -> None:
        """The source as code: drawn inside the code box, with no search tint of its own
        (the box takes it)."""
        width = self._text_width(self.width()) - 2 * CODE_PAD
        layout, _ = self._text_layout(width)
        painter.setPen(self._text_colour())
        layout.draw(painter, QPointF(self._text_left() + CODE_PAD, top))

    def _paint_warning(self, painter: QPainter) -> None:
        rect = self.chevron_rect()
        size = round(rect.width())
        pixmap = icon("warning", current_tokens().danger, size).pixmap(size, size)
        painter.drawPixmap(rect.topLeft(), pixmap)

    def _update_accessible(self) -> None:
        super()._update_accessible()
        if getattr(self, "_covered", False):
            self.setAccessibleName("Equation, hidden")
        else:
            self.setAccessibleName(f"Equation: {self.text}" if self.text else "Equation")

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip and isinstance(event, QHelpEvent):
            problem = self.problem
            if problem and self.equation_rect().contains(QPointF(event.pos())):
                QToolTip.showText(event.globalPos(), problem, self)
                return True
        return super().event(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if self._editing and event.button() == Qt.MouseButton.LeftButton:
            self._host.open_equation(self)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        mods = event.modifiers() & ~Qt.KeyboardModifier.KeypadModifier
        key = event.key()
        if (
            self._editing
            and not mods
            and key in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_F2)
        ):
            self._host.open_equation(self)
            event.accept()
            return
        super().keyPressEvent(event)

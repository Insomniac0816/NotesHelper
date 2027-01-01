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

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QSize, Qt
from PySide6.QtGui import (
    QColor,
    QCursor,
    QFocusEvent,
    QFont,
    QFontMetricsF,
    QHelpEvent,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPen,
    QResizeEvent,
    QTextCharFormat,
    QTextLayout,
)
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from notes_helper.core.callout import callout_label
from notes_helper.core.marks import Marks, link_marks
from notes_helper.core.model import Node, TreeNode
from notes_helper.core.study import Display, Piece, blanks
from notes_helper.core.toolbar import size_scale
from notes_helper.ui import motion
from notes_helper.ui.callouts import ICON_SIZE
from notes_helper.ui.note_font import NoteFonts, language_ranges
from notes_helper.ui.reader.row_host import RowHost
from notes_helper.ui.reader.row_input import RowInput
from notes_helper.ui.reader.row_look import (
    BAND_OVERRUN,
    CALLOUT_GAP,
    CALLOUT_ICON_LEFT,
    CALLOUT_PAD,
    CALLOUT_RADIUS,
    CARD_MARK,
    CARD_MARK_GAP,
    CHANGED_BAR_WIDTH,
    CHIP_PAD_X,
    CHIP_PAD_Y,
    EDIT_PAD_X,
    EDIT_PAD_Y,
    GUTTER,
    HANDLE_SPACE,
    LEADING,
    PANEL_GAP,
    ROW_LOOK,
    ROW_RADIUS,
    TAG_FONT_PX,
    TAG_SPACE,
    CalloutBox,
    Outline,
    RowKind,
    TagMode,
    badge_text,
    layout_text,
    note_colour,
    page_tag_text,
)
from notes_helper.ui.reader.row_paint import (
    paint_band,
    paint_callout,
    paint_card_mark,
    paint_changed,
    paint_chevron,
    paint_handle,
    paint_match_tint,
    paint_outline,
    paint_peeks,
    paint_selected,
    paint_tag,
)
from notes_helper.ui.reader.row_text import (
    caret_in,
    cursor_x,
    highlight_ranges,
    index_in,
    lay_out,
    link_in,
    on_line,
)
from notes_helper.ui.text_formats import (
    format_ranges,
    study_ranges,
    to_qt,
)
from notes_helper.ui.theme import current_tokens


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
        self._input = RowInput()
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
    def host(self) -> RowHost:
        return self._host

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

    @property
    def chevron_angle(self) -> float:
        """Pointing right when collapsed, turned a quarter to point down when open; part way
        while it turns (task 7.8)."""
        return self._turn if self._turn is not None else (0.0 if self._collapsed else 90.0)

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
        return index_in(layout, point - self._text_origin(), self.text)

    def caret_rect(self, index: int) -> QRectF:
        """Just after the character before ``index``: no width, as tall as its line."""
        layout, _ = self._text_layout(self._text_width(self.width()))
        return caret_in(layout, self.text, index).translated(self._text_origin())

    def on_text(self, point: QPointF) -> bool:
        """Whether ``point`` is on a line of text, not beside or past it."""
        layout, _ = self._text_layout(self._text_width(self.width()))
        return bool(self.text) and on_line(layout, point - self._text_origin())

    def link_at(self, point: QPointF) -> int | None:
        """The link under ``point``: the id of the row it leads to. None in a covered blank."""
        if not link_marks(self.marks):
            return None
        layout, _ = self._text_layout(self._text_width(self.width()))
        return link_in(self, layout, point - self._text_origin())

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
        if self.shows_callout_icon and self._callout is not None:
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
    def shows_callout_icon(self) -> bool:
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
        if box is None or not self.shows_callout_icon:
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
        return self._input.dragging

    def end_drag(self) -> None:
        """Forget the press on the handle: the drag is over or was cancelled."""
        self._input.end_drag()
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
        chip = self._kind is RowKind.CHIP
        layout, y = lay_out(
            full, self._font, formats, width - 2 * CHIP_PAD_X if chip else width, self.leading
        )
        if chip:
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
        x1, x2 = cursor_x(line, start), cursor_x(line, end)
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

    @property
    def tag_font(self) -> QFont:
        return self._tag_font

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
                paint_callout(self, painter, self._callout)
            if self.holds_current_match:
                paint_match_tint(self, painter)
            if self._editing:
                if self.band is not None:
                    paint_band(self, painter)
                elif self.selected:
                    paint_selected(self, painter)
                paint_outline(self, painter)
                if self.changed:
                    paint_changed(self, painter)
            elif (self.band is not None or self.hasFocus()) and not self._host.text_selected():
                ring = QPen(QColor(tokens.accent), 1.5)
                painter.setPen(ring)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(self.band_rect(), ROW_RADIUS, ROW_RADIUS)
            self._paint_content(painter)
            if self.is_card:
                paint_card_mark(self, painter)
            if self.chevron_visible():
                paint_chevron(self, painter)
            if self.handles:
                paint_handle(self, painter)
            if self.tag_visible():
                paint_tag(self, painter)
        finally:
            painter.end()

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

    def match_tint_rect(self) -> QRectF:
        """The tinted area of the row holding the current match: from its indent on."""
        above, below = self._callout_room()
        return QRectF(self.rect()).adjusted(self._indent, above, 0, -below)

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
        layout.draw(painter, QPointF(left, top), highlight_ranges(self))
        if self._study is not None:
            paint_peeks(self, painter)

    # Input

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if not self._input.press(self, event):
            super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        free = self._input.may_edit(self, event)
        super().mouseDoubleClickEvent(event)  # as a press
        self._input.wants_edit = free and self.link_at(event.position()) is None

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if not self._input.move(self, event):
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if not self._input.release(self, event):
            super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if not self._input.key(self, event):
            super().keyPressEvent(event)

    def show_answer(self, blank: int) -> None:
        """Show covered blank ``blank``'s answer just below its eye."""
        rect = self.peek_rect(blank)
        below = self.mapToGlobal(rect.bottomLeft().toPoint())
        QToolTip.showText(below, self.answer(blank), self)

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

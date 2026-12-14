"""The open note as a scrolling page of rows and cards.

How nodes are drawn (``docs/design/General Notes.png``):

- a chapter is the page's big title; a short line right under it is a chip (a course code);
- a heading is a section title on the page;
- a block is a card: its title in the accent colour, and everything under it inside the
  card, nested levels indented;
- a picture is a card of its own, or sits inside the card of the block holding it.

Collapse state and the scroll position are view state, kept per note in ``ReaderState``.
"""

from __future__ import annotations

import bisect
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Final

from PySide6.QtCore import QPoint, QRectF, Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFocusEvent, QPainter, QPaintEvent, QResizeEvent, QShowEvent
from PySide6.QtWidgets import QFrame, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from notes_helper.core.model import NodeType, TreeNode
from notes_helper.core.outline import (
    collapsible_ids,
    hidden_counts,
    hidden_ids,
    prune_collapsed,
)
from notes_helper.ui.reader.node_row import (
    GUTTER,
    INDENT_STEP,
    ImageRow,
    NodeRow,
    RowKind,
)
from notes_helper.ui.theme import current_tokens

PAGE_MARGIN_X: Final = 18  # plus the row gutter: text starts 36 px in, as in the mockup
PAGE_MARGIN_Y: Final = 28
CARD_GAP: Final = 12
CARD_RADIUS: Final = 16
CARD_PAD_Y: Final = 12
CARD_PAD_RIGHT: Final = 14
SAVE_SCROLL_MS: Final = 400


class Card(QWidget):
    """A rounded panel behind a block (or a picture). It paints from ``GUTTER`` in, so the
    chevrons of the rows inside sit in its left padding."""

    def __init__(self, node_id: int, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.node_id = node_id
        self.rows = QVBoxLayout(self)
        self.rows.setContentsMargins(GUTTER, CARD_PAD_Y, CARD_PAD_RIGHT, CARD_PAD_Y)
        self.rows.setSpacing(0)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)

    def paintEvent(self, event: QPaintEvent) -> None:  # noqa: N802 (Qt name)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(current_tokens().surface_sunken))
            area = QRectF(self.rect()).adjusted(GUTTER, 0, 0, 0)
            painter.drawRoundedRect(area, CARD_RADIUS, CARD_RADIUS)
        finally:
            painter.end()


class NoteView(QScrollArea):
    """``collapsed_changed`` fires after any collapse or expand; ``page_requested(node
    id)`` asks to preview the node's page; ``top_chapter_changed(id)`` follows the chapter
    at the top of the page while scrolling (0 for none)."""

    collapsed_changed = Signal()
    page_requested = Signal(int)
    top_chapter_changed = Signal(int)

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
        self._rows: list[NodeRow] = []  # reading order
        self._by_id: dict[int, NodeRow] = {}
        self._parent_of: dict[int, int | None] = {}
        self._cards: dict[int, Card] = {}
        self._counts: dict[int, int] = {}
        self._collapsed: set[int] = set()
        self._hidden: set[int] = set()
        self._current: NodeRow | None = None
        self._top_chapter = 0
        self._content: QWidget | None = None
        self._page_layout: QVBoxLayout | None = None
        self._card_width = 600
        self._built = False
        self._image_path: Callable[[str], Path] = Path
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(SAVE_SCROLL_MS)
        self.scroll_saver: Callable[[], None] | None = None
        self._save_timer.timeout.connect(self._save_scroll)
        self.verticalScrollBar().valueChanged.connect(self._on_scrolled)
        self.set_note([], set(), text_size=16, show_pages=False)

    # Building

    def set_note(
        self,
        forest: list[TreeNode],
        collapsed: set[int],
        *,
        text_size: int,
        show_pages: bool,
        image_path: Callable[[str], Path] | None = None,
    ) -> None:
        """Show ``forest``. ``collapsed`` ids that no longer have children are dropped.
        ``image_path`` turns a stored image path into a file."""
        if image_path is not None:
            self._image_path = image_path
        self._forest = forest
        self._rows, self._by_id, self._cards, self._parent_of = [], {}, {}, {}
        self._chapter_rows: list[NodeRow] = []
        self._current = None
        self._counts = hidden_counts(forest)
        self._collapsed = prune_collapsed(collapsed, forest)
        self._hidden = hidden_ids(forest, self._collapsed)
        self._text_size, self._show_pages = text_size, show_pages
        self._top_chapter = -1
        old = self.takeWidget()
        if old is not None:
            old.deleteLater()
        self._content = None
        self._built = False
        if self.isVisible():
            self.ensure_built()

    def ensure_built(self) -> None:
        """Make the rows now. Otherwise they are made when the view is first shown, at
        its real width, so every row is laid out once instead of at each passing size."""
        if self._built:
            return
        self._built = True
        content = QWidget()
        content.setObjectName("noteContent")
        page = QVBoxLayout(content)
        page.setContentsMargins(PAGE_MARGIN_X, PAGE_MARGIN_Y, PAGE_MARGIN_X + 8, PAGE_MARGIN_Y)
        page.setSpacing(CARD_GAP)
        self._page_layout = page
        # Rows and cards start at the width they will have (Qt's default is 640), so each
        # is laid out once. The page goes into the scroll area last, which shows it and all
        # its rows in one go.
        content.resize(self.viewport().width(), self.viewport().height())
        self._card_width = max(content.width() - 2 * PAGE_MARGIN_X - 8, 100)
        for top in self._forest:
            self._place(top, None, page, None, 0)
        page.addStretch(1)
        for node_id in self._collapsed:
            self._by_id[node_id].set_collapsed(True, self._counts.get(node_id, 0))
        for node_id in self._hidden:  # shown is the default: only hide
            self._by_id[node_id].hide()
            card = self._cards.get(node_id)
            if card is not None:
                card.hide()
        self.setWidget(content)
        self._content = content
        self._settle()

    def showEvent(self, event: QShowEvent) -> None:  # noqa: N802 (Qt name)
        super().showEvent(event)
        self.ensure_built()

    def _add_row(self, row: NodeRow, layout: QVBoxLayout, parent_id: int | None) -> None:
        in_card = layout is not self._page_layout
        row.resize(self._card_width - (GUTTER + CARD_PAD_RIGHT if in_card else 0), 10)
        layout.addWidget(row)
        if row.kind is RowKind.CHAPTER:
            self._chapter_rows.append(row)
        self._rows.append(row)
        self._by_id[row.node_id] = row
        self._parent_of[row.node_id] = parent_id

    def _row(self, item: TreeNode, kind: RowKind, indent: int) -> NodeRow:
        if item.node.type is NodeType.IMAGE:
            stored = item.node.image_path
            return ImageRow(
                item,
                self,
                self._image_path(stored) if stored else None,
                indent=indent,
                text_size=self._text_size,
                show_page=self._show_pages,
            )
        return NodeRow(
            item, kind, self, indent=indent, text_size=self._text_size, show_page=self._show_pages
        )

    def _place(
        self,
        item: TreeNode,
        parent: TreeNode | None,
        layout: QVBoxLayout,
        card: Card | None,
        indent: int,
    ) -> None:
        """Add ``item`` and its subtree. Inside a card everything is a row of that card;
        on the page, blocks and pictures open a card of their own."""
        kind = item.node.type
        parent_id = parent.node.id if parent else None
        if card is None and kind in (NodeType.BLOCK, NodeType.IMAGE):
            card = Card(item.node.id)
            # Start at the width it will have, so its rows are not laid out at Qt's default.
            card.resize(self._card_width, 10)
            self._cards[item.node.id] = card
            layout.addWidget(card)
            self._add_row(self._row(item, RowKind.BLOCK_TITLE, 0), card.rows, parent_id)
            for child in item.children:
                self._place(child, item, card.rows, card, 0)
            return
        if card is not None:
            row_kind = RowKind.LINE if kind is NodeType.LINE else RowKind.BLOCK_TITLE
            self._add_row(self._row(item, row_kind, indent), layout, parent_id)
            for child in item.children:
                self._place(child, item, layout, card, indent + INDENT_STEP)
            return
        if kind is NodeType.CHAPTER:
            row_kind = RowKind.CHAPTER
        elif kind is NodeType.HEADING:
            row_kind = RowKind.HEADING
        elif parent is not None and parent.node.type is NodeType.CHAPTER:
            row_kind = RowKind.CHIP
        else:
            row_kind = RowKind.LINE
        self._add_row(self._row(item, row_kind, indent), layout, parent_id)
        step = INDENT_STEP if kind is NodeType.LINE else 0
        for child in item.children:
            self._place(child, item, layout, None, indent + step)

    def set_text_size(self, size: int) -> None:
        self._text_size = size
        for row in self._rows:
            row.set_text_size(size)
        self._settle()

    def _settle(self) -> None:
        """Lay the page out now, so positions are right before anything scrolls."""
        content = self._content
        if content is None:
            return
        layout = content.layout()
        if layout is not None:
            layout.activate()
        width = self.viewport().width()
        content.resize(width, max(content.heightForWidth(width), self.viewport().height()))

    # Reading

    def rows(self) -> list[NodeRow]:
        self.ensure_built()
        return list(self._rows)

    def row(self, node_id: int) -> NodeRow | None:
        self.ensure_built()
        return self._by_id.get(node_id)

    def card(self, node_id: int) -> Card | None:
        self.ensure_built()
        return self._cards.get(node_id)

    def visible_rows(self) -> list[NodeRow]:
        self.ensure_built()
        return [row for row in self._rows if row.node_id not in self._hidden]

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
        self.set_collapsed_ids(self._collapsed ^ {node_id})

    def collapse(self, node_id: int) -> None:
        self.set_collapsed_ids(self._collapsed | {node_id})

    def expand(self, node_id: int) -> None:
        self.set_collapsed_ids(self._collapsed - {node_id})

    def collapse_all(self) -> None:
        self.set_collapsed_ids(collapsible_ids(self._forest))

    def expand_all(self) -> None:
        self.set_collapsed_ids(set())

    def set_collapsed_ids(self, ids: set[int]) -> None:
        self.ensure_built()
        ids = prune_collapsed(ids, self._forest)
        if ids == self._collapsed:
            return
        anchor = self._anchor()
        changed = ids ^ self._collapsed
        self._collapsed = ids
        hidden = hidden_ids(self._forest, ids)
        flipped = hidden ^ self._hidden
        self._hidden = hidden
        content = self._content
        if content is not None:
            content.setUpdatesEnabled(False)
        try:
            for node_id in changed:
                row = self._by_id.get(node_id)
                if row is not None:
                    row.set_collapsed(node_id in ids, self._counts.get(node_id, 0))
            for node_id in flipped:
                row = self._by_id.get(node_id)
                if row is not None:
                    row.setVisible(node_id not in hidden)
                card = self._cards.get(node_id)
                if card is not None:
                    card.setVisible(node_id not in hidden)
            self._settle()
        finally:
            if content is not None:
                content.setUpdatesEnabled(True)
        if anchor is not None and anchor[0] not in hidden:
            self.scroll_to(*anchor)  # what was at the top stays there
        self.collapsed_changed.emit()

    # RowHost

    def open_page(self, node_id: int) -> None:
        self.page_requested.emit(node_id)

    def move_focus(self, row: NodeRow, step: int) -> None:
        shown = self.visible_rows()
        if row not in shown:
            return
        index = min(max(shown.index(row) + step, 0), len(shown) - 1)
        self.focus_row(shown[index])

    def focus_parent(self, row: NodeRow) -> None:
        parent = self._parent_of.get(row.node_id)
        if parent is not None and parent in self._by_id:
            self.focus_row(self._by_id[parent])

    def focus_first_child(self, row: NodeRow) -> None:
        if row.item.children:
            child = self._by_id.get(row.item.children[0].node.id)
            if child is not None:
                self.focus_row(child)

    def focus_row(self, row: NodeRow) -> None:
        self._current = row
        row.setFocus(Qt.FocusReason.OtherFocusReason)
        self.ensureWidgetVisible(row, 0, 48)

    def focusInEvent(self, event: QFocusEvent) -> None:  # noqa: N802 (Qt name)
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

    # Scrolling

    def row_y(self, row: NodeRow) -> int:
        """The row's top in page coordinates."""
        content = self._content
        if content is None:
            return 0
        return row.mapTo(content, QPoint(0, 0)).y()

    def _visible_with_y(self) -> Iterator[tuple[int, NodeRow]]:
        for row in self.visible_rows():
            yield self.row_y(row), row

    def row_at_top(self) -> NodeRow | None:
        """The first row whose bottom is below the top of the page in view."""
        top = self.verticalScrollBar().value()
        pairs = list(self._visible_with_y())
        if not pairs:
            return None
        bottoms = [y + row.height() for y, row in pairs]
        index = bisect.bisect_right(bottoms, top)
        return pairs[min(index, len(pairs) - 1)][1]

    def _anchor(self) -> tuple[int, int] | None:
        row = self.row_at_top()
        if row is None:
            return None
        return row.node_id, self.verticalScrollBar().value() - self.row_y(row)

    def scroll_position(self) -> tuple[int, int] | None:
        """(node id, offset): the row at the top of the page and how far past its top."""
        return self._anchor()

    def scroll_to(self, node_id: int, offset: int = 0) -> bool:
        """Scroll so the row of ``node_id`` is at the top, ``offset`` px past it. False if
        the node is not shown."""
        row = self._by_id.get(node_id)
        if row is None or node_id in self._hidden:
            return False
        self._settle()
        self.verticalScrollBar().setValue(self.row_y(row) + offset)
        return True

    def scroll_to_chapter(self, node_id: int) -> bool:
        """Bring a chapter to the top, a little below the edge."""
        row = self._by_id.get(node_id)
        if row is None or node_id in self._hidden:
            return False
        self._settle()
        self.verticalScrollBar().setValue(max(self.row_y(row) - PAGE_MARGIN_Y, 0))
        return True

    def scroll_to_top(self) -> None:
        self.verticalScrollBar().setValue(0)

    @Slot(int)
    def _on_scrolled(self, value: int) -> None:
        self._save_timer.start()
        # The chapter reading now: the last one starting above the top of the page (a
        # little below it counts). At the very end, where a short last chapter can never
        # reach the top, the last one in view.
        bar = self.verticalScrollBar()
        line = value + 40
        if bar.maximum() > 0 and value >= bar.maximum():
            line = value + self.viewport().height() - 40
        chapter = 0
        for row in self._chapter_rows:
            if row.node_id in self._hidden:
                continue
            if self.row_y(row) - PAGE_MARGIN_Y > line and chapter:
                break
            chapter = row.node_id
        if chapter != self._top_chapter:
            self._top_chapter = chapter
            self.top_chapter_changed.emit(chapter)

    @property
    def top_chapter(self) -> int:
        return max(self._top_chapter, 0)

    def refresh_top_chapter(self) -> None:
        self._on_scrolled(self.verticalScrollBar().value())

    @Slot()
    def _save_scroll(self) -> None:
        if self.scroll_saver is not None:
            self.scroll_saver()

    def flush_scroll(self) -> None:
        """Save the scroll position now, not after the pause."""
        self._save_timer.stop()
        self._save_scroll()

    def resizeEvent(self, event: QResizeEvent) -> None:  # noqa: N802 (Qt name)
        anchor = self._anchor() if self._built else None
        super().resizeEvent(event)
        self._settle()  # the page's height depends on its width
        if anchor is not None and self.isVisible():
            self.scroll_to(*anchor)

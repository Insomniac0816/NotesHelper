"""The rows of the page: which are made, and where each one goes.

Rows not made yet (task 9.10): a long note has thousands of rows, so only those near the
view are widgets, and the rest are made as the student scrolls to them. ``slots`` holds every
row of the page, made or not; a ``Filler`` keeps the room of those that are not, at a guessed
height. So nothing here may take a row's absence from ``by_id`` for its absence from the
page: ``row`` makes the one asked for, and order, hidden rows, selection, matches and marks
are kept by id. A row once made stays until the page is drawn again, so the focus is safe on a
row scrolled away. A guess that was off moves the scroll bar, never what is in view
(``still``). While a screen reader runs, the rest is made too, a few rows at a time.
"""

from __future__ import annotations

import bisect
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from itertools import islice
from typing import TYPE_CHECKING, Final

from PySide6.QtCore import QObject, QPoint, QRectF, Qt, QTimer, Slot
from PySide6.QtGui import (
    QColor,
    QPainter,
    QPaintEvent,
)
from PySide6.QtWidgets import (
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from shiboken6 import delete

from notes_helper.core import design_scale
from notes_helper.core.callout import Callout
from notes_helper.core.model import NodeType, TreeNode
from notes_helper.core.outline import (
    hidden_ids,
)
from notes_helper.ui import motion
from notes_helper.ui.callouts import paint_box
from notes_helper.ui.reader.backlinks import ROOM
from notes_helper.ui.reader.equation_row import EquationRow
from notes_helper.ui.reader.filler import Filler, RowLook, expected_height
from notes_helper.ui.reader.graph_row import GraphRow
from notes_helper.ui.reader.node_row import NodeRow
from notes_helper.ui.reader.page_plan import RowSlot
from notes_helper.ui.reader.picture_row import ImageRow
from notes_helper.ui.reader.row_look import (
    GUTTER,
    PANEL_GAP,
    RowKind,
    TagMode,
)
from notes_helper.ui.reader.table_row import TableRow
from notes_helper.ui.screen_reader import listening
from notes_helper.ui.text_formats import math_font_file
from notes_helper.ui.theme import current_tokens

if TYPE_CHECKING:
    from notes_helper.ui.reader.note_view import NoteView

PAGE_MARGIN_X: Final = 18  # plus the row gutter: text starts 36 px in, as in the mockup
PAGE_MARGIN_Y: Final = 28
CARD_GAP: Final = 12
CARD_RADIUS: Final = design_scale.LARGE
CARD_PAD_Y: Final = 12
CARD_PAD_RIGHT: Final = 14
NARROW_WIDTH: Final = 760  # the page's widest with Reader width set to Narrow
# Rows are made when they are nearer the view than ``FILL_FROM`` view heights, and then up to
# ``FILL_TO`` heights away, so that a few rows of scrolling need none (task 9.10).
FILL_FROM: Final = 0.5
FILL_TO: Final = 1.25
MIN_FILL: Final = 400  # px: the view's height counts as at least this
FILL_PASSES: Final = 12  # a limit only: two or three are usual
REST_MS: Final = 40  # for a screen reader, the other rows are made this often,
REST_AT_ONCE: Final = 60  # and this many at a time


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


class PageRows(QObject):
    """Every row of the page, made or not, in the cards and room that hold them. ``NoteView`` says
    what is shown; this lays it out."""

    def __init__(self, view: NoteView) -> None:
        super().__init__(view)
        self.view = view
        # Every row of the page, made or not, in reading order (task 9.10): only the ones
        # that were near the view, or asked for, are widgets.
        self.slots: dict[int, RowSlot] = {}
        self.page_ids: list[int] = []  # what the page holds: rows, and blocks by their id
        self.members: dict[int, list[int]] = {}  # each block's rows, its title first
        self.shown: list[int] = []  # the rows no collapsed node hides
        self.shown_at: dict[int, int] = {}  # each one's place in ``shown``
        self.by_id: dict[int, NodeRow] = {}  # the rows made
        self.cards: dict[int, Card] = {}  # the blocks with a row made
        self.fillers: set[Filler] = set()  # the room of the others
        self.filler_of: dict[int, Filler] = {}
        self.heights: dict[int, int] = {}  # expected, of rows not made
        self._look: RowLook | None = None  # what ``heights`` were worked out with
        self.arranging = False  # inside ``one_layout``: positions are not to be read
        self.filling = False
        self.rest_timer = QTimer(self.view)  # the other rows, for a screen reader
        self.rest_timer.setInterval(REST_MS)
        self.rest_timer.timeout.connect(self._make_some)
        self.counts: dict[int, int] = {}
        self.collapsed: set[int] = set()
        self.hidden: set[int] = set()
        self.content: QWidget | None = None
        self.page_layout: QVBoxLayout | None = None
        self.page_widgets: list[QWidget] = []  # the page's rows and cards, in order
        self._card_width = 600
        self.built = False
        self.new_ids: set[int] = set()  # the nodes the last refresh added

    def take_plan(self, slots: list[RowSlot]) -> None:
        """Where every row goes, made or not, and which are shown."""
        self.slots = {slot.item.node.id: slot for slot in slots}
        self.page_ids, self.members = [], {}
        for node_id, slot in self.slots.items():
            if slot.card is None:
                self.page_ids.append(node_id)
                continue
            if slot.card not in self.members:
                self.members[slot.card] = []
                self.page_ids.append(slot.card)
            self.members[slot.card].append(node_id)
        self.find_shown()

    def find_shown(self) -> None:
        self.hidden = hidden_ids(self.view.shown_forest, self.collapsed)
        self.shown = [i for i in self.slots if i not in self.hidden]
        self.shown_at = {node_id: at for at, node_id in enumerate(self.shown)}

    def new_filler(self, ids: list[int], parent: QWidget) -> Filler:
        filler = Filler(ids, self._fill_soon, parent)
        self.fillers.add(filler)
        for node_id in ids:
            self.filler_of[node_id] = filler
        return filler

    def _fill_soon(self) -> None:
        """Empty room is on screen (what is in view shrank): rows go there next."""
        QTimer.singleShot(0, self.view, self.fill_view)

    def _expected(self, node_id: int) -> int:
        """About how tall row ``node_id`` will be."""
        height = self.heights.get(node_id)
        if height is None:
            slot = self.slots[node_id]
            look = self._look
            if look is None:
                look = self._look = RowLook(
                    self.view.text_size,
                    self.view.line_spacing,
                    self.view.fonts.families(self.view.font().families()),
                    self.view.editing,
                    self.view.show_pages and self.view.tag_mode is not TagMode.NEVER,
                )
            height = self.heights[node_id] = expected_height(
                slot.item.node, slot.kind, slot.indent, self._row_width(slot), look
            )
            if node_id in self.view.links.backlinks and self.view.blanks.study is None:
                height = self.heights[node_id] = height + ROOM + PANEL_GAP
        return height

    def _expected_entry(self, node_id: int, filler: Filler) -> int | None:
        """The height of a row or, on the page, of a block not made yet; None: not shown."""
        if node_id in self.hidden:
            return None
        if filler.parentWidget() is self.content and node_id in self.members:
            rows = [i for i in self.members[node_id] if i not in self.hidden]
            return 2 * self._card_pad(node_id) + sum(self._expected(i) for i in rows)
        return self._expected(node_id)

    def measure_fillers(self) -> None:
        """Make each filler as tall as the rows it stands in for (inside ``one_layout``)."""
        for filler in self.fillers:
            self._measure(filler)

    def _measure(self, filler: Filler) -> None:
        on_page = filler.parentWidget() is self.content
        heights = [self._expected_entry(i, filler) for i in filler.ids]
        filler.measure(heights, CARD_GAP if on_page else 0)

    def forget_heights(self) -> None:
        """Something every row's height depends on changed (width, text size, font)."""
        self.heights, self._look = {}, None

    @contextmanager
    def one_layout(self) -> Iterator[None]:
        """Change rows with the page's layouts off, then lay the page out once: showing a
        widget lays out every layout above it at once. Inside another one, it is laid out
        when that one ends."""
        content, page = self.content, self.page_layout
        if self.arranging or content is None or page is None:
            yield
            return
        self.arranging = True
        # Not updatesEnabled(): also False while the reader itself is being shown, for a moment.
        updates = not content.testAttribute(Qt.WidgetAttribute.WA_ForceUpdatesDisabled)
        content.setUpdatesEnabled(False)
        for layout in [page, *(card.rows for card in self.cards.values())]:
            layout.setEnabled(False)
        try:
            yield
        finally:
            self.arranging = False
            for layout in [page, *(card.rows for card in self.cards.values())]:
                layout.setEnabled(True)
            self.settle()
            content.setUpdatesEnabled(updates)

    def make(self, ids: Iterable[int]) -> None:
        """Make the rows ``ids`` that are not made yet, in place of their empty room. What is
        in view may move: see ``still``."""
        wanted = [i for i in ids if i in self.slots and i not in self.by_id]
        wanted += {
            root
            for i in wanted
            if (root := self.view.band_root(i)) is not None and root not in self.by_id
        } - set(wanted)  # a row draws the band of its block from the block's first row
        if not wanted:
            return
        with self.one_layout():
            cards = dict.fromkeys(
                card
                for i in wanted
                if (card := self.slots[i].card) is not None and card not in self.cards
            )
            self._replace_room({i: self._open_card(i) for i in cards})
            for i in cards:
                self.cards[i].setVisible(i not in self.hidden)
            made: dict[int, QWidget] = {}
            for node_id in wanted:
                slot = self.slots[node_id]
                row = self._row(slot.item, slot.kind, slot.indent)
                row.resize(self._row_width(slot), 10)  # so it is laid out once
                self.by_id[node_id] = row
                made[node_id] = row
            self._replace_room(made)
            for node_id in wanted:
                row = self.by_id[node_id]
                self._dress(row)
                row.setVisible(node_id not in self.hidden)

    def _open_card(self, node_id: int) -> Card:
        """The card of a block, with room for its rows."""
        card = self.cards[node_id] = self._new_card(node_id)
        self._set_box(card)
        card.rows.setEnabled(False)  # until ``one_layout`` ends
        return card

    def _replace_room(self, made: Mapping[int, QWidget]) -> None:
        """Put the widgets ``made`` where the fillers keep their room, each filler split
        around them."""
        by_filler: dict[Filler, set[int]] = {}
        for node_id in made:
            by_filler.setdefault(self.filler_of[node_id], set()).add(node_id)
        for filler, here in by_filler.items():
            parent = filler.parentWidget()
            card = parent if isinstance(parent, Card) else None
            layout = card.rows if card is not None else self.page_layout
            assert layout is not None and parent is not None
            widgets: list[QWidget] = []
            run: list[int] = []
            for node_id in filler.ids:
                if node_id not in here:
                    run.append(node_id)
                    continue
                if run:
                    widgets.append(self.new_filler(run, parent))
                    run = []
                del self.filler_of[node_id]
                widgets.append(made[node_id])
            if run:
                widgets.append(self.new_filler(run, parent))
            held = card.widgets if card is not None else self.page_widgets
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
                room = self.new_filler(list(self.members[node_id]), widget)
                widget.rows.addWidget(room)
                widget.widgets.append(room)
                self._measure(room)

    def _drop_filler(self, filler: Filler, layout: QVBoxLayout | None = None) -> None:
        self.fillers.discard(filler)
        if layout is not None:
            layout.removeWidget(filler)
        filler.hide()
        filler.deleteLater()

    def _dress(self, row: NodeRow) -> None:
        """Everything the page shows on a row besides its node: a row just made gets what it
        would have if it had been there all along."""
        node_id = row.node_id
        if node_id in self.collapsed:
            row.set_collapsed(True, self.counts.get(node_id, 0))
        self.view.blanks.paint_row_study(row)
        self.view.links.show_backlinks(row)
        self._paint_callout(row)
        self.view.paint_row_matches(row)
        self.view.text_select.paint_row(row)
        row.set_changed(node_id in self.view.marked)
        self.view.paint_row_selection(row)

    @contextmanager
    def still(self) -> Iterator[None]:
        """Whatever rows are made or change height in here, what is in view stays where it is
        on the screen."""
        spot = None if self.arranging else self.spot()
        bar = self.view.verticalScrollBar()
        at_end = spot is not None and spot[2] and bar.maximum() > 0 and bar.value() == bar.maximum()
        yield
        if spot is None:
            return
        self.settle()
        node_id, offset, _ = spot
        y = self.y_of(node_id)
        if at_end:
            bar.setValue(bar.maximum())  # the End key: the end is where it was asked for
        elif y is not None:
            bar.setValue(y + offset)

    def made_shown(self) -> list[NodeRow]:
        """The rows made and shown, in reading order."""
        return [row for i in self.shown if (row := self.by_id.get(i)) is not None]

    def spot(self) -> tuple[int, int, bool] | None:
        """What holds the view in place: the first row in it, how far the top of the view is
        past it, and whether it is only expected there (True: not made yet)."""
        bar = self.view.verticalScrollBar()
        top = bar.value()
        made = self.made_shown()
        at = bisect.bisect_right(made, top, key=lambda row: self.view.row_y(row) + row.height())
        if at < len(made) and self.view.row_y(made[at]) < top + self.view.viewport().height():
            return made[at].node_id, top - self.view.row_y(made[at]), False
        for filler, y in self.filler_places():
            node_id = filler.at(top - y)
            if node_id is not None:
                return node_id, top - y - filler.top_of(node_id), True
        return None

    def filler_places(self) -> list[tuple[Filler, int]]:
        """The fillers that take up room, each with its top in page coordinates."""
        content = self.content
        if content is None:
            return []
        places = []
        for filler in self.fillers:
            parent = filler.parentWidget()
            if filler.isHidden() or (isinstance(parent, Card) and parent.isHidden()):
                continue
            places.append((filler, filler.mapTo(content, QPoint(0, 0)).y()))
        return places

    def y_of(self, node_id: int) -> int | None:
        """The top of a row in page coordinates, or where it is expected."""
        row = self.by_id.get(node_id)
        if row is not None:
            return self.view.row_y(row)
        filler = self.filler_of.get(node_id)
        if filler is None or self.content is None:  # in a card that is not made
            slot = self.slots.get(node_id)
            filler = self.filler_of.get(slot.card) if slot and slot.card is not None else None
            if slot is None or filler is None or self.content is None:
                return None
            node_id = slot.card if slot.card is not None else node_id
        return filler.mapTo(self.content, QPoint(0, 0)).y() + filler.top_of(node_id)

    def _missing(self, margin: int) -> list[int]:
        """The rows not made yet that are expected in the view, or ``margin`` px around it."""
        top = self.view.verticalScrollBar().value() - margin
        bottom = self.view.verticalScrollBar().value() + self.view.viewport().height() + margin
        missing: list[int] = []
        for filler, y in self.filler_places():
            on_page = filler.parentWidget() is self.content
            for node_id in filler.between(top - y, bottom - y):
                if not on_page or node_id not in self.members:
                    missing.append(node_id)
                    continue
                at = (
                    y + filler.top_of(node_id) + self._card_pad(node_id)
                )  # a block: its rows in view
                found = [node_id]  # at least its title, so the block is made
                for i in self.members[node_id]:
                    if i in self.hidden:
                        continue
                    height = self._expected(i)
                    if at + height > top and at < bottom and i != node_id:
                        found.append(i)
                    at += height
                missing += found
        return missing

    @Slot()
    def fill_view(self) -> None:
        """Make the rows in view, and some above and below it so that the next scroll finds
        them there. What is in view stays where it is."""
        if not self.built or self.filling or self.arranging or not self.fillers:
            return
        height = max(self.view.viewport().height(), MIN_FILL)
        self.filling = True
        try:
            for _ in range(FILL_PASSES):  # rows shorter than expected leave room for more
                if not self._missing(round(height * FILL_FROM)):
                    break
                with self.still():
                    self.make(self._missing(round(height * FILL_TO)))
        finally:
            self.filling = False

    def make_rest(self) -> None:
        """Every row not made yet (whoever asks for all of them)."""
        self.view.ensure_built()
        if self.fillers:
            with self.still():
                self.make(list(self.slots))

    # Screen readers find a row only if it is a widget (task 9.10): while one is running, the
    # rows out of view are made too, some at a time, so the note still opens at once.

    def watch_screen_reader(self) -> None:
        if self.built and self.fillers and not self.rest_timer.isActive() and listening():
            self.rest_timer.start()

    @Slot()
    def _make_some(self) -> None:
        if not self.built or not self.fillers or not listening():
            self.rest_timer.stop()
            return
        if self.view.drag.dragging or motion.is_running(self.view.verticalScrollBar(), "scroll"):
            return  # the next tick
        rest = (i for i in self.slots if i not in self.by_id)
        with self.still():
            self.make(list(islice(rest, REST_AT_ONCE)))

    def _row(self, item: TreeNode, kind: RowKind, indent: int) -> NodeRow:
        if item.node.type is NodeType.EQUATION:
            return EquationRow(
                item,
                self.view,
                font_file=math_font_file(),
                indent=indent,
                text_size=self.view.text_size,
                show_page=self.view.show_pages,
                editing=self.view.editing,
                handles=self.view.handles,
                tags=self.view.tag_mode,
                leading=self.view.line_spacing,
            )
        if item.node.type is NodeType.TABLE:
            return TableRow(
                item,
                self.view,
                indent=indent,
                text_size=self.view.text_size,
                fonts=self.view.fonts,
                show_page=self.view.show_pages,
                editing=self.view.editing,
                handles=self.view.handles,
                tags=self.view.tag_mode,
                leading=self.view.line_spacing,
            )
        if item.node.graph is not None:
            return GraphRow(
                item,
                self.view,
                indent=indent,
                text_size=self.view.text_size,
                fonts=self.view.fonts,
                show_page=self.view.show_pages,
                editing=self.view.editing,
                handles=self.view.handles,
                tags=self.view.tag_mode,
                leading=self.view.line_spacing,
            )
        if item.node.type is NodeType.IMAGE:
            stored = item.node.image_path
            return ImageRow(
                item,
                self.view,
                self.view.image_path(stored) if stored else None,
                indent=indent,
                text_size=self.view.text_size,
                fonts=self.view.fonts,
                show_page=self.view.show_pages,
                editing=self.view.editing,
                handles=self.view.handles,
                tags=self.view.tag_mode,
                leading=self.view.line_spacing,
            )
        return NodeRow(
            item,
            kind,
            self.view,
            indent=indent,
            text_size=self.view.text_size,
            fonts=self.view.fonts,
            show_page=self.view.show_pages,
            editing=self.view.editing,
            handles=self.view.handles,
            tags=self.view.tag_mode,
            leading=self.view.line_spacing,
        )

    def _paint_callout(self, row: NodeRow) -> None:
        """Tell a row shown the callout it is in, and whether it is the first or last row
        shown there (folding changes that)."""
        at = self.shown_at.get(row.node_id)
        if at is None:
            return
        box = self.slots[row.node_id].callout
        after = self.shown[at + 1] if at + 1 < len(self.shown) else None
        last = box is not None and (after is None or self.slots[after].callout != box)
        first = box is not None and box.root_id == row.node_id
        row.set_callout(box, top=first, bottom=last)

    def place_callouts(self) -> None:
        """``_paint_callout`` for every row (inside ``one_layout``)."""
        for row in self.by_id.values():
            self._paint_callout(row)

    def _row_width(self, slot: RowSlot) -> int:
        """The width a new row starts at (Qt's default is 640), so it is laid out once."""
        boxed = slot.card is not None and self._boxed(slot.card)
        return self._card_width - (GUTTER + CARD_PAD_RIGHT if boxed else 0)

    def _boxed(self, card: int) -> bool:
        """Whether the card of node ``card`` is a box: a picture's or a callout's, not a plain
        block's (task 9.30)."""
        slot = self.slots[card]
        return slot.callout is not None or slot.item.node.type is not NodeType.BLOCK

    def _card_pad(self, card: int) -> int:
        """The room above and below the rows of a card."""
        return CARD_PAD_Y if self._boxed(card) else 0

    def _set_box(self, card: Card) -> None:
        callout = self.slots[card.node_id].callout
        preset = callout.preset if callout is not None else None
        card.set_box(self._boxed(card.node_id), preset)

    def _new_card(self, node_id: int) -> Card:
        card = Card(node_id)
        # Start at the width it will have, so its rows are not laid out at Qt's default.
        card.resize(self._card_width, 10)
        return card

    def side_margin(self, width: int) -> int:
        """Extra room each side of the page, so a Narrow page is centred."""
        if not self.view.narrow:
            return 0
        return max((width - NARROW_WIDTH) // 2, 0)

    def arrange(self, slots: list[RowSlot], content: QWidget, page: QVBoxLayout) -> None:
        """Take a new plan (inside ``one_layout``): the rows made that still fit are placed
        again, and the others leave room for a new one. Only a layout whose widgets or order
        changed is filled again."""
        was, had = self.slots, self.by_id
        self.take_plan(slots)
        self.new_ids = {i for i in self.slots if i not in was}  # inserted nodes (7.8)
        self.heights = {
            i: height
            for i, height in self.heights.items()
            if (slot := self.slots.get(i)) is not None and _as_tall(slot, was[i])
        }
        rows: dict[int, NodeRow] = {}
        cards: dict[int, Card] = {}
        for node_id, slot in self.slots.items():
            row = had.get(node_id)
            if row is None or not _fits(row, slot):
                continue
            rows[node_id] = row  # a picture or a table has a kind of its own
            kind = slot.kind if type(row) is NodeRow else row.kind
            row.set_place(slot.item, kind, slot.indent)
            if slot.card is not None and slot.card not in cards:
                cards[slot.card] = self.cards.get(slot.card) or self._new_card(slot.card)
        for node_id in self.members:
            if node_id not in cards and (old := self.cards.get(node_id)) is not None:
                cards[node_id] = old
        self.by_id, self.cards = rows, cards
        old_fillers, self.fillers = self.fillers, set()
        old_of, self.filler_of = self.filler_of, {}
        for node_id, card in cards.items():
            card.rows.setEnabled(False)
            self._set_box(card)
            held = self._with_room(self.members[node_id], rows, card, old_of)
            _fill(card.rows, card.widgets, held)
            card.widgets = held
        on_page: dict[int, QWidget] = {i: rows[i] for i in self.page_ids if i in rows}
        on_page.update(cards)
        held = self._with_room(self.page_ids, on_page, content, old_of)
        _fill(page, self.page_widgets, held, tail=self.view.note_nav)
        self.page_widgets = held
        for filler in old_fillers - self.fillers:
            self._drop_filler(filler)
        self.measure_fillers()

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
                    and f not in self.fillers
                    and f.parentWidget() is parent
                ),
                None,
            )
            if filler is None:
                widgets.append(self.new_filler(run, parent))
            else:
                filler.ids = run
                self.fillers.add(filler)
                self.filler_of.update(dict.fromkeys(run, filler))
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

    def settle(self) -> None:
        """Lay the page out now, so positions are right before anything scrolls."""
        content, page = self.content, self.page_layout
        if content is None or page is None or self.arranging:
            return
        width = self.view.viewport().width()
        side = self.side_margin(width)
        margins = page.contentsMargins()
        if margins.left() != PAGE_MARGIN_X + side:
            page.setContentsMargins(
                PAGE_MARGIN_X + side, PAGE_MARGIN_Y, PAGE_MARGIN_X + 8 + side, PAGE_MARGIN_Y
            )
        card_width = max(width - 2 * PAGE_MARGIN_X - 8 - 2 * side, 100)
        if card_width != self._card_width:
            self._card_width = card_width
            self.forget_heights()
            with self.one_layout():  # which settles again
                self.measure_fillers()
            return
        for card in self.cards.values():  # those whose rows changed: at once, not later
            card.rows.activate()
        page.activate()
        content.resize(width, max(content.heightForWidth(width), self.view.viewport().height()))

    def page_height(self) -> int:
        """The page's laid-out height (not stretched to fill the view)."""
        content = self.content
        return content.heightForWidth(self.view.viewport().width()) if content is not None else 0

    def parent_id(self, node_id: int) -> int | None:
        """The node above ``node_id`` on the page, or None (it is at the top, or not here)."""
        slot = self.slots.get(node_id)
        return slot.parent_id if slot is not None else None

    def ancestors(self, node_id: int) -> set[int]:
        above: set[int] = set()
        parent = self.parent_id(node_id)
        while parent is not None:
            above.add(parent)
            parent = self.parent_id(parent)
        return above


def _fits(row: NodeRow, slot: RowSlot) -> bool:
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


def _as_tall(slot: RowSlot, old: RowSlot) -> bool:
    """Whether a row is expected to be as tall as before an edit."""
    node, was = slot.item.node, old.item.node
    return (
        slot.kind is old.kind
        and slot.indent == old.indent
        and node.type is was.type
        and node.content == was.content
        and node.style.size == was.style.size
    )

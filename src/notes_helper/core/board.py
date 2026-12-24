"""Concept map boards (task 8.11): cards on a plane, and the lines the student draws between
them. Must not import Qt.

A ``Board`` never changes: every edit returns a new one, so undo keeps earlier ones. A card
is either the board's own (it has a ``text``) or a row placed from a note of the notebook
(``source``, the row's id): that one holds no text, and what it shows is read from its row
each time (``PlacedRow``), so it follows the edits made there. Places are the middle of a
card, in board units (pixels at 100 %), so a card whose text grows stays where it is.

Nothing here makes a line by itself: a card arrives with none, a placed row too. Two cards
have at most one line between them.

Each board is kept in a note of its own, and every card is a node of that note, so its cards
are found by search and its versions are the note's. See ``Repository.save_board``.
"""

from __future__ import annotations

import math
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from functools import cached_property
from typing import Any, Final

from notes_helper.core.model import Node, NodeType, Style, TreeNode
from notes_helper.core.table import Table

DEFAULT_TITLE: Final = "Untitled board"
MERGE_PAUSE: Final = 1.0  # s: moves with the arrow keys closer than this are one undo step
GAP_X: Final = 72.0  # Tidy: between a card and the ones joined to it
GAP_Y: Final = 20.0  # Tidy: between cards under one another
GAP_BELOW: Final = 72.0  # Tidy: from the map to the cards not joined to it
ROOM: Final = 48.0  # kept free around a card that is placed: a line and its label fit
NAME_LENGTH: Final = 80  # a card's name in a list of lines

Size = tuple[float, float]  # width, height
Box = tuple[float, float, float, float]  # left, top, right, bottom


class BoardError(ValueError):
    """The edit does not apply to this board (an unknown card, a line to itself, ...)."""


class Arrow(StrEnum):
    """Where a line has an arrowhead."""

    NONE = "none"
    TO = "to"  # at its end
    FROM = "from"  # at its start
    BOTH = "both"

    @property
    def next(self) -> Arrow:
        order = list(Arrow)
        return order[(order.index(self) + 1) % len(order)]


class Way(StrEnum):
    LEFT = "left"
    RIGHT = "right"
    UP = "up"
    DOWN = "down"


@dataclass(frozen=True)
class Card:
    id: int  # its node in the board's note; negative until it is stored
    x: float
    y: float
    text: str = ""  # its own card's content: always "" for a placed row
    source: int | None = None  # the row placed; None for the board's own card
    # An own card is a line of text, unless it was kept from a placed row that is gone.
    type: NodeType = NodeType.LINE
    image_path: str | None = None
    graph: str | None = None

    @property
    def own(self) -> bool:
        return self.source is None


@dataclass(frozen=True)
class Line:
    start: int
    end: int
    label: str = ""
    arrow: Arrow = Arrow.NONE

    @property
    def key(self) -> tuple[int, int]:
        return (self.start, self.end)

    def other(self, card_id: int) -> int:
        return self.end if card_id == self.start else self.start


LineKey = tuple[int, int]


@dataclass(frozen=True)
class PlacedRow:
    """The row behind a placed card, as it is now, or as it last was if it is gone."""

    node_id: int  # its id now: a row that came back has another one
    note_id: int
    note_title: str
    type: NodeType
    content: str
    image_path: str | None = None
    graph: str | None = None
    source_page: int | None = None
    deleted: bool = False


@dataclass(frozen=True)
class BoardInfo:
    """A board in a list."""

    note_id: int
    notebook_id: int
    title: str
    cards: int
    changed_at: str  # ISO 8601, UTC


@dataclass(frozen=True)
class BoardDraft:
    """A board as it was being edited when the app stopped, or could not be stored."""

    board: Board
    saved_at: str


def _place(value: float) -> float:
    return round(value, 1) + 0.0  # never -0.0


@dataclass(frozen=True)
class Board:
    title: str = DEFAULT_TITLE
    cards: tuple[Card, ...] = ()
    lines: tuple[Line, ...] = ()

    # Reading

    @cached_property
    def _by_id(self) -> dict[int, Card]:
        return {card.id: card for card in self.cards}

    def __contains__(self, card_id: object) -> bool:
        return card_id in self._by_id

    def __getitem__(self, card_id: int) -> Card:
        try:
            return self._by_id[card_id]
        except KeyError:
            raise BoardError(f"no card {card_id} on this board") from None

    def ids(self) -> list[int]:
        return [card.id for card in self.cards]

    def sources(self) -> set[int]:
        """The ids of the rows placed, as the cards remember them."""
        return {card.source for card in self.cards if card.source is not None}

    def line(self, key: LineKey) -> Line | None:
        return next((line for line in self.lines if line.key == key), None)

    def between(self, first: int, second: int) -> Line | None:
        """The line between two cards, whichever way it was drawn."""
        return self.line((first, second)) or self.line((second, first))

    def lines_of(self, card_id: int) -> list[Line]:
        return [line for line in self.lines if card_id in line.key]

    # Edits: each returns another board

    def renamed(self, title: str) -> Board:
        """A blank title changes nothing."""
        clean = " ".join(title.split())
        return replace(self, title=clean) if clean else self

    def with_cards(self, cards: Iterable[Card]) -> Board:
        added = tuple(replace(card, x=_place(card.x), y=_place(card.y)) for card in cards)
        ids = [card.id for card in added]
        if len(set(ids)) != len(ids) or any(i in self for i in ids):
            raise BoardError("a card is on the board already")
        return replace(self, cards=self.cards + added) if added else self

    def with_text(self, card_id: int, text: str) -> Board:
        """Change the board's own card. A placed row is changed in its note only."""
        card = self[card_id]
        if not card.own or card.type is not NodeType.LINE:
            raise BoardError(f"card {card_id} has no text of its own")
        return self._changed({card_id: replace(card, text=text)})

    def moved(self, places: Mapping[int, tuple[float, float]]) -> Board:
        """Put cards at new places."""
        return self._changed(
            {
                card_id: replace(self[card_id], x=_place(x), y=_place(y))
                for card_id, (x, y) in places.items()
            }
        )

    def moved_by(self, card_ids: Iterable[int], across: float, down: float) -> Board:
        return self.moved(
            {i: (self[i].x + across, self[i].y + down) for i in dict.fromkeys(card_ids)}
        )

    def without(self, card_ids: Iterable[int] = (), line_keys: Iterable[LineKey] = ()) -> Board:
        """Take cards, with their lines, and lines off the board. The notes keep every row."""
        gone, keys = set(card_ids), set(line_keys)
        cards = tuple(card for card in self.cards if card.id not in gone)
        lines = tuple(
            line
            for line in self.lines
            if line.key not in keys and line.start not in gone and line.end not in gone
        )
        if len(cards) == len(self.cards) and len(lines) == len(self.lines):
            return self
        return replace(self, cards=cards, lines=lines)

    def joined(self, start: int, end: int) -> Board:
        """A line from one card to another, without label or arrow. Nothing changes if they
        are joined already."""
        if self[start].id == self[end].id:
            raise BoardError("a card cannot be joined to itself")
        if self.between(start, end) is not None:
            return self
        return replace(self, lines=(*self.lines, Line(start, end)))

    def with_line(self, line: Line) -> Board:
        """Change a line's label or arrow."""
        if self.line(line.key) is None:
            raise BoardError(f"no line {line.key} on this board")
        clean = replace(line, label=" ".join(line.label.split()))
        lines = tuple(clean if old.key == line.key else old for old in self.lines)
        return self if lines == self.lines else replace(self, lines=lines)

    def kept_own(self, card_id: int, row: PlacedRow) -> Board:
        """Make a placed card the board's own, holding what its row last said."""
        card = self[card_id]
        if card.own:
            return self
        special = row.type in (NodeType.TABLE, NodeType.EQUATION, NodeType.IMAGE)
        return self._changed(
            {
                card_id: replace(
                    card,
                    source=None,
                    text=row.content,
                    type=row.type if special else NodeType.LINE,
                    image_path=row.image_path,
                    graph=row.graph,
                )
            }
        )

    def renumbered(self, ids: Mapping[int, int]) -> Board:
        """The same board with other card ids (old: new)."""
        if not ids or not any(card.id in ids for card in self.cards):
            return self
        cards = tuple(replace(card, id=ids.get(card.id, card.id)) for card in self.cards)
        lines = tuple(
            replace(line, start=ids.get(line.start, line.start), end=ids.get(line.end, line.end))
            for line in self.lines
        )
        return replace(self, cards=cards, lines=lines)

    def _changed(self, cards: Mapping[int, Card]) -> Board:
        new = tuple(cards.get(card.id, card) for card in self.cards)
        return self if new == self.cards else replace(self, cards=new)

    # In a note

    def nodes(self, note_id: int) -> list[Node]:
        """The cards as the nodes of the board's note, in their order. A placed row's node is
        empty: search finds the row in its own note."""
        return [
            Node(
                id=card.id,
                note_id=note_id,
                parent_id=None,
                position=position,
                type=card.type if card.own else NodeType.LINE,
                content=card.text if card.own else "",
                style=Style(),
                source_page=None,
                image_path=card.image_path if card.own else None,
                graph=card.graph if card.own else None,
            )
            for position, card in enumerate(self.cards)
        ]

    def layout(self) -> dict[str, object]:
        """What the nodes do not hold, for a version or a draft (JSON)."""
        return {
            "cards": [[card.id, card.x, card.y, card.source] for card in self.cards],
            "lines": [[ln.start, ln.end, ln.label, ln.arrow.value] for ln in self.lines],
        }


def board_from(title: str, nodes: Iterable[Node], layout: Mapping[str, object]) -> Board:
    """The board of a note's ``nodes`` and its stored ``layout`` (``Board.layout``)."""
    places: dict[int, tuple[float, float, int | None]] = {}
    for item in _items(layout.get("cards")):
        card_id, x, y, source = item
        places[int(card_id)] = (float(x), float(y), None if source is None else int(source))
    cards = []
    for node in sorted(nodes, key=lambda n: n.position):
        x, y, source = places.get(node.id, (0.0, 0.0, None))
        if source is not None:
            cards.append(Card(node.id, x, y, source=source))
        else:
            cards.append(
                Card(node.id, x, y, node.content, None, node.type, node.image_path, node.graph)
            )
    known = {card.id for card in cards}
    lines = tuple(
        Line(int(start), int(end), str(label), Arrow(arrow))
        for start, end, label, arrow in _items(layout.get("lines"))
        if start in known and end in known
    )
    return Board(title, tuple(cards), lines)


def _items(value: object) -> list[tuple[Any, ...]]:
    return [tuple(item) for item in value] if isinstance(value, list) else []


# Finding a place, and the way from card to card


def box_of(card: Card, size: Size) -> Box:
    width, height = size
    return (card.x - width / 2, card.y - height / 2, card.x + width / 2, card.y + height / 2)


def bounds(boxes: Iterable[Box]) -> Box | None:
    """The box around every box; None if there is none."""
    found = list(boxes)
    if not found:
        return None
    return (
        min(b[0] for b in found),
        min(b[1] for b in found),
        max(b[2] for b in found),
        max(b[3] for b in found),
    )


def _meet(first: Box, second: Box, room: float) -> bool:
    return (
        first[0] < second[2] + room
        and second[0] < first[2] + room
        and first[1] < second[3] + room
        and second[1] < first[3] + room
    )


def free_place(near: tuple[float, float], size: Size, taken: Sequence[Box]) -> tuple[float, float]:
    """The middle for a card of ``size``, as near to ``near`` as the cards there leave room."""
    width, height = size
    step_x, step_y = (width + ROOM) / 2, (height + ROOM) / 2

    def fits(x: float, y: float) -> bool:
        box = (x - width / 2, y - height / 2, x + width / 2, y + height / 2)
        return not any(_meet(box, other, ROOM - 1) for other in taken)

    if fits(*near):
        return near
    reach = 1
    while True:
        # A ring of places at a time, the nearest of each ring first; down before up.
        ring = [
            (near[0] + i * step_x, near[1] + j * step_y)
            for i in range(-reach, reach + 1)
            for j in range(-reach, reach + 1)
            if max(abs(i), abs(j)) == reach
        ]
        ring.sort(key=lambda p: (math.hypot(p[0] - near[0], p[1] - near[1]), -p[1], -p[0]))
        found = next((place for place in ring if fits(*place)), None)
        if found is not None:
            return found
        reach += 1


def next_card(board: Board, card_id: int, way: Way) -> int | None:
    """The nearest card ``way`` of this one, straight ahead before off to the side."""
    here = board[card_id]
    best: tuple[float, int] | None = None
    for card in board.cards:
        across, down = card.x - here.x, card.y - here.y
        ahead, aside = {
            Way.RIGHT: (across, abs(down)),
            Way.LEFT: (-across, abs(down)),
            Way.DOWN: (down, abs(across)),
            Way.UP: (-down, abs(across)),
        }[way]
        if card.id == card_id or ahead <= 0:
            continue
        score = ahead + 2 * aside
        if best is None or score < best[0]:
            best = (score, card.id)
    return None if best is None else best[1]


def nearest_card(board: Board, place: tuple[float, float]) -> int | None:
    """The card nearest to a place, for the focus after a card there is gone."""
    if not board.cards:
        return None
    return min(board.cards, key=lambda c: math.hypot(c.x - place[0], c.y - place[1])).id


# Tidy as mind map


def tidied(board: Board, centre: int, size_of: Callable[[int], Size]) -> Board:
    """The board laid out as a mind map around ``centre``, which stays where it is: the
    cards joined to it on its right and its left, theirs beyond them, following the lines.
    Cards not joined to it, even through others, keep their places among themselves and go
    below the map. No line is made or taken away."""
    board[centre]
    children, depth = _mind_map(board, centre)
    heights: dict[int, float] = {}
    for card_id in sorted(depth, key=lambda i: -depth[i]):
        below = children[card_id]
        total = sum(heights[i] for i in below) + GAP_Y * max(len(below) - 1, 0)
        heights[card_id] = max(size_of(card_id)[1], total)
    middle = board[centre]
    places = {centre: (middle.x, middle.y)}
    right, left = _two_sides(children[centre], heights)
    for side, way in ((right, 1.0), (left, -1.0)):
        _lay_side(side, way, middle, size_of, children, heights, places)
    result = board.moved(places)
    apart = [card for card in board.cards if card.id not in depth]
    if not apart:
        return result
    laid = bounds(box_of(result[i], size_of(i)) for i in depth)
    rest = bounds(box_of(card, size_of(card.id)) for card in apart)
    assert laid is not None and rest is not None
    across = (laid[0] + laid[2]) / 2 - (rest[0] + rest[2]) / 2
    down = laid[3] + GAP_BELOW - rest[1]
    return result.moved_by((card.id for card in apart), across, down)


def _mind_map(board: Board, centre: int) -> tuple[dict[int, list[int]], dict[int, int]]:
    """Each card reached from ``centre``: the cards under it, and how far out it is. The
    first line to reach a card decides whose it is."""
    joined: dict[int, list[int]] = {card.id: [] for card in board.cards}
    for line in board.lines:
        joined[line.start].append(line.end)
        joined[line.end].append(line.start)
    children: dict[int, list[int]] = {centre: []}
    depth = {centre: 0}
    queue = deque([centre])
    while queue:
        card_id = queue.popleft()
        for other in joined[card_id]:
            if other not in depth:
                depth[other] = depth[card_id] + 1
                children[other] = []
                children[card_id].append(other)
                queue.append(other)
    return children, depth


def _two_sides(ids: list[int], heights: Mapping[int, float]) -> tuple[list[int], list[int]]:
    """The centre's branches in two halves of about the same height, the first on the right."""
    if len(ids) < 2:
        return ids, []
    total = sum(heights[i] for i in ids)
    cut, reached, best = 1, 0.0, math.inf
    for index, card_id in enumerate(ids[:-1], start=1):
        reached += heights[card_id]
        uneven = abs(total - 2 * reached)
        if uneven < best:
            cut, best = index, uneven
    return ids[:cut], ids[cut:]


def _lay_side(
    ids: list[int],
    way: float,
    middle: Card,
    size_of: Callable[[int], Size],
    children: Mapping[int, list[int]],
    heights: Mapping[int, float],
    places: dict[int, tuple[float, float]],
) -> None:
    """Lay out one side of the map, a column for each step away from the centre."""
    edge = middle.x + way * (size_of(middle.id)[0] / 2 + GAP_X)
    level = [(ids, middle.y)]
    while any(group for group, _ in level):
        following: list[tuple[list[int], float]] = []
        widest = 0.0
        for group, centre_y in level:
            height = sum(heights[i] for i in group) + GAP_Y * max(len(group) - 1, 0)
            top = centre_y - height / 2
            for card_id in group:
                width = size_of(card_id)[0]
                y = top + heights[card_id] / 2
                places[card_id] = (edge + way * width / 2, y)
                following.append((children[card_id], y))
                widest = max(widest, width)
                top += heights[card_id] + GAP_Y
        edge += way * (widest + GAP_X)
        level = following


# Undo


class BoardHistory:
    """An open board and its undo steps. Like a note's (``core.history``) they go back past
    a save, until the board is changed some other way or the app closes.

    ``clock`` gives the time in seconds (tests pass their own)."""

    def __init__(self, board: Board, *, clock: Callable[[], float] = time.monotonic) -> None:
        self._board = self._saved = board
        self._undo: list[tuple[str, Board]] = []  # the label, and the board before it
        self._redo: list[tuple[str, Board]] = []  # the label, and the board after it
        self._clock = clock
        self._merge: object = None  # edits with the same key, close together, are one step
        self._merged_at = 0.0
        self._last_id = min([0, *board.ids()])

    @property
    def board(self) -> Board:
        return self._board

    @property
    def saved(self) -> Board:
        """The board as it is stored."""
        return self._saved

    @property
    def changed(self) -> bool:
        return self._board != self._saved

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    @property
    def undo_label(self) -> str | None:
        return self._undo[-1][0] if self._undo else None

    @property
    def redo_label(self) -> str | None:
        return self._redo[-1][0] if self._redo else None

    def new_id(self) -> int:
        """An id for a new card: negative until the board is stored."""
        self._last_id -= 1
        return self._last_id

    def push(self, label: str, board: Board, *, merge: object = None) -> bool:
        """Record an edit as one undo step. False if it changed nothing. An edit with the
        same ``merge`` key as the last one, made right after it, joins its step."""
        if board == self._board:
            return False
        now = self._clock()
        self._last_id = min([self._last_id, *board.ids()])  # a draft brings ids of its own
        joins = (
            merge is not None
            and merge == self._merge
            and bool(self._undo)
            and now - self._merged_at <= MERGE_PAUSE
        )
        if not joins:
            self._undo.append((label, self._board))
        self._redo.clear()
        self._board = board
        self._merge, self._merged_at = merge, now
        return True

    def undo(self) -> Board:
        if not self._undo:
            raise BoardError("nothing to undo")
        label, before = self._undo.pop()
        self._redo.append((label, self._board))
        self._board, self._merge = before, None
        return before

    def redo(self) -> Board:
        if not self._redo:
            raise BoardError("nothing to redo")
        label, after = self._redo.pop()
        self._undo.append((label, self._board))
        self._board, self._merge = after, None
        return after

    def returning(self) -> dict[int, int]:
        """Before a save: cards an undo brought back after a save had deleted them need a new
        id, as a new card does. Returns them (old: new); the undo steps follow."""
        stored = set(self._saved.ids())
        back = {i: self.new_id() for i in self._board.ids() if i > 0 and i not in stored}
        self._renumber(back)
        return back

    def stored(self, ids: Mapping[int, int]) -> None:
        """The board was stored, and its new cards got ``ids`` (old: new)."""
        self._renumber(ids)
        self._saved, self._merge = self._board, None

    def _renumber(self, ids: Mapping[int, int]) -> None:
        if ids:
            self._board = self._board.renumbered(ids)
            self._saved = self._saved.renumbered(ids)
            self._undo = [(label, board.renumbered(ids)) for label, board in self._undo]
            self._redo = [(label, board.renumbered(ids)) for label, board in self._redo]


# What a card says


def card_name(type_: NodeType, content: str, limit: int = NAME_LENGTH) -> str:
    """A card on one line, for a list of lines, a hint or a screen reader."""
    if type_ is NodeType.TABLE:
        text = " · ".join(t for _, _, t in Table.from_json(content).cells() if t) or "Table"
    elif type_ is NodeType.IMAGE:
        text = content or "Picture"
    elif type_ is NodeType.EQUATION:
        text = content or "Equation"
    else:
        text = content or "Empty card"
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def name_of(card: Card, rows: Mapping[int, PlacedRow], limit: int = NAME_LENGTH) -> str:
    """``card_name`` of a card, placed or not. ``rows``: the placed rows by ``source``."""
    if card.source is None:
        return card_name(card.type, card.text, limit)
    row = rows.get(card.source)
    return "Deleted row" if row is None else card_name(row.type, row.content, limit)


def line_text(board: Board, line: Line, rows: Mapping[int, PlacedRow]) -> str:
    """ "A → B: label", with a plain dash instead of the arrow for a line without one."""
    start, end = (name_of(board[i], rows) for i in line.key)
    if line.arrow is Arrow.FROM:
        start, end = end, start
    sign = {Arrow.NONE: "\u2013", Arrow.BOTH: "↔"}.get(line.arrow, "→")
    said = f"{start} {sign} {end}"
    return f"{said}: {line.label}" if line.label else said


def export_forest(board: Board, rows: Mapping[int, PlacedRow]) -> list[TreeNode]:
    """The board as rows for ``core.markdown``: its title, its cards, each placed one with the
    note it comes from, then its lines."""
    made = 0

    def node(
        type_: NodeType, content: str, image: str | None = None, graph: str | None = None
    ) -> TreeNode:
        nonlocal made
        made += 1
        return TreeNode(
            Node(made, 0, None, made, type_, content, Style(), None, image, graph=graph)
        )

    cards = node(NodeType.HEADING, "Cards")
    for card in board.cards:
        if card.source is None:
            cards.children.append(node(card.type, card.text, card.image_path, card.graph))
            continue
        row = rows.get(card.source)
        if row is None:
            continue
        page = "" if row.source_page is None else f", page {row.source_page}"
        origin = f"{row.note_title}{page}" + (" (deleted from its note)" if row.deleted else "")
        if row.type in (NodeType.TABLE, NodeType.EQUATION, NodeType.IMAGE):
            cards.children.append(node(row.type, row.content, row.image_path, row.graph))
            cards.children.append(node(NodeType.LINE, f"From {origin}"))
        else:
            cards.children.append(node(NodeType.LINE, f"{row.content} ({origin})"))
    top = node(NodeType.CHAPTER, board.title)
    if cards.children:
        top.children.append(cards)
    if board.lines:
        lines = node(NodeType.HEADING, "Lines")
        lines.children = [node(NodeType.LINE, line_text(board, line, rows)) for line in board.lines]
        top.children.append(lines)
    return [top]

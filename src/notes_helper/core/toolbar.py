"""What the edit toolbar offers, and how its edits act on a selection (task 4.2).
Must not import Qt.

Every toolbar edit takes the selected node ids as a collection, so multi-select (task
4.3) plugs in unchanged. An edit on several nodes is one undo step. Ids that are gone,
or that sit inside another selected node's subtree where that would act twice (indent,
outdent, delete), are skipped.

"Move under…" (task 4.4) offers ``move_targets``: every node the selection could move
under without going under itself, searchable with ``filter_targets``.

Dragging (task 4.5) drops the selection before, after or inside a node (``drop``); a
drop onto or into the selection, under a picture, or that changes nothing is refused
with no command. ``move_up`` and ``move_down`` are its keyboard alternative: each
selected block swaps places with the sibling above or below it.

Pictures pasted or picked while editing are files in the note's ``images`` folder.
``PastedPictures`` keeps their bytes and makes each file exist exactly while a node in
the edited tree shows it: undo removes it, redo writes it back. Pictures the importer saved
are never touched.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Iterable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import Final

from notes_helper.core import marks
from notes_helper.core.callout import CALLOUT_TYPES, Callout, callout_of
from notes_helper.core.drawing import kind_of
from notes_helper.core.history import (
    ChangeType,
    Command,
    DropBlock,
    Indent,
    Insert,
    MakeEquation,
    Move,
    MoveMany,
    Outdent,
    RemoveLine,
    SetEquation,
    SetGraph,
    SetMarks,
    SetStyle,
    SetTable,
)
from notes_helper.core.marks import Format
from notes_helper.core.model import Node, NodeType, Style
from notes_helper.core.table import Table, Widths, node_text
from notes_helper.core.text_selection import TextSpan
from notes_helper.core.tree import Tree

# Toolbar choices: (stored value, label). None is the default for the node's type.
BLOCK_TYPES: Final[tuple[tuple[NodeType, str], ...]] = (
    (NodeType.CHAPTER, "Chapter"),
    (NodeType.HEADING, "Heading"),
    (NodeType.BLOCK, "Normal Block"),
    (NodeType.LINE, "Line"),
)
SIZES: Final[tuple[tuple[str | None, str], ...]] = (
    (None, "Default"),
    ("small", "Small"),
    ("large", "Large"),
    ("huge", "Huge"),
)
# Inline formatting (task 6.4): (format, label), in the toolbar's order.
FORMATS: Final[tuple[tuple[Format, str], ...]] = (
    (Format.BOLD, "Bold"),
    (Format.ITALIC, "Italic"),
    (Format.CODE, "Code"),
    (Format.MATH, "Formula"),
)
# Highlights (task 6.16): (format, label), in the popover's order. Yellow comes first: it
# is what Ctrl/Cmd+Shift+H uses until another colour is chosen.
HIGHLIGHT_COLOURS: Final[tuple[tuple[Format, str], ...]] = (
    (Format.HIGHLIGHT_YELLOW, "Yellow"),
    (Format.HIGHLIGHT_GREEN, "Green"),
    (Format.HIGHLIGHT_BLUE, "Blue"),
    (Format.HIGHLIGHT_PINK, "Pink"),
    (Format.HIGHLIGHT_ORANGE, "Orange"),
)
HIGHLIGHT_LABEL: Final = "Highlight"
# The eye toggle (task 6.17): what it does now, as its tooltip, menu text and undo label.
HIDE_LABEL: Final = "Hide in study mode"
SHOW_LABEL: Final = "Show in study mode"
SIZE_SCALE: Final[dict[str, float]] = {"small": 0.85, "large": 1.25, "huge": 1.6}
COLOURS: Final[tuple[tuple[str, str], ...]] = (
    ("white", "White"),
    ("blue", "Blue"),
    ("green", "Green"),
    ("yellow", "Yellow"),
    ("red", "Red"),
)
INSERT_TYPES: Final[tuple[tuple[NodeType, str], ...]] = (
    (NodeType.CHAPTER, "Chapter"),  # task 6.6
    (NodeType.HEADING, "Heading"),
    (NodeType.BLOCK, "Block"),
    (NodeType.LINE, "Line"),  # task 6.6
    (NodeType.IMAGE, "Image"),
    (NodeType.TABLE, "Table"),
)
# Quick insert keys (task 6.6), in Qt's portable form ("Ctrl" is Cmd on macOS): the
# Word and Google Docs habit of Ctrl+Alt and a digit. A table keeps Ctrl+Shift+T (6.9).
# Not in the shortcut table yet: task 6.15 makes them recordable.
INSERT_KEYS: Final[dict[NodeType, str]] = {
    NodeType.CHAPTER: "Ctrl+Alt+1",
    NodeType.HEADING: "Ctrl+Alt+2",
    NodeType.BLOCK: "Ctrl+Alt+3",
    NodeType.LINE: "Ctrl+Alt+4",
    NodeType.IMAGE: "Ctrl+Alt+5",
}
# Quick type switch (task 8.3): the insert keys' digits with Shift in place of Alt. No key
# for a picture: a text row cannot become one. On macOS, Cmd+Shift+3 and 4 take
# screenshots, so all four use Control there ("Meta" in Qt's portable form).
TYPE_KEYS: Final[dict[NodeType, str]] = {
    NodeType.CHAPTER: "Ctrl+Shift+1",
    NodeType.HEADING: "Ctrl+Shift+2",
    NodeType.BLOCK: "Ctrl+Shift+3",
    NodeType.LINE: "Ctrl+Shift+4",
}
MAC_TYPE_KEYS: Final[dict[NodeType, str]] = {
    NodeType.CHAPTER: "Meta+Shift+1",
    NodeType.HEADING: "Meta+Shift+2",
    NodeType.BLOCK: "Meta+Shift+3",
    NodeType.LINE: "Meta+Shift+4",
}
# Types whose text is not plain formatted text: no bold, highlight or type change. An
# equation (task 7.24) takes a highlight all the same, over the whole equation.
_NO_FORMAT: Final = frozenset({NodeType.IMAGE, NodeType.TABLE, NodeType.EQUATION})
EQUATION_LABEL: Final = "Equation…"  # Format dropdown and row menu (task 7.24)
EDIT_EQUATION_LABEL: Final = "Edit equation…"
TYPE_EQUATION_LABEL: Final = "Type this equation…"
CALLOUT_LABEL: Final = "Callout"  # Format dropdown and row menu (task 8.13)
NO_CALLOUT_LABEL: Final = "No callout"
INSIDE_CALLOUT_TEXT: Final = "This row is already inside a callout."
HOLDS_CALLOUT_TEXT: Final = "This row already has a callout under it."
CARD_LABEL: Final = "Make a flashcard"  # row menu (task 8.8)
NO_CARD_LABEL: Final = "Remove flashcard"
NO_ANSWER_TEXT: Final = "Put the answer under this row first, then make it a flashcard."
GRAPH_LABEL: Final = "Graph…"  # Insert and row menu (task 8.10)
CHART_LABEL: Final = "Chart…"  # the same (task 9.21)
DIAGRAM_LABEL: Final = "Diagram…"  # the same (task 9.25)
TABLE_CHART_LABEL: Final = "Make chart…"  # a table's row menu
MOVE_UNDER_LABEL: Final = "Move under…"  # edit bar and row menu (tasks 4.4, 8.30)
EDIT_GRAPH_LABEL: Final = "Edit graph…"
EDIT_CHART_LABEL: Final = "Edit chart…"
EDIT_DIAGRAM_LABEL: Final = "Edit diagram…"
EDIT_CAPTION_LABEL: Final = "Edit caption"
SAVE_GRAPH_LABEL: Final = "Save to Saved graphs"

NOTES_DIR: Final = "notes"
IMAGES_DIR: Final = "images"  # the same folder the importer uses
PASTED_PREFIX: Final = "pasted-"


def size_scale(size: str | None) -> float:
    """How much bigger than its type's default a node's text is drawn."""
    return SIZE_SCALE.get(size or "", 1.0)


def in_order(tree: Tree, ids: Iterable[int]) -> list[int]:
    """The ids still in the tree, in reading order."""
    wanted = {i for i in ids if i in tree}
    return [n.id for n in tree.walk() if n.id in wanted]


def outermost(tree: Tree, ids: Iterable[int]) -> list[int]:
    """The ids in reading order, leaving out any inside another one's subtree."""
    order = in_order(tree, ids)
    chosen = set(order)
    return [i for i in order if not any(tree.is_ancestor(a, i) for a in chosen if a != i)]


def set_type(tree: Tree, ids: Collection[int], type: NodeType) -> list[Command]:
    """Change the type of each selected text node (pictures and tables keep theirs)."""
    return [ChangeType(i, type) for i in in_order(tree, ids) if tree[i].type not in _NO_FORMAT]


def set_size(tree: Tree, ids: Collection[int], size: str | None) -> list[Command]:
    return [
        SetStyle(i, replace(tree[i].style, size=size), label="Change size")
        for i in in_order(tree, ids)
    ]


def set_colour(tree: Tree, ids: Collection[int], colour: str | None) -> list[Command]:
    return [
        SetStyle(i, replace(tree[i].style, colour=colour), label="Change colour")
        for i in in_order(tree, ids)
    ]


def set_pill(tree: Tree, ids: Collection[int], pill: bool | None) -> list[Command]:
    """Draw each selected line as a pill (True), as plain text (False) or by the
    automatic rule (None). Other nodes are left alone: only lines can be pills. A callout
    made a pill is no longer a callout."""
    commands: list[Command] = []
    for i in in_order(tree, ids):
        if tree[i].type is not NodeType.LINE:
            continue
        style = replace(tree[i].style, pill=pill)
        if pill:
            style = replace(style, callout=None)
        if style != tree[i].style:
            commands.append(SetStyle(i, style, label="Change pill"))
    return commands


@dataclass(frozen=True)
class CalloutState:
    """What the Callout menu shows for a selection."""

    preset: Callout | None  # the one every row that can be a callout has, if they agree
    can_set: bool  # a line or block is selected
    can_clear: bool  # one of them is a callout


def callout_state(tree: Tree, ids: Collection[int]) -> CalloutState:
    found = [callout_of(tree[i]) for i in _callout_rows(tree, ids)]
    preset = found[0] if len(set(found)) == 1 else None
    return CalloutState(preset, bool(found), any(p is not None for p in found))


def _callout_rows(tree: Tree, ids: Collection[int]) -> list[int]:
    """The lines and blocks among ``ids``, without those under another one of them: one
    box goes around both."""
    return outermost(tree, [i for i in ids if i in tree and tree[i].type in CALLOUT_TYPES])


def callout_refusal(tree: Tree, ids: Collection[int], preset: Callout | None) -> str | None:
    """Why the selection cannot get ``preset``, or None if it can: a callout never goes
    inside another. Changing the preset of a callout is fine whatever is under it."""
    if preset is None:
        return None
    for i in _callout_rows(tree, ids):
        parent = tree[i].parent_id
        while parent is not None:
            if callout_of(tree[parent]) is not None:
                return INSIDE_CALLOUT_TEXT
            parent = tree[parent].parent_id
        if callout_of(tree[i]) is None and any(
            callout_of(n) is not None for n in tree.subtree(i) if n.id not in ids
        ):
            return HOLDS_CALLOUT_TEXT
    return None


def set_callout(tree: Tree, ids: Collection[int], preset: Callout | None) -> list[Command]:
    """Box each selected line or block, with what is under it, as ``preset``; None takes the
    box off every selected row. Selected rows under another selected one share its box,
    so any callout of their own goes. Nothing if it is refused (``callout_refusal``)."""
    if callout_refusal(tree, ids, preset) is not None:
        return []
    tops = set(_callout_rows(tree, ids))
    label = CALLOUT_LABEL if preset is not None else "Remove callout"
    commands: list[Command] = []
    for i in in_order(tree, ids):
        if tree[i].type not in CALLOUT_TYPES:
            continue
        style = replace(tree[i].style, callout=preset if i in tops else None)
        if style != tree[i].style:
            commands.append(SetStyle(i, style, label=label))
    return commands


def is_card(tree: Tree, node_id: int) -> bool:
    """Whether the row is a flashcard (task 8.8): made one, and with an answer under it."""
    return tree[node_id].style.card is True and bool(tree.children(node_id))


def card_state(tree: Tree, ids: Collection[int]) -> bool | None:
    """True if every row of ``ids`` that can be a flashcard is one, False if some is not,
    None if none can be: a card's answer is what is under its row."""
    states = [is_card(tree, i) for i in ids if i in tree and tree.children(i)]
    return all(states) if states else None


def set_card(tree: Tree, ids: Collection[int], card: bool) -> list[Command]:
    """Make each selected row that has something under it a flashcard, or stop every
    selected row being one. The rows with nothing under them are left alone."""
    label = CARD_LABEL if card else NO_CARD_LABEL
    return [
        SetStyle(i, replace(tree[i].style, card=True if card else None), label=label)
        for i in in_order(tree, ids)
        if (tree[i].style.card is True) is not card and (not card or tree.children(i))
    ]


def set_format(tree: Tree, ids: Collection[int], fmt: Format) -> list[Command]:
    """``fmt`` over the whole text of each selected node, as rows (none being typed in)
    are selected: off if every one already has it throughout, else on for all. Pictures
    and empty rows are left alone: a caption stays plain text, and so do table cells."""
    chosen = _text_rows(tree, ids)
    on = not all(marks.covers(tree[i].marks, 0, len(tree[i].content), fmt) for i in chosen)
    label = dict(FORMATS)[fmt]
    return [
        SetMarks(i, marks.set_format(tree[i].marks, len(tree[i].content), fmt, on=on), label=label)
        for i in chosen
    ]


def _text_rows(tree: Tree, ids: Collection[int]) -> list[int]:
    return [i for i in in_order(tree, ids) if tree[i].type not in _NO_FORMAT and tree[i].content]


def _highlight_rows(tree: Tree, ids: Collection[int]) -> list[int]:
    """Rows a highlight acts on: text rows, and equations as a whole (task 7.24)."""
    return [
        i
        for i in in_order(tree, ids)
        if tree[i].content and (tree[i].type not in _NO_FORMAT or tree[i].type is NodeType.EQUATION)
    ]


def _whole_rows(tree: Tree, ids: Collection[int]) -> list[TextSpan]:
    return [TextSpan(i, 0, len(tree[i].content)) for i in _highlight_rows(tree, ids)]


def set_highlight(tree: Tree, ids: Collection[int], colour: Format | None) -> list[Command]:
    """The whole text of each selected row highlighted in ``colour`` (None: no highlight).
    Rows it would not change, pictures and empty rows are left alone."""
    return set_text_highlight(tree, _whole_rows(tree, ids), colour)


def toggle_highlight(tree: Tree, ids: Collection[int], colour: Format) -> list[Command]:
    """Ctrl/Cmd+Shift+H on selected rows: no highlight if every one is highlighted
    throughout already, else all of them in ``colour``."""
    return toggle_text_highlight(tree, _whole_rows(tree, ids), colour)


def can_highlight(tree: Tree, spans: Iterable[TextSpan]) -> bool:
    """Whether some of ``spans`` can take a highlight: not a table's text or a caption."""
    return bool(_highlight_rows(tree, {span.node_id for span in spans}))


def set_text_highlight(
    tree: Tree, spans: Iterable[TextSpan], colour: Format | None
) -> list[Command]:
    """Text selected while reading (task 9.28) highlighted in ``colour`` (None: no
    highlight), an equation whole. Tables, and rows it would not change, are left alone."""
    commands: list[Command] = []
    for span in _highlight_spans(tree, spans):
        node = tree[span.node_id]
        size = len(node.content)
        new = marks.set_highlight(node.marks, size, span.start, span.end, colour)
        if new != marks.normalise(node.marks, size):
            commands.append(SetMarks(node.id, new, label=HIGHLIGHT_LABEL))
    return commands


def toggle_text_highlight(tree: Tree, spans: Iterable[TextSpan], colour: Format) -> list[Command]:
    """Ctrl/Cmd+Shift+H on selected text: no highlight if all of it has one already, else all
    of it in ``colour``."""
    chosen = _highlight_spans(tree, spans)
    on = not all(marks.highlighted(tree[s.node_id].marks, s.start, s.end) for s in chosen)
    return set_text_highlight(tree, chosen, colour if on else None)


def _highlight_spans(tree: Tree, spans: Iterable[TextSpan]) -> list[TextSpan]:
    """The spans a highlight acts on, in reading order."""
    by_id = {span.node_id: span for span in spans}
    return [by_id[i] for i in _highlight_rows(tree, by_id)]


def rows_hidden_state(tree: Tree, ids: Collection[int]) -> bool | None:
    """The eye toggle on selected rows: True if every highlight in their text is hidden,
    False if one is shown, None if they have no highlight."""
    states = [
        marks.hidden_state(tree[i].marks, len(tree[i].content), 0, len(tree[i].content))
        for i in _highlight_rows(tree, ids)
    ]
    known = [s for s in states if s is not None]
    return all(known) if known else None


def toggle_hidden(tree: Tree, ids: Collection[int]) -> tuple[list[Command], str]:
    """The eye toggle on selected rows: show every highlight in their text if all are
    hidden, else hide them all. The commands and their undo label."""
    state = rows_hidden_state(tree, ids)
    if state is None:
        return [], HIDE_LABEL
    label = SHOW_LABEL if state else HIDE_LABEL
    commands: list[Command] = []
    for i in _highlight_rows(tree, ids):
        node = tree[i]
        size = len(node.content)
        if marks.hidden_state(node.marks, size, 0, size) is not state:
            continue  # no highlight, or already as wanted
        new = marks.toggle_hidden(node.marks, size, 0, size)
        commands.append(SetMarks(i, new, label=label))
    return commands, label


def indent(tree: Tree, ids: Collection[int]) -> list[Command]:
    return [Indent(i) for i in outermost(tree, ids)]


def outdent(tree: Tree, ids: Collection[int]) -> list[Command]:
    # Last first, so each keeps the siblings after it as they were.
    return [Outdent(i) for i in reversed(outermost(tree, ids))]


def remove_lines(tree: Tree, ids: Collection[int]) -> list[Command]:
    return [RemoveLine(i) for i in in_order(tree, ids)]


def drop_blocks(tree: Tree, ids: Collection[int]) -> list[Command]:
    return [DropBlock(i) for i in outermost(tree, ids)]


@dataclass(frozen=True)
class MoveTarget:
    """A parent the selection can move under, as the "Move under…" picker lists it."""

    node_id: int
    depth: int  # 0 for a top-level node
    type: NodeType
    text: str  # the node's text on one line; "(empty)" if it has none


EMPTY_TARGET_TEXT: Final = "(empty)"


def move_targets(tree: Tree, ids: Collection[int]) -> list[MoveTarget]:
    """Every node the selection can move under, in reading order: not a selected node or
    anything inside one (that would make a cycle), and not a picture or a table. Empty for
    an empty selection."""
    tops = outermost(tree, ids)
    if not tops:
        return []
    moving = {n.id for i in tops for n in tree.subtree(i)}
    targets: list[MoveTarget] = []
    depth: dict[int | None, int] = {None: -1}
    for node in tree.walk():
        depth[node.id] = depth[node.parent_id] + 1
        if node.id in moving or node.type in _NO_FORMAT:
            continue
        text = " ".join(node_text(node).split()) or EMPTY_TARGET_TEXT
        targets.append(MoveTarget(node.id, depth[node.id], node.type, text))
    return targets


def filter_targets(targets: Iterable[MoveTarget], query: str) -> list[MoveTarget]:
    """The targets whose text holds every word of ``query``, ignoring case."""
    words = query.casefold().split()
    return [t for t in targets if all(w in t.text.casefold() for w in words)]


def move_under(tree: Tree, ids: Collection[int], parent_id: int) -> list[Command]:
    """Move the selection, each node with its subtree, to the end of ``parent_id``'s
    children, keeping its reading order, as one command. Nothing if there is nothing to
    move or ``parent_id`` is not a target (inside the selection, a picture, gone)."""
    if parent_id not in {t.node_id for t in move_targets(tree, ids)}:
        return []
    return [MoveMany(tuple(outermost(tree, ids)), parent_id, label="Move under")]


class DropPlace(StrEnum):
    """Where a dragged selection lands, next to the node it is dropped on."""

    BEFORE = "before"  # a sibling just above it
    AFTER = "after"  # a sibling just below it (and its subtree)
    INSIDE = "inside"  # its last child


def drop_spot(
    tree: Tree, ids: Collection[int], target_id: int, place: DropPlace
) -> tuple[int | None, int] | None:
    """Where dropping the selection on ``target_id`` puts it: (parent, index among the
    parent's children once moved). None if the drop is refused: nothing to move, the
    target is gone or inside the selection (a node never goes under itself), the new
    parent is a picture or a table, or the selection would end up where it already is."""
    tops = outermost(tree, ids)
    if not tops or target_id not in tree:
        return None
    moving = {n.id for i in tops for n in tree.subtree(i)}
    if target_id in moving:
        return None
    parent_id = target_id if place is DropPlace.INSIDE else tree[target_id].parent_id
    if parent_id is not None and tree[parent_id].type in _NO_FORMAT:
        return None
    before = [n.id for n in tree.children(parent_id)]
    siblings = [i for i in before if i not in moving]
    if place is DropPlace.INSIDE:
        index = len(siblings)
    else:
        index = siblings.index(target_id) + int(place is DropPlace.AFTER)
    # Not by trying the move: this runs at every mouse move, over the whole note (task 9.17).
    if siblings[:index] + tops + siblings[index:] == before:
        return None
    return parent_id, index


@dataclass(frozen=True)
class DropLevel:
    """One indent level a drag can land on in the gap between two rows (task 6.7):
    dropped there, the nodes get ``depth`` (0: top level) by going ``place`` of
    ``target_id``."""

    depth: int
    target_id: int
    place: DropPlace


def node_depth(tree: Tree, node_id: int) -> int:
    """How many ancestors the node has: 0 for a top-level node."""
    count = 0
    parent_id = tree[node_id].parent_id
    while parent_id is not None:
        count += 1
        parent_id = tree[parent_id].parent_id
    return count


def drop_levels(
    tree: Tree, above: int | None, below: int | None, hoist: int | None = None
) -> list[DropLevel]:
    """The levels a drop between the row ``above`` and the next row shown, ``below``,
    can land on, shallowest first. None for ``above`` is the top of the page, for
    ``below`` its end; neither may be a dragged node (skip those rows first).

    The deepest level makes the nodes the first child of ``above`` (its last if its
    children are folded away); a picture or a table takes no children, so then it is
    ``above``'s own level. Each shallower level goes after ``above``'s ancestor at that
    depth, down to ``below``'s level: going shallower than the next row would land the
    nodes somewhere else in the note. With a hoisted node, the drop stays inside it."""
    if any(i is not None and i not in tree for i in (above, below)):
        return []
    floor = 0 if hoist is None or hoist not in tree else node_depth(tree, hoist) + 1
    if above is None:
        if below is None or node_depth(tree, below) < floor:
            return []
        return [DropLevel(node_depth(tree, below), below, DropPlace.BEFORE)]
    above_depth = node_depth(tree, above)
    deepest = above_depth + int(tree[above].type not in _NO_FORMAT)
    shallowest = max(node_depth(tree, below) if below is not None else 0, floor)
    chain = [above]  # above, then its ancestors: chain[k] is at depth above_depth - k
    while (parent := tree[chain[-1]].parent_id) is not None:
        chain.append(parent)
    levels: list[DropLevel] = []
    for level in range(shallowest, deepest + 1):
        if level > above_depth:
            if below is not None and node_depth(tree, below) == level:
                levels.append(DropLevel(level, below, DropPlace.BEFORE))
            else:
                levels.append(DropLevel(level, above, DropPlace.INSIDE))
        else:
            levels.append(DropLevel(level, chain[above_depth - level], DropPlace.AFTER))
    return levels


def drop(tree: Tree, ids: Collection[int], target_id: int, place: DropPlace) -> list[Command]:
    """Move the selection, each node with its subtree and in reading order, to where it
    was dropped, as one command; nothing if the drop is refused (see ``drop_spot``)."""
    spot = drop_spot(tree, ids, target_id, place)
    if spot is None:
        return []
    return [MoveMany(tuple(outermost(tree, ids)), *spot, label="Move")]


def move_up(tree: Tree, ids: Collection[int]) -> list[Command]:
    """Each selected block swaps places with its sibling above. A block already first
    among its siblings stays, and so does one right below a selected block that stays."""
    return _shift(tree, ids, -1)


def move_down(tree: Tree, ids: Collection[int]) -> list[Command]:
    """``move_up`` the other way."""
    return _shift(tree, ids, 1)


def _shift(tree: Tree, ids: Collection[int], step: int) -> list[Command]:
    tops = outermost(tree, ids)
    # The block nearest the edge it moves towards goes first, making room for the next.
    order = tops if step < 0 else tops[::-1]
    label = "Move up" if step < 0 else "Move down"
    commands: list[Command] = []
    stuck: set[int] = set()
    for node_id in order:
        parent_id = tree[node_id].parent_id
        siblings = [n.id for n in tree.children(parent_id)]
        index = siblings.index(node_id) + step
        if not 0 <= index < len(siblings) or siblings[index] in stuck:
            stuck.add(node_id)
            continue
        command = Move(node_id, parent_id, index, label=label)
        tree = command.apply(tree)
        commands.append(command)
    return commands


def new_node(
    tree: Tree,
    after_id: int,
    node_id: int,
    type: NodeType,
    *,
    image_path: str | None = None,
) -> Insert:
    """A new empty node of ``type`` right after ``after_id`` (and its subtree). A new
    table has a header row and two rows of three empty cells."""
    after = tree[after_id]
    node = Node(
        id=node_id,
        note_id=after.note_id,
        parent_id=after.parent_id,
        position=0,
        type=type,
        content=Table.new().to_json() if type is NodeType.TABLE else "",
        style=Style(),
        source_page=None,
        image_path=image_path,
    )
    label = "Paste picture" if type is NodeType.IMAGE else f"Insert {type.value}"
    return Insert(node, after.parent_id, after.position + 1, label=label)


# Typed equations (task 7.24): insert, edit and turning a picture into one are each one
# undo step.


def new_equation(tree: Tree, after_id: int, node_id: int, source: str) -> Insert:
    """A new equation holding ``source`` right after ``after_id`` (and its subtree)."""
    insert = new_node(tree, after_id, node_id, NodeType.EQUATION)
    return replace(insert, node=replace(insert.node, content=source), label="Insert equation")


def edit_equation(tree: Tree, node_id: int, source: str) -> list[Command]:
    """The equation's source changed to ``source``; nothing if it is the same, or if the
    node is not an equation."""
    if node_id not in tree or tree[node_id].type is not NodeType.EQUATION:
        return []
    return [] if tree[node_id].content == source else [SetEquation(node_id, source)]


# Graphs (task 8.10), charts (task 9.21) and geometry diagrams (task 9.25): insert and edit are
# each one undo step.


def new_graph(
    tree: Tree, row_id: int | None, node_id: int, note_id: int, graph: str, hoist: int | None = None
) -> Insert:
    """A new graph, chart or diagram, placed as a picture is (``picture_place``); at the end of
    the note, or of the hoisted node, without a row to go by."""
    if row_id is not None and row_id in tree:
        parent_id, index = picture_place(tree, row_id, hoist)
    else:
        parent_id, index = hoist, None
    node = Node(
        id=node_id,
        note_id=note_id,
        parent_id=parent_id,
        position=0,
        type=NodeType.IMAGE,
        content="",
        style=Style(),
        source_page=None,
        image_path=None,
        graph=graph,
    )
    return Insert(node, parent_id, index, label=f"Insert {kind_of(graph)}")


def edit_graph(tree: Tree, node_id: int, graph: str) -> list[Command]:
    """The graph, chart or diagram changed to ``graph``; nothing if it is the same, or the row
    is none of them."""
    if node_id not in tree or tree[node_id].graph in (None, graph):
        return []
    return [SetGraph(node_id, graph, label=edit_graph_label(graph))]


def edit_graph_label(graph: str) -> str:
    """What undo calls a change to it."""
    return f"Edit {kind_of(graph)}"


def is_equation_picture(tree: Tree, node_id: int) -> bool:
    """An equation picture the importer made (task 7.3), which "Type this equation..."
    turns into a typed one: an imported picture with a caption (the importer gives only
    those the text they show), and no children (an equation has none)."""
    if node_id not in tree:
        return False
    node = tree[node_id]
    return (
        node.type is NodeType.IMAGE
        and node.graph is None
        and node.source_page is not None
        and bool(node.content.strip())
        and not tree.children(node_id)
    )


def make_equation(tree: Tree, node_id: int, source: str, label: str) -> list[Command]:
    """Turn the picture or text row into an equation holding ``source`` (nothing for a
    node with children, a table or an equation)."""
    if node_id not in tree or tree[node_id].type in _NO_FORMAT - {NodeType.IMAGE}:
        return []
    if tree.children(node_id) or not source.strip():
        return []
    return [MakeEquation(node_id, source, label=label)]


def picture_place(
    tree: Tree, row_id: int, hoist: int | None = None
) -> tuple[int | None, int | None]:
    """Where a pasted or inserted picture goes for the row ``row_id`` (task 6.13), as
    (parent, index; None: the end). A block, any row with children, or the hoisted
    node takes it as its last child: the student picked where it belongs. Any other
    row has it right after itself (and its subtree), as a sibling."""
    row = tree[row_id]
    if row_id == hoist or row.type is NodeType.BLOCK or tree.children(row_id):
        return row_id, None
    return row.parent_id, row.position + 1


def new_picture(
    tree: Tree, row_id: int, node_id: int, image_path: str, hoist: int | None = None
) -> Insert:
    """A new picture node showing ``image_path``, placed by ``picture_place``."""
    parent_id, index = picture_place(tree, row_id, hoist)
    node = Node(
        id=node_id,
        note_id=tree[row_id].note_id,
        parent_id=parent_id,
        position=0,
        type=NodeType.IMAGE,
        content="",
        style=Style(),
        source_page=None,
        image_path=image_path,
    )
    return Insert(node, parent_id, index, label="Paste picture")


# Tables (task 6.9): each structural change is one undo step.


def _table_step(
    tree: Tree, node_id: int, label: str, change: Callable[[Table], Table]
) -> list[Command]:
    if node_id not in tree or tree[node_id].type is not NodeType.TABLE:
        return []
    table = Table.from_json(tree[node_id].content)
    try:
        new = change(table)
    except (IndexError, ValueError):
        return []
    return [] if new == table else [SetTable(node_id, new.to_json(), label=label)]


def insert_table_row(tree: Tree, node_id: int, index: int) -> list[Command]:
    """An empty row at ``index`` of the table (nothing for a node that is not one)."""
    return _table_step(tree, node_id, "Insert row", lambda t: t.insert_row(index))


def remove_table_row(tree: Tree, node_id: int, index: int) -> list[Command]:
    """Row ``index`` deleted; nothing for the table's only row."""
    return _table_step(tree, node_id, "Delete row", lambda t: t.remove_row(index))


def insert_table_column(tree: Tree, node_id: int, index: int) -> list[Command]:
    return _table_step(tree, node_id, "Insert column", lambda t: t.insert_column(index))


def remove_table_column(tree: Tree, node_id: int, index: int) -> list[Command]:
    """Column ``index`` deleted; nothing for the table's only column."""
    return _table_step(tree, node_id, "Delete column", lambda t: t.remove_column(index))


def set_table_header(tree: Tree, node_id: int, header: bool) -> list[Command]:
    """The first row as a header row (True) or a plain row (False)."""
    return _table_step(tree, node_id, "Header row", lambda t: t.with_header(header))


def set_table_widths(tree: Tree, node_id: int, widths: Widths) -> list[Command]:
    """The columns' widths (task 8.12); nothing if there is not one for each column."""
    return _table_step(tree, node_id, "Column width", lambda t: t.with_widths(widths))


def last_selected(tree: Tree, ids: Collection[int]) -> int | None:
    """Where an insert goes after: the last selected node in reading order."""
    order = in_order(tree, ids)
    return order[-1] if order else None


@dataclass(frozen=True)
class Picture:
    stored: str  # the image_path stored on the node, relative to the library folder
    data: bytes  # the PNG


class PastedPictures:
    """The PNG files pasted in one edit session, kept in step with the edited tree."""

    def __init__(self, library_dir: Path, note_id: int) -> None:
        self._library_dir = library_dir
        self._note_id = note_id
        self._pictures: dict[str, bytes] = {}

    def new(self, data: bytes, suffix: str = ".png") -> Picture:
        """A name for a new pasted picture in the note's images folder (a PNG, or a
        copied file keeping its ``suffix``). Nothing is written until ``sync`` sees a node
        showing it."""
        name = f"{PASTED_PREFIX}{uuid.uuid4().hex[:12]}{suffix}"
        stored = str(PurePosixPath(NOTES_DIR, str(self._note_id), IMAGES_DIR, name))
        self._pictures[stored] = data
        return Picture(stored, data)

    def adopt(self, draft: Tree, saved: Tree) -> None:
        """Resuming a draft: pictures pasted before (shown in the draft, not in the
        saved note) are ours again, so an undo still removes them."""
        kept = {n.image_path for n in saved.walk()}
        for node in draft.walk():
            stored = node.image_path
            if stored is None or stored in kept:
                continue
            if not PurePosixPath(stored).name.startswith(PASTED_PREFIX):
                continue
            path = self.path(stored)
            if path.is_file():
                self._pictures[stored] = path.read_bytes()

    def path(self, stored: str) -> Path:
        return self._library_dir / Path(stored)

    @property
    def stored(self) -> frozenset[str]:
        return frozenset(self._pictures)

    def sync(self, tree: Tree) -> None:
        """Write each pasted picture a node shows, and delete the others."""
        shown = {n.image_path for n in tree.walk()}
        for stored, data in self._pictures.items():
            path = self.path(stored)
            if stored in shown:
                if not path.is_file():
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_bytes(data)
            else:
                path.unlink(missing_ok=True)

    def unshown(self, tree: Tree) -> dict[str, bytes]:
        """The pasted pictures no node of ``tree`` shows (undone, or deleted), by stored
        path: an undo or redo kept past Save can still bring them back (task 6.10)."""
        shown = {n.image_path for n in tree.walk()}
        return {stored: data for stored, data in self._pictures.items() if stored not in shown}

    def track(self, pictures: Mapping[str, bytes]) -> None:
        """Pictures pasted before (``unshown`` of a kept history) are ours again: shown
        by an undo or redo, ``sync`` writes them back."""
        self._pictures.update(pictures)

    def forget(self) -> None:
        """Save: the files shown now belong to the note; stop tracking them."""
        self._pictures.clear()

"""Where each node of a note goes on the page: its row's kind and indent, and its card."""

from __future__ import annotations

from dataclasses import dataclass

from notes_helper.core.callout import callout_of
from notes_helper.core.model import NodeType, TreeNode
from notes_helper.core.pill import item_shows_as_pill
from notes_helper.ui.reader.row_look import (
    CALLOUT_INSET,
    CALLOUT_SPACE,
    INDENT_STEP,
    CalloutBox,
    RowKind,
)


@dataclass(frozen=True)
class RowSlot:
    """Where one node goes on the page: its row's kind and indent, its parent, and the
    card it sits in (None: on the page itself)."""

    item: TreeNode
    kind: RowKind
    indent: int
    parent_id: int | None
    card: int | None
    callout: CalloutBox | None = None


def plan_page(forest: list[TreeNode]) -> list[RowSlot]:
    """Where each node of ``forest`` goes, in reading order. Inside a card everything
    is a row of that card; on the page, blocks, pictures and callouts open a card of
    their own."""
    slots: list[RowSlot] = []
    for top in forest:
        _plan_node(top, None, None, 0, slots)
    return slots


def _plan_node(
    item: TreeNode,
    parent: TreeNode | None,
    card: int | None,
    indent: int,
    slots: list[RowSlot],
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
        slots.append(RowSlot(item, row_kind, left, parent_id, card, callout))
        for child in item.children:
            _plan_node(child, item, card, left + INDENT_STEP * int(line), slots, callout)
        return
    if card is not None:
        if preset is not None:
            callout = CalloutBox(item.node.id, preset, indent + CALLOUT_INSET)
            indent += CALLOUT_INSET + CALLOUT_SPACE
        if kind is NodeType.LINE:
            row_kind = RowKind.CHIP if item_shows_as_pill(item, parent) else RowKind.LINE
        else:
            row_kind = RowKind.BLOCK_TITLE
        slots.append(RowSlot(item, row_kind, indent, parent_id, card, callout))
        for child in item.children:
            _plan_node(child, item, card, indent + INDENT_STEP, slots, callout)
        return
    if kind is NodeType.CHAPTER:
        row_kind = RowKind.CHAPTER
    elif kind is NodeType.HEADING:
        row_kind = RowKind.HEADING
    elif item_shows_as_pill(item, parent):
        row_kind = RowKind.CHIP
    else:
        row_kind = RowKind.LINE
    slots.append(RowSlot(item, row_kind, indent, parent_id, None))
    step = INDENT_STEP if kind is NodeType.LINE else 0
    for child in item.children:
        _plan_node(child, item, None, indent + step, slots)

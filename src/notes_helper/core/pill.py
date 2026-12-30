"""When a line is drawn as a pill (a chip, such as a course code). Must not import Qt.

A line's ``style.pill`` decides when the student set it: True a pill, False plain text.
Otherwise a line is a pill only if it sits right under the chapter, before the chapter's
first heading, block or picture, and is short (at most ``PILL_MAX_CHARS`` characters):
the short kicker or course code above a lecture's content. Other nodes are never pills, nor
is a line that is a callout (task 8.13).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from notes_helper.core.callout import callout_of
from notes_helper.core.model import Node, NodeType, TreeNode

PILL_MAX_CHARS: Final = 60


def auto_pill(node: Node, parent: Node | None, before: Sequence[Node]) -> bool:
    """The automatic rule, for a line with siblings ``before`` it under ``parent``."""
    return (
        node.type is NodeType.LINE
        and parent is not None
        and parent.type is NodeType.CHAPTER
        and all(s.type is NodeType.LINE for s in before)
        and len(node.content.strip()) <= PILL_MAX_CHARS
    )


def shows_as_pill(node: Node, parent: Node | None, before: Sequence[Node]) -> bool:
    """True if ``node`` is drawn as a pill: the student's choice, else ``auto_pill``."""
    if node.type is not NodeType.LINE or callout_of(node) is not None:
        return False
    if node.style.pill is not None:
        return node.style.pill
    return auto_pill(node, parent, before)


def item_shows_as_pill(item: TreeNode, parent: TreeNode | None) -> bool:
    """``shows_as_pill`` for ``item``, a child of ``parent`` (None: a root). It looks at the
    siblings only when they matter: the page asks for every row."""
    node = item.node
    if node.type is not NodeType.LINE or callout_of(node) is not None:
        return False
    if node.style.pill is not None:
        return node.style.pill
    if parent is None or parent.node.type is not NodeType.CHAPTER:
        return False
    siblings = parent.children
    index = next(i for i, s in enumerate(siblings) if s is item)
    return shows_as_pill(node, parent.node, [s.node for s in siblings[:index]])

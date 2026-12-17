"""Sync the note and the PDF pane on a view switch (task 6.12). No widgets here.

When the note comes back after the pane was turned to another page, the note goes to the
first row (in tree order) from that page. When the pane comes back after the note was
scrolled, the pane goes to the page of the top row in view.

A page no row came from (a removed contents page, a picture-only page, a dropped slide)
counts as the nearest earlier page that has rows, else the nearest later one. A row the
student wrote has no page: the nearest row above it with a page counts, else below it.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from notes_helper.core.model import TreeNode


def nearest_page(pages: Sequence[int], page: int) -> int | None:
    """``page`` if some row has it, else the nearest earlier page that has rows, else
    the nearest later one; None if no row has a page."""
    if page in pages:
        return page
    earlier = [p for p in pages if p < page]
    if earlier:
        return max(earlier)
    later = [p for p in pages if p > page]
    return min(later) if later else None


def first_node_on(nodes: Sequence[TreeNode], page: int) -> int | None:
    """The id of the first node, in the given (tree) order, from ``page``; None if none
    is (in focus mode: the page is outside the hoisted branch)."""
    return next((item.node.id for item in nodes if item.node.source_page == page), None)


def shown_node(
    node_id: int, parents: dict[int, int | None], is_shown: Callable[[int], bool]
) -> int | None:
    """``node_id`` if its row is showing, else its nearest ancestor that is (a node
    under a collapsed parent, or a cell of a table); None if none is."""
    current: int | None = node_id
    while current is not None:
        if is_shown(current):
            return current
        current = parents.get(current)
    return None


def page_near_row(pages: Sequence[int | None], index: int) -> int | None:
    """The page of the row at ``index`` among the rows shown, in order; for a row with no
    page, that of the nearest row above with one, else below; None if no row has one."""
    if not 0 <= index < len(pages):
        return None
    for i in range(index, -1, -1):
        found = pages[i]
        if found is not None:
            return found
    return next((p for p in pages[index + 1 :] if p is not None), None)

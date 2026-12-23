"""Linking rows to a page of the note's original PDF by hand (task 8.16). Must not import
Qt.

A row the student wrote starts with no page (``source_page`` None); an imported one has the
page it came from. "Link to PDF page..." gives the selected rows a page, "Change page..."
another one, and "Unlink" takes it away. Only the rows picked change, never their children:
a block's points can come from different pages. The only check is that the PDF has that
page, not that the row's text is on it.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Final

from notes_helper.core.history import Command, SetSourcePage
from notes_helper.core.toolbar import in_order
from notes_helper.core.tree import Tree

LINK_LABEL: Final = "Link to PDF page…"
CHANGE_LABEL: Final = "Change page…"
UNLINK_LABEL: Final = "Unlink"
# Undo and redo name the step with these.
LINK_STEP: Final = "Link to PDF page"
CHANGE_STEP: Final = "Change page"
UNLINK_STEP: Final = "Unlink from PDF page"


@dataclass(frozen=True)
class LinkChoices:
    """What a row's menu offers for the rows it acts on."""

    label: str  # LINK_LABEL or CHANGE_LABEL: opens the pop-up
    unlink: bool  # "Unlink" is offered too


def link_choices(pages: Collection[int | None]) -> LinkChoices:
    """The choices for rows with these ``source_page``s: Link if none has a page, Change
    and Unlink if all have one, Link and Unlink for a mix."""
    linked = sum(page is not None for page in pages)
    every = bool(pages) and linked == len(pages)
    return LinkChoices(CHANGE_LABEL if every else LINK_LABEL, unlink=linked > 0)


def page_from_text(text: str, count: int) -> int | None:
    """The page typed, or None if it is not a whole number from 1 to ``count``. Full-width
    digits, as a Chinese keyboard can type them, count as digits."""
    digits = text.strip()
    if not digits.isdecimal():
        return None
    page = int(digits)
    return page if 1 <= page <= count else None


def range_error(count: int) -> str:
    return f"Enter a page from 1 to {count}"


def popup_title(rows: int, *, change: bool) -> str:
    """The pop-up's title, saying how many rows it is for when there are several."""
    if change:
        return "Change page" if rows == 1 else f"Change page of {rows:,} rows"
    return "Link to PDF page" if rows == 1 else f"Link {rows:,} rows to PDF page"


def set_page(tree: Tree, ids: Collection[int], page: int | None) -> tuple[list[Command], str]:
    """Commands that link the rows ``ids`` (not their children) to ``page``, or unlink them
    (None), and the undo step's name. Rows that have that page already are left alone."""
    changing = [i for i in in_order(tree, ids) if tree[i].source_page != page]
    if page is None:
        label = UNLINK_STEP
    elif changing and all(tree[i].source_page is not None for i in changing):
        label = CHANGE_STEP
    else:
        label = LINK_STEP
    commands: list[Command] = [SetSourcePage(i, page, label=label) for i in changing]
    return commands, label

"""What the Notebooks screen shows, worked out without Qt: card labels, search and sort."""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable
from datetime import datetime
from enum import StrEnum
from typing import Final

from notes_helper.core.dates import short_day_text
from notes_helper.core.model import Notebook, NotebookSummary

DEFAULT_NOTEBOOK_NAME: Final = "Untitled notebook"
# I to XXXIX in capitals. L, C, D and M are left out: in "Vitamin C" the C is a letter.
_ROMAN: Final = re.compile(r"(?=.)X{0,3}(IX|IV|V?I{0,3})")


class NotebookSort(StrEnum):
    """Orders for the notebook grid. The value is what settings store."""

    LAST_CHANGED = "last_changed"  # newest first
    NAME = "name"  # A to Z, ignoring case
    CREATED = "created"  # newest first


SORT_LABELS: Final[dict[NotebookSort, str]] = {
    NotebookSort.LAST_CHANGED: "Last changed",
    NotebookSort.NAME: "Name",
    NotebookSort.CREATED: "Date created",
}


def initials(name: str) -> str:
    """The two letters on the default cover: the first letters of the first two words, or
    the first two letters of a one-word name ("Computer" gives "CO"). A number at the end,
    also a Roman one, is skipped, so "Programming II" gives "PR" and not the "PI" of
    "Physics I" (task 9.6). "?" if the name has no letters or digits."""
    words = ["".join(c for c in word if c.isalnum()) for word in name.split()]
    words = [word for word in words if word]
    if not words:
        return "?"
    if len(words) > 1 and (words[-1].isdecimal() or _ROMAN.fullmatch(words[-1])):
        words.pop()
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def shown_initials(notebook: Notebook) -> str:
    """The initials the student gave the notebook, else those of its name (task 9.6)."""
    return notebook.initials or initials(notebook.name)


def notebook_name(typed: str) -> str:
    """The name to store for what the student typed: blank becomes "Untitled notebook"."""
    return typed.strip() or DEFAULT_NOTEBOOK_NAME


def count_label(count: int, singular: str, plural: str | None = None) -> str:
    """ "1 note", "2 notes", "1,204 figures"."""
    word = singular if count == 1 else (plural or singular + "s")
    return f"{count:,} {word}"


def changed_day(iso_utc: str, now: datetime | None = None) -> str:
    """An ISO 8601 UTC time from the database as the local date: "23 Dec", with the year
    when it is not this one."""
    try:
        moment = datetime.fromisoformat(iso_utc)
    except ValueError:
        return iso_utc[:10]
    return short_day_text(moment, now)


def matches(name: str, query: str) -> bool:
    """True if ``name`` contains every word of ``query``, ignoring case."""
    folded = name.casefold()
    return all(word in folded for word in query.casefold().split())


def has_any_tag(summary: NotebookSummary, tag_ids: Collection[int]) -> bool:
    """True if no tag filter is on, or the notebook has any of ``tag_ids`` (task 8.15)."""
    return not tag_ids or any(tag.id in tag_ids for tag in summary.tags)


def arrange(
    summaries: Iterable[NotebookSummary],
    query: str,
    sort: NotebookSort,
    tag_ids: Collection[int] = (),
) -> list[NotebookSummary]:
    """The notebooks matching ``query`` and having any of ``tag_ids`` (all if none,
    task 8.15): bookmarked ones first (task 8.14), then the rest, each group in ``sort``
    order. Ties put the newest first."""
    found = [s for s in summaries if matches(s.notebook.name, query) and has_any_tag(s, tag_ids)]
    found.sort(key=lambda s: s.notebook.id, reverse=True)  # stable sorts keep this for ties
    if sort is NotebookSort.NAME:
        found.sort(key=lambda s: s.notebook.name.casefold())
    elif sort is NotebookSort.CREATED:
        found.sort(key=lambda s: s.notebook.created_at, reverse=True)
    else:
        found.sort(key=lambda s: s.last_changed, reverse=True)
    found.sort(key=lambda s: not s.notebook.pinned)  # stable: each group keeps its order
    return found
